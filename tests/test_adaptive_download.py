import unittest

from adaptive_download import (
    DOWNLOAD_PHASE_DOWNLOADING,
    DOWNLOAD_PHASE_POSTPROCESSING,
    allocate_parallel_stream_connections,
    classify_download_phase,
    extract_download_speed_mib,
    extract_failed_fragment_number,
    extract_retry_after_seconds,
    extract_skipped_fragment_number,
    fragment_recovery_delay,
    has_positive_download_activity,
    is_completed_download_output,
    is_probe_blocking_warning,
    is_true_download_completion,
)


class AdaptiveDownloadTests(unittest.TestCase):
    def test_parallel_connection_budget_is_preserved(self):
        video, audio = allocate_parallel_stream_connections(12, video_weight=0.75)
        self.assertEqual((video, audio), (9, 3))
        self.assertEqual(sum(allocate_parallel_stream_connections(1)), 2)

    def test_download_phase_moves_to_postprocessing_only_after_real_completion(self):
        self.assertEqual(
            classify_download_phase("[download] 44.0% of ~100MiB at 2MiB/s"),
            DOWNLOAD_PHASE_DOWNLOADING,
        )
        self.assertEqual(
            classify_download_phase("[download] 100% of 12MiB in 00:00:04"),
            DOWNLOAD_PHASE_POSTPROCESSING,
        )
        self.assertEqual(
            classify_download_phase("[Merger] Merging formats"),
            DOWNLOAD_PHASE_POSTPROCESSING,
        )

    def test_output_parsers_extract_transfer_facts(self):
        self.assertAlmostEqual(extract_download_speed_mib("at 2.5 MiB/s"), 2.5)
        self.assertTrue(has_positive_download_activity("at 768 KiB/s"))
        self.assertFalse(has_positive_download_activity("at 0 B/s"))
        self.assertEqual(extract_retry_after_seconds("Retry-After: 37"), 37)
        self.assertEqual(extract_failed_fragment_number("Unable to download fragment 18"), 18)
        self.assertEqual(extract_skipped_fragment_number("Skipping fragment 9"), 9)

    def test_completion_warnings_and_recovery_delays(self):
        self.assertTrue(is_true_download_completion("[download] 100% of 10MiB in 00:00:02"))
        self.assertFalse(is_true_download_completion("[download] 100% of ~10MiB"))
        self.assertTrue(is_completed_download_output("[download] 100% of 10MiB in 2.0s"))
        self.assertTrue(is_probe_blocking_warning("WARNING: server is busy"))
        self.assertEqual([fragment_recovery_delay(i) for i in range(4)], [2, 5, 10, None])


if __name__ == "__main__":
    unittest.main()
