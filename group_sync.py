"""Explicit, two-step project exchange. No background networking."""
import json
import time
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler, Request
from urllib.error import HTTPError
from uuid import uuid4

from collab import Timeline, canonical, digest, public_id
from network_policy import loopback
from openai_api import NoRedirect
from projects import store

MAX_PACKET = 16 * 1024 * 1024


def endpoint(url):
    parts = urlsplit(url)
    if (not parts.hostname or parts.username is not None or parts.query or parts.fragment
            or parts.path not in ("", "/") or any(c.isspace() for c in url)
            or not (parts.scheme == "https" or parts.scheme == "http" and loopback(url))):
        raise ValueError("请输入 HTTPS 服务根地址。本机测试允许 HTTP 回环地址。")
    return url.rstrip("/")


def exchange(url, key, project, events, cursor):
    request = {"project": project, "device": public_id(key), "events": events,
               "timestamp": int(time.time()), "nonce": uuid4().hex, "cursor": cursor}
    request["signature"] = key.sign(canonical(request)).hex()
    body = canonical(request)
    if len(body) > MAX_PACKET:
        raise ValueError("同步包超过 16 MiB。")
    target = Request(url + "/exchange", data=body, headers={"Content-Type": "application/json"})
    try:
        with build_opener(ProxyHandler({}), NoRedirect).open(target, timeout=15) as response:
            result = response.read(MAX_PACKET + 1)
    except HTTPError as error:
        raise ValueError(f"同步被拒绝（{error.code}），请检查成员权限与服务地址。") from None
    if len(result) > MAX_PACKET:
        raise ValueError("同步响应超限。")
    return json.loads(result)


def eligible_events(timeline, remote_ids):
    """Replay the outbox against the relay's current permissions, retaining blocked drafts locally."""
    replica = Timeline(timeline.project, (timeline.events[uid] for uid in remote_ids))
    pending, blocked = [], []
    for uid, event in timeline.events.items():
        if uid in replica.events:
            continue
        try:
            replica.accept(event)
        except (ValueError, KeyError):
            blocked.append(uid)
        else:
            pending.append(event)
    return pending, blocked


def synchronize(db, key, timeline, request):
    project = timeline.project
    if request["action"] == "disconnect":
        db.execute("DELETE FROM bindings WHERE project=?", (project,))
        return {"ok": True}
    url = endpoint(request["url"])
    if request["action"] == "bind":
        db.execute("INSERT OR REPLACE INTO bindings VALUES (?,?,0)", (project, url))
        return {"ok": True}
    row = db.execute("SELECT url,cursor FROM bindings WHERE project=?", (project,)).fetchone()
    if not row or url != row[0]:
        raise ValueError("请先绑定该项目的协作服务。")
    # A preflight checks revocation before disclosing any staged content.
    packet = exchange(url, key, project, [], row[1])
    if packet["events"]:
        added = timeline.receive(packet["events"])
        store(db, added)
    else:
        added = []
    # An offline revocation may have been superseded by a signed reinstatement.
    role = timeline.members.get(public_id(key), {}).get("role")
    if role not in ("owner", "researcher", "reviewer", "reader"):
        raise ValueError("当前设备已撤权。")
    cursor = packet["cursor"]
    pending, blocked = eligible_events(timeline, packet["ids"])
    approval = digest([url, project, packet["ids"], pending])
    sent = 0
    if pending and request.get("approval") == approval:
        result = exchange(url, key, project, pending, cursor)
        if not {event["id"] for event in pending} <= set(result["ids"]):
            raise ValueError("尚未收到确认，请重新同步。")
        cursor = result["cursor"]
        sent = len(pending)
        pending = []
    db.execute("UPDATE bindings SET cursor=? WHERE project=?", (cursor, project))
    return {"added": len(added), "sent": sent, "pending": pending, "blocked": blocked, "approval": approval}
