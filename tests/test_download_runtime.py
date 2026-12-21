import os
import tempfile
import unittest
from unittest.mock import MagicMock

from download_runtime import (
    DirectRangeCancelled,
    DirectRangeRateLimited,
    FragmentRetryTracker,
    RECOVERY_DEMUX_ERROR,
    RECOVERY_RATE_LIMIT,
    RECOVERY_SKIPPED_SEGMENT,
    RecoveryMediaExpectation,
    RecoveryOutputTracker,
    build_ytdlp_aria2_args,
    classify_recovery_output,
    download_file_with_ranges,
    extract_recovery_media_expectation,
    extract_transfer_identity,
    find_aria2_member,
    is_recovery_rate_limit_output,
    lock_probe_state,
    probe_direct_file_ranges,
    reset_probe_state_for_transfer,
    select_windows_release_asset,
    should_use_aria2_for_url,
    validate_completed_media_probe_data,
    validate_native_media_probe_data,
    validate_recovery_decode_output,
    validate_recovery_probe_data,
    with_fragment_duration_tolerance,
)


class FakeResponse:
    def __init__(self, status_code=200, headers=None, body=b""):
        self.status_code = status_code
        self.headers = headers or {}
        self._body = body

    def iter_content(self, chunk_size=1024):
        for offset in range(0, len(self._body), chunk_size):
            yield self._body[offset:offset + chunk_size]

    def close(self):
        return None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False


