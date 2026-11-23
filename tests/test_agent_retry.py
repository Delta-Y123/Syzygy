"""Manual agent retries use simulated models and temporary run directories."""
import json
from threading import Event, Thread
from unittest.mock import patch
from urllib.request import build_opener, ProxyHandler, Request
from test_resume import LocalJobTestCase, ROLES, PLAN, publication, engine, app, openai_api


class AgentRetryTests(LocalJobTestCase):
    def test_live_verifier_retry_does_not_restart_other_worker_and_deduplicates_aliases(self):
        job = self.job(count=2)
        job.state["plan"]["routes"][0]["assignment"] = "fast"
        slow_entered, slow_release, retry_finished = Event(), Event(), Event()
        attempts = 0
        def respond(*args, **kwargs):
            nonlocal attempts
            result = self.fake(*args, **kwargs)
            if args[3] == engine.WORKER and args[4]["assignment"] != "fast":
                slow_entered.set()
                self.wait(slow_release)
            if args[3] == engine.VERIFIER and args[4]["candidate"]["id"] == "S-1-worker-1":
                attempts += 1
                if attempts == 1: raise openai_api.APIError("temporary verifier failure")
                retry_finished.set()
            return result
        with patch("openai_api.respond", side_effect=respond):
            thread = self.run_thread(job)
            self.wait(slow_entered)
            action = self.wait_retry(job, "verifier-worker-1")
            self.assertEqual(action["token"], job.retry_catalog()["worker-1"]["token"])
            with job.lock:
                self.assertTrue(job.request_retry("verifier-worker-1", action["token"]))
                self.assertFalse(job.request_retry("worker-1", action["token"]))
            self.wait(retry_finished)
            slow_release.set()
            thread.join(5)
        self.assertEqual(job.state["status"], "inconclusive")
        self.assertEqual(attempts, 2)
        self.assertEqual(sum(i == engine.WORKER for i, _ in self.calls), 2)
        self.assertEqual(len(job.state["facts"]), 2)
        self.assertNotIn("verifier-worker-1", job.retry_catalog())

    def test_worker_schema_error_retries_same_attempt_and_retains_next_round_note(self):
        job = self.job()
        job.max_rounds = 2
        bad = True
        def respond(*args, **kwargs):
            nonlocal bad
            result = self.fake(*args, **kwargs)
            if args[3] == engine.WORKER and bad:
                bad = False
                return {**result, "dependencies": ["not-an-accepted-fact"]}
            return result
        with patch("openai_api.respond", side_effect=respond):
            thread = self.run_thread(job)
            thread.join(5)
        self.assertEqual(job.state["status"], "inconclusive")
        requests = [p for i, p in self.calls if i == engine.WORKER]
        self.assertEqual([(p["round"], p["rework"]["attempt"]) for p in requests], [(1, 1), (1, 1), (2, 1)])
        self.assertIn("依赖", requests[1]["output_recovery"]["validation_error"])
        self.assertEqual(requests[2]["own_note"], "private worker continuation")

    def test_stale_token_rejected_after_a_second_failure(self):
        job = self.job()
        def respond(*args, **kwargs):
            if args[3] == engine.VERIFIER: raise openai_api.APIError("still unavailable")
            return self.fake(*args, **kwargs)
        with patch("openai_api.respond", side_effect=respond):
            thread = self.run_thread(job)
            first = self.wait_retry(job, "verifier-worker-1")
            job.request_retry("verifier-worker-1", first["token"])
            from time import monotonic, sleep
            end = monotonic() + 5
            while monotonic() < end:
                second = job.retry_catalog().get("verifier-worker-1", {})
                if second.get("waiting") and second.get("token") != first["token"]: break
                sleep(.02)
            self.assertNotEqual(second["token"], first["token"])
            with self.assertRaises(ValueError): job.request_retry("verifier-worker-1", first["token"])
            job.pause(mode="finish")
            thread.join(5)
        self.assertEqual(job.state["status"], "paused")

    def test_restart_then_retry_only_selected_failed_route(self):
        job = self.job(count=2)
        def fail(*args, **kwargs):
            if args[3] == engine.VERIFIER: raise openai_api.APIError("review unavailable")
            return self.fake(*args, **kwargs)
        with patch("openai_api.respond", side_effect=fail):
            thread = self.run_thread(job)
            self.wait_retry(job, "verifier-worker-1")
            self.wait_retry(job, "verifier-worker-2")
            job.pause(mode="finish")
            thread.join(5)
        action = job.retry_catalog()["verifier-worker-1"]
        restored = engine.Job.restore(job.path, engine.read_json(job.path / "settings.json"), "fake-key-12345", None,
                                      retry_actor="verifier-worker-1", retry_token=action["token"])
        self.calls.clear()
        with patch("openai_api.respond", side_effect=self.fake): restored.run()
        self.assertEqual(restored.state["status"], "inconclusive")
        reviews = [p["candidate"]["id"] for i, p in self.calls if i == engine.VERIFIER]
        self.assertEqual(reviews, ["S-1-worker-1"])
        self.assertEqual(sum(i == engine.WORKER for i, _ in self.calls), 0)
        self.assertEqual(len(restored.state["facts"]), 1)
        self.assertIn("verifier-worker-2", restored.retry_catalog())

    def test_main_invalid_plan_gets_automatic_schema_feedback(self):
        job = engine.Job(self.root, "# Test", ROLES, "fake-key-12345", 1, "https://example.com/v1")
        bad = True
        def respond(*args, **kwargs):
            nonlocal bad
            result = self.fake(*args, **kwargs)
            if args[3] == engine.PLANNER and bad:
                bad = False
                return {"target": "invalid plan"}
            return result
        with patch("openai_api.respond", side_effect=respond), patch("literature.research", return_value={"papers": []}):
            thread = self.run_thread(job)
            thread.join(5)
        self.assertEqual(job.state["status"], "inconclusive")
        plans = [p for i, p in self.calls if i == engine.PLANNER]
        self.assertEqual(len(plans), 2)
        self.assertIn("validation_error", plans[-1]["output_recovery"])

    def test_literature_phase_can_be_manually_retried(self):
        job = self.job()
        job.checkpoint(phase="literature")
        with patch("openai_api.respond", side_effect=self.fake), patch("literature.research", side_effect=[
            openai_api.APIError("search endpoint unavailable"), {"papers": []}]):
            thread = self.run_thread(job)
            action = self.wait_retry(job, "literature")
            job.request_retry("literature", action["token"])
            thread.join(5)
        self.assertEqual(job.state["status"], "inconclusive")

    def test_paper_section_and_paper_verifier_calls_can_be_retried(self):
        for target, role in [("paper-section-1", "paper"), ("paper-verifier", "verifier")]:
            with self.subTest(target=target):
                job = self.job()
                job.checkpoint(phase="paper")
                attempts = 0
                def respond(*args, **kwargs):
                    nonlocal attempts
                    attempts += 1
                    if attempts == 1: raise openai_api.APIError("paper service unavailable")
                    return self.fake(*args, **kwargs)
                def write(job, **kwargs):
                    job.ask(role, "paper-test", {"section": 1}, actor=target)
                    return publication(job)
                with patch("openai_api.respond", side_effect=respond), patch("paper.write_paper", side_effect=write):
                    thread = self.run_thread(job)
                    action = self.wait_retry(job, target)
                    job.request_retry(target, action["token"])
                    thread.join(5)
                self.assertEqual(job.state["status"], "inconclusive")
                self.assertEqual(attempts, 2)

    def test_curation_retry_while_other_worker_runs(self):
        job = self.job(count=2)
        job.state["plan"]["routes"][0]["assignment"] = "fast"
        slow_entered, slow_release = Event(), Event()
        bad = True
        def respond(*args, **kwargs):
            nonlocal bad
            result = self.fake(*args, **kwargs)
            if args[3] == engine.WORKER and args[4]["assignment"] != "fast":
                slow_entered.set()
                self.wait(slow_release)
            if args[3] == engine.CURATOR and bad:
                bad = False
                raise openai_api.APIError("curator unavailable")
            return result
        with patch("openai_api.respond", side_effect=respond):
            thread = self.run_thread(job)
            self.wait(slow_entered)
            action = self.wait_retry(job, "main")
            self.assertEqual(action["kind"], "curation")
            job.request_retry("main", action["token"])
            slow_release.set()
            thread.join(5)
        self.assertEqual(job.state["status"], "inconclusive")
        self.assertEqual(sum(i == engine.PLANNER for i, _ in self.calls), 0)
        self.assertEqual(sum(i == engine.WORKER for i, _ in self.calls), 2)

    def test_retry_endpoint_rejects_invalid_actor_and_preserves_active_job(self):
        job = self.job()
        with app.Workshop(0, self.root) as server:
            server.jobs[job.id] = job
            with self.assertRaises(ValueError): server.retry(job.id, {"actor": "../worker-1", "retry_token": "a" * 32})
            self.assertEqual(server.jobs[job.id], job)

    def test_invalid_verdict_repair_reuses_worker_submission(self):
        job = self.job()
        bad = True
        def respond(*args, **kwargs):
            nonlocal bad
            result = self.fake(*args, **kwargs)
            if args[3] == engine.VERIFIER and bad:
                bad = False
                return {"verdict": "accept", "feedback": "missing target flag"}
            return result
        with patch("openai_api.respond", side_effect=respond):
            job.run()
        self.assertEqual(job.state["status"], "inconclusive")
        self.assertEqual(sum(i == engine.WORKER for i, _ in self.calls), 1)
        verdicts = [p for i, p in self.calls if i == engine.VERIFIER]
        self.assertEqual(len(verdicts), 2)
        self.assertEqual(verdicts[0]["candidate"], verdicts[1]["candidate"])
        self.assertIn("validation_error", verdicts[1]["output_recovery"])

    def test_compile_retry_preserves_completed_paper_model_call(self):
        job = self.job()
        job.checkpoint(phase="paper")
        fixed = False
        def write(job, **kwargs):
            job.ask("paper", "outline-only", {"title": "test"}, actor="paper")
            if fixed: return publication(job)
            (job.path / "paper.tex").write_text("fake paper", encoding="utf-8")
            return {"review_passed": True}
        with patch("openai_api.respond", side_effect=self.fake), patch("paper.write_paper", side_effect=write):
            job.run()
            self.assertEqual(job.state["status"], "failed")
            action = job.retry_catalog()["paper"]
            self.assertFalse(action["invalidate"])
            fixed = True
            restored = engine.Job.restore(job.path, engine.read_json(job.path / "settings.json"), "fake-key-12345", None,
                                          retry_actor="paper", retry_token=action["token"])
            restored.run()
        self.assertEqual(restored.state["status"], "inconclusive")
        self.assertEqual(sum(i == "outline-only" for i, _ in self.calls), 1)

    def test_completed_section_with_invalid_output_is_regenerated_on_retry(self):
        job = self.job()
        job.checkpoint(phase="paper")
        bad = True
        def write(job, **kwargs):
            result = job.ask("paper", "section-only", {"title": "test"}, actor="paper-section-1")
            if bad:
                job.event("paper-section-1", "error", "小节输出缺少正文。")
            return {**publication(job), "review_passed": not bad}
        with patch("openai_api.respond", side_effect=self.fake), patch("paper.write_paper", side_effect=write):
            job.run()
            action = job.retry_catalog()["paper-section-1"]
            self.assertTrue(action["invalidate"])
            bad = False
            restored = engine.Job.restore(job.path, engine.read_json(job.path / "settings.json"), "fake-key-12345", None,
                                          retry_actor="paper-section-1", retry_token=action["token"])
            restored.run()
        self.assertEqual(restored.state["status"], "inconclusive")
        self.assertEqual(sum(i == "section-only" for i, _ in self.calls), 2)

    def test_http_retry_uses_same_live_job_and_keeps_private_notes_out_of_response(self):
        job = self.job()
        attempts = 0
        def respond(*args, **kwargs):
            nonlocal attempts
            if args[3] == engine.VERIFIER:
                attempts += 1
                if attempts == 1: raise openai_api.APIError("temporary review error")
            return self.fake(*args, **kwargs)
        with app.Workshop(0, self.root) as server, patch("openai_api.respond", side_effect=respond):
            server.jobs[job.id] = job
            http = Thread(target=server.serve_forever, daemon=True)
            http.start()
            thread = self.run_thread(job)
            action = self.wait_retry(job, "verifier-worker-1")
            req = Request(f"http://127.0.0.1:{server.server_port}/api/runs/{job.id}/retry",
                          data=json.dumps({"actor": "verifier-worker-1", "retry_token": action["token"]}).encode(),
                          headers={"Content-Type": "application/json"})
            with build_opener(ProxyHandler({})).open(req, timeout=5) as response:
                self.assertEqual(json.load(response), {"id": job.id, "accepted": True})
            thread.join(5)
            self.assertIs(server.jobs[job.id], job)
            self.assertEqual(job.state["status"], "inconclusive")
            self.assertEqual(sum(i == engine.WORKER for i, _ in self.calls), 1)
            self.assertNotIn("private worker continuation", json.dumps(server.get_state(job.id)))
            server.shutdown()
            http.join(5)
