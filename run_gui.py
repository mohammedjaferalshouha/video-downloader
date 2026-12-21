import os
import sys
import time
import json
import ctypes
import secrets
import subprocess
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as FuturesTimeoutError
from datetime import datetime
from app_paths import APP_NAME, APP_VERSION, get_app_dir, get_resource_dir, is_frozen
from startup_metrics import LOG_PATH as STARTUP_LOG_PATH, TRACE_ID as STARTUP_TRACE_ID
from startup_metrics import configure as configure_startup_metrics, mark as mark_startup

if "--version" in sys.argv[1:]:
    if sys.stdout:
        print(f"{APP_NAME} {APP_VERSION}")
    raise SystemExit(0)

if "--backend" in sys.argv[1:]:
    configure_startup_metrics(process="backend")
    mark_startup("backend_script_enter")
    from app_controller import AppController
    mark_startup("backend_imports_complete")
    mark_startup("controller_init_begin")
    _controller = AppController()
    mark_startup("controller_init_complete")
    _controller.run()
    raise SystemExit(0)

configure_startup_metrics(process="gui")
mark_startup("before_webview_import")
import webview
mark_startup("webview_imported")

RESOURCE_DIR = get_resource_dir()
APP_DIR = get_app_dir()
PROJECT_DIR = RESOURCE_DIR
UI_INDEX_PATH = os.path.join(RESOURCE_DIR, "ui", "index.html")
MAIN_PY_PATH = os.path.join(RESOURCE_DIR, "main.py")
ICON_PATH = os.path.join(RESOURCE_DIR, "app.ico")

if "--smoke-test" in sys.argv[1:]:
    import app_controller  # noqa: F401
    import requests  # noqa: F401
    import psutil  # noqa: F401
    from PIL import Image  # noqa: F401
    if not os.path.isfile(UI_INDEX_PATH):
        raise SystemExit(f"Missing UI asset: {UI_INDEX_PATH}")
    if not os.path.isfile(ICON_PATH):
        raise SystemExit(f"Missing icon asset: {ICON_PATH}")
    if sys.stdout:
        print(f"OK {APP_NAME} {APP_VERSION} frozen={is_frozen()} app_dir={APP_DIR}")
    raise SystemExit(0)
BRIDGE_PORT = 8765
BRIDGE_URL = f"http://127.0.0.1:{BRIDGE_PORT}"
BRIDGE_PORT_RANGE = range(8765, 8776)
BRIDGE_HEADER = "X-Browser-Media-Extractor"


