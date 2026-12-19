"""Centralized path resolution for source and frozen (PyInstaller) runs."""

from __future__ import annotations

import os
import sys

APP_NAME = "Video Downloader"
APP_VERSION = "2.0.0"
APP_DATA_FOLDER_NAME = "VideoDownloader"


def is_frozen() -> bool:
    """Return True when running from a frozen executable bundle."""
    return bool(getattr(sys, "frozen", False))


def get_resource_dir() -> str:
    """Return the read-only directory containing bundled assets (ui/, app.ico)."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return os.path.abspath(meipass)
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def get_app_dir() -> str:
    """Return the writable directory for config, history, logs, and downloaded tools."""
    if not is_frozen():
        return os.path.dirname(os.path.abspath(__file__))
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base:
            return os.path.join(base, APP_DATA_FOLDER_NAME)
        return os.path.dirname(os.path.abspath(sys.executable))
    xdg_data = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(xdg_data, APP_DATA_FOLDER_NAME)
