"""Small platform, filesystem, download, and image helpers."""

from __future__ import annotations

import collections
import hashlib
import os
import re
import subprocess
import sys
import threading
import time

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


def _validate_exact_content_range(header_value, start, end, total_size):
    match = re.fullmatch(
        r"bytes\s+(\d+)-(\d+)/(\d+|\*)",
        str(header_value or "").strip(),
        re.IGNORECASE,
    )
    if not match:
        return False
    received_start, received_end, received_total = match.groups()
    return (
        int(received_start) == start
        and int(received_end) == end
        and received_total != "*"
        and int(received_total) == total_size
    )


def _retry_after_seconds(headers):
    from email.utils import parsedate_to_datetime

    value = str((headers or {}).get("Retry-After", "") or "").strip()
    if value.isdigit():
        return max(0, int(value))
    if not value:
        return 0
    try:
        retry_at = parsedate_to_datetime(value)
        return max(0, int(retry_at.timestamp() - time.time()))
    except (TypeError, ValueError, OverflowError):
        return 0


class _DynamicSegment:
    __slots__ = (
        "seg_id",
        "pos",
        "end",
        "status",
        "worker_gen",
        "started_at",
        "samples",
        "errors",
        "replacements",
    )

    def __init__(self, seg_id, start, end):
        self.seg_id = seg_id
        self.pos = start
        self.end = end
        self.status = "pending"
        self.worker_gen = 0
        self.started_at = 0.0
        self.samples = collections.deque()
        self.errors = 0
        self.replacements = 0

    def remaining(self):
        return max(0, self.end - self.pos + 1)

    def record_sample(self, now):
        self.samples.append((now, self.pos))
        cutoff = now - 4.0
        while len(self.samples) > 2 and self.samples[0][0] < cutoff:
            self.samples.popleft()

    def recent_bps(self, now):
        if len(self.samples) < 2:
            if self.started_at <= 0:
                return 0.0
            return 0.0
        t0, p0 = self.samples[0]
        dt = max(now - t0, 0.001)
        return max(0.0, (self.pos - p0) / dt)


