"""Serve the research workspace on this computer."""
import argparse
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

from engine import (ALL_ROLES, DEFAULT_WORKER_OUTPUT, EFFORTS, Job, MAX_WORKER_OUTPUT, MIN_WORKER_OUTPUT,
                    OPTIONAL_ROLES, PAUSE_SUMMARY_SECONDS, ROLES, TERMINAL, add_guidance, atomic_json,
                    guidance_available, now, read_json)
import coordinator as coordinator_mod
import openai_api
import local_credentials
import chatgpt_auth
import api_vault
import paths


ROOT = paths.bundle_root()
SERVICE_VERSION = "2026.11.29.research-records.1"
MAX_BODY = 2 * 1024 * 1024
STATIC = {
    "/": ("index.html", "text/html"),
    "/index.html": ("index.html", "text/html"),
    "/app.css": ("app.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/markdown_preview.js": ("markdown_preview.js", "text/javascript"),
    "/i18n.js": ("i18n.js", "text/javascript"),
}
BINARY_STATIC = {
    "/favicon.ico": ("assets/syzygy.ico", "image/x-icon"),
    "/assets/syzygy.ico": ("assets/syzygy.ico", "image/x-icon"),
    "/assets/logo.png": ("assets/logo.png", "image/png"),
    "/vendor/katex/katex.min.js": ("vendor/katex/katex.min.js", "text/javascript; charset=utf-8"),
    "/vendor/katex/katex.min.css": ("vendor/katex/katex.min.css", "text/css; charset=utf-8"),
}
KATEX_FONT_URL = re.compile(r"/vendor/katex/fonts/([A-Za-z0-9_.-]+\.woff2)")
ARTIFACTS = {"paper.tex": "application/x-tex", "paper.pdf": "application/pdf"}
RUN_URL = re.compile(r"/api/runs/([0-9a-f]{32})(?:/(stop|pause|resume|retry|actor-pause|guidance|files/[^/]+))?")


def _reconstruct_verification_graphs(events):
    """Build latest per-worker verification DAG graphs from archived events when missing."""
    graphs = {}
    unit_statuses = {}
    for event in events or []:
        actor = event.get("actor") or ""
        plan_match = re.fullmatch(r"main-review-(worker-\d+)", actor)
        if plan_match and isinstance(event.get("review_plan"), dict):
            worker = plan_match.group(1)
            units = event["review_plan"].get("units")
            if isinstance(units, dict) and units:
                parsed = {}
                for uid, u in units.items():
                    if not isinstance(u, dict):
                        continue
                    unit_id = str(u.get("id") or uid)
                    parsed[unit_id] = {
                        "id": unit_id,
                        "title": str(u.get("title") or unit_id),
                        "status": "pending",
                        "depends_on": list(u.get("depends_on") or []),
                        "mode": str(u.get("mode") or "check"),
                    }
                if parsed:
                    graphs[worker] = {"units": parsed}
                    unit_statuses[worker] = {}
            continue
        part_match = re.fullmatch(r"verifier-(worker-\d+)-part-(.+)", actor)
        if part_match and part_match.group(1) in graphs:
            worker, part_id = part_match.group(1), part_match.group(2)
            units = graphs[worker]["units"]
            if part_id in units:
                verdict = (event.get("unit_review") or {}).get("verdict")
                st = event.get("status")
                msg = str(event.get("message") or "")
                if verdict == "accept" or (st == "done" and "通过" in msg):
                    units[part_id]["status"] = "pass"
                elif verdict == "repair" or "退回" in msg or "修订" in msg:
                    units[part_id]["status"] = "repair"
                elif verdict == "undetermined":
                    units[part_id]["status"] = "undetermined"
                elif st == "running":
                    units[part_id]["status"] = "running"
                elif st == "done" and units[part_id]["status"] == "pending":
                    units[part_id]["status"] = "pass"
    return graphs


def _run_metadata(run_dir):
    """Read non-secret task text and saved settings summary for display."""
    meta = {}
    task_file = run_dir / "TASK.md"
    if task_file.is_file():
        try:
            meta["task_text"] = task_file.read_text(encoding="utf-8")
        except OSError:
            pass
    settings_file = run_dir / "settings.json"
    if settings_file.is_file():
        try:
            saved = read_json(settings_file)
            if isinstance(saved, dict):
                search = saved.get("search")
                safe_search = None
                if isinstance(search, dict):
                    safe_search = {k: search[k] for k in ("base", "base_url", "model", "effort") if k in search}
                meta["saved_settings"] = {
                    "roles": saved.get("roles") if isinstance(saved.get("roles"), dict) else {},
                    "base_url": saved.get("base_url") or "",
                    "max_rounds": saved.get("max_rounds", 0),
                    "worker_output_tokens": saved.get("worker_output_tokens", DEFAULT_WORKER_OUTPUT),
                    "search": safe_search,
                    "chatgpt_connected": bool(saved.get("chatgpt_connection")),
                }
        except (OSError, ValueError):
            pass
    return meta


def validate_key(value, base):
    if chatgpt_auth.is_connection(value):
        return chatgpt_auth.validate_connection(value, base)
    if not isinstance(value, str):
        raise ValueError("请输入 API Key。")
    value = value.strip()
    if api_vault.is_token(value):
        value = api_vault.resolve(value, base)
    if value == local_credentials.SAVED_TOKEN:
        value = local_credentials.load().get(base, "")
        if not value:
            raise ValueError("该地址没有可用的本机默认密钥，请手动填写。")
    if not re.fullmatch(r"[\x21-\x7e]{10,1024}", value):
        raise ValueError("请输入有效格式的 API Key（10–1024 个可见 ASCII 字符）。")
    return value


def search_route(value):
    """Optional Backup API Channel (for literature web search when primary lacks web, and Coordinator failover)."""
    if value in (None, "", False) or (isinstance(value, dict) and not any(value.values())):
        return None
    if not isinstance(value, dict):
        raise ValueError("请检查备用 API 通道配置。")
    model = value.get("model")
    if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,200}", model):
        raise ValueError("请为备用 API 通道选择模型。")
    effort = value.get("effort", "")
    if not isinstance(effort, str) or effort not in EFFORTS:
        raise ValueError("请检查备用 API 通道的推理模式。")
    base = openai_api.normalize_base(value.get("base_url"))
    return {"base": base,
            "key": validate_key(value.get("api_key"), base),
            "model": model, "effort": effort}


