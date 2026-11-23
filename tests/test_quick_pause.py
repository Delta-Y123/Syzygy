"""Fast pause captures only returned text and bounds local summary waits."""
import json
from pathlib import Path
from threading import Event, Thread
from time import monotonic, sleep
from unittest.mock import patch
from test_resume import LocalJobTestCase, engine, openai_api
from pause_checkpoint import CallCapture, SUMMARY_INSTRUCTIONS
from request_control import Interrupted, RequestControl, run_controlled


class QuickPauseTests(LocalJobTestCase):
    def test_single_worker_finishes_its_call_then_waits_before_verification(self):
        job = self.job(count=2)
        for index, route in enumerate(job.state["plan"]["routes"], 1):
            route["assignment"] = f"route-{index}"
        entered, release, other_verified = Event(), Event(), Event()

        def respond(*args, **kwargs):
            instruction, payload = args[3:5]
            reply = self.fake(*args, **kwargs)
            if instruction == engine.WORKER and payload["assignment"] == "route-1":
                entered.set()
                self.wait(release)
            if instruction == engine.VERIFIER and payload["candidate"]["id"] == "S-1-worker-2":
                other_verified.set()
            return reply

        with patch("openai_api.respond", side_effect=respond):
            thread = self.run_thread(job)
            try:
                self.wait(entered)
                job.set_actor_pause("worker-1", "finish")
                self.assertEqual(job.snapshot(0)["actor_pause_controls"]["worker-1"]["status"], "pausing")
                self.wait(other_verified)
                release.set()
                deadline = monotonic() + 5
                while job.recovery["workers"]["worker-1"].get("stage") != "verifier" and monotonic() < deadline:
                    sleep(.025)
                self.assertEqual(job.recovery["workers"]["worker-1"]["candidate"]["id"], "S-1-worker-1")
                self.assertFalse(any(p["candidate"]["id"] == "S-1-worker-1" for i, p in self.calls
                                     if i == engine.VERIFIER))
                self.assertEqual(job.snapshot(0)["actor_pause_controls"]["worker-1"]["status"], "paused")
                job.set_actor_pause("worker-1", "resume")
                self.wait(job.finished)
            finally:
                release.set()
                job.cancel.set()
                thread.join(2)
        self.assertEqual(sum(i == engine.WORKER and p["assignment"] == "route-1" for i, p in self.calls), 1)
        self.assertEqual(len(job.state["facts"]), 2)

    def test_local_quick_pause_resumes_only_the_selected_group_from_its_summary(self):
        for phase, group, members in (
            ("research", "verifier-worker-1", ("verifier-worker-1-part-U1", "verifier-worker-1-part-U2")),
            ("paper", "paper", ("paper-section-intro", "paper-verifier")),
        ):
            with self.subTest(group=group):
                job = self.job(count=2)
                job.update(status="running")
                job.checkpoint(phase=phase)
                entered = {actor: Event() for actor in members}
                released = Event()
                resumed = {}

                def respond(*args, **kwargs):
                    instruction, payload = args[3:5]
                    if instruction == SUMMARY_INSTRUCTIONS:
                        return {"summary": payload["visible_reasoning_excerpt"]}
                    if instruction == "unrelated":
                        return {"done": True}
                    actor = payload["actor"]
                    if "pause_checkpoint" not in payload:
                        kwargs["on_event"]({"type": "response.reasoning.delta", "delta": f"note for {actor}"})
                        entered[actor].set()
                        self.wait(released)
                        kwargs["control"].check()
                    return {"note": payload["pause_checkpoint"]["summary"]}

                def invoke(actor):
                    resumed[actor] = job.ask("verifier", "test call", {"actor": actor}, actor=actor)

                with patch("openai_api.respond", side_effect=respond):
                    threads = [Thread(target=invoke, args=(actor,), daemon=True) for actor in members]
                    for thread in threads:
                        thread.start()
                    try:
                        for signal in entered.values():
                            self.wait(signal)
                        job.set_actor_pause(group, "quick")
                        deadline = monotonic() + 5
                        while job.snapshot(0)["actor_pause_controls"][group]["status"] != "paused" and monotonic() < deadline:
                            sleep(.025)
                        self.assertEqual(job.snapshot(0)["actor_pause_controls"][group]["status"], "paused")
                        self.assertEqual(set(job.recovery["pause_notes"]), set(members))
                        self.assertEqual(resumed, {})
                        self.assertEqual(job.ask("main", "unrelated", {}, actor="main"), {"done": True})
                        job.set_actor_pause(group, "resume")
                        for thread in threads:
                            thread.join(2)
                        self.assertEqual(resumed, {actor: {"note": f"note for {actor}"} for actor in members})
                    finally:
                        released.set()
                        job.cancel.set()
                        for thread in threads:
                            thread.join(2)

    def test_global_pause_then_restore_clears_temporary_actor_holds(self):
        job = self.job(count=2)
        job.update(status="running")
        job.set_actor_pause("worker-2", "finish")
        job.set_actor_pause("verifier-worker-2", "quick")
        with patch("openai_api.respond", side_effect=self.fake):
            thread = self.run_thread(job)
            job.pause("finish")
            self.wait(job.finished)
            thread.join(2)
            self.assertEqual(job.state["status"], "paused")
            restored = self.restore(job)
            restored.run()
        self.assertEqual(restored.actor_pauses, {})
        self.assertEqual(len(restored.state["facts"]), 2)

    def test_workers_pause_in_parallel_and_resume_their_own_notes(self):
        job = self.job(count=2)
        job.state["plan"]["routes"][0]["assignment"] = "one-private"
        job.state["plan"]["routes"][1]["assignment"] = "two-private"
        entered = [Event(), Event()]
        release = Event()
        summaries = []
        def respond(*args, **kwargs):
            if args[3] == SUMMARY_INSTRUCTIONS:
                p = args[4]
                summaries.append(p)
                return {"summary": p["visible_reasoning_excerpt"] + "; next check remains unverified"}
            if args[3] == engine.WORKER:
                marker = args[4]["assignment"]
                index = 0 if marker == "one-private" else 1
                kwargs["on_event"]({"type": "response.reasoning_text.delta", "delta": marker})
                entered[index].set()
                self.wait(release)
                # Even a late transport callback must not write after pause.
                kwargs["on_event"]({"type": "response.output_text.delta", "delta": "LATE OUTPUT"})
            return self.fake(*args, **kwargs)
        with patch("openai_api.respond", side_effect=respond):
            thread = self.run_thread(job)
            for event in entered: self.wait(event)
            started = monotonic()
            job.pause()
            self.wait(job.finished)
            self.assertLess(monotonic() - started, 3)
            self.assertEqual(job.state["status"], "paused")
            saved_state = (job.path / "state.json").read_bytes()
            saved_recovery = (job.path / "resume.json").read_bytes()
            release.set()
            thread.join(2)
            sleep(.1)
            self.assertEqual((job.path / "state.json").read_bytes(), saved_state)
            self.assertEqual((job.path / "resume.json").read_bytes(), saved_recovery)
        self.assertEqual(len(summaries), 2)
        self.assertEqual(len(job.state["facts"]), 0)
        notes = job.recovery["pause_notes"]
        self.assertEqual(set(notes), {"worker-1", "worker-2"})
        for actor, marker, other in [("worker-1", "one-private", "two-private"), ("worker-2", "two-private", "one-private")]:
            self.assertIn(marker, notes[actor]["summary"])
            self.assertNotIn(other, notes[actor]["summary"])
            self.assertFalse(notes[actor]["verified"])
            self.assertEqual(notes[actor]["remote_cancellation"], "not_confirmed")
        self.assertNotIn("one-private; next", json.dumps(job.snapshot(0)))
        restored = self.restore(job)
        self.calls.clear()
        with patch("openai_api.respond", side_effect=self.fake): restored.run()
        self.assertEqual(restored.state["status"], "inconclusive")
        for instruction, payload in self.calls:
            if instruction == engine.WORKER:
                self.assertIn(payload["assignment"], payload["pause_checkpoint"]["summary"])
                self.assertFalse(payload["pause_checkpoint"]["verified"])
            if instruction == engine.VERIFIER:
                self.assertNotIn("pause_checkpoint", payload)

    def test_quick_verifier_pause_resumes_same_candidate_without_worker_repeat(self):
        job = self.job()
        entered, release = Event(), Event()
        def respond(*args, **kwargs):
            if args[3] == SUMMARY_INSTRUCTIONS: return {"summary": "unfinished verifier identity check"}
            if args[3] == engine.VERIFIER:
                kwargs["on_event"]({"type": "response.reasoning.delta", "delta": "verify the sign"})
                entered.set()
                self.wait(release)
                kwargs["control"].check()
            return self.fake(*args, **kwargs)
        with patch("openai_api.respond", side_effect=respond):
            thread = self.run_thread(job)
            self.wait(entered)
            job.pause()
            self.wait(job.finished)
            release.set()
            thread.join(2)
        self.assertEqual(job.recovery["workers"]["worker-1"]["stage"], "verifier")
        self.assertEqual(job.state["facts"], [])
        restored = self.restore(job)
        with patch("openai_api.respond", side_effect=self.fake): restored.run()
        self.assertEqual(restored.state["status"], "inconclusive")
        self.assertEqual(sum(i == engine.WORKER for i, _ in self.calls), 1)
        reviews = [p for i, p in self.calls if i == engine.VERIFIER]
        self.assertEqual(reviews[-1]["candidate"]["id"], "S-1-worker-1")
        self.assertIn("unfinished verifier", reviews[-1]["pause_checkpoint"]["summary"])

    def test_summary_timeout_keeps_visible_original_and_does_not_block(self):
        job = self.job()
        entered, release, summary_release = Event(), Event(), Event()
        def respond(*args, **kwargs):
            if args[3] == SUMMARY_INSTRUCTIONS:
                self.wait(summary_release)
                return {"summary": "too late"}
            kwargs["on_event"]({"type": "response.output_text.delta", "delta": "partial unverified formula"})
            entered.set()
            self.wait(release)
            kwargs["control"].check()
            return self.fake(*args, **kwargs)
        with patch("openai_api.respond", side_effect=respond), patch("engine.PAUSE_SUMMARY_SECONDS", .15):
            thread = self.run_thread(job)
            self.wait(entered)
            started = monotonic()
            job.pause()
            self.wait(job.finished)
            self.assertLess(monotonic() - started, 2)
            release.set()
            summary_release.set()
            thread.join(2)
        note = job.recovery["pause_notes"]["worker-1"]
        self.assertEqual(note["source"], "local")
        self.assertIsNotNone(note["error"])
        raw = engine.read_json(job.path / note["raw_path"])
        self.assertEqual(raw["output_text"], "partial unverified formula")
        self.assertNotEqual(note["summary"], "too late")

    def test_no_text_skips_paid_summary_and_saves_honest_checkpoint(self):
        job = self.job()
        entered, release = Event(), Event()
        summary_calls = []
        def respond(*args, **kwargs):
            if args[3] == SUMMARY_INSTRUCTIONS:
                summary_calls.append(args)
                return {"summary": "must not happen"}
            kwargs["on_event"]({"type": "response.created", "response": {"id": "fake-response-id"}})
            entered.set()
            self.wait(release)
            kwargs["control"].check()
            return self.fake(*args, **kwargs)
        with patch("openai_api.respond", side_effect=respond):
            thread = self.run_thread(job)
            self.wait(entered)
            job.pause()
            self.wait(job.finished)
            release.set()
            thread.join(2)
        self.assertEqual(summary_calls, [])
        note = job.recovery["pause_notes"]["worker-1"]
        self.assertFalse(note["has_visible_text"])
        self.assertIn("尚未收到", note["summary"])
        self.assertEqual(job.state["status"], "paused")

    def test_each_role_supports_fast_pause_without_exposing_private_notes(self):
        for role, actor in [("main", "main"), ("literature", "literature"), ("paper", "paper-section-1"), ("verifier", "paper-verifier")]:
            with self.subTest(actor=actor):
                job = self.job()
                job.update(status="running")
                entered, release, paused = Event(), Event(), Event()
                def respond(*args, **kwargs):
                    if args[3] == SUMMARY_INSTRUCTIONS: return {"summary": actor + " private continuation"}
                    kwargs["on_event"]({"type": "response.reasoning_summary_text.delta", "delta": actor + " visible scratch"})
                    entered.set()
                    self.wait(release)
                    kwargs["control"].check()
                    return {"summary": "late"}
                def run():
                    try: job.ask(role, "test-current-call", {"task": "test"}, actor=actor)
                    except engine.Paused: paused.set()
                with patch("openai_api.respond", side_effect=respond):
                    thread = Thread(target=run, daemon=True)
                    thread.start()
                    self.wait(entered)
                    job.pause()
                    self.wait(paused)
                    release.set()
                    thread.join(2)
                self.assertIn(actor + " private", job.recovery["pause_notes"][actor]["summary"])
                self.assertNotIn(actor + " private", json.dumps(job.snapshot(0)))

    def test_capture_is_bounded_and_keeps_final_buffered_response(self):
        path = self.root / "capture.json"
        capture = CallCapture(path, engine.atomic_json, "fake")
        with patch("pause_checkpoint.MAX_CAPTURE_CHARS", 100):
            capture.event({"type": "response.reasoning_text.delta", "delta": "r" * 200})
            capture.event({"type": "response.output_text.delta", "delta": "a" * 30})
            result = capture.freeze()
        self.assertLessEqual(len(result["reasoning_text"]) + len(result["output_text"]), 100)
        self.assertTrue(result["text_truncated"])
        self.assertEqual(result["output_text"], "a" * 30)
        buffered = CallCapture(self.root / "buffered.json", engine.atomic_json, "fake")
        buffered.event({"type": "response.completed", "response": {"status": "completed", "usage": {"output_tokens": 7},
            "output": [{"type": "message", "content": [{"type": "output_text", "text": "{}"}]}]}})
        self.assertEqual(buffered.freeze()["output_text"], "{}")

    def test_blocked_preheader_transport_cannot_publish_after_interruption(self):
        from email.message import Message
        entered, release = Event(), Event()
        events = []
        class Response:
            headers = Message()
            headers["Content-Type"] = "text/event-stream"
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def __iter__(self):
                yield b'data: {"type":"response.output_text.delta","delta":"late"}\n'
        class Opener:
            def open(self, *args, **kwargs):
                entered.set()
                release.wait(3)
                return Response()
        pause, done = Event(), Event()
        def run():
            with self.assertRaises(Interrupted):
                run_controlled(lambda c: openai_api.request("fake", "http://localhost/v1", "responses", {},
                    progress=lambda _: None, on_event=events.append, control=c), interrupt=pause)
            done.set()
        with patch("openai_api.opener_for", return_value=Opener()):
            thread = Thread(target=run, daemon=True)
            thread.start()
            self.wait(entered)
            pause.set()
            self.wait(done)
            release.set()
            thread.join(2)
            sleep(.1)
        self.assertEqual(events, [])

    def test_public_download_pause_is_prompt_and_does_not_start_new_fallback(self):
        job = self.job()
        entered, release = Event(), Event()
        calls = []
        def source(identifier, control):
            calls.append(identifier)
            entered.set()
            release.wait(3)
            control.check()
            return "url", "html", []
        paused = Event()
        def run():
            try: job.retrieve_public_sources(["one"], source)
            except engine.Paused: paused.set()
        thread = Thread(target=run, daemon=True)
        thread.start()
        self.wait(entered)
        job.pause()
        self.wait(paused)
        release.set()
        thread.join(2)
        self.assertEqual(calls, ["one"])

    def test_cancellation_closes_quiet_socket_read_without_waiting_for_tokens(self):
        self.check_quiet_socket(tls=False)

    def test_cancellation_closes_quiet_tls_read_without_waiting_for_tokens(self):
        self.check_quiet_socket(tls=True)

    def check_quiet_socket(self, tls):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from urllib.request import build_opener, ProxyHandler, HTTPSHandler
        import ssl
        ready, release, reader_done, paused, received = Event(), Event(), Event(), Event(), Event()
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.write(b'data: {"type":"response.reasoning_text.delta","delta":"scratch"}\n\n')
                self.wfile.flush()
                ready.set()
                release.wait(10)
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.daemon_threads = True
            if tls:
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                fixtures = Path(__file__).parent / "fixtures"
                # These intentionally public, self-signed keys are local test data.
                context.load_cert_chain(fixtures / "localhost-test-cert.pem", fixtures / "localhost-test-key.pem")
                server.socket = context.wrap_socket(server.socket, server_side=True)
            http = Thread(target=server.serve_forever, daemon=True)
            http.start()
            def operation(control):
                try:
                    return openai_api.request("fake", f"{'https' if tls else 'http'}://127.0.0.1:{server.server_port}", "responses", {},
                        progress=lambda _: None, on_event=lambda _: received.set(), control=control)
                finally: reader_done.set()
            def run():
                with self.assertRaises(Interrupted): run_controlled(operation, interrupt=paused)
            opener = build_opener(ProxyHandler({}), HTTPSHandler(context=ssl._create_unverified_context()))
            with patch("openai_api.opener_for", return_value=opener):
                thread = Thread(target=run, daemon=True)
                thread.start()
                try:
                    self.wait(ready)
                    self.wait(received)
                    started = monotonic()
                    paused.set()
                    thread.join(2)
                    self.assertFalse(thread.is_alive())
                    self.wait(reader_done)
                    self.assertLess(monotonic() - started, 2)
                finally:
                    release.set()
                    server.shutdown()
                    http.join(2)
