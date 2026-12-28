"""Durable pause/resume tests. All model and paper operations are local fakes."""
import json
from pathlib import Path
import sys
import tempfile
from threading import Event, Thread
from time import monotonic, sleep
import unittest
from unittest.mock import patch
from urllib.request import Request, build_opener, ProxyHandler

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import engine
import app
import openai_api
import verification


ROLES = {role: {"model": "fake", "effort": "high"} for role in engine.ROLES}
PLAN = {"mode": "parallel", "target": "test", "routes": [{"title": "one", "assignment": "test"}]}
REPLY = {"scope": "partial", "dependencies": [], "statement": "result", "argument": "proof",
         "private_note": "private worker continuation"}
ACCEPT = {"verdict": "accept", "target_met": False, "feedback": "checked"}
REPAIR = {"verdict": "repair", "target_met": False, "feedback": "repair the sign", "rework": "repair"}


def publication(job, **kwargs):
    (job.path / "paper.tex").write_text("fake paper", encoding="utf-8")
    (job.path / "paper.pdf").write_bytes(b"fake PDF")
    return {"review_passed": True}


class LocalJobTestCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.paper = patch("paper.write_paper", side_effect=publication)
        self.paper.start()
        self.calls = []

    def tearDown(self):
        self.paper.stop()
        self.temp.cleanup()

    def job(self, count=1):
        job = engine.Job(self.root, "# Test", ROLES, "fake-key-12345", 1, "https://example.com/v1")
        plan = {**PLAN, "routes": [{"title": str(i), "assignment": "test"} for i in range(count)]}
        job.update(plan=plan, literature={"papers": []})
        job.checkpoint(phase="research")
        return job

    def fake(self, key, base, setting, instructions, payload, *args, **kwargs):
        if kwargs.get("before_request"):
            kwargs["before_request"]()
        instructions = next((base for base in (engine.WORKER, engine.VERIFIER, engine.PLANNER, engine.CURATOR, verification.REVIEW_PLAN, verification.UNIT_VERIFIER)
                             if instructions.startswith(base)), instructions)
        self.calls.append((instructions, payload))
        if instructions == engine.WORKER:
            return dict(REPLY)
        if instructions == engine.VERIFIER:
            self.assertNotIn("private_note", json.dumps(payload))
            self.assertNotIn("private worker continuation", json.dumps(payload))
            return {**ACCEPT, "checked_obligations": [g["id"] for g in payload.get("obligations", [])],
                    "checks": {k: True for k in ("coverage_complete", "assumptions_checked", "dependency_chain_checked", "composition_checked", "scope_checked")}}
        if instructions == verification.GAP_REVIEWER:
            return {"assessments": [{"unit_id": key, "decision": "unresolved", "source_refs": [],
                                     "feedback": "reserve the objection for the full review"}
                                    for key in payload["gap_candidates"]], "reusable_units": []}
        if instructions == verification.REVIEW_PLAN:
            refs = [s["id"] for s in payload["source_index"]]
            return {"rationale": "small proof, one focused check is enough", "obligations": [
                {"id": "O1", "claim": "test claim", "source_refs": refs, "assumptions": []}], "units": [
                {"id": "U1", "title": "test check", "question": "verify test claim", "obligation_ids": ["O1"],
                 "source_refs": refs, "depends_on": [], "estimated_output_tokens": 3000, "output_tokens": 8000}]}
        if instructions == verification.UNIT_VERIFIER:
            goals = payload["unit"]["obligation_ids"]
            return {"verdict": "accept", "checked_obligations": goals, "feedback": "local identity checked",
                    "findings": [{"obligation_id": key, "evidence": "recomputed the stated identity with its assumptions"} for key in goals], "needs_split": False}
        if instructions == engine.PLANNER:
            return json.loads(json.dumps(PLAN))
        return {"summary": "curated", "dead_ends": [], "next_steps": []}

    def restore(self, job):
        return engine.Job.restore(job.path, engine.read_json(job.path / "settings.json"), "fake-key-12345", None)

    def run_thread(self, job):
        t = Thread(target=job.run, daemon=True)
        t.start()
        return t

    def wait(self, event):
        self.assertTrue(event.wait(5), "operation did not reach expected checkpoint")

    def wait_retry(self, job, actor):
        end = monotonic() + 5
        while monotonic() < end:
            action = job.snapshot(0)["retry_actions"].get(actor)
            if action and action.get("available"):
                return action
            sleep(.02)
        self.fail(f"{actor} did not reach manual retry state: {job.state['status']}")

