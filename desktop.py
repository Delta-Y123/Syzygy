"""Standalone native Windows desktop application for Syzygy with system tray support."""
import ctypes
import json
import os
from pathlib import Path
import re
import shutil
import sys
from threading import Thread
import traceback
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener
import webbrowser

import app
import paths


RUN_ID_RE = re.compile(r"^[0-9a-f]{32}$")
MB_YESNO = 0x00000004
MB_ICONWARNING = 0x00000030
MB_ICONERROR = 0x00000010
IDYES = 6


def _desktop_prefs_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home()))
    return base / "SyzygyDesktop" / "desktop_prefs.json"


def load_desktop_prefs() -> dict:
    defaults = {"close_behavior": "exit", "lang": "zh"}
    path = _desktop_prefs_path()
    if not path.is_file():
        return defaults
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            cb = raw.get("close_behavior")
            lang = raw.get("lang")
            return {
                "close_behavior": cb if cb in ("exit", "tray") else "exit",
                "lang": lang if lang in ("zh", "en") else "zh",
            }
    except (OSError, ValueError):
        pass
    return defaults


def save_desktop_prefs(prefs: dict) -> dict:
    clean = {
        "close_behavior": prefs.get("close_behavior") if prefs.get("close_behavior") in ("exit", "tray") else "exit",
        "lang": prefs.get("lang") if prefs.get("lang") in ("zh", "en") else "zh",
    }
    path = _desktop_prefs_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass
    return clean


def _set_app_user_model_id():
    if os.name != "nt":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "Syzygy.MathematicalWorkbench.Desktop"
        )
    except Exception:
        pass


def _confirm_exit_dialog(title: str, message: str) -> bool:
    if os.name != "nt":
        return True
    try:
        res = ctypes.windll.user32.MessageBoxW(0, message, title, MB_YESNO | MB_ICONWARNING)
        return res == IDYES
    except Exception:
        return True


def _error_dialog(title: str, message: str):
    if os.name != "nt":
        return
    try:
        ctypes.windll.user32.MessageBoxW(0, message, title, MB_ICONERROR)
    except Exception:
        pass


