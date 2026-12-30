"""Offline OAuth, transport, durable connection, and existing pause-flow tests."""
from concurrent.futures import ThreadPoolExecutor
from email.message import Message
import io
import json
from pathlib import Path
import sys
import tempfile
from threading import Event
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import build_opener, ProxyHandler

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app
import chatgpt_auth as auth
import engine
import openai_api
import test_resume as resume_tests
import test_quick_pause as quick_tests

REF = auth.PREFIX + "a" * 32
OTHER = auth.PREFIX + "b" * 32


class SSE:
    def __init__(self, result=None):
        self.headers = Message()
        self.headers["Content-Type"] = "text/event-stream"
        self.result = result or {"status": "completed", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": '{"answer":"ok"}'}]}]}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def __iter__(self):
        kind = "response.failed" if self.result.get("status") == "failed" else "response.completed"
        yield ("data: " + json.dumps({"type": kind, "response": self.result}) + "\n").encode()


class ChatGPTConnectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "chatgpt.credentials"
        self.storage = patch.object(auth, "_path", return_value=self.path)
        self.storage.start()
        self.old_pending = auth._pending
        auth._pending = None
        self.seed()

    def tearDown(self):
        if auth._pending:
            auth._pending["deadline"] = 0
        auth._pending = self.old_pending
        self.storage.stop()
        # Sign-in listeners finish on their half-second timeout.
        self.temp.cleanup()

    def seed(self, expired=False):
        profile = {"client_id": "oaiapp_test", "subject": "test-subject", "email": "test@example.invalid",
                   "access_token": "test-access-private", "refresh_token": "test-refresh-private",
                   "expires_at": time.time() + (-1 if expired else 3600), "scopes": auth.SCOPES.split()}
        with auth._locked():
            auth._write({"host_id": "urn:uuid:12345678-1234-4234-a234-123456789012", "profiles": {
                REF: profile, OTHER: {**profile, "subject": "other", "access_token": "other-private"}}, "active": REF})

    def test_windows_credentials_encrypted_and_public_status_contains_no_tokens(self):
        status = auth.status()
        self.assertEqual(status["reference"], REF)
        self.assertNotIn("test-access-private", json.dumps(status))
        self.assertNotIn("test-refresh-private", json.dumps(status))
        if sys.platform == "win32":
            self.assertNotIn(b"test-access-private", self.path.read_bytes())

    def test_signature_and_account_nonce_checks(self):
        fixture = json.loads((Path(__file__).parent / "fixtures/chatgpt_identity.json").read_text())
        with patch.object(auth, "_http", return_value={"keys": [fixture["jwk"]]}):
            self.assertEqual(auth._identity(fixture["token"], "oaiapp_test", "test-nonce")["sub"], "test-subject")
            for client, nonce in (("different-client", "test-nonce"), ("oaiapp_test", "wrong-nonce")):
                with self.assertRaises(auth.AuthError):
                    auth._identity(fixture["token"], client, nonce)
            header, payload, signature = fixture["token"].split(".")
            with self.assertRaises(auth.AuthError):
                auth._identity(header + "." + payload + "." + ("A" if signature[0] != "A" else "B") + signature[1:], "oaiapp_test")
            with patch.object(auth.time, "time", return_value=4102444801):
                with self.assertRaises(auth.AuthError):
                    auth._identity(fixture["token"], "oaiapp_test")

    def test_refresh_is_shared_and_latest_rotating_token_survives_restart(self):
        self.seed(expired=True)
        reply = {"access_token": "replacement-private", "refresh_token": "rotated-private", "token_type": "Bearer", "expires_in": 3600}
        with patch.object(auth, "_http", return_value=reply) as network:
            with ThreadPoolExecutor(max_workers=6) as pool:
                values = list(pool.map(lambda _: auth.access_token(REF), range(6)))
            self.assertEqual(network.call_count, 1)
        self.assertEqual(values, ["replacement-private"] * 6)
        with patch.object(auth, "_http") as network:
            self.assertEqual(auth.access_token(REF, rejected="test-access-private"), "replacement-private")
            network.assert_not_called()
        self.assertEqual(auth._read()["profiles"][REF]["refresh_token"], "rotated-private")

    def test_refresh_network_failure_preserves_saved_registration(self):
        self.seed(expired=True)
        before = self.path.read_bytes()
        with patch.object(auth, "_http", side_effect=auth.AuthError("temporary", 502)):
            with self.assertRaises(auth.AuthError):
                auth.access_token(REF)
        self.assertEqual(self.path.read_bytes(), before)

    def test_oauth_rejects_bad_state_then_exchanges_matching_callback(self):
        login = auth.begin()
        params = parse_qs(urlsplit(login["url"]).query)
        self.assertEqual(params["client_id"], ["oaiapp_test"])
        self.assertEqual(params["resource"], [auth.BASE])
        self.assertEqual(params["code_challenge_method"], ["S256"])
        callback = params["redirect_uri"][0]
        opener = build_opener(ProxyHandler({}))
        with self.assertRaises(HTTPError) as rejected:
            opener.open(callback + "?" + urlencode({"state": "wrong", "code": "test-code"}))
        self.assertEqual(rejected.exception.code, 400)
        self.assertTrue(auth.status()["pending"])
        response = {"access_token": "new-private", "refresh_token": "new-refresh-private", "expires_in": 3600,
                    "token_type": "Bearer", "scope": auth.SCOPES, "id_token": "signed-test-token"}
        identity = {"sub": "test-subject", "email": "test@example.invalid"}
        with patch.object(auth, "_http", return_value=response) as exchange, patch.object(auth, "_identity", return_value=identity):
            with opener.open(callback + "?" + urlencode({"state": params["state"][0], "code": "test-code"})) as result:
                self.assertIn("已连接", result.read().decode())
            form = exchange.call_args.args[1]
            self.assertEqual(form["redirect_uri"], callback)
            self.assertEqual(form["client_id"], "oaiapp_test")
            self.assertNotIn("client_secret", form)
        self.assertEqual(auth.status()["login_status"], "completed")

    def test_first_registration_and_host_id_reused_after_switching_to_api(self):
        with auth._locked():
            auth._write({"host_id": "urn:uuid:test-host", "profiles": {}, "active": None})
        params = parse_qs(urlsplit(auth.begin()["url"]).query)
        self.assertEqual(params["client_id"], ["dynamic_agent_client"])
        self.assertEqual(params["agent_name_hint"], ["Syzygy"])
        self.assertEqual(params["ext_agent_host_id"], ["urn:uuid:test-host"])
        auth._pending["deadline"] = 0
        self.seed()
        auth.use_api()
        self.assertFalse(auth.status()["connected"])
        self.assertEqual(auth.access_token(REF), "test-access-private")
        params = parse_qs(urlsplit(auth.begin()["url"]).query)
        self.assertEqual(params["client_id"], ["oaiapp_test"])

    def test_new_registration_survives_failed_code_exchange(self):
        with auth._locked():
            auth._write({"host_id": "urn:uuid:test-host", "profiles": {}, "active": None})
        params = parse_qs(urlsplit(auth.begin()["url"]).query)
        callback = params["redirect_uri"][0] + "?" + urlencode({"state": params["state"][0],
                    "code": "expired-test-code", "client_id": "oaiapp_issued"})
        with patch.object(auth, "_http", side_effect=auth.AuthError("expired code")):
            with build_opener(ProxyHandler({})).open(callback) as response:
                response.read()
        self.assertEqual(auth.status()["login_status"], "failed")
        self.assertFalse(auth.status()["connected"])
        self.assertEqual(auth._read()["registration"]["client_id"], "oaiapp_issued")
        params = parse_qs(urlsplit(auth.begin()["url"]).query)
        self.assertEqual(params["client_id"], ["oaiapp_issued"])

    def test_plan_transport_adapts_request_and_preserves_reasoning_without_progress(self):
        calls = []
        class Opener:
            def open(self, req, **kwargs):
                calls.append(req)
                return SSE()
        with patch.object(auth, "opener", return_value=Opener()):
            reply = openai_api.respond(REF, auth.BASE, {"model": "account-model", "effort": "high"},
                                       "test", {"task": "test"}, limit=96000)
        self.assertEqual(reply["answer"], "ok")
        self.assertIsNone(reply["_api_output_limit"])
        body = json.loads(calls[0].data)
        self.assertEqual(body["reasoning"], {"effort": "high"})
        self.assertEqual(body["input"][-1], {"role": "user", "content": '{"task": "test"}'})
        self.assertEqual(body["input"][0], {"role": "developer", "content": "Return a valid JSON object."})
        self.assertNotIn("max_output_tokens", body)
        self.assertTrue(body["stream"])
        self.assertFalse(body["store"])
        self.assertEqual(calls[0].get_header("Authorization"), "Bearer test-access-private")

    def test_plan_quota_failure_in_stream_is_not_a_success(self):
        opener = type("Opener", (), {"open": lambda *a, **kw: SSE({"status": "failed", "error": {
            "code": "subscription_sharing_usage_limit_exceeded", "message": "limit"}})})()
        with patch.object(auth, "opener", return_value=opener):
            with self.assertRaises(openai_api.APIError) as failed:
                openai_api.request(REF, auth.BASE, "responses", {"input": "test"})
        self.assertEqual(failed.exception.status, 429)

    def test_chatgpt_stream_without_content_type_is_read_through_completion(self):
        response = SSE()
        del response.headers["Content-Type"]
        opener = type("Opener", (), {"open": lambda *args, **kwargs: response})()
        with patch.object(auth, "opener", return_value=opener):
            result = openai_api.respond(REF, auth.BASE, {"model": "account-model"}, "test", {"task": "test"})
        self.assertEqual(result["answer"], "ok")

    def test_rejected_access_token_refreshes_once_and_retries_same_request(self):
        calls = []
        class Opener:
            def open(self, req, **kwargs):
                calls.append(req.get_header("Authorization"))
                if len(calls) == 1:
                    raise HTTPError(req.full_url, 401, "expired", {}, io.BytesIO(b'{"error":{"message":"expired"}}'))
                return SSE()
        tokens = {"access_token": "replacement-private", "refresh_token": "rotated-private", "token_type": "Bearer", "expires_in": 3600}
        with patch.object(auth, "opener", return_value=Opener()), patch.object(auth, "_http", return_value=tokens) as refresh:
            result = openai_api.request(REF, auth.BASE, "responses", {"input": "test"})
        self.assertEqual(result["status"], "completed")
        self.assertEqual(calls, ["Bearer test-access-private", "Bearer replacement-private"])
        self.assertEqual(refresh.call_count, 1)

    def test_models_use_account_slugs_and_hide_non_list_entries(self):
        catalog = {"models": [{"slug": "account-model", "display_name": "Account Model", "visibility": "list",
                               "supported_reasoning_levels": [{"effort": "low"}, {"effort": "ultra"}]},
                              {"slug": "hidden-model", "visibility": "hidden"}]}
        with patch.object(openai_api, "request", return_value=catalog):
            result = openai_api.models(REF, auth.BASE)
        self.assertEqual([m["id"] for m in result], ["account-model"])
        self.assertEqual(result[0]["display_name"], "Account Model")
        self.assertEqual(result[0]["reasoning_efforts"], ["low", "ultra"])

    def test_gpt_efforts_pass_through_by_name_including_ultra(self):
        response = {"status": "completed", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": '{"ok":true}'}]}]}
        for selected, wire in [("low", "low"), ("medium", "medium"), ("high", "high"),
                               ("xhigh", "xhigh"), ("max", "max"), ("ultra", "ultra")]:
            with self.subTest(effort=selected), patch.object(openai_api, "request", return_value=response) as request:
                openai_api.respond(REF, auth.BASE, {"model": "gpt-6.2-sol", "effort": selected}, "test", {})
                self.assertEqual(request.call_args.args[3]["reasoning"]["effort"], wire)
                self.assertIn(selected, engine.EFFORTS)

    def test_unsupported_explicit_gpt_effort_does_not_silently_fall_back(self):
        for effort in ["high", "max", "ultra"]:
            with self.subTest(effort=effort), patch.object(openai_api, "request", side_effect=openai_api.APIError(
                    "unsupported reasoning effort " + effort, 400)) as request:
                with self.assertRaises(openai_api.APIError):
                    openai_api.respond(REF, auth.BASE, {"model": "gpt-6.2-sol", "effort": effort}, "test", {})
                self.assertEqual(request.call_count, 1)

    def test_connection_cannot_send_oauth_token_to_another_provider(self):
        with patch.object(auth, "opener") as network:
            with self.assertRaises(openai_api.APIError):
                openai_api.request(REF, "https://example.invalid/v1", "models")
            network.assert_not_called()

    def test_chatgpt_uses_system_proxy_and_explicit_override_without_changing_api_route(self):
        with patch.dict(auth.os.environ, {"OPENAI_PROXY": ""}), patch.object(auth, "ProxyHandler") as proxy:
            auth.opener()
            proxy.assert_called_once_with(None)
            self.assertIs(openai_api.opener_for(), openai_api.DIRECT)
        with patch.dict(auth.os.environ, {"OPENAI_PROXY": "http://127.0.0.1:9999"}), patch.object(auth, "ProxyHandler") as proxy:
            auth.opener()
            proxy.assert_called_once_with({"http": "http://127.0.0.1:9999", "https": "http://127.0.0.1:9999"})

    def test_service_restart_restores_original_accounts_not_current_ui_connection(self):
        root = Path(self.temp.name) / "runs"
        search = {"key": OTHER, "base": auth.BASE, "model": "search-model", "effort": ""}
        job = engine.Job(root, "# Test", resume_tests.ROLES, REF, 1, auth.BASE, search)
        job.finish("paused", "saved")
        saved = engine.read_json(job.path / "settings.json")
        self.assertEqual(saved["chatgpt_connection"], REF)
        self.assertEqual(saved["search"]["chatgpt_connection"], OTHER)
        self.assertNotIn("test-access-private", json.dumps(saved))
        with app.Workshop(0, root) as server, patch.object(engine.Job, "run", lambda restored: restored.finished.set()):
            server.resume(job.id, {"base_url": "https://different.invalid/v1", "api_key": "different-api-key"})
            restored = server.jobs[job.id]
            self.assertEqual(restored._key, REF)
            self.assertEqual(restored._search["key"], OTHER)
            self.assertEqual(restored.roles, job.roles)
            self.assertTrue(restored.finished.wait(2))


class ChatGPTPauseTests(resume_tests.LocalJobTestCase):
    """Run established pause scenarios with durable ChatGPT connection references."""
    def job(self, count=1):
        job = super().job(count)
        job._key, job._base = REF, auth.BASE
        saved = engine.read_json(job.path / "settings.json")
        saved.update(chatgpt_connection=REF, base_url=auth.BASE)
        engine.atomic_json(job.path / "settings.json", saved)
        return job

    def restore(self, job):
        saved = engine.read_json(job.path / "settings.json")
        self.assertEqual(saved["chatgpt_connection"], REF)
        return engine.Job.restore(job.path, saved, saved["chatgpt_connection"], None)

    def test_pause_planning_then_restart(self):
        job = engine.Job(self.root, "# Test", resume_tests.ROLES, REF, 1, auth.BASE)
        def respond(*args, **kwargs):
            result = self.fake(*args, **kwargs)
            if args[3] == engine.PLANNER:
                job.pause(mode="finish")
            return result
        with patch("openai_api.respond", side_effect=respond):
            job.run()
        self.assertEqual(job.recovery["phase"], "literature")
        restored = self.restore(job)
        with patch("openai_api.respond", side_effect=self.fake), patch("literature.research", return_value={"papers": []}):
            restored.run()
        self.assertEqual(sum(i == engine.PLANNER for i, _ in self.calls), 1)
        self.assertEqual(restored.state["status"], "inconclusive")

    def test_pause_worker_then_restart_only_verifier(self):
        resume_tests.ResumeTests.test_pause_worker_then_restart_only_verifier(self)

    def test_pause_after_repair_resumes_same_round(self):
        resume_tests.ResumeTests.test_pause_after_repair_resumes_same_round_second_attempt(self)

    def test_quick_pause_every_role(self):
        quick_tests.QuickPauseTests.test_each_role_supports_fast_pause_without_exposing_private_notes(self)

    def test_global_pause_restart_clears_actor_holds(self):
        quick_tests.QuickPauseTests.test_global_pause_then_restore_clears_temporary_actor_holds(self)

    def test_group_quick_pause_preserves_other_workers(self):
        quick_tests.QuickPauseTests.test_local_quick_pause_resumes_only_the_selected_group_from_its_summary(self)


if __name__ == "__main__":
    unittest.main()
