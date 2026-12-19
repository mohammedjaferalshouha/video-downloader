import unittest

from app_state import AppState, DEFAULT_GUI_STATE


class AppStateTests(unittest.TestCase):
    def test_snapshot_contains_the_complete_gui_contract(self):
        state = AppState({"url": "https://example.test/video"})
        snapshot = state.snapshot()
        self.assertTrue(DEFAULT_GUI_STATE.keys() <= snapshot.keys())
        self.assertEqual(snapshot["url"], "https://example.test/video")
        snapshot["queue_items"] = ["mutated copy"]
        self.assertIsNone(state.snapshot()["queue_items"])

    def test_set_fields_updates_only_supported_input_fields(self):
        state = AppState()
        state.set_fields({"url": "https://example.test", "folder": "C:/media", "unknown": "x"})
        snapshot = state.snapshot()
        self.assertEqual(snapshot["url"], "https://example.test")
        self.assertEqual(snapshot["folder"], "C:/media")
        self.assertNotIn("unknown", snapshot)


if __name__ == "__main__":
    unittest.main()