class TrayController:
    """WinForms NotifyIcon controller executing all UI operations safely via BeginInvoke."""

    def __init__(self, ico_path: Path, server: app.Workshop, prefs: dict):
        self.ico_path = ico_path
        self.server = server
        self.prefs = dict(prefs)
        self.window = None
        self.notify_icon = None
        self._show_item = None
        self._exit_item = None
        self.force_exit = False
        self._balloon_shown = False

    @property
    def close_behavior(self) -> str:
        return self.prefs.get("close_behavior", "exit")

    @property
    def lang(self) -> str:
        return self.prefs.get("lang", "zh")

    def bind(self, window):
        self.window = window

    def _invoke_ui(self, fn):
        if os.name != "nt" or self.window is None:
            return False
        native = getattr(self.window, "native", None)
        if native is None:
            return False
        try:
            from System import Action
            if native.InvokeRequired:
                native.BeginInvoke(Action(fn))
            else:
                fn()
            return True
        except Exception:
            return False

    def setup_on_loaded(self):
        """Apply window icon and initialize the WinForms NotifyIcon on the UI thread."""
        if os.name != "nt" or self.window is None:
            return

        def _init():
            try:
                import clr
                clr.AddReference("System.Drawing")
                clr.AddReference("System.Windows.Forms")
                from System.Drawing import Icon
                from System.Windows.Forms import ContextMenuStrip, MouseButtons, NotifyIcon

                native = getattr(self.window, "native", None)
                icon_obj = Icon(str(self.ico_path)) if self.ico_path.is_file() else None
                if native is not None and icon_obj is not None:
                    try:
                        native.Icon = icon_obj
                    except Exception:
                        pass

                ni = NotifyIcon()
                if icon_obj is not None:
                    ni.Icon = icon_obj
                elif native is not None and native.Icon is not None:
                    ni.Icon = native.Icon
                ni.Text = "Syzygy"
                ni.Visible = self.close_behavior == "tray"

                menu = ContextMenuStrip()
                show_item = menu.Items.Add(self._label_show())
                exit_item = menu.Items.Add(self._label_exit())

                def _on_show(sender, args):
                    self.restore_window()

                def _on_exit(sender, args):
                    self.request_real_exit()

                def _on_mouse_click(sender, args):
                    if args.Button == MouseButtons.Left:
                        self.restore_window()

                show_item.Click += _on_show
                exit_item.Click += _on_exit
                ni.DoubleClick += _on_show
                ni.MouseClick += _on_mouse_click
                ni.ContextMenuStrip = menu

                self.notify_icon = ni
                self._show_item = show_item
                self._exit_item = exit_item
                self._apply_title_ui()
            except Exception:
                pass

        self._invoke_ui(_init)

    def _label_show(self) -> str:
        return "Show Syzygy Window" if self.lang == "en" else "显示 Syzygy 窗口"

    def _label_exit(self) -> str:
        return "Exit Syzygy" if self.lang == "en" else "彻底退出 Syzygy"

    def _apply_title_ui(self):
        native = getattr(self.window, "native", None) if self.window else None
        if native is not None:
            try:
                native.Text = "Syzygy · Mathematical Research Workbench" if self.lang == "en" else "Syzygy · 数学研究工作台"
            except Exception:
                pass
        if self._show_item is not None:
            try:
                self._show_item.Text = self._label_show()
            except Exception:
                pass
        if self._exit_item is not None:
            try:
                self._exit_item.Text = self._label_exit()
            except Exception:
                pass

    def set_close_behavior(self, mode: str) -> dict:
        if mode not in ("exit", "tray"):
            raise ValueError("Invalid close behavior")
        self.prefs["close_behavior"] = mode
        saved = save_desktop_prefs(self.prefs)

        def _sync():
            if self.notify_icon is not None:
                try:
                    self.notify_icon.Visible = (mode == "tray")
                except Exception:
                    pass

        self._invoke_ui(_sync)
        return saved

    def set_language(self, lang: str) -> dict:
        if lang not in ("zh", "en"):
            return self.prefs
        self.prefs["lang"] = lang
        saved = save_desktop_prefs(self.prefs)
        self._invoke_ui(self._apply_title_ui)
        return saved

    def minimize_to_tray(self) -> bool:
        if os.name != "nt" or self.window is None:
            return False

        def _hide():
            try:
                from System.Windows.Forms import ToolTipIcon
                if self.notify_icon is not None:
                    self.notify_icon.Visible = True
                native = getattr(self.window, "native", None)
                if native is not None:
                    native.Hide()
                if self.notify_icon is not None and not self._balloon_shown:
                    self._balloon_shown = True
                    title = "Syzygy"
                    msg = (
                        "Syzygy minimized to tray and will keep running in the background. Click the tray icon to restore."
                        if self.lang == "en" else
                        "Syzygy 已最小化到系统托盘，正在后台继续运行。点击托盘图标可随时恢复窗口。"
                    )
                    self.notify_icon.ShowBalloonTip(2600, title, msg, ToolTipIcon.Info)
            except Exception:
                pass

        return self._invoke_ui(_hide)

    def restore_window(self):
        def _show():
            try:
                from System.Windows.Forms import FormWindowState
                native = getattr(self.window, "native", None)
                if native is not None:
                    native.Show()
                    if native.WindowState == FormWindowState.Minimized:
                        native.WindowState = FormWindowState.Normal
                    native.TopMost = True
                    native.TopMost = False
                    native.Activate()
                if self.notify_icon is not None and self.close_behavior != "tray":
                    self.notify_icon.Visible = False
            except Exception:
                pass

        self._invoke_ui(_show)

    def request_real_exit(self):
        def _close():
            try:
                self.force_exit = True
                native = getattr(self.window, "native", None)
                if native is not None:
                    native.Close()
                elif self.window is not None:
                    self.window.destroy()
            except Exception:
                pass

        self._invoke_ui(_close)

    def dispose(self):
        def _cleanup():
            if self.notify_icon is not None:
                try:
                    self.notify_icon.Visible = False
                    self.notify_icon.Dispose()
                except Exception:
                    pass
                self.notify_icon = None

        self._invoke_ui(_cleanup)