class DownloadRuntimeTests(unittest.TestCase):
    def test_aria2_helpers_and_url_routing(self):
        args = build_ytdlp_aria2_args("C:/tools/aria2c.exe", connections=12)
        self.assertIn("--downloader", args)
        self.assertIn("dash,m3u8:native", args)
        self.assertTrue(any("-x 12 -s 12" in item for item in args))
        self.assertFalse(should_use_aria2_for_url("https://www.youtube.com/watch?v=123"))
        self.assertTrue(should_use_aria2_for_url("https://cdn.example.com/video.mp4"))
        self.assertEqual(
            find_aria2_member(["aria2-1.37/README", "aria2-1.37/aria2c.exe"]),
            "aria2-1.37/aria2c.exe",
        )
        self.assertIsNone(find_aria2_member(["../aria2c.exe"]))
        asset = select_windows_release_asset({
            "assets": [
                {"name": "aria2-win-64bit-build1.zip", "browser_download_url": "https://github.com/aria2/aria2/releases/1.zip"},
            ]
        })
        self.assertIsNotNone(asset)

    def test_tuning_transfer_identity_and_probe_locking(self):
        identity = extract_transfer_identity('[download] Destination: "C:/out/video.f137.mp4"')
        self.assertEqual(identity, "video.f137.mp4")
        probe_state = {"transfer_identity": "video.f137.mp4", "stable_rate_mib": 16}
        self.assertFalse(reset_probe_state_for_transfer(probe_state, "video.f137.mp4"))
        self.assertTrue(reset_probe_state_for_transfer(probe_state, "audio.f140.m4a"))
        self.assertEqual(probe_state["stable_rate_mib"], 0)
        lock_probe_state(probe_state, stable_connections=8, stable_total_rate_mib=24)
        self.assertEqual(probe_state["tuning_phase"], "locked")
        self.assertEqual(probe_state["stable_connections"], 8)
        self.assertEqual(probe_state["stable_rate_mib"], 24)

    def test_recovery_classifiers_and_trackers(self):
        self.assertTrue(is_recovery_rate_limit_output("HTTP Error 429: Too Many Requests"))
        self.assertEqual(
            classify_recovery_output("Segment 14 failed too many times, skipping"),
            RECOVERY_SKIPPED_SEGMENT,
        )
        self.assertEqual(
            classify_recovery_output("Error during demuxing: Input/output error"),
            RECOVERY_DEMUX_ERROR,
        )
        self.assertEqual(
            classify_recovery_output("Server returned 429 Too Many Requests"),
            RECOVERY_RATE_LIMIT,
        )

        retry_tracker = FragmentRetryTracker()
        self.assertEqual(retry_tracker.current_attempt(5), 0)
        self.assertEqual(retry_tracker.record_retry(5), 1)
        self.assertEqual(retry_tracker.current_attempt(5), 1)

        output_tracker = RecoveryOutputTracker()
        event = output_tracker.observe("HTTP error 429 Retry-After: 25")
        self.assertTrue(event.rate_limited)
        self.assertEqual(output_tracker.retry_after_seconds, 25)

    def test_recovery_validation_and_expectations(self):
        source_data = {
            "format": {"duration": "10.0"},
            "streams": [
                {
                    "index": 0,
                    "codec_type": "video",
                    "codec_name": "h264",
                    "width": 1920,
                    "height": 1080,
                    "avg_frame_rate": "25/1",
                    "duration": "10.0",
                },
                {
                    "index": 1,
                    "codec_type": "audio",
                    "codec_name": "aac",
                    "sample_rate": "48000",
                    "channels": 2,
                    "duration": "10.0",
                },
            ],
        }
        expectation = extract_recovery_media_expectation(source_data)
        self.assertIsNotNone(expectation)
        tolerated = with_fragment_duration_tolerance(expectation, total_fragments=5)
        self.assertEqual(tolerated.duration_tolerance_seconds, 2.0)

        valid_probe = {
            "format": {"size": "1024", "duration": "10.0"},
            "streams": [
                {
                    "codec_type": "video",
                    "codec_name": "h264",
                    "avg_frame_rate": "25/1",
                    "duration": "10.0",
                    "nb_read_packets": "250",
                },
                {
                    "codec_type": "audio",
                    "codec_name": "aac",
                    "sample_rate": "48000",
                    "duration": "10.0",
                    "nb_read_packets": "469",
                },
            ],
        }
        self.assertTrue(validate_native_media_probe_data(valid_probe, 1024)[0])
        self.assertTrue(validate_completed_media_probe_data(valid_probe, 1024)[0])
        self.assertTrue(validate_recovery_probe_data(valid_probe, expectation)[0])

        progress_text = (
            "frame=250\n"
            "dup_frames=0\n"
            "drop_frames=0\n"
            "out_time_us=10000000\n"
            "progress=end\n"
        )
        diagnostic_text = "Number of samples: 480000\n"
        self.assertTrue(
            validate_recovery_decode_output(progress_text, diagnostic_text, expectation)[0]
        )

    def test_direct_range_probing_and_downloading(self):
        payload = b"0123456789ABCDEF" * (128 * 1024)
        total_size = len(payload)

        def fake_head(url, headers=None, allow_redirects=True, timeout=None):
            return FakeResponse(
                200,
                headers={"content-length": str(total_size), "accept-ranges": "bytes"},
            )

        self.assertEqual(
            probe_direct_file_ranges("https://cdn.example/file.mp4", request_head=fake_head),
            total_size,
        )

        def fake_get(url, headers=None, stream=True, allow_redirects=True, timeout=None):
            range_header = headers.get("Range", "")
            start_str, end_str = range_header.replace("bytes=", "").split("-")
            start, end = int(start_str), int(end_str)
            chunk = payload[start:end + 1]
            return FakeResponse(
                206,
                headers={"Content-Range": f"bytes {start}-{end}/{total_size}"},
                body=chunk,
            )

        with tempfile.TemporaryDirectory() as tmp_dir:
            dest = os.path.join(tmp_dir, "output.mp4")
            result = download_file_with_ranges(
                "https://cdn.example/file.mp4",
                dest,
                total_size=total_size,
                connections=2,
                minimum_range_size=1024 * 1024,
                request_get=fake_get,
            )
            self.assertEqual(result.size_bytes, total_size)
            with open(dest, "rb") as handle:
                self.assertEqual(handle.read(), payload)

    def test_build_fragment_safety_args_remuxes_hls_to_mp4(self):
        from download_runtime.recovery import build_fragment_safety_args

        self.assertEqual(
            build_fragment_safety_args(True),
            (
                "--hls-use-mpegts",
                "--remux-video",
                "mp4",
                "--abort-on-unavailable-fragments",
            ),
        )
        self.assertEqual(
            build_fragment_safety_args(False),
            ("--abort-on-unavailable-fragments",),
        )

    def test_download_file_steps_down_parallel_connections_before_single_stream(self):
        from download_runtime import DirectRangeError
        from runtime_utils import download_file

        total_size = 24 * 1024 * 1024
        attempted_connections = []
        single_calls = []
        progress_values = []

        def fake_probe(_url):
            return {
                "final_url": "https://cdn.example/final/tool.exe",
                "size_bytes": total_size,
                "supports_ranges": True,
            }

        def fake_range_dl(url, dest, size, connections=8, minimum_range_size=0, cancel_check=None, progress_callback=None, max_attempts=2):
            self.assertEqual(url, "https://cdn.example/final/tool.exe")
            self.assertEqual(size, total_size)
            self.assertEqual(max_attempts, 2)
            attempted_connections.append(connections)
            if connections == 8:
                raise DirectRangeRateLimited(1)
            if connections == 4:
                if progress_callback:
                    progress_callback(total_size // 2, total_size, 0.5)
                    progress_callback(total_size, total_size, 1.0)
                with open(dest, "wb") as handle:
                    handle.write(b"MZok")
                return dest
            raise AssertionError(f"Unexpected connection count: {connections}")

        def fake_single_dl(*args, **kwargs):
            single_calls.append((args, kwargs))
            raise AssertionError("Single-stream fallback should not run when 4x succeeds")

        with tempfile.TemporaryDirectory() as tmp_dir:
            dest = os.path.join(tmp_dir, "yt-dlp.exe")
            result = download_file(
                "https://github.com/example/yt-dlp.exe",
                dest,
                progress_callback=progress_values.append,
                probe_fn=fake_probe,
                range_downloader=fake_range_dl,
                single_downloader=fake_single_dl,
            )
            self.assertEqual(result, dest)
            self.assertEqual(attempted_connections, [8, 4])
            self.assertEqual(single_calls, [])
            self.assertEqual(progress_values, [50.0, 100.0])

        # Fall through 8 -> 4 -> 2 -> 1 single-stream fallback when all range tiers fail.
        attempted_connections.clear()
        single_calls.clear()

        def always_fail_range(url, dest, size, connections=8, **kwargs):
            attempted_connections.append(connections)
            raise DirectRangeError(f"failed at {connections}")

        def fake_single_success(url, dest, expected_size=0, cancel_check=None, progress_callback=None):
            single_calls.append((url, expected_size))
            if progress_callback:
                progress_callback(expected_size, expected_size, 1.0)
            with open(dest, "wb") as handle:
                handle.write(b"MZfallback")
            return dest

        with tempfile.TemporaryDirectory() as tmp_dir:
            dest = os.path.join(tmp_dir, "yt-dlp.exe")
            download_file(
                "https://github.com/example/yt-dlp.exe",
                dest,
                probe_fn=fake_probe,
                range_downloader=always_fail_range,
                single_downloader=fake_single_success,
            )
            self.assertEqual(attempted_connections, [8, 4, 2])
            self.assertEqual(single_calls, [("https://github.com/example/yt-dlp.exe", total_size)])

    def test_download_file_skips_ranges_when_unsupported_or_small_and_honors_cancel(self):
        from runtime_utils import download_file

        range_calls = []
        single_calls = []

        def fake_range(*args, **kwargs):
            range_calls.append(kwargs.get("connections"))
            raise AssertionError("Range downloader should not run")

        def fake_single(url, dest, expected_size=0, cancel_check=None, progress_callback=None):
            single_calls.append((url, expected_size))
            with open(dest, "wb") as handle:
                handle.write(b"ok")
            return dest

        with tempfile.TemporaryDirectory() as tmp_dir:
            dest = os.path.join(tmp_dir, "tool.zip")
            download_file(
                "https://example.com/tool.zip",
                dest,
                probe_fn=lambda _u: {"final_url": "https://cdn.example/tool.zip", "size_bytes": 10 * 1024 * 1024, "supports_ranges": False},
                range_downloader=fake_range,
                single_downloader=fake_single,
            )
            download_file(
                "https://example.com/small.zip",
                dest,
                probe_fn=lambda _u: {"final_url": "https://cdn.example/small.zip", "size_bytes": 1024 * 1024, "supports_ranges": True},
                range_downloader=fake_range,
                single_downloader=fake_single,
            )
            self.assertEqual(range_calls, [])
            self.assertEqual(len(single_calls), 2)

        # Cancel inside range downloader must abort immediately without stepping down.
        cancel_attempts = []

        def cancelling_range(url, dest, size, connections=8, **kwargs):
            cancel_attempts.append(connections)
            raise DirectRangeCancelled("cancelled")

        with tempfile.TemporaryDirectory() as tmp_dir:
            dest = os.path.join(tmp_dir, "tool.exe")
            with self.assertRaises(DirectRangeCancelled):
                download_file(
                    "https://example.com/tool.exe",
                    dest,
                    probe_fn=lambda _u: {"final_url": "https://cdn.example/tool.exe", "size_bytes": 24 * 1024 * 1024, "supports_ranges": True},
                    range_downloader=cancelling_range,
                    single_downloader=fake_single,
                )
            self.assertEqual(cancel_attempts, [8])

        # Small multi-range file (5 MiB) steps down 3 -> 2 -> 1 without duplicate attempts.
        small_multi_attempts = []

        def record_range(url, dest, size, connections=8, **kwargs):
            small_multi_attempts.append(connections)
            raise DirectRangeRateLimited(0)

        with tempfile.TemporaryDirectory() as tmp_dir:
            dest = os.path.join(tmp_dir, "aria2.zip")
            download_file(
                "https://example.com/aria2.zip",
                dest,
                probe_fn=lambda _u: {"final_url": "https://cdn.example/aria2.zip", "size_bytes": 5 * 1024 * 1024, "supports_ranges": True},
                range_downloader=record_range,
                single_downloader=fake_single,
            )
            self.assertEqual(small_multi_attempts, [3, 2])

    def test_download_file_dynamic_ranges_work_stealing_and_integrity(self):
        import threading
        import time
        from runtime_utils import download_file_dynamic_ranges

        # Deterministic 4 MiB payload with position-dependent bytes to catch any offset/overlap bug.
        total_size = 4 * 1024 * 1024
        payload = bytes((i * 31 + 7) & 0xFF for i in range(total_size))
        lock = threading.Lock()
        req_count = 0
        slow_injected = False
        statuses = []

        class SlowAwareResponse(FakeResponse):
            def __init__(self, status_code, headers, body, delay_per_chunk=0.0):
                super().__init__(status_code, headers, body)
                self._delay = delay_per_chunk

            def iter_content(self, chunk_size=65536):
                for offset in range(0, len(self._body), chunk_size):
                    if self._delay > 0:
                        time.sleep(self._delay)
                    yield self._body[offset:offset + chunk_size]

        def fake_get(url, headers=None, stream=True, allow_redirects=True, timeout=None):
            nonlocal req_count, slow_injected
            with lock:
                req_count += 1
                make_slow = False
                if not slow_injected and headers.get("Range", "").startswith("bytes=0-"):
                    slow_injected = True
                    make_slow = True
            start_s, end_s = headers["Range"].replace("bytes=", "").split("-")
            start, end = int(start_s), int(end_s)
            return SlowAwareResponse(
                206,
                headers={"Content-Range": f"bytes {start}-{end}/{total_size}"},
                body=payload[start:end + 1],
                delay_per_chunk=0.03 if make_slow else 0.0,
            )

        with tempfile.TemporaryDirectory() as tmp_dir:
            dest = os.path.join(tmp_dir, "dynamic.bin")
            result = download_file_dynamic_ranges(
                "https://cdn.example/dynamic.bin",
                dest,
                total_size=total_size,
                connections=4,
                min_split_size=256 * 1024,
                request_get=fake_get,
                status_callback=statuses.append,
                slow_grace_seconds=0.1,
                slow_min_fast_bps=64 * 1024,
            )
            self.assertEqual(result.size_bytes, total_size)
            with open(dest, "rb") as handle:
                self.assertEqual(handle.read(), payload)
            # Work-stealing/replacement must have issued more requests than the initial 4 segments.
            self.assertGreater(req_count, 4)
            self.assertTrue(statuses)
            self.assertAlmostEqual(statuses[-1]["percentage"], 100.0, places=1)
            self.assertFalse(os.path.exists(f"{dest}.part"))

    def test_download_file_dynamic_ranges_429_and_cancel(self):
        from runtime_utils import download_file_dynamic_ranges

        total_size = 2 * 1024 * 1024

        def rl_get(*args, **kwargs):
            return FakeResponse(429, headers={"Retry-After": "1"}, body=b"")

        with tempfile.TemporaryDirectory() as tmp_dir:
            dest = os.path.join(tmp_dir, "rl.bin")
            with self.assertRaises(DirectRangeRateLimited):
                download_file_dynamic_ranges(
                    "https://cdn.example/rl.bin",
                    dest,
                    total_size=total_size,
                    connections=4,
                    request_get=rl_get,
                )
            self.assertFalse(os.path.exists(f"{dest}.part"))

        with tempfile.TemporaryDirectory() as tmp_dir:
            dest = os.path.join(tmp_dir, "cancel.bin")
            with self.assertRaises(DirectRangeCancelled):
                download_file_dynamic_ranges(
                    "https://cdn.example/cancel.bin",
                    dest,
                    total_size=total_size,
                    connections=4,
                    cancel_check=lambda: True,
                    request_get=rl_get,
                )
            self.assertFalse(os.path.exists(f"{dest}.part"))


if __name__ == "__main__":
    unittest.main()
