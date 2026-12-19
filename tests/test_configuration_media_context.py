import tempfile
import unittest
from pathlib import Path

from config_manager import load_configuration, save_configuration
from media_context import MediaContext, MediaContextError


class ConfigurationAndMediaContextTests(unittest.TestCase):
    def test_configuration_save_is_atomic_and_load_merges_defaults(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            save_configuration(str(path), {"theme": "dark"})
            self.assertEqual(load_configuration(str(path), {"language": "en"}), {
                "language": "en", "theme": "dark",
            })
            self.assertFalse(Path(f"{path}.tmp").exists())

    def test_corrupt_configuration_falls_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text("{broken", encoding="utf-8")
            self.assertEqual(load_configuration(str(path), {"language": "en"}), {"language": "en"})

    def test_media_context_normalizes_bridge_payload_and_rejects_non_http(self):
        context = MediaContext.from_bridge_payload({
            "contextVersion": 2,
            "media": {
                "url": "https://cdn.example/video.m3u8",
                "headers": {"Referer": "https://site.example/watch", "X-Session": "abc"},
                "mediaType": "HLS",
            },
            "page": {"url": "https://site.example/watch", "metadata": {"title": "Sample"}},
        })
        self.assertEqual(context.referer, "https://site.example/watch")
        self.assertEqual(context.media_type, "HLS")
        self.assertEqual(context.as_app_payload()["mediaContext"]["version"], 2)
        with self.assertRaises(MediaContextError):
            MediaContext.from_bridge_payload({"url": "file:///etc/passwd"})


if __name__ == "__main__":
    unittest.main()
