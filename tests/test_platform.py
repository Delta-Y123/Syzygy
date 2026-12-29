import json
import os
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app import Workshop, config
from engine import Job, ROLES
import literature
from network_policy import ConsentRequired, NetworkPolicy
import openai_api
from paths import import_runs, manifest


class PlatformTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def test_desktop_session_and_single_writer(self):
        with Workshop(0, self.root, "session") as server:
            with self.assertRaises(OSError):
                Workshop(0, self.root)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/api/health"
                with self.assertRaises(HTTPError) as error:
                    urlopen(url)
                self.assertEqual(error.exception.code, 403)
                with urlopen(Request(url, headers={"X-Syzygy-Session": "session"})) as response:
                    self.assertEqual(json.load(response)["protocol"], 1)
            finally:
                server.shutdown()
                thread.join()
        with Workshop(0, self.root):
            pass

    def test_copy_is_atomic_and_repeatable(self):
        source = self.root / "原始资料"
        run = source / ("a" * 32)
        run.mkdir(parents=True)
        (run / "state.json").write_text(json.dumps({"id": run.name}))
        (run / "settings.json").write_text("{}")
        (run / "TASK.md").write_text("test")
        original = manifest(source)
        with Workshop(0, self.root / "local") as server:
            self.assertEqual(import_runs(source, server.runs_dir)[run.name], "已导入")
            self.assertEqual(import_runs(source, server.runs_dir)[run.name], "已存在")
            self.assertEqual(original, manifest(source))
            (run / "TASK.md").write_text("other")
            self.assertIn("冲突", import_runs(source, server.runs_dir)[run.name])

    def test_default_no_external_research(self):
        job = Mock(network=NetworkPolicy())
        self.assertFalse(literature.research(job, "private", {})["web_search"])
        job.ask.assert_not_called()
        job.retrieve_public_sources.assert_not_called()
        with patch.dict(os.environ, OPENAI_PROXY="http://proxy.invalid"):
            self.assertIs(openai_api.opener_for("http://127.0.0.1"), openai_api.DIRECT)
        for url in ("https://example.com", "https://192.168.1.20"):
            with self.assertRaises(ConsentRequired):
                NetworkPolicy.for_run({}, url, None, {})
        with self.assertRaises(ConsentRequired):
            NetworkPolicy.for_run({"online_search": True}, "http://localhost", None, {})

    def test_offline_launch_keeps_search_route_without_credentials(self):
        options = config({"task": "test", "api_key": "fake-key-12345", "base_url": "http://localhost",
                          "roles": {role: {"model": "fake"} for role in ROLES},
                          "search": {"base_url": "https://search.example", "model": "search-only"}})
        job = Job(self.root, *options)
        saved = json.loads((job.path / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["search"], {"base": "https://search.example/v1", "model": "search-only", "effort": ""})

    def test_limited_search_excludes_private_context(self):
        url = "http://localhost"
        request = {"online_search": True, "search_query": "public", "grants": {"search:public": url}}
        self.assertEqual(NetworkPolicy.for_run(request, url, None, {}).query, "public")
        with self.assertRaises(ConsentRequired):
            NetworkPolicy.for_run({**request, "search_query": ""}, url, None, {})
        job = Mock(network=NetworkPolicy(True, False, "public"))
        job.ask.return_value = {"_web_searched": True}
        literature.research(job, "private", {"search_questions": ["confidential"]})
        self.assertEqual(job.ask.call_args.args[2], {"questions": ["public"]})
        job.retrieve_public_sources.assert_not_called()
