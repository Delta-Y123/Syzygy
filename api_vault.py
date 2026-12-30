"""Windows DPAPI-encrypted browser-style API credential vault for Syzygy Desktop.

Only opaque vault references (@syzygy-vault:<id>) and masked key hints cross into the UI.
Raw API keys stay encrypted at rest under %LOCALAPPDATA%\\SyzygyDesktop\\api_vault.dpapi.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from threading import Lock
from urllib.parse import urlsplit
from uuid import uuid4

import local_credentials
import openai_api


PREFIX = "@syzygy-vault:"
TOKEN_RE = re.compile(re.escape(PREFIX) + r"[0-9a-f]{32}")
ID_RE = re.compile(r"[0-9a-f]{32}")
KEY_RE = re.compile(r"[\x21-\x7e]{10,1024}")
_LOCK = Lock()


def is_token(value) -> bool:
    return isinstance(value, str) and TOKEN_RE.fullmatch(value.strip()) is not None


def _vault_path() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else (Path.home() / ".config")
    return root / "SyzygyDesktop" / "api_vault.dpapi"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _mask_key(key: str) -> str:
    if len(key) <= 8:
        return "••••" + key[-2:]
    prefix = key[:5] if key.startswith("sk-") else key[:3]
    return f"{prefix}••••{key[-4:]}"


def _default_label(base_url: str, scope: str) -> str:
    host = urlsplit(base_url).hostname or base_url
    suffix = "备用通道" if scope in ("search", "backup") else "主线路"
    return f"{host} · {suffix}"


def _read_raw() -> list:
    path = _vault_path()
    if not path.is_file():
        return []
    try:
        raw = path.read_bytes()
        if os.name == "nt":
            raw = local_credentials._crypt(raw, decrypt=True)
        data = json.loads(raw.decode("utf-8"))
        entries = data.get("entries") if isinstance(data, dict) else []
        return [e for e in entries if isinstance(e, dict) and ID_RE.fullmatch(str(e.get("id", "")))]
    except (OSError, ValueError, AttributeError):
        return []


def _write_raw(entries: list) -> None:
    path = _vault_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"version": 1, "entries": entries}, ensure_ascii=False).encode("utf-8")
    if os.name == "nt":
        payload = local_credentials._crypt(payload, decrypt=False)
    tmp = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    try:
        tmp.write_bytes(payload)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def _public(entry: dict) -> dict:
    return {
        "id": entry["id"],
        "scope": entry.get("scope", "main"),
        "label": entry.get("label") or _default_label(entry.get("base_url", ""), entry.get("scope", "main")),
        "base_url": entry.get("base_url", ""),
        "key_hint": entry.get("key_hint") or _mask_key(entry.get("api_key", "")),
        "token": PREFIX + entry["id"],
        "updated_at": entry.get("updated_at", ""),
    }


def list_entries() -> list:
    with _LOCK:
        entries = _read_raw()
    entries.sort(key=lambda e: e.get("updated_at", ""), reverse=True)
    return [_public(e) for e in entries]


def save_entry(scope: str, base_url: str, api_key: str, label: str = "") -> dict:
    scope = "search" if scope in ("search", "backup") else "main"
    normalized_base = openai_api.normalize_base(base_url)
    clean_label = str(label or "").strip()[:80] or _default_label(normalized_base, scope)
    if not isinstance(api_key, str) or not api_key.strip():
        raise ValueError("请输入要保存的 API Key。")
    raw_key = api_key.strip()

    with _LOCK:
        entries = _read_raw()
        if is_token(raw_key):
            ref_id = raw_key.split(":", 1)[1]
            matched = next((e for e in entries if e["id"] == ref_id), None)
            if not matched:
                raise ValueError("找不到对应的已保存密钥，请重新输入真实 API Key。")
            raw_key = matched["api_key"]
        if not KEY_RE.fullmatch(raw_key):
            raise ValueError("API Key 格式无效（须为 10–1024 个可见 ASCII 字符）。")

        existing = next(
            (e for e in entries if e.get("scope") == scope and e.get("base_url") == normalized_base and (
                e.get("api_key") == raw_key or e.get("label") == clean_label
            )),
            None,
        )
        now = _now()
        if existing is not None:
            existing["label"] = clean_label
            existing["api_key"] = raw_key
            existing["key_hint"] = _mask_key(raw_key)
            existing["updated_at"] = now
            saved = existing
        else:
            saved = {
                "id": uuid4().hex,
                "scope": scope,
                "label": clean_label,
                "base_url": normalized_base,
                "api_key": raw_key,
                "key_hint": _mask_key(raw_key),
                "updated_at": now,
            }
            entries.append(saved)
        _write_raw(entries)
        return _public(saved)


def resolve(token: str, expected_base: str = "") -> str:
    if not is_token(token):
        raise ValueError("无效的密钥引用。")
    ref_id = token.strip().split(":", 1)[1]
    with _LOCK:
        entries = _read_raw()
    matched = next((e for e in entries if e["id"] == ref_id), None)
    if not matched or not isinstance(matched.get("api_key"), str):
        raise ValueError("该已保存密钥不存在或已被删除，请重新选择或填写。")
    if expected_base and matched.get("base_url") and expected_base != matched["base_url"]:
        # Still allow if user explicitly edited URL? Better: enforce URL match so a key isn't sent to an unintended endpoint.
        raise ValueError(f"该已保存密钥绑定在 {matched['base_url']}，请先恢复原地址或重新输入当前地址的密钥。")
    return matched["api_key"]


def delete_entry(entry_id: str) -> bool:
    if not isinstance(entry_id, str) or not ID_RE.fullmatch(entry_id):
        raise ValueError("无效的密钥编号。")
    with _LOCK:
        entries = _read_raw()
        kept = [e for e in entries if e["id"] != entry_id]
        if len(kept) == len(entries):
            return False
        _write_raw(kept)
        return True
