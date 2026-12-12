"""Adaptive review coverage, composition gates and durable independent checks."""
from copy import deepcopy
from threading import Event, Thread
from unittest.mock import patch
import json
from test_resume import LocalJobTestCase, REPLY, app, engine, openai_api
import verification as review


def two_units(refs, dependent=False):
    first, last = refs[:-1], refs[-1:]
    return {"rationale": "separate the setup from its mathematical consequence", "obligations": [
        {"id": "O1", "claim": "setup is valid", "source_refs": first, "assumptions": []},
        {"id": "O2", "claim": "consequence follows", "source_refs": last, "assumptions": []}], "units": [
        {"id": "A", "title": "setup", "question": "check setup", "obligation_ids": ["O1"], "source_refs": first,
         "depends_on": [], "estimated_output_tokens": 3000, "output_tokens": 8000},
        {"id": "B", "title": "consequence", "question": "check consequence", "obligation_ids": ["O2"], "source_refs": last,
         "depends_on": ["A"] if dependent else [], "estimated_output_tokens": 2500, "output_tokens": 8000}]}


class VerificationTests(LocalJobTestCase):
    def flow(self):
        job = self.job()
        job.update(status="running")
        worker = {**job.state["plan"]["routes"][0], "id": "worker-1", "note": "private worker continuation"}
        candidate = {"id": "S-1-worker-1", "scope": "partial", "statement": "a local theorem", "argument": "first derivation\nsecond derivation", "dependencies": []}
        job.save_worker(worker, round=1, attempt=1, mode="normal", stage="verifier", records=[], facts={}, candidate=candidate)
        self.addCleanup(job.cancel.set)
        data = {"task": job.task, "candidate": candidate, "accepted_dependencies": []}
        return job, review.ReviewFlow(job, "worker-1", data, 10000)

    def respond_two(self, *args, **kwargs):
        if args[3] == review.REVIEW_PLAN:
            self.calls.append((review.REVIEW_PLAN, args[4]))
            return two_units([v["id"] for v in args[4]["source_index"]])
        return self.fake(*args, **kwargs)

    def test_small_serial_groups_share_one_model_call_and_keep_every_obligation(self):
        _, flow = self.flow()
        raw = two_units(list(flow.source), dependent=True)
        for unit in raw["units"]:
            unit.update(output_tokens=3000, estimated_output_tokens=1500)
        with patch("openai_api.respond", side_effect=lambda *args, **kwargs:
                   raw if args[3] == review.REVIEW_PLAN else self.fake(*args, **kwargs)):
            result = flow.run()
        calls = [p for instruction, p in self.calls if instruction == review.UNIT_VERIFIER]
        self.assertEqual(len(calls), 1)
        unit = calls[0]["unit"]
        self.assertEqual(unit["output_tokens"], 30000)  # the full ceiling, not planned x 3
        self.assertEqual(unit["obligation_ids"], ["O1", "O2"])
        self.assertEqual(unit["source_refs"], list(flow.source))
        self.assertEqual([q["unit_id"] for q in unit["grouped_questions"]], ["A", "B"])
        whole = next(p for i, p in self.calls if i == review.OVERALL_VERIFIER)
        self.assertEqual(whole["grouping_history"][0]["before"], 2)
        self.assertEqual(whole["grouping_history"][0]["after"], 1)
        self.assertEqual(result["verdict"], "accept")

    def test_resume_combines_only_unstarted_tail_and_preserves_completed_and_issued_groups(self):
        job, flow = self.flow()
        raw = two_units(list(flow.source), dependent=True)
        raw["units"].append({**raw["units"][1], "id": "C", "depends_on": ["B"]})
        raw["units"].append({**raw["units"][1], "id": "D", "depends_on": ["C"]})
        for unit in raw["units"]:
            unit.update(output_tokens=3000, estimated_output_tokens=1500)
        flow.add_plan(review.normalize_plan(raw, set(flow.source), flow.cap))
        flow.state["units"]["A"].update(status="pass", report={"feedback": "saved evidence"})
        original = deepcopy(flow.state["units"]["A"])
        job.recovery.setdefault("last_calls", {})[flow.unit_actor("B")] = [
            "verifier", "check", {"candidate": {"id": flow.candidate["id"]}}, False, 9000,
        ]
        flow.save()
        resumed = review.ReviewFlow(job, flow.worker, flow.input, flow.cap)
        resumed.consolidate_pending_groups()
        self.assertEqual(resumed.state["units"]["A"], original)
        self.assertEqual(resumed.state["units"]["B"]["depends_on"], ["A"])
        self.assertEqual(list(resumed.state["units"]), ["A", "B", "D"])
        tail = resumed.state["units"]["D"]
        self.assertEqual(tail["depends_on"], ["B"])
        self.assertEqual([q["unit_id"] for q in tail["grouped_questions"]], ["C", "D"])
        resumed.consolidate_pending_groups()
        self.assertEqual(len(resumed.state["grouping_history"]), 1)

    def test_grouping_preserves_fork_parallelism_and_respects_budget(self):
        _, flow = self.flow()
        raw = two_units(list(flow.source), dependent=True)
        plan = review.normalize_plan(raw, set(flow.source), flow.cap)
        flow.add_plan(plan)
        flow.consolidate_pending_groups()
        self.assertEqual(list(flow.state["units"]), ["A", "B"])
        raw["units"].append({**raw["units"][1], "id": "C"})
        for unit in raw["units"]:
            unit.update(output_tokens=3000, estimated_output_tokens=1500)
        flow.state.pop("grouping_policy")
        flow.add_plan(review.normalize_plan(raw, set(flow.source), flow.cap))
        flow.consolidate_pending_groups()
        self.assertEqual(list(flow.state["units"]), ["A", "B", "C"])

    def test_revision_reuses_only_unchanged_certified_unit_and_still_runs_whole_review(self):
        job, first = self.flow()
        def respond(*args, **kwargs):
            if args[3] == review.REVIEW_PLAN:
                self.calls.append((review.REVIEW_PLAN, args[4]))
                return two_units([v["id"] for v in args[4]["source_index"]], dependent=True)
            return self.fake(*args, **kwargs)

        with patch("openai_api.respond", side_effect=respond):
            self.assertEqual(first.run()["verdict"], "accept")
            self.calls.clear()
            new_input = {**first.input, "candidate": {**first.candidate, "id": "revision-2",
                         "argument": "first derivation\nrevised second derivation"}}
            revised = review.ReviewFlow(job, first.worker, new_input, first.cap)
            result = revised.run()
        self.assertEqual([p["unit"]["id"] for i, p in self.calls if i == review.UNIT_VERIFIER], ["B"])
        self.assertEqual(sum(i == review.OVERALL_VERIFIER for i, _ in self.calls), 1)
        self.assertEqual(result["verification"]["reused_parts"], 1)
        whole = next(p for i, p in self.calls if i == review.OVERALL_VERIFIER)
        self.assertEqual(whole["candidate"]["id"], "revision-2")
        self.assertEqual(whole["unit_reports"]["A"]["reused_from"]["submission_id"], first.candidate["id"])

    def test_changed_prerequisite_forces_recheck_even_with_identically_worded_verdict(self):
        job, first = self.flow()
        def respond(*args, **kwargs):
            if args[3] == review.REVIEW_PLAN:
                return two_units([v["id"] for v in args[4]["source_index"]], dependent=True)
            return self.fake(*args, **kwargs)

        with patch("openai_api.respond", side_effect=respond):
            first.run()
            self.calls.clear()
            revised = review.ReviewFlow(job, first.worker, {**first.input, "candidate": {
                **first.candidate, "id": "revision-2", "argument": "changed first derivation\nsecond derivation",
            }}, first.cap)
            result = revised.run()
        self.assertEqual([p["unit"]["id"] for i, p in self.calls if i == review.UNIT_VERIFIER], ["A", "B"])
        self.assertEqual(result["verification"]["reused_parts"], 0)

    def test_changed_scope_or_assumptions_disables_reuse(self):
        job, first = self.flow()
        with patch("openai_api.respond", side_effect=self.respond_two):
            first.run()
            for idx, changes in enumerate((
                {"scope": "proof"},
                {"revision": {"changed_assumptions": ["changed the domain"]}},
            ), 1):
                self.calls.clear()
                packet = {**first.input, "candidate": {**first.candidate, **changes, "id": f"changed-{idx}"}}
                revised = review.ReviewFlow(job, first.worker, packet, first.cap)
                revised.run()
                self.assertCountEqual([p["unit"]["id"] for i, p in self.calls if i == review.UNIT_VERIFIER],
                                      ["A", "B"])

    def test_rejected_submission_requires_explicit_certification_and_certified_dependencies(self):
        for certified, expected in ((["A"], ["B"]), (["B"], ["A", "B"]), ([], ["A", "B"])):
            with self.subTest(certified=certified):
                job, first = self.flow()
                def respond(*args, **kwargs):
                    if args[3] == review.REVIEW_PLAN:
                        return two_units([v["id"] for v in args[4]["source_index"]], dependent=True)
                    if args[3] == review.OVERALL_VERIFIER and args[4]["candidate"]["id"] == first.candidate["id"]:
                        return {"verdict": "repair", "target_met": False, "feedback": "composition needs repair",
                                "reusable_units": certified}
                    return self.fake(*args, **kwargs)
                with patch("openai_api.respond", side_effect=respond):
                    self.assertEqual(first.run()["verdict"], "repair")
                    self.calls.clear()
                    revised = review.ReviewFlow(job, first.worker, {**first.input, "candidate": {
                        **first.candidate, "id": "revision-2",
                    }}, first.cap)
                    self.assertEqual(revised.run()["verdict"], "accept")
                self.assertEqual([p["unit"]["id"] for i, p in self.calls if i == review.UNIT_VERIFIER], expected)

    def test_main_role_plans_separate_checks_and_whole_review_is_mandatory(self):
        job, flow = self.flow()
        job.roles["main"] = {"model": "main-model", "effort": "high"}
        job.roles["verifier"] = {"model": "review-model", "effort": "high"}
        seen = []
        def respond(*args, **kwargs):
            seen.append((args[3], args[2]["model"], args[4]))
            return self.respond_two(*args, **kwargs)
        with patch("openai_api.respond", side_effect=respond): result = flow.run()
        self.assertEqual(result["verdict"], "accept")
        self.assertFalse(result["target_met"])
        self.assertEqual(len(job.roles), 5)
        self.assertEqual([m for p, m, _ in seen if p == review.REVIEW_PLAN], ["main-model"])
        self.assertEqual(len([p for p, m, _ in seen if p == review.UNIT_VERIFIER and m == "review-model"]), 2)
        finals = [p for instruction, _, p in seen if instruction == review.OVERALL_VERIFIER]
        self.assertEqual(len(finals), 1)
        self.assertEqual(finals[0]["candidate"], flow.candidate)
        self.assertEqual(set(finals[0]["unit_reports"]), {"A", "B"})
        self.assertNotIn("private worker continuation", json.dumps(seen))
        self.assertEqual(job.state["facts"], [])  # Only the outer acceptance gateway publishes facts.

    def test_worker_replay_source_reaches_only_the_unit_that_references_it(self):
        job, _ = self.flow()
        worker = job.recovery["workers"]["worker-1"]["worker"]
        job.save_worker(worker, stage="worker")
        replay = {
            "replay": ["from fractions import Fraction", "assert Fraction(1, 2) * 2 == 1"],
            "replay_command": "python check.py",
            "replay_status": "not executed",
        }

        def respond(key, base, setting, instructions, payload, *args, **kwargs):
            if instructions == engine.WORKER:
                return {**REPLY, **replay}
            if instructions.startswith(review.REVIEW_PLAN):
                return two_units([source["id"] for source in payload["source_index"]])
            return self.fake(key, base, setting, instructions, payload, *args, **kwargs)

        with patch("openai_api.respond", side_effect=respond):
            result = job.step_attempt(worker, 1, job.state["plan"], job.state["literature"], {}, 1, "normal")

        self.assertEqual(result["review"]["verdict"], "accept")
        self.assertEqual(review.replay_fields(result["candidate"]), replay)
        by_unit = {p["unit"]["id"]: p["source_excerpts"] for i, p in self.calls if i == review.UNIT_VERIFIER}
        self.assertNotIn("REPLAY", {source["id"] for source in by_unit["A"]})
        self.assertEqual([json.loads(source["text"]) for source in by_unit["B"] if source["id"] == "REPLAY"], [replay])

    def test_invalid_plans_cannot_omit_sources_obligations_or_hide_cycles(self):
        base = two_units(["claim", "L1", "L2"])
        mutations = [
            lambda p: p["obligations"][1].update(source_refs=["L1"]),
            lambda p: p["units"].pop(),
            lambda p: p["units"][0].update(depends_on=["B"]) or p["units"][1].update(depends_on=["A"]),
            lambda p: p["units"][0].update(source_refs=["claim"]),
            lambda p: p["units"][0].update(output_tokens=40000),
            lambda p: p["units"][0].update(estimated_output_tokens=7900),
            lambda p: p["units"][0].update(depends_on=["unknown"]),
        ]
        for mutate in mutations:
            plan = deepcopy(base)
            mutate(plan)
            with self.subTest(plan=plan):
                with self.assertRaises(ValueError): review.normalize_plan(plan, {"claim", "L1", "L2"}, 10000)

    def test_small_check_accepts_documented_minimum_budget_without_changing_coverage(self):
        plan = two_units(["claim", "L1", "L2"])
        for unit in plan["units"]:
            unit.update(output_tokens=2048, estimated_output_tokens=1200)
        normalized = review.normalize_plan(plan, {"claim", "L1", "L2"}, 8000)
        self.assertEqual(set(normalized["units"]), {"A", "B"})
        self.assertEqual(normalized["units"]["A"]["output_tokens"], 2048)
        self.assertEqual(normalized["units"]["A"]["source_refs"], ["claim", "L1"])

    def test_budget_padding_preserves_model_partition_and_cannot_exceed_cap(self):
        raw = two_units(["claim", "L1", "L2"], dependent=True)
        raw["units"][0].update(output_tokens=1800, estimated_output_tokens=1200)
        raw["units"][1].update(output_tokens=2800, estimated_output_tokens=2500)
        plan = review.normalize_plan(raw, {"claim", "L1", "L2"}, 8000)
        self.assertEqual(plan["units"]["A"]["output_tokens"], 2048)
        self.assertEqual(plan["units"]["B"]["output_tokens"], 3334)
        self.assertEqual(plan["budget_adjustments"]["B"], {"requested": 2800, "allocated": 3334})
        self.assertEqual(plan["units"]["B"]["depends_on"], ["A"])
        self.assertEqual(plan["obligations"]["O2"]["source_refs"], ["L2"])
        self.assertEqual(raw["units"][0]["output_tokens"], 1800)
        with self.assertRaises(ValueError):
            review.normalize_plan(raw, {"claim", "L1", "L2"}, 3000)

    def test_planning_starts_at_38000_and_retries_once_at_64000(self):
        job, flow = self.flow()
        budgets = []
        def respond(*args, **kwargs):
            if args[3] == review.REVIEW_PLAN:
                budgets.append(args[6])
                self.assertFalse(kwargs["retry_incomplete"])
                if len(budgets) == 1:
                    raise openai_api.Incomplete("max_output_tokens", {"output_tokens": 38000}, 38000)
            return self.respond_two(*args, **kwargs)
        original = deepcopy(flow.candidate)
        with patch("openai_api.respond", side_effect=respond): result = flow.run()
        self.assertEqual(budgets, [38000, 64000])
        self.assertEqual(result["verdict"], "accept")
        self.assertEqual(flow.candidate, original)
        self.assertFalse(any(i == engine.WORKER for i, _ in self.calls))
        saved = engine.read_json(job.path / "resume.json")
        self.assertEqual(saved["workers"]["worker-1"]["verification"]["planning_budgets"]["initial"], 64000)

    def test_second_planning_limit_automatically_requests_a_compact_plan(self):
        _, flow = self.flow()
        budgets = []
        def respond(*args, **kwargs):
            if args[3] == review.REVIEW_PLAN:
                budgets.append(args[6])
                if len(budgets) <= 2:
                    raise openai_api.Incomplete("max_output_tokens", {"output_tokens": args[6]}, args[6])
                self.assertIn("compact_plan", args[4])
            return self.respond_two(*args, **kwargs)
        with patch("openai_api.respond", side_effect=respond):
            result = flow.run()
        self.assertEqual(budgets, [38000, 64000, 64000])
        self.assertEqual(result["verdict"], "accept")

    def test_restored_planning_retains_the_increased_budget(self):
        job, flow = self.flow()
        flow.state["planning_budgets"] = {"initial": 64000}
        flow.save()
        job.finish("paused", "test pause during planning")
        restored = self.restore(job)
        again = review.ReviewFlow(restored, "worker-1", flow.input, 10000)
        budgets = []
        def respond(*args, **kwargs):
            if args[3] == review.REVIEW_PLAN: budgets.append(args[6])
            return self.respond_two(*args, **kwargs)
        with patch("openai_api.respond", side_effect=respond): result = again.run()
        self.assertEqual(budgets, [64000])
        self.assertEqual(result["verdict"], "accept")

    def test_provider_lower_planning_cap_requests_compact_plan_without_escalation(self):
        _, flow = self.flow()
        budgets = []
        def respond(*args, **kwargs):
            budgets.append(args[6])
            if len(budgets) == 1:
                raise openai_api.Incomplete("max_output_tokens", {"output_tokens": 8000}, 8000)
            self.assertEqual(args[4]["compact_plan"]["budget"], 8000)
            return self.respond_two(*args, **kwargs)
        with patch("openai_api.respond", side_effect=respond):
            flow.plan()
        self.assertEqual(budgets, [38000, 8000])

    def test_rejected_dependency_cannot_be_promoted_by_conditional_pass_or_final_vote(self):
        job, flow = self.flow()
        gap_reports = []
        def respond(*args, **kwargs):
            if args[3] == review.REVIEW_PLAN:
                return two_units([v["id"] for v in args[4]["source_index"]], dependent=True)
            if args[3] == review.GAP_REVIEWER:
                gap_reports.append(args[4])
                return {"assessments": [{"unit_id": "unknown", "decision": "cleared"}]}
            result = self.fake(*args, **kwargs)
            if args[3] == review.UNIT_VERIFIER and args[4]["unit"]["id"] == "A":
                result.update(verdict="repair", feedback="a necessary identity is false")
            return result  # The overall fake deliberately still votes accept.
        with patch("openai_api.respond", side_effect=respond): result = flow.run()
        self.assertEqual(flow.state["units"]["B"]["status"], "conditional")
        self.assertEqual(flow.state["units"]["B"]["report"]["conditional_on"], ["A"])
        self.assertEqual(result["verdict"], "repair")
        self.assertFalse(result["target_met"])
        self.assertIn("完整性检查", result["feedback"])
        self.assertEqual(len(gap_reports), 2)
        self.assertIn("output_recovery", gap_reports[1])
        self.assertEqual(sum(p == review.OVERALL_VERIFIER for p, _ in self.calls), 1)

    def test_confirmed_shared_gap_skips_both_branches_and_certifies_independent_evidence(self):
        job, first = self.flow()
        first = review.ReviewFlow(job, first.worker, {**first.input, "candidate": {
            **first.candidate, "argument": "missing common premise\nfirst branch\nsecond branch\nindependent identity",
        }}, first.cap)

        def respond(*args, **kwargs):
            instruction, payload = args[3:5]
            if instruction == review.REVIEW_PLAN:
                self.calls.append((instruction, payload))
                plan = two_units(["claim", "L1", "L2"], dependent=True)
                for key, refs, parents in (("C", ["L3"], ["A"]), ("D", ["L4"], [])):
                    plan["obligations"].append({**plan["obligations"][1], "id": "O" + key, "source_refs": refs})
                    plan["units"].append({**plan["units"][1], "id": key, "source_refs": refs,
                                          "depends_on": parents, "obligation_ids": ["O" + key]})
                return plan
            if instruction == review.GAP_REVIEWER:
                self.calls.append((instruction, payload))
                self.assertEqual(list(payload["gap_candidates"]), ["A"])
                self.assertEqual(payload["gap_candidates"]["A"]["affects"], ["B", "C"])
                self.assertEqual(list(payload["passed_reports"]), ["D"])
                return {"assessments": [{"unit_id": "A", "decision": "confirmed", "source_refs": ["L1"],
                                         "feedback": "the common extension step needs proof"}], "reusable_units": ["D"]}
            raw = self.fake(*args, **kwargs)
            if (instruction == review.UNIT_VERIFIER and payload["unit"]["id"] == "A"
                    and payload["candidate"]["id"] == first.candidate["id"]):
                raw.update(verdict="repair", needs_split=True, feedback="the common premise is missing")
            return raw

        with patch("openai_api.respond", side_effect=respond):
            first_result = first.run()
            self.assertEqual(first_result["verdict"], "repair")
            self.assertFalse(first_result["target_met"])
            self.assertEqual(first_result["verification"]["review_mode"], "proof_gaps")
            self.assertIn("L1", first_result["feedback"])
            self.assertFalse(first.state["units"]["A"]["report"]["needs_split"])
            for key in ("B", "C"):
                self.assertEqual(first.state["units"][key]["status"], "blocked")
                self.assertEqual(first.state["units"][key]["blocked_by"], ["A"])
            self.assertCountEqual([p["unit"]["id"] for i, p in self.calls if i == review.UNIT_VERIFIER], ["A", "D"])
            self.assertEqual(first.state["refinements"], 0)
            self.assertEqual(sum(i == review.OVERALL_VERIFIER for i, _ in self.calls), 0)

            self.calls.clear()
            revised = review.ReviewFlow(job, first.worker, {**first.input, "candidate": {
                **first.candidate, "id": "revision-2",
                "argument": first.candidate["argument"].replace("missing common premise", "proved common premise"),
            }}, first.cap)
            final = revised.run()
        self.assertEqual(final["verdict"], "accept")
        self.assertEqual(final["verification"]["reused_parts"], 1)
        self.assertCountEqual([p["unit"]["id"] for i, p in self.calls if i == review.UNIT_VERIFIER], ["A", "B", "C"])
        self.assertEqual(sum(i == review.OVERALL_VERIFIER for i, _ in self.calls), 1)

    def test_resume_reassesses_legacy_repair_before_refining_and_clears_false_objection(self):
        job, first = self.flow()
        first.add_plan(review.normalize_plan(two_units(list(first.source), dependent=True), set(first.source), first.cap))
        first.state["units"]["A"].update(status="exhausted",
                                         report={"verdict": "repair", "needs_split": True, "feedback": "definition omitted"})
        first.save()
        resumed = review.ReviewFlow(job, first.worker, first.input, first.cap)
        self.assertEqual(resumed.state["units"]["A"]["status"], "repair")
        self.assertFalse(resumed.state["units"]["A"]["report"]["needs_split"])

        def respond(*args, **kwargs):
            if args[3] == review.GAP_REVIEWER:
                self.calls.append((args[3], args[4]))
                return {"assessments": [{"unit_id": "A", "decision": "cleared", "source_refs": ["L1"],
                         "feedback": "the original states the definition explicitly", "report": {
                             "verdict": "accept", "checked_obligations": ["O1"], "feedback": "setup confirmed",
                             "findings": [{"obligation_id": "O1", "evidence": "L1 states and uses the definition."}],
                         }}], "reusable_units": []}
            return self.fake(*args, **kwargs)

        with patch("openai_api.respond", side_effect=respond):
            result = resumed.run()
        self.assertEqual(result["verdict"], "accept")
        self.assertEqual(resumed.state["refinements"], 0)
        self.assertEqual([p["unit"]["id"] for i, p in self.calls if i == review.UNIT_VERIFIER], ["B"])
        self.assertEqual(sum(i == review.GAP_REVIEWER for i, _ in self.calls), 1)
        self.assertEqual(sum(i == review.OVERALL_VERIFIER for i, _ in self.calls), 1)

    def test_whole_reviewer_can_reject_bad_composition_after_all_parts_pass(self):
        job, flow = self.flow()
        def respond(*args, **kwargs):
            result = self.respond_two(*args, **kwargs)
            if args[3] == review.OVERALL_VERIFIER:
                result.update(verdict="repair", feedback="the two local domains do not overlap")
            return result
        with patch("openai_api.respond", side_effect=respond): result = flow.run()
        self.assertTrue(all(v["status"] == "pass" for v in flow.state["units"].values()))
        self.assertEqual(result["verdict"], "repair")
        self.assertIn("domains", result["feedback"])

    def test_missing_whole_checks_cannot_be_accepted(self):
        _, flow = self.flow()
        flow.add_plan(review.normalize_plan(two_units(list(flow.source)), set(flow.source), 10000))
        for unit in flow.state["units"].values(): unit["status"] = "pass"
        with self.assertRaises(ValueError):
            review.overall_gate({"verdict": "accept", "target_met": False, "feedback": "seems fine"}, flow.candidate, flow.state)
        raw = {"verdict": "accept", "target_met": False, "feedback": "scope checked", "checked_obligations": ["O1"],
               "checks": {key: True for key in ("coverage_complete", "assumptions_checked", "dependency_chain_checked", "composition_checked", "scope_checked")}}
        self.assertEqual(review.overall_gate(raw, flow.candidate, flow.state)["verdict"], "repair")

    def test_exhausted_unit_is_replanned_locally_and_parent_gets_join_check(self):
        _, flow = self.flow()
        flow.cap = 8000
        attempts = []
        def respond(*args, **kwargs):
            if args[3] == review.UNIT_VERIFIER:
                unit = args[4]["unit"]
                attempts.append((unit["id"], unit["mode"]))
                if unit["id"] == "A" and unit["mode"] == "check":
                    raise openai_api.Incomplete("max_output_tokens", {"output_tokens": 8000}, 8000)
            return self.respond_two(*args, **kwargs)
        with patch("openai_api.respond", side_effect=respond): result = flow.run()
        self.assertEqual(result["verdict"], "accept")
        self.assertEqual(attempts.count(("B", "check")), 1)
        self.assertEqual(attempts.count(("A", "check")), 1)
        self.assertEqual(attempts.count(("A", "join")), 1)
        self.assertEqual(flow.state["refinements"], 1)
        plans = [p for i, p in self.calls if i == review.REVIEW_PLAN]
        self.assertEqual([p["mode"] for p in plans], ["initial", "refine"])
        self.assertEqual(plans[1]["effective_output_cap"], 8000)
        self.assertEqual(len(flow.state["units"]), 4)

    def test_whole_output_limit_adds_bridge_checks_without_repeating_completed_parts(self):
        _, flow = self.flow()
        final_calls = 0
        def respond(*args, **kwargs):
            nonlocal final_calls
            if args[3] == review.OVERALL_VERIFIER:
                final_calls += 1
                if final_calls == 1: raise openai_api.Incomplete("max_output_tokens", {"output_tokens": 10000}, 10000)
            return self.respond_two(*args, **kwargs)
        with patch("openai_api.respond", side_effect=respond): result = flow.run()
        self.assertEqual(result["verdict"], "accept")
        self.assertEqual(final_calls, 2)
        units = [p["unit"]["id"] for i, p in self.calls if i == review.UNIT_VERIFIER]
        self.assertEqual(units.count("A"), 1)
        self.assertEqual(units.count("B"), 1)
        self.assertTrue(any(key.startswith("overall_") for key in flow.state["units"]))

    def test_pause_and_restart_reuses_completed_sibling_checks(self):
        job, flow = self.flow()
        blocked, release, paused, a_done = Event(), Event(), Event(), Event()
        def respond(*args, **kwargs):
            if args[3] == review.UNIT_VERIFIER:
                key = args[4]["unit"]["id"]
                if key == "B":
                    blocked.set()
                    self.wait(release)
                    kwargs["control"].check()
            return self.respond_two(*args, **kwargs)
        error = []
        def run():
            try: flow.run()
            except engine.Paused: paused.set()
            except BaseException as failure: error.append(failure)
        with patch("openai_api.respond", side_effect=respond):
            thread = Thread(target=run, daemon=True)
            thread.start()
            self.wait(blocked)
            from time import monotonic, sleep
            end = monotonic() + 5
            while monotonic() < end and flow.state["units"]["A"]["status"] != "pass": sleep(.02)
            self.assertEqual(flow.state["units"]["A"]["status"], "pass")
            job.pause()
            self.wait(paused)
            release.set()
            thread.join(2)
        self.assertEqual(error, [])
        job.finish("paused", "test paused")
        restored = self.restore(job)
        again = review.ReviewFlow(restored, "worker-1", flow.input, 10000)
        self.calls.clear()
        with patch("openai_api.respond", side_effect=self.respond_two): result = again.run()
        self.assertEqual(result["verdict"], "accept")
        self.assertEqual([p["unit"]["id"] for i, p in self.calls if i == review.UNIT_VERIFIER], ["B"])
        self.assertEqual(sum(i == review.REVIEW_PLAN for i, _ in self.calls), 0)

    def test_api_adaptive_mode_does_not_blindly_double_budget(self):
        incomplete = {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}, "usage": {"output_tokens": 8000}}
        with patch("openai_api.request", return_value=incomplete) as request:
            with self.assertRaises(openai_api.Incomplete) as caught:
                openai_api.respond("fake", "https://example.com/v1", {"model": "fake"}, "check", {}, limit=8000, retry_incomplete=False)
        self.assertEqual(request.call_count, 1)
        self.assertEqual(caught.exception.limit, 8000)

    def test_api_honors_explicit_provider_cap_for_verifier_requests(self):
        completed = {"status": "completed", "usage": {"output_tokens": 10},
            "output": [{"type": "message", "content": [{"type": "output_text", "text": "{}"}]}]}
        with patch("openai_api.request", side_effect=[openai_api.APIError("max_output_tokens must be at most 4096", 400), completed]) as request:
            result = openai_api.respond("fake", "https://example.com/v1", {"model": "fake"}, "check", {}, limit=8000, retry_incomplete=False)
        self.assertEqual(request.call_count, 2)
        self.assertEqual(result["_api_output_limit"], 4096)

    def test_explicit_max_effort_is_valid_and_sent_to_the_provider(self):
        completed = {"status": "completed",
                     "output": [{"type": "message", "content": [{"type": "output_text", "text": "{}"}]}]}
        for base in ("https://api.deepseek.com", "https://example.com/v1"):
            with self.subTest(base=base):
                _, roles, key, _, endpoint, _, _ = app.config({
                    "base_url": base, "api_key": "fake-key-12345", "task": "test",
                    "roles": {role: {"model": "fake", "effort": "max"} for role in engine.ROLES},
                })
                with patch("openai_api.request", return_value=completed) as request:
                    openai_api.respond(key, endpoint, roles["worker"], "test", {})
                self.assertEqual(request.call_args.args[3]["reasoning"], {"effort": "max"})

    def test_provider_rejecting_max_does_not_fall_back_to_default_effort(self):
        error = openai_api.APIError("unsupported reasoning effort max", 400)
        with patch("openai_api.request", side_effect=error) as request, self.assertRaises(openai_api.APIError):
            openai_api.respond("fake", "https://example.com/v1", {"model": "fake", "effort": "max"}, "test", {})
        self.assertEqual(request.call_count, 1)

    def test_failed_part_can_be_manually_retried_while_completed_sibling_is_preserved(self):
        job, flow = self.flow()
        bad, completed = True, Event()
        def respond(*args, **kwargs):
            nonlocal bad
            if args[3] == review.UNIT_VERIFIER:
                if args[4]["unit"]["id"] == "A" and bad:
                    bad = False
                    raise openai_api.APIError("transient sub-review failure")
            return self.respond_two(*args, **kwargs)
        result, failures = [], []
        def run():
            try: result.append(flow.run())
            except BaseException as error: failures.append(error)
            finally: completed.set()
        with patch("openai_api.respond", side_effect=respond):
            thread = Thread(target=run, daemon=True)
            thread.start()
            actor = "verifier-worker-1-part-A"
            action = self.wait_retry(job, actor)
            self.assertEqual((action["worker"], action["stage"]), ("worker-1", "verifier"))
            job.request_retry(actor, action["token"])
            self.wait(completed)
            thread.join(2)
        self.assertEqual(failures, [])
        self.assertEqual(result[0]["verdict"], "accept")
        self.assertEqual(sum(i == review.UNIT_VERIFIER and p["unit"]["id"] == "B" for i, p in self.calls), 1)

    def test_invalid_main_review_plan_is_automatically_corrected_before_verifying(self):
        _, flow = self.flow()
        plans = []
        def respond(*args, **kwargs):
            if args[3] == review.REVIEW_PLAN:
                plans.append(args[4])
                if len(plans) == 1:
                    plan = two_units([v["id"] for v in args[4]["source_index"]])
                    plan["units"].pop()
                    return plan
                self.assertEqual(sum(i == review.UNIT_VERIFIER for i, _ in self.calls), 0)
            return self.respond_two(*args, **kwargs)
        with patch("openai_api.respond", side_effect=respond):
            result = flow.run()
        self.assertEqual(len(plans), 2)
        self.assertIn("validation_error", plans[1]["output_recovery"])
        self.assertEqual(result["verdict"], "accept")

    def test_partial_acceptance_is_distinct_from_project_completion(self):
        _, flow = self.flow()
        def respond(*args, **kwargs):
            result = self.respond_two(*args, **kwargs)
            if args[3] == review.OVERALL_VERIFIER: result["target_met"] = True
            return result
        with patch("openai_api.respond", side_effect=respond): result = flow.run()
        self.assertEqual(result["verdict"], "accept")
        self.assertFalse(result["target_met"])

    def test_legacy_model_claim_of_overall_review_cannot_skip_the_new_pipeline(self):
        job, flow = self.flow()
        slot = job.recovery["workers"]["worker-1"]
        slot["verdict_response"] = {"verdict": "accept", "target_met": False, "feedback": "legacy response",
                                    "verification": {"overall_reviewed": True}}
        job.checkpoint()
        with patch("openai_api.respond", side_effect=self.respond_two): job.run()
        self.assertEqual(job.state["status"], "inconclusive")
        self.assertEqual(sum(i == review.REVIEW_PLAN for i, _ in self.calls), 1)
        self.assertEqual(sum(i == review.OVERALL_VERIFIER for i, _ in self.calls), 1)
        self.assertEqual(len(job.state["facts"]), 1)

    def test_legacy_depth_limit_raises_request_budget_without_losing_reports(self):
        job, flow = self.flow()
        flow.add_plan(review.normalize_plan(two_units(list(flow.source)), set(flow.source), 10000))
        flow.state['units']['A'].update(status='exhausted', depth=2, output_tokens=2048, effective_cap=2048)
        flow.state['units']['B'].update(status='pass', report={'feedback': 'kept'})
        flow.refine('A')
        self.assertEqual(flow.state['units']['A']['status'], 'pending')
        self.assertEqual(flow.state['units']['A']['output_tokens'], 30000)  # straight to the ceiling
        self.assertEqual(flow.state['units']['B']['report'], {'feedback': 'kept'})
        self.assertEqual(flow.state['refinements'], 0)
        with patch('openai_api.respond', side_effect=self.respond_two): result = flow.run()
        self.assertEqual(result['verdict'], 'accept')
        self.assertFalse(any(i == review.REVIEW_PLAN for i, _ in self.calls))

    def test_units_request_the_full_ceiling_and_a_cut_refines_rather_than_escalates(self):
        _, flow = self.flow()
        attempts = []
        cut = {"done": False}
        def respond(*args, **kwargs):
            if args[3] == review.UNIT_VERIFIER and args[4]['unit']['id'] == 'A':
                attempts.append((args[4]['unit']['mode'], args[6]))
                if args[4]['unit']['mode'] == 'check' and not cut['done']:
                    cut['done'] = True
                    raise openai_api.Incomplete('max_output_tokens', {'output_tokens': args[6]}, args[6])
            return self.respond_two(*args, **kwargs)
        with patch('openai_api.respond', side_effect=respond): result = flow.run()
        self.assertEqual(attempts[0], ('check', 30000))            # the ceiling from the first request
        self.assertTrue(all(budget == 30000 for _, budget in attempts))  # never escalated beyond it
        self.assertEqual(flow.state['refinements'], 1)             # a cut at the ceiling means: split
        self.assertEqual(flow.state['units']['A']['mode'], 'join')
        self.assertEqual(result['verdict'], 'accept')

    def test_saved_pending_units_move_straight_to_the_full_ceiling(self):
        job, flow = self.flow()
        plan = review.normalize_plan(two_units(list(flow.source)), set(flow.source), flow.cap)
        flow.state.update(plan=plan, obligations=plan["obligations"], units={
            "A": {**plan["units"]["A"], "status": "exhausted", "depth": 0, "mode": "check",
                  "output_tokens": 9000, "provider_cap": flow.cap, "effective_cap": flow.cap,
                  "report": {"verdict": "undetermined"}},
            "B": {**plan["units"]["B"], "status": "pass", "depth": 0, "mode": "check",
                  "report": {"verdict": "accept", "feedback": "preserved evidence"}},
        })
        completed = deepcopy(flow.state["units"]["B"])
        flow.save()
        for _ in range(2):
            restored = review.ReviewFlow(job, flow.worker, flow.input, flow.cap)
            self.assertEqual(restored.state["units"]["A"]["planned_output_tokens"], 8000)
            self.assertEqual(restored.state["units"]["A"]["output_tokens"], 30000)
            self.assertEqual(restored.state["units"]["A"]["status"], "pending")
            self.assertEqual(restored.state["units"]["B"], completed)
            self.assertEqual(restored.cap, 10000)

    def test_explicit_model_split_request_is_not_replaced_by_budget_growth(self):
        _, flow = self.flow()
        flow.add_plan(review.normalize_plan(two_units(list(flow.source)), set(flow.source), 10000))
        flow.state['units']['A'].update(status='exhausted', report={'needs_split': True})
        with patch('openai_api.respond', side_effect=self.respond_two): flow.refine('A')
        self.assertEqual(flow.state['units']['A']['mode'], 'join')
        self.assertEqual(flow.state['refinements'], 1)

    def test_explicit_lower_provider_cap_is_not_treated_as_small_request(self):
        _, flow = self.flow()
        flow.add_plan(review.normalize_plan(two_units(list(flow.source)), set(flow.source), 10000))
        with patch('openai_api.respond', side_effect=openai_api.Incomplete('max_output_tokens', {'output_tokens':4096},4096)):
            result = flow.check_unit('A')
        self.assertEqual(result['provider_cap'],4096)
        flow.state['units']['A'].update(result)
        raw = two_units(flow.state['units']['A']['source_refs'])
        for unit in raw['units']: unit.update(output_tokens=4096, estimated_output_tokens=2000)
        plan = review.normalize_plan(raw, set(flow.state['units']['A']['source_refs']),4096)
        with patch.object(flow,'plan',return_value=plan): flow.refine('A')
        self.assertEqual(flow.state['units']['A']['output_tokens'],4096)
        self.assertEqual(flow.state['units']['A']['mode'],'join')

    def test_refinement_reuses_external_prerequisite_and_keeps_join_and_whole_gate(self):
        job, flow = self.flow()
        base = two_units(list(flow.source), dependent=True)
        flow.add_plan(review.normalize_plan(base,set(flow.source),10000))
        flow.state['units']['A'].update(status='pass',report={'feedback':'existing verified setup'})
        flow.state['units']['B'].update(status='exhausted', report={'needs_split':True})
        original = deepcopy(flow.state['units']['A'])
        def respond(*args,**kwargs):
            if args[3] == review.REVIEW_PLAN:
                self.assertIn('A',args[4]['external_dependencies'])
                self.assertNotIn('B',args[4]['external_dependencies'])
                plan = two_units([v['id'] for v in args[4]['source_index']]+['L2'])
                # One source can support multiple explicit obligations.
                for goal in plan['obligations']: goal['source_refs']=['L2']
                for unit in plan['units']: unit['source_refs']=['L2']
                plan['units'][0]['id']='C';plan['units'][0]['depends_on']=['A']
                plan['units'][1]['id']='D';plan['units'][1]['depends_on']=['C','A']
                return plan
            return self.fake(*args,**kwargs)
        with patch('openai_api.respond',side_effect=respond):
            flow.refine('B')
            self.assertEqual(flow.state['units']['r1_C']['depends_on'],['A'])
            self.assertEqual(flow.state['units']['r1_D']['depends_on'],['A','r1_C'])
            self.assertEqual(flow.state['units']['B']['depends_on'],['A','r1_C','r1_D'])
            result=flow.run()
        self.assertEqual(flow.state['units']['A'],original)
        self.assertEqual(result['verdict'],'accept')
        self.assertEqual(sum(i == review.OVERALL_VERIFIER for i,_ in self.calls),1)
        graph=job.snapshot(0)['verification_graphs']['worker-1']
        self.assertEqual(graph['units']['B']['mode'],'join')
        self.assertNotIn('private worker continuation',json.dumps(graph))

    def test_parent_and_dependent_join_are_not_legal_external_prerequisites(self):
        _, flow = self.flow()
        flow.add_plan(review.normalize_plan(two_units(list(flow.source),dependent=True),set(flow.source),10000))
        self.assertEqual(flow.external_units(flow.state['units']['A']),{})
        raw=two_units(list(flow.source))
        raw['units'][0]['depends_on']=['BANNED']
        with self.assertRaises(ValueError): review.normalize_plan(raw,set(flow.source),10000,{'OTHER':{}})
        raw['units'][0]['depends_on']=['B']
        raw['units'][1]['depends_on']=['A']
        with self.assertRaises(ValueError): review.normalize_plan(raw,set(flow.source),10000,{'EXTERNAL':{}})

    def test_merged_cycle_rejection_does_not_partially_mutate_saved_graph(self):
        _, flow=self.flow()
        flow.add_plan(review.normalize_plan(two_units(list(flow.source)),set(flow.source),10000))
        flow.state['units']['A'].update(status='exhausted',report={'needs_split':True})
        original=deepcopy(flow.state)
        plan=review.normalize_plan(two_units(list(flow.source)),set(flow.source),10000)
        # Deliberately bypass the normalizer to exercise the final merge guard.
        plan['units']['A']['depends_on']=['A']
        with patch.object(flow,'plan',return_value=plan):
            with self.assertRaises(ValueError):flow.refine('A')
        self.assertEqual(flow.state,original)

    def test_schema_repair_handles_stray_feedback_without_repeating_siblings(self):
        job,flow=self.flow()
        calls=[]
        def respond(*args,**kwargs):
            raw=self.respond_two(*args,**kwargs)
            if args[3].startswith(review.UNIT_VERIFIER):
                calls.append(args[4])
                if args[4]['unit']['id']=='A' and 'format_repair' not in args[4]:
                    raw['findings'] += ['feedback','']
                    raw.pop('feedback')
                if 'format_repair' in args[4]:
                    self.assertIn('列表元素数',args[4]['format_repair']['validation_error'])
                    self.assertNotIn('private worker continuation',json.dumps(args[4]))
            return raw
        with patch('openai_api.respond',side_effect=respond): result=flow.run()
        self.assertEqual(result['verdict'],'accept')
        self.assertEqual(sum('format_repair' in p for p in calls),1)
        self.assertEqual(sum(p['unit']['id']=='B' for p in calls),1)
        self.assertEqual(job.recovery.get('retry_failures',{}),{})

    def test_wrong_obligation_ids_are_reissued_to_verifier_not_silently_remapped(self):
        _,flow=self.flow()
        def respond(*args,**kwargs):
            raw=self.respond_two(*args,**kwargs)
            if args[3].startswith(review.UNIT_VERIFIER) and args[4]['unit']['id']=='A':
                if 'format_repair' not in args[4]: raw['findings'][0]['obligation_id']='O_value_extras'
                else: self.assertEqual(args[4]['format_repair']['original_report']['findings'][0]['obligation_id'],'O_value_extras')
            return raw
        with patch('openai_api.respond',side_effect=respond): result=flow.run()
        self.assertEqual(result['verdict'],'accept')
        self.assertEqual(flow.state['units']['A']['report']['findings'][0]['obligation_id'],'O1')

    def test_sub_review_rebuilds_its_report_after_repeated_format_failures(self):
        job, flow = self.flow()
        calls = []
        def respond(*args,**kwargs):
            raw = self.respond_two(*args, **kwargs)
            if args[3].startswith(review.UNIT_VERIFIER) and args[4]['unit']['id'] == 'A':
                calls.append(args[3])
                if len(calls) <= 3:
                    raw['findings'] = []
            return raw
        with patch('openai_api.respond', side_effect=respond):
            result = flow.run()
        self.assertEqual(result['verdict'], 'accept')
        self.assertEqual(len(calls), 4)
        self.assertIn('从分项原文', calls[-1])
        self.assertFalse(job.retry_catalog())

    def test_resumed_format_repair_keeps_original_verdict_and_existing_evidence(self):
        _,flow=self.flow()
        flow.add_plan(review.normalize_plan(two_units(list(flow.source)),set(flow.source),10000))
        unit=flow.state['units']['A']
        identity=review.digest({'submission':flow.state['identity'],'question':unit['question'],'goals':unit['obligation_ids'],'mode':unit['mode'],'dependencies':{}})
        unit['format_recovery']={'identity':identity,'raw':{'verdict':'repair','checked_obligations':['O1'],'findings':[]},'attempts':0,'pending':True,'original_verdict':'repair'}
        seen=[]
        def respond(*args,**kwargs):
            seen.append(args[4]);raw=self.fake(*args,**kwargs)
            raw.update(verdict='repair',feedback='original mathematical objection retained')
            return raw
        with patch('openai_api.respond',side_effect=respond): result=flow.check_unit('A')
        self.assertEqual(len(seen),1)
        self.assertIn('format_repair',seen[0])
        self.assertEqual(result['status'],'repair')

    def test_format_repair_cannot_upgrade_an_original_rejection(self):
        _,flow=self.flow();count=0
        def respond(*args,**kwargs):
            nonlocal count
            raw=self.respond_two(*args,**kwargs)
            if args[3].startswith(review.UNIT_VERIFIER) and args[4]['unit']['id']=='A':
                count+=1
                if count==1:raw.update(verdict='repair',findings=[])
                elif count==2:raw['verdict']='accept'
                else:raw['verdict']='repair'
            return raw
        with patch('openai_api.respond',side_effect=respond):result=flow.run()
        self.assertEqual(count,3)
        self.assertEqual(result['verdict'],'repair')
        self.assertEqual(flow.state['units']['A']['status'],'repair')

    def test_user_disabled_routes_are_not_rescheduled_after_resume(self):
        job=self.job(count=2)
        job.recovery['disabled_workers']=['worker-1']
        job.checkpoint()
        job.finish('paused','saved')
        restored=self.restore(job)
        with patch('openai_api.respond',side_effect=self.fake): restored.run()
        workers=[p['worker']['id'] if 'worker' in p else None for i,p in self.calls if i==engine.WORKER]
        self.assertEqual(restored.state['worker_rounds'].get('worker-1'),None)
        self.assertEqual(restored.state['worker_rounds']['worker-2'],1)
