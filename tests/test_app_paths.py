import os
import subprocess
import sys
import unittest
from unittest.mock import patch

import app_paths


class AppPathsTests(unittest.TestCase):
    def test_source_mode_uses_project_root(self):
        project_root = os.path.dirname(os.path.abspath(app_paths.__file__))
        with patch.object(sys, "frozen", False, create=True):
            self.assertFalse(app_paths.is_frozen())
            self.assertEqual(app_paths.get_resource_dir(), project_root)
            self.assertEqual(app_paths.get_app_dir(), project_root)

    def test_frozen_mode_uses_meipass_and_user_data_dir(self):
        fake_meipass = os.path.abspath(os.path.join(os.sep, "temp", "meipass"))
        fake_exe = os.path.abspath(os.path.join(os.sep, "Program Files", "VideoDownloader", "VideoDownloader.exe"))
        fake_localappdata = os.path.abspath(os.path.join(os.sep, "Users", "tester", "AppData", "Local"))
        with (
            patch.object(sys, "frozen", True, create=True),
            patch.object(sys, "_MEIPASS", fake_meipass, create=True),
            patch.object(sys, "executable", fake_exe),
            patch.object(sys, "platform", "win32"),
            patch.dict(os.environ, {"LOCALAPPDATA": fake_localappdata}, clear=False),
        ):
            self.assertTrue(app_paths.is_frozen())
            self.assertEqual(app_paths.get_resource_dir(), fake_meipass)
            self.assertEqual(
                app_paths.get_app_dir(),
                os.path.join(fake_localappdata, app_paths.APP_DATA_FOLDER_NAME),
            )

    def test_run_gui_version_and_smoke_test_flags(self):
        project_root = os.path.dirname(os.path.abspath(app_paths.__file__))
        run_gui_path = os.path.join(project_root, "run_gui.py")

        version_result = subprocess.run(
            [sys.executable, run_gui_path, "--version"],
            cwd=project_root,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(version_result.returncode, 0, version_result.stderr)
        self.assertIn(app_paths.APP_VERSION, version_result.stdout)

        smoke_result = subprocess.run(
            [sys.executable, run_gui_path, "--smoke-test"],
            cwd=project_root,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(smoke_result.returncode, 0, smoke_result.stderr)
        self.assertIn("OK", smoke_result.stdout)


if __name__ == "__main__":
    unittest.main()
