"""Thread-safe in-memory controls used by the webview-only backend."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Event, RLock, Timer
from typing import Any, Callable


class StateValue:
    def __init__(self, value: Any = "", app_state=None, state_key=None):
        self._value = value
        self._lock = RLock()
        self._app_state = app_state
        self._state_key = state_key
        if app_state is not None and state_key:
            app_state.update({state_key: value})

    def get(self):
        with self._lock:
            return self._value

    def set(self, value):
        with self._lock:
            self._value = value
        if self._app_state is not None and self._state_key:
            self._app_state.update({self._state_key: value})


class RuntimeControl:
    """Minimal state holder for code paths shared with the old desktop form."""

    def __init__(self, app_state=None, bindings=None, **values):
        self._lock = RLock()
        self._app_state = app_state
        self._bindings = dict(bindings or {})
        self._values = {"state": "normal", "text": "", "mode": "determinate"}
        self._values.update(values)
        self._text = str(values.get("text", ""))
        self._progress = 0.0
        self._mapped = False
        self._manager = ""
        self._items = list(values.get("values", []))
        for binding in self._bindings:
            if binding == "values":
                self._publish(binding, self._items)
            elif binding == "text":
                self._publish(binding, self._text)
            else:
                self._publish(binding, self._values.get(binding))

    def _publish(self, binding, value):
        state_key = self._bindings.get(binding)
        if self._app_state is None or state_key is None:
            return
        if binding == "state":
            value = str(value) != "disabled"
        self._app_state.update({state_key: value})

    def configure(self, **values):
        with self._lock:
            self._values.update(values)
            if "text" in values:
                self._text = str(values["text"])
            if "values" in values:
                self._items = list(values["values"] or [])
        for key, value in values.items():
            if key in {"text", "state", "values"}:
                self._publish(key, list(value) if key == "values" else value)

    config = configure

    def cget(self, name):
        with self._lock:
            return self._values.get(name, "")

    def get(self, *args):
        with self._lock:
            if args and args[0] in {"1.0", "1.0c"}:
                return self._text
            variable = self._values.get("textvariable")
            if variable is not None:
                return variable.get()
            if "value" in self._values:
                return self._values["value"]
            return self._values.get("text", self._text)

    def set(self, value):
        with self._lock:
            self._progress = float(value)
            self._values["value"] = self._progress
            self._text = str(value)
        self._publish("value", self._progress)

    def insert(self, index, text):
        value = str(text)
        with self._lock:
            if index in ("end", "end-1c"):
                self._text += value
            else:
                try:
                    offset = int(index)
                except (TypeError, ValueError):
                    offset = len(self._text)
                self._text = self._text[:offset] + value + self._text[offset:]
            self._values["text"] = self._text
            variable = self._values.get("textvariable")
            if variable is not None:
                variable.set(self._text)
            self._publish("text", self._text)

    def _resolve_text_offset(self, pos) -> int:
        if isinstance(pos, int):
            return max(0, min(len(self._text), pos))
        raw = str(pos).strip()
        if raw in ("end", "end-1c"):
            return len(self._text)
        if "." in raw:
            line_part, col_part = raw.split(".", 1)
            try:
                line_no = max(1, int(line_part))
            except ValueError:
                line_no = 1
            try:
                col_no = max(0, int(col_part))
            except ValueError:
                col_no = 0
            lines = self._text.splitlines(keepends=True)
            if line_no > len(lines):
                return len(self._text)
            line_start = sum(len(lines[idx]) for idx in range(line_no - 1))
            line_str = lines[line_no - 1]
            max_col = len(line_str) - 1 if line_str.endswith("\n") else len(line_str)
            return line_start + min(col_no, max(0, max_col))
        try:
            return max(0, min(len(self._text), int(raw)))
        except (TypeError, ValueError):
            return 0

    def delete(self, first, last=None):
        with self._lock:
            start = self._resolve_text_offset(first)
            if last is None:
                end = min(len(self._text), start + 1)
            else:
                end = max(start, self._resolve_text_offset(last))
            self._text = self._text[:start] + self._text[end:]
            self._values["text"] = self._text
            variable = self._values.get("textvariable")
            if variable is not None:
                variable.set(self._text)
            self._publish("text", self._text)

    def index(self, _index):
        with self._lock:
            return f"{self._text.count(chr(10)) + 1}.0"

    def pack(self, *args, **kwargs):
        self._mapped, self._manager = True, "pack"
        self._publish("mapped", True)

    def grid(self, *args, **kwargs):
        self._mapped, self._manager = True, "grid"
        self._publish("mapped", True)

    def place(self, *args, **kwargs):
        self._mapped, self._manager = True, "place"
        self._publish("mapped", True)

    def pack_forget(self):
        self._mapped, self._manager = False, ""
        self._publish("mapped", False)

    grid_remove = pack_forget
    place_forget = pack_forget

    def winfo_ismapped(self):
        return self._mapped

    def winfo_manager(self):
        return self._manager

    def winfo_exists(self):
        return True

    def winfo_width(self):
        return 1040

    def winfo_height(self):
        return 680

    def winfo_pointerx(self):
        return -1

    def winfo_pointery(self):
        return -1

    def winfo_rootx(self):
        return 0

    def winfo_rooty(self):
        return 0

    def bind(self, *args, **kwargs):
        return None

    def bind_all(self, *args, **kwargs):
        return None

    def grid_columnconfigure(self, *args, **kwargs):
        return None

    def pack_propagate(self, *args, **kwargs):
        return None

    def see(self, *args, **kwargs):
        return None

    def lift(self, *args, **kwargs):
        return None

    def start(self, *args, **kwargs):
        return None

    def stop(self, *args, **kwargs):
        return None

    def destroy(self):
        self._mapped, self._manager = False, ""


class RuntimeWindow:
    """Timer and lifecycle host; there is no native window or Tk event loop."""

    def __init__(self):
        self._stopped = Event()
        self._lock = RLock()
        self._timers: dict[str, Timer] = {}
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="app-state")
        self.report_callback_exception = None

    def after(self, milliseconds: int, callback: Callable | None = None):
        if callback is None:
            return None
        token = f"timer-{id(callback)}-{id(object())}"

        def submit():
            with self._lock:
                self._timers.pop(token, None)
            if not self._stopped.is_set():
                def run_with_error_reporting():
                    try:
                        callback()
                    except Exception as exc:
                        if callable(self.report_callback_exception):
                            try:
                                self.report_callback_exception(type(exc), exc, exc.__traceback__)
                            except Exception:
                                pass
                try:
                    self._executor.submit(run_with_error_reporting)
                except RuntimeError:
                    pass

        timer = Timer(max(0, milliseconds) / 1000.0, submit)
        timer.daemon = True
        with self._lock:
            self._timers[token] = timer
        timer.start()
        return token

    def after_cancel(self, token):
        with self._lock:
            timer = self._timers.pop(token, None)
        if timer:
            timer.cancel()

    def bind(self, *args, **kwargs):
        return None

    bind_all = bind

    def protocol(self, _name, _callback):
        return None

    def winfo_viewable(self):
        return False

    def winfo_id(self):
        return 0

    def focus_displayof(self):
        return None

    def clipboard_get(self):
        return ""

    def clipboard_clear(self):
        return None

    def clipboard_append(self, _text):
        return None

    def mainloop(self):
        self._stopped.wait()

    def destroy(self):
        if self._stopped.is_set():
            return
        self._stopped.set()
        with self._lock:
            timers = list(self._timers.values())
            self._timers.clear()
        for timer in timers:
            timer.cancel()
        self._executor.shutdown(wait=False, cancel_futures=True)


WIDGET_INITIAL_VALUES = {
    "status_bar": {"text": "Ready"},
    "update_label": {"text": "Dependencies ready"},
    "speed_label": {"text": "Speed: --"},
    "size_label": {"text": "Size: --"},
    "eta_label": {"text": "ETA: --"},
    "total_time_label": {"text": "Total time: --"},
    "avg_speed_label": {"text": "Overall avg: --"},
    "info_title_label": {"text": "Title: --"},
    "info_duration_label": {"text": "Duration: --"},
    "info_resolution_label": {"text": "Resolution: --"},
    "info_size_label": {"text": "Approx. Size: --"},
    "info_format_label": {"text": "Format: --"},
    "thumbnail_label": {"text": "No Preview Available"},
    "verify_file_btn": {"text": "Verify File"},
    "pause_download_btn": {"text": "Pause", "state": "disabled"},
    "cancel_btn": {"text": "Cancel", "state": "disabled"},
    "video_format_option": {"values": ["No formats"]},
    "audio_format_option": {"values": ["No formats"]},
}

WIDGET_NAMES = (
    "advanced_auth_button", "advanced_auth_frame", "analyze_btn", "audio_format_option",
    "audio_formats_frame", "auto_subs_checkbox", "avg_speed_label", "browser_cookies_checkbox",
    "browser_cookies_option", "browser_queue_btn", "buttons_frame", "cancel_btn",
    "close_preview_btn", "cookie_file_button", "cookie_file_checkbox", "cookie_file_entry",
    "custom_headers_entry", "download_audio_btn", "download_btn", "download_video_btn",
    "embed_subs_checkbox", "eta_label", "filename_entry", "folder_entry", "folder_frame",
    "info_duration_label", "info_format_label", "info_frame", "info_playlist_btn",
    "info_resolution_label", "info_size_label", "info_title_label", "lang_option", "left_frame",
    "live_preview_btn", "log_text", "merge_all_btn", "merge_av_btn", "normal_subs_checkbox",
    "pause_download_btn", "pause_preview_btn", "playlist_btn", "progress_bar", "referer_checkbox",
    "referer_entry", "right_frame", "scroll_container", "size_label", "speed_label", "status_bar",
    "status_frame", "subs_frame", "subtitle_btn", "thumbnail_label", "total_time_label", "update_btn",
    "update_label", "url_entry", "verify_file_btn", "verify_file_frame", "video_format_option",
    "video_formats_frame",
)


def install_runtime_controls(app):
    control_bindings = {
        "url_entry": {"text": "url"},
        "custom_headers_entry": {"text": "custom_headers"},
        "status_bar": {"text": "status"},
        "update_label": {"text": "update_label"},
        "speed_label": {"text": "speed"},
        "size_label": {"text": "size"},
        "eta_label": {"text": "eta"},
        "total_time_label": {"text": "total_time"},
        "avg_speed_label": {"text": "avg_speed"},
        "info_frame": {"mapped": "info_visible"},
        "subs_frame": {"mapped": "subtitles_visible"},
        "info_title_label": {"text": "info_title"},
        "info_duration_label": {"text": "info_duration"},
        "info_resolution_label": {"text": "info_resolution"},
        "info_size_label": {"text": "info_size"},
        "info_format_label": {"text": "info_format"},
        "thumbnail_label": {"text": "thumbnail_text"},
        "progress_bar": {"value": "progress"},
        "verify_file_frame": {"mapped": "verify_file_visible"},
        "verify_file_btn": {"text": "verify_file_text", "state": "verify_file_enabled"},
        "cancel_btn": {"state": "cancel_enabled"},
        "analyze_btn": {"state": "analyze_enabled"},
        "download_btn": {"state": "download_enabled"},
        "download_video_btn": {"state": "download_video_enabled"},
        "download_audio_btn": {"state": "download_audio_enabled"},
        "video_format_option": {"state": "video_formats_enabled", "values": "video_formats"},
        "audio_format_option": {"state": "audio_formats_enabled", "values": "audio_formats"},
    }
    for name in WIDGET_NAMES:
        values = WIDGET_INITIAL_VALUES.get(name, {})
        linked_values = {
            "folder_entry": app.folder_var,
            "filename_entry": app.filename_var,
            "referer_entry": app.referer_var,
            "cookie_file_entry": app.cookie_file_var,
            "browser_cookies_option": app.browser_cookies_var,
            "video_format_option": app.video_format_var,
            "audio_format_option": app.audio_format_var,
        }
        if name in linked_values:
            values = {**values, "textvariable": linked_values[name]}
        control = RuntimeControl(
            app_state=app.app_state,
            bindings=control_bindings.get(name),
            **values,
        )
        if name == "progress_bar":
            control.set(0)
        setattr(app, name, control)
    app._action_buttons = tuple(getattr(app, name) for name in (
        "analyze_btn", "download_btn", "pause_download_btn", "playlist_btn", "subtitle_btn",
        "merge_av_btn", "merge_all_btn", "browser_queue_btn", "cancel_btn",
    ))
    app._action_buttons_compact_layout = None
