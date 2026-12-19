"""Bounded, cancellable direct HTTP byte-range and stream downloading."""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import Any, Callable, Mapping
from urllib.parse import unquote, urlparse

try:
    import requests
    RequestException = requests.RequestException
    _default_head = requests.head
    _default_get = requests.get
except ImportError:
    requests = None

    class RequestException(OSError):
        """Fallback request exception when requests is not installed."""

    _default_head = None
    _default_get = None


class DirectRangeError(RuntimeError):
    """A direct byte-range transfer could not be completed safely."""


class DirectRangeCancelled(DirectRangeError):
    """The user cancelled the active direct transfer."""


class DirectRangeRateLimited(DirectRangeError):
    """The server rejected the transfer because too many requests were sent."""

    def __init__(self, retry_after_seconds: int = 0):
        self.retry_after_seconds = max(0, int(retry_after_seconds or 0))
        super().__init__(
            f"Server rate limited the byte-range transfer; retry after "
            f"{self.retry_after_seconds}s"
        )


@dataclass(frozen=True)
class RangeDownloadResult:
    path: str
    size_bytes: int
    elapsed_seconds: float
    connections: int


class _ByteRateLimiter:
    """Thread-safe pacing limiter for bounded byte-per-second transfers."""

    def __init__(self, max_bytes_per_sec: int):
        self.rate = max(0, int(max_bytes_per_sec or 0))
        self._lock = threading.Lock()
        self._next_free_time = 0.0

    def throttle(
        self,
        byte_count: int,
        cancel_check: Callable[[], bool] | None = None,
        pause_check: Callable[[], bool] | None = None,
    ) -> None:
        if self.rate <= 0 or byte_count <= 0:
            return
        duration = float(byte_count) / float(self.rate)
        with self._lock:
            now = time.monotonic()
            if self._next_free_time < now:
                self._next_free_time = now
            target_time = self._next_free_time
            self._next_free_time += duration
        while True:
            if cancel_check and cancel_check():
                return
            if pause_check and pause_check():
                return
            remaining = target_time - time.monotonic()
            if remaining <= 0:
                return
            time.sleep(min(0.05, remaining))


def _retry_after_seconds(headers: Mapping[str, str], now: float | None = None) -> int:
    value = str(headers.get("Retry-After", "") or "").strip()
    if value.isdigit():
        return max(0, int(value))
    if not value:
        return 0
    try:
        retry_at = parsedate_to_datetime(value)
        current = time.time() if now is None else float(now)
        return max(0, int(retry_at.timestamp() - current))
    except (TypeError, ValueError, OverflowError):
        return 0


def _extract_filename_from_headers(headers: Mapping[str, str], url: str) -> str:
    disposition = str(headers.get("Content-Disposition", "") or headers.get("content-disposition", "") or "")
    if disposition:
        utf8_match = re.search(r"filename\*\s*=\s*UTF-8''([^;\r\n]+)", disposition, re.IGNORECASE)
        if utf8_match:
            candidate = unquote(utf8_match.group(1).strip().strip("\"'"))
            if candidate:
                return os.path.basename(candidate)
        std_match = re.search(r'filename\s*=\s*(?:"([^"]+)"|\'([^\']+)\'|([^;\r\n]+))', disposition, re.IGNORECASE)
        if std_match:
            raw_name = (std_match.group(1) or std_match.group(2) or std_match.group(3) or "").strip()
            candidate = unquote(raw_name)
            if candidate:
                return os.path.basename(candidate)
    try:
        parsed_path = urlparse(str(url or "")).path
        basename = os.path.basename(unquote(parsed_path))
        if basename and basename not in {"/", "."}:
            return basename
    except Exception:
        pass
    return "download.bin"


