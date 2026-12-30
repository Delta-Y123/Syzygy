"""Local Sign in with ChatGPT credentials, independent of research checkpoints.

Protocol: https://developers.openai.com/siwc/token-sharing-open-source/sign-in
Only opaque connection references cross into the UI and research settings.
"""
import base64
from contextlib import contextmanager
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
from threading import Lock, Thread
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import uuid4

import local_credentials

BASE = "https://api.openai.com/v1"
ISSUER = "https://auth.openai.com"
AUTHORIZE = ISSUER + "/api/accounts/authorize"
TOKEN = ISSUER + "/api/accounts/oauth/token"
SCOPES = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
PREFIX = "@syzygy-chatgpt:"
_pending = None
_pending_lock = Lock()
_store_lock = Lock()


class AuthError(RuntimeError):
    def __init__(self, message, status=401):
        super().__init__(message)
        self.status = status


def is_connection(value):
    return isinstance(value, str) and re.fullmatch(re.escape(PREFIX) + r"[a-f0-9]{32}", value) is not None


def _path():
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / ".config")) / "Syzygy" / "chatgpt.credentials"


@contextmanager
def _locked(control=None):
    """Serialize rotating refresh tokens across threads and local app processes."""
    while not _store_lock.acquire(timeout=0.1):
        if control:
            control.check()
    handle = None
    try:
        path = _path().with_suffix(".lock")
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(path, "a+b")
        if os.name == "nt":
            import msvcrt
            if path.stat().st_size == 0:
                handle.write(b"0")
                handle.flush()
            while True:
                try:
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if control:
                        control.check()
                    time.sleep(0.05)
        else:
            import fcntl
            while True:
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if control:
                        control.check()
                    time.sleep(0.05)
        if control:
            control.check()
        yield
    finally:
        if handle is not None:
            handle.close()
        _store_lock.release()


def _read():
    path = _path()
    if not path.exists():
        return {"host_id": "urn:uuid:" + str(uuid4()), "profiles": {}, "active": None}
    try:
        raw = path.read_bytes()
        data = json.loads(local_credentials._crypt(raw, decrypt=True) if os.name == "nt" else raw)
        if not isinstance(data.get("profiles"), dict) or not isinstance(data.get("host_id"), str):
            raise ValueError()
        return data
    except (OSError, ValueError, AttributeError):
        raise AuthError("无法读取本机 ChatGPT 登录信息，请检查当前 Windows 用户及凭据文件。") from None


