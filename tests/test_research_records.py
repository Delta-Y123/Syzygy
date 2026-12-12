"""Archived artifacts, review routing, incremental evidence and usage accounting."""
import io
import json
from email.message import Message
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from test_resume import LocalJobTestCase, REPLY, engine, openai_api
from test_verification import two_units
from pause_checkpoint import CallCapture
import research_usage
import verification


def report(kind, summary="checked the calculation", next_step="check the boundary case"):
    return {"kind": kind, "size": "small", "summary": summary, "next_step": next_step}


class ResearchRecordTests(LocalJobTestCase):
    def start_worker(self, job):
        job.update(status="running")
        actor = "worker-1"
        worker = {**job.state["plan"]["routes"][0], "id": actor}
        job.save_worker(worker, stage="worker", round=1, attempt=1, mode="normal", records=[], facts={})
        return worker

    def direct_reply(self, packet):
        sources = [row["id"] for row in packet["source_index"]]
        return {"verdict": "accept", "feedback": "recomputed the whole proof", "checked_sources": sources,
                "checks": {key: True for key in ("coverage_complete", "assumptions_checked",
                           "dependency_chain_checked", "composition_checked", "scope_checked")},
                "findings": [{"source_id": key, "evidence": "recomputed using the stated assumptions"}
                             for key in sources]}

    def test_progress_starts_next_round_then_one_independent_review(self):
        job = self.job()
        job.max_rounds = 2
        job.update(status="running")
        decisions = []

        def respond(key, base, setting, instructions, payload, *args, **kwargs):
            if instructions == engine.WORKER:
                decisions.append(payload["round"])
                if payload["round"] == 1:
                    return {"outcome": "progress", "workload": report("exploration"), "private_note": "continuation"}
                self.assertEqual(payload["previous_progress"]["id"], "R-1-worker-1")
                self.assertIsNone(payload["own_previous_submission"])
                self.assertEqual(payload["accepted_facts"], [])
                return {**REPLY, "outcome": "submission", "workload": report("lemma")}
            if instructions == verification.DIRECT_VERIFIER:
                decisions.append("direct")
                self.assertNotIn("private_note", json.dumps(payload))
                return self.direct_reply(payload)
            self.assertNotIn(instructions, (verification.REVIEW_PLAN, verification.UNIT_VERIFIER))
            return self.fake(key, base, setting, instructions, payload, *args, **kwargs)

        with patch("openai_api.respond", side_effect=respond):
            job.explore(job.state["plan"], job.state["literature"])
        self.assertEqual(decisions, [1, 2, "direct"])
        self.assertEqual([row["id"] for row in job.state["facts"]], ["F-2-worker-1"])
        self.assertEqual(job.state["route_board"]["worker-1"]["last_work"]["route"], "direct")

    def test_incomplete_direct_report_escalates_to_dag(self):
        job = self.job()
        worker = self.start_worker(job)

        def respond(key, base, setting, instructions, payload, *args, **kwargs):
            if instructions == engine.WORKER:
                return {**REPLY, "outcome": "submission", "workload": report("lemma")}
            if instructions == verification.DIRECT_VERIFIER:
                return {**self.direct_reply(payload), "findings": []}
            return self.fake(key, base, setting, instructions, payload, *args, **kwargs)

        with patch("openai_api.respond", side_effect=respond):
            checked = job.step_attempt(worker, 1, job.state["plan"], job.state["literature"], {}, 1, "normal")
        self.assertEqual(checked["review"]["verdict"], "accept")
        self.assertTrue(job.recovery["workers"]["worker-1"]["verification"]["direct_escalated"])
        self.assertIn(verification.OVERALL_VERIFIER, [instructions for instructions, _ in self.calls])

    def test_archived_replay_reaches_its_unit_with_commands_and_no_private_notes(self):
        job = self.job()
        worker = self.start_worker(job)
        old = {"id": "S-2-worker-1-a2", "statement": "candidate", "argument": "own older proof",
               "replay": "assert 2 + 2 == 4", "replay_command": "python replay.py"}
        fact = {**old, "id": "F-82-worker-1", "dependencies": [], "scope": "partial", "argument": "## [P-check]\nx=x"}
        foreign = {**old, "id": "S-2-worker-2-a2"}
        for actor, record in (("worker-1", old), ("worker-2", foreign)):
            job.mail(actor, f"verifier-{actor}", "submission", {"candidate": record})
        replay = "F-82-worker-1:replay"

        def respond(key, base, setting, instructions, payload, *args, **kwargs):
            if instructions == engine.WORKER:
                if not payload.get("records"):
                    self.assertNotIn("assert 2", json.dumps(payload))
                    return {"request_records": [replay, old["id"] + ":argument", foreign["id"], fact["id"] + ":P-check"]}
                self.assertEqual(payload["records"][replay]["replay_command"], "python replay.py")
                self.assertEqual(payload["records"][old["id"] + ":argument"]["argument"], "own older proof")
                self.assertEqual(payload["records"][fact["id"] + ":P-check"]["text"], "## [P-check]\nx=x")
                self.assertIn(foreign["id"], payload["record_errors"])
                return {**REPLY, "outcome": "submission", "workload": report("certificate"),
                        "dependencies": [fact["id"]], "artifact_refs": [replay]}
            if instructions.startswith(verification.REVIEW_PLAN):
                self.assertNotIn("argument", payload["candidate"])
                return two_units([source["id"] for source in payload["source_index"]])
            return self.fake(key, base, setting, instructions, payload, *args, **kwargs)

        with patch("openai_api.respond", side_effect=respond):
            checked = job.step_attempt(worker, 1, job.state["plan"], job.state["literature"],
                                       {fact["id"]: fact}, 1, "normal")
        self.assertEqual(checked["review"]["verdict"], "accept")
        units = {p["unit"]["id"]: json.dumps(p) for i, p in self.calls if i == verification.UNIT_VERIFIER}
        self.assertNotIn("assert 2", units["A"])
        self.assertIn("assert 2", units["B"])
        self.assertIn("python replay.py", units["B"])

    def test_named_unchanged_segment_reused_after_move_and_unit_renumbering(self):
        job = self.job()
        worker = self.start_worker(job)["id"]
        candidate = {"id": "S-1-worker-1", "scope": "partial", "record_format": 1, "statement": "partial",
                     "argument": "## [P-Stable]\nx=x\n## [P-Moving]\ny=y", "dependencies": []}
        packet = {"task": job.task, "candidate": candidate, "accepted_dependencies": []}

        def respond(key, base, setting, instructions, payload, *args, **kwargs):
            if instructions == verification.REVIEW_PLAN:
                plan = two_units(["P-Stable", "claim", "P-Moving"])
                plan["obligations"][0]["source_refs"] = ["P-Stable"]
                plan["obligations"][1]["source_refs"] = ["claim", "P-Moving"]
                for unit, item in zip(plan["units"], plan["obligations"]):
                    unit["source_refs"] = item["source_refs"]
                if payload["candidate"]["id"] != candidate["id"]:
                    plan["units"][0].update(id="Renumbered", title="New label", obligation_ids=["O9"])
                    plan["obligations"][0]["id"] = "O9"
                return plan
            return self.fake(key, base, setting, instructions, payload, *args, **kwargs)

        with patch("openai_api.respond", side_effect=respond):
            self.assertEqual(verification.ReviewFlow(job, worker, packet, 10000).run()["verdict"], "accept")
            self.calls.clear()
            revised = {**candidate, "id": "S-1-worker-1-a2", "statement": "revised partial",
                       "argument": "## [P-Moving]\ny+0=y\n## [P-Stable]\nx=x"}
            outcome = verification.ReviewFlow(job, worker, {**packet, "candidate": revised}, 10000).run()
        self.assertEqual(outcome["verification"]["reused_parts"], 1)
        self.assertEqual([p["unit"]["id"] for i, p in self.calls if i == verification.UNIT_VERIFIER], ["B"])
        whole = next(p for i, p in self.calls if i == verification.OVERALL_VERIFIER)
        reused = whole["unit_reports"]["Renumbered"]
        self.assertEqual(reused["reused_from"]["unit_id"], "A")
        self.assertEqual(reused["report"]["findings"][0]["obligation_id"], "O9")

    def test_usage_counts_gateways_retries_and_compares_equal_input(self):
        path = self.root / "checkpoints" / "verifier-worker-1" / "stream-test.json"
        capture = CallCapture(path, engine.atomic_json, "fake", role="verifier")

        def response(identifier, status, cached, reasoning):
            stream = io.BytesIO(json.dumps({"id": identifier, "status": status,
                "usage": {"input_tokens": 2000, "input_tokens_details": {"cached_tokens": cached},
                          "output_tokens": 500, "output_tokens_details": {"reasoning_tokens": reasoning}},
                "incomplete_details": {"reason": "max_output_tokens"} if status == "incomplete" else None,
            }).encode())
            stream.headers = Message()
            return stream

        base = "https://example.com/v1"
        transport = Mock()
        transport.open.side_effect = [HTTPError(base, 503, "unavailable", Message(), io.BytesIO(b"")),
                                      response("a", "incomplete", 0, 400), response("b", "completed", 1024, 80)]
        with patch("openai_api.opener_for", return_value=transport), patch("openai_api.sleep"):
            for effort in ("high", "medium"):
                openai_api.request("fake", base, "responses", {"model": "fake", "input": "proof",
                    "reasoning": {"effort": effort}, "max_output_tokens": 500},
                    on_event=capture.event, on_usage=capture.request_usage)
        capture.freeze()
        result = research_usage.report([self.root], compare=True)
        high, medium = result["same_input_comparisons"][0]["results"]
        self.assertEqual((high["requests"], high["reported_by"]["output"], high["statuses"]["max_output_tokens"]), (2, 1, 1))
        self.assertEqual(medium["tokens"], {"input": 2000, "cached_input": 1024, "fresh_input": 976,
                                            "output": 500, "reasoning": 80})