def probe_direct_download_metadata(
    url: str,
    headers: Mapping[str, str] | None = None,
    request_head: Callable | None = _default_head,
    request_get: Callable | None = _default_get,
) -> dict[str, Any]:
    """Probe file size, byte-range support, MIME type, and suggested filename."""

    if request_head is None and requests is not None:
        request_head = requests.head
    if request_get is None and requests is not None:
        request_get = requests.get

    request_headers = dict(headers or {})
    size_bytes = 0
    supports_ranges = False
    content_type = ""
    final_url = str(url or "")
    filename = _extract_filename_from_headers({}, final_url)

    if request_head is not None:
        try:
            response = request_head(
                url,
                headers=request_headers,
                allow_redirects=True,
                timeout=(8, 20),
            )
            try:
                if getattr(response, "url", None):
                    final_url = str(response.url)
                if response.status_code < 400:
                    content_length = int(response.headers.get("content-length") or 0)
                    if content_length > 0:
                        size_bytes = content_length
                    accepts_ranges = (
                        "bytes" in str(response.headers.get("accept-ranges", "")).lower()
                    )
                    if content_length > 0 and accepts_ranges:
                        supports_ranges = True
                    content_type = str(response.headers.get("content-type", "") or "").split(";", 1)[0].strip()
                    filename = _extract_filename_from_headers(response.headers, final_url)
            finally:
                response.close()
        except (RequestException, TypeError, ValueError):
            pass

    if request_get is not None and (not supports_ranges or size_bytes <= 0):
        range_headers = dict(request_headers)
        range_headers["Range"] = "bytes=0-0"
        try:
            response = request_get(
                url,
                headers=range_headers,
                stream=True,
                allow_redirects=True,
                timeout=(8, 20),
            )
            try:
                if getattr(response, "url", None):
                    final_url = str(response.url)
                content_range = str(response.headers.get("content-range", ""))
                match = re.fullmatch(r"bytes\s+0-0/(\d+)", content_range, re.IGNORECASE)
                if response.status_code == 206 and match:
                    size_bytes = int(match.group(1))
                    supports_ranges = size_bytes > 0
                elif response.status_code < 400 and size_bytes <= 0:
                    content_length = int(response.headers.get("content-length") or 0)
                    if content_length > 0:
                        size_bytes = content_length
                if not content_type:
                    content_type = str(response.headers.get("content-type", "") or "").split(";", 1)[0].strip()
                extracted = _extract_filename_from_headers(response.headers, final_url)
                if extracted and (filename == "download.bin" or response.headers.get("content-disposition")):
                    filename = extracted
            finally:
                response.close()
        except (RequestException, TypeError, ValueError):
            pass

    return {
        "url": url,
        "final_url": final_url,
        "filename": filename,
        "size_bytes": max(0, int(size_bytes)),
        "supports_ranges": bool(supports_ranges and size_bytes > 0),
        "content_type": content_type,
    }


def probe_direct_file_ranges(
    url: str,
    headers: Mapping[str, str] | None = None,
    request_head: Callable | None = _default_head,
    request_get: Callable | None = _default_get,
) -> int:
    """Return the remote size only when byte ranges are demonstrably supported."""

    if request_head is None and requests is not None:
        request_head = requests.head
    if request_get is None and requests is not None:
        request_get = requests.get
    request_headers = dict(headers or {})
    try:
        response = request_head(
            url,
            headers=request_headers,
            allow_redirects=True,
            timeout=(10, 30),
        )
        try:
            content_length = int(response.headers.get("content-length") or 0)
            accepts_ranges = (
                "bytes" in str(response.headers.get("accept-ranges", "")).lower()
            )
            if response.status_code < 400 and content_length and accepts_ranges:
                return content_length
        finally:
            response.close()
    except (RequestException, TypeError, ValueError):
        pass

    range_headers = dict(request_headers)
    range_headers["Range"] = "bytes=0-0"
    try:
        response = request_get(
            url,
            headers=range_headers,
            stream=True,
            allow_redirects=True,
            timeout=(10, 30),
        )
        try:
            content_range = str(response.headers.get("content-range", ""))
            match = re.fullmatch(r"bytes\s+0-0/(\d+)", content_range, re.IGNORECASE)
            return int(match.group(1)) if response.status_code == 206 and match else 0
        finally:
            response.close()
    except (RequestException, TypeError, ValueError):
        return 0