def probe_bridge_port(port, timeout=0.4):
    bridge_url = f"http://127.0.0.1:{port}"
    req = urllib.request.Request(
        f"{bridge_url}/bridge-info",
        headers={BRIDGE_HEADER: "1"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
            if response.status == 200 and data.get("ok") and data.get("token"):
                return bridge_url, data["token"]
    except Exception:
        pass
    return None


def discover_bridge(timeout=0.4):
    """Find a bridge on any supported port without waiting on ports serially."""
    ports = tuple(BRIDGE_PORT_RANGE)
    executor = ThreadPoolExecutor(max_workers=len(ports), thread_name_prefix="bridge-probe")
    futures = [executor.submit(probe_bridge_port, port, timeout) for port in ports]
    try:
        for future in as_completed(futures, timeout=timeout):
            result = future.result()
            if result:
                return result
    except FuturesTimeoutError:
        pass
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    return None

if sys.platform == "win32":
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("VideoDownloader.App.v2")
    except Exception:
        pass


def compute_clamped_window_rect(win_rect, work_rect):
    """Clamp a normal-state window rect so its title bar never escapes above or off the active monitor."""
    left, top, right, bottom = (int(v) for v in win_rect)
    work_left, work_top, work_right, work_bottom = (int(v) for v in work_rect)
    width = max(1, right - left)
    height = max(1, bottom - top)
    work_w = max(1, work_right - work_left)
    work_h = max(1, work_bottom - work_top)

    new_w = min(width, work_w)
    new_h = min(height, work_h)

    new_top = top
    if new_top < work_top:
        new_top = work_top
    elif new_top > work_bottom - 48:
        new_top = max(work_top, work_bottom - new_h)

    new_left = left
    min_visible_x = min(new_w, 120)
    if new_left + new_w < work_left + min_visible_x:
        new_left = work_left
    elif new_left > work_right - min_visible_x:
        new_left = max(work_left, work_right - new_w)

    return new_left, new_top, new_w, new_h


def ensure_window_in_bounds(hwnd, allow_while_dragging=False):
    """Keep a normal-state Win32 window within its active monitor's working area without disturbing maximize/drag."""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        from ctypes import wintypes

        class _MONITORINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD),
            ]

        user32 = ctypes.windll.user32
        user32.IsWindow.argtypes = [wintypes.HWND]
        user32.IsWindow.restype = wintypes.BOOL
        user32.IsZoomed.argtypes = [wintypes.HWND]
        user32.IsZoomed.restype = wintypes.BOOL
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.IsIconic.restype = wintypes.BOOL
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.GetWindowRect.restype = wintypes.BOOL
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.MonitorFromWindow.restype = wintypes.HMONITOR
        user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]
        user32.GetMonitorInfoW.restype = wintypes.BOOL
        user32.SetWindowPos.argtypes = [
            wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, ctypes.c_uint,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL
        user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        user32.GetAsyncKeyState.restype = ctypes.c_short

        if not user32.IsWindow(hwnd) or user32.IsZoomed(hwnd) or user32.IsIconic(hwnd):
            return False
        if not allow_while_dragging and (user32.GetAsyncKeyState(0x01) & 0x8000):
            return False

        rect = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return False
        hmon = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
        if not hmon:
            return False
        mi = _MONITORINFO()
        mi.cbSize = ctypes.sizeof(_MONITORINFO)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            return False

        win_rect = (rect.left, rect.top, rect.right, rect.bottom)
        work_rect = (mi.rcWork.left, mi.rcWork.top, mi.rcWork.right, mi.rcWork.bottom)
        new_left, new_top, new_w, new_h = compute_clamped_window_rect(win_rect, work_rect)
        orig_w = rect.right - rect.left
        orig_h = rect.bottom - rect.top
        if (new_left, new_top, new_w, new_h) == (rect.left, rect.top, orig_w, orig_h):
            return False

        SWP_NOZORDER = 0x0004
        SWP_NOACTIVATE = 0x0010
        user32.SetWindowPos(hwnd, 0, new_left, new_top, new_w, new_h, SWP_NOZORDER | SWP_NOACTIVATE)
        return True
    except Exception:
        return False

class BridgeApi:
    def __init__(self, window_ref, backend_proc=None):
        self._window = window_ref
        self._backend_proc = backend_proc
        self._token = None
        self._bridge_url = None
        self._preview_hwnd = 0
        self._last_preview_rect = None
        self._pending_backend_rect_payload = None
        self._backend_rect_sync_running = False
        self._preview_sync_executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="preview-rect-sync",
        )

    def set_window(self, window):
        self._window = window

    def _get_host_hwnd(self):
        if self._window and hasattr(self._window, "native") and self._window.native:
            try:
                return int(self._window.native.Handle.ToInt64())
            except Exception:
                pass
        return 0

    def _resolve_preview_hwnd(self):
        if sys.platform != "win32":
            return 0
        try:
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            user32.IsWindow.argtypes = [wintypes.HWND]
            user32.IsWindow.restype = wintypes.BOOL
            if self._preview_hwnd and user32.IsWindow(self._preview_hwnd):
                return self._preview_hwnd
            self._preview_hwnd = 0
            host_hwnd = self._get_host_hwnd()
            if not host_hwnd:
                return 0
            enum_proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            user32.EnumChildWindows.argtypes = [wintypes.HWND, enum_proc_type, wintypes.LPARAM]
            user32.EnumChildWindows.restype = wintypes.BOOL
            user32.EnumWindows.argtypes = [enum_proc_type, wintypes.LPARAM]
            user32.EnumWindows.restype = wintypes.BOOL
            user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            user32.GetWindowTextW.restype = ctypes.c_int
            found = []

            def _on_child(hwnd, _lparam):
                buf = ctypes.create_unicode_buffer(128)
                if user32.GetWindowTextW(hwnd, buf, 128) > 0:
                    if buf.value.startswith("VideoDownloaderPreview-"):
                        found.append(int(hwnd))
                        return False
                return True

            user32.EnumChildWindows(host_hwnd, enum_proc_type(_on_child), 0)
            if not found:
                user32.EnumWindows(enum_proc_type(_on_child), 0)
            if found:
                self._preview_hwnd = found[0]
                return self._preview_hwnd
        except Exception:
            pass
        return 0

    def _schedule_backend_rect_sync(self, payload_data):
        self._pending_backend_rect_payload = payload_data
        if self._backend_rect_sync_running:
            return
        self._backend_rect_sync_running = True
        try:
            self._preview_sync_executor.submit(self._flush_backend_rect_sync)
        except Exception:
            self._backend_rect_sync_running = False

    def _flush_backend_rect_sync(self):
        try:
            while self._pending_backend_rect_payload is not None:
                payload_data = self._pending_backend_rect_payload
                self._pending_backend_rect_payload = None
                resp, _ = self._request_json(
                    "/gui/action",
                    payload_dict={"action": "sync_preview_rect", "data": payload_data},
                    timeout=1.0,
                )
                if isinstance(resp, dict) and "preview_hwnd" in resp:
                    try:
                        self._preview_hwnd = int(resp.get("preview_hwnd") or 0)
                    except Exception:
                        pass
        finally:
            self._backend_rect_sync_running = False

    def sync_preview_rect(self, rect):
        if not isinstance(rect, dict):
            return {"ok": False}
        self._last_preview_rect = dict(rect)
        moved_directly = False
        host_hwnd = self._get_host_hwnd()
        if sys.platform == "win32":
            hwnd = self._resolve_preview_hwnd()
            if hwnd:
                try:
                    from ctypes import wintypes
                    user32 = ctypes.windll.user32
                    user32.IsIconic.argtypes = [wintypes.HWND]
                    user32.IsIconic.restype = wintypes.BOOL
                    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
                    user32.ClientToScreen.restype = wintypes.BOOL
                    user32.MoveWindow.argtypes = [
                        wintypes.HWND, ctypes.c_int, ctypes.c_int,
                        ctypes.c_int, ctypes.c_int, wintypes.BOOL,
                    ]
                    user32.MoveWindow.restype = wintypes.BOOL
                    if (
                        rect.get("hidden")
                        or int(rect.get("width", 180)) <= 0
                        or int(rect.get("height", 112)) <= 0
                        or (host_hwnd and user32.IsIconic(host_hwnd))
                    ):
                        user32.MoveWindow(hwnd, -10000, -10000, 10, 10, True)
                    else:
                        rx = int(rect.get("x", 0))
                        ry = int(rect.get("y", 0))
                        rw = max(10, int(rect.get("width", 180)))
                        rh = max(10, int(rect.get("height", 112)))
                        if host_hwnd:
                            pt = wintypes.POINT(rx, ry)
                            if user32.ClientToScreen(host_hwnd, ctypes.byref(pt)):
                                rx, ry = int(pt.x), int(pt.y)
                        user32.MoveWindow(hwnd, rx, ry, rw, rh, True)
                    moved_directly = True
                except Exception:
                    pass
        payload_data = {"rect": rect}
        if host_hwnd:
            payload_data["host_hwnd"] = host_hwnd
        self._schedule_backend_rect_sync(payload_data)
        return {"ok": True, "direct": moved_directly}

    def on_host_window_moved(self, *_):
        if self._last_preview_rect:
            self.sync_preview_rect(self._last_preview_rect)

    def _ensure_token(self, force=False):
        if force:
            self._token = None
            self._bridge_url = None
        if self._token and self._bridge_url:
            return self._token
        bridge = discover_bridge(timeout=0.4)
        if bridge:
            self._bridge_url, self._token = bridge
            return self._token
        return None

    def _request_json(self, path, payload_dict=None, timeout=1.5):
        payload = (
            json.dumps(payload_dict).encode("utf-8")
            if payload_dict is not None
            else None
        )
        last_error = None
        for attempt in range(2):
            token = self._ensure_token(force=(attempt > 0))
            if not token:
                return None, last_error
            headers = {
                BRIDGE_HEADER: "1",
                "X-Bridge-Token": token,
            }
            if payload is not None:
                headers["Content-Type"] = "application/json; charset=utf-8"
            req = urllib.request.Request(
                f"{self._bridge_url}{path}",
                data=payload,
                headers=headers,
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout) as response:
                    return json.loads(response.read().decode("utf-8")), None
            except urllib.error.HTTPError as e:
                last_error = e
                if e.code in (401, 403) and attempt == 0:
                    self._token = None
                    self._bridge_url = None
                    continue
                break
            except (urllib.error.URLError, OSError) as e:
                last_error = e
                self._token = None
                self._bridge_url = None
                if attempt == 0:
                    continue
                break
            except Exception as e:
                last_error = e
                break
        return None, last_error

    def get_state(self):
        data, error = self._request_json("/gui/state", timeout=1.5)
        if data is not None:
            if isinstance(data, dict) and "preview_hwnd" in data:
                try:
                    self._preview_hwnd = int(data.get("preview_hwnd") or 0)
                except Exception:
                    pass
            return data
        if error is not None:
            return {"ok": False, "error": str(error)}
        return {"ok": False, "status": "Connecting to engine..."}

    def set_fields(self, fields):
        data, error = self._request_json(
            "/gui/action",
            payload_dict={"action": "set_fields", "data": fields},
            timeout=2.0,
        )
        if data is not None:
            return data
        if error is not None:
            return {"ok": False, "error": str(error)}
        return {"ok": False}

    def action(self, name, data=None):
        if not isinstance(data, dict):
            data = {}
        host_hwnd = self._get_host_hwnd()
        if host_hwnd:
            data["host_hwnd"] = host_hwnd
        resp, error = self._request_json(
            "/gui/action",
            payload_dict={"action": name, "data": data},
            timeout=2.5,
        )
        if resp is not None:
            if isinstance(resp, dict) and "preview_hwnd" in resp:
                try:
                    self._preview_hwnd = int(resp.get("preview_hwnd") or 0)
                except Exception:
                    pass
            return resp
        if error is not None:
            return {"ok": False, "error": str(error)}
        return {"ok": False}

    def focus_window(self):
        if not self._window:
            return {"ok": False}
        hwnd = self._get_host_hwnd() if sys.platform == "win32" else 0
        if sys.platform == "win32" and hwnd:
            try:
                from ctypes import wintypes
                user32 = ctypes.windll.user32
                user32.IsIconic.argtypes = [wintypes.HWND]
                user32.IsIconic.restype = wintypes.BOOL
                user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
                user32.ShowWindow.restype = wintypes.BOOL
                user32.SetForegroundWindow.argtypes = [wintypes.HWND]
                user32.SetForegroundWindow.restype = wintypes.BOOL
                if user32.IsIconic(hwnd):
                    user32.ShowWindow(hwnd, 9)  # SW_RESTORE preserves maximized state
                try:
                    self._window.show()
                except Exception:
                    pass
                ensure_window_in_bounds(hwnd)
                user32.SetForegroundWindow(hwnd)
            except Exception:
                pass
            return {"ok": True}
        try:
            self._window.restore()
        except Exception:
            pass
        try:
            self._window.show()
        except Exception:
            pass
        return {"ok": True}

    def browse_folder(self):
        if not self._window:
            return None
        result = self._window.create_file_dialog(webview.FOLDER_DIALOG)
        if result and len(result) > 0:
            return result[0]
        return None

    def browse_cookie_file(self):
        if not self._window:
            return None
        result = self._window.create_file_dialog(
            webview.OPEN_DIALOG,
            file_types=("Text Files (*.txt)", "All Files (*.*)")
        )
        if result and len(result) > 0:
            return result[0]
        return None

    def browse_torrent_file(self):
        if not self._window:
            return None
        result = self._window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=("Torrent Files (*.torrent)", "All Files (*.*)"),
        )
        if result and len(result) > 0:
            return result[0]
        return None

    def browse_merge_file(self, file_kind="video"):
        if not self._window:
            return None
        filters = {
            "video": ("Video files (*.mp4;*.mkv;*.mov;*.webm;*.avi;*.m4v;*.ts)", "All files (*.*)"),
            "audio": ("Audio files (*.aac;*.m4a;*.mp3;*.wav;*.flac;*.ogg;*.opus;*.mka)", "All files (*.*)"),
            "subtitle": ("Subtitle files (*.srt;*.vtt;*.ass;*.ssa)", "All files (*.*)"),
        }
        result = self._window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=filters.get(str(file_kind), filters["video"]),
        )
        if result and len(result) > 0:
            return result[0]
        return None

    def browse_merge_output(self):
        if not self._window:
            return None
        result = self._window.create_file_dialog(
            webview.SAVE_DIALOG,
            save_filename="merged.mp4",
            file_types=("MP4 video (*.mp4)", "All files (*.*)"),
        )
        if isinstance(result, (list, tuple)):
            return result[0] if result else None
        return result or None

    def browse_save_file(self, kind="download"):
        if not self._window:
            return None
        label, prefix = {
            "technical": ("Technical Log", "technical-log"),
            "download": ("Download Log", "download-log"),
        }.get(str(kind), ("Download Log", "download-log"))
        filename = f"{prefix}-{datetime.now().strftime('%Y%m%d-%H%M%S')}.txt"
        result = self._window.create_file_dialog(
            webview.SAVE_DIALOG,
            save_filename=filename,
            file_types=("Text files (*.txt)", "All files (*.*)"),
        )
        if isinstance(result, (list, tuple)):
            return result[0] if result else None
        return result or None


