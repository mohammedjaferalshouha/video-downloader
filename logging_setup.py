"""Redacted rotating diagnostics and process-wide exception hooks."""

from __future__ import annotations

import logging
import os
import re
import sys
import threading
import warnings
from logging.handlers import RotatingFileHandler
from urllib.parse import urlparse

from app_paths import get_app_dir


KNOWN_URL_FILE_EXTENSIONS = frozenset({
    "3gp", "aac", "avi", "css", "ec3", "fmp4", "html", "jpeg", "jpg",
    "m3u8", "m4a", "m4s", "mp4", "mpd", "png", "srt", "ts", "vtt",
    "webm", "webvtt",
})
APP_DIRECTORY = get_app_dir()
TECHNICAL_LOG_DIRECTORY = os.path.join(APP_DIRECTORY, "logs")
TECHNICAL_LOG_PATH = os.path.join(TECHNICAL_LOG_DIRECTORY, "technical.log")


def redact_technical_text(value):
    """Hide request credentials, query strings, and long opaque URL signatures."""
    text = str(value)

    def redact_url(match):
        parsed = urlparse(match.group(0))
        if not parsed.scheme or not parsed.netloc:
            return match.group(0)
        safe_path_parts = []
        for part in parsed.path.split("/"):
            stem, dot, extension = part.rpartition(".")
            normalized_extension = extension.lower()
            has_known_extension = bool(dot) and normalized_extension in KNOWN_URL_FILE_EXTENSIONS
            opaque_part = stem if has_known_extension else part
            is_opaque_signature = (
                len(opaque_part) >= 48
                and re.fullmatch(r"[A-Za-z0-9_.-]+", opaque_part or "") is not None
            )
            safe_path_parts.append(
                f"<redacted>{dot}{extension}" if is_opaque_signature and has_known_extension
                else "<redacted>" if is_opaque_signature
                else part
            )
        safe_path = "/".join(safe_path_parts)
        clean_url = f"{parsed.scheme}://{parsed.netloc}{safe_path}"
        return f"{clean_url}?<redacted>" if parsed.query else clean_url

    text = re.sub(r"https?://[^\s'\"<>]+", redact_url, text)
    return re.sub(
        r"(?i)(\b(?:cookie|authorization|x-[\w-]*(?:token|key)|token|key)\s*[:=]\s*)([^\r\n]+)",
        r"\1<redacted>",
        text,
    )


class SafeTechnicalFormatter(logging.Formatter):
    def format(self, record):
        return redact_technical_text(super().format(record))


class SafeRotatingFileHandler(RotatingFileHandler):
    def doRollover(self):
        try:
            super().doRollover()
        except (PermissionError, OSError):
            pass


def setup_technical_logger():
    logger = logging.getLogger("video_downloader.technical")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if logger.handlers:
        return logger
    try:
        os.makedirs(TECHNICAL_LOG_DIRECTORY, exist_ok=True)
        handler = SafeRotatingFileHandler(
            TECHNICAL_LOG_PATH, maxBytes=1_000_000, backupCount=5, encoding="utf-8",
        )
        handler.setFormatter(SafeTechnicalFormatter(
            "%(asctime)s | %(levelname)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        ))
        logger.addHandler(handler)
    except OSError:
        logger.addHandler(logging.NullHandler())
    return logger


TECHNICAL_LOGGER = setup_technical_logger()
_ORIGINAL_SHOWWARNING = warnings.showwarning
_ORIGINAL_EXCEPTHOOK = sys.excepthook


def record_runtime_warning(message, category, filename, lineno, file=None, line=None):
    TECHNICAL_LOGGER.warning(
        "Runtime warning | %s | %s:%s | %s",
        getattr(category, "__name__", str(category)), filename, lineno, message,
    )
    _ORIGINAL_SHOWWARNING(message, category, filename, lineno, file, line)


def record_unhandled_exception(exc_type, exc_value, exc_traceback):
    if issubclass(exc_type, KeyboardInterrupt):
        _ORIGINAL_EXCEPTHOOK(exc_type, exc_value, exc_traceback)
        return
    TECHNICAL_LOGGER.critical(
        "Unhandled application exception",
        exc_info=(exc_type, exc_value, exc_traceback),
    )
    _ORIGINAL_EXCEPTHOOK(exc_type, exc_value, exc_traceback)


def record_unhandled_thread_exception(args):
    TECHNICAL_LOGGER.critical(
        "Unhandled background exception | thread=%s",
        getattr(args.thread, "name", "unknown"),
        exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
    )
    if getattr(threading, "__excepthook__", None):
        threading.__excepthook__(args)


warnings.showwarning = record_runtime_warning
sys.excepthook = record_unhandled_exception
if hasattr(threading, "excepthook"):
    threading.excepthook = record_unhandled_thread_exception
