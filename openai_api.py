"""Client for OpenAI Responses-compatible endpoints (official API or a compatible gateway)."""
from hashlib import sha256
import ipaddress
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

import chatgpt_auth

DEFAULT_BASE = "https://api.openai.com/v1"
PROBE_LIMIT = 32
PROBE_WORKERS = 6
PROBE_TIMEOUT = 20
PROBE_DEADLINE = 100
FALLBACK_FIELDS = ("text", "tool_choice", "include", "store", "reasoning")
CONSTRAINT = re.compile(r"(above|at least|minimum|must be|requires)", re.I)
BYPASS_HINT = re.compile(r"(网络环境|地区|区域|地域|network environment|region|country|geo)", re.I)
FIELD_HINT = re.compile(
    r"(unsupported|not supported|unknown|unrecognized|invalid|extra|unexpected"
    r"|validation error|cannot be forced|does not accept|not allowed|grammar"
    r"|requires a function call|requires at least one tool)", re.I)
TRANSIENT = (URLError, TimeoutError, ConnectionError)
RETRIES = 2


def _timeout(default):
    """Read the request timeout from OPENAI_TIMEOUT, falling back to `default` seconds."""
    try:
        value = int(os.environ.get("OPENAI_TIMEOUT", "").strip())
    except ValueError:
        return default
    return value if 10 <= value <= 3600 else default


class APIError(RuntimeError):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


class ModelOutputError(APIError):
    """The service replied successfully, but the model's text was unusable."""


class WebUnavailable(APIError):
    """The endpoint rejected the web-search tool, so it cannot search at all.

    A model that merely chose not to search is a different case: the tool was
    accepted and search stayed available. Callers read `_web_searched` for that.
    """


class Incomplete(APIError):
    """The response stopped early; `reason` names why (e.g. max_output_tokens)."""

    def __init__(self, reason, usage=None, limit=None):
        self.reason = reason
        self.usage = usage if isinstance(usage, dict) else {}
        self.limit = limit
        self.output_tokens = self.usage.get("output_tokens")
        text = f"模型响应未完成（{reason}）。"
        if reason == "max_output_tokens" and limit is not None:
            text = f"模型输出达到上限 {limit:,} tokens，未生成完整提交。"
            if type(self.output_tokens) is int:
                text += f" API 报告实际输出 {self.output_tokens:,} tokens。"
        super().__init__(text)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# Ignore system proxy settings by default: campus gateways reject traffic that arrives
# through a foreign exit node, and urllib would otherwise pick up the Windows proxy
# registry entry automatically. Set OPENAI_PROXY to route through a proxy deliberately.
DIRECT = build_opener(ProxyHandler({}), NoRedirect)


def opener_for(base=None):
    """Return the opener for outbound API calls.

    OpenRouter inherits the system proxy; other providers default to direct.
    OPENAI_PROXY explicitly overrides either default.
    """
    proxy = os.environ.get("OPENAI_PROXY", "").strip()
    if not proxy:
        if base and urlsplit(base).hostname == "openrouter.ai":
            return build_opener(ProxyHandler(), NoRedirect)
        return DIRECT
    return build_opener(ProxyHandler({"http": proxy, "https": proxy}), NoRedirect)


def _label(url):
    parts = urlsplit(url)
    return parts.netloc or parts.hostname or url


def endpoint_host(url):
    return _label(url)


def _local(host):
    if host in {"localhost", "localhost.localdomain"}:
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_private


