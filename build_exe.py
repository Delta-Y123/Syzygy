"""Build standalone Syzygy.exe desktop executable with PyInstaller."""
from pathlib import Path
import shutil
import subprocess
import sys


SRC = Path(__file__).resolve().parent
PROJECT_ROOT = SRC.parent if SRC.name == "src" else SRC
BUILD_DIR = PROJECT_ROOT / "_build"
DIST_DIR = PROJECT_ROOT / "_dist"
FINAL_EXE = PROJECT_ROOT / "Syzygy.exe"


def main():
    if BUILD_DIR.exists():
        shutil.rmtree(BUILD_DIR)
    if DIST_DIR.exists():
        shutil.rmtree(DIST_DIR)

    datas = [
        (SRC / "index.html", "."),
        (SRC / "app.css", "."),
        (SRC / "app.js", "."),
        (SRC / "markdown_preview.js", "."),
        (SRC / "i18n.js", "."),
        (SRC / "examples", "examples"),
        (SRC / "templates", "templates"),
        (SRC / "assets", "assets"),
        (SRC / "vendor", "vendor"),
    ]

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name", "Syzygy",
        "--icon", str(SRC / "assets" / "syzygy.ico"),
        "--distpath", str(DIST_DIR),
        "--workpath", str(BUILD_DIR),
        "--specpath", str(BUILD_DIR),
        "--paths", str(SRC),
        "--collect-all", "webview",
        "--collect-all", "pythonnet",
        "--collect-all", "clr_loader",
        "--hidden-import", "webview.platforms.edgechromium",
        "--hidden-import", "webview.platforms.winforms",
        "--hidden-import", "clr",
    ]
    for src_path, dest_rel in datas:
        cmd.extend(["--add-data", f"{src_path};{dest_rel}"])
    cmd.append(str(SRC / "desktop.py"))

    print("Running PyInstaller:", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=str(SRC))

    built_exe = DIST_DIR / "Syzygy.exe"
    if not built_exe.is_file():
        raise FileNotFoundError(f"Expected {built_exe} not found")
    if "--stage-only" in sys.argv:
        print(f"\nSTAGED: {built_exe} ({built_exe.stat().st_size / 1024 / 1024:.2f} MB)", flush=True)
        return
    try:
        shutil.copy2(built_exe, FINAL_EXE)
        print(f"\nSUCCESS: Built {FINAL_EXE} ({FINAL_EXE.stat().st_size / 1024 / 1024:.2f} MB)", flush=True)
    except PermissionError:
        print(f"\nSTAGED (Syzygy.exe in use): {built_exe} ({built_exe.stat().st_size / 1024 / 1024:.2f} MB)", flush=True)


if __name__ == "__main__":
    main()
