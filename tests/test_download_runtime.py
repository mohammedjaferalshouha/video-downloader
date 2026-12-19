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


if __name__ == "__main__":
    unittest.main()
