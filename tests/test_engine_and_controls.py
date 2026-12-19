import os
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch

from app_state import AppState
from engine_modules.bridge_queue import BridgeAndQueueMixin
from engine_modules.dependencies import DependencyManagementMixin
from engine_modules.downloader import DownloadExecutionMixin
from engine_modules.recovery_verification import RecoveryAndVerificationMixin
from headless_ui import StateValue, install_runtime_controls


class DummyWindow:
    def __init__(self):
        self.scheduled = []

    def after(self, delay, callback=None):
        if callback is not None:
            self.scheduled.append((delay, callback))
        return len(self.scheduled)


class DummyEngine(DependencyManagementMixin, BridgeAndQueueMixin):
    def __init__(self):
        self.app_state = AppState()
        self.window = DummyWindow()
        self.config = {}
        self.folder_var = StateValue("", self.app_state, "folder")
        self.filename_var = StateValue("", self.app_state, "filename")
        self.referer_var = StateValue("", self.app_state, "referer")
        self.use_referer_var = StateValue(False, self.app_state, "use_referer")
        self.use_browser_cookies_var = StateValue(False, self.app_state, "use_browser_cookies")
        self.browser_cookies_var = StateValue("Chrome", self.app_state, "browser_cookies")
        self.use_cookie_file_var = StateValue(False, self.app_state, "use_cookie_file")
        self.cookie_file_var = StateValue("", self.app_state, "cookie_file")
        self.video_format_var = StateValue("Select video format", self.app_state, "selected_video_format")
        self.audio_format_var = StateValue("Select audio format", self.app_state, "selected_audio_format")
        self.use_normal_subs_var = StateValue(False, self.app_state, "normal_subs")
        self.use_auto_subs_var = StateValue(False, self.app_state, "auto_subs")
        self.embed_subs_var = StateValue(False, self.app_state, "embed_subs")
        self.sub_lang_var = StateValue("", self.app_state, "selected_language")
        self.language_values = []
        self.available_sub_languages = ["ar [Normal]", "en [AI]"]
        self.browser_capture_url = ""
        self.browser_capture_headers = {}
        for attr in (
            "analyze_video_info",
            "start_download",
            "start_file_verification",
            "open_playlist_dialog",
            "open_subtitle_dialog",
            "open_merge_dialog",
            "open_merge_all_dialog",
            "pause_download",
            "resume_download",
            "start_browser_download_queue",
            "pause_browser_download_queue",
            "cancel_task",
            "clear_all",
            "toggle_live_preview",
            "toggle_preview_pause",
            "toggle_preview_mute",
            "close_preview",
        ):
            setattr(self, attr, MagicMock(name=attr))
        install_runtime_controls(self)