class DesktopApi:
    """Safe bridge exposed to Syzygy frontend as window.pywebview.api.

    All non-callable state MUST start with '_' so pywebview does not recursively
    introspect WinForms / .NET object graphs when binding js_api.
    """

    def __init__(self, runs_dir: Path, tray: TrayController):
        self._runs_dir = runs_dir
        self._tray = tray
        self._window = None

    def _bind(self, window):
        self._window = window
        self._tray.bind(window)

    def get_desktop_prefs(self):
        return {**self._tray.prefs, "tray_supported": os.name == "nt"}

    def set_close_behavior(self, mode: str):
        return self._tray.set_close_behavior(mode)

    def set_language(self, lang: str):
        return self._tray.set_language(lang)

    def _artifact_path(self, run_id: str, filename: str) -> Path:
        if not isinstance(run_id, str) or not RUN_ID_RE.fullmatch(run_id):
            raise ValueError("无效的运行编号。")
        if filename not in app.ARTIFACTS:
            raise ValueError("不支持的文件类型。")
        root = self._runs_dir.resolve()
        target = (root / run_id / filename).resolve()
        if target.parent.parent != root or not target.is_file():
            raise FileNotFoundError("找不到该产物文件。")
        return target

    def open_external(self, url: str):
        if not isinstance(url, str):
            return False
        parsed = urlsplit(url.strip())
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        return bool(webbrowser.open(url.strip()))

    def save_artifact(self, run_id: str, filename: str):
        source = self._artifact_path(run_id, filename)
        if self._window is None:
            return {"saved": False}
        import webview
        save_mode = getattr(getattr(webview, "FileDialog", None), "SAVE", getattr(webview, "SAVE_DIALOG", 30))
        ext = "PDF 文档 (*.pdf)" if filename.endswith(".pdf") else "LaTeX 源码 (*.tex)"
        selection = self._window.create_file_dialog(
            save_mode,
            save_filename=filename,
            file_types=(ext, "所有文件 (*.*)"),
        )
        if not selection:
            return {"saved": False}
        dest = selection[0] if isinstance(selection, (list, tuple)) else selection
        if not dest:
            return {"saved": False}
        dest_path = Path(dest)
        shutil.copy2(source, dest_path)
        return {"saved": True, "path": str(dest_path)}

    def open_artifact(self, run_id: str, filename: str):
        target = self._artifact_path(run_id, filename)
        if os.name == "nt":
            os.startfile(str(target))
            return True
        return bool(webbrowser.open(target.as_uri()))

    def open_run_folder(self, run_id: str):
        if not isinstance(run_id, str) or not RUN_ID_RE.fullmatch(run_id):
            raise ValueError("无效的运行编号。")
        root = self._runs_dir.resolve()
        folder = (root / run_id).resolve()
        if folder.parent != root or not folder.is_dir():
            raise FileNotFoundError("找不到该运行目录。")
        if os.name == "nt":
            os.startfile(str(folder))
            return True
        return False

    def open_runs_root(self):
        root = self._runs_dir.resolve()
        root.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(str(root))
            return True
        return False


