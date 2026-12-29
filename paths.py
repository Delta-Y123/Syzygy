"""Own one local run directory and import previous installations by copying."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory


def desktop_root():
    return Path(os.environ["LOCALAPPDATA"]) / "Syzygy"


def acquire_writer(directory):
    directory.mkdir(parents=True, exist_ok=True)
    handle = (directory / ".writer.lock").open("a+b")
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        handle.close()
        raise OSError("运行目录已被其他服务占用。") from exc
    return handle


def manifest(directory):
    hashes = {}
    for root, dirs, files in os.walk(directory):
        for name in dirs + files:
            path = Path(root) / name
            if path.is_symlink() or path.resolve() != path:
                raise ValueError("运行中含链接或重定向路径。")
        for name in files:
            path = Path(root) / name
            digest = hashlib.sha256()
            with path.open("rb") as source:
                for block in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(block)
            hashes[str(path.relative_to(directory))] = digest.hexdigest()
    return hashes


def import_runs(source, destination):
    source, destination = Path(source).resolve(), destination.resolve()
    if source == destination or source in destination.parents or destination in source.parents:
        raise ValueError("请选择独立的旧运行目录。")
    results = {}
    for run in source.iterdir():
        if not re.fullmatch("[0-9a-f]{32}", run.name) or not run.is_dir():
            continue
        if run.resolve() != run or run.is_symlink():
            raise ValueError("请选择本地运行原件。")
        state = json.loads((run / "state.json").read_text(encoding="utf-8"))
        if state.get("id") != run.name or not (run / "TASK.md").is_file():
            raise ValueError("运行记录与目录不一致。")
        json.loads((run / "settings.json").read_text(encoding="utf-8"))
        hashes = manifest(run)
        target = destination / run.name
        if target.exists():
            results[run.name] = "已存在" if hashes == manifest(target) else "同名冲突，保留原件"
            continue
        with TemporaryDirectory(dir=destination) as stage:
            copy = Path(stage) / run.name
            shutil.copytree(run, copy, symlinks=True)
            if manifest(copy) != hashes or manifest(run) != hashes:
                raise ValueError("复制期间内容变化，请停止旧服务后重试。")
            copy.rename(target)
        results[run.name] = "已导入"
    return results
