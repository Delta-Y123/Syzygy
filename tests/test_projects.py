from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from collab import Timeline
from group_server import server
from projects import Projects


class ProjectTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.a = Projects(self.root / "a")
        self.b = Projects(self.root / "b")
        self.owner = self.a.dispatch({"action": "list"})["device"]
        self.member = self.b.dispatch({"action": "list"})["device"]
        self.project = self.a.dispatch({"action": "create", "data": {"title": "几何", "name": "甲"}})["project"]

    def call(self, device, action, **data):
        return device.dispatch({"action": action, "project": self.project, **data})

    def send(self, src, dst):
        return self.call(dst, "import", trusted_owner=self.owner, package=self.call(src, "export"))["added"]

    def post(self, device, kind, parents=(), **data):
        return self.call(device, "post", kind=kind, parents=list(parents), data=data)["event"]

    def enroll(self, role):
        self.post(self.a, "member", key=self.member, name="乙", role=role)

    def test_isolated_graph_and_private_fields(self):
        for run in ("c" * 32, "d" * 32):
            directory = self.a.runs / run
            directory.mkdir()
            fact = {"id": "F-1", "submission_id": "S-1", "statement": run,
                    "argument": "## [P-test]\ntext", "dependencies": ["H-1"],
                    "user_premises": [{"id": "H-1", "statement": "assume X"}],
                    "review": "PRIVATE", "replay": "PRIVATE"}
            other = {**fact, "id": "F-2", "submission_id": "S-2", "dependencies": ["F-1"], "user_premises": []}
            state = {"id": run, "facts": [fact, other], "task": "PRIVATE"}
            (directory / "state.json").write_text(json.dumps(state))
            self.call(self.a, "link", run=run)
        graph = self.call(self.a, "view")["graph"]
        self.assertEqual(len(graph), 4)
        ref = run + "/F-2"
        proof = self.call(self.a, "preview", ref=ref)["facts"]
        self.assertEqual(len(proof), 2)
        self.assertEqual(graph[ref]["segments"][0]["id"], "P-test")
        self.assertEqual(proof[0]["premises"][run + "/H-1"], "assume X")
        self.post(self.a, "proof", text="证明", anchor=ref, facts=proof)
        self.assertNotIn("PRIVATE", json.dumps(self.call(self.a, "export")))
        with self.assertRaises(ValueError):
            self.post(self.a, "proof", text="缺依赖", anchor=ref, facts=proof[1:])
        (directory / "state.json").unlink()
        self.assertEqual(self.call(self.a, "view")["missing"], [run])

    def test_offline_assign_discuss_fork_review_merge(self):
        self.enroll("researcher")
        task = self.post(self.a, "task", assignee=self.member, text="证明", state="待领", anchor="T")
        self.assertEqual(self.send(self.a, self.b), 3)
        self.assertEqual(self.send(self.a, self.b), 0)
        self.post(self.b, "task", [task], assignee=self.member, text="证明", state="进行", anchor="T")
        self.post(self.b, "discussion", [task], text="x > 0?", anchor="P-1", state="讨论")
        proof = self.post(self.b, "proof", text="第一稿", anchor="T", facts=[])
        self.send(self.b, self.a)
        self.post(self.a, "proof", [proof], text="甲稿", anchor="T", facts=[])
        revised = self.post(self.b, "proof", [proof], text="乙稿", anchor="T", facts=[])
        self.send(self.b, self.a)
        self.assertEqual(len(self.call(self.a, "view")["heads"]), 3)
        with self.assertRaises(ValueError):
            self.post(self.b, "review", [revised], text="自审", decision="通过")
        review = self.post(self.a, "review", [revised], text="复核", decision="通过")
        self.post(self.a, "merge", [review], text="采用乙稿，保留甲稿")
        self.send(self.a, self.b)
        self.assertEqual(self.call(self.b, "view")["events"][-1]["parents"], [review])
        self.assertEqual(self.call(self.b, "view")["graph"], {})
        events = self.call(self.b, "view")["events"]
        self.assertEqual(len(Timeline(self.project).receive(events[::-1])), len(events))

    def test_untrusted_or_tampered_packages_are_atomic(self):
        self.enroll("reader")
        packet = self.call(self.a, "export")
        with self.assertRaises(ValueError):
            self.call(self.b, "import", trusted_owner=self.member, package=packet)
        changed = deepcopy(packet)
        changed["events"][0]["data"]["title"] = "other"
        with self.assertRaises(ValueError):
            self.call(self.b, "import", trusted_owner=self.owner, package=changed)
        self.assertFalse(self.call(self.b, "list")["projects"])
        self.send(self.a, self.b)
        with self.assertRaises(ValueError):
            self.post(self.b, "member", key=self.owner, name="假", role="removed")

    def test_sync_preflight_retry_and_revocation(self):
        self.enroll("researcher")
        self.send(self.a, self.b)
        with server(self.root / "relay", 0, self.project, self.owner) as relay:
            thread = Thread(target=relay.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{relay.server_port}"
                def sync(device, **extra):
                    return self.call(device, "sync", url=url, **extra)

                with self.assertRaises(ValueError):
                    sync(self.a)
                for device in (self.a, self.b):
                    self.call(device, "bind", url=url)
                approval = sync(self.a)["approval"]
                self.assertEqual(sync(self.a, approval=approval)["sent"], 2)
                self.assertEqual(sync(self.a, approval=approval)["sent"], 0)
                self.post(self.b, "discussion", text="共享", anchor="P", state="讨论")
                approval = sync(self.b)["approval"]
                self.post(self.b, "discussion", text="追加", anchor="P", state="讨论")
                self.assertEqual(sync(self.b, approval=approval)["sent"], 0)
                self.assertEqual(sync(self.b, approval=sync(self.b)["approval"])["sent"], 2)
                self.assertEqual(sync(self.a)["added"], 2)
                draft = self.post(self.b, "proof", text="草稿", anchor="T", facts=[])
                self.enroll("reviewer")
                sync(self.a, approval=sync(self.a)["approval"])
                self.assertEqual(sync(self.b)["blocked"], [draft])
                self.post(self.b, "discussion", text="新意见", anchor="P", state="讨论")
                self.assertEqual(sync(self.b, approval=sync(self.b)["approval"])["sent"], 1)
                self.assertEqual(sync(self.a)["added"], 1)
                self.enroll("removed")
                self.send(self.a, self.b)
                # The offline revocation must still prevent sending to a stale relay.
                with self.assertRaisesRegex(ValueError, "撤权"):
                    sync(self.b, approval=approval)
                sync(self.a, approval=sync(self.a)["approval"])
                with self.assertRaises(ValueError):
                    sync(self.b, approval=approval)
                self.enroll("reviewer")
                sync(self.a, approval=sync(self.a)["approval"])
                self.assertEqual(sync(self.b)["added"], 1)
                self.assertEqual(self.call(self.b, "view")["members"][self.member]["role"], "reviewer")
                self.call(self.a, "disconnect")
                with self.assertRaises(ValueError):
                    sync(self.a)
            finally:
                relay.shutdown()
                thread.join()
        self.assertEqual(len(self.call(self.a, "view")["events"]), 8)