def normalize_base(value):
    """Return the request base URL for a bare host, an /v1 URL, or a gateway path."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return DEFAULT_BASE
    if not isinstance(value, str):
        raise ValueError("API 地址格式无效。")
    try:
        parts = urlsplit(value.strip())
    except ValueError:
        raise ValueError("API 地址格式无效。") from None
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
        raise ValueError("API 地址须为 http(s)://主机/路径，且不能包含账号信息。")
    if parts.query or parts.fragment:
        raise ValueError("API 地址不能包含查询参数或片段。")
    if parts.scheme == "http" and not _local(parts.hostname):
        raise ValueError("非本机地址须使用 https。")
    path = parts.path.rstrip("/")
    if path.endswith("/responses"):
        path = path[: -len("/responses")].rstrip("/")
    if parts.hostname == "openrouter.ai" and path in ("", "/v1", "/api"):
        path = "/api/v1"
    return f"{parts.scheme}://{parts.netloc}{path or '/v1'}"


def _stream_response(response, progress, on_event=None, control=None):
    phase = "connected"
    for line in response:
        if control:
            control.check()
        if not line.startswith(b"data:"):
            continue
        data = line[5:].strip()
        if data == b"[DONE]":
            break
        try:
            event = json.loads(data)
        except ValueError:
            raise APIError("流式响应含有无效 JSON。") from None
        kind = event.get("type", "")
        if on_event:
            on_event(event)
        if kind in {"response.completed", "response.incomplete", "response.failed"}:
            if isinstance(event.get("response"), dict):
                return event["response"]
            break
        if kind == "error":
            detail = str((event.get("error") or event).get("message") or "未知错误")
            raise APIError("流式响应出错：" + re.sub(r"\bsk-[\w-]+", "[已隐藏]", detail)[:500])
        current = None
        if kind in {"response.created", "response.in_progress"} and phase is None:
            current = "connected"
        elif kind.startswith(("response.reasoning", "response.reasoning_summary")):
            current = "reasoning"
        elif kind == "response.output_text.delta":
            current = "writing"
        if current and current != phase:
            phase = current
            progress(phase)
        else:
            progress(None)
    raise APIError("API 流在返回最终结果前断开，请重试。", 504)


def request(key, base, endpoint, body=None, timeout=None, progress=None, before_request=None,
            on_event=None, control=None, on_usage=None):
    plan = chatgpt_auth.is_connection(key)
    if plan:
        try:
            chatgpt_auth.validate_connection(key, base)
        except chatgpt_auth.AuthError as error:
            raise APIError(str(error), error.status) from None
        if endpoint == "responses" and body is not None:
            body = dict(body)
            for field in ("background", "conversation", "max_output_tokens", "max_tool_calls", "metadata",
                          "moderation", "multi_agent", "prompt", "prompt_cache_retention", "safety_identifier",
                          "temperature", "top_logprobs", "top_p", "truncation", "user", "previous_response_id"):
                body.pop(field, None)
            if isinstance(body.get("input"), str):
                body["input"] = [{"role": "user", "content": body["input"]}]
            if (body.get("text", {}).get("format", {}).get("type") == "json_object"
                    and isinstance(body.get("input"), list)):
                # This route validates the input messages themselves for JSON mode;
                # a JSON instruction in the separate instructions field is insufficient.
                body["input"] = [{"role": "developer", "content": "Return a valid JSON object."}, *body["input"]]
            body.update(store=False, stream=True)
            progress = progress or (lambda phase: None)
    if (urlsplit(base).hostname == "openrouter.ai" and endpoint == "responses" and body
            and body.get("text", {}).get("format", {}).get("type") == "json_object"):
        # OpenRouter validates JSON mode against input messages, not instructions.
        body = dict(body)
        if isinstance(body.get("input"), str):
            body["input"] = "JSON request:\n" + body["input"]
        elif isinstance(body.get("input"), list):
            body["input"] = [{"role": "developer", "content": "Return a valid JSON object."}, *body["input"]]
    url = base + "/" + endpoint
    timeout = _timeout(300) if timeout is None else timeout
    data = None if body is None else json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8")
    input_id = None
    if on_usage and body is not None:
        # Same input and tool policy can be compared across effort and output-cap settings.
        prompt = {k: body[k] for k in ("instructions", "input", "tools", "tool_choice", "text") if k in body}
        input_id = sha256(json.dumps(prompt, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    rejected = None
    refreshed = False
    for attempt in range(RETRIES + 1):
        if control:
            control.check()
        if before_request:
            before_request()
        bearer = key
        if plan:
            try:
                bearer = chatgpt_auth.access_token(key, rejected=rejected, control=control)
                rejected = None
            except chatgpt_auth.AuthError as error:
                raise APIError(str(error), error.status) from None
        if control:
            control.check()
        started = False
        req = Request(
            url,
            data=data,
            headers={"Authorization": "Bearer " + bearer, "Content-Type": "application/json"},
        )
        result = None
        started_at = monotonic()
        result_status, http_status = "interrupted", None
        try:
            if progress:
                progress("sending")
            transport = chatgpt_auth.opener() if plan else opener_for(base)
            with transport.open(req, timeout=timeout) as response:
                http_status = getattr(response, "status", None)
                try:
                    if control:
                        control.bind(response)
                    # Some ChatGPT responses omit Content-Type while still sending
                    # valid SSE. The plan request contract itself requires a stream.
                    streaming = response.headers.get_content_type() == "text/event-stream" or (plan and endpoint == "responses")
                    if progress:
                        progress("connected" if streaming else "buffered")
                    if progress and streaming:
                        started = True
                        result = _stream_response(response, progress, on_event, control)
                        if plan and isinstance(result.get("error"), dict):
                            problem = result["error"]
                            code = problem.get("code", "unknown_error")
                            status = 429 if code == "subscription_sharing_usage_limit_exceeded" else 502
                            message = str(problem.get("message", "请检查套餐用量或连接状态。"))
                            raise APIError("ChatGPT 请求失败：" + str(code) + " · "
                                           + message.replace(bearer, "[已隐藏]"), status)
                        result_status = result.get("status") or "completed"
                        return result
                    if plan and endpoint == "responses":
                        raise APIError("ChatGPT 未返回要求的流式响应，请重试。")
                    result = json.load(response)
                    if control:
                        control.check()
                    if on_event:
                        on_event({"type": "response.completed", "response": result})
                    result_status = (result.get("status") or "completed") if isinstance(result, dict) else "completed"
                    return result
                finally:
                    if control:
                        control.release(response)
        except HTTPError as error:
            result_status, http_status = "http_error", error.code
            try:
                raw = error.read(24000).decode("utf-8", errors="replace")
            except (OSError, ValueError):
                raw = ""
            try:
                parsed = json.loads(raw)
            except ValueError:
                parsed = None
            detail = ""
            if isinstance(parsed, dict):
                error_body = parsed.get("error")
                if isinstance(error_body, dict):
                    detail = str(error_body.get("message") or "")
                    if plan and error_body.get("code"):
                        detail = str(error_body["code"]) + " · " + detail
                elif isinstance(error_body, str):
                    detail = error_body
                if not detail and isinstance(parsed.get("message"), str):
                    detail = parsed["message"]
            if not detail:
                detail = re.sub(r"<[^>]*>", " ", raw).strip()
            detail = detail.replace(bearer, "[已隐藏]").replace(key, "[已隐藏]")
            detail = re.sub(r"\bsk-[\w-]+", "[已隐藏]", detail)
            if plan and error.code == 401 and not refreshed:
                refreshed, rejected = True, bearer
                continue
            # Retry the transient server-side failures gateways emit under load.
            if error.code in (429, 500, 502, 503, 504) and attempt < RETRIES and not (plan and error.code == 429):
                sleep(2 + 3 * attempt)
                continue
            suffix = ""
            if not plan and error.code == 403 and BYPASS_HINT.search(detail) and not os.environ.get("OPENAI_PROXY", "").strip():
                suffix = " 该地址拒绝了本机当前的出口网络；如已开启系统代理，请关闭后重试，或设置环境变量 OPENAI_PROXY 指定代理。"
            raise APIError(f"{_label(url)} HTTP {error.code} · {detail[:500]}{suffix}", error.code) from None
        except (URLError, TimeoutError, OSError) as error:
            result_status = "stream_error" if started else "transport_error"
            if control:
                control.check()
            if not started and attempt < RETRIES:
                sleep(3 + 4 * attempt)
                continue
            cause = error.reason if isinstance(error, URLError) else error
            if isinstance(cause, TimeoutError):
                stage = "流式响应中断" if started else "等待 API 响应超时"
                raise APIError(f"{_label(url)} · {stage}（{timeout} 秒未收到数据）。", 504) from None
            raise APIError(f"无法连接 {_label(url)}（{type(cause).__name__}）。") from None
        except APIError as error:
            result_status, http_status = "stream_error" if started else "api_error", error.status
            raise
        except ValueError:
            result_status = "invalid_response"
            raise APIError(f"{_label(url)} 返回的内容不是有效 JSON。") from None
        finally:
            if on_usage:
                received = result if isinstance(result, dict) else {}
                on_usage({
                    "model": body.get("model") if body else None,
                    "effort": (body.get("reasoning") or {}).get("effort") if body else None,
                    "provider": urlsplit(base).hostname,
                    "input_id": input_id,
                    "output_limit": body.get("max_output_tokens") if body else None,
                    "status": result_status, "http_status": http_status,
                    "elapsed_seconds": round(monotonic() - started_at, 3),
                    "response_id": received.get("id"), "usage": received.get("usage"),
                    "incomplete_details": received.get("incomplete_details"),
                })


def _metadata_hints(entry):
    hints = {}
    capabilities = entry.get("capabilities")
    if isinstance(capabilities, dict):
        for name, flag in capabilities.items():
            if not isinstance(flag, bool):
                continue
            key = str(name).lower()
            if key in ("responses", "responses_api", "response"):
                hints["responses"] = flag
            elif key in ("web_search", "web", "search"):
                hints["web"] = flag
            elif key in ("reasoning", "reasoning_effort"):
                hints["reasoning"] = flag
            elif key in ("json", "json_object", "structured_outputs", "structured_output"):
                hints["json"] = flag
            elif key in ("text", "chat", "completion") and not flag:
                hints["kind"] = "other"
    endpoints = entry.get("supported_endpoints") or entry.get("endpoints")
    if isinstance(endpoints, list):
        names = {str(item).lower() for item in endpoints if isinstance(item, str)}
        if names:
            hints["responses"] = any("responses" in name for name in names)
    kind = entry.get("type")
    if isinstance(kind, str) and kind.lower() in ("image", "audio", "embedding", "text"):
        hints["kind"] = kind.lower()
    architecture = entry.get("architecture")
    if isinstance(architecture, dict):
        output = architecture.get("output_modalities") or architecture.get("modality")
        if isinstance(output, str):
            output = [output]
        if isinstance(output, list):
            names = {str(item).lower() for item in output}
            if names and "text" not in names:
                hints["kind"] = "image" if names & {"image", "images"} else "other"
    return hints


def _kind(model_id):
    value = model_id.lower()
    if "embedding" in value or value.startswith(("text-embedding", "text-similarity")):
        return "embedding"
    if re.search(r"(moderation|rerank|guard)", value):
        return "other"
    if re.search(r"(tts|whisper|transcrib|speech|audio|realtime|voice)", value):
        return "audio"
    if re.search(r"(dall-e|gpt-image|sora|image|stable-diffusion|clip)", value):
        return "image"
    if re.search(r"(davinci|babbage|curie|^ada$)", value):
        return "other"
    return "text"


def _responses(model_id):
    value = model_id.rsplit("/", 1)[-1].lower()
    if "search-api" in value or "search-preview" in value:
        return False
    if re.match(r"^(gpt-3\.5|gpt-4-(?!o)|gpt-4$|text-|davinci|babbage)", value):
        return False
    if re.match(r"^(gpt-(4o|4\.1|4\.5|5|6)|o[1-9]|codex)", value):
        return True
    return None


def _web(model_id):
    value = model_id.rsplit("/", 1)[-1].lower()
    if "search-api" in value or "search-preview" in value:
        return False
    if re.match(r"^(gpt-6|gpt-5|gpt-4\.1|gpt-4o|o3)", value):
        return True
    return None


def _reasoning(model_id):
    value = model_id.rsplit("/", 1)[-1].lower()
    if re.match(r"^(gpt-6|gpt-5|o[1-9])", value):
        return True
    if re.match(r"^(gpt-4o|gpt-4\.1|gpt-4|gpt-3\.5|text-)", value):
        return False
    return None


def _rank(model_id, kind):
    if kind != "text":
        return -100.0
    value = model_id.lower()
    score = 0.0
    match = re.search(r"(?:gpt-|o)(\d+(?:\.\d+)?)", value)
    if match:
        score += min(float(match.group(1)), 20.0)
    if re.search(r"(?:^|[-_.])(pro|max|ultra|opus|large|premier)(?:$|[-_.])", value):
        score += 4
    if re.search(r"(?:^|[-_.])(nano|mini|small|lite|flash|tiny|fast|cheap)(?:$|[-_.])", value):
        score -= 4
    if "codex" in value:
        score -= 1
    if "search" in value:
        score -= 3
    return round(score, 2)


def describe(entry):
    model_id = entry["id"]
    hints = _metadata_hints(entry)
    kind = hints.get("kind") or _kind(model_id)
    text = kind == "text"
    capabilities = {
        "responses": hints.get("responses", _responses(model_id) if text else False),
        "web": hints.get("web", _web(model_id) if text else False),
        "reasoning": hints.get("reasoning", _reasoning(model_id) if text else False),
        "json": hints.get("json", True if text else False),
    }
    return {
        "id": model_id,
        "kind": kind,
        "capabilities": capabilities,
        "source": "metadata" if hints else "heuristic",
        "rank": _rank(model_id, kind),
        "owner": entry.get("owned_by") if isinstance(entry.get("owned_by"), str) else "",
    }


def models(key, base):
    data = request(key, base, "models", timeout=45)
    entries = data.get("data") if isinstance(data, dict) else None
    if not isinstance(entries, list) and isinstance(data, dict):
        entries = data.get("models")
    if not isinstance(entries, list):
        raise APIError("模型列表格式无效。")
    result, seen = [], set()
    for entry in entries:
        if isinstance(entry, str):
            entry = {"id": entry}
        if not isinstance(entry, dict):
            continue
        plan = chatgpt_auth.is_connection(key)
        if plan and entry.get("visibility") != "list":
            continue
        model_id = entry.get("slug") if plan else entry.get("id")
        if not isinstance(model_id, str) or not model_id.strip() or model_id in seen:
            continue
        seen.add(model_id)
        result.append({**describe({**entry, "id": model_id.strip()}),
                       **({"display_name": entry.get("display_name") or model_id,
                           **({"reasoning_efforts": [level["effort"] for level in entry["supported_reasoning_levels"]
                               if isinstance(level, dict) and isinstance(level.get("effort"), str)]}
                              if isinstance(entry.get("supported_reasoning_levels"), list) else {})} if plan else {})})
    return result if chatgpt_auth.is_connection(key) else sorted(result, key=lambda item: item["id"])


def assign(entries):
    usable = [item for item in entries
              if item["kind"] == "text" and item["capabilities"]["responses"] is not False]
    if not usable:
        return {}
    ranked = sorted(usable, key=lambda item: (-item["rank"], item["id"]))
    best = ranked[0]["id"]
    web = [item for item in ranked if item["capabilities"]["web"] is True]
    unknown = [item for item in ranked if item["capabilities"]["web"] is None]
    literature = (web or unknown or ranked)[0]["id"]
    verifier = next((item["id"] for item in ranked if item["id"] != best), best)
    return {"main": best, "literature": literature, "worker": best,
            "verifier": verifier, "paper": best}


def _reasoning_retry(body, message):
    """Raise a default reasoning effort when the endpoint demands one (e.g. gpt-5 web search)."""
    if "reasoning" in body or not re.search(r"\b(reasoning|effort)\b", message, re.I):
        return False
    if not CONSTRAINT.search(message):
        return False
    body["reasoning"] = {"effort": "low"}
    return True


def _json_probe(call, body):
    """Probe JSON output, tolerating endpoints that reject the response format field."""
    body = dict(body)
    for _ in range(2):
        try:
            call(body)
        except APIError as error:
            if error.status != 400:
                return None, str(error)
            if _drop_unsupported(body, str(error)):
                continue
            return False, str(error)
        return ("text" in body), ("" if "text" in body else "端点未接受 JSON 输出格式，已按纯文本解析。")


NO_WEB = re.compile(
    r"(cannot|can't|unable to|don't have|do not have|no access|not able to|没有|无法|不具备)"
    r"[^.\n]{0,60}(search|browse|internet|web|检索|搜索|联网)", re.I)


def is_deepseek(base):
    return urlsplit(base).hostname == "api.deepseek.com"


def _web_tools(base, mode=True):
    if is_deepseek(base):
        name = "deepseek_read_url" if mode == "read" else "deepseek_web_search"
        return [{"type": name}]
    return [{"type": "web_search"}]


def _web_probe(call, body, base):
    probe = {**body, "tools": _web_tools(base), "max_output_tokens": 700}
    if is_deepseek(base):
        probe["reasoning"] = {"effort": "none"}
    else:
        probe["tool_choice"] = "required"
    return _web_probe_tools(call, probe)


def _web_probe_tools(call, body):
    body = dict(body)
    for _ in range(3):
        try:
            response = call(body)
        except APIError as error:
            if error.status != 400:
                return None, str(error), False
            if _reasoning_retry(body, str(error)):
                continue
            if "tool_choice" in body and re.search(r"tool_choice", str(error), re.I):
                body.pop("tool_choice")
                continue
            if _drop_unsupported(body, str(error)):
                continue
            return False, str(error), False
        items = response.get("output") if isinstance(response, dict) else None
        items = [item for item in items or [] if isinstance(item, dict)]
        if any(item.get("type") == "web_search_call" and item.get("status") == "completed"
               and (item.get("action") or {}).get("type", "search") == "search" for item in items):
            return True, "", (body.get("reasoning") or {}).get("effort") == "none"
        text = " ".join(part.get("text", "") for item in items if item.get("type") == "message"
                        for part in item.get("content", []) if isinstance(part, dict))
        if NO_WEB.search(text):
            return None, "模型本次未调用检索工具。", False
        return None, "模型接受 tools 但未执行网页检索。", "reasoning" in body
    return None, "", False


def _probe(key, base, model_id, deadline):
    result = {"id": model_id, "responses": None, "json": None, "web": None, "reasoning": None,
              "notes": []}

    def call(body):
        if monotonic() >= deadline:
            raise APIError("能力检测超时。", 504)
        return request(key, base, "responses", body, timeout=PROBE_TIMEOUT)

    def note(message):
        message = str(message)[:240]
        if message and message not in result["notes"]:
            result["notes"].append(message)

    body = {"model": model_id, "input": "ok", "store": False, "max_output_tokens": 24}
    try:
        call(body)
    except APIError as error:
        result["responses"] = False if error.status in (400, 404, 405, 501) else None
        note(error)
        return result
    result["responses"] = True

    result["json"], detail = _json_probe(call, {
        **body, "instructions": "Reply with a JSON object.",
        "text": {"format": {"type": "json_object"}},
    })
    note(detail)

    try:
        call({**body, "reasoning": {"effort": "low"}})
        result["reasoning"] = True
    except APIError as error:
        result["reasoning"] = False if error.status == 400 else None
        note(error)

    result["web"], detail, raised = _web_probe(call, {
        **body, "input": "Search the web for arXiv:1509.01665 and return its current title and source link.",
    }, base)
    note(detail)
    if result["web"] is True and raised:
        note("已使用关闭思考模式的设置验证网页检索。")
    return result


def probe(key, base, entries):
    targets = sorted((item for item in entries if item["kind"] == "text"),
                     key=lambda item: (-item["rank"], item["id"]))[:PROBE_LIMIT]
    deadline = monotonic() + PROBE_DEADLINE
    with ThreadPoolExecutor(max_workers=PROBE_WORKERS) as pool:
        return list(pool.map(lambda item: _probe(key, base, item["id"], deadline), targets))


def catalog(key, base, probe_capabilities=False):
    entries = models(key, base)
    probed_count = 0
    if probe_capabilities:
        updates = {item["id"]: item for item in probe(key, base, entries)}
        for entry in entries:
            update = updates.get(entry["id"])
            if update is None:
                continue
            probed_count += 1
            for name in ("responses", "json", "web", "reasoning"):
                if update[name] is not None or name == "web":
                    entry["capabilities"][name] = update[name]
            entry["source"] = "probe"
            if update["notes"]:
                entry["notes"] = update["notes"]
    return {"models": entries, "suggested": assign(entries), "probed": probed_count > 0,
            "probed_count": probed_count, "probe_limit": PROBE_LIMIT}


def _drop_unsupported(body, message):
    if not FIELD_HINT.search(message):
        return False
    for field in FALLBACK_FIELDS:
        if field in body and re.search(rf"\b{re.escape(field)}\b", message, re.I):
            if field == "reasoning" and (body[field].get("effort") in {"max", "ultra"}
                                          or str(body.get("model", "")).rsplit("/", 1)[-1].lower().startswith("gpt-")):
                continue
            body.pop(field)
            return True
    # The gateway reports an invalid enum member without naming the field
    # (e.g. body.include.0). Retry once without the optional include list.
    if "include" in body and re.search(r"body\.include|include\.\d", message, re.I):
        body.pop("include")
        return True
    return False


def _adjust(body, error):
    message = str(error)
    if error.status not in (400, 422):
        return False
    return _drop_unsupported(body, message) or _reasoning_retry(body, message)


def _web_rejected(body, error):
    """True when the endpoint rejects web search itself rather than a droppable sibling field."""
    message = str(error)
    if error.status not in (400, 404, 405, 422, 501):
        return False
    return bool(FIELD_HINT.search(message) and re.search(r"(web_search|read_url|web search|tools?\b)", message, re.I))


def _web_source(sources, raw_url, evidence, title=""):
    if not isinstance(raw_url, str):
        return
    try:
        url = urlsplit(raw_url)
        if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password:
            return
    except ValueError:
        return
    item = sources.setdefault(raw_url, {"url": raw_url, "title": "", "evidence": []})
    if evidence not in item["evidence"]:
        item["evidence"].append(evidence)
    if title:
        item["title"] = title


CORRUPT_OUTPUT_RE = re.compile(r"\x1b\[\?\]|\ufffd|[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _has_corrupt_placeholder(value):
    if isinstance(value, str):
        return bool(CORRUPT_OUTPUT_RE.search(value))
    if isinstance(value, list):
        return any(_has_corrupt_placeholder(item) for item in value)
    if isinstance(value, dict):
        return any(_has_corrupt_placeholder(k) or _has_corrupt_placeholder(v) for k, v in value.items())
    return False


def parse_response(response, web):
    if not isinstance(response, dict):
        raise APIError("模型响应格式无效。")
    if isinstance(response.get("error"), dict):
        raise APIError("模型返回错误：" + str(response["error"].get("message") or "未知错误"))
    if response.get("status") not in (None, "completed"):
        reason = (response.get("incomplete_details") or {}).get("reason", response.get("status"))
        raise Incomplete(reason, response.get("usage"))
    texts, sources = [], {}
    searched = False
    opened = False
    search_failed = False
    for item in response.get("output", []):
        if item.get("type") == "web_search_call":
            if item.get("status") == "completed":
                action = item.get("action") or {}
                action_type = action.get("type")
                page = item.get("page") or action.get("page") or {}
                if action_type in ("open_page", "find_in_page") or item.get("kind") == "read_link":
                    opened = True
                    _web_source(sources, page.get("url") or action.get("url"), "open_page", page.get("title"))
                else:
                    searched = True
                    _web_source(sources, action.get("url"), action_type or "tool")
                for source in action.get("sources") or []:
                    _web_source(sources, source.get("url"), "search_result", source.get("title"))
            elif item.get("status") in ("failed", "incomplete"):
                search_failed = True
        if item.get("type") != "message":
            continue
        for part in item.get("content", []):
            if part.get("type") == "refusal":
                raise APIError("模型拒绝了此子任务。")
            if part.get("type") != "output_text":
                continue
            texts.append(part.get("text", ""))
            for citation in part.get("annotations") or []:
                if citation.get("type") == "url_citation":
                    _web_source(sources, citation.get("url"), "citation", citation.get("title"))
    raw = "\n".join(texts).strip()
    fence = chr(96) * 3
    if raw.startswith(fence) and raw.endswith(fence) and "\n" in raw:
        raw = raw.split("\n", 1)[1][:-3].strip()
    try:
        parsed = json.loads(raw)
    except (ValueError, RecursionError):
        raise ModelOutputError("模型未返回有效的 JSON 对象。") from None
    if not isinstance(parsed, dict):
        raise ModelOutputError("模型未返回有效的 JSON 对象。")
    if _has_corrupt_placeholder(parsed):
        raise ModelOutputError("模型输出包含损坏的占位符或不可显示控制字符（如 \\u001b[?] 或乱码字符），请全部使用标准 UTF-8 与 LaTeX 公式重新完整输出。")
    parsed.pop("_web_sources", None)
    parsed.pop("_web_searched", None)
    parsed.pop("_web_failed", None)
    parsed.pop("_web_read", None)
    if web:
        parsed["_web_sources"] = list(sources.values())
        # Not searching is a legitimate choice: DeepSeek ignores tool_choice for its
        # server tools and lets the model decide. Only an outright rejection (handled
        # in respond) means the endpoint has no search tool.
        parsed["_web_searched"] = searched
        parsed["_web_read"] = opened
        if search_failed and not (searched or opened):
            parsed["_web_failed"] = True
    return parsed


def _relax_web(body, message):
    """Step down from forced search to optional search before declaring web unusable."""
    if "tool_choice" in body and re.search(r"(tool_choice|grammar|triggers|forced|requires)", message, re.I):
        body.pop("tool_choice")
        return True
    return False


def _reported_output_cap(error, current):
    message = str(error)
    if error.status not in (400, 422) or not re.search(r"max[_ ]output[_ ]tokens", message, re.I):
        return None
    match = re.search(
        r"(?:less than or equal to|at most|must not exceed|maximum(?: is| of)?|<=|≤|最大值(?:为|是)?|不超过)\s*(\d[\d,]*)"
        r"|between\s+\d[\d,]*\s+and\s+(\d[\d,]*)", message, re.I,
    )
    if not match:
        return None
    cap = int((match.group(1) or match.group(2)).replace(",", ""))
    return cap if 256 <= cap < current else None


def respond(key, base, settings, instructions, payload, web=False, limit=10000, progress=None, *,
            worker_ceiling=None, budget_event=None, before_request=None, on_event=None, control=None, timeout=None,
            retry_incomplete=True, on_usage=None):
    model = settings["model"]
    deepseek = is_deepseek(base)
    body = {
        "model": model,
        "instructions": instructions + "\n最终输出一个 JSON 对象。JSON 内容之外无需额外说明。",
        "input": json.dumps(payload, ensure_ascii=False, allow_nan=False),
        "store": False,
        "max_output_tokens": limit,
    }
    effort = settings.get("effort")
    if effort:
        if effort == "ultra" and not model.rsplit("/", 1)[-1].lower().startswith("gpt-"):
            raise APIError("Ultra 档位仅适用于 GPT 模型。", 400)
        if deepseek:
            effort = {"minimal": "low", "medium": "high", "xhigh": "high"}.get(effort, effort)
        body["reasoning"] = {"effort": effort}
    if web:
        body["tools"] = _web_tools(base, web)
        if deepseek:
            if not effort:
                body["reasoning"] = {"effort": "none"}
        else:
            if web is True:
                body["tool_choice"] = "required"
            body["include"] = ["web_search_call.action.sources"]
    elif not deepseek:
        body["text"] = {"format": {"type": "json_object"}}
    if progress:
        body["stream"] = True
    token_retries = 0
    provider_cap = None
    format_retry = False
    search_nudged = False
    while True:
        if control:
            control.check()
        if before_request:
            before_request()
        try:
            options = {"progress": progress} if "stream" in body else {}
            if before_request:
                options["before_request"] = before_request
            if on_event:
                options["on_event"] = on_event
            if on_usage:
                options["on_usage"] = on_usage
            if control:
                options["control"] = control
            if timeout is not None:
                options["timeout"] = timeout
            if budget_event:
                budget_event("plan_request" if chatgpt_auth.is_connection(key) else "request", limit)
            response = request(key, base, "responses", body, **options)
            reply = parse_response(response, web)
            reply["_api_usage"] = response.get("usage")
            reply["_api_output_limit"] = None if chatgpt_auth.is_connection(key) else limit
            if web is True and not search_nudged and not reply.get("_web_searched"):
                search_nudged = True
                body["instructions"] += "\n请先调用检索工具核对论文来源，再输出 JSON。"
                continue
            return reply
        except Incomplete as error:
            if not retry_incomplete:
                raise Incomplete(error.reason, error.usage, limit) from None
            if error.reason == "max_output_tokens" and worker_ceiling is not None:
                if token_retries:
                    raise Incomplete(error.reason, error.usage, limit) from None
                token_retries += 1
                next_limit = min(worker_ceiling, provider_cap or worker_ceiling)
                if budget_event:
                    budget_event("checkpoint", limit, next_limit, error.output_tokens)
                limit = body["max_output_tokens"] = next_limit
                body["instructions"] += (
                    "\n本轮上一次尝试触及输出上限。请选择本路线中一个最小的、可独立核验的子结论。"
                    "直接收束到这一步，尽早输出完整 JSON，scope 使用 partial，明确适用条件与剩余缺口。"
                    "如果尚无可证结论，提交准确界定的缺口和已核查的推导段落，避免继续探索整个命题。"
                )
                continue
            if error.reason == "max_output_tokens" and token_retries < 2 and limit < 64000:
                token_retries += 1
                limit = min(limit * 2, 64000)
                body["max_output_tokens"] = limit
                if web and deepseek and effort != "max":
                    body["reasoning"] = {"effort": "none"}
                continue
            raise
        except APIError as error:
            message = str(error)
            if provider_cap is None:
                provider_cap = _reported_output_cap(error, limit)
                if provider_cap is not None:
                    if budget_event:
                        budget_event("provider_cap", limit, provider_cap)
                    limit = body["max_output_tokens"] = provider_cap
                    continue
            if "stream" in body and error.status in (400, 422) and FIELD_HINT.search(message) and re.search(r"\bstream\b", message, re.I):
                body.pop("stream")
                progress("buffered")
                continue
            if _adjust(body, error):
                continue
            if web and _relax_web(body, message):
                continue
            if web and _web_rejected(body, error):
                raise WebUnavailable(message, error.status) from None
            if not format_retry and isinstance(error, ModelOutputError):
                format_retry = True
                body["instructions"] += "\n仅输出一个完整且可解析的 JSON 对象。对 LaTeX 反斜杠作 JSON 转义。"
                continue
            raise
