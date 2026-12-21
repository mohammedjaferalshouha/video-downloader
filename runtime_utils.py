"""Small platform, filesystem, download, and image helpers."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys

try:
    import requests
except ImportError:
    requests = None
try:
    from PIL import Image
except ImportError:
    Image = None


def get_platform_flags():
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def get_recovery_process_flags():
    flags = get_platform_flags()
    if sys.platform != "win32":
        flags["start_new_session"] = True
    return flags


def mark_owned_recovery_process_group(process):
    if sys.platform == "win32":
        return
    process._video_downloader_owned_process_group = True
    process._video_downloader_process_group_id = getattr(process, "pid", None)


def safe_path_for_ffmpeg(path):
    return str(path).replace("\\", "/").replace(":", "\\:").replace("'", r"'\\\''")


def crop_and_resize_image(image, target_width=280, target_height=210):
    image = image.copy()
    image_ratio = image.width / image.height
    target_ratio = target_width / target_height
    if image_ratio > target_ratio:
        new_width = int(target_ratio * image.height)
        offset = (image.width - new_width) // 2
        image = image.crop((offset, 0, offset + new_width, image.height))
    else:
        new_height = int(image.width / target_ratio)
        offset = (image.height - new_height) // 2
        image = image.crop((0, offset, image.width, offset + new_height))
    return image.resize((target_width, target_height), Image.Resampling.LANCZOS)


def download_file(
    url,
    dest,
    progress_callback=None,
    timeout=30,
    max_connections=8,
    minimum_range_size=2 * 1024 * 1024,
    cancel_check=None,
    connection_ladder=(8, 4, 2, 1),
    probe_fn=None,
    range_downloader=None,
    single_downloader=None,
):
    """Download a file using parallel byte-ranges (stepping down 8->4->2->1) with single-stream fallback."""
    from download_runtime.direct_ranges import (
        DirectRangeCancelled,
        DirectRangeError,
        DirectRangeRateLimited,
        download_file_single_stream,
        download_file_with_ranges,
        probe_direct_download_metadata,
    )

    if cancel_check and cancel_check():
        raise DirectRangeCancelled("Download cancelled by user")

    probe = probe_fn or probe_direct_download_metadata
    range_dl = range_downloader or download_file_with_ranges
    single_dl = single_downloader or download_file_single_stream
    min_range = max(64 * 1024, int(minimum_range_size))
    cap = max(1, min(16, int(max_connections)))

    def report_progress(downloaded, total, _elapsed=None):
        if progress_callback and total > 0:
            progress_callback(min(100.0, max(0.0, (downloaded / total) * 100.0)))

    total_size = 0
    supports_ranges = False
    target_url = url
    try:
        meta = probe(url)
        if isinstance(meta, dict):
            total_size = max(0, int(meta.get("size_bytes") or 0))
            supports_ranges = bool(meta.get("supports_ranges") and total_size > 0)
            final_url = str(meta.get("final_url") or "").strip()
            if final_url:
                target_url = final_url
    except DirectRangeCancelled:
        raise
    except Exception:
        total_size = 0
        supports_ranges = False
        target_url = url

    if cancel_check and cancel_check():
        raise DirectRangeCancelled("Download cancelled by user")

    if supports_ranges and total_size > min_range and cap >= 2:
        max_useful = max(1, (total_size + min_range - 1) // min_range)
        parallel_tiers = []
        for candidate in connection_ladder:
            try:
                value = int(candidate)
            except (TypeError, ValueError):
                continue
            if value < 2:
                continue
            workers = min(cap, max_useful, value)
            if workers >= 2 and workers not in parallel_tiers:
                parallel_tiers.append(workers)
        parallel_tiers.sort(reverse=True)

        for workers in parallel_tiers:
            if cancel_check and cancel_check():
                raise DirectRangeCancelled("Download cancelled by user")
            try:
                range_dl(
                    target_url,
                    dest,
                    total_size,
                    connections=workers,
                    minimum_range_size=min_range,
                    cancel_check=cancel_check,
                    progress_callback=report_progress,
                    max_attempts=2,
                )
                return dest
            except DirectRangeCancelled:
                raise
            except (DirectRangeRateLimited, DirectRangeError, OSError):
                if cancel_check and cancel_check():
                    raise DirectRangeCancelled("Download cancelled by user")
                continue

    if cancel_check and cancel_check():
        raise DirectRangeCancelled("Download cancelled by user")

    single_dl(
        url,
        dest,
        expected_size=total_size,
        cancel_check=cancel_check,
        progress_callback=report_progress,
    )
    return dest


def verify_sha256(filepath, expected_hash):
    sha256 = hashlib.sha256()
    with open(filepath, "rb") as handle:
        for chunk in iter(lambda: handle.read(4096), b""):
            sha256.update(chunk)
    return sha256.hexdigest() == expected_hash


class RecoveryPromotion(str):
    """Final path atomically created from an isolated recovery artifact."""

    def __new__(
        cls, final_path, recovery_source_path, recovery_artifact_identity="",
        recovery_artifact_reservation=None,
    ):
        instance = super().__new__(cls, str(final_path))
        instance.recovery_source_path = os.path.abspath(recovery_source_path)
        instance.recovery_promotion_owned = True
        instance.recovery_artifact_identity = recovery_artifact_identity
        instance.recovery_artifact_reservation = recovery_artifact_reservation
        return instance