class ResumeTests(LocalJobTestCase):
    def test_guidance_waits_for_each_route_next_round_across_restore(self):
        job = self.job(count=2)
        job.update(status="running")

        def begin(target, actor, number):
            worker = {"id": actor, "title": actor, "assignment": "test"}
            target.recovery["workers"].pop(actor, None)
            target.save_worker(worker, stage="worker", round=number, attempt=1, facts={})
            return target.guidance_for_round(actor, number)

        self.assertEqual(begin(job, "worker-1", 1), [])
        self.assertEqual(begin(job, "worker-2", 2), [])
        for kind, text in (("clue", "verify this relation"), ("information", "adopt lemma A"),
                           ("suggestion", "try a local expansion"), ("direction", "switch to a contradiction")):
            job.add_user_guidance(kind, text)
        self.assertEqual(job.guidance_for_round("worker-1", 1), [])
        job.finish("paused", "saved")

        restored = self.restore(job)
        first = begin(restored, "worker-1", 2)
        self.assertEqual([hint["type"] for hint in first], list(engine.GUIDANCE_TYPES))
        self.assertEqual(restored.guidance_for_round("worker-2", 2), [])
        self.assertEqual(begin(restored, "worker-2", 3), first)
        self.assertEqual([hint["type"] for hint in begin(restored, "worker-1", 3)], ["information", "direction"])
        self.assertEqual(restored.snapshot(0)["user_guidance"][0]["worker_rounds"], {"worker-1": 2, "worker-2": 3})

    def test_user_information_remains_an_explicit_premise_in_review_and_paper(self):
        from paper import result_package

        job = self.job()
        job.update(status="running")
        job.add_user_guidance("information", "Lemma A holds on the declared domain.")

        def respond(*args, **kwargs):
            raw = self.fake(*args, **kwargs)
            instruction, payload = args[3:5]
            if instruction.startswith(engine.WORKER):
                self.assertIn(engine.WORKER_GUIDANCE, instruction)
                self.assertEqual(payload["user_guidance"][0]["id"], "H-1")
                raw.update(dependencies=["H-1"], guidance_feedback="used Lemma A")
            if instruction.startswith((verification.REVIEW_PLAN, verification.UNIT_VERIFIER, engine.VERIFIER)):
                self.assertIn(verification.USER_PREMISE_POLICY, instruction)
                self.assertEqual(payload["user_premises"][0]["id"], "H-1")
                self.assertEqual(payload["accepted_dependencies"], [])
            return raw

        with patch("openai_api.respond", side_effect=respond):
            job.run()
        self.assertEqual(job.state["status"], "inconclusive")
        facts = job.state["facts"]
        self.assertEqual([item["id"] for item in facts], ["F-1-worker-1"])
        self.assertEqual(facts[0]["dependencies"], ["H-1"])
        self.assertEqual(result_package(facts, None)[0]["user_premises"][0]["statement"],
                         "Lemma A holds on the declared domain.")

    def test_worker_receives_fact_index_while_verifier_keeps_full_arguments(self):
        job = self.job()
        job.update(status="running")
        fact = {"id": "F-1-worker-1", "scope": "partial", "statement": "established lemma",
                "argument": "the full archived argument text", "dependencies": [],
                "submission_id": "S-1-worker-1", "review": "checked"}
        job.update(facts=[fact])

        def respond(*args, **kwargs):
            instruction, payload = args[3:5]
            if instruction.startswith(engine.WORKER):
                self.calls.append((instruction, payload))
            return self.fake(*args, **kwargs)

        with patch("openai_api.respond", side_effect=respond):
            job.run()
        self.assertEqual(job.state["status"], "inconclusive")
        payload = next(p for i, p in self.calls if i == engine.WORKER)
        indexed = payload["accepted_facts"]
        self.assertEqual(len(indexed), 1)
        self.assertEqual(indexed[0]["id"], "F-1-worker-1")
        self.assertEqual(indexed[0]["statement"], "established lemma")
        self.assertEqual(indexed[0]["dependencies"], [])
        self.assertNotIn("argument", indexed[0])          # statements only in the worker context
        self.assertNotIn("the full archived argument text", json.dumps(payload))
        # The archived argument still reaches the verifier through its dependency closure.
        self.assertIn("the full archived argument text", json.dumps(job.state["facts"]))

    def test_second_service_cannot_listen_on_the_same_port(self):
        with app.Workshop(0, self.root) as first:
            with self.assertRaises(OSError):
                with app.Workshop(first.server_port, self.root):
                    self.fail("A second service must not share the existing listener")

    def test_pause_worker_then_restart_only_verifier(self):
        job = self.job()
        entered, release = Event(), Event()
        def respond(*args, **kwargs):
            if args[3] == engine.WORKER:
                entered.set()
                self.wait(release)
            return self.fake(*args, **kwargs)
        # A call that already began is allowed to finish despite a pending pause.
        def live(*args, **kwargs):
            kwargs.pop("before_request", None)
            return respond(*args, **kwargs)
        with patch("openai_api.respond", side_effect=live):
            t = self.run_thread(job)
            self.wait(entered)
            job.pause(mode="finish")
            self.assertEqual(job.state["status"], "pausing")
            self.assertFalse(job.finished.is_set())
            release.set()
            t.join(5)
        self.assertTrue(job.finished.is_set())
        self.assertEqual(job.state["status"], "paused")
        self.assertEqual(job.recovery["workers"]["worker-1"]["stage"], "verifier")
        self.assertEqual(sum(i == engine.VERIFIER for i, _ in self.calls), 0)
        restored = self.restore(job)
        with patch("openai_api.respond", side_effect=self.fake):
            restored.run()
        self.assertEqual(restored.state["status"], "inconclusive")
        self.assertEqual(restored.id, job.id)
        self.assertEqual(sum(i == engine.WORKER for i, _ in self.calls), 1)
        self.assertEqual(len(restored.state["facts"]), 1)
        self.assertEqual(restored.state["worker_rounds"], {"worker-1": 1})

    def test_pause_during_verifier_commits_review_without_duplicate_fact(self):
        job = self.job()
        entered, release = Event(), Event()
        def respond(*args, **kwargs):
            kwargs.pop("before_request", None)
            if args[3] == engine.VERIFIER:
                entered.set()
                self.wait(release)
            return self.fake(*args, **kwargs)
        with patch("openai_api.respond", side_effect=respond):
            t = self.run_thread(job)
            self.wait(entered)
            job.pause(mode="finish")
            release.set()
            t.join(5)
        self.assertEqual(job.state["status"], "paused")
        self.assertEqual(len(job.state["facts"]), 1)
        restored = self.restore(job)
        with patch("openai_api.respond", side_effect=self.fake):
            restored.run()
        self.assertEqual(restored.state["status"], "inconclusive")
        self.assertEqual(len(restored.state["facts"]), 1)
        self.assertEqual(sum(i == engine.VERIFIER for i, _ in self.calls), 1)

    def test_pause_after_repair_resumes_same_round_second_attempt(self):
        job = self.job()
        def respond(*args, **kwargs):
            result = self.fake(*args, **kwargs)
            if args[3] == engine.VERIFIER:
                job.pause(mode="finish")
                return dict(REPAIR)
            return result
        with patch("openai_api.respond", side_effect=respond):
            job.run()
        slot = job.recovery["workers"]["worker-1"]
        self.assertEqual((job.state["status"], slot["attempt"], slot["mode"]), ("paused", 2, "repair"))
        restored = self.restore(job)
        with patch("openai_api.respond", side_effect=self.fake):
            restored.run()
        workers = [p for i, p in self.calls if i == engine.WORKER]
        self.assertEqual(workers[-1]["rework"], {"attempt": 2, "mode": "repair", "previous_submission_id": "S-1-worker-1"})
        self.assertEqual(workers[-1]["own_feedback"], "repair the sign")
        self.assertEqual(restored.state["facts"][0]["id"], "F-1-worker-1-a2")

    def test_verifier_error_resume_reuses_submission(self):
        job = self.job()
        def fail(*args, **kwargs):
            if args[3] == engine.VERIFIER:
                raise openai_api.APIError("verifier service unavailable")
            return self.fake(*args, **kwargs)
        with patch("openai_api.respond", side_effect=fail):
            thread = self.run_thread(job)
            self.wait_retry(job, "verifier-worker-1")
            job.pause(mode="finish")
            thread.join(5)
        self.assertEqual(job.state["status"], "paused")
        restored = self.restore(job)
        with patch("openai_api.respond", side_effect=self.fake):
            restored.run()
        self.assertEqual(restored.state["status"], "inconclusive")
        self.assertEqual(sum(i == engine.WORKER for i, _ in self.calls), 1)

    def test_invalid_worker_output_persisted_and_automatically_repaired_after_resume(self):
        job = self.job()
        repairing = Event()
        def invalid(*args, **kwargs):
            result = self.fake(*args, **kwargs)
            if args[3] != engine.WORKER:
                return result
            if "output_recovery" in args[4]:
                repairing.set()
                job.pause(mode="finish")
                job.pause_boundary()
            return {**result, "dependencies": ["nonexistent"]}
        with patch("openai_api.respond", side_effect=invalid):
            thread = self.run_thread(job)
            self.wait(repairing)
            thread.join(5)
        self.assertEqual(job.state["status"], "paused")
        self.assertEqual(job.recovery["workers"]["worker-1"]["raw_response"]["dependencies"], ["nonexistent"])
        restored = self.restore(job)
        with patch("openai_api.respond", side_effect=self.fake):
            restored.run()
        self.assertEqual(restored.state["status"], "inconclusive")
        workers = [p for i, p in self.calls if i == engine.WORKER]
        self.assertIn("依赖", workers[-1]["output_recovery"]["validation_error"])

    def test_pause_waits_for_both_workers(self):
        job = self.job(count=2)
        entered = [Event(), Event()]
        release = [Event(), Event()]
        def respond(*args, **kwargs):
            kwargs.pop("before_request", None)
            if args[3] == engine.WORKER:
                # Each worker has a separate private assignment JSON sender.
                i = 0 if args[4]["assignment"].endswith("zero") else 1
                entered[i].set()
                self.wait(release[i])
            return self.fake(*args, **kwargs)
        job.state["plan"]["routes"][0]["assignment"] = "zero"
        with patch("openai_api.respond", side_effect=respond):
            t = self.run_thread(job)
            for e in entered: self.wait(e)
            job.pause(mode="finish")
            release[0].set()
            self.assertFalse(job.finished.wait(.15))
            release[1].set()
            t.join(5)
        self.assertEqual(job.state["status"], "paused")
        self.assertTrue(job.finished.is_set())
        self.assertEqual({s["stage"] for s in job.recovery["workers"].values()}, {"verifier"})

    def test_independent_rounds_survive_pause_and_restart(self):
        job = self.job(count=2)
        job.max_rounds = 2
        settings = engine.read_json(job.path / "settings.json")
        engine.atomic_json(job.path / "settings.json", {**settings, "max_rounds": 2})
        job.state["plan"]["routes"][0]["assignment"] = "slow"
        entered = [Event(), Event()]
        release = Event()
        def respond(*args, **kwargs):
            kwargs.pop("before_request", None)
            if args[3] == engine.WORKER:
                p = args[4]
                if p["assignment"] == "slow" and p["round"] == 1:
                    entered[0].set()
                    self.wait(release)
                elif p["assignment"] != "slow" and p["round"] == 2:
                    entered[1].set()
                    self.wait(release)
            return self.fake(*args, **kwargs)
        with patch("openai_api.respond", side_effect=respond):
            t = self.run_thread(job)
            for e in entered: self.wait(e)
            job.pause(mode="finish")
            release.set()
            t.join(5)
        self.assertEqual(job.state["worker_rounds"], {"worker-1": 1, "worker-2": 2})
        self.assertEqual(job.state["status"], "paused")
        restored = self.restore(job)
        with patch("openai_api.respond", side_effect=self.fake): restored.run()
        self.assertEqual(restored.state["worker_rounds"], {"worker-1": 2, "worker-2": 2})
        self.assertEqual(len(restored.state["facts"]), 4)
        self.assertEqual(sum(i == engine.WORKER for i, _ in self.calls), 4)

    def test_legacy_pending_submission_resumes_without_worker_recompute(self):
        job = self.job()
        actor = "worker-1"
        job.mail("main", actor, "assignment", {"round": 2, "accepted_facts": [],
            "own_note": "old private note", "own_feedback": "", "own_previous_submission": None})
        candidate = {k: v for k, v in REPLY.items() if k != "private_note"}
        candidate["id"] = "S-2-worker-1"
        job.mail(actor, "verifier-worker-1", "submission", {"candidate": candidate})
        (job.path / "resume.json").unlink()
        job.finish("failed", "old verifier error")
        restored = self.restore(job)
        with patch("openai_api.respond", side_effect=self.fake): restored.run()
        self.assertEqual(sum(i == engine.WORKER for i, _ in self.calls), 0)
        self.assertEqual(restored.state["facts"][0]["submission_id"], "S-2-worker-1")
        self.assertEqual(restored.state["status"], "inconclusive")

    def test_pause_blocks_token_budget_retry(self):
        job = self.job()
        def request(*args, **kwargs):
            job.pause(mode="finish")
            return {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"},
                    "usage": {"output_tokens": 38000}}
        with patch("openai_api.request", side_effect=request) as mocked:
            with self.assertRaises(engine.Paused):
                job.ask("verifier", engine.VERIFIER, {"candidate": {}}, actor="verifier-worker-1", limit=38000)
        self.assertEqual(mocked.call_count, 1)

    def test_pause_planning_preserves_plan(self):
        job = engine.Job(self.root, "# Test", ROLES, "fake-key-12345", 1, "https://example.com/v1")
        def respond(*args, **kwargs):
            result = self.fake(*args, **kwargs)
            if args[3] == engine.PLANNER: job.pause(mode="finish")
            return result
        with patch("openai_api.respond", side_effect=respond):
            job.run()
        self.assertEqual(job.recovery["phase"], "literature")
        restored = self.restore(job)
        with patch("openai_api.respond", side_effect=self.fake), patch("literature.research", return_value={"papers": []}):
            restored.run()
        self.assertEqual(sum(i == engine.PLANNER for i, _ in self.calls), 1)
        self.assertEqual(restored.state["status"], "inconclusive")

    def test_completed_phase_call_replayed_without_api_and_keeps_private_cache(self):
        job = self.job()
        with patch("openai_api.respond", side_effect=self.fake):
            a = job.ask("paper", "draft", {"x": 1}, actor="paper-section-1")
            job.pause_requested.set()
            b = job.ask("paper", "draft", {"x": 1}, actor="paper-section-1")
            self.assertEqual(a, b)
            with self.assertRaises(engine.Paused):
                job.ask("paper", "draft", {"x": 2}, actor="paper-section-1")
        self.assertEqual(len(self.calls), 1)
        self.assertNotIn("recovery", job.snapshot(0))
        self.assertNotIn("private worker continuation", json.dumps(job.snapshot(0)))

    def test_server_restart_marks_interrupted_run_resumable_and_protects_active(self):
        job = self.job()
        job.update(status="running")
        with app.Workshop(0, self.root) as server:
            state = server.get_state(job.id)
            self.assertEqual(state["status"], "paused")
            self.assertTrue(state["resumable"])
            server.jobs[job.id] = job
            with self.assertRaises(ValueError): server.resume(job.id, {})
            result = server.delete_runs([job.id])
            self.assertFalse(result["deleted"])

    def test_history_lists_live_run_when_stopped_worker_has_no_candidate(self):
        active = self.job()
        active.update(status="running")
        stopped = self.job()
        stopped.recovery["workers"]["worker-1"] = {"candidate": None}
        stopped.update(status="stopped")
        stopped.finished.set()
        with app.Workshop(0, self.root) as server:
            server.jobs.update({active.id: active, stopped.id: stopped})
            with patch.object(server, "get_state", side_effect=AssertionError("history needs only a summary")):
                entries = {run["id"]: run for run in server.history()}
            self.assertEqual(entries[active.id]["status"], "running")
            self.assertFalse(entries[active.id]["deletable"])
            self.assertTrue(entries[stopped.id]["resumable"])
            self.assertIsNone(server.get_state(stopped.id)["verification_graphs"]["worker-1"]["submission_id"])

    def test_http_pause_then_resume_after_restarting_service(self):
        job = self.job()
        entered, release = Event(), Event()
        def respond(*args, **kwargs):
            kwargs.pop("before_request", None)
            if args[3] == engine.WORKER:
                entered.set()
                self.wait(release)
            return self.fake(*args, **kwargs)
        opener = build_opener(ProxyHandler({}))
        def post(server, action, body):
            url = f"http://127.0.0.1:{server.server_port}/api/runs/{job.id}/{action}"
            req = Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
            with opener.open(req, timeout=5) as response: return json.load(response)
        with app.Workshop(0, self.root) as server, patch("openai_api.respond", side_effect=respond):
            http = Thread(target=server.serve_forever, daemon=True)
            http.start()
            server.jobs[job.id] = job
            run = self.run_thread(job)
            self.wait(entered)
            self.assertTrue(post(server, "pause", {"mode": "finish"})["ok"])
            self.assertFalse(server.get_state(job.id)["resumable"])
            release.set()
            run.join(5)
            self.assertTrue(server.get_state(job.id)["resumable"])
            server.shutdown()
            http.join(5)
        with app.Workshop(0, self.root) as server, patch("openai_api.respond", side_effect=self.fake):
            http = Thread(target=server.serve_forever, daemon=True)
            http.start()
            response = post(server, "resume", {"base_url": "https://example.com/v1", "api_key": "fake-key-12345",
                                                "grants": {"model": "https://example.com/v1"}})
            self.assertEqual(response["id"], job.id)
            self.wait(server.jobs[job.id].finished)
            state = server.get_state(job.id)
            self.assertEqual(state["status"], "inconclusive")
            self.assertEqual(sum(i == engine.WORKER for i, _ in self.calls), 1)
            self.assertNotIn("private worker continuation", json.dumps(state))
            server.shutdown()
            http.join(5)


if __name__ == "__main__":
    unittest.main()
