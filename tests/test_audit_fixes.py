import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

from app_state import AppState
from download_runtime.aria2 import (
    build_ytdlp_aria2_args,
    normalize_aria2_speed_limit,
    parse_speed_limit_bytes_per_sec,
)
from download_runtime.direct_ranges import (
    download_file_single_stream,
    download_file_with_ranges,
)
from download_engine import DownloadEngine
from engine_modules.shared import AdaptiveConnectionStore
from engine_modules.analysis import MediaAnalysisMixin
from engine_modules.bridge_queue import BridgeAndQueueMixin
from engine_modules.dependencies import DependencyManagementMixin
from engine_modules.downloader import DownloadExecutionMixin
from engine_modules.recovery_verification import RecoveryAndVerificationMixin
from engine_modules.tools_merge import MediaToolsAndMergeMixin
from headless_ui import RuntimeControl, StateValue, install_runtime_controls
from media_context import MediaContext, _require_http_url


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class DummyWindow:
    def __init__(self):
        self.scheduled = []

    def after(self, delay, callback=None):
        if callback is not None:
            self.scheduled.append((delay, callback))
        return len(self.scheduled)

    def after_cancel(self, _token):
        return None


class FullDummyEngine(
    DependencyManagementMixin,
    RecoveryAndVerificationMixin,
    MediaAnalysisMixin,
    DownloadExecutionMixin,
    MediaToolsAndMergeMixin,
    BridgeAndQueueMixin,
):
    def __init__(self):
        self.app_state = AppState()
        self.window = DummyWindow()
        self.webview_hosted = True
        self.config = {}
        self.adaptive_connections = AdaptiveConnectionStore(self.config)
        self.state = "IDLE"
        self.state_lock = threading.Lock()
        self.cancel_event = threading.Event()
        self.download_resume_event = threading.Event()
        self.download_resume_event.set()
        self.download_pause_lock = threading.RLock()
        self.download_paused = False
        self.suspended_download_processes = []
        self.download_operation_lock = threading.RLock()
        self.download_operation_id = 1
        self.download_processes = {}
        self._download_success_commit_operation_id = None
        self._download_committed_operation_id = None
        self._download_cancelled_operation_id = None
        self.recovery_artifact_lock = threading.Lock()
        self._recovery_artifact_processes = {}
        self._recovery_artifact_watchers = {}
        self._recovery_artifact_quarantine = {}
        self._recovery_cleanup_disabled = False
        self.file_verification_lock = threading.Lock()
        self.file_verification_path = ""
        self.file_verification_offer_operation_id = None
        self.file_verification_blocked_operation_ids = set()
        self.progress_update_lock = threading.Lock()
        self.last_progress_update = {}
        self.last_download_log_update = {}
        self.current_process = None
        self.parallel_processes = []
        self.analysis_id = 1
        self.analysis_processes = {}
        self.analysis_process_lock = threading.Lock()
        self.current_analysis_url = ""
        self.applying_browser_capture = False
        self.browser_capture_url = ""
        self.browser_capture_referer = ""
        self.browser_capture_headers = {}
        self.browser_capture_page_url = ""
        self.browser_capture_metadata = {}
        self.browser_capture_kind = ""
        self.browser_capture_context = {}
        self.is_m3u8 = False
        self.is_direct_media = False
        self.direct_video_url = None
        self.download_start_time = None
        self.final_size_str = "Unknown"
        self.final_size_bytes = 0
        self.gui_merge_state = None
        self.browser_download_queue = []
        self.browser_queue_lock = threading.Lock()
        self.browser_queue_running = False
        self.browser_queue_paused = False
        self.browser_queue_current_id = None
        self.browser_queue_operation_id = None
        self.browser_queue_window = None
        self.download_history = []
        self.download_history_lock = threading.RLock()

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
        self.max_dl_limit_var = StateValue("", self.app_state, "max_download_limit")
        self.max_ul_limit_var = StateValue("", self.app_state, "max_upload_limit")

        self.statuses = []
        self.notifications = []
        self.logs = []
        install_runtime_controls(self)

    def set_status(self, message, kind="ready"):
        self.statuses.append((message, kind))
        self.status_bar.configure(text=message)

    def notify_user(self, message, level="info", title="Notice"):
        self.notifications.append((message, level, title))

    def log_message(self, message):
        self.logs.append(message)

    def log_download_output(self, line, stream_key="main", prefix=""):
        self.logs.append(f"{prefix}{line}")

    begin_download_operation = DownloadEngine.begin_download_operation
    pause_download = DownloadEngine.pause_download
    is_download_operation_active = DownloadEngine.is_download_operation_active
    register_download_process = DownloadEngine.register_download_process
    unregister_download_process = DownloadEngine.unregister_download_process
    wait_for_download_resume = DownloadEngine.wait_for_download_resume
    cancel_active_download = DownloadEngine.cancel_active_download
    resume_download_process = DownloadEngine.resume_download_process

    def close_preview(self, *args, **kwargs):
        return None

    def get_ytdlp_executable(self):
        return "C:/fake/yt-dlp.exe"


