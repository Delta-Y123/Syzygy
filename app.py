"""Serve the research workspace on this computer."""
import argparse
import hashlib
import hmac
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import shutil
import socket
from threading import Lock, Thread, Timer
from urllib.parse import parse_qs, urlsplit
from urllib.request import ProxyHandler, build_opener
import webbrowser

from engine import (DEFAULT_WORKER_OUTPUT, EFFORTS, Job, MAX_WORKER_OUTPUT, MIN_WORKER_OUTPUT,
                    PAUSE_SUMMARY_SECONDS, ROLES, TERMINAL, add_guidance, atomic_json,
                    guidance_available, now, read_json)
import openai_api
import local_credentials
from network_policy import ConsentRequired, NetworkPolicy, loopback, require
from paths import acquire_writer, import_runs
from projects import Projects


ROOT = Path(__file__).resolve().parent


def workspace_id(directory):
    return hashlib.sha256(str(directory.resolve()).encode("utf-8")).hexdigest()


SERVICE_VERSION = "2026.12.12.research-records.1"
MAX_BODY = 2 * 1024 * 1024
STATIC = {
    "/": ("index.html", "text/html"),
    "/index.html": ("index.html", "text/html"),
    "/app.css": ("app.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/transport.js": ("transport.js", "text/javascript"),
    "/projects.js": ("projects.js", "text/javascript"),
}
ARTIFACTS = {"paper.tex": "application/x-tex", "paper.pdf": "application/pdf"}
RUN_URL = re.compile(r"/api/runs/([0-9a-f]{32})(?:/(stop|pause|resume|retry|actor-pause|guidance|files/[^/]+))?")


def validate_key(value, base):
    if not isinstance(value, str):
        raise ValueError("请输入 API Key。")
    value = value.strip()
    if value == local_credentials.SAVED_TOKEN:
        value = local_credentials.load().get(base, "")
        if not value:
            raise ValueError("该地址没有可用的本机默认密钥，请手动填写。")
    if not re.fullmatch(r"[\x21-\x7e]{10,1024}", value):
        raise ValueError("请输入有效格式的 API Key（10–1024 个可见 ASCII 字符）。")
    return value


def search_route(value, *, online=True):
    """Optional separate endpoint for the literature role's web searches."""
    if value in (None, "", False) or (isinstance(value, dict) and not any(value.values())):
        return None
    if not isinstance(value, dict):
        raise ValueError("请检查检索 API 配置。")
    model = value.get("model")
    if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,200}", model):
        raise ValueError("请为检索 API 选择模型。")
    effort = value.get("effort", "")
    if not isinstance(effort, str) or effort not in EFFORTS:
        raise ValueError("请检查检索 API 的推理模式。")
    base = openai_api.normalize_base(value.get("base_url"))
    return {"base": base,
            "key": validate_key(value.get("api_key"), base) if online else None,
            "model": model, "effort": effort}


def config(body):
    base = openai_api.normalize_base(body.get("base_url"))
    key = validate_key(body.get("api_key"), base)
    search = search_route(body.get("search"), online=body.get("online_search") is True)
    task = body.get("task")
    if not isinstance(task, str) or not task.strip():
        raise ValueError("请导入或填写任务书。")
    if len(task.encode("utf-8")) > 180_000:
        raise ValueError("任务书上限为 180 KB。")
    roles = body.get("roles")
    if not isinstance(roles, dict) or set(roles) != set(ROLES):
        raise ValueError("请为全部角色配置模型。")
    settings = {}
    for role in ROLES:
        setting = roles[role]
        if not isinstance(setting, dict):
            raise ValueError(f"请检查 {role} 的模型配置。")
        model = setting.get("model")
        effort = setting.get("effort", "")
        if (not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,200}", model)
                or not isinstance(effort, str) or effort not in EFFORTS):
            raise ValueError(f"请检查 {role} 的模型和推理模式。")
        settings[role] = {"model": model, "effort": effort}
    max_rounds = body.get("max_rounds", 0)
    if type(max_rounds) is not int or not 0 <= max_rounds <= 1000:
        raise ValueError("轮次上限须在 0–1000 之间。0 表示持续运行。")
    worker_output = body.get("worker_output_tokens", DEFAULT_WORKER_OUTPUT)
    if type(worker_output) is not int or not MIN_WORKER_OUTPUT <= worker_output <= MAX_WORKER_OUTPUT:
        raise ValueError(f"Worker 首次输出上限须在 {MIN_WORKER_OUTPUT:,}–{MAX_WORKER_OUTPUT:,} tokens 之间。")
    return task, settings, key, max_rounds, base, search, worker_output


