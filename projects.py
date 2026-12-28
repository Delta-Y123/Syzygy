"""Private run references and user-selected, immutable collaboration events."""
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
from threading import Lock
from uuid import uuid4

from collab import Timeline, canonical, create_event, device_key, digest, public_id, verify_signature
from research_records import proof_sources


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{32}", value):
        raise ValueError("项目或运行编号无效。")
    return value


def project_graph(runs, run_ids):
    graph, missing = {}, []
    for run_id in run_ids:
        path = runs / identifier(run_id)
        try:
            source = path / "state.json"
            if source.resolve() != source:
                raise ValueError("来源标识不符。")
            state = json.loads(source.read_text(encoding="utf-8"))
            if state["id"] != run_id:
                raise ValueError("来源标识不符。")
            local = {}
            for fact in state["facts"]:
                ref = run_id + "/" + fact["id"]
                public = {"ref": ref, "submission": fact.get("submission_id", ""),
                          "statement": fact["statement"], "argument": fact["argument"],
                          "dependencies": [run_id + "/" + key for key in fact["dependencies"]],
                          "premises": {run_id + "/" + h["id"]: h["statement"]
                                       for h in fact.get("user_premises", [])}}
                public["revision"] = digest(public)
                local[ref] = {"fact": public, "segments": proof_sources(public["argument"]),
                              "review": fact.get("review", ""), "verification": fact.get("verification", {})}
            graph.update(local)
        except (KeyError, TypeError, OSError, ValueError):
            missing.append(run_id)
    return graph, missing


def select_proof(graph, ref):
    """Topological closure, excluding reviews, replay code, checkpoints and messages."""
    selected, visiting = {}, set()

    def visit(key):
        if key in selected:
            return
        if key in visiting or key not in graph:
            raise ValueError("证明依赖成环或缺少来源。")
        visiting.add(key)
        fact = graph[key]["fact"]
        for parent in fact["dependencies"]:
            if parent not in fact["premises"]:
                visit(parent)
        visiting.remove(key)
        selected[key] = fact

    visit(ref)
    return list(selected.values())


def load_timeline(db, project):
    rows = db.execute("SELECT payload FROM events WHERE project=? ORDER BY rowid", (project,))
    return Timeline(project, (json.loads(payload) for payload, in rows))


def store(db, events):
    db.executemany("INSERT INTO events VALUES (?,?,?)",
                   ((e["project"], e["id"], canonical(e)) for e in events))


def database(directory):
    directory.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(directory / "projects.sqlite")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS events(project TEXT, id TEXT PRIMARY KEY, payload BLOB);
        CREATE INDEX IF NOT EXISTS by_project ON events(project);
        CREATE TABLE IF NOT EXISTS links(project TEXT, run TEXT, PRIMARY KEY(project,run));
        CREATE TABLE IF NOT EXISTS bindings(project TEXT PRIMARY KEY, url TEXT, cursor INTEGER);
    """)
    return db


class Projects:
    def __init__(self, runs):
        self.runs = Path(runs).resolve()
        self.directory = self.runs / ".projects"
        self.lock = Lock()

    def dispatch(self, request):
        with self.lock, closing(database(self.directory)) as db, db:
            try:
                key = device_key(self.directory)
            except ImportError:
                raise ValueError("项目功能需要安装 cryptography，请查阅安装说明。") from None
            action = request["action"]
            if action == "references":
                references = {}
                for project, run in db.execute("SELECT project,run FROM links"):
                    references.setdefault(run, []).append(project)
                return {"references": references}
            if action == "list":
                rows = db.execute("SELECT project, payload FROM events ORDER BY rowid")
                catalog = {}
                for project, payload in rows:
                    if project not in catalog:
                        catalog[project] = json.loads(payload)["data"]["title"]
                return {"device": public_id(key), "projects": catalog}
            if action == "create":
                project = uuid4().hex
                event = create_event(key, project, "create", request["data"], [])
                Timeline(project).accept(event)
                store(db, [event])
                return {"project": project}
            project = identifier(request["project"])
            timeline = load_timeline(db, project)
            if action == "import":
                package = dict(request["package"])
                signature = package.pop("signature")
                verify_signature(package["sender"], package, signature)
                if package["version"] != 1 or package["project"] != project:
                    raise ValueError("不兼容的项目包。")
                added = timeline.receive(package["events"])
                owner = next(iter(timeline.events.values()))["author"]
                if request.get("trusted_owner") != owner:
                    raise ValueError("请先通过独立渠道核对负责人的设备公钥。")
                sender = timeline.members.get(package["sender"], {}).get("role")
                if sender not in ("owner", "researcher", "reviewer"):
                    raise ValueError("未登记的发送设备或权限已撤销。")
                store(db, added)
                return {"added": len(added)}
            if not timeline.events:
                raise ValueError("项目不存在。")
            if action == "export":
                if timeline.members.get(public_id(key), {}).get("role") not in ("owner", "researcher", "reviewer"):
                    raise ValueError("当前设备无导出权限。")
                packet = {"version": 1, "project": project, "events": list(timeline.events.values()),
                          "sender": public_id(key)}
                packet["signature"] = key.sign(canonical(packet)).hex()
                if len(canonical(packet)) > 16 * 1024 * 1024:
                    raise ValueError("离线包超过 16 MiB。")
                return packet
            if action == "post":
                kind = request["kind"]
                parents = [timeline.membership] if kind == "member" else request.get("parents", [])
                event = create_event(key, project, kind, request["data"], parents, timeline.membership)
                timeline.accept(event)
                store(db, [event])
                return {"event": event["id"]}
            if action == "link":
                run = identifier(request["run"])
                if not (self.runs / run / "state.json").is_file():
                    raise ValueError("运行不存在。")
                db.execute("INSERT OR IGNORE INTO links VALUES (?,?)", (project, run))
            elif action == "unlink":
                db.execute("DELETE FROM links WHERE project=? AND run=?", (project, identifier(request["run"])))
            elif action in ("bind", "sync", "disconnect"):
                from group_sync import synchronize
                return synchronize(db, key, timeline, request)
            elif action not in ("view", "preview"):
                raise ValueError("未知项目操作。")
            runs = [row[0] for row in db.execute("SELECT run FROM links WHERE project=?", (project,))]
            graph, missing = project_graph(self.runs, runs)
            if action == "preview":
                return {"facts": select_proof(graph, request["ref"])}
            binding = db.execute("SELECT url FROM bindings WHERE project=?", (project,)).fetchone()
            return {"project": project, "members": timeline.members, "events": list(timeline.events.values()),
                    "heads": sorted(timeline.heads), "runs": runs, "missing": missing, "graph": graph,
                    "server": binding[0] if binding else None}