class AuditFixesTests(unittest.TestCase):
    def test_item_1_m3u8_format_probe_is_cancellable_and_restores_paused_cancel_ui(self):
        engine = FullDummyEngine()
        engine.find_executable = MagicMock(return_value="C:/fake/yt-dlp.exe")
        engine.terminate_process_safely = MagicMock()

        fake_proc = MagicMock()
        fake_proc.stdout = io.StringIO("")
        fake_proc.stderr = io.StringIO("")

        def poll_and_cancel():
            engine.cancel_event.set()
            return None

        fake_proc.poll.side_effect = poll_and_cancel

        with patch("engine_modules.downloader.subprocess.Popen", return_value=fake_proc):
            with self.assertRaisesRegex(RuntimeError, "Download cancelled by user"):
                engine.get_fragmented_stream_format_ids(
                    "https://cdn.example.com/master.m3u8",
                    [],
                    operation_id=1,
                )

        engine.terminate_process_safely.assert_called_once()
        self.assertEqual(len(engine.download_processes), 0)

        # Verify paused-then-cancelled m3u8 fallback restores UI buttons and state
        engine2 = FullDummyEngine()
        engine2.state = "PAUSED"
        engine2.download_paused = True
        engine2.download_resume_event.clear()
        engine2.download_btn.configure(state="disabled")
        engine2.cancel_btn.configure(state="normal")
        engine2.pause_download_btn.configure(text="Resume", state="normal")
        engine2.cancel_active_download()
        engine2.get_fragmented_stream_format_ids = MagicMock(return_value=("v0", "a0"))

        engine2.download_m3u8_with_parallel_fallback(
            "https://cdn.example.com/master.m3u8",
            "C:/Downloads",
            [],
            operation_id=1,
        )
        self.assertEqual(engine2.state, "IDLE")
        snap = engine2.app_state.snapshot()
        self.assertTrue(snap["download_enabled"])
        self.assertFalse(snap["cancel_enabled"])

    def test_item_2_set_fields_url_change_clears_stale_direct_media_and_browser_referer(self):
        engine = FullDummyEngine()
        engine.current_analysis_url = "https://cdn.example.com/old.mp4"
        engine.url_entry.insert(0, "https://cdn.example.com/old.mp4")
        engine.is_direct_media = True
        engine.direct_video_url = "https://cdn.example.com/old.mp4"
        engine.browser_capture_url = "https://cdn.example.com/old.mp4"
        engine.browser_capture_referer = "https://site.example.com/watch"
        engine.use_referer_var.set(True)
        engine.referer_var.set("https://site.example.com/watch")

        res = engine.handle_gui_action({
            "action": "set_fields",
            "data": {
                "url": "https://www.youtube.com/watch?v=new123",
                "use_referer": True,
                "referer": "https://site.example.com/watch",
            },
        })
        self.assertEqual(res, {"ok": True})
        self.assertFalse(engine.is_direct_media)
        self.assertIsNone(engine.direct_video_url)
        self.assertEqual(engine.browser_capture_url, "")
        self.assertFalse(engine.use_referer_var.get())
        self.assertEqual(engine.referer_var.get(), "")

    def test_item_3_speed_limit_binary_units_and_direct_stream_throttling(self):
        self.assertEqual(normalize_aria2_speed_limit("2MiB/s"), "2M")
        self.assertEqual(normalize_aria2_speed_limit("500KiB/s"), "500K")
        self.assertEqual(normalize_aria2_speed_limit("1GiB"), "1024M")
        self.assertEqual(normalize_aria2_speed_limit("5Mbps"), "5M")
        self.assertEqual(normalize_aria2_speed_limit("512000B/s"), "500K")
        self.assertEqual(parse_speed_limit_bytes_per_sec("2MiB/s"), 2 * 1024 * 1024)
        self.assertEqual(parse_speed_limit_bytes_per_sec("500K"), 500 * 1024)

        aria2_args = build_ytdlp_aria2_args("C:/aria2c.exe", connections=8, max_download_limit="2MiB/s")
        self.assertIn("--max-overall-download-limit=2M", aria2_args[-1])
        self.assertIn("--max-download-limit=2M", aria2_args[-1])

        payload = b"a" * (64 * 1024)

        class FakeResp:
            status_code = 200
            headers = {"Content-Length": str(len(payload))}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def iter_content(self, chunk_size=65536):
                for offset in range(0, len(payload), 16384):
                    yield payload[offset:offset + 16384]

            def close(self):
                return None

        with tempfile.TemporaryDirectory() as tmp_dir:
            dest = os.path.join(tmp_dir, "throttled.bin")
            res = download_file_single_stream(
                "https://cdn.example.com/throttled.bin",
                dest,
                expected_size=len(payload),
                request_get=lambda *a, **kw: FakeResp(),
                max_speed_bytes_per_sec=10 * 1024 * 1024,
            )
            self.assertEqual(res.size_bytes, len(payload))
            with open(dest, "rb") as fh:
                self.assertEqual(fh.read(), payload)

    def test_item_5_already_downloaded_line_populates_verification_file_path(self):
        engine = FullDummyEngine()
        engine.find_executable = MagicMock(return_value=None)
        engine.offer_file_verification = MagicMock()
        engine.clear_recovery_state_for_url = MagicMock()
        engine.update_progress = MagicMock()
        engine.update_running_elapsed = MagicMock()
        engine.update_stats_after_download = MagicMock()
        engine.reset_progress = MagicMock()
        engine.block_file_verification = MagicMock()

        with tempfile.TemporaryDirectory() as tmp_dir:
            existing_mp4 = os.path.join(tmp_dir, "AlreadyHere.mp4")
            with open(existing_mp4, "wb") as fh:
                fh.write(b"video-bytes")

            fake_proc = MagicMock()
            fake_proc.stdout = io.StringIO(
                f"[download] {existing_mp4} has already been downloaded\n"
                "[download] 100% of 11.00B\n"
            )
            fake_proc.returncode = 0
            fake_proc.poll.return_value = 0
            fake_proc.wait.return_value = 0

            with patch("engine_modules.downloader.subprocess.Popen", return_value=fake_proc):
                engine.download_worker(
                    "https://www.youtube.com/watch?v=abc",
                    tmp_dir,
                    operation_id=1,
                )

            engine.offer_file_verification.assert_called_once_with(existing_mp4, 1)

    def test_item_6_merge_mode_priority_and_clean_cancel_without_error_alert(self):
        engine = FullDummyEngine()
        engine.gui_merge_state = {"mode": "av", "status": "ready", "message": ""}

        with tempfile.TemporaryDirectory() as tmp_dir:
            v_file = os.path.join(tmp_dir, "v.mp4")
            s_file = os.path.join(tmp_dir, "s.srt")
            out_file = os.path.join(tmp_dir, "out.mp4")
            for p in (v_file, s_file):
                with open(p, "w", encoding="utf-8") as fh:
                    fh.write("x")

            captured_cmd = []

            def fake_run_ffmpeg(cmd, dialog, feedback_label=None):
                captured_cmd.extend(cmd)
                return True

            engine.run_ffmpeg_command = fake_run_ffmpeg
            ok = engine.start_gui_merge({
                "mode": "all",
                "video": v_file,
                "audio": "",
                "subtitle": s_file,
                "subtitle_mode": "soft",
                "output": out_file,
            })
            self.assertTrue(ok)
            self.assertIn(s_file, captured_cmd)
            self.assertEqual(engine.gui_merge_state["mode"], "all")

            # Verify cancelling a running merge does NOT emit an error notification
            engine2 = FullDummyEngine()
            engine2.gui_merge_state = {"mode": "av", "status": "running", "message": ""}
            fake_proc = MagicMock()
            fake_proc.stdout.readline.return_value = ""
            fake_proc.poll.return_value = 1
            fake_proc.returncode = 1

            class ImmediateThread:
                def __init__(self, target=None, daemon=None):
                    self.target = target

                def start(self):
                    engine2.cancel_event.set()
                    if self.target:
                        self.target()

            with patch("engine_modules.tools_merge.subprocess.Popen", return_value=fake_proc), \
                 patch("engine_modules.tools_merge.threading.Thread", ImmediateThread):
                engine2.run_ffmpeg_command(["ffmpeg", "-version"], None, None)

            for _, cb in engine2.window.scheduled:
                cb()

            self.assertEqual(engine2.gui_merge_state["status"], "cancelled")
            self.assertEqual(engine2.notifications, [])
            self.assertIn(("Merge cancelled", "warning"), engine2.statuses)

    def test_item_7_runtime_control_delete_trims_only_requested_lines(self):
        ctrl = RuntimeControl()
        ctrl.insert("end", "line1\nline2\nline3\nline4\n")
        ctrl.delete("1.0", "3.0")
        self.assertEqual(ctrl.get("1.0", "end-1c"), "line3\nline4\n")

        ctrl.delete("1.0", "end")
        self.assertEqual(ctrl.get("1.0", "end-1c"), "")

    def test_item_8_bridge_api_rediscovers_token_on_403_and_connection_error(self):
        with patch.dict(sys.modules, {"webview": MagicMock()}), \
             patch("startup_metrics.configure"), \
             patch("startup_metrics.mark"):
            import run_gui

        api = run_gui.BridgeApi(None, None)
        api._bridge_url = "http://127.0.0.1:8765"
        api._token = "stale-token"

        calls = []

        class OkResponse:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps({"ok": True, "status": "Ready"}).encode("utf-8")

        def fake_urlopen(req, timeout=1.5):
            token_hdr = req.headers.get("X-bridge-token") or req.headers.get("X-Bridge-Token")
            calls.append((req.full_url, token_hdr))
            if len(calls) == 1:
                raise urllib.error.HTTPError(
                    req.full_url, 403, "Forbidden", hdrs=None, fp=io.BytesIO(b"")
                )
            return OkResponse()

        with patch.object(run_gui, "discover_bridge", return_value=("http://127.0.0.1:8766", "fresh-token")), \
             patch("urllib.request.urlopen", side_effect=fake_urlopen):
            state = api.get_state()

        self.assertEqual(state, {"ok": True, "status": "Ready"})
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], ("http://127.0.0.1:8765/gui/state", "stale-token"))
        self.assertEqual(calls[1], ("http://127.0.0.1:8766/gui/state", "fresh-token"))

    def test_items_9_10_11_thumbnail_text_css_modal_rule_and_app_js_sync(self):
        engine = FullDummyEngine()
        engine.clear_thumbnail("BitTorrent / Magnet P2P")
        self.assertEqual(engine.app_state.snapshot()["thumbnail_text"], "BitTorrent / Magnet P2P")

        css_path = os.path.join(PROJECT_ROOT, "ui", "style.css")
        with open(css_path, encoding="utf-8") as fh:
            css = fh.read()
        self.assertIn("body.manager-open > :not(#manager-view):not(.app-modal):not(script)", css)

        app_js_path = os.path.join(PROJECT_ROOT, "ui", "app.js")
        with open(app_js_path, encoding="utf-8") as fh:
            app_js = fh.read()
        for field in (
            "state.use_browser_cookies",
            "state.browser_cookies",
            "state.use_cookie_file",
            "state.cookie_file",
            "state.custom_headers",
            "state.normal_subs",
            "state.auto_subs",
            "state.embed_subs",
            "state.thumbnail_text",
        ):
            self.assertIn(field, app_js)

    def test_items_12_13_14_15_16_extension_and_magnet_queue_end_to_end(self):
        # Backend Magnet queue & v2 btmh normalization (Item 16 Part 2)
        btmh = "magnet:?xt=urn:btmh:1220abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789&dn=Test+Archive"
        self.assertEqual(_require_http_url(btmh, "url", allow_magnet=True), btmh)

        ctx = MediaContext.from_bridge_payload({
            "contextVersion": 2,
            "kind": "media",
            "media": {
                "url": btmh,
                "referer": "",
                "headers": {},
                "mediaType": "🧲 Magnet P2P",
                "quality": "",
                "source": "browser-video-overlay",
            },
            "page": {
                "url": "https://linuxtracker.org/index.php",
                "metadata": {"title": "", "thumbnail": "", "duration": ""},
            },
        })
        self.assertIsNotNone(ctx)

        engine = FullDummyEngine()
        engine.update_browser_queue_view = MagicMock()
        engine.start_browser_download_queue = MagicMock()
        engine.enqueue_browser_download(ctx.as_app_payload())
        self.assertEqual(len(engine.browser_download_queue), 1)
        queued = engine.browser_download_queue[0]
        self.assertEqual(queued["payload"]["url"], btmh)
        self.assertEqual(queued["payload"]["referer"], "")
        self.assertEqual(queued["title"], "Test Archive")

        # Node.js verification for security.js, content.js, overlay.js, background.js
        node_script = r"""
const assert = require('assert');
const fs = require('fs');
const path = require('path');

const extDir = path.join(process.cwd(), 'Browser-Media-Extractor2');
const sec = require(path.join(extDir, 'security.js'));

const tabSender = { id: 'ext-id', tab: { id: 7 } };
const popupSender = { id: 'ext-id' };

// Item 14: setActiveSubtitle & extractTopPageMedia allowed and validated
assert.strictEqual(
  sec.validateBackgroundMessage({ action: 'setActiveSubtitle', url: 'https://cdn.example.com/en.vtt' }, tabSender, 'ext-id'),
  true
);
assert.strictEqual(
  sec.validateBackgroundMessage({ action: 'setActiveSubtitle', url: 'javascript:alert(1)' }, tabSender, 'ext-id'),
  false
);
assert.strictEqual(
  sec.validateBackgroundMessage({ action: 'extractTopPageMedia' }, tabSender, 'ext-id'),
  true
);
assert.strictEqual(
  sec.validateBackgroundMessage({ action: 'extractTopPageMedia', tabId: 12 }, popupSender, 'ext-id'),
  true
);

// Item 16 Part 2: Magnet sendOverlayMedia allowed
const magnet = 'magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567&dn=Ubuntu';
assert.strictEqual(sec.normalizeMagnetUrl(magnet), magnet);
assert.strictEqual(
  sec.validateBackgroundMessage({
    action: 'sendOverlayMedia',
    url: magnet,
    type: '🧲 Magnet P2P',
    kind: 'media',
    destination: 'queue',
    fallbackReferer: '',
    pageUrl: 'https://releases.ubuntu.com/'
  }, tabSender, 'ext-id'),
  true
);

// Items 12 & 15: content.js checks
const contentSrc = fs.readFileSync(path.join(extDir, 'content.js'), 'utf8');
assert(!contentSrc.includes('getUrlExtension('), 'content.js must not call undefined getUrlExtension');
assert(!contentSrc.includes('SUBTITLE_EXTENSIONS'), 'content.js must not reference undefined SUBTITLE_EXTENSIONS');
assert(contentSrc.includes('SUBTITLE_MEDIA_EXTENSIONS.has(ext)'), 'content.js must use SUBTITLE_MEDIA_EXTENSIONS');
assert(contentSrc.includes('if (item.isBlob || item.isStream) return;'), 'content.js must preserve blob/stream types');
assert(contentSrc.includes('globalThis.markInternalProbedSubtitleUrl = markInternalProbedSubtitleUrl;'), 'content.js must expose markInternalProbedSubtitleUrl');
assert(!contentSrc.includes('cleanA.endsWith(cleanB)'), 'content.js must not use loose suffix matching for subtitle URLs');

// Items 13 & 16 Part 1: overlay.js checks
const overlaySrc = fs.readFileSync(path.join(extDir, 'overlay.js'), 'utf8');
assert(!overlaySrc.includes('showToast('), 'overlay.js must not call undefined showToast');
assert(!overlaySrc.includes('interceptDownloads'), 'overlay.js must use enableDownloadIntercept');
assert(overlaySrc.includes('enableDownloadIntercept: true'), 'overlay.js must read enableDownloadIntercept');
assert(overlaySrc.includes('dedupeMediaItems(pageData.subtitles, true)'), 'overlay.js must deduplicate page subtitles');
assert(overlaySrc.includes('let activeBadgeAssigned = false;'), 'overlay.js must assign active badge to at most one subtitle');
assert(!overlaySrc.includes('cleanA.endsWith(cleanB)'), 'overlay.js must not use loose suffix matching for subtitle URLs');

const popupSrc = fs.readFileSync(path.join(extDir, 'popup.js'), 'utf8');
assert(popupSrc.includes('let activeBadgeAssigned = false;'), 'popup.js must assign active badge to at most one subtitle');
assert(!popupSrc.includes('cleanA.endsWith(cleanB)'), 'popup.js must not use loose suffix matching for subtitle URLs');
console.log('NODE_EXTENSION_CHECKS_OK');
"""
        proc = subprocess.run(
            ["node", "-e", node_script],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)
        self.assertIn("NODE_EXTENSION_CHECKS_OK", proc.stdout)

    def test_preview_rect_direct_sync_and_scroll_tracking(self):
        engine = FullDummyEngine()
        engine.ffplay_hwnd = 43210
        fake_user32 = MagicMock()
        engine.get_preview_user32 = MagicMock(return_value=(fake_user32, None))

        resp = engine.handle_gui_action({
            "action": "sync_preview_rect",
            "data": {"rect": {"x": 28, "y": 410, "width": 180, "height": 112, "hidden": False}},
        })
        self.assertEqual(resp, {"ok": True, "preview_hwnd": 43210})
        fake_user32.MoveWindow.assert_called_with(43210, 28, 410, 180, 112, True)

        resp_hidden = engine.handle_gui_action({
            "action": "sync_preview_rect",
            "data": {"rect": {"x": 28, "y": 410, "width": 180, "height": 112, "hidden": True}},
        })
        self.assertEqual(resp_hidden, {"ok": True, "preview_hwnd": 43210})
        fake_user32.MoveWindow.assert_called_with(43210, -10000, -10000, 10, 10, True)

        with patch.dict(sys.modules, {"webview": MagicMock()}), \
             patch("startup_metrics.configure"), \
             patch("startup_metrics.mark"):
            import run_gui

        api = run_gui.BridgeApi(None, None)
        api._preview_hwnd = 54321
        api._schedule_backend_rect_sync = MagicMock()
        with patch.object(api, "_resolve_preview_hwnd", return_value=54321), \
             patch.object(run_gui, "ctypes") as mock_ctypes:
            res = api.sync_preview_rect({"x": 30, "y": 380, "width": 180, "height": 112})
            self.assertTrue(res["ok"])
            if sys.platform == "win32":
                self.assertTrue(res["direct"])
                mock_ctypes.windll.user32.MoveWindow.assert_called_once_with(
                    54321, 30, 380, 180, 112, True
                )
            api._schedule_backend_rect_sync.assert_called_once()

        app_js_path = os.path.join(PROJECT_ROOT, "ui", "app.js")
        with open(app_js_path, encoding="utf-8") as fh:
            app_js = fh.read()
        self.assertIn("window.pywebview.api.sync_preview_rect", app_js)
        self.assertNotIn("triggerAction('sync_preview_rect'", app_js)

    def test_real_video_and_audio_formats_all_url_types(self):
        engine = FullDummyEngine()
        engine.m3u8_variant_urls = {}
        engine.m3u8_audio_urls = {}
        engine.m3u8_variant_heights = {}
        engine.video_only_format_ids = set()
        engine.direct_formats_inspected = False

        # 1. YouTube / MPD formats with multiple codecs at same height & non-numeric audio IDs
        ytdlp_sample = {
            "formats": [
                {"format_id": "137", "vcodec": "avc1.640028", "acodec": "none", "height": 1080, "width": 1920, "ext": "mp4", "filesize": 100 * 1024 * 1024, "vbr": 4200},
                {"format_id": "248", "vcodec": "vp9", "acodec": "none", "height": 1080, "width": 1920, "ext": "webm", "filesize": 80 * 1024 * 1024, "vbr": 3100},
                {"format_id": "22", "vcodec": "avc1.64001F", "acodec": "mp4a.40.2", "height": 720, "width": 1280, "ext": "mp4", "filesize": 40 * 1024 * 1024, "tbr": 1500},
                {"format_id": "251-drc", "vcodec": "none", "acodec": "opus", "ext": "webm", "abr": 160, "filesize": 12 * 1024 * 1024, "language": "en"},
                {"format_id": "dash_audio_1", "vcodec": "none", "acodec": "mp4a.40.2", "ext": "m4a", "abr": 128, "filesize": 10 * 1024 * 1024, "language": "ar"},
            ]
        }
        fake_proc = MagicMock()
        fake_proc.returncode = 0
        fake_proc.communicate.return_value = (json.dumps(ytdlp_sample), "")
        with patch("engine_modules.analysis.subprocess.Popen", return_value=fake_proc):
            v_list, a_list = engine.get_formats_json("https://www.youtube.com/watch?v=test")

        self.assertEqual(len(v_list), 3)
        self.assertTrue(any(item.startswith("137: 1080p MP4 [AVC1]") for item in v_list))
        self.assertTrue(any(item.startswith("248: 1080p WEBM [VP9]") for item in v_list))
        self.assertTrue(any(item.startswith("22: 720p MP4 [AVC1+MP4A]") for item in v_list))
        self.assertIn("137", engine.video_only_format_ids)
        self.assertIn("248", engine.video_only_format_ids)
        self.assertNotIn("22", engine.video_only_format_ids)
        self.assertEqual(len(a_list), 2)
        self.assertTrue(a_list[0].startswith("251-drc: OPUS 160kbps WEBM [en]"))
        self.assertTrue(a_list[1].startswith("dash_audio_1: MP4A 128kbps M4A [ar]"))

        # 2. M3U8 analysis enables both Video and Audio dropdowns and buttons with real streams
        m3u8_master = (
            "#EXTM3U\n"
            '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="English",LANGUAGE="en",CHANNELS="2",URI="audio_en.m3u8"\n'
            '#EXT-X-STREAM-INF:BANDWIDTH=3100000,RESOLUTION=1920x1080,CODECS="avc1.640028,mp4a.40.2"\n'
            "v1080.m3u8\n"
        )
        ffprobe_m3u8 = {
            "format": {"duration": "120.0"},
            "streams": [
                {"codec_type": "video", "codec_name": "h264", "width": 1920, "height": 1080, "bit_rate": "3100000"},
                {"codec_type": "audio", "codec_name": "aac", "bit_rate": "128000", "sample_rate": "48000", "channels": 2, "tags": {"language": "eng"}},
            ],
        }
        fake_resp = MagicMock(status_code=200, text=m3u8_master)
        fake_probe = MagicMock(returncode=0)
        fake_probe.communicate.return_value = (json.dumps(ffprobe_m3u8), "")

        class SyncThread:
            def __init__(self, target=None, args=(), kwargs=None, daemon=None):
                self.target = target
                self.args = args
                self.kwargs = kwargs or {}

            def start(self):
                if self.target:
                    self.target(*self.args, **self.kwargs)

        engine.start_stream_snapshot = MagicMock()
        engine.start_manifest_size_estimate = MagicMock()
        engine.current_analysis_url = "https://hls.example.com/master.m3u8"
        engine.analysis_id = 5
        engine.state = "ANALYZING"

        with patch("engine_modules.analysis.threading.Thread", SyncThread), \
             patch("engine_modules.analysis.requests.get", return_value=fake_resp), \
             patch("engine_modules.analysis.subprocess.Popen", return_value=fake_probe):
            engine.analyze_m3u8("https://hls.example.com/master.m3u8", 5, "", [])

        for _, cb in list(engine.window.scheduled):
            cb()
        engine.window.scheduled.clear()

        snap_m3u8 = engine.app_state.snapshot()
        self.assertTrue(snap_m3u8["video_formats_enabled"])
        self.assertTrue(snap_m3u8["audio_formats_enabled"])
        self.assertTrue(snap_m3u8["download_video_enabled"])
        self.assertTrue(snap_m3u8["download_audio_enabled"])
        self.assertTrue(any("hls_1080:" in v for v in snap_m3u8["video_formats"]))
        self.assertTrue(any("hls_audio_1:" in a for a in snap_m3u8["audio_formats"]))
        self.assertTrue(any("extract_stream_0: AAC 128kbps 48kHz 2ch [eng]" in a for a in snap_m3u8["audio_formats"]))

        # 3. Direct Media (MP4) inspection populates real video & audio streams and enables both buttons
        ffprobe_mp4 = {
            "format": {"duration": "300.0", "size": str(50 * 1024 * 1024), "bit_rate": "1400000"},
            "streams": [
                {"codec_type": "video", "codec_name": "h264", "width": 1280, "height": 720, "bit_rate": "1200000"},
                {"codec_type": "audio", "codec_name": "aac", "bit_rate": "192000", "sample_rate": "48000", "channels": 2, "tags": {"language": "ara"}},
            ],
        }
        fake_mp4_probe = MagicMock(returncode=0)
        fake_mp4_probe.communicate.return_value = (json.dumps(ffprobe_mp4), "")
        engine.current_analysis_url = "https://cdn.example.com/movie.mp4"
        engine.analysis_id = 6
        engine.state = "ANALYZING"

        with patch("engine_modules.analysis.threading.Thread", SyncThread), \
             patch("engine_modules.analysis.subprocess.Popen", return_value=fake_mp4_probe):
            engine.start_direct_media_inspection("https://cdn.example.com/movie.mp4", 6, "")

        for _, cb in list(engine.window.scheduled):
            cb()
        engine.window.scheduled.clear()

        snap_mp4 = engine.app_state.snapshot()
        self.assertTrue(snap_mp4["video_formats_enabled"])
        self.assertTrue(snap_mp4["audio_formats_enabled"])
        self.assertTrue(snap_mp4["download_video_enabled"])
        self.assertTrue(snap_mp4["download_audio_enabled"])
        self.assertTrue(snap_mp4["video_formats"][0].startswith("direct_video_0: 720p MP4 [H264]"))
        self.assertTrue(snap_mp4["audio_formats"][0].startswith("extract_stream_0: AAC 192kbps 48kHz 2ch [ara]"))

        # 4. Verify download_selected_video_format and download_selected_audio_format dispatch accurately
        engine.download_worker = MagicMock()
        engine.url_entry.delete("1.0", "end")
        engine.url_entry.insert(0, "https://www.youtube.com/watch?v=test")
        engine.folder_var.set("C:/Downloads")
        engine.is_direct_media = False
        engine.is_m3u8 = False
        engine.video_only_format_ids = {"137"}
        engine.video_format_var.set("137: 1080p MP4 [AVC1] (100.00MB)")
        engine.audio_format_var.set("251-drc: OPUS 160kbps WEBM [en]")

        with patch("engine_modules.downloader.threading.Thread", SyncThread):
            engine.download_selected_video_format()
            self.assertEqual(engine.download_worker.call_args[0][2], "137+251-drc/137+bestaudio/137")

            engine.download_worker.reset_mock()
            engine.download_selected_audio_format()
            self.assertEqual(engine.download_worker.call_args[0][2], "251-drc")

            engine.download_worker.reset_mock()
            engine.audio_format_var.set("extract_mp3: MP3 (High Quality Audio)")
            engine.download_selected_audio_format()
            self.assertEqual(engine.download_worker.call_args[0][2], "bestaudio/best")
            self.assertEqual(
                engine.download_worker.call_args[1]["extra_ytdlp_args"],
                ["-x", "--audio-format", "mp3", "--audio-quality", "0"],
            )

    def test_parallel_m3u8_prefers_requested_formats_and_uses_fallback_selectors(self):
        engine = FullDummyEngine()
        engine.find_executable = MagicMock(return_value="C:/fake/yt-dlp.exe")

        payload_with_requested = {
            "requested_formats": [
                {"format_id": "8365", "vcodec": "avc1.640028", "acodec": "none", "height": 1632, "width": 3840},
                {"format_id": "audio_aac-ENG__5.1_", "vcodec": "none", "acodec": "mp4a.40.2", "resolution": "audio only"},
            ],
            "formats": [
                {"format_id": "8365", "vcodec": "avc1.640028", "acodec": "none", "height": 1632, "width": 3840},
                {"format_id": "audio_other", "vcodec": "none", "acodec": "mp4a.40.2", "resolution": "audio only", "abr": 999},
                {"format_id": "audio_aac-ENG__5.1_", "vcodec": "none", "acodec": "mp4a.40.2", "resolution": "audio only", "abr": 192},
            ],
        }
        fake_proc = MagicMock()
        fake_proc.stdout = io.StringIO(json.dumps(payload_with_requested))
        fake_proc.stderr = io.StringIO("")
        fake_proc.poll.return_value = 0
        fake_proc.returncode = 0

        with patch("engine_modules.downloader.subprocess.Popen", return_value=fake_proc):
            vid, aud = engine.get_fragmented_stream_format_ids("https://cdn.example.com/40063990.m3u8", [])
        self.assertEqual((vid, aud), ("8365", "audio_aac-ENG__5.1_"))

        # Without requested_formats, falls back to formats selection
        payload_without_requested = {"formats": payload_with_requested["formats"]}
        fake_proc2 = MagicMock()
        fake_proc2.stdout = io.StringIO(json.dumps(payload_without_requested))
        fake_proc2.stderr = io.StringIO("")
        fake_proc2.poll.return_value = 0
        fake_proc2.returncode = 0

        with patch("engine_modules.downloader.subprocess.Popen", return_value=fake_proc2):
            vid2, aud2 = engine.get_fragmented_stream_format_ids("https://cdn.example.com/40063990.m3u8", [])
        self.assertEqual((vid2, aud2), ("8365", "audio_other"))

        # Parallel download passes fallback selectors to yt-dlp (-f <id>/bestvideo and <id>/bestaudio)
        engine.progress_update_lock = threading.Lock()
        engine.last_progress_update = {}
        engine.last_download_log_update = {}
        engine.reset_progress = MagicMock()
        engine.update_progress = MagicMock()
        engine.parse_ytdlp_output = MagicMock(return_value=False)
        captured_cmds = []

        def fake_popen(cmd, **kwargs):
            captured_cmds.append(cmd)
            proc = MagicMock()
            proc.stdout = io.StringIO("")
            proc.returncode = 1
            proc.wait.return_value = 1
            return proc

        with tempfile.TemporaryDirectory() as tmpdir, \
             patch("engine_modules.downloader.subprocess.Popen", side_effect=fake_popen):
            engine.download_video_and_audio_parallel(
                "https://cdn.example.com/40063990.m3u8",
                tmpdir,
                "8365",
                "audio_aac-ENG__5.1_",
                [],
                adaptive_total_connections=8,
            )

        self.assertEqual(len(captured_cmds), 2)
        video_cmd, audio_cmd = captured_cmds
        self.assertEqual(video_cmd[video_cmd.index("-f") + 1], "8365/bestvideo")
        self.assertEqual(audio_cmd[audio_cmd.index("-f") + 1], "audio_aac-ENG__5.1_/bestaudio")

    def test_parallel_m3u8_uses_8_video_and_4_audio_within_max_connections(self):
        from adaptive_download import AdaptiveConnectionStore, ConnectionPlan

        def run_parallel_and_get_conns(max_conns, plan=None):
            engine = FullDummyEngine()
            engine.find_executable = MagicMock(return_value="C:/fake/yt-dlp.exe")
            engine.adaptive_connections = AdaptiveConnectionStore({"max_connections": max_conns})
            if plan is not None:
                engine.adaptive_connections.initial_plan = MagicMock(return_value=plan)
            engine.progress_update_lock = threading.Lock()
            engine.last_progress_update = {}
            engine.last_download_log_update = {}
            engine.reset_progress = MagicMock()
            engine.update_progress = MagicMock()
            engine.parse_ytdlp_output = MagicMock(return_value=False)
            captured = []

            def fake_popen(cmd, **kwargs):
                captured.append(cmd)
                proc = MagicMock()
                proc.stdout = io.StringIO("")
                proc.returncode = 1
                proc.wait.return_value = 1
                return proc

            with tempfile.TemporaryDirectory() as tmpdir, \
                 patch("engine_modules.downloader.subprocess.Popen", side_effect=fake_popen):
                engine.download_video_and_audio_parallel(
                    "https://cdn.example.com/40063990.m3u8",
                    tmpdir,
                    "8365",
                    "audio_aac-ENG__5.1_",
                    [],
                )
            v_cmd, a_cmd = captured
            return (
                int(v_cmd[v_cmd.index("--concurrent-fragments") + 1]),
                int(a_cmd[a_cmd.index("--concurrent-fragments") + 1]),
            )

        # Open host with max_connections=16 -> 8 video + 4 audio (12 total)
        self.assertEqual(run_parallel_and_get_conns(16), (8, 4))

        # Lower max_connections=8 -> stays within 8 (5 video + 3 audio)
        self.assertEqual(run_parallel_and_get_conns(8), (5, 3))

        # Restricted host -> does not expand beyond restricted plan
        restricted_plan = ConnectionPlan(
            host="cdn.example.com",
            connections=4,
            source="known-profile",
            rate_limit_mib=2,
        )
        self.assertEqual(run_parallel_and_get_conns(16, plan=restricted_plan), (3, 1))

    def test_inspect_m3u8_master_playlist_and_subtitle_language_scoping(self):
        from media_context import MediaContext

        engine = FullDummyEngine()
        ctx = MediaContext.from_bridge_payload({
            "contextVersion": 2,
            "kind": "media",
            "media": {
                "url": "https://media.punkflix.net/s/d10f632de805a31b/index.m3u8?t=1&s=2",
                "referer": "https://player.cinezo.live/",
                "headers": {"Origin": "https://player.cinezo.live"},
            },
        })
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.text = (
            "#EXTM3U\n"
            "#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID=\"a\",NAME=\"English\",URI=\"2b3a27f8a898.m3u8\"\n"
            "#EXT-X-STREAM-INF:BANDWIDTH=8000000,RESOLUTION=3840x2160,AUDIO=\"a\"\n"
            "28227d7ecd84.m3u8\n"
        )
        with patch("engine_modules.bridge_queue.requests.get", return_value=fake_resp):
            res = engine.inspect_browser_media_context(ctx)
        self.assertEqual(res, {"ok": True, "type": "📋 Master Playlist", "quality": "2160p"})

        base_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "Browser-Media-Extractor2")
        with open(os.path.join(base_dir, "background.js"), encoding="utf-8") as f:
            bg_src = f.read()
        with open(os.path.join(base_dir, "overlay.js"), encoding="utf-8") as f:
            ov_src = f.read()
        with open(os.path.join(base_dir, "popup.js"), encoding="utf-8") as f:
            pop_src = f.read()
        with open(os.path.join(base_dir, "content.js"), encoding="utf-8") as f:
            cnt_src = f.read()

        self.assertIn("promoteDirectoryMasterPlaylists", bg_src)
        self.assertIn("fromPageNetwork", bg_src)
        self.assertNotIn("lowerUrl.includes('/en/')", ov_src)
        self.assertNotIn("lowerUrl.includes('/en/')", pop_src)
        self.assertNotIn("lowerUrl.includes('/en/')", cnt_src)
        self.assertIn("normalizeCustomSubtitleFilename", ov_src)
        self.assertIn("Rename & Save as SRT", ov_src)
        self.assertIn("normalizeCustomSubtitleFilename", pop_src)
        self.assertIn("addRenameSaveSubtitleButton", pop_src)
        self.assertIn("Rename & Save as SRT", pop_src)

    def test_part1_multi_site_audit_engine_proxied_urls_mpd_and_default_audio(self):
        engine = FullDummyEngine()

        # 1. Proxied & tar-wrapped M3U8 / MPD URLs recognized by engine
        sadie_m3u8 = "https://proxy1.flikhub.net/api?url=https%3A%2F%2Fimg1.hscow.com%2Fhls%2Findex_287.m3u8&token=abc"
        rumble_m3u8 = "https://1a-1791.com/video/s8/2/A/b/C/D/AbCD.caa.rec.tar?r_file=chunklist.m3u8&r_type=application%2Fvnd.apple.mpegurl&r_range=100-500"
        zendaya_mpd = "https://proxy.yenime.net/manifest.mpd?url=https%3A%2F%2Fcdn.example.com%2Fdash%2Fmanifest.mpd"
        proxied_mpd = "https://proxy.example.com/stream?manifest=https%3A%2F%2Fcdn.example.com%2Fvideo.mpd"
        tracking_gif = "https://pixel.quantserve.com/pixel/p-test.gif?mu=https%3A%2F%2Fcdn.example.com%2Fmaster.m3u8"

        self.assertTrue(engine.is_m3u8_stream_url(sadie_m3u8))
        self.assertTrue(engine.is_m3u8_stream_url(rumble_m3u8))
        self.assertTrue(engine.is_manifest_stream_url(sadie_m3u8))
        self.assertTrue(engine.is_mpd_stream_url(zendaya_mpd))
        self.assertTrue(engine.is_mpd_stream_url(proxied_mpd))
        self.assertTrue(engine.is_manifest_stream_url(proxied_mpd))
        self.assertFalse(engine.is_m3u8_stream_url(tracking_gif))
        self.assertFalse(engine.is_manifest_stream_url(tracking_gif))

        # 2. inspect_browser_media_context inspects proxied M3U8 and MPD manifests directly
        ctx_proxied_m3u8 = MediaContext.from_bridge_payload({
            "contextVersion": 2,
            "kind": "media",
            "media": {
                "url": sadie_m3u8,
                "referer": "https://player.cinezo.live/",
            },
        })
        fake_m3u8_resp = MagicMock()
        fake_m3u8_resp.status_code = 200
        fake_m3u8_resp.text = (
            "#EXTM3U\n"
            "#EXT-X-STREAM-INF:BANDWIDTH=4500000,RESOLUTION=1920x1080\n"
            "https://proxy1.flikhub.net/api?url=https%3A%2F%2Fimg1.hscow.com%2Fhls%2F1080.m3u8\n"
        )
        with patch("engine_modules.bridge_queue.requests.get", return_value=fake_m3u8_resp):
            res_m3u8 = engine.inspect_browser_media_context(ctx_proxied_m3u8)
        self.assertEqual(res_m3u8, {"ok": True, "type": "📋 Master Playlist", "quality": "1080p"})

        ctx_mpd = MediaContext.from_bridge_payload({
            "contextVersion": 2,
            "kind": "media",
            "media": {
                "url": zendaya_mpd,
                "referer": "https://player.cinezo.live/",
            },
        })
        fake_mpd_resp = MagicMock()
        fake_mpd_resp.status_code = 200
        fake_mpd_resp.text = (
            '<?xml version="1.0"?>'
            '<MPD xmlns="urn:mpeg:dash:schema:mpd:2011">'
            '<Period>'
            '<AdaptationSet mimeType="video/mp4"><Representation width="1920" height="1080"/></AdaptationSet>'
            '<AdaptationSet mimeType="audio/mp4"><Representation audioSamplingRate="48000"/></AdaptationSet>'
            '</Period></MPD>'
        )
        with patch("engine_modules.bridge_queue.requests.get", return_value=fake_mpd_resp):
            res_mpd = engine.inspect_browser_media_context(ctx_mpd)
        self.assertEqual(res_mpd, {"ok": True, "type": "🎬 Video + Audio", "quality": "1080p"})

        # 3. Default audio track priority when bitrates are tied (0) in get_fragmented_stream_format_ids
        engine.find_executable = MagicMock(return_value="C:/fake/yt-dlp.exe")
        tied_audio_payload = {
            "formats": [
                {"format_id": "v1080", "vcodec": "avc1", "acodec": "none", "height": 1080, "width": 1920},
                {"format_id": "audio-es", "vcodec": "none", "acodec": "mp4a", "resolution": "audio only", "abr": 0, "preference": -10},
                {"format_id": "audio-en-default", "vcodec": "none", "acodec": "mp4a", "resolution": "audio only", "abr": 0, "preference": -1},
            ],
        }
        fake_proc = MagicMock()
        fake_proc.stdout = io.StringIO(json.dumps(tied_audio_payload))
        fake_proc.stderr = io.StringIO("")
        fake_proc.poll.return_value = 0
        fake_proc.returncode = 0
        with patch("engine_modules.downloader.subprocess.Popen", return_value=fake_proc):
            vid_id, aud_id = engine.get_fragmented_stream_format_ids(sadie_m3u8, [])
        self.assertEqual((vid_id, aud_id), ("v1080", "audio-en-default"))

    def test_part1_multi_site_audit_javascript_runtime_verification(self):
        base_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "Browser-Media-Extractor2")
        node_script = r"""
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const baseDir = process.argv[1];
const secCode = fs.readFileSync(path.join(baseDir, 'security.js'), 'utf8');
const bgCode = fs.readFileSync(path.join(baseDir, 'background.js'), 'utf8');

const makeChromeMock = () => new Proxy(function() {}, {
    get: (_target, prop) => {
        if (prop === 'lastError') return null;
        return makeChromeMock();
    },
    apply: () => undefined,
});

const bgSandbox = {
    importScripts: () => {},
    URL,
    URLSearchParams,
    Set,
    Map,
    RegExp,
    Promise,
    AbortSignal: { timeout: () => ({}) },
    fetch: async () => ({ ok: false }),
    console,
    setTimeout,
    clearTimeout,
    chrome: makeChromeMock(),
};
bgSandbox.self = bgSandbox;
vm.createContext(bgSandbox);
vm.runInContext(secCode, bgSandbox);
vm.runInContext(bgCode, bgSandbox);

// 1. Proxied & tar-wrapped extensions
const sadieUrl = 'https://proxy1.flikhub.net/api?url=https%3A%2F%2Fimg1.hscow.com%2Fhls%2Findex_287.m3u8&token=xyz';
const sadieSeg = 'https://proxy1.flikhub.net/api?url=https%3A%2F%2Fimg1.hscow.com%2Fhls%2Fseg_001.m3u8&token=xyz';
const rumbleTar = 'https://1a-1791.com/video/s8/2/A/b/C/D/AbCD.caa.rec.tar?r_file=chunklist.m3u8&r_type=application%2Fvnd.apple.mpegurl&r_range=100-500';
const rumbleTs = 'https://1a-1791.com/video/s8/2/A/b/C/D/AbCD.caa.rec.tar?r_file=media-1.ts&r_type=video%2FMP2T&r_range=501-999';
const okDash = 'https://vkuser.net/?id=111&ct=6&expires=999';
const okAudioSeg = 'https://vkuser.net/?id=111&ct=4&bytes=0-100000&expires=999';
const pingGif = 'https://pixel.quantserve.com/pixel/p-123.gif?mu=https%3A%2F%2Fcdn.example.com%2Fmaster.m3u8';
const disguisedTs = 'https://cdn.anime-kai.to/seg/001.ts.jpg';
const initMp4 = 'https://vod.dmcdn.net/sec/video/init.mp4';
const isMp4 = 'https://dash.akamaized.net/envivio/EnvivioDash3/IS.mp4';
const rangeMp4 = 'https://peertube.example.org/static/streaming-playlists/hls/video-1080p-fragmented.mp4?range=0-1200';
const spriteVtt1 = 'https://1a-1791.com/video/AbCD.rec.mp4?vtt=vtt.vtt';
const spriteVtt2 = 'https://cdn.odysee.com/video/thumbnails.vtt';
const realSubVtt = 'https://subs5.strem.io/en/download/subencoding-stremio-utf8/src-api/file/1962659701.vtt';

if (bgSandbox.getUrlExtension(sadieUrl) !== 'm3u8') throw new Error('sadieUrl ext failed');
if (bgSandbox.getUrlExtension(rumbleTar) !== 'm3u8') throw new Error('rumbleTar ext failed');
if (bgSandbox.getUrlExtension(pingGif) !== 'gif') throw new Error('pingGif ext failed');

// 2. normalizeMediaUrl preserves distinct proxy targets while stripping volatile tokens
if (bgSandbox.normalizeMediaUrl(sadieUrl) === bgSandbox.normalizeMediaUrl(sadieSeg)) {
    throw new Error('normalizeMediaUrl collided on distinct proxy url params');
}
const sadieUrlToken2 = 'https://proxy1.flikhub.net/api?url=https%3A%2F%2Fimg1.hscow.com%2Fhls%2Findex_287.m3u8&token=different';
if (bgSandbox.normalizeMediaUrl(sadieUrl) !== bgSandbox.normalizeMediaUrl(sadieUrlToken2)) {
    throw new Error('normalizeMediaUrl failed to deduplicate volatile token');
}

// 3. Segment & false-positive rejection
for (const badUrl of [rumbleTs, okAudioSeg, disguisedTs, initMp4, isMp4, rangeMp4]) {
    if (!bgSandbox.isSegmentUrl(badUrl)) {
        throw new Error('isSegmentUrl failed to reject: ' + badUrl);
    }
}
for (const goodUrl of [sadieUrl, rumbleTar, okDash]) {
    if (bgSandbox.isSegmentUrl(goodUrl)) {
        throw new Error('isSegmentUrl falsely rejected: ' + goodUrl);
    }
}
if (!bgSandbox.isThumbnailSubtitleUrl(spriteVtt1) || !bgSandbox.isThumbnailSubtitleUrl(spriteVtt2)) {
    throw new Error('isThumbnailSubtitleUrl failed on sprite VTT');
}
if (bgSandbox.isThumbnailSubtitleUrl(realSubVtt)) {
    throw new Error('isThumbnailSubtitleUrl falsely rejected real subtitle');
}

// 4. Content-Type validation (reject XML ad responses on .m3u8 URLs, classify extensionless DASH)
if (bgSandbox.classifyMediaType('application/xml', 'm3u8', 'https://dmxleo.dailymotion.com/cdn/manifest/video/x1.m3u8') !== null) {
    throw new Error('classifyMediaType failed to reject XML ad on .m3u8 URL');
}
if (bgSandbox.classifyMediaType('application/dash+xml', '', okDash) !== '🎬 Video + Audio') {
    throw new Error('classifyMediaType failed on extensionless DASH');
}

// 5. In-manifest #EXT-X-MEDIA:TYPE=SUBTITLES extraction during analyzeManifests
(async () => {
    const sessionStore = {};
    bgSandbox.chrome = {
        ...bgSandbox.chrome,
        storage: {
            session: {
                get: (key, cb) => cb({ [key]: sessionStore[key] || {} }),
                set: (obj, cb) => { Object.assign(sessionStore, obj); if (cb) cb(); },
            },
            local: {
                get: (_k, cb) => { if (cb) cb({}); },
                set: (_o, cb) => { if (cb) cb(); },
            },
        },
        tabs: { sendMessage: () => {} },
    };
    bgSandbox.fetch = async (url) => ({
        ok: true,
        status: 200,
        headers: { get: (h) => (h.toLowerCase() === 'content-type' ? 'application/vnd.apple.mpegurl' : '') },
        text: async () => [
            '#EXTM3U',
            '#EXT-X-MEDIA:TYPE=SUBTITLES,GROUP-ID="subs",NAME="Arabic",LANGUAGE="ar",DEFAULT=YES,URI="subs/arabic.vtt"',
            '#EXT-X-STREAM-INF:BANDWIDTH=3000000,RESOLUTION=1920x1080,SUBTITLES="subs"',
            'video_1080.m3u8'
        ].join('\n'),
    });

    const analyzed = await bgSandbox.analyzeManifests([
        { url: 'https://cdn.example.com/hls/master.m3u8', type: '❓ Unknown', quality: '', referer: 'https://player.cinezo.live/' }
    ], 77);
    if (!analyzed || !analyzed[0] || analyzed[0].type !== '📋 Master Playlist' || analyzed[0].quality !== '1080p') {
        throw new Error('analyzeManifests failed master classification: ' + JSON.stringify(analyzed));
    }
    const savedTab = sessionStore['captured_media_urls_77'] || {};
    const savedUrls = savedTab.mediaUrls || [];
    const savedSub = savedUrls.find(u => u.url === 'https://cdn.example.com/hls/subs/arabic.vtt');
    if (!savedSub || !String(savedSub.type).includes('Arabic')) {
        throw new Error('analyzeManifests failed to extract #EXT-X-MEDIA:TYPE=SUBTITLES: ' + JSON.stringify(savedUrls));
    }
    console.log('ALL_JS_CHECKS_PASSED');
})().catch(err => {
    console.error(err);
    process.exit(1);
});
"""
        proc = subprocess.run(
            ["node", "-e", node_script, base_dir],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"Node verification failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}")
        self.assertIn("ALL_JS_CHECKS_PASSED", proc.stdout)

    def test_part2_fmhy_audit_engine_and_js_runtime_verification(self):
        engine = FullDummyEngine()

        # 1. Disguised M3U8 (.txt, .m3u8.png, /m3u8) and DRM path detection in Python engine
        aniembed_txt_m3u8 = "https://cdnx.aniwatchtv.site/uwu/v1/master.txt"
        rivestream_png_m3u8 = (
            "https://cors.corsflix.net/m3u8?url=https%3A%2F%2Fnorway-canary.bigbang.cymru"
            "%2Forigin_tv%2Ftv%2Ftmdb-307106%2FS01E01%2Fvideo_main.m3u8.png%3Fexp%3D123"
        )
        boltdns_drm_mpd = (
            "https://manifest.prod.boltdns.net/manifest/v1/dash/live-baseurl/bccenc/"
            "6416036801001/e9356333/6s/manifest.mpd?fastly_token=xyz"
        )
        fairplay_drm_m3u8 = (
            "https://manifest.prod.boltdns.net/manifest/v1/hls/v5/fairplay/"
            "6416036801001/e9356333/6s/master.m3u8?fastly_token=xyz"
        )

        self.assertTrue(engine.is_m3u8_stream_url(aniembed_txt_m3u8))
        self.assertTrue(engine.is_m3u8_stream_url(rivestream_png_m3u8))
        self.assertTrue(engine.is_mpd_stream_url(boltdns_drm_mpd))
        self.assertTrue(engine.is_drm_protected_stream_url(boltdns_drm_mpd))
        self.assertTrue(engine.is_drm_protected_stream_url(fairplay_drm_m3u8))
        self.assertTrue(engine.is_drm_protected_stream_url("https://cdn.example.com/manifest.mpd", "<MPD><ContentProtection/></MPD>"))
        self.assertFalse(engine.is_drm_protected_stream_url("https://cdn.example.com/clean/master.m3u8", "#EXTM3U\n#EXT-X-VERSION:3"))

        # 2. ASS / SSA and TTML / DFXP conversion to standard SRT in Python engine
        sample_ass = (
            "[Script Info]\n"
            "Title: Overgeared Ep 9\n"
            "ScriptType: v4.00+\n\n"
            "[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            "Dialogue: 0,0:00:01.20,0:00:04.50,Default,,0,0,0,,{\\an8\\pos(192,220)}Hello, Grid!\\NWelcome back.\n"
            "Dialogue: 0,0:00:05.00,0:00:08.05,Default,,0,0,0,,{\\i1}Second line here.{\\i0}\n"
        )
        converted_ass = engine.convert_vtt_to_srt(sample_ass)
        self.assertIn("1\n00:00:01,200 --> 00:00:04,500\nHello, Grid!\nWelcome back.", converted_ass)
        self.assertIn("2\n00:00:05,000 --> 00:00:08,050\nSecond line here.", converted_ass)
        self.assertNotIn("{\\an8", converted_ass)

        sample_ttml = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<tt xmlns="http://www.w3.org/ns/ttml"><body><div>'
            '<p begin="00:00:10.100" end="00:00:12.900">First TTML line<br/>Line two</p>'
            '</div></body></tt>'
        )
        converted_ttml = engine.convert_vtt_to_srt(sample_ttml)
        self.assertIn("1\n00:00:10,100 --> 00:00:12,900\nFirst TTML line\nLine two", converted_ttml)

        # 3. JavaScript runtime verification of Part 2 patterns across background.js & content.js
        base_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "Browser-Media-Extractor2")
        node_script = r"""
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const baseDir = process.argv[1];
const secCode = fs.readFileSync(path.join(baseDir, 'security.js'), 'utf8');
const bgCode = fs.readFileSync(path.join(baseDir, 'background.js'), 'utf8');

const makeChromeMock = () => new Proxy(function() {}, {
    get: (_target, prop) => {
        if (prop === 'lastError') return null;
        return makeChromeMock();
    },
    apply: () => undefined,
});

const bgSandbox = {
    importScripts: () => {},
    URL,
    URLSearchParams,
    Set,
    Map,
    RegExp,
    Promise,
    AbortSignal: { timeout: () => ({}) },
    fetch: async () => ({ ok: false }),
    console,
    setTimeout,
    clearTimeout,
    atob: (s) => Buffer.from(s, 'base64').toString('binary'),
    chrome: makeChromeMock(),
};
bgSandbox.self = bgSandbox;
vm.createContext(bgSandbox);
vm.runInContext(secCode, bgSandbox);
vm.runInContext(bgCode, bgSandbox);

// Disguised .m3u8.png & .vtt.png via cors.corsflix.net
const riveM3u8 = 'https://cors.corsflix.net/m3u8?url=https%3A%2F%2Fnorway-canary.bigbang.cymru%2Forigin_tv%2Ftv%2Ftmdb-307106%2FS01E01%2Fvideo_main.m3u8.png%3Fexp%3D111&headers=%7B%7D';
const riveAudioM3u8 = 'https://cors.corsflix.net/m3u8?url=https%3A%2F%2Fnorway-canary.bigbang.cymru%2Forigin_tv%2Ftv%2Ftmdb-307106%2FS01E01%2Faudio_english.m3u8.png%3Fexp%3D111&headers=%7B%7D';
const riveSubVtt = 'https://cors.corsflix.net/proxy?url=https%3A%2F%2Fnorway-canary.bigbang.cymru%2Forigin_tv%2Ftv%2Ftmdb-307106%2FS01E01%2Fsubtitles_ar%2Fsub.vtt.png%3Fexp%3D111&headers=%7B%7D';
const riveInitSeg = 'https://cors.corsflix.net/ts?url=https%3A%2F%2Fnorway-canary.bigbang.cymru%2Forigin_tv%2Ftv%2Ftmdb-307106%2FS01E01%2Fvideo_main%2Finit.mp4.png';
const riveM4sSeg = 'https://cors.corsflix.net/ts?url=https%3A%2F%2Fnorway-canary.bigbang.cymru%2Forigin_tv%2Ftv%2Ftmdb-307106%2FS01E01%2Fvideo_main%2F00044.m4s.png';

if (bgSandbox.getUrlExtension(riveM3u8) !== 'm3u8') throw new Error('riveM3u8 ext failed');
if (bgSandbox.getUrlExtension(riveSubVtt) !== 'vtt') throw new Error('riveSubVtt ext failed');
if (bgSandbox.isSegmentUrl(riveM3u8)) throw new Error('riveM3u8 falsely marked as segment');
if (bgSandbox.isSegmentUrl(riveSubVtt)) throw new Error('riveSubVtt falsely marked as segment');
if (bgSandbox.normalizeMediaUrl(riveM3u8) === bgSandbox.normalizeMediaUrl(riveAudioM3u8)) {
    throw new Error('riveM3u8 and riveAudioM3u8 collided in normalizeMediaUrl');
}

// Part 2 false-positive M3U8s & disguised segments
const nfbSpriteM3u8 = 'https://d3acx5b8mnvbua.cloudfront.net/hls/1016010_1028724_DM-16663/320x180_6x6/320x180_6x6.m3u8?Signature=abc';
const nfbVttM3u8 = 'https://d3acx5b8mnvbua.cloudfront.net/hls/1016010_1028724_DM-16663_vtt/cc_en.m3u8?Signature=abc';
const brightcoveInitM4f = 'https://manifest.prod.boltdns.net/manifest/v1/dash/live-baseurl/bccenc/6416036801001/init.m4f?fastly_token=abc';
const brightcoveSeg0 = 'https://manifest.prod.boltdns.net/manifest/v1/dash/live-baseurl/bccenc/6416036801001/3x/segment0?fastly_token=abc';
const flixcloudWebpSeg = 'https://vault-93.deltacdn.site/_v8/93bf9d8e/seg-0-f1-v1-a0.webp';
const flixcloudPngSeg = 'https://vault-93.deltacdn.site/_v8/93bf9d8e/seg-1-f1-v1-a0.png';
const flicxOpaqueSeg = 'https://s.fli.cx/f/TxheAbkyWo6FiDDE123456/qvanhnnapmf4JcLheblrLh0?fx=cors';
const q62BlurhashVtt = 'https://proxy.7movie.ws/thumbnails/0S6YGBHJW4N7Y/0S7D3MC9W4NFP/thumbnails/blurhash/thumbnails.vtt';
const vidyThumbsVtt = 'https://moon.goldenkite.top/vd/abc/thumbs/thumbs.vtt';

for (const bad of [riveInitSeg, riveM4sSeg, nfbSpriteM3u8, nfbVttM3u8, brightcoveInitM4f, brightcoveSeg0, flixcloudWebpSeg, flixcloudPngSeg, flicxOpaqueSeg]) {
    if (!bgSandbox.isSegmentUrl(bad)) {
        throw new Error('Part 2 isSegmentUrl failed to reject: ' + bad);
    }
}
if (!bgSandbox.isThumbnailSubtitleUrl(q62BlurhashVtt) || !bgSandbox.isThumbnailSubtitleUrl(vidyThumbsVtt)) {
    throw new Error('Part 2 isThumbnailSubtitleUrl failed');
}

console.log('PART2_JS_CHECKS_PASSED');
"""
        proc = subprocess.run(
            ["node", "-e", node_script, base_dir],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"Part 2 Node verification failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}")
        self.assertIn("PART2_JS_CHECKS_PASSED", proc.stdout)

    def test_live_e2e_9_bug_fixes(self):
        # --- Bug #6: download_subtitle_direct sends Referer/Origin/User-Agent & extracts proxied .vtt.png filename ---
        engine = FullDummyEngine()
        engine.browser_capture_referer = "https://rivestream.app/watch?type=tv&id=307106"
        engine.browser_capture_headers = {"Origin": "https://rivestream.app"}
        captured_requests = []

        class FakeSubResp:
            status_code = 200
            headers = {"Content-Type": "application/octet-stream"}
            encoding = "utf-8"
            text = "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nHello from proxy!\n"

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def raise_for_status(self):
                return None

        def fake_req_get(url, headers=None, stream=False, timeout=30):
            captured_requests.append((url, dict(headers or {})))
            return FakeSubResp()

        class SyncThread:
            def __init__(self, target=None, daemon=None):
                self.target = target

            def start(self):
                if self.target:
                    self.target()

        with tempfile.TemporaryDirectory() as tmp_dir:
            engine.folder_var.set(tmp_dir)
            rive_sub_url = (
                "https://cors.corsflix.net/proxy?url="
                "https%3A%2F%2Fnorway-canary.bigbang.cymru%2Forigin_tv%2Fsubtitles_ar%2Fsub.vtt.png%3Fexp%3D123"
            )
            with patch("engine_modules.tools_merge.requests.get", side_effect=fake_req_get), \
                 patch("engine_modules.tools_merge.threading.Thread", SyncThread):
                ok = engine.download_subtitle_direct(rive_sub_url)
            self.assertTrue(ok)
            self.assertEqual(len(captured_requests), 1)
            sent_headers = captured_requests[0][1]
            self.assertEqual(sent_headers.get("Referer"), "https://rivestream.app/watch?type=tv&id=307106")
            self.assertEqual(sent_headers.get("Origin"), "https://rivestream.app")
            self.assertIn("Mozilla/5.0", sent_headers.get("User-Agent", ""))
            expected_file = os.path.join(tmp_dir, "sub.srt")
            self.assertTrue(os.path.isfile(expected_file), msg=f"Expected {expected_file}, got {os.listdir(tmp_dir)}")
            with open(expected_file, encoding="utf-8") as fh:
                self.assertIn("00:00:01,000 --> 00:00:03,000", fh.read())

        # --- Bug #7: cancel_task restores download_btn=normal, cancel_btn=disabled, analyze_btn=normal ---
        engine7 = FullDummyEngine()
        engine7.state = "DOWNLOADING"
        engine7.cancel_active_download = lambda: DownloadEngine.cancel_active_download(engine7)
        engine7.pause_download = MagicMock()
        engine7.resume_download_process = MagicMock()
        engine7.download_btn.configure(state="disabled")
        engine7.cancel_btn.configure(state="normal")
        engine7.pause_download_btn.configure(state="normal")
        engine7.analyze_btn.configure(state="disabled")
        DownloadEngine.cancel_task(engine7)
        self.assertEqual(engine7.state, "IDLE")
        self.assertEqual(engine7.download_btn.cget("state"), "normal")
        self.assertEqual(engine7.cancel_btn.cget("state"), "disabled")
        self.assertEqual(engine7.pause_download_btn.cget("state"), "disabled")
        self.assertEqual(engine7.analyze_btn.cget("state"), "normal")

        # --- Bug #8: DRM MPD shows DRM warning & clears stale formats from prior video ---
        engine8 = FullDummyEngine()
        engine8.video_format_option.configure(values=["hls_576_7: Stale Format"], state="normal")
        engine8.video_format_var.set("hls_576_7: Stale Format")
        engine8.audio_format_option.configure(values=["hls_audio_1: Stale Audio"], state="normal")
        engine8.audio_format_var.set("hls_audio_1: Stale Audio")
        drm_mpd_url = (
            "https://manifest.prod.boltdns.net/manifest/v1/dash/live-baseurl/bccenc/"
            "6416036801001/e9356333/6s/manifest.mpd?fastly_token=xyz"
        )
        engine8.url_entry.insert(0, drm_mpd_url)
        with patch("engine_modules.analysis.threading.Thread", SyncThread):
            engine8.analyze_video_info()
        for _, cb in list(engine8.window.scheduled):
            cb()
        self.assertEqual(engine8.video_format_var.get(), "DRM protected")
        self.assertNotIn("hls_576_7", engine8.video_format_var.get())
        self.assertIn(
            ("⚠️ This content is DRM protected and cannot be downloaded.", "warning"),
            engine8.statuses,
        )

        # --- Bug #9: toggle_live_preview recognizes disguised .m3u8.png / .txt and passes allow_unusual_hls_segments=True ---
        engine9 = FullDummyEngine()
        engine9.preview_process = None
        engine9.is_m3u8 = False
        disguised_txt = "https://cdnx.aniwatchtv.site/uwu/v1/master.txt"
        engine9.url_entry.insert(0, disguised_txt)
        engine9.start_preview = MagicMock(return_value=True)
        DownloadEngine.toggle_live_preview(engine9)
        engine9.start_preview.assert_called_once()
        call_args, call_kwargs = engine9.start_preview.call_args
        self.assertEqual(call_args[0], disguised_txt)
        self.assertTrue(call_kwargs.get("allow_unusual_hls_segments"))

        preview_src_path = os.path.join(PROJECT_ROOT, "engine_modules", "preview.py")
        with open(preview_src_path, encoding="utf-8") as fh:
            preview_src = fh.read()
        self.assertIn("for offset in (20, 24, 1):", preview_src)

        # --- Bugs #1-#5: JS runtime verification in background.js, security.js, content.js, overlay.js, popup.js ---
        base_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "Browser-Media-Extractor2")
        node_script = r"""
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const baseDir = process.argv[1];
const secCode = fs.readFileSync(path.join(baseDir, 'security.js'), 'utf8');
const bgCode = fs.readFileSync(path.join(baseDir, 'background.js'), 'utf8');
const contentCode = fs.readFileSync(path.join(baseDir, 'content.js'), 'utf8');
const overlayCode = fs.readFileSync(path.join(baseDir, 'overlay.js'), 'utf8');
const popupCode = fs.readFileSync(path.join(baseDir, 'popup.js'), 'utf8');

const makeChromeMock = () => {
    const listeners = {};
    const makeNode = (prefix) => new Proxy(function() {}, {
        get: (_target, prop) => {
            if (prop === 'lastError') return null;
            if (prefix === 'chrome.runtime' && prop === 'id') return 'test-ext-id';
            if (prop === 'addListener') {
                return (fn) => { listeners[prefix] = listeners[prefix] || []; listeners[prefix].push(fn); };
            }
            return makeNode(prefix ? `${prefix}.${String(prop)}` : String(prop));
        },
        apply: () => undefined,
    });
    const mock = makeNode('chrome');
    return { mock, listeners };
};

const { mock: chromeMock, listeners } = makeChromeMock();
const bgSandbox = {
    importScripts: () => {},
    URL,
    URLSearchParams,
    Set,
    Map,
    RegExp,
    Promise,
    AbortSignal: { timeout: () => ({}) },
    fetch: async () => ({ ok: false }),
    console,
    setTimeout,
    clearTimeout,
    atob: (s) => Buffer.from(s, 'base64').toString('binary'),
    chrome: chromeMock,
};
bgSandbox.self = bgSandbox;
vm.createContext(bgSandbox);
vm.runInContext(secCode, bgSandbox);
vm.runInContext(bgCode, bgSandbox);

// Bug #2: extensionless thumbnails_vtt rejected
const flixThumbVtt = 'https://fetch8.flixcloud.cc/thumbnails_vtt/eyJ1cmwiOiJodHRwczovL2V4YW1wbGUuY29tIn0';
if (!bgSandbox.isThumbnailSubtitleUrl(flixThumbVtt)) {
    throw new Error('Bug #2 failed: background isThumbnailSubtitleUrl did not reject thumbnails_vtt');
}
for (const [name, src] of [['content.js', contentCode], ['overlay.js', overlayCode], ['popup.js', popupCode]]) {
    if (!src.includes('thumbnails?_?vtt') && !src.includes('thumb(?:nail)?s?_?vtt')) {
        throw new Error(`Bug #2 failed: ${name} missing thumbnails_vtt regex`);
    }
}

// Bug #3, #5, #1, #4: run inside sandbox realm so Object.prototype matches Chrome SW realm
vm.runInContext(`
const validated = BME_SECURITY.validateBackgroundMessage(
    {
        action: 'recordPageMedia',
        items: [
            { url: 'https://s.fli.cx/s/abc123?fx=cors', type: '📄 English' },
            'https://cdn.example.com/movie.mp4',
        ],
    },
    { id: 'test-ext-id', tab: { id: 99 } },
    'test-ext-id'
);
if (validated !== true) {
    throw new Error('Bug #3 failed: validateBackgroundMessage rejected {url, type} items');
}
if (isManifestCandidate({ url: 'https://proxy.7movie.ws/subs/ru.m3u8', type: '📄 Russian' })) {
    throw new Error('Bug #5 failed: subtitle m3u8 treated as video manifest candidate');
}
if (isManifestCandidate({ url: 'https://proxy.7movie.ws/subs/ru.m3u8', type: 'subtitle' })) {
    throw new Error('Bug #5 failed: type=subtitle m3u8 treated as video manifest candidate');
}
`, bgSandbox);

// Bug #1: setActiveSubtitle rejects .thumbnails.vtt
const msgListener = (listeners['chrome.runtime.onMessage'] || [])[0];
if (!msgListener) throw new Error('onMessage listener missing');
bgSandbox.__testMsgListener = msgListener;
vm.runInContext(`
let activeSubResp = null;
__testMsgListener(
    { action: 'setActiveSubtitle', url: 'https://cdn.media.ccc.de/events/abc.thumbnails.vtt' },
    { id: 'test-ext-id', tab: { id: 99, url: 'https://media.ccc.de/v/test' } },
    (r) => { activeSubResp = r; }
);
if (!activeSubResp || activeSubResp.ok !== false) {
    throw new Error('Bug #1 failed: setActiveSubtitle did not reject .thumbnails.vtt: ' + JSON.stringify(activeSubResp));
}
`, bgSandbox);

// Bug #4: onBeforeSendHeaders caches headers for non-static XHR .txt URLs
const beforeHeadersListener = (listeners['chrome.webRequest.onBeforeSendHeaders'] || [])[0];
if (!beforeHeadersListener) throw new Error('onBeforeSendHeaders listener missing');
bgSandbox.__testBeforeHeaders = beforeHeadersListener;
vm.runInContext(`
const txtMasterUrl = 'https://cdnx.aniwatchtv.site/uwu/v1/master.txt';
__testBeforeHeaders({
    tabId: 42,
    type: 'xmlhttprequest',
    url: txtMasterUrl,
    initiator: 'https://aniembed.se',
    requestHeaders: [
        { name: 'Origin', value: 'https://aniembed.se' },
        { name: 'Referer', value: 'https://aniembed.se/' },
        { name: 'User-Agent', value: 'Mozilla/5.0 TestAgent' },
    ],
});
const cachedEntry = recentRequestHeadersCache.get('42:' + txtMasterUrl);
const cachedHdrs = cachedEntry?.headers;
if (!cachedHdrs || cachedHdrs.Origin !== 'https://aniembed.se' || cachedHdrs.Referer !== 'https://aniembed.se/') {
    throw new Error('Bug #4 failed: onBeforeSendHeaders did not cache headers for master.txt: ' + JSON.stringify(cachedEntry));
}
`, bgSandbox);

// Bug #5: overlay.js & popup.js check isExplicitSubtitle BEFORE .m3u8
for (const [name, src] of [['overlay.js', overlayCode], ['popup.js', popupCode]]) {
    const idxSub = src.indexOf('isExplicitSubtitle');
    const idxM3u8 = src.indexOf("ext === 'm3u8'", idxSub > -1 ? 0 : 0);
    if (idxSub === -1 || idxSub > idxM3u8) {
        throw new Error(`Bug #5 failed: ${name} does not check isExplicitSubtitle before m3u8`);
    }
}

console.log('ALL_9_LIVE_FIXES_JS_PASSED');
"""
        proc = subprocess.run(
            ["node", "-e", node_script, base_dir],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"9-bug JS verification failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}")
        self.assertIn("ALL_9_LIVE_FIXES_JS_PASSED", proc.stdout)

    def test_40_unseen_sites_3_edge_case_fixes(self):
        base_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "Browser-Media-Extractor2")
        node_script = r"""
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const baseDir = process.argv[1];
const secCode = fs.readFileSync(path.join(baseDir, 'security.js'), 'utf8');
const bgCode = fs.readFileSync(path.join(baseDir, 'background.js'), 'utf8');
const contentCode = fs.readFileSync(path.join(baseDir, 'content.js'), 'utf8');

const storageStore = {};
const chromeMock = {
    runtime: {
        id: 'test-ext-id',
        lastError: null,
        onMessage: { addListener: () => {} },
        onInstalled: { addListener: () => {} },
        onStartup: { addListener: () => {} },
    },
    tabs: {
        onRemoved: { addListener: () => {} },
        onUpdated: { addListener: () => {} },
        sendMessage: () => {},
    },
    webRequest: {
        onBeforeSendHeaders: { addListener: () => {} },
        onBeforeRequest: { addListener: () => {} },
        onHeadersReceived: { addListener: () => {} },
    },
    storage: {
        session: {
            get: (key, cb) => {
                const res = { [key]: storageStore[key] };
                if (cb) cb(res);
                return Promise.resolve(res);
            },
            set: (obj, cb) => {
                Object.assign(storageStore, obj);
                if (cb) cb();
                return Promise.resolve();
            },
            remove: (key, cb) => {
                delete storageStore[key];
                if (cb) cb();
                return Promise.resolve();
            },
        },
        local: {
            get: (_k, cb) => { if (cb) cb({}); return Promise.resolve({}); },
            set: (_o, cb) => { if (cb) cb(); return Promise.resolve(); },
            remove: (_k, cb) => { if (cb) cb(); return Promise.resolve(); },
        },
    },
};

const bgSandbox = {
    importScripts: () => {},
    URL,
    URLSearchParams,
    Set,
    Map,
    RegExp,
    Promise,
    AbortSignal: { timeout: () => ({}) },
    fetch: async () => ({ ok: false }),
    console,
    setTimeout,
    clearTimeout,
    atob: (s) => Buffer.from(s, 'base64').toString('binary'),
    chrome: chromeMock,
};
bgSandbox.self = bgSandbox;
vm.createContext(bgSandbox);
vm.runInContext(secCode, bgSandbox);
vm.runInContext(bgCode, bgSandbox);

(async () => {
    // 1. Wikimedia HTML wiki pages rejected, real transcoded WebM & raw TimedText SRT kept
    const badWiki = [
        'https://commons.wikimedia.org/wiki/File:Tears_of_Steel_in_4k.webm',
        'https://commons.wikimedia.org/wiki/File%3ATears_of_Steel_in_4k.webm?action=edit',
        'https://commons.wikimedia.org/wiki/Special:WhatLinksHere/File:Tears_of_Steel.webm',
        'https://commons.wikimedia.org/wiki/TimedText:Tears_of_Steel.webm',
        'https://commons.wikimedia.org/w/index.php?title=Special:UserLogin&returnto=File%3ATears.webm',
    ];
    for (const u of badWiki) {
        if (!bgSandbox.isNonMediaWikiPageUrl(u)) {
            throw new Error('Failed to reject Wikimedia HTML page: ' + u);
        }
    }
    const goodWiki = [
        'https://upload.wikimedia.org/wikipedia/commons/transcoded/1/10/Tears_of_Steel.webm',
        'https://commons.wikimedia.org/w/index.php?title=TimedText:Tears.webm.ar.srt&action=raw&ctype=text%2Fx-srt',
    ];
    for (const u of goodWiki) {
        if (bgSandbox.isNonMediaWikiPageUrl(u)) {
            throw new Error('Falsely rejected valid Wikimedia media URL: ' + u);
        }
    }

    // 2. saveMediaUrlBatch never stores null type & drops wiki HTML pages
    await bgSandbox.saveMediaUrlBatch(77, [
        { url: badWiki[0], type: '🎬 Video + Audio' },
        { url: 'https://video.sadmin.io/static/redundancy/hls/abc/abc-480-fragmented.mp4', type: null },
        { url: 'https://upload.wikimedia.org/wikipedia/commons/transcoded/1/10/Tears_of_Steel.webm', type: null },
    ]);
    const saved = storageStore[bgSandbox.getStorageKeyForTab(77)].mediaUrls;
    if (saved.length !== 2) {
        throw new Error('Expected 2 saved URLs (wiki HTML skipped), got ' + saved.length);
    }
    for (const entry of saved) {
        if (!entry.type) {
            throw new Error('Saved entry had null/empty type: ' + JSON.stringify(entry));
        }
    }

    // 3. content.js: isKnownMediaUrl rejects .mov TLD root (https://backend.mov/) while keeping real .mp4 & query-param .mp4
    if (!contentCode.includes('isNonMediaWikiPageUrl')) {
        throw new Error('content.js missing isNonMediaWikiPageUrl');
    }
    // Extract and run isNonMediaWikiPageUrl + isKnownMediaUrl logic
    const testFn = vm.runInNewContext(`
        const window = { location: { href: 'https://www.movy.sx/movie/1300968' } };
        const supportedExtensions = /\\.(?:3g2|3gp|aac|ac3|aiff|alac|amr|ape|ass|avi|eac3|f4v|flac|flv|lrc|m2ts|m4a|m4b|m4v|mka|mkv|m3u8|m4s|mov|mp2|mp3|mpd|mp4|mpeg|mpg|mts|oga|ogm|ogg|ogv|opus|smi|srt|ssa|ts|ttml|vtt|wav|webm|wma|wmv)(?:$|[?#])/i;
        ${contentCode.slice(contentCode.indexOf('function isNonMediaWikiPageUrl'), contentCode.indexOf('function getMediaExtension'))}
        ${contentCode.slice(contentCode.indexOf('function isKnownMediaUrl'), contentCode.indexOf('function submitUrls'))}
        ({ isKnownMediaUrl, isNonMediaWikiPageUrl });
    `, { URL, decodeURIComponent });

    if (testFn.isKnownMediaUrl('https://backend.mov/')) {
        throw new Error('Failed to reject .mov TLD root URL https://backend.mov/');
    }
    if (testFn.isKnownMediaUrl('https://backend.mov/?v=1')) {
        throw new Error('Failed to reject .mov TLD with non-media query');
    }
    if (!testFn.isKnownMediaUrl('https://backend.mov/clip.mp4')) {
        throw new Error('Falsely rejected valid file path on .mov TLD');
    }
    if (!testFn.isKnownMediaUrl('https://publicdomainmovie.net/movie.php?id=TheApe1940_461&type=.mp4')) {
        throw new Error('Falsely rejected query-param .mp4 URL');
    }
    if (testFn.isKnownMediaUrl(badWiki[0])) {
        throw new Error('content.js isKnownMediaUrl failed to reject Wikimedia HTML page');
    }

    console.log('ALL_3_UNSEEN_EDGE_FIXES_PASSED');
})().catch((e) => { console.error(e); process.exit(1); });
"""
        proc = subprocess.run(
            ["node", "-e", node_script, base_dir],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"3 unseen edge fixes JS test failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}")
        self.assertIn("ALL_3_UNSEEN_EDGE_FIXES_PASSED", proc.stdout)

    def test_100_site_release_audit_4_fixes(self):
        # --- Fix #1: download_file_single_stream retries on HTTP 429 and resumes via Range on partial disconnect ---
        payload = b"0123456789ABCDEF" * 64  # 1024 bytes
        req_log = []

        class Resp429AndResume:
            def __init__(self, status_code, body, headers=None):
                self.status_code = status_code
                self._body = body
                self.headers = headers or {}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def iter_content(self, chunk_size=65536):
                if self._body:
                    yield self._body

        def fake_get(url, headers=None, stream=False, allow_redirects=True, timeout=None):
            req_log.append(dict(headers or {}))
            if len(req_log) == 1:
                return Resp429AndResume(429, b"Too Many Requests", {"Retry-After": "1"})
            if len(req_log) == 2:
                # Deliver first half only (simulate mid-stream cut)
                return Resp429AndResume(200, payload[:512], {"Content-Length": str(len(payload))})
            # Third request MUST send Range: bytes=512-
            self.assertEqual((headers or {}).get("Range"), "bytes=512-")
            return Resp429AndResume(206, payload[512:], {"Content-Length": str(len(payload) - 512)})

        with tempfile.TemporaryDirectory() as tmp_dir:
            dest = os.path.join(tmp_dir, "resumed_429.bin")
            res = download_file_single_stream(
                "https://restricted.example.com/file.bin",
                dest,
                expected_size=len(payload),
                request_get=fake_get,
                retry_sleep=lambda _s: None,
            )
            self.assertEqual(res.size_bytes, len(payload))
            self.assertEqual(len(req_log), 3)
            with open(dest, "rb") as fh:
                self.assertEqual(fh.read(), payload)

        # --- Fix #2: MediaContext & analyze_video_info recognize opaque proxy HLS via contentType ---
        ctx = MediaContext.from_bridge_payload({
            "contextVersion": 2,
            "kind": "media",
            "media": {
                "url": "https://cdn.milkyway.cymru/proxy?u=BS85D0n9dR4eOpaqueToken",
                "referer": "https://7movies.ws/",
                "headers": {"Origin": "https://7movies.ws"},
                "contentType": "application/vnd.apple.mpegurl",
                "mediaType": "🎬 Video + Audio",
            },
            "page": {"url": "https://7movies.ws/movie/1300968/watch", "metadata": {"title": "7Movies Test"}},
        })
        app_payload = ctx.as_app_payload()
        self.assertEqual(app_payload["mediaContext"]["contentType"], "application/vnd.apple.mpegurl")

        engine2 = FullDummyEngine()
        engine2.apply_browser_media_capture(app_payload)
        self.assertEqual(engine2.browser_capture_content_type, "application/vnd.apple.mpegurl")
        engine2.analyze_m3u8 = MagicMock()
        engine2.analyze_normal = MagicMock()
        engine2.analyze_video_info()
        engine2.analyze_m3u8.assert_called_once()
        engine2.analyze_normal.assert_not_called()

        # --- Fix #4: apply_browser_media_capture interrupting active analysis restores analyze_btn & download_btn ---
        engine4 = FullDummyEngine()
        engine4.state = "ANALYZING"
        engine4.url_entry.insert(0, "https://old.example.com/video.mp4")
        engine4.analyze_btn.configure(state="disabled")
        engine4.download_btn.configure(state="disabled")
        engine4.apply_browser_media_capture({
            "url": "https://new.example.com/master.m3u8",
            "referer": "https://new.example.com/",
            "headers": {},
            "kind": "media",
            "mediaContext": {},
            "pageMetadata": {},
        })
        self.assertEqual(engine4.state, "IDLE")
        self.assertEqual(engine4.analyze_btn.cget("state"), "normal")
        self.assertEqual(engine4.download_btn.cget("state"), "normal")

        # --- Fix #3: analytics / telemetry beacons rejected in background.js & content.js ---
        base_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "Browser-Media-Extractor2")
        node_script = r"""
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const baseDir = process.argv[1];
const secCode = fs.readFileSync(path.join(baseDir, 'security.js'), 'utf8');
const bgCode = fs.readFileSync(path.join(baseDir, 'background.js'), 'utf8');
const contentCode = fs.readFileSync(path.join(baseDir, 'content.js'), 'utf8');
const makeChromeMock = () => new Proxy(function() {}, {
    get: (_t, prop) => (prop === 'lastError' ? null : makeChromeMock()),
    apply: () => undefined,
});
const bgSandbox = {
    importScripts: () => {}, URL, URLSearchParams, Set, Map, RegExp, Promise,
    AbortSignal: { timeout: () => ({}) }, fetch: async () => ({ ok: false }),
    console, setTimeout, clearTimeout,
    atob: (s) => Buffer.from(s, 'base64').toString('binary'),
    chrome: makeChromeMock(),
};
bgSandbox.self = bgSandbox;
vm.createContext(bgSandbox);
vm.runInContext(secCode, bgSandbox);
vm.runInContext(bgCode, bgSandbox);

const brightcoveTracker = 'https://metrics.brightcove.com/v2/tracker?domain=videocloud&platform=video-js&media_url=https%3A%2F%2Fcdn.example.com%2Fmaster.m3u8';
if (!bgSandbox.isAnalyticsOrTelemetryUrl(brightcoveTracker)) {
    throw new Error('background.js failed to reject Brightcove metrics tracker');
}
if (bgSandbox.isAnalyticsOrTelemetryUrl('https://cdn.milkyway.cymru/proxy?u=BS85D0n9dR4e')) {
    throw new Error('background.js falsely rejected valid proxy HLS URL');
}
if (!contentCode.includes('metrics\\.brightcove\\.com')) {
    throw new Error('content.js missing Brightcove metrics filter');
}
console.log('ALL_4_RELEASE_FIXES_JS_PASSED');
"""
        proc = subprocess.run(
            ["node", "-e", node_script, base_dir],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"4 release fixes JS test failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}")
        self.assertIn("ALL_4_RELEASE_FIXES_JS_PASSED", proc.stdout)

    def test_active_subtitle_detection_blob_hidden_and_cue_matching(self):
        base_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "Browser-Media-Extractor2")
        node_script = r"""
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const baseDir = process.argv[1];
const sec = require(path.join(baseDir, 'security.js'));
const contentCode = fs.readFileSync(path.join(baseDir, 'content.js'), 'utf8');
const overlayCode = fs.readFileSync(path.join(baseDir, 'overlay.js'), 'utf8');

const tabSender = { id: 'ext-id', tab: { id: 7 } };

// 1. security.js: setActiveSubtitle allows blob:http(s) while rejecting unsafe schemes & keeping other actions HTTP-only
assert.strictEqual(
  sec.validateBackgroundMessage({ action: 'setActiveSubtitle', url: 'blob:https://cinejoy.pk/ef31137c-c6e8-49f7-b884-5af93f17a9e3' }, tabSender, 'ext-id'),
  true
);
assert.strictEqual(
  sec.validateBackgroundMessage({ action: 'setActiveSubtitle', url: 'blob:http://localhost:8080/sub-1' }, tabSender, 'ext-id'),
  true
);
assert.strictEqual(
  sec.validateBackgroundMessage({ action: 'setActiveSubtitle', url: 'blob:javascript:alert(1)' }, tabSender, 'ext-id'),
  false
);
assert.strictEqual(
  sec.validateBackgroundMessage({ action: 'setActiveSubtitle', url: 'data:text/vtt,WEBVTT' }, tabSender, 'ext-id'),
  false
);
assert.strictEqual(
  sec.validateBackgroundMessage({ action: 'markInternalSubtitleProbe', url: 'blob:https://cinejoy.pk/ef31137c-c6e8-49f7-b884-5af93f17a9e3' }, tabSender, 'ext-id'),
  false
);
assert.strictEqual(
  sec.validateBackgroundMessage({ action: 'sendOverlayMedia', url: 'blob:https://cinejoy.pk/ef31137c-c6e8-49f7-b884-5af93f17a9e3' }, tabSender, 'ext-id'),
  false
);

// 2. Syntax check all edited extension files
new vm.Script(contentCode, { filename: 'content.js' });
new vm.Script(overlayCode, { filename: 'overlay.js' });

// 3. overlay.js structural checks for race-free probe marking & shared text cache
assert(overlayCode.includes('await globalThis.markInternalProbedSubtitleUrl(item.url);'), 'overlay.js must await markInternalProbedSubtitleUrl in resolveUnknownSubtitleLanguages');
assert(overlayCode.includes('await globalThis.markInternalProbedSubtitleUrl(url);'), 'overlay.js must await markInternalProbedSubtitleUrl in downloadSubtitleDirectly');
assert(overlayCode.includes('globalThis.cacheSubtitleText(item.url, bodyText);'), 'overlay.js must share fetched subtitle text with content.js');
assert(overlayCode.includes('globalThis.setKnownSubtitlesList(cachedMedia.subtitles);'), 'overlay.js must publish merged subtitles list to content.js');
assert(overlayCode.includes('globalThis.resolveActiveSubtitleByCueAsync('), 'overlay.js must invoke resolveActiveSubtitleByCueAsync');

// 4. Runtime verification of content.js active subtitle detection
class FakeElement {
  constructor(tag = 'div', props = {}) {
    this.tagName = tag.toUpperCase();
    this.innerText = props.innerText || '';
    this.textContent = props.textContent || this.innerText;
    this.src = props.src || '';
    this.label = props.label || '';
    this.srclang = props.srclang || '';
    this.track = props.track || null;
    this.children = props.children || [];
    this.parentElement = props.parentElement || null;
    this._rect = props.rect || { left: 100, top: 400, right: 500, bottom: 440, width: 400, height: 40 };
    this._attrs = props.attrs || {};
  }
  getAttribute(k) { return this._attrs[k] || ''; }
  closest() { return null; }
  contains() { return false; }
  getBoundingClientRect() { return this._rect; }
  querySelectorAll() { return []; }
}

const sentMessages = [];
let mockVideos = [];
let mockCueEls = [];
const fetchedUrls = [];
const mockFetchBodies = {};

const fakeDocument = {
  documentElement: { innerHTML: '' },
  querySelectorAll(sel) {
    if (sel === 'video') return mockVideos;
    if (sel === '.art-subtitle') return mockCueEls;
    return [];
  },
  querySelector(sel) {
    if (sel === 'video') return mockVideos[0] || null;
    return null;
  },
  addEventListener() {},
};

const fakeWindow = {
  location: { href: 'https://cinejoy.pk/watch/tv/95480/2/5', origin: 'https://cinejoy.pk', protocol: 'https:' },
  addEventListener() {},
  postMessage() {},
  dispatchEvent() {},
  getComputedStyle: () => ({ display: 'block', visibility: 'visible', opacity: '1' }),
};

const sandbox = {
  globalThis: null,
  window: fakeWindow,
  document: fakeDocument,
  Element: FakeElement,
  HTMLScriptElement: class {},
  CustomEvent: class { constructor(type, init) { this.type = type; this.detail = init?.detail; } },
  MutationObserver: class { observe() {} },
  PerformanceObserver: class { observe() {} },
  performance: { getEntriesByType: () => [] },
  AbortSignal: { timeout: () => ({}) },
  URL,
  URLSearchParams,
  Set,
  Map,
  WeakSet,
  RegExp,
  Promise,
  console,
  setTimeout,
  clearTimeout,
  atob: (s) => Buffer.from(s, 'base64').toString('binary'),
  fetch: async (url) => {
    fetchedUrls.push(url);
    const body = mockFetchBodies[url];
    if (!body) return { ok: false, status: 404, text: async () => '' };
    return { ok: true, status: 200, text: async () => body };
  },
  chrome: {
    runtime: {
      id: 'ext-id',
      lastError: null,
      onMessage: { addListener: () => {} },
      sendMessage: (msg, cb) => {
        sentMessages.push(msg);
        if (cb) cb({ ok: true });
      },
    },
  },
};
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(contentCode, sandbox);

(async () => {
  const blobActiveUrl = 'blob:https://cinejoy.pk/ef31137c-c6e8-49f7-b884-5af93f17a9e3';
  const arList = [
    { url: blobActiveUrl, type: '📄 Arabic' },
    { url: 'https://subs.example.com/ar_2.vtt', type: '📄 Arabic' },
    { url: 'https://subs.example.com/ar_3.vtt', type: '📄 Arabic' },
    { url: 'https://subs.example.com/fr_1.vtt', type: '📄 French' },
    { url: 'https://subs.example.com/de_1.vtt', type: '📄 German' },
  ];

  // Case A: showing <track src="blob:https://..."> among multiple Arabic tracks
  const trackObjA = { mode: 'showing', kind: 'subtitles', language: 'ar', label: 'Arabic', activeCues: [] };
  const trackElA = new FakeElement('track', { src: blobActiveUrl, srclang: 'ar', label: 'Arabic', track: trackObjA });
  mockVideos = [{
    paused: false,
    currentTime: 66,
    textTracks: [trackObjA],
    querySelectorAll: (s) => (s === 'track' ? [trackElA] : []),
    getBoundingClientRect: () => ({ left: 0, top: 0, right: 1280, bottom: 720, width: 1280, height: 720 }),
  }];
  assert.strictEqual(sandbox.detectActiveSubtitleTrack(arList, { liveOnly: true }), blobActiveUrl);

  // Verify setCurrentActiveSubtitleUrl sends blob:https:// to background.js
  sandbox.setCurrentActiveSubtitleUrl(blobActiveUrl);
  assert(
    sentMessages.some((m) => m && m.action === 'setActiveSubtitle' && m.url === blobActiveUrl),
    'content.js must send blob:https:// active subtitle URL to background.js'
  );

  // Case B: single hidden <track src="blob:..."> used by custom caption renderer
  const hiddenBlobUrl = 'blob:https://cinejoy.pk/hidden-ar-track';
  const trackObjB = { mode: 'hidden', kind: 'subtitles', language: 'ar', label: 'Arabic', activeCues: [] };
  const trackElB = new FakeElement('track', { src: hiddenBlobUrl, srclang: 'ar', label: 'Arabic', track: trackObjB });
  mockVideos = [{
    paused: false,
    currentTime: 66,
    textTracks: [trackObjB],
    querySelectorAll: (s) => (s === 'track' ? [trackElB] : []),
    getBoundingClientRect: () => ({ left: 0, top: 0, right: 1280, bottom: 720, width: 1280, height: 720 }),
  }];
  assert.strictEqual(
    sandbox.detectActiveSubtitleTrack([{ url: hiddenBlobUrl, type: '📄 Arabic' }, ...arList], { liveOnly: true }),
    hiddenBlobUrl
  );

  // Case C: custom DOM player (no active <track>), stale previous active URL exists,
  // 2 Arabic files both contain the words separately, only ar_3 matches exact phrase at t=66s,
  // and non-Arabic languages (French/German) must NOT be fetched!
  mockVideos = [{
    paused: false,
    currentTime: 66,
    textTracks: [],
    querySelectorAll: () => [],
    getBoundingClientRect: () => ({ left: 0, top: 0, right: 1280, bottom: 720, width: 1280, height: 720 }),
  }];
  mockCueEls = [new FakeElement('div', { innerText: 'لا أريد إيذاءهم.' })];
  mockFetchBodies[blobActiveUrl] = 'WEBVTT\n\n00:01:05.000 --> 00:01:08.000\nمرحباً بالجميع.\n';
  mockFetchBodies['https://subs.example.com/ar_2.vtt'] = (
    'WEBVTT\n\n'
    + '00:01:05.000 --> 00:01:08.000\nلا أنوي أذيتهم.\n\n'
    + '00:12:00.000 --> 00:12:03.000\nأريد المغادرة.\n\n'
    + '00:25:00.000 --> 00:25:03.000\nلم أفكر في إيذاءهم.\n'
  );
  mockFetchBodies['https://subs.example.com/ar_3.vtt'] = (
    'WEBVTT\n\n'
    + '00:01:05.000 --> 00:01:08.000\nلا أريد إيذاءهم.\n'
  );
  mockFetchBodies['https://subs.example.com/fr_1.vtt'] = 'WEBVTT\n\n00:01:05.000 --> 00:01:08.000\nBonjour.\n';
  mockFetchBodies['https://subs.example.com/de_1.vtt'] = 'WEBVTT\n\n00:01:05.000 --> 00:01:08.000\nHallo.\n';

  fetchedUrls.length = 0;
  const resolvedAsync = await sandbox.resolveActiveSubtitleByCueAsync(arList);
  assert.strictEqual(resolvedAsync, 'https://subs.example.com/ar_3.vtt');
  assert(!fetchedUrls.includes('https://subs.example.com/fr_1.vtt'), 'Must not fetch French subtitle for Arabic cue');
  assert(!fetchedUrls.includes('https://subs.example.com/de_1.vtt'), 'Must not fetch German subtitle for Arabic cue');

  // Verify live detection overrides previous stale value immediately on subsequent sync check
  sandbox.setCurrentActiveSubtitleUrl(blobActiveUrl);
  assert.strictEqual(sandbox.detectActiveSubtitleTrack(arList), 'https://subs.example.com/ar_3.vtt');

  console.log('ACTIVE_SUBTITLE_FIX_CHECKS_PASSED');
})().catch((err) => { console.error(err); process.exit(1); });
"""
        proc = subprocess.run(
            ["node", "-e", node_script, base_dir],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"Active subtitle fix JS test failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}")
        self.assertIn("ACTIVE_SUBTITLE_FIX_CHECKS_PASSED", proc.stdout)


if __name__ == "__main__":
    unittest.main()