class Workshop(ThreadingHTTPServer):
    # SO_REUSEADDR permits duplicate listeners on Windows. A second app then
    # appears to start successfully while requests still reach the old service.
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def __init__(self, port, runs_dir, session=None):
        self.session = session
        self.writer = acquire_writer(runs_dir)
        self.runs_dir = runs_dir
        self.projects = Projects(runs_dir)
        self.jobs = {}
        self.jobs_lock = Lock()
        try:
            super().__init__(("127.0.0.1", port), Handler)
        except BaseException:
            self.writer.close()
            raise

    def server_close(self):
        super().server_close()
        self.writer.close()

    def active(self):
        with self.jobs_lock:
            return next((job for job in self.jobs.values() if not job.finished.is_set()), None)

    def get_state(self, run_id, after=0):
        with self.jobs_lock:
            job = self.jobs.get(run_id)
        if job is not None:
            state = job.snapshot(after)
            state["resumable"] = state["status"] in (TERMINAL - {"completed"}) and job.finished.is_set()
            state["pause_supported"] = True
            state["settling"] = state["status"] in TERMINAL and not job.finished.is_set()
            return state
        path = self.runs_dir / run_id / "state.json"
        if not path.is_file():
            raise FileNotFoundError()
        state = read_json(path)
        if state["status"] not in TERMINAL:
            state["status"] = "paused"
            state["error"] = "上一次本地服务已中断。可从最近保存的步骤继续，未完成的调用需要重新执行。"
            state["actors"] = {actor: {**entry, "status": "done", "message": "上一次运行已中断。"}
                               if entry["status"] in ("running", "waiting") else entry
                               for actor, entry in state["actors"].items()}
        state["events"] = [event for event in state["events"] if event["seq"] > after]
        state["resumable"] = state["status"] != "completed"
        state["pause_supported"] = True
        state["pause_modes"] = ["quick", "finish"]
        state["pause_summary_seconds"] = PAUSE_SUMMARY_SECONDS
        preview = Job.__new__(Job)
        preview.path, preview.state = path.parent, state
        checkpoint = path.parent / "resume.json"
        preview.recovery = read_json(checkpoint) if checkpoint.is_file() else preview.recover_legacy()
        state["retry_supported"] = True
        state["retry_actions"] = preview.retry_catalog()
        state["user_guidance"] = preview.recovery.get("user_guidance", [])
        state["guidance_available"] = guidance_available(state, preview.recovery)
        for action in state["retry_actions"].values():
            action["available"] = state["status"] != "completed"
            action["pending"] = False
        return state

    def add_user_guidance(self, run_id, body):
        with self.jobs_lock:
            job = self.jobs.get(run_id)
            if job is not None:
                return job.add_user_guidance(body.get("type"), body.get("content"))
            path = self.runs_dir.resolve() / run_id
            if path.resolve() != path or path.is_symlink():
                raise ValueError("无效的运行路径。")
            state = read_json(path / "state.json")
            recovery_file = path / "resume.json"
            if recovery_file.is_file():
                recovery = read_json(recovery_file)
            else:
                preview = Job.__new__(Job)
                preview.path, preview.state = path, state
                recovery = preview.recover_legacy()
            if not guidance_available(state, recovery):
                raise ValueError("当前运行没有可接收提示的后续研究轮次。")
            item = add_guidance(recovery, body.get("type"), body.get("content"))
            recovery["saved_at"] = now()
            atomic_json(recovery_file, recovery)
            return item

    def history(self):
        runs = []
        if self.runs_dir.is_dir():
            for path in self.runs_dir.iterdir():
                if not re.fullmatch(r"[0-9a-f]{32}", path.name):
                    continue
                try:
                    with self.jobs_lock:
                        job = self.jobs.get(path.name)
                    fields = ("id", "title", "status", "created")
                    if job is not None:
                        with job.lock:
                            summary = {key: job.state[key] for key in fields}
                            finished = job.finished.is_set()
                    else:
                        state = read_json(path / "state.json")
                        if not isinstance(state, dict) or any(not isinstance(state.get(key), str) for key in fields):
                            continue
                        summary = {key: state[key] for key in fields}
                        if summary["status"] not in TERMINAL:
                            summary["status"] = "paused"
                        finished = True
                    summary["deletable"] = finished and summary["status"] in TERMINAL
                    summary["resumable"] = summary["deletable"] and summary["status"] != "completed"
                    runs.append(summary)
                except (OSError, ValueError, KeyError):
                    continue
        return sorted(runs, key=lambda run: run["created"], reverse=True)

    def delete_runs(self, ids):
        if not isinstance(ids, list) or not ids or len(ids) > 5000 or any(
            not isinstance(run_id, str) or not re.fullmatch(r"[0-9a-f]{32}", run_id) for run_id in ids
        ):
            raise ValueError("请选择有效的运行记录。")
        root = self.runs_dir.resolve()
        deleted, skipped = [], []
        with self.jobs_lock:
            for run_id in dict.fromkeys(ids):
                job = self.jobs.get(run_id)
                path = root / run_id
                if job is not None and not job.finished.is_set():
                    skipped.append({"id": run_id, "reason": "运行或清理仍在进行。"})
                    continue
                if (path.resolve() != path or path.is_symlink()
                        or getattr(path, "is_junction", lambda: False)()
                        or not (path / "state.json").is_file()):
                    skipped.append({"id": run_id, "reason": "找不到可删除的运行记录。"})
                    continue
                try:
                    shutil.rmtree(path)
                except OSError:
                    skipped.append({"id": run_id, "reason": "有文件无法删除，请关闭占用的文件后重试。"})
                    continue
                self.jobs.pop(run_id, None)
                deleted.append(run_id)
        return {"deleted": deleted, "skipped": skipped}

    def launch(self, body):
        with self.jobs_lock:
            if any(not job.finished.is_set() for job in self.jobs.values()):
                raise ValueError("已有研究正在运行。请先停止当前运行，或等待完成。")
            options = config(body)
            policy = NetworkPolicy.for_run(body, options[4], options[5], options[1])
            job = Job(self.runs_dir, *options)
            job.network = policy
            self.jobs[job.id] = job
        Thread(target=job.run, name=f"run-{job.id[:8]}", daemon=True).start()
        return job.id

    def resume(self, run_id, body, retry_actor=None, retry_token=None):
        if (retry_actor == "literature" and body.get("online_search") is not True
                and body.get("download_sources") is not True):
            raise ValueError("请先选择联网检索或下载正文，再重试文献任务。")
        with self.jobs_lock:
            if any(not job.finished.is_set() for job in self.jobs.values()):
                raise ValueError("还有研究正在运行或保存。请等到已暂停后再继续。")
            root = self.runs_dir.resolve()
            path = root / run_id
            if (not re.fullmatch(r"[0-9a-f]{32}", run_id) or path.resolve() != path
                    or path.is_symlink() or getattr(path, "is_junction", lambda: False)()):
                raise ValueError("无效的运行路径。")
            state = read_json(path / "state.json")
            if state["status"] == "completed":
                raise ValueError("该运行已完成，请新建研究。")
            saved = read_json(path / "settings.json")
            task = (path / "TASK.md").read_text(encoding="utf-8")
            if body.get("use_current_settings") is True:
                _, roles, key, rounds, base, search, output = config({**body, "task": task})
                saved = {"roles": roles, "max_rounds": rounds, "base_url": base,
                         "worker_output_tokens": output,
                         "search": {k: v for k, v in (search or {}).items() if k != "key"} or None}
            else:
                base = saved["base_url"]
                supplied_base = openai_api.normalize_base(body.get("base_url"))
                token = body.get("api_key") if supplied_base == base and body.get("api_key") else local_credentials.SAVED_TOKEN
                key = validate_key(token, base)
                search = saved.get("search") if body.get("online_search") is True else None
                if search:
                    supplied = body.get("search") or {}
                    search_base = search.get("base", search.get("base_url"))
                    token = (supplied.get("api_key") if supplied.get("base_url")
                             and openai_api.normalize_base(supplied["base_url"]) == search_base
                             and supplied.get("api_key") else local_credentials.SAVED_TOKEN)
                    search = {**search, "base": search_base, "key": validate_key(token, search_base)}
            policy = NetworkPolicy.for_run(body, base, search, saved["roles"])
            job = Job.restore(path, saved, key, search, retry_actor=retry_actor, retry_token=retry_token)
            job.network = policy
            self.jobs[run_id] = job
        Thread(target=job.run, name=f"run-{job.id[:8]}", daemon=True).start()
        return job.id

    def retry(self, run_id, body):
        actor, token = body.get("actor"), body.get("retry_token")
        if (not isinstance(actor, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", actor)
                or not isinstance(token, str) or not re.fullmatch(r"[a-f0-9]{32,64}", token)):
            raise ValueError("请选择有效的出错角色。")
        with self.jobs_lock:
            job = self.jobs.get(run_id)
            if job is not None and not job.finished.is_set():
                accepted = job.request_retry(actor, token)
                return {"id": run_id, "accepted": accepted}
        return {"id": self.resume(run_id, body, retry_actor=actor, retry_token=token), "accepted": True}


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(12)

    def log_message(self, fmt, *args):
        pass

    def allowed(self):
        if self.server.session and not hmac.compare_digest(
                self.headers.get("X-Syzygy-Session", "").encode(), self.server.session.encode()):
            return False
        host = self.headers.get("Host")
        accepted = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        origin = self.headers.get("Origin")
        return (host in accepted and origin in (None, f"http://{host}")
                and self.headers.get("Sec-Fetch-Site") != "cross-site")

    def send_content(self, status, data, content_type, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def json(self, value, status=200):
        self.send_content(status, json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8"),
                          "application/json; charset=utf-8")

    def body(self, limit=MAX_BODY):
        if self.headers.get_content_type() != "application/json":
            raise ValueError("请求必须使用 application/json。")
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= limit:
            raise ValueError("请求内容为空或超出大小限制。")
        data = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("请求必须是一个 JSON 对象。")
        return data

    def do_GET(self):
        try:
            if not self.allowed():
                return self.json({"error": "请通过本机应用地址打开。"}, 403)
            url = urlsplit(self.path)
            path = url.path
            if path in STATIC and not self.server.session:
                file, media_type = STATIC[path]
                return self.send_content(200, (ROOT / file).read_bytes(), media_type + "; charset=utf-8")
            if path == "/api/templates":
                return self.json({
                    "task": (ROOT / "examples" / "kerr_tidal_carter_agent_task.md").read_text(encoding="utf-8-sig"),
                    "example": (ROOT / "examples" / "任务书范例.txt").read_text(encoding="utf-8-sig"),
                })
            if path == "/api/default-connections":
                return self.json(local_credentials.public_defaults())
            if path == "/api/health":
                job = self.server.active()
                return self.json({"service": "research-agent", "version": SERVICE_VERSION,
                                  "protocol": 1, "workspace": workspace_id(self.server.runs_dir),
                                  "active": job.id if job else None})
            if path == "/api/runs":
                return self.json({"runs": self.server.history(), "history_management": True})
            match = RUN_URL.fullmatch(path)
            if match:
                run_id, action = match.groups()
                if action is None:
                    after = max(0, int(parse_qs(url.query).get("after", ["0"])[0]))
                    return self.json(self.server.get_state(run_id, after))
                if action.startswith("files/"):
                    filename = action.split("/")[-1]
                    if filename in ARTIFACTS:
                        file = self.server.runs_dir / run_id / filename
                        return self.send_content(200, file.read_bytes(), ARTIFACTS[filename], filename)
            self.json({"error": "找不到该页面。"}, 404)
        except FileNotFoundError:
            self.json({"error": "找不到该文件或运行记录。"}, 404)
        except (ValueError, OverflowError):
            self.json({"error": "请求参数无效。"}, 400)
        except (ConnectionError, TimeoutError):
            pass

    def do_POST(self):
        try:
            if not self.allowed():
                return self.json({"error": "请通过本机应用地址打开。"}, 403)
            path = urlsplit(self.path).path
            if self.server.session and path in ("/desktop/shutdown", "/desktop/import"):
                data = self.body()
                if self.server.active():
                    raise ValueError("请先暂停研究并等待保存完成。")
                if path == "/desktop/import":
                    return self.json(import_runs(data["source"], self.server.runs_dir))
                Thread(target=self.server.shutdown, daemon=True).start()
                return self.json({"ok": True})
            if path == "/api/projects":
                try:
                    result = self.server.projects.dispatch(self.body(18 * 1024 * 1024))
                    return self.json(result)
                except (KeyError, TypeError, IndexError, RecursionError, AttributeError):
                    raise ValueError("项目包或操作格式无效。") from None
                except OSError:
                    raise ValueError("读写项目或连接协作服务失败。") from None
            if path == "/api/models":
                data = self.body()
                base = openai_api.normalize_base(data.get("base_url"))
                key = validate_key(data.get("api_key"), base)
                probe = data.get("probe") is True
                route = data.get("route")
                if route not in (None, "", "main", "search"):
                    raise ValueError("未知的模型列表用途。")
                if not loopback(base) or probe:
                    require(data, "catalog", base, "允许发送密钥以读取模型列表吗？" +
                            ("将同时探测推理和网页工具能力。" if probe else ""))
                catalog = openai_api.catalog(key, base, probe)
                return self.json({**catalog, "base_url": base, "route": route or "main"})
            if path == "/api/runs":
                return self.json({"id": self.server.launch(self.body())}, 201)
            if path == "/api/runs/delete":
                return self.json(self.server.delete_runs(self.body().get("ids")))
            match = RUN_URL.fullmatch(path)
            if match and match[2] == "stop":
                self.body()
                with self.server.jobs_lock:
                    job = self.server.jobs.get(match[1])
                if job is None:
                    return self.json({"error": "该运行已结束或不在当前服务中。"}, 404)
                job.stop()
                return self.json({"ok": True})
            if match and match[2] == "pause":
                data = self.body()
                with self.server.jobs_lock:
                    job = self.server.jobs.get(match[1])
                if job is None:
                    raise ValueError("该运行不在当前服务中，可直接从保存的记录继续。")
                job.pause(data.get("mode", "quick"))
                return self.json({"ok": True})
            if match and match[2] == "actor-pause":
                data = self.body()
                with self.server.jobs_lock:
                    job = self.server.jobs.get(match[1])
                if job is None:
                    raise ValueError("请先继续这条研究运行。")
                job.set_actor_pause(data.get("actor"), data.get("mode"))
                return self.json({"ok": True})
            if match and match[2] == "guidance":
                return self.json(self.server.add_user_guidance(match[1], self.body()), 201)
            if match and match[2] == "resume":
                return self.json({"id": self.server.resume(match[1], self.body())})
            if match and match[2] == "retry":
                return self.json(self.server.retry(match[1], self.body()))
            self.json({"error": "找不到该接口。"}, 404)
        except ConsentRequired as error:
            self.json({"error": str(error), "scope": error.scope, "destination": error.destination}, 403)
        except openai_api.APIError as error:
            status = error.status if error.status in (400, 401, 403, 429) else 502
            self.json({"error": str(error)}, status)
        except (ValueError, OverflowError) as error:
            self.json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        except FileNotFoundError:
            self.json({"error": "找不到该运行的任务或恢复文件。"}, 404)
        except (ConnectionError, TimeoutError):
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--runs-dir", type=Path, default=ROOT / "runs")
    parser.add_argument("--open", action="store_true", help="Open the dashboard in a browser")
    options = parser.parse_args()
    try:
        server = Workshop(options.port, options.runs_dir.resolve())
    except OSError:
        if not options.open:
            raise
        url = f"http://127.0.0.1:{options.port}/"
        try:
            opener = build_opener(ProxyHandler({}))
            with opener.open(url + "api/health", timeout=2) as response:
                existing = json.load(response)
        except (OSError, ValueError):
            existing = {}
        if (existing.get("service") == "research-agent" and existing.get("version") == SERVICE_VERSION
                and existing.get("workspace") == workspace_id(options.runs_dir)):
            webbrowser.open(url)
            return
        parser.exit(1, f"端口 {options.port} 已被占用。请关闭占用该端口的旧服务后重启。\n")
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Research Agent · {url}", flush=True)
        if options.open:
            launch = Timer(0.2, webbrowser.open, args=(url,))
            launch.daemon = True
            launch.start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            with server.jobs_lock:
                for job in server.jobs.values():
                    job.stop()


if __name__ == "__main__":
    main()