def config(body):
    base = openai_api.normalize_base(body.get("base_url"))
    key = validate_key(body.get("api_key"), base)
    search = search_route(body.get("backup") if body.get("backup") is not None else body.get("search"))
    task = body.get("task")
    if not isinstance(task, str) or not task.strip():
        raise ValueError("请导入或填写任务书。")
    if len(task.encode("utf-8")) > 180_000:
        raise ValueError("任务书上限为 180 KB。")
    roles = body.get("roles")
    if not isinstance(roles, dict) or not set(ROLES) <= set(roles) or not set(roles) <= set(ALL_ROLES):
        raise ValueError("请为全部核心角色配置模型。")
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
    for role in OPTIONAL_ROLES:
        setting = roles.get(role)
        if not setting or (isinstance(setting, dict) and not str(setting.get("model") or "").strip()):
            continue
        if not isinstance(setting, dict):
            raise ValueError(f"请检查 {role} 的模型配置。")
        model = str(setting.get("model") or "").strip()
        effort = setting.get("effort", "")
        if (not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,200}", model)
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

    def __init__(self, port, runs_dir):
        self.runs_dir = runs_dir
        self.jobs = {}
        self.jobs_lock = Lock()
        super().__init__(("127.0.0.1", port), Handler)

    def get_state(self, run_id, after=0):
        with self.jobs_lock:
            job = self.jobs.get(run_id)
        if job is not None:
            state = job.snapshot(after)
            state["resumable"] = state["status"] in (TERMINAL - {"completed"}) and job.finished.is_set()
            state["pause_supported"] = True
            state["settling"] = state["status"] in TERMINAL and not job.finished.is_set()
            if after == 0:
                state.update(_run_metadata(job.path))
            return state
        path = self.runs_dir / run_id / "state.json"
        if not path.is_file():
            raise FileNotFoundError()
        state = read_json(path)
        all_events = state.get("events") or []
        if not state.get("verification_graphs"):
            reconstructed = _reconstruct_verification_graphs(all_events)
            if reconstructed:
                state["verification_graphs"] = reconstructed
        if state["status"] not in TERMINAL:
            state["status"] = "paused"
            state["error"] = "上一次本地服务已中断。可从最近保存的步骤继续，未完成的调用需要重新执行。"
            state["actors"] = {actor: {**entry, "status": "done", "message": "上一次运行已中断。"}
                               if entry["status"] in ("running", "waiting") else entry
                               for actor, entry in state["actors"].items()}
        state["events"] = [event for event in all_events if event["seq"] > after]
        state["event_total_count"] = len(all_events)
        state["resumable"] = state["status"] != "completed"
        state["pause_supported"] = True
        state["pause_modes"] = ["quick", "finish"]
        state["pause_summary_seconds"] = PAUSE_SUMMARY_SECONDS
        preview = Job.__new__(Job)
        preview.path, preview.state = path.parent, state
        preview.lock = Lock()
        preview.roles = {}
        preview._search = None
        task_path = path.parent / "TASK.md"
        preview.task = task_path.read_text(encoding="utf-8") if task_path.is_file() else ""
        settings_path = path.parent / "settings.json"
        if settings_path.is_file():
            try:
                saved_cfg = read_json(settings_path)
                if isinstance(saved_cfg, dict) and isinstance(saved_cfg.get("roles"), dict):
                    preview.roles = saved_cfg["roles"]
                if isinstance(saved_cfg, dict) and isinstance(saved_cfg.get("search"), dict):
                    preview._search = saved_cfg["search"]
            except (OSError, ValueError):
                pass
        checkpoint = path.parent / "resume.json"
        preview.recovery = read_json(checkpoint) if checkpoint.is_file() else preview.recover_legacy()
        preview.coordinator = coordinator_mod.Coordinator(preview)
        baseline_disp = preview.coordinator.fallback_display()
        if not state.get("display"):
            state["display"] = baseline_disp
        else:
            # Ensure legacy displays always carry fresh zh/en sub-objects and stage headlines
            disp = state["display"]
            if not isinstance(disp.get("zh"), dict):
                disp["zh"] = baseline_disp["zh"]
            if not isinstance(disp.get("en"), dict):
                disp["en"] = baseline_disp["en"]
            disp["zh"]["stage_headline"] = baseline_disp["zh"]["stage_headline"]
            disp["en"]["stage_headline"] = baseline_disp["en"]["stage_headline"]
            disp["stage_headline"] = baseline_disp["stage_headline"]
        state["coordinator"] = preview.coordinator.public_state()
        state["retry_supported"] = True
        state["retry_actions"] = preview.retry_catalog()
        state["user_guidance"] = preview.recovery.get("user_guidance", [])
        state["guidance_available"] = guidance_available(state, preview.recovery)
        for action in state["retry_actions"].values():
            action["available"] = state["status"] != "completed"
            action["pending"] = False
        if after == 0:
            state.update(_run_metadata(path.parent))
        return state

    def add_user_guidance(self, run_id, body):
        delivery_mode = body.get("delivery_mode", "auto")
        max_wait_rounds = body.get("max_wait_rounds")
        target_scope = body.get("target_scope", "auto")
        with self.jobs_lock:
            job = self.jobs.get(run_id)
        if job is not None:
            return job.add_user_guidance(
                body.get("type"), body.get("content"),
                delivery_mode=delivery_mode,
                max_wait_rounds=max_wait_rounds,
                target_scope=target_scope,
            )
        with self.jobs_lock:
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
            item = add_guidance(
                recovery, body.get("type"), body.get("content"),
                delivery_mode=delivery_mode,
                max_wait_rounds=max_wait_rounds,
                target_scope=target_scope,
            )
            # Deterministically compute base/deadline schedule on paused runs
            preview = Job.__new__(Job)
            preview.path, preview.state, preview.recovery = path, state, recovery
            preview.lock, preview.roles, preview._search, preview.task = Lock(), {}, None, ""
            coordinator_mod.Coordinator(preview).schedule_guidance(item)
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
                            disp = job.state.get("display") or {}
                            plan_i18n = (job.state.get("plan") or {}).get("display_i18n") or {}
                            title_en = (disp.get("en") or {}).get("title") or (plan_i18n.get("en") or {}).get("title")
                            if title_en:
                                summary["title_en"] = title_en
                            finished = job.finished.is_set()
                    else:
                        state = read_json(path / "state.json")
                        if not isinstance(state, dict) or any(not isinstance(state.get(key), str) for key in fields):
                            continue
                        summary = {key: state[key] for key in fields}
                        disp = state.get("display") or {}
                        plan_i18n = (state.get("plan") or {}).get("display_i18n") or {}
                        title_en = (disp.get("en") or {}).get("title") or (plan_i18n.get("en") or {}).get("title")
                        if title_en:
                            summary["title_en"] = title_en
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
            primary_web = body.get("primary_web_capable") if isinstance(body.get("primary_web_capable"), bool) else None
            job = Job(self.runs_dir, *config(body), primary_web_capable=primary_web)
            self.jobs[job.id] = job
        Thread(target=job.run, name=f"run-{job.id[:8]}", daemon=True).start()
        return job.id

    def resume(self, run_id, body, retry_actor=None, retry_token=None):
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
                primary_web = body.get("primary_web_capable") if isinstance(body.get("primary_web_capable"), bool) else None
                saved = {"roles": roles, "max_rounds": rounds, "base_url": base,
                         "worker_output_tokens": output,
                         **({"primary_web_capable": primary_web} if primary_web is not None else {}),
                         "search": {k: v for k, v in (search or {}).items() if k != "key"} or None}
            else:
                base = saved["base_url"]
                supplied_base = openai_api.normalize_base(body.get("base_url"))
                token = saved.get("chatgpt_connection") or (
                    body.get("api_key") if supplied_base == base and body.get("api_key") else local_credentials.SAVED_TOKEN)
                key = validate_key(token, base)
                search = saved.get("search")
                if search:
                    supplied = body.get("backup") or body.get("search") or {}
                    search_base = search.get("base", search.get("base_url"))
                    token = search.get("chatgpt_connection") or (supplied.get("api_key") if supplied.get("base_url")
                             and openai_api.normalize_base(supplied["base_url"]) == search_base
                             and supplied.get("api_key") else local_credentials.SAVED_TOKEN)
                    search = {**search, "base": search_base, "key": validate_key(token, search_base)}
            if chatgpt_auth.is_connection(key):
                saved["chatgpt_connection"] = key
            if search and chatgpt_auth.is_connection(search.get("key")):
                search["chatgpt_connection"] = search["key"]
                saved["search"] = {k: v for k, v in search.items() if k != "key"}
            job = Job.restore(path, saved, key, search, retry_actor=retry_actor, retry_token=retry_token)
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
                         "default-src 'self'; font-src 'self' data:; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
        if filename:
            disposition = "inline" if parse_qs(urlsplit(self.path).query).get("inline") == ["1"] else "attachment"
            self.send_header("Content-Disposition", f'{disposition}; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def json(self, value, status=200):
        self.send_content(status, json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8"),
                          "application/json; charset=utf-8")

    def body(self):
        if self.headers.get_content_type() != "application/json":
            raise ValueError("请求必须使用 application/json。")
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= MAX_BODY:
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
            if path in STATIC:
                file, media_type = STATIC[path]
                return self.send_content(200, (ROOT / file).read_bytes(), media_type + "; charset=utf-8")
            if path in BINARY_STATIC:
                file, media_type = BINARY_STATIC[path]
                asset = ROOT / file
                if asset.is_file():
                    return self.send_content(200, asset.read_bytes(), media_type)
                return self.json({"error": "找不到该资源。"}, 404)
            font_match = KATEX_FONT_URL.fullmatch(path)
            if font_match:
                font_file = ROOT / "vendor" / "katex" / "fonts" / font_match.group(1)
                if font_file.is_file():
                    return self.send_content(200, font_file.read_bytes(), "font/woff2")
                return self.json({"error": "找不到字体文件。"}, 404)
            if path == "/api/credentials":
                return self.json({"credentials": api_vault.list_entries()})
            if path == "/api/templates":
                return self.json({
                    "task": (ROOT / "examples" / "kerr_tidal_carter_agent_task.md").read_text(encoding="utf-8-sig"),
                    "example": (ROOT / "examples" / "任务书范例.txt").read_text(encoding="utf-8-sig"),
                })
            if path == "/api/default-connections":
                return self.json(local_credentials.public_defaults())
            if path == "/api/chatgpt/status":
                return self.json(chatgpt_auth.status())
            if path == "/api/health":
                return self.json({"service": "research-agent", "version": SERVICE_VERSION})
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
        except chatgpt_auth.AuthError as error:
            self.json({"error": str(error)}, error.status)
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
            if path == "/api/chatgpt/connect":
                self.body()
                return self.json(chatgpt_auth.begin())
            if path == "/api/chatgpt/use-api":
                self.body()
                chatgpt_auth.use_api()
                return self.json({"ok": True})
            if path == "/api/credentials":
                data = self.body()
                entry = api_vault.save_entry(
                    data.get("scope", "main"),
                    data.get("base_url", ""),
                    data.get("api_key", ""),
                    data.get("label", ""),
                )
                return self.json({"credential": entry, "credentials": api_vault.list_entries()}, 201)
            if path == "/api/credentials/delete":
                data = self.body()
                deleted = api_vault.delete_entry(data.get("id", ""))
                return self.json({"deleted": deleted, "credentials": api_vault.list_entries()})
            if path == "/api/models":
                data = self.body()
                base = openai_api.normalize_base(data.get("base_url"))
                key = validate_key(data.get("api_key"), base)
                probe = data.get("probe") is True
                route = data.get("route")
                if route not in (None, "", "main", "search", "backup"):
                    raise ValueError("未知的模型列表用途。")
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
        except (openai_api.APIError, chatgpt_auth.AuthError) as error:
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
    parser.add_argument("--open", action="store_true", help="Open the dashboard in a browser")
    options = parser.parse_args()
    try:
        server = Workshop(options.port, paths.runs_root())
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
        if existing.get("service") == "research-agent" and existing.get("version") == SERVICE_VERSION:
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