class EngineAndControlsTests(unittest.TestCase):
    def test_single_format_download_buttons_publish_state_to_app_state(self):
        engine = DummyEngine()
        self.assertTrue(engine.app_state.snapshot()["download_video_enabled"])
        self.assertTrue(engine.app_state.snapshot()["download_audio_enabled"])

        engine.download_video_btn.configure(state="disabled")
        engine.download_audio_btn.configure(state="disabled")
        snapshot = engine.app_state.snapshot()
        self.assertFalse(snapshot["download_video_enabled"])
        self.assertFalse(snapshot["download_audio_enabled"])

        engine.download_video_btn.configure(state="normal")
        self.assertTrue(engine.app_state.snapshot()["download_video_enabled"])

    def test_set_fields_updates_custom_headers_and_subtitle_options(self):
        engine = DummyEngine()
        response = engine.handle_gui_action({
            "action": "set_fields",
            "data": {
                "url": "https://www.youtube.com/watch?v=abc",
                "custom_headers": "X-Test: 123 | X-Other: 456",
                "normal_subs": True,
                "auto_subs": False,
                "embed_subs": True,
            },
        })
        self.assertEqual(response, {"ok": True})
        self.assertEqual(engine.custom_headers_entry.get(), "X-Test: 123 | X-Other: 456")
        self.assertTrue(engine.use_normal_subs_var.get())
        self.assertFalse(engine.use_auto_subs_var.get())
        self.assertTrue(engine.embed_subs_var.get())
        self.assertEqual(engine.language_values, ["all", "ar [Normal]"])

        snapshot = engine.app_state.snapshot()
        self.assertEqual(snapshot["language_options"], ["all", "ar [Normal]"])
        self.assertEqual(snapshot["selected_language"], "all")

        args = engine.build_ytdlp_request_args()
        self.assertIn("--add-header", args)
        self.assertIn("X-Test:123", args)
        self.assertIn("X-Other:456", args)

    def test_update_action_dispatches_to_check_for_updates(self):
        engine = DummyEngine()
        response = engine.handle_gui_action({"action": "update", "data": {}})
        self.assertEqual(response, {"ok": True})
        self.assertEqual(len(engine.window.scheduled), 1)
        _, callback = engine.window.scheduled[0]
        self.assertEqual(callback, engine.check_for_updates)

    def test_check_for_updates_skips_download_when_version_matches(self):
        engine = DummyEngine()
        engine.find_executable = MagicMock(return_value="C:/fake/yt-dlp.exe")
        engine.notify_user = MagicMock()
        engine.save_config = MagicMock()
        engine.manual_update_ytdlp = MagicMock()
        engine.set_update_status = MagicMock()

        completed_proc = MagicMock(returncode=0, stdout="2026.03.17\n")
        fake_response = MagicMock(status_code=200)
        fake_response.json.return_value = {"tag_name": "2026.03.17"}
        fake_requests = MagicMock()
        fake_requests.get.return_value = fake_response

        class ImmediateThread:
            def __init__(self, target=None, daemon=None):
                self.target = target

            def start(self):
                if self.target:
                    self.target()

        with patch("engine_modules.dependencies.threading.Thread", ImmediateThread), \
             patch("engine_modules.dependencies.subprocess.run", return_value=completed_proc), \
             patch("engine_modules.dependencies.requests", fake_requests):
            engine.check_for_updates(manual=True)

        for _, cb in engine.window.scheduled:
            cb()

        engine.notify_user.assert_called_once_with(
            "You already have the latest version of yt-dlp.", "info", "Update"
        )
        engine.manual_update_ytdlp.assert_not_called()
        engine.save_config.assert_called_once()
        self.assertIn("last_update_check", engine.config)

    def test_direct_download_prepare_and_duplicate_detection(self):
        engine = DummyEngine()
        engine.download_history = []
        engine.download_history_lock = threading.Lock()
        with tempfile.TemporaryDirectory() as tmp_dir:
            engine.folder_var.set(tmp_dir)
            existing_file = os.path.join(tmp_dir, "Win11.iso")
            with open(existing_file, "wb") as f:
                f.write(b"0123456789" * 100)

            fake_probed = {
                "url": "https://example.com/Win11.iso",
                "final_url": "https://example.com/Win11.iso",
                "filename": "Win11.iso",
                "size_bytes": 1000,
                "supports_ranges": True,
                "content_type": "application/octet-stream",
            }
            with patch("engine_modules.bridge_queue.probe_direct_download_metadata", return_value=fake_probed):
                prepared = engine.handle_direct_download_request({
                    "sub_action": "prepare",
                    "url": "https://example.com/Win11.iso",
                    "filename": "Win11.iso",
                })

            self.assertTrue(prepared["ok"])
            self.assertEqual(prepared["filename"], "Win11.iso")
            self.assertEqual(prepared["extension"], "ISO")
            self.assertTrue(prepared["supports_ranges"])
            self.assertTrue(prepared["duplicate"]["exists"])
            self.assertTrue(prepared["duplicate"]["exists_on_disk"])
            self.assertEqual(prepared["duplicate"]["suggested_new_filename"], "Win11 (1).iso")

    def test_direct_download_start_status_and_controls(self):
        engine = DummyEngine()
        engine.download_history = []
        engine.download_history_lock = threading.Lock()
        engine.save_download_history = MagicMock()

        with tempfile.TemporaryDirectory() as tmp_dir:
            def fake_single_stream(url, destination, expected_size=0, headers=None, cancel_check=None, pause_check=None, progress_callback=None, connection_callback=None, request_get=None):
                if connection_callback:
                    connection_callback([{"id": 1, "start": 0, "end": 99, "downloaded_bytes": 50, "total_bytes": 100, "percent": 50.0, "status": "downloading"}])
                if progress_callback:
                    progress_callback(50, 100, 0.2)
                with open(destination, "wb") as f:
                    f.write(b"x" * 100)
                if connection_callback:
                    connection_callback([{"id": 1, "start": 0, "end": 99, "downloaded_bytes": 100, "total_bytes": 100, "percent": 100.0, "status": "completed"}])
                from download_runtime.direct_ranges import RangeDownloadResult
                return RangeDownloadResult(path=destination, size_bytes=100, elapsed_seconds=0.3, connections=1)

            class SyncThread:
                def __init__(self, target=None, args=(), daemon=None, name=None):
                    self.target = target
                    self.args = args

                def start(self):
                    if self.target:
                        self.target(*self.args)

            with patch("engine_modules.bridge_queue.threading.Thread", SyncThread), \
                 patch("engine_modules.bridge_queue.download_file_single_stream", side_effect=fake_single_stream):
                started = engine.handle_direct_download_request({
                    "sub_action": "start",
                    "url": "https://example.com/setup.exe",
                    "filename": "setup.exe",
                    "folder": tmp_dir,
                    "connections": 1,
                    "supports_ranges": False,
                    "size_bytes": 100,
                })

            self.assertTrue(started["ok"])
            job_id = started["job_id"]
            status = engine.handle_direct_download_request({
                "sub_action": "status",
                "job_id": job_id,
            })
            self.assertTrue(status["ok"])
            self.assertEqual(status["job"]["status"], "completed")
            self.assertEqual(status["job"]["percent"], 100.0)
            self.assertEqual(len(status["job"]["connections_detail"]), 1)
            self.assertTrue(os.path.isfile(os.path.join(tmp_dir, "setup.exe")))

    def test_custom_output_name_and_fragment_helpers_work_across_mixins(self):
        cleaned = DownloadExecutionMixin.normalize_custom_output_name("Reacher Shared by ShowBox.mp4")
        self.assertEqual(cleaned, "Reacher Shared by ShowBox")
        bound = RecoveryAndVerificationMixin.recovery_state_is_bound_to_url(
            {"context_url": "https://example.com/stream.m3u8"},
            "https://example.com/stream.m3u8",
        )
        self.assertTrue(bound)

    def test_torrent_and_magnet_helpers_and_telemetry_parser(self):
        from download_runtime.aria2 import (
            build_aria2_torrent_command,
            extract_magnet_display_name,
            is_magnet_url,
            is_torrent_file_source,
            is_torrent_source,
            normalize_aria2_speed_limit,
            parse_aria2_show_files_output,
            parse_aria2_torrent_output,
        )

        magnet = "magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567&dn=Ubuntu+24.04+Desktop+ISO"
        self.assertTrue(is_magnet_url(magnet))
        self.assertTrue(is_torrent_source(magnet))
        self.assertTrue(is_torrent_file_source("https://releases.ubuntu.com/ubuntu.torrent?token=1"))
        self.assertTrue(is_torrent_source("C:/Users/example/Downloads/movie.torrent"))
        self.assertEqual(extract_magnet_display_name(magnet), "Ubuntu 24.04 Desktop ISO")

        self.assertEqual(normalize_aria2_speed_limit(""), "0")
        self.assertEqual(normalize_aria2_speed_limit("Unlimited"), "0")
        self.assertEqual(normalize_aria2_speed_limit("500"), "500K")
        self.assertEqual(normalize_aria2_speed_limit("5MB/s"), "5M")

        cmd = build_aria2_torrent_command(
            "C:/aria2c.exe",
            magnet,
            "C:/Downloads",
            max_download_limit="10M",
            max_upload_limit="500K",
        )
        self.assertIn("--enable-dht=true", cmd)
        self.assertIn("--enable-peer-exchange=true", cmd)
        self.assertIn("--bt-enable-lpd=true", cmd)
        self.assertIn("--bt-max-peers=0", cmd)
        self.assertIn("--max-overall-download-limit=10M", cmd)
        self.assertIn("--max-overall-upload-limit=500K", cmd)

        show_files_sample = """
Name: Big Buck Bunny 1080p
idx|path/length
===+===========================================================================
  1|./Big.Buck.Bunny.1080p.mp4
   |734.0MiB (769,654,784)
  2|./Big.Buck.Bunny.en.srt
   |45.2KiB (46,284)
"""
        info = parse_aria2_show_files_output(show_files_sample)
        self.assertEqual(info["name"], "Big Buck Bunny 1080p")
        self.assertEqual(info["file_count"], 2)
        self.assertEqual(info["total_size_bytes"], 769654784 + 46284)

        progress_line = "[#a1b2c3 350.0MiB/700.0MiB(50%) CN:24 SD:9 DL:12.4MiB UL:420KiB ETA:28s]"
        snap = parse_aria2_torrent_output(progress_line)
        self.assertIsNotNone(snap)
        self.assertEqual(snap.percent, 50.0)
        self.assertEqual(snap.peers, 24)
        self.assertEqual(snap.seeders, 9)
        self.assertEqual(snap.download_speed, "12.4MiB/s")
        self.assertEqual(snap.upload_speed, "420KiB/s")
        self.assertEqual(snap.eta, "28s")

    def test_direct_download_prepare_magnet_link_and_merge_modal_structure(self):
        engine = DummyEngine()
        engine.download_history = []
        engine.download_history_lock = threading.Lock()
        magnet = "magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567&dn=Big+Buck+Bunny"
        prepared = engine.handle_direct_download_request({
            "sub_action": "prepare",
            "url": magnet,
        })
        self.assertTrue(prepared["ok"])
        self.assertTrue(prepared["is_torrent"])
        self.assertEqual(prepared["extension"], "MAGNET")
        self.assertEqual(prepared["filename"], "Big Buck Bunny")

        ui_html_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "ui", "index.html")
        with open(ui_html_path, "r", encoding="utf-8") as f:
            html = f.read()
        self.assertNotIn('id="merge-action-options"', html)
        self.assertIn('class="merge-mode-tabs"', html)
        self.assertIn('id="btn-merge-av"', html)
        self.assertIn('id="btn-merge-all"', html)
        self.assertIn('id="browse-torrent-btn"', html)
        self.assertIn('id="max-dl-limit-input"', html)
        self.assertIn('id="max-ul-limit-input"', html)
        self.assertIn('id="subtitles-card"', html)
        self.assertIn('id="btn-open-location"', html)
        self.assertIn('id="btn-open-file"', html)

    def test_contextual_subtitles_visibility_and_open_location_single_and_multi(self):
        from tests.test_audit_fixes import FullDummyEngine

        engine = FullDummyEngine()
        # 1. Default state: subtitles row is hidden
        self.assertFalse(engine.app_state.snapshot()["subtitles_visible"])

        # 2. Pasting a non-YouTube URL keeps subtitles row hidden
        engine.handle_gui_action({
            "action": "set_fields",
            "data": {"url": "https://cdn.example.com/movie.mp4"},
        })
        self.assertFalse(engine.app_state.snapshot()["subtitles_visible"])

        # 3. Pasting a YouTube URL shows subtitles row immediately
        engine.handle_gui_action({
            "action": "set_fields",
            "data": {"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
        })
        self.assertTrue(engine.app_state.snapshot()["subtitles_visible"])

        # 4. Switching back to a non-YouTube URL hides subtitles row
        engine.handle_gui_action({
            "action": "set_fields",
            "data": {"url": "https://vimeo.com/123456789"},
        })
        self.assertFalse(engine.app_state.snapshot()["subtitles_visible"])

        # 5. If analysis discovers subtitles on a non-YouTube site, subtitles row becomes visible
        engine.current_analysis_url = "https://vimeo.com/123456789"
        engine.available_sub_languages = ["en [Normal]", "ar [Normal]"]
        engine.set_subtitles_frame_visibility(True)
        self.assertTrue(engine.app_state.snapshot()["subtitles_visible"])

        # Changing URL away from the analyzed site clears discovered subs and hides row
        engine.handle_gui_action({
            "action": "set_fields",
            "data": {"url": "https://cdn.example.com/stream.m3u8"},
        })
        self.assertEqual(engine.available_sub_languages, [])
        self.assertFalse(engine.app_state.snapshot()["subtitles_visible"])

        # 6. Single-file completion offers Open File, Open File Location, and Verify File
        with tempfile.TemporaryDirectory() as tmp_dir:
            sample_file = os.path.join(tmp_dir, "video.mp4")
            with open(sample_file, "wb") as fh:
                fh.write(b"video-data" * 100)

            op_id = engine.begin_download_operation()
            offered = engine.offer_file_verification(sample_file, op_id)
            self.assertTrue(offered)
            for _, cb in engine.window.scheduled:
                cb()
            snap = engine.app_state.snapshot()
            self.assertTrue(snap["verify_file_visible"])
            self.assertTrue(snap["open_location_visible"])
            self.assertTrue(snap["open_file_visible"])
            self.assertEqual(snap["completed_output_path"], os.path.abspath(sample_file))

            # Even if verification is blocked for an operation, Open File & Open Location still appear
            op_id2 = engine.begin_download_operation()
            engine.block_file_verification(op_id2)
            offered2 = engine.offer_file_verification(sample_file, op_id2)
            self.assertFalse(offered2)
            snap2 = engine.app_state.snapshot()
            self.assertFalse(snap2["verify_file_visible"])
            self.assertTrue(snap2["open_location_visible"])
            self.assertTrue(snap2["open_file_visible"])

            # Multi-file completion offers Open File Location (folder) and hides single Open File
            engine.offer_completed_output(tmp_dir, is_multi_file=True)
            snap_multi = engine.app_state.snapshot()
            self.assertTrue(snap_multi["open_location_visible"])
            self.assertFalse(snap_multi["open_file_visible"])
            self.assertEqual(snap_multi["completed_output_path"], os.path.abspath(tmp_dir))

            # Verify open_completed_output uses explorer /select for a file and startfile for a folder on Windows
            engine.offer_completed_output(sample_file, is_multi_file=False)
            with patch("engine_modules.bridge_queue.sys.platform", "win32"), \
                 patch("engine_modules.bridge_queue.subprocess.Popen") as mock_popen, \
                 patch("engine_modules.bridge_queue.os.startfile", create=True) as mock_startfile:
                self.assertTrue(engine.open_completed_output(open_folder=True))
                mock_popen.assert_called_once_with(
                    ["explorer", f"/select,{os.path.normpath(os.path.abspath(sample_file))}"]
                )
                self.assertTrue(engine.open_completed_output(open_folder=False))
                mock_startfile.assert_called_once_with(os.path.normpath(os.path.abspath(sample_file)))

                mock_popen.reset_mock()
                mock_startfile.reset_mock()
                engine.offer_completed_output(tmp_dir, is_multi_file=True)
                self.assertTrue(engine.open_completed_output(open_folder=True))
                mock_startfile.assert_called_once_with(os.path.normpath(os.path.abspath(tmp_dir)))

    def test_extension_subtitle_language_detection_across_all_languages(self):
        import subprocess
        ext_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "Browser-Media-Extractor2")
        node_script = r"""
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const extDir = process.argv[1];
const contentCode = fs.readFileSync(path.join(extDir, 'content.js'), 'utf8');
const popupCode = fs.readFileSync(path.join(extDir, 'popup.js'), 'utf8');
const overlayCode = fs.readFileSync(path.join(extDir, 'overlay.js'), 'utf8');

function extractFn(source, fnName, nextMarker) {
  const start = source.indexOf('function ' + fnName);
  assert(start !== -1, 'Missing ' + fnName);
  const end = source.indexOf(nextMarker, start + 1);
  assert(end !== -1, 'Missing ' + nextMarker);
  return source.slice(start, end);
}

const contentCtx = { SUBTITLE_LANGUAGE_MAP: { ar: 'Arabic', en: 'English', fa: 'Persian', ur: 'Urdu' }, LANGUAGE_ALIASES: { ara: 'ar', eng: 'en', per: 'fa', fas: 'fa', urd: 'ur' } };
vm.createContext(contentCtx);
vm.runInContext(extractFn(contentCode, 'detectLanguageFromText', 'function matchSubtitleLabelToLangCode'), contentCtx);

const popupCtx = {};
vm.createContext(popupCtx);
vm.runInContext(extractFn(popupCode, 'detectLanguageFromSubtitleText', 'function isSpriteVttContent'), popupCtx);

const overlayCtx = {};
vm.createContext(overlayCtx);
vm.runInContext(extractFn(overlayCode, 'detectLanguageFromSubtitleText', 'async function resolveUnknownSubtitleLanguages'), overlayCtx);

const samples = [
  ['Arabic', '1\n00:00:32,375 --> 00:00:34,040\n{\\an8}\u202B...ما يثير الشبهات في هذه...\u202C\n2\n00:00:34,041 --> 00:00:36,000\n\u202Bفاتني اتصال منها. هل تراهم؟ أأنت بأمان؟ متأكد من هذا؟ لقد تم الأمر.\u202C'],
  ['Persian', '1\n00:00:01,000 --> 00:00:04,000\nاین خیلی خوب است و شما چطور هستید؟ برای آنها وقتی که هیچ چیزی نیست باید بگویم.'],
  ['Urdu', '1\n00:00:01,000 --> 00:00:04,000\nآپ کیسے ہیں اور میں یہاں نہیں جا رہا تھا کیونکہ یہ میرے لیے بہت ضروری ہے۔'],
  ['English', '1\n00:00:01,000 --> 00:00:04,000\nWhat are you doing with that? I have been waiting for this moment at the café with my fiancé.'],
  ['French', '1\n00:00:01,000 --> 00:00:04,000\nJe ne sais pas ce que vous faites dans cette maison, mais nous sommes très heureux pour les enfants.'],
  ['Spanish', '1\n00:00:01,000 --> 00:00:04,000\n¿Qué está pasando aquí? Nosotros tenemos que hacer todo esto para los niños porque es muy importante.'],
  ['German', '1\n00:00:01,000 --> 00:00:04,000\nIch weiß nicht, was wir jetzt für die Kinder machen können, aber das ist nicht mehr hier.'],
  ['Italian', '1\n00:00:01,000 --> 00:00:04,000\nNon sono sicuro di quello che stiamo facendo nella casa, perché tutto questo è molto bello.'],
  ['Portuguese', '1\n00:00:01,000 --> 00:00:04,000\nVocê não sabe o que está acontecendo aqui, mas nós temos muito mais coisas para fazer agora.'],
  ['Turkish', '1\n00:00:01,000 --> 00:00:04,000\nSenin için burada çok güzel bir şey var ama şimdi neden böyle olduğunu hiç bilmiyorum.'],
  ['Russian', '1\n00:00:01,000 --> 00:00:04,000\nЧто это такое? Я не знаю, когда они будут здесь, потому что сейчас очень поздно для меня.'],
  ['Ukrainian', '1\n00:00:01,000 --> 00:00:04,000\nЩо це таке? Він не знає, коли вони будуть тут, але для мене це дуже важливо вже сьогодні.'],
  ['Dutch', '1\n00:00:01,000 --> 00:00:04,000\nWij hebben niet gezegd dat het voor jullie is, maar dit kan ook naar het huis worden gebracht.'],
  ['Polish', '1\n00:00:01,000 --> 00:00:04,000\nNie wiem co się tutaj dzieje, ale to jest bardzo ważne dla nas i już wszystko mamy.'],
  ['Indonesian', '1\n00:00:01,000 --> 00:00:04,000\nSaya tidak tahu apa yang sedang terjadi di sini karena mereka sudah pergi dengan kami.'],
  ['Korean', '1\n00:00:01,000 --> 00:00:04,000\n지금 무엇을 하고 있습니까? 우리는 여기서 기다리고 있습니다.'],
  ['Japanese', '1\n00:00:01,000 --> 00:00:04,000\nこれは何ですか？私たちはここで待っています。'],
  ['Chinese', '1\n00:00:01,000 --> 00:00:04,000\n你们在这里做什么？我们今天晚上不去那里了。'],
  ['Hebrew', '1\n00:00:01,000 --> 00:00:04,000\nמה אתה עושה כאן עכשיו? אנחנו לא יודעים איפה הם נמצאים.'],
  ['Greek', '1\n00:00:01,000 --> 00:00:04,000\nΤι κάνεις εκεί; Δεν ξέρω πού είναι τα παιδιά αυτή τη στιγμή.'],
  ['Hindi', '1\n00:00:01,000 --> 00:00:04,000\nआप यहाँ क्या कर रहे हैं? मुझे इसके बारे में कुछ नहीं पता है।'],
];

for (const [expected, text] of samples) {
  assert.strictEqual(contentCtx.detectLanguageFromText(text), expected, 'content.js failed for ' + expected);
  assert.strictEqual(popupCtx.detectLanguageFromSubtitleText(text), expected, 'popup.js failed for ' + expected);
  assert.strictEqual(overlayCtx.detectLanguageFromSubtitleText(text), expected, 'overlay.js failed for ' + expected);
}
console.log('ALL_LANGUAGE_DETECTION_TESTS_PASSED');
"""
        proc = subprocess.run(
            ["node", "-e", node_script, ext_dir],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"Language detection test failed:\n{proc.stdout}\n{proc.stderr}")
        self.assertIn("ALL_LANGUAGE_DETECTION_TESTS_PASSED", proc.stdout)


if __name__ == "__main__":
    unittest.main()
