"""Small process-safe startup timing log shared by the GUI and backend."""

from __future__ import annotations

import os
import threading
import time
import uuid
from datetime import datetime

from app_paths import get_app_dir


_PROCESS_STARTED = time.perf_counter()
_TRACE_ID = os.environ.get("APP_STARTUP_TRACE_ID") or uuid.uuid4().hex[:12]
_LOG_PATH = os.environ.get("APP_STARTUP_LOG_PATH") or os.path.join(
    get_app_dir(), "logs", "startup.log"
)
TRACE_ID = _TRACE_ID
LOG_PATH = _LOG_PATH
_PROCESS_NAME = os.environ.get("APP_STARTUP_PROCESS", "application")
os.environ.setdefault("APP_STARTUP_TRACE_ID", _TRACE_ID)
os.environ.setdefault("APP_STARTUP_LOG_PATH", _LOG_PATH)
os.environ.setdefault("APP_STARTUP_PROCESS", _PROCESS_NAME)
_LOCK = threading.Lock()
_LAST_MARK = _PROCESS_STARTED


def configure(*, process: str | None = None) -> None:
    """Set the process label while keeping the shared trace ID and log path."""
    global _PROCESS_NAME
    if process:
        _PROCESS_NAME = str(process)
        os.environ["APP_STARTUP_PROCESS"] = _PROCESS_NAME


def mark(stage: str, *, since: float | None = None) -> float:
    """Append a timestamp and elapsed durations for one startup stage."""
    global _LAST_MARK
    now = time.perf_counter()
    with _LOCK:
        delta_ms = (now - _LAST_MARK) * 1000
        _LAST_MARK = now
        try:
            os.makedirs(os.path.dirname(_LOG_PATH), exist_ok=True)
            since_text = ""
            if since is not None:
                since_text = f" | since_ms={(now - since) * 1000:.1f}"
            line = (
                f"{datetime.now().astimezone().isoformat(timespec='milliseconds')}"
                f" | trace={_TRACE_ID} | process={_PROCESS_NAME} | pid={os.getpid()}"
                f" | stage={stage} | elapsed_ms={(now - _PROCESS_STARTED) * 1000:.1f}"
                f" | delta_ms={delta_ms:.1f}{since_text}\n"
            )
            with open(_LOG_PATH, "a", encoding="utf-8") as log_file:
                log_file.write(line)
        except OSError:
            pass
    return now