def _write(data):
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
    if os.name == "nt":
        raw = local_credentials._crypt(raw)
    fd, name = tempfile.mkstemp(prefix="chatgpt-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def opener():
    """Use the browser's system proxy unless an explicit API proxy overrides it.

    Only ChatGPT traffic uses this policy; campus-compatible APIs retain their
    existing direct-by-default routing in openai_api.opener_for().
    """
    proxy = os.environ.get("OPENAI_PROXY", "").strip()
    return build_opener(ProxyHandler({"http": proxy, "https": proxy} if proxy else None), _NoRedirect)


def _http(url, form=None, control=None):
    body = urlencode(form).encode("ascii") if form is not None else None
    req = Request(url, data=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        if control:
            control.check()
        with opener().open(req, timeout=20) as response:
            try:
                if control:
                    control.bind(response)
                result = json.loads(response.read(1024 * 1024))
                if not isinstance(result, dict):
                    raise ValueError()
                return result
            finally:
                if control:
                    control.release(response)
    except HTTPError as error:
        try:
            code = json.loads(error.read(16000)).get("error")
            code = code.get("code") if isinstance(code, dict) else code
        except (OSError, ValueError, AttributeError):
            code = None
        if code in {"invalid_grant", "invalid_refresh_token", "refresh_token_expired", "refresh_token_reused",
                    "token_expired", "refresh_token_invalidated", "refresh_token_invalid"}:
            raise AuthError("ChatGPT 登录已失效，请点击“连接至 ChatGPT”重新登录。") from None
        raise AuthError(f"ChatGPT 登录服务返回 HTTP {error.code}，请稍后重试。", 502) from None
    except (OSError, URLError, ValueError):
        if control:
            control.check()
        raise AuthError("暂时无法连接 ChatGPT 登录服务，请检查网络后重试；已保存的登录信息仍保留。", 502) from None


def _decode(value):
    return base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)


def _identity(token, client_id, nonce=None):
    """Verify OpenID RS256 signature and claims using OpenAI's published JWKS."""
    try:
        header, payload, signature = token.split(".")
        head, claims = json.loads(_decode(header)), json.loads(_decode(payload))
        if head.get("alg") != "RS256" or not head.get("kid"):
            raise ValueError()
        keys = _http(ISSUER + "/.well-known/jwks.json")["keys"]
        jwk = next(k for k in keys if k.get("kid") == head["kid"] and k.get("kty") == "RSA"
                   and k.get("use", "sig") == "sig" and k.get("alg", "RS256") == "RS256")
        n, e = int.from_bytes(_decode(jwk["n"]), "big"), int.from_bytes(_decode(jwk["e"]), "big")
        size = (n.bit_length() + 7) // 8
        sig = _decode(signature)
        if not 256 <= size <= 1024 or len(sig) != size or int.from_bytes(sig, "big") >= n or e < 3:
            raise ValueError()
        digest_info = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(
            (header + "." + payload).encode("ascii")).digest()
        expected = b"\x00\x01" + b"\xff" * (size - len(digest_info) - 3) + b"\x00" + digest_info
        actual = pow(int.from_bytes(sig, "big"), e, n).to_bytes(size, "big")
        if not hmac.compare_digest(actual, expected):
            raise ValueError()
        audience = claims.get("aud")
        if claims.get("iss") != ISSUER or not (audience == client_id or isinstance(audience, list) and client_id in audience):
            raise ValueError()
        if isinstance(audience, list) and len(audience) > 1 and claims.get("azp") != client_id:
            raise ValueError()
        if not isinstance(claims.get("exp"), (int, float)) or claims["exp"] <= time.time():
            raise ValueError()
        if claims.get("nbf", 0) > time.time() + 30 or not isinstance(claims.get("sub"), str) or not claims["sub"]:
            raise ValueError()
        if nonce is not None and not hmac.compare_digest(str(claims.get("nonce", "")), nonce):
            raise ValueError()
        return claims
    except (ValueError, TypeError, KeyError, StopIteration, OverflowError, AttributeError):
        raise AuthError("ChatGPT 登录身份校验失败，请重新连接。") from None


def _tokens(response, old=None):
    old = old or {}
    scope = response.get("scope", " ".join(old.get("scopes", [])))
    if not isinstance(scope, str):
        raise AuthError("ChatGPT 登录权限格式无效，请重新连接。")
    scopes = scope.split()
    if "chatgpt.tokens.use.direct" not in scopes or "resource.invoke" not in scopes:
        raise AuthError("尚未授权 Syzygy 使用 ChatGPT 套餐，请重新连接并允许套餐使用。")
    access = response.get("access_token")
    refresh = response.get("refresh_token", old.get("refresh_token"))
    expires = response.get("expires_in")
    if (not isinstance(access, str) or not access or not isinstance(refresh, str) or not refresh
            or not isinstance(expires, (float, int)) or expires <= 0
            or response.get("token_type", "").lower() != "bearer"):
        raise AuthError("ChatGPT 登录服务未返回完整凭据，请重新连接。")
    return {**old, "access_token": access, "refresh_token": refresh, "scopes": scopes,
            "id_token": response.get("id_token", old.get("id_token")), "expires_at": time.time() + expires}


def validate_connection(reference, base):
    if base != BASE or not is_connection(reference):
        raise AuthError("ChatGPT 连接只能用于官方 API 地址。", 400)
    with _locked():
        if reference not in _read()["profiles"]:
            raise AuthError("未找到该研究使用的 ChatGPT 连接，请重新连接原账号。")
    return reference


def access_token(reference, rejected=None, control=None):
    with _locked(control):
        data = _read()
        profile = data["profiles"].get(reference)
        if not profile:
            raise AuthError("请先连接此研究使用的 ChatGPT 账号。")
        # Another worker may already have replaced the rejected token.
        if profile["expires_at"] > time.time() + 60 and rejected != profile["access_token"]:
            return profile["access_token"]
        response = _http(TOKEN, {"grant_type": "refresh_token", "client_id": profile["client_id"],
                               "refresh_token": profile["refresh_token"], "resource": BASE}, control)
        updated = _tokens(response, profile)
        if response.get("id_token"):
            identity = _identity(response["id_token"], profile["client_id"])
            if identity["sub"] != profile["subject"]:
                raise AuthError("ChatGPT 刷新凭据的账号与原连接不一致，请重新连接。")
        data["profiles"][reference] = updated
        _write(data)
        return updated["access_token"]


def status():
    with _locked():
        data = _read()
        ref = data.get("active")
        profile = data["profiles"].get(ref)
        result = {"connected": bool(profile), "reference": ref if profile else None,
                  "email": profile.get("email", "") if profile else "", "base_url": BASE}
    with _pending_lock:
        if _pending and time.time() < _pending["deadline"]:
            result.update(pending=_pending["state"] in {"pending", "completing"}, login_status=_pending["state"],
                          error=_pending.get("error", ""))
        else:
            result.update(pending=False, login_status="idle")
    return result


def use_api():
    # Keep registrations for saved research runs; this selects the API-key UI.
    with _locked():
        data = _read()
        if data.get("active"):
            data["last"] = data["active"]
        data["active"] = None
        _write(data)


def begin():
    global _pending
    with _pending_lock:
        if _pending and _pending["state"] in {"pending", "completing"} and time.time() < _pending["deadline"]:
            return {"url": _pending["url"]}
        with _locked():
            data = _read()
            _write(data)  # Persist host ID before the first authorization.
            profile = data["profiles"].get(data.get("active") or data.get("last"), data.get("registration", {}))
        attempt = {"state": "pending", "oauth_state": secrets.token_urlsafe(32),
                   "nonce": secrets.token_urlsafe(32), "verifier": secrets.token_urlsafe(48),
                   "deadline": time.time() + 300, "client_id": profile.get("client_id"),
                   "subject": profile.get("subject")}

        class Callback(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass  # Authorization codes and tokens never enter HTTP logs.

            def do_GET(self):
                url = urlsplit(self.path)
                query = parse_qs(url.query)
                valid = (url.path == "/auth/callback" and self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"
                         and len(query.get("state", [])) == 1
                         and hmac.compare_digest(query["state"][0], attempt["oauth_state"]))
                if not valid:
                    self.send_error(400, "Invalid sign-in callback")
                    return
                with _pending_lock:
                    if attempt["state"] != "pending" or time.time() >= attempt["deadline"]:
                        self.send_error(400, "Sign-in attempt expired")
                        return
                    attempt["state"] = "completing"
                try:
                    if query.get("error"):
                        raise AuthError("已取消 ChatGPT 授权，可再次点击连接。")
                    client_id = query.get("client_id", [attempt["client_id"]])[0]
                    if (not isinstance(client_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,200}", client_id)
                            or client_id == "dynamic_agent_client"
                            or attempt["client_id"] and client_id != attempt["client_id"]):
                        raise AuthError("ChatGPT 未返回匹配的应用注册，请重新连接。")
                    code = query.get("code", [None])[0]
                    if not code:
                        raise AuthError("ChatGPT 未返回授权码，请重新连接。")
                    # Retain the issued registration even if code exchange fails.
                    # No account becomes active until its signed identity is checked.
                    with _locked():
                        saved = _read()
                        saved["registration"] = {"client_id": client_id, "subject": attempt["subject"]}
                        _write(saved)
                    response = _http(TOKEN, {"grant_type": "authorization_code", "client_id": client_id,
                        "code": code, "code_verifier": attempt["verifier"],
                        "redirect_uri": attempt["redirect_uri"], "resource": BASE})
                    identity = _identity(response.get("id_token", ""), client_id, attempt["nonce"])
                    if attempt["subject"] and identity["sub"] != attempt["subject"]:
                        raise AuthError("登录账号与原连接不一致，请使用原账号重新连接。")
                    profile = _tokens(response)
                    reference = PREFIX + hashlib.sha256((client_id + "\0" + identity["sub"]).encode()).hexdigest()[:32]
                    profile.update(client_id=client_id, subject=identity["sub"], email=identity.get("email", ""))
                    with _locked():
                        saved = _read()
                        saved["profiles"][reference] = profile
                        saved["active"] = reference
                        saved.pop("registration", None)
                        _write(saved)
                    with _pending_lock:
                        attempt["state"] = "completed"
                    message = "ChatGPT 已连接。请回到 Syzygy，点击“识别模型”继续。"
                except (AuthError, OSError) as error:
                    with _pending_lock:
                        attempt.update(state="failed", error=str(error) if isinstance(error, AuthError)
                                       else "无法保存本机登录信息，请重新连接。")
                    message = "连接未完成。请回到 Syzygy 查看提示并重新连接。"
                content = ("<!doctype html><meta charset=utf-8><title>Syzygy · ChatGPT</title>"
                           "<h2>" + message + "</h2>").encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
                self.end_headers()
                self.wfile.write(content)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Callback)
        server.daemon_threads = True
        server.timeout = 0.5
        attempt["redirect_uri"] = f"http://127.0.0.1:{server.server_port}/auth/callback"
        params = {"client_id": attempt["client_id"] or "dynamic_agent_client", "ext_agent_host_id": data["host_id"],
                  "response_type": "code", "redirect_uri": attempt["redirect_uri"], "scope": SCOPES,
                  "resource": BASE, "state": attempt["oauth_state"], "nonce": attempt["nonce"],
                  "code_challenge_method": "S256", "code_challenge": base64.urlsafe_b64encode(
                      hashlib.sha256(attempt["verifier"].encode("ascii")).digest()).decode().rstrip("=")}
        if not attempt["client_id"]:
            params["agent_name_hint"] = "Syzygy"
        elif profile.get("email"):
            params["login_hint"] = profile["email"]
        attempt["url"] = AUTHORIZE + "?" + urlencode(params)
        _pending = attempt

        def listen():
            try:
                while attempt["state"] in {"pending", "completing"} and time.time() < attempt["deadline"]:
                    server.handle_request()
            finally:
                server.server_close()
        Thread(target=listen, name="chatgpt-sign-in", daemon=True).start()
        return {"url": attempt["url"]}