def is_backend_running():
    return discover_bridge() is not None


def start_backend():
    mark_startup("backend_probe_begin")
    if is_backend_running():
        mark_startup("backend_already_running")
        return None
    
    backend_env = os.environ.copy()
    backend_env["APP_STARTUP_TRACE_ID"] = STARTUP_TRACE_ID
    backend_env["APP_STARTUP_LOG_PATH"] = STARTUP_LOG_PATH
    backend_env["APP_STARTUP_PROCESS"] = "backend"
    if is_frozen():
        os.makedirs(APP_DIR, exist_ok=True)
        backend_env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        backend_command = [sys.executable, "--backend", "--hidden"]
        backend_cwd = APP_DIR
    else:
        python_exe = sys.executable
        # On Windows, prefer pythonw.exe to avoid an extra console window
        pythonw = os.path.join(os.path.dirname(python_exe), "pythonw.exe")
        exe_to_use = pythonw if os.path.exists(pythonw) else python_exe
        backend_command = [exe_to_use, MAIN_PY_PATH, "--hidden"]
        backend_cwd = PROJECT_DIR
    spawn_started = time.perf_counter()
    proc = subprocess.Popen(
        backend_command,
        cwd=backend_cwd,
        env=backend_env,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    )
    mark_startup("backend_process_spawned", since=spawn_started)

    # Wait for bridge readiness, with a wall-clock limit independent of probe time.
    deadline = time.monotonic() + 6.0
    backend_ready = False
    while time.monotonic() < deadline:
        remaining = deadline - time.monotonic()
        if discover_bridge(timeout=min(0.4, remaining)):
            mark_startup("backend_bridge_ready", since=spawn_started)
            backend_ready = True
            break
        if proc.poll() is not None:
            mark_startup("backend_process_exited_before_bridge", since=spawn_started)
            break
        time.sleep(min(0.1, max(0.0, deadline - time.monotonic())))
    if not backend_ready and proc.poll() is None:
        mark_startup("backend_wait_limit_reached", since=spawn_started)

    return proc


