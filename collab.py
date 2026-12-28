"""Signed project events. Only explicitly published objects enter this log."""
from datetime import datetime, timezone
import hashlib
import json
import os
import re
from uuid import uuid4

import local_credentials


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def device_key(directory):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PrivateFormat, NoEncryption

    path = directory / ("device.dpapi" if os.name == "nt" else "device.key")
    if path.exists():
        raw = path.read_bytes()
        if os.name == "nt":
            raw = local_credentials._crypt(raw, decrypt=True)
        return Ed25519PrivateKey.from_private_bytes(raw)
    key = Ed25519PrivateKey.generate()
    raw = key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    if os.name == "nt":
        raw = local_credentials._crypt(raw)
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as out:
        out.write(raw)
    return key


def public_id(key):
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    return key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()


def create_event(key, project, kind, data, parents, membership=None):
    event = {"project": project, "kind": kind, "data": data, "parents": parents,
             "membership": membership,
             "author": public_id(key), "at": datetime.now(timezone.utc).isoformat(),
             "nonce": uuid4().hex}
    event["signature"] = key.sign(canonical(event)).hex()
    event["id"] = digest(event)
    return event


def verify_signature(author, payload, signature):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(author))
        key.verify(bytes.fromhex(signature), canonical(payload))
    except InvalidSignature:
        raise ValueError("签名无效。") from None


def verify(event, project):
    copy = dict(event)
    identifier = copy.pop("id")
    if digest(copy) != identifier or copy["project"] != project:
        raise ValueError("项目或版本摘要不匹配。")
    signature = copy.pop("signature")
    if set(copy) != {"project", "kind", "data", "parents", "author", "at", "nonce", "membership"}:
        raise ValueError("不支持的事件格式。")
    datetime.fromisoformat(copy["at"])
    if not re.fullmatch("[0-9a-f]{32}", copy["nonce"]):
        raise ValueError("事件标识无效。")
    verify_signature(copy["author"], copy, signature)


FIELDS = {
    "create": {"title", "name"},
    "member": {"key", "name", "role"},
    "task": {"text", "assignee", "state", "anchor"},
    "discussion": {"text", "anchor", "state"},
    "proof": {"text", "anchor", "facts"},
    "review": {"text", "decision"},
    "merge": {"text"},
}


def validate_fact_set(facts):
    if not isinstance(facts, list):
        raise ValueError("证明依赖格式无效。")
    seen = set()
    for fact in facts:
        if set(fact) != {"ref", "statement", "argument", "dependencies", "submission", "premises", "revision"}:
            raise ValueError("共享事实含有未知字段。")
        if not all(isinstance(fact[k], str) for k in ("ref", "submission", "statement", "argument")):
            raise ValueError("证明字段无效。")
        if not isinstance(fact["dependencies"], list) or not isinstance(fact["premises"], dict):
            raise ValueError("前提或依赖格式无效。")
        if fact["ref"] in seen or not set(fact["dependencies"]) <= seen | set(fact["premises"]):
            raise ValueError("依赖缺失、重号或存在环。")
        if not all(isinstance(k, str) and k.split("/")[-1].startswith("H-") and
                   isinstance(v, str) and v.strip() for k, v in fact["premises"].items()):
            raise ValueError("缺少用户给定的前提。")
        if fact["revision"] != digest({k: v for k, v in fact.items() if k != "revision"}):
            raise ValueError("事实版本无效。")
        seen.add(fact["ref"])


