"""Thread-safe plain Python state shared by the engine and HTTP bridge."""

from __future__ import annotations

from copy import deepcopy
from threading import RLock
from typing import Any


DEFAULT_GUI_STATE: dict[str, Any] = {
    "ok": True,
    "video_formats_enabled": True,
    "audio_formats_enabled": True,
    "download_video_enabled": True,
    "download_audio_enabled": True,
    "preview_active": False,
    "preview_paused": False,
    "web_preview": {
        "active": False,
        "kind": "",
        "video_url": "",
        "audio_url": "",
        "paused": False,
        "muted": False,
        "generation": 0,
    },
    "url": "",
    "use_referer": False,
    "referer": "",
    "use_browser_cookies": False,
    "browser_cookies": "chrome",
    "use_cookie_file": False,
    "cookie_file": "",
    "custom_headers": "",
    "normal_subs": False,
    "auto_subs": False,
    "embed_subs": False,
    "folder": "",
    "filename": "",
    "max_download_limit": "",
    "max_upload_limit": "",
    "p2p_stats": "",
    "direct_connections": [],
    "focus_seq": 0,
    "speed": "Speed: --",
    "size": "Size: --",
    "eta": "ETA: --",
    "total_time": "Total time: --",
    "avg_speed": "Overall avg: --",
    "progress": 0.0,
    "status": "Ready",
    "status_color": "#8FCFA8",
    "update_label": "Dependencies ready",
    "dependency_prompt": None,
    "dependency_progress": {
        "active": False,
        "title": "",
        "message": "",
        "percentage": None,
        "stalled": False,
        "stale_seconds": 0,
    },
    "merge_state": None,
    "queue_count": 0,
    "active_view": "downloader",
    "download_paused": False,
    "pause_enabled": False,
    "queue_items": None,
    "history_items": None,
    "playlist": None,
    "cancel_enabled": False,
    "analyze_enabled": True,
    "download_enabled": True,
    "info_visible": False,
    "info_title": "",
    "info_duration": "",
    "info_resolution": "",
    "info_size": "",
    "info_format": "",
    "video_formats": [],
    "audio_formats": [],
    "selected_video_format": "Select video format",
    "selected_audio_format": "Select audio format",
    "language_options": ["Choose subtitle type"],
    "selected_language": "",
    "thumbnail": "",
    "thumbnail_text": "No Preview Available",
    "logs": "",
    "subtitles_visible": False,
    "verify_file_visible": False,
    "verify_file_text": "Verify File",
    "verify_file_enabled": False,
    "completed_output_path": "",
    "open_location_visible": False,
    "open_file_visible": False,
}


class AppState:
    """Own the GUI contract as JSON-friendly data, protected by one reentrant lock."""

    def __init__(self, initial: dict[str, Any] | None = None):
        self._lock = RLock()
        self._values = deepcopy(DEFAULT_GUI_STATE)
        if initial:
            self._values.update(deepcopy(initial))

    def update(self, values: dict[str, Any]) -> None:
        with self._lock:
            self._values.update(deepcopy(values))

    def replace(self, values: dict[str, Any]) -> None:
        with self._lock:
            snapshot = deepcopy(DEFAULT_GUI_STATE)
            snapshot.update(deepcopy(values))
            self._values = snapshot

    def set_fields(self, values: dict[str, Any]) -> None:
        allowed = {
            "url", "use_referer", "referer", "folder", "filename",
            "use_browser_cookies", "browser_cookies", "use_cookie_file",
            "cookie_file", "custom_headers", "normal_subs", "auto_subs",
            "embed_subs", "selected_language", "selected_video_format",
            "selected_audio_format", "max_download_limit", "max_upload_limit",
        }
        self.update({key: value for key, value in values.items() if key in allowed})

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return deepcopy(self._values)