def main():
    mark_startup("gui_main_enter")
    backend_proc = start_backend()
    api = BridgeApi(None, backend_proc)

    mark_startup("window_create_begin")
    window = webview.create_window(
        title=f"{APP_NAME} - v{APP_VERSION}",
        url=UI_INDEX_PATH,
        js_api=api,
        width=1040,
        height=680,
        min_size=(900, 560),
        maximized=True,
        background_color="#0C0B16"
    )
    api.set_window(window)

    def refresh_webview_layout(*_):
        try:
            window.evaluate_js(
                "requestAnimationFrame(() => {"
                "document.documentElement.style.width = '100%';"
                "document.body.style.width = '100%';"
                "void document.body.offsetWidth;"
                "window.dispatchEvent(new Event('resize'));"
                "});"
            )
        except Exception:
            pass

    resize_end_hooked = {"done": False}

    def clamp_window_bounds(*_):
        hwnd = api._get_host_hwnd()
        if hwnd:
            ensure_window_in_bounds(hwnd)

    def hook_native_resize_end(*_):
        if resize_end_hooked["done"] or sys.platform != "win32":
            return
        native_form = getattr(window, "native", None)
        if not native_form:
            return
        try:
            native_form.ResizeEnd += lambda _sender, _args: (
                ensure_window_in_bounds(api._get_host_hwnd(), allow_while_dragging=True),
                api.on_host_window_moved(),
            )
            native_form.Move += lambda _sender, _args: api.on_host_window_moved()
            native_form.SizeChanged += lambda _sender, _args: api.on_host_window_moved()
            resize_end_hooked["done"] = True
        except Exception:
            pass

    window.events.shown += lambda: mark_startup("window_shown")
    window.events.loaded += lambda: mark_startup("page_loaded")
    window.events.shown += hook_native_resize_end
    window.events.shown += clamp_window_bounds
    window.events.shown += refresh_webview_layout
    window.events.loaded += refresh_webview_layout
    window.events.maximized += refresh_webview_layout
    window.events.maximized += api.on_host_window_moved
    window.events.minimized += api.on_host_window_moved
    window.events.moved += api.on_host_window_moved
    window.events.restored += clamp_window_bounds
    window.events.restored += refresh_webview_layout
    window.events.restored += api.on_host_window_moved
    mark_startup("window_create_returned")

    try:
        mark_startup("webview_start_begin")
        webview.start(
            gui="edgechromium",
            debug=False,
            icon=ICON_PATH if os.path.isfile(ICON_PATH) else None
        )
        mark_startup("webview_start_returned")
    finally:
        try:
            mark_startup("backend_shutdown_begin")
            api.action("shutdown")
            if backend_proc:
                backend_proc.wait(timeout=4)
            mark_startup("backend_shutdown_complete")
        except Exception:
            pass
        if backend_proc:
            try:
                if backend_proc.poll() is None:
                    backend_proc.terminate()
                    backend_proc.wait(timeout=2)
            except Exception:
                pass


if __name__ == "__main__":
    main()