class Timeline:
    """Apply incoming changes in dependency order against the local membership."""
    def __init__(self, project, existing=()):
        self.project = project
        self.events = {}
        self.members = {}
        self.membership = None
        self.member_history = {}
        self.heads = set()
        for event in existing:
            self.record(event)

    def record(self, event):
        kind, data = event["kind"], event["data"]
        if kind == "create":
            self.members[event["author"]] = {"name": data["name"], "role": "owner"}
            self.membership = event["id"]
        if kind == "member":
            self.members[data["key"]] = data
            self.membership = event["id"]
        if kind in ("create", "member"):
            self.member_history[self.membership] = dict(self.members)
        if kind in ("task", "proof", "merge"):
            self.heads.difference_update(event["parents"])
            if kind == "merge":
                for review in event["parents"]:
                    self.heads.difference_update(self.events[review]["parents"])
            self.heads.add(event["id"])
        self.events[event["id"]] = event

    def accept(self, event):
        verify(event, self.project)
        if event["id"] in self.events:
            return
        kind, data, author = event["kind"], event["data"], event["author"]
        if kind not in FIELDS or not isinstance(data, dict) or set(data) != FIELDS[kind]:
            raise ValueError("未知事件或字段。")
        for field, value in data.items():
            if field != "facts" and (not isinstance(value, str) or not value.strip()):
                raise ValueError("请填写完整的协作内容。")
        parents = event["parents"]
        if not isinstance(parents, list) or len(set(parents)) != len(parents):
            raise ValueError("父版本格式无效。")
        prior = [self.events[key] for key in parents]
        if event["membership"] != self.membership and (
                kind in ("member", "create") or event["membership"] not in self.events
                or self.events[event["membership"]]["kind"] not in ("create", "member")):
            raise ValueError("无效的成员清单版本。")
        role = self.members.get(author, {}).get("role")
        prior_role = self.member_history.get(event["membership"], {}).get(author, {}).get("role")
        if kind != "create" and role != prior_role:
            raise ValueError("签署版本中的权限已变更。")
        if kind == "create":
            if self.events or parents or event["membership"] is not None:
                raise ValueError("项目已存在。")
        elif kind == "member":
            if role != "owner" or parents != [self.membership] or data["key"] == author:
                raise ValueError("成员清单版本冲突或权限不足。")
            if not re.fullmatch("[a-f0-9]{64}", data["key"]) or data["role"] not in (
                    "researcher", "reviewer", "reader", "removed"):
                raise ValueError("成员设备公钥或权限无效。")
        elif role not in ("owner", "researcher", "reviewer"):
            raise ValueError("当前设备无写入权限。")
        elif kind == "task":
            if role == "reviewer" or (prior and (len(prior) != 1 or prior[0]["kind"] != "task")):
                raise ValueError("无效任务变更。")
            if self.members.get(data["assignee"], {}).get("role") not in ("owner", "researcher"):
                raise ValueError("请选择有研究权限的成员。")
            if data["state"] not in ("待领", "进行", "待审", "退修", "完成"):
                raise ValueError("任务状态无效。")
            if role != "owner" and (data["assignee"] != author or data["state"] in ("退修", "完成")
                                    or prior and prior[0]["data"]["assignee"] != author):
                raise ValueError("仅负责人可分派或验收任务。")
        elif kind == "discussion":
            if data["state"] not in ("讨论", "已解决", "重新打开"):
                raise ValueError("讨论状态无效。")
        elif kind == "proof":
            if role == "reviewer" or any(p["kind"] not in ("proof", "merge") for p in prior):
                raise ValueError("无效的证明修订。")
            validate_fact_set(data["facts"])
            if data["facts"] and data["anchor"] != data["facts"][-1]["ref"]:
                raise ValueError("证明与所选事实不匹配。")
        elif kind == "review":
            if (role not in ("owner", "reviewer") or len(prior) != 1 or prior[0]["kind"] != "proof"
                    or prior[0]["author"] == author or data["decision"] not in ("通过", "退修")):
                raise ValueError("请由其他审阅者独立审阅该版本。")
        elif kind == "merge":
            if role != "owner" or not prior or any(p["kind"] != "review" for p in prior):
                raise ValueError("仅负责人可以合并已审阅证明。")
            for review in prior:
                if review["data"]["decision"] != "通过":
                    raise ValueError("每份证明都需要独立复核通过。")
        self.record(event)

    def receive(self, incoming):
        if not isinstance(incoming, list) or not incoming:
            raise ValueError("项目包为空。")
        if len(incoming) > 10000:
            raise ValueError("单次交换最多 10000 条事件。")
        pending = {}
        for event in incoming:
            verify(event, self.project)
            if event["id"] not in self.events:
                pending[event["id"]] = event
        added = []
        while pending:
            progress = False
            for identifier, event in list(pending.items()):
                if not set(event["parents"]) <= self.events.keys():
                    continue
                if event["membership"] and event["membership"] not in self.events:
                    continue
                if event["kind"] != "create" and event["author"] not in self.members:
                    continue
                self.accept(event)
                added.append(event)
                del pending[identifier]
                progress = True
            if not progress:
                raise ValueError("缺少成员登记或父版本。")
        return added