def _validate_content_range(
    header_value: str,
    start: int,
    end: int,
    total_size: int,
) -> bool:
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


def download_file_with_ranges(
    url: str,
    destination: str,
    total_size: int,
    headers: Mapping[str, str] | None = None,
    connections: int = 8,
    minimum_range_size: int = 8 * 1024 * 1024,
    cancel_check: Callable[[], bool] | None = None,
    progress_callback: Callable[[int, int, float], None] | None = None,
    request_get: Callable | None = _default_get,
    retry_sleep: Callable[[float], None] = time.sleep,
    max_attempts: int = 3,
    pause_check: Callable[[], bool] | None = None,
    connection_callback: Callable[[list[dict[str, Any]]], None] | None = None,
    max_speed_bytes_per_sec: int = 0,
) -> RangeDownloadResult:
    """Download and atomically merge verified ranges with bounded retries."""

    if request_get is None and requests is not None:
        request_get = requests.get

    total_size = int(total_size)
    if total_size <= 0:
        raise ValueError("total_size must be positive")
    max_attempts = max(1, min(int(max_attempts), 5))
    minimum_range_size = max(64 * 1024, int(minimum_range_size))
    requested_connections = max(1, min(int(connections), 16))
    worker_count = min(
        requested_connections,
        max(1, (total_size + minimum_range_size - 1) // minimum_range_size),
    )
    part_size = (total_size + worker_count - 1) // worker_count
    ranges = [
        (
            index,
            index * part_size,
            min(total_size - 1, ((index + 1) * part_size) - 1),
        )
        for index in range(worker_count)
    ]
    started_at = time.monotonic()
    downloaded_bytes = 0
    progress_lock = threading.Lock()
    rate_limiter = _ByteRateLimiter(max_speed_bytes_per_sec)
    read_chunk_size = (
        min(512 * 1024, max(16 * 1024, int(max_speed_bytes_per_sec) // 8))
        if int(max_speed_bytes_per_sec or 0) > 0
        else 512 * 1024
    )
    temp_directory = tempfile.mkdtemp(prefix="video_downloader_ranges_")
    staging_path = f"{destination}.part"

    connection_states: list[dict[str, Any]] = [
        {
            "id": index + 1,
            "start": start,
            "end": end,
            "downloaded_bytes": 0,
            "total_bytes": max(1, end - start + 1),
            "percent": 0.0,
            "status": "pending",
        }
        for index, start, end in ranges
    ]

    def emit_connection_states() -> None:
        if not connection_callback:
            return
        with progress_lock:
            snapshot = [dict(item) for item in connection_states]
        try:
            connection_callback(snapshot)
        except Exception:
            pass

    def update_connection_state(index: int, part_downloaded: int, status: str) -> None:
        with progress_lock:
            state = connection_states[index]
            total_part = state["total_bytes"]
            clamped = max(0, min(int(part_downloaded), total_part))
            state["downloaded_bytes"] = clamped
            state["percent"] = round((clamped * 100.0) / max(1, total_part), 1)
            state["status"] = status
            snapshot = [dict(item) for item in connection_states]
        if connection_callback:
            try:
                connection_callback(snapshot)
            except Exception:
                pass

    rate_limit_abort = threading.Event()

    def is_cancelled() -> bool:
        return bool((cancel_check and cancel_check()) or rate_limit_abort.is_set())

    def is_user_cancelled() -> bool:
        return bool(cancel_check and cancel_check())

    def wait_if_paused(index: int, part_downloaded: int) -> None:
        was_paused = False
        while pause_check and pause_check() and not is_cancelled():
            if not was_paused:
                was_paused = True
                update_connection_state(index, part_downloaded, "paused")
            time.sleep(0.1)
        if was_paused and not is_cancelled():
            update_connection_state(index, part_downloaded, "downloading")

    emit_connection_states()

    def download_range(index: int, start: int, end: int) -> str:
        nonlocal downloaded_bytes
        part_path = os.path.join(temp_directory, f"part-{index:03d}")
        expected_size = end - start + 1
        part_downloaded = 0
        for attempt in range(max_attempts):
            if attempt > 0 and part_downloaded > 0:
                with progress_lock:
                    downloaded_bytes = max(0, downloaded_bytes - part_downloaded)
                part_downloaded = 0
            update_connection_state(index, 0, "retrying" if attempt > 0 else "connecting")
            wait_if_paused(index, part_downloaded)
            if is_cancelled():
                update_connection_state(index, part_downloaded, "cancelled")
                raise DirectRangeCancelled("Download cancelled by user")
            request_headers = dict(headers or {})
            request_headers["Range"] = f"bytes={start}-{end}"
            try:
                with request_get(
                    url,
                    headers=request_headers,
                    stream=True,
                    allow_redirects=True,
                    timeout=(15, 60),
                ) as response:
                    if response.status_code == 429:
                        retry_after = _retry_after_seconds(response.headers)
                        if attempt + 1 >= max_attempts:
                            rate_limit_abort.set()
                            raise DirectRangeRateLimited(retry_after)
                        update_connection_state(index, part_downloaded, "retrying")
                        retry_sleep(max(retry_after, 2 ** attempt))
                        continue
                    if response.status_code != 206:
                        raise DirectRangeError(
                            f"Server rejected byte range {start}-{end} "
                            f"(HTTP {response.status_code})"
                        )
                    if not _validate_content_range(
                        response.headers.get("Content-Range", ""),
                        start,
                        end,
                        total_size,
                    ):
                        raise DirectRangeError(
                            f"Server returned an invalid Content-Range for {start}-{end}"
                        )
                    update_connection_state(index, part_downloaded, "downloading")
                    with open(part_path, "wb") as target:
                        for chunk in response.iter_content(chunk_size=read_chunk_size):
                            wait_if_paused(index, part_downloaded)
                            if is_cancelled():
                                update_connection_state(index, part_downloaded, "cancelled")
                                raise DirectRangeCancelled("Download cancelled by user")
                            if not chunk:
                                continue
                            rate_limiter.throttle(len(chunk), cancel_check=is_cancelled, pause_check=pause_check)
                            wait_if_paused(index, part_downloaded)
                            if is_cancelled():
                                update_connection_state(index, part_downloaded, "cancelled")
                                raise DirectRangeCancelled("Download cancelled by user")
                            target.write(chunk)
                            part_downloaded += len(chunk)
                            with progress_lock:
                                downloaded_bytes += len(chunk)
                                current_bytes = downloaded_bytes
                            update_connection_state(index, part_downloaded, "downloading")
                            if progress_callback:
                                progress_callback(
                                    current_bytes,
                                    total_size,
                                    max(time.monotonic() - started_at, 0.001),
                                )
                if os.path.getsize(part_path) != expected_size:
                    raise DirectRangeError(
                        f"Incomplete byte range {start}-{end}"
                    )
                update_connection_state(index, expected_size, "completed")
                return part_path
            except DirectRangeRateLimited:
                raise
            except DirectRangeCancelled:
                raise
            except (RequestException, OSError) as error:
                if attempt + 1 >= max_attempts:
                    update_connection_state(index, part_downloaded, "error")
                    raise DirectRangeError(
                        f"Byte range {start}-{end} failed after {max_attempts} attempts"
                    ) from error
                update_connection_state(index, part_downloaded, "retrying")
                retry_sleep(2 ** attempt)
        raise DirectRangeError(f"Byte range {start}-{end} did not complete")

    try:
        part_paths: dict[int, str] = {}
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            futures = {
                executor.submit(download_range, index, start, end): index
                for index, start, end in ranges
            }
            first_rate_limit: DirectRangeRateLimited | None = None
            first_error: Exception | None = None
            for future in as_completed(futures):
                try:
                    part_paths[futures[future]] = future.result()
                except DirectRangeRateLimited as rl_err:
                    rate_limit_abort.set()
                    if first_rate_limit is None:
                        first_rate_limit = rl_err
                except DirectRangeCancelled as cancel_err:
                    if is_user_cancelled() and first_error is None:
                        first_error = cancel_err
                except Exception as err:
                    if first_error is None:
                        first_error = err
            if is_user_cancelled():
                raise DirectRangeCancelled("Download cancelled by user")
            if first_rate_limit is not None:
                raise first_rate_limit
            if first_error is not None:
                raise first_error
        if is_user_cancelled():
            raise DirectRangeCancelled("Download cancelled by user")
        with open(staging_path, "wb") as target:
            for index in range(worker_count):
                with open(part_paths[index], "rb") as source:
                    shutil.copyfileobj(source, target, length=1024 * 1024)
        if os.path.getsize(staging_path) != total_size:
            raise DirectRangeError("Merged direct file size does not match the server")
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
        shutil.rmtree(temp_directory, ignore_errors=True)


def download_file_single_stream(
    url: str,
    destination: str,
    expected_size: int = 0,
    headers: Mapping[str, str] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    pause_check: Callable[[], bool] | None = None,
    progress_callback: Callable[[int, int, float], None] | None = None,
    connection_callback: Callable[[list[dict[str, Any]]], None] | None = None,
    request_get: Callable | None = _default_get,
    max_speed_bytes_per_sec: int = 0,
    max_attempts: int = 4,
    retry_sleep: Callable[[float], None] = time.sleep,
) -> RangeDownloadResult:
    """Download a direct HTTP file over a single stream with pause/cancel and telemetry."""

    if request_get is None and requests is not None:
        request_get = requests.get

    started_at = time.monotonic()
    downloaded_bytes = 0
    total_size = max(0, int(expected_size or 0))
    staging_path = f"{destination}.part"
    rate_limiter = _ByteRateLimiter(max_speed_bytes_per_sec)
    read_chunk_size = (
        min(512 * 1024, max(16 * 1024, int(max_speed_bytes_per_sec) // 8))
        if int(max_speed_bytes_per_sec or 0) > 0
        else 512 * 1024
    )

    def is_cancelled() -> bool:
        return bool(cancel_check and cancel_check())

    def emit_state(status: str) -> None:
        if not connection_callback:
            return
        pct = round((downloaded_bytes * 100.0) / total_size, 1) if total_size > 0 else (100.0 if status == "completed" else 0.0)
        try:
            connection_callback([
                {
                    "id": 1,
                    "start": 0,
                    "end": max(0, total_size - 1),
                    "downloaded_bytes": downloaded_bytes,
                    "total_bytes": total_size,
                    "percent": min(100.0, max(0.0, pct)),
                    "status": status,
                }
            ])
        except Exception:
            pass

    def wait_if_paused() -> None:
        was_paused = False
        while pause_check and pause_check() and not is_cancelled():
            if not was_paused:
                was_paused = True
                emit_state("paused")
            time.sleep(0.1)
        if was_paused and not is_cancelled():
            emit_state("downloading")

    def sleep_with_cancel(seconds: float) -> None:
        end_at = time.monotonic() + max(0.0, float(seconds or 0.0))
        while time.monotonic() < end_at:
            if is_cancelled():
                emit_state("cancelled")
                raise DirectRangeCancelled("Download cancelled by user")
            remaining = end_at - time.monotonic()
            retry_sleep(min(0.25, remaining))

    emit_state("connecting")
    try:
        for attempt in range(max(1, int(max_attempts or 1))):
            if is_cancelled():
                emit_state("cancelled")
                raise DirectRangeCancelled("Download cancelled by user")
            request_headers = dict(headers or {})
            resume_offset = downloaded_bytes if (downloaded_bytes > 0 and os.path.isfile(staging_path)) else 0
            if resume_offset > 0:
                request_headers["Range"] = f"bytes={resume_offset}-"
            try:
                with request_get(
                    url,
                    headers=request_headers,
                    stream=True,
                    allow_redirects=True,
                    timeout=(15, 60),
                ) as response:
                    if response.status_code in (429, 503):
                        retry_after = _retry_after_seconds(response.headers)
                        if attempt + 1 >= max_attempts:
                            emit_state("error")
                            if response.status_code == 429:
                                raise DirectRangeRateLimited(retry_after)
                            raise DirectRangeError(f"Server returned HTTP {response.status_code}")
                        emit_state("retrying")
                        sleep_with_cancel(max(retry_after, 2 ** attempt))
                        continue
                    if response.status_code >= 400:
                        raise DirectRangeError(f"Server returned HTTP {response.status_code}")
                    appending = bool(resume_offset > 0 and response.status_code == 206)
                    if not appending:
                        downloaded_bytes = 0
                    if total_size <= 0:
                        try:
                            cl = max(0, int(response.headers.get("content-length") or 0))
                            total_size = (resume_offset + cl) if appending else cl
                        except (TypeError, ValueError):
                            total_size = 0
                    emit_state("downloading")
                    file_mode = "ab" if appending else "wb"
                    with open(staging_path, file_mode) as target:
                        for chunk in response.iter_content(chunk_size=read_chunk_size):
                            wait_if_paused()
                            if is_cancelled():
                                emit_state("cancelled")
                                raise DirectRangeCancelled("Download cancelled by user")
                            if not chunk:
                                continue
                            rate_limiter.throttle(len(chunk), cancel_check=is_cancelled, pause_check=pause_check)
                            wait_if_paused()
                            if is_cancelled():
                                emit_state("cancelled")
                                raise DirectRangeCancelled("Download cancelled by user")
                            target.write(chunk)
                            downloaded_bytes += len(chunk)
                            emit_state("downloading")
                            if progress_callback:
                                progress_callback(
                                    downloaded_bytes,
                                    total_size,
                                    max(time.monotonic() - started_at, 0.001),
                                )
                final_size = os.path.getsize(staging_path) if os.path.isfile(staging_path) else 0
                if total_size > 0 and final_size < total_size:
                    if attempt + 1 < max_attempts:
                        downloaded_bytes = final_size
                        emit_state("retrying")
                        sleep_with_cancel(2 ** attempt)
                        continue
                    raise DirectRangeError("Incomplete direct file transfer")
                if total_size > 0 and final_size != total_size:
                    raise DirectRangeError("Incomplete direct file transfer")
                break
            except (DirectRangeCancelled, DirectRangeRateLimited):
                raise
            except (RequestException, OSError) as error:
                if attempt + 1 >= max_attempts:
                    emit_state("error")
                    raise DirectRangeError(f"Direct stream transfer failed: {error}") from error
                downloaded_bytes = os.path.getsize(staging_path) if os.path.isfile(staging_path) else 0
                emit_state("retrying")
                sleep_with_cancel(2 ** attempt)
        final_size = os.path.getsize(staging_path)
        os.replace(staging_path, destination)
        total_size = final_size
        emit_state("completed")
        return RangeDownloadResult(
            path=destination,
            size_bytes=final_size,
            elapsed_seconds=max(time.monotonic() - started_at, 0.001),
            connections=1,
        )
    except DirectRangeCancelled:
        raise
    except (RequestException, OSError) as error:
        emit_state("error")
        raise DirectRangeError(f"Direct stream transfer failed: {error}") from error
    finally:
        if os.path.exists(staging_path):
            try:
                os.remove(staging_path)
            except OSError:
                pass
