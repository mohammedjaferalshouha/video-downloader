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


def download_file(url, dest, progress_callback=None, timeout=30):
    with requests.get(url, stream=True, timeout=timeout) as response:
        response.raise_for_status()
        total_size = int(response.headers.get("content-length", 0))
        with open(dest, "wb") as handle:
            downloaded = 0
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    handle.write(chunk)
                    downloaded += len(chunk)
                    if progress_callback and total_size > 0:
                        progress_callback(downloaded / total_size * 100)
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
