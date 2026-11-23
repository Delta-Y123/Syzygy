"""Windows per-user encrypted defaults for the two local provider connections."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path

SAVED_TOKEN = "@research-agent-local"
MAIN_BASE = "https://agi.tongji.edu.cn/v1"
SEARCH_BASE = "https://api.deepseek.com/v1"
BASES = (MAIN_BASE, SEARCH_BASE)


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def _file():
    local = os.environ.get("LOCALAPPDATA")
    return Path(local) / "ResearchAgent" / "providers.dpapi" if local else None


def _crypt(data, decrypt=False):
    if os.name != "nt":
        raise OSError("须在 Windows 上使用本机加密密钥。")
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    operation = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    operation.argtypes = (
        ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob),
    )
    operation.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = (ctypes.c_void_p,)
    kernel.LocalFree.restype = ctypes.c_void_p
    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    incoming = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    outgoing = Blob()
    if not operation(ctypes.byref(incoming), None, None, None, None, 1, ctypes.byref(outgoing)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(outgoing.data, outgoing.size)
    finally:
        kernel.LocalFree(outgoing.data)


def load():
    file = _file()
    if file is None or not file.is_file():
        return {}
    try:
        saved = json.loads(_crypt(file.read_bytes(), decrypt=True))
        return {base: saved[base] for base in BASES if isinstance(saved.get(base), str)}
    except (OSError, ValueError, AttributeError):
        return {}


def save(tongji_key, deepseek_key):
    file = _file()
    if file is None:
        raise OSError("未找到本机用户的数据目录。")
    file.parent.mkdir(parents=True, exist_ok=True)
    encrypted = _crypt(json.dumps(dict(zip(BASES, (tongji_key, deepseek_key)))).encode("utf-8"))
    temp = file.with_suffix(".tmp")
    try:
        temp.write_bytes(encrypted)
        temp.replace(file)
    finally:
        temp.unlink(missing_ok=True)


def public_defaults():
    saved = load()
    return {
        name: {"base_url": base, "key": SAVED_TOKEN if saved.get(base) else ""}
        for name, base in zip(("main", "search"), BASES)
    }