def download_file_dynamic_ranges(
    url,
    destination,
    total_size,
    headers=None,
    connections=8,
    min_split_size=512 * 1024,
    cancel_check=None,
    progress_callback=None,
    status_callback=None,
    request_get=None,
    max_attempts=2,
    slow_grace_seconds=5.0,
    slow_min_fast_bps=512 * 1024,
    slow_ratio=0.25,
    max_replacements_per_segment=4,
    max_total_replacements=24,
    chunk_size=64 * 1024,
    connect_timeout=10,
    read_timeout=12,
    retry_sleep=time.sleep,
):
    """Download a byte-range file with dynamic work-stealing and slow-socket replacement."""
    from download_runtime.direct_ranges import (
        DirectRangeCancelled,
        DirectRangeError,
        DirectRangeRateLimited,
        RangeDownloadResult,
    )

    if request_get is None:
        if requests is None:
            raise DirectRangeError("requests is not available")
        request_get = requests.get

    req_exception = requests.RequestException if requests is not None else OSError
    total_size = int(total_size)
    if total_size <= 0:
        raise ValueError("total_size must be positive")
    min_split = max(64 * 1024, int(min_split_size))
    worker_count = min(
        max(1, min(16, int(connections))),
        max(1, (total_size + min_split - 1) // min_split),
    )
    max_attempts = max(1, min(int(max_attempts), 5))
    chunk_size = max(16 * 1024, int(chunk_size))

    part_size = (total_size + worker_count - 1) // worker_count
    segments = []
    next_seg_id = 0
    for idx in range(worker_count):
        start = idx * part_size
        if start >= total_size:
            break
        end = min(total_size - 1, ((idx + 1) * part_size) - 1)
        segments.append(_DynamicSegment(next_seg_id, start, end))
        next_seg_id += 1
    worker_count = len(segments)

    lock = threading.Lock()
    abort_event = threading.Event()
    started_at = time.monotonic()
    completed_bytes = 0
    total_replacements = 0
    fast_bps = 0.0
    first_error = None
    first_rate_limit = None
    speed_window = collections.deque([(started_at, 0)])
    last_emit = 0.0
    staging_path = f"{destination}.part"

    def is_user_cancelled():
        return bool(cancel_check and cancel_check())

    def is_aborted():
        return abort_event.is_set() or is_user_cancelled()

    def record_error(err, rate_limited=False):
        nonlocal first_error, first_rate_limit
        with lock:
            if rate_limited:
                if first_rate_limit is None:
                    first_rate_limit = err
            elif first_error is None:
                first_error = err
            abort_event.set()

    def emit_progress(force=False):
        nonlocal last_emit
        if not progress_callback and not status_callback:
            return
        with lock:
            now = time.monotonic()
            if not force and (now - last_emit) < 0.2:
                return
            last_emit = now
            done = completed_bytes
            active = sum(1 for s in segments if s.status == "active")
            speed_window.append((now, done))
            cutoff = now - 3.0
            while len(speed_window) > 2 and speed_window[0][0] < cutoff:
                speed_window.popleft()
            if len(speed_window) >= 2:
                t0, b0 = speed_window[0]
                dt = max(now - t0, 0.001)
                speed_bps = max(0.0, (done - b0) / dt)
            else:
                speed_bps = done / max(now - started_at, 0.001)
            elapsed = max(now - started_at, 0.001)
            pct = min(100.0, max(0.0, (done / total_size) * 100.0))
            eta_seconds = (
                max(0, int((total_size - done) / speed_bps))
                if speed_bps > 1.0 and done < total_size
                else None
            )
        if progress_callback:
            progress_callback(done, total_size, elapsed)
        if status_callback:
            try:
                status_callback({
                    "percentage": pct,
                    "downloaded_bytes": done,
                    "total_bytes": total_size,
                    "speed_bps": speed_bps,
                    "active_connections": active,
                    "eta_seconds": eta_seconds,
                })
            except Exception:
                pass

    def claim_next_segment():
        nonlocal next_seg_id
        with lock:
            if is_aborted():
                return None, 0
            now = time.monotonic()
            # 1. Pick any pending segment (initial or reset after transient failure/replacement).
            for seg in segments:
                if seg.status == "pending" and seg.remaining() > 0:
                    seg.status = "active"
                    seg.worker_gen += 1
                    seg.started_at = now
                    seg.samples.clear()
                    seg.samples.append((now, seg.pos))
                    return seg, seg.worker_gen
            # 2. Work-stealing: split the active segment with the largest remaining tail in half.
            best = None
            best_rem = 0
            for seg in segments:
                if seg.status != "active":
                    continue
                rem = seg.remaining()
                if rem >= (min_split * 2) and rem > best_rem:
                    best = seg
                    best_rem = rem
            if best is None:
                return None, 0
            mid = best.pos + (best_rem // 2)
            stolen_end = best.end
            best.end = mid - 1
            new_seg = _DynamicSegment(next_seg_id, mid, stolen_end)
            next_seg_id += 1
            new_seg.status = "active"
            new_seg.worker_gen = 1
            new_seg.started_at = now
            new_seg.samples.append((now, new_seg.pos))
            segments.append(new_seg)
            return new_seg, new_seg.worker_gen

    def worker(file_handle):
        nonlocal completed_bytes, fast_bps, total_replacements
        while not is_aborted():
            seg, gen = claim_next_segment()
            if seg is None:
                return
            with lock:
                req_start = seg.pos
                req_end = seg.end
            if req_start > req_end:
                with lock:
                    if seg.worker_gen == gen and seg.pos > seg.end:
                        seg.status = "done"
                continue

            req_headers = dict(headers or {})
            req_headers["Range"] = f"bytes={req_start}-{req_end}"
            req_headers.setdefault("Connection", "close")
            replace_socket = False

            try:
                with request_get(
                    url,
                    headers=req_headers,
                    stream=True,
                    allow_redirects=True,
                    timeout=(connect_timeout, read_timeout),
                ) as response:
                    if response.status_code == 429:
                        retry_after = _retry_after_seconds(response.headers)
                        record_error(DirectRangeRateLimited(retry_after), rate_limited=True)
                        return
                    if response.status_code != 206:
                        raise DirectRangeError(
                            f"Server rejected byte range {req_start}-{req_end} "
                            f"(HTTP {response.status_code})"
                        )
                    if not _validate_exact_content_range(
                        response.headers.get("Content-Range", ""),
                        req_start,
                        req_end,
                        total_size,
                    ):
                        raise DirectRangeError(
                            f"Invalid Content-Range for {req_start}-{req_end}"
                        )

                    for chunk in response.iter_content(chunk_size=chunk_size):
                        if is_aborted():
                            return
                        if not chunk:
                            continue
                        now = time.monotonic()
                        with lock:
                            if seg.worker_gen != gen or seg.status != "active":
                                break
                            rem = seg.remaining()
                            if rem <= 0:
                                seg.status = "done"
                                break
                            to_write = chunk[:rem] if len(chunk) > rem else chunk
                            write_pos = seg.pos
                            file_handle.seek(write_pos)
                            file_handle.write(to_write)
                            seg.pos += len(to_write)
                            completed_bytes += len(to_write)
                            seg.errors = 0
                            seg.record_sample(now)
                            seg_bps = seg.recent_bps(now)
                            if seg_bps > fast_bps and (now - seg.started_at) >= 0.5:
                                fast_bps = seg_bps
                            rem_after = seg.remaining()
                            if rem_after <= 0:
                                seg.status = "done"
                                break
                            # Replace a persistently slow socket only when another socket proved faster.
                            if (
                                (now - seg.started_at) >= slow_grace_seconds
                                and rem_after >= min_split
                                and fast_bps >= slow_min_fast_bps
                                and seg_bps < max(128 * 1024, fast_bps * slow_ratio)
                                and seg.replacements < max_replacements_per_segment
                                and total_replacements < max_total_replacements
                            ):
                                seg.replacements += 1
                                total_replacements += 1
                                seg.status = "pending"
                                seg.worker_gen += 1
                                replace_socket = True
                                break
                        emit_progress(force=False)

                if replace_socket:
                    emit_progress(force=False)
                    continue

                with lock:
                    short_read_error = None
                    if seg.worker_gen == gen and seg.status == "active":
                        if seg.pos > seg.end:
                            seg.status = "done"
                            should_sleep = False
                            emit_now = True
                        else:
                            seg.errors += 1
                            if seg.errors >= max_attempts:
                                seg.status = "failed"
                                short_read_error = DirectRangeError(
                                    f"Incomplete byte range at {seg.pos}-{seg.end}"
                                )
                                should_sleep = False
                                emit_now = False
                            else:
                                seg.status = "pending"
                                seg.worker_gen += 1
                                should_sleep = True
                                emit_now = True
                    else:
                        should_sleep = False
                        emit_now = False
                if short_read_error is not None:
                    record_error(short_read_error)
                    return
                if emit_now:
                    emit_progress(force=False)
                if should_sleep and not is_aborted():
                    retry_sleep(0.5)
            except DirectRangeCancelled:
                return
            except DirectRangeRateLimited as rl_err:
                record_error(rl_err, rate_limited=True)
                return
            except (req_exception, OSError, DirectRangeError) as err:
                if is_user_cancelled():
                    return
                with lock:
                    if seg.worker_gen != gen or seg.status != "active":
                        continue
                    if seg.pos > seg.end:
                        seg.status = "done"
                        continue
                    seg.errors += 1
                    if seg.errors >= max_attempts:
                        seg.status = "failed"
                        record_error(
                            err if isinstance(err, DirectRangeError) else DirectRangeError(
                                f"Byte range {seg.pos}-{seg.end} failed: {err}"
                            )
                        )
                        return
                    seg.status = "pending"
                    seg.worker_gen += 1
                    delay = min(2.0, 0.5 * (2 ** (seg.errors - 1)))
                retry_sleep(delay)

    parent_dir = os.path.dirname(os.path.abspath(destination)) or "."
    os.makedirs(parent_dir, exist_ok=True)
    try:
        with open(staging_path, "w+b") as file_handle:
            file_handle.truncate(total_size)
            threads = [
                threading.Thread(target=worker, args=(file_handle,), daemon=True)
                for _ in range(worker_count)
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            file_handle.flush()

        if is_user_cancelled():
            raise DirectRangeCancelled("Download cancelled by user")
        if first_rate_limit is not None:
            raise first_rate_limit
        if first_error is not None:
            raise first_error

        with lock:
            incomplete = [s for s in segments if s.pos <= s.end]
            done_total = completed_bytes
        if incomplete or done_total != total_size:
            raise DirectRangeError(
                f"Incomplete dynamic transfer ({done_total}/{total_size} bytes)"
            )
        if os.path.getsize(staging_path) != total_size:
            raise DirectRangeError("Downloaded file size does not match server")

        emit_progress(force=True)
        os.replace(staging_path, destination)
        return RangeDownloadResult(
            path=destination,
            size_bytes=total_size,
            elapsed_seconds=max(time.monotonic() - started_at, 0.001),
            connections=worker_count,
        )
    finally:
        if os.path.exists(staging_path):
            try:
                os.remove(staging_path)
            except OSError:
                pass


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
    status_callback=None,
):
    """Download a file using dynamic parallel byte-ranges (8->4->2->1) with single-stream fallback."""
    from download_runtime.direct_ranges import (
        DirectRangeCancelled,
        DirectRangeError,
        DirectRangeRateLimited,
        download_file_single_stream,
        probe_direct_download_metadata,
    )

    if cancel_check and cancel_check():
        raise DirectRangeCancelled("Download cancelled by user")

    probe = probe_fn or probe_direct_download_metadata
    use_default_range = range_downloader is None
    range_dl = range_downloader or download_file_dynamic_ranges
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
                if use_default_range:
                    range_dl(
                        target_url,
                        dest,
                        total_size,
                        connections=workers,
                        min_split_size=min(min_range, 512 * 1024),
                        cancel_check=cancel_check,
                        progress_callback=report_progress,
                        status_callback=status_callback,
                        max_attempts=2,
                    )
                else:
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

    single_start = time.monotonic()

    def report_single_progress(downloaded, total, elapsed=None):
        report_progress(downloaded, total, elapsed)
        if status_callback and total > 0:
            dt = max(float(elapsed or (time.monotonic() - single_start)), 0.001)
            speed_bps = downloaded / dt
            eta_seconds = (
                max(0, int((total - downloaded) / speed_bps))
                if speed_bps > 1.0 and downloaded < total
                else None
            )
            try:
                status_callback({
                    "percentage": min(100.0, max(0.0, (downloaded / total) * 100.0)),
                    "downloaded_bytes": downloaded,
                    "total_bytes": total,
                    "speed_bps": speed_bps,
                    "active_connections": 1,
                    "eta_seconds": eta_seconds,
                })
            except Exception:
                pass

    single_dl(
        url,
        dest,
        expected_size=total_size,
        cancel_check=cancel_check,
        progress_callback=report_single_progress,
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