def _run_smoke_test(server: app.Workshop) -> int:
    """Verify embedded HTTP service, Plan B assets, and imported run history."""
    base = f"http://127.0.0.1:{server.server_port}"
    opener = build_opener(ProxyHandler({}))
    with opener.open(base + "/api/health", timeout=5) as r:
        health = json.loads(r.read().decode("utf-8"))
    with opener.open(base + "/", timeout=5) as r:
        html = r.read().decode("utf-8")
    with opener.open(base + "/app.css", timeout=5) as r:
        css = r.read().decode("utf-8")
    with opener.open(base + "/app.js", timeout=5) as r:
        js = r.read().decode("utf-8")
    with opener.open(base + "/api/runs", timeout=5) as r:
        runs_payload = json.loads(r.read().decode("utf-8"))
    runs = runs_payload.get("runs", [])
    first_detail = None
    if runs:
        rid = runs[0]["id"]
        with opener.open(f"{base}/api/runs/{rid}?after=0", timeout=15) as r:
            st = json.loads(r.read().decode("utf-8"))
        first_detail = {
            "id": st.get("id"),
            "title": st.get("title"),
            "status": st.get("status"),
            "facts": len(st.get("facts") or []),
            "events": len(st.get("events") or []),
            "actors": len(st.get("actors") or {}),
            "verification_graphs": list((st.get("verification_graphs") or {}).keys()),
            "artifacts": st.get("artifacts") or [],
            "user_guidance": len(st.get("user_guidance") or []),
            "has_task_text": bool(st.get("task_text")),
            "has_saved_settings": bool(st.get("saved_settings")),
        }
    report = {
        "ok": True,
        "frozen": paths.is_frozen(),
        "bundle_root": str(paths.bundle_root()),
        "runs_root": str(server.runs_dir),
        "health": health,
        "assets_bytes": {"html": len(html), "css": len(css), "js": len(js)},
        "runs_count": len(runs),
        "first_run": first_detail,
        "desktop_prefs": load_desktop_prefs(),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    return 0


def main():
    _set_app_user_model_id()
    runs_dir = paths.runs_root()
    runs_dir.mkdir(parents=True, exist_ok=True)
    server = app.Workshop(0, runs_dir)
    server_thread = Thread(target=server.serve_forever, name="syzygy-http", daemon=True)
    server_thread.start()

    if "--smoke-test" in sys.argv:
        try:
            code = _run_smoke_test(server)
        finally:
            server.shutdown()
            server.server_close()
        raise SystemExit(code)

    url = f"http://127.0.0.1:{server.server_port}/"
    ico_path = paths.bundle_root() / "assets" / "syzygy.ico"
    prefs = load_desktop_prefs()
    tray = TrayController(ico_path, server, prefs)
    api = DesktopApi(runs_dir, tray)

    try:
        import webview

        initial_title = (
            "Syzygy · Mathematical Research Workbench" if prefs.get("lang") == "en"
            else "Syzygy · 数学研究工作台"
        )
        window = webview.create_window(
            initial_title,
            url=url,
            js_api=api,
            width=1280,
            height=820,
            min_size=(900, 600),
            background_color="#F7F7F5",
            text_select=True,
            confirm_close=False,
        )
        api._bind(window)

        def on_closing():
            if not tray.force_exit and tray.close_behavior == "tray":
                if tray.minimize_to_tray():
                    return False
            with server.jobs_lock:
                running = any(not job.finished.is_set() for job in server.jobs.values())
            if running:
                title = "Syzygy · Confirm Exit" if tray.lang == "en" else "Syzygy · 确认退出"
                msg = (
                    "A mathematical research run is currently active. Consider clicking 'Save & Pause' first.\n\nAre you sure you want to stop the run and exit?"
                    if tray.lang == "en" else
                    "当前有数学研究正在运行。建议先点击「保存后暂停」，等待状态变为「已暂停」后再退出。\n\n确认要直接中止并关闭窗口吗？"
                )
                ok = _confirm_exit_dialog(title, msg)
                if not ok:
                    tray.force_exit = False
                    return False
                with server.jobs_lock:
                    for job in server.jobs.values():
                        job.stop()
            tray.dispose()
            return True

        window.events.closing += on_closing
        window.events.loaded += tray.setup_on_loaded

        storage_dir = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "SyzygyDesktop" / "WebView2"
        storage_dir.mkdir(parents=True, exist_ok=True)
        webview.start(
            gui="edgechromium",
            private_mode=False,
            storage_path=str(storage_dir),
            debug="--debug" in sys.argv,
        )
    except Exception:
        log_path = paths.data_root() / "syzygy-error.log"
        details = traceback.format_exc()
        try:
            log_path.write_text(details, encoding="utf-8")
        except OSError:
            pass
        _error_dialog("Syzygy 启动失败", f"桌面窗口未能正常初始化，详细错误已记录至：\n{log_path}")
        raise
    finally:
        tray.dispose()
        with server.jobs_lock:
            for job in server.jobs.values():
                job.stop()
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
