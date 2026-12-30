"""Frozen-safe resource and mutable data path helpers for Syzygy."""
from pathlib import Path
import sys


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_root() -> Path:
    """Read-only bundled assets (HTML/CSS/JS, examples, templates, icons)."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent


def data_root() -> Path:
    """Writable user data root (holds runs/)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    src_dir = Path(__file__).resolve().parent
    parent_runs = src_dir.parent / "runs"
    if parent_runs.is_dir():
        return src_dir.parent
    return src_dir


def runs_root() -> Path:
    return data_root() / "runs"
