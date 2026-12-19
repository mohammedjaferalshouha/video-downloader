import os
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

from download_engine import DownloadEngine
from download_runtime.direct_ranges import DirectRangeCancelled, RangeDownloadResult


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _create_isolated_engine():
    with patch.object(DownloadEngine, "start_browser_media_bridge", return_value=True), \
         patch.object(DownloadEngine, "ensure_dependencies", return_value=None), \
         patch.object(DownloadEngine, "load_config", return_value={}), \
         patch.object(DownloadEngine, "save_config", return_value=None), \
         patch.object(DownloadEngine, "load_download_history", return_value=[]), \
         patch.object(DownloadEngine, "save_download_history", return_value=None):
        engine = DownloadEngine()
    engine.save_config = MagicMock()
    engine.save_download_history = MagicMock()
    return engine


class BrowserDirectGuiSyncTests(unittest.TestCase):
    def test_direct_download_mirrors_live_onto_main_gui_without_mutating_inputs(self):
        engine = _create_isolated_engine()
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                engine.url_entry.delete(0, "end")
                engine.url_entry.insert(0, "https://www.youtube.com/watch?v=keep_me")
                engine.folder_var.set(tmp_dir)
                engine.filename_var.set("KeepMyCustomVideoName")

                mid_flight_ready = threading.Event()
                release_finish = threading.Event()

                def fake_range_download(
                    url,
                    destination,
                    total_size,
                    headers=None,
                    connections=8,
                    minimum_range_size=256 * 1024,
                    cancel_check=None,
                    pause_check=None,
                    progress_callback=None,
                    connection_callback=None,
                    **kwargs,
                ):
                    if connection_callback:
                        connection_callback([
                            {"id": i, "start": 0, "end": 99, "downloaded_bytes": 50, "total_bytes": 100, "percent": 50.0, "status": "downloading"}
                            for i in range(1, 5)
                        ])
                    if progress_callback:
                        progress_callback(512 * 1024, 1024 * 1024, 0.5)
                    mid_flight_ready.set()
                    while not release_finish.is_set():
                        if cancel_check and cancel_check():
                            raise DirectRangeCancelled("Cancelled")
                        time.sleep(0.01)
                    with open(destination, "wb") as handle:
                        handle.write(b"x" * (1024 * 1024))
                    if connection_callback:
                        connection_callback([
                            {"id": i, "start": 0, "end": 99, "downloaded_bytes": 100, "total_bytes": 100, "percent": 100.0, "status": "completed"}
                            for i in range(1, 5)
                        ])
                    return RangeDownloadResult(
                        path=destination,
                        size_bytes=1024 * 1024,
                        elapsed_seconds=0.8,
                        connections=4,
                    )

                with patch("engine_modules.bridge_queue.download_file_with_ranges", side_effect=fake_range_download):
                    res = engine.handle_direct_download_request({
                        "sub_action": "start",
                        "url": "https://cdn.example.com/archive.zip",
                        "filename": "archive.zip",
                        "folder": tmp_dir,
                        "connections": 4,
                        "supports_ranges": True,
                        "size_bytes": 1024 * 1024,
                    })
                    self.assertTrue(res["ok"])
                    self.assertTrue(mid_flight_ready.wait(timeout=3.0))

                    state = engine.get_gui_state_payload()
                    self.assertEqual(state["url"], "https://www.youtube.com/watch?v=keep_me")
                    self.assertEqual(state["filename"], "KeepMyCustomVideoName")
                    self.assertAlmostEqual(state["progress"], 0.5, places=2)
                    self.assertIn("512.00 KB / 1.00 MB", state["size"])
                    self.assertIn("4/4 Connections", state["p2p_stats"])
                    self.assertEqual(len(state["direct_connections"]), 4)
                    self.assertTrue(state["pause_enabled"])
                    self.assertTrue(state["cancel_enabled"])
                    self.assertFalse(state["download_paused"])
                    self.assertEqual(state["queue_count"], 1)
                    self.assertGreaterEqual(state["focus_seq"], 1)
                    self.assertIn("archive.zip", state["status"])
                    self.assertIn("Browser download started: archive.zip", state["logs"])

                    # Main screen Pause / Resume delegates cleanly to mirrored direct job
                    self.assertTrue(engine.pause_download())
                    paused_state = engine.get_gui_state_payload()
                    self.assertTrue(paused_state["download_paused"])
                    self.assertTrue(paused_state["pause_enabled"])
                    self.assertEqual(paused_state["speed"], "Speed: Paused")
                    self.assertTrue(paused_state["status"].startswith("Paused: archive.zip"))

                    self.assertTrue(engine.resume_download())
                    resumed_state = engine.get_gui_state_payload()
                    self.assertFalse(resumed_state["download_paused"])
                    self.assertTrue(resumed_state["status"].startswith("Downloading: archive.zip"))

                    release_finish.set()
                    deadline = time.monotonic() + 3.0
                    while time.monotonic() < deadline:
                        st = engine.handle_direct_download_request({"sub_action": "status", "job_id": res["job_id"]})
                        if st["job"]["status"] == "completed":
                            break
                        time.sleep(0.02)

                done_state = engine.get_gui_state_payload()
                self.assertEqual(done_state["progress"], 1.0)
                self.assertEqual(done_state["status"], "Download complete: archive.zip")
                self.assertEqual(done_state["direct_connections"], [])
                self.assertFalse(done_state["pause_enabled"])
                self.assertFalse(done_state["cancel_enabled"])
                self.assertEqual(done_state["queue_count"], 0)
                self.assertIn("Browser direct download completed:", done_state["logs"])
                self.assertEqual(len(engine.download_history), 1)
                self.assertEqual(engine.download_history[0]["media_type"], "Direct File")
                self.assertEqual(engine.download_history[0]["url"], "https://cdn.example.com/archive.zip")

                # Subsequent main-engine status clears terminal mirrored state cleanly
                engine.set_status("Ready", "ready")
                reset_state = engine.get_gui_state_payload()
                self.assertEqual(reset_state["status"], "Ready")
        finally:
            engine.on_closing()

    def test_concurrent_isolation_main_engine_and_multiple_direct_downloads(self):
        engine = _create_isolated_engine()
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                gate_a_ready = threading.Event()
                gate_b_ready = threading.Event()
                release_b = threading.Event()

                def fake_single_stream(
                    url,
                    destination,
                    expected_size=0,
                    headers=None,
                    cancel_check=None,
                    pause_check=None,
                    progress_callback=None,
                    connection_callback=None,
                    **kwargs,
                ):
                    is_a = "fileA" in destination
                    if progress_callback:
                        progress_callback(35 if is_a else 75, 100, 0.4)
                    if is_a:
                        gate_a_ready.set()
                        while True:
                            if cancel_check and cancel_check():
                                raise DirectRangeCancelled("Cancelled")
                            time.sleep(0.01)
                    else:
                        gate_b_ready.set()
                        while not release_b.is_set():
                            if cancel_check and cancel_check():
                                raise DirectRangeCancelled("Cancelled")
                            time.sleep(0.01)
                        with open(destination, "wb") as handle:
                            handle.write(b"b" * 100)
                        return RangeDownloadResult(path=destination, size_bytes=100, elapsed_seconds=0.5, connections=1)

                # Simulate active main-engine download at 20%
                with engine.state_lock:
                    engine.state = "DOWNLOADING"
                engine.progress_bar.set(0.20)
                engine.speed_label.configure(text="Speed: 4.50 MiB/s")

                with patch("engine_modules.bridge_queue.download_file_single_stream", side_effect=fake_single_stream):
                    res_a = engine.handle_direct_download_request({
                        "sub_action": "start",
                        "url": "https://cdn.example.com/fileA.bin",
                        "filename": "fileA.bin",
                        "folder": tmp_dir,
                        "connections": 1,
                        "supports_ranges": False,
                        "size_bytes": 100,
                    })
                    res_b = engine.handle_direct_download_request({
                        "sub_action": "start",
                        "url": "https://cdn.example.com/fileB.bin",
                        "filename": "fileB.bin",
                        "folder": tmp_dir,
                        "connections": 1,
                        "supports_ranges": False,
                        "size_bytes": 100,
                    })
                    self.assertTrue(gate_a_ready.wait(timeout=3.0))
                    self.assertTrue(gate_b_ready.wait(timeout=3.0))

                    # Because main engine was DOWNLOADING, active_view switched to queue and main progress stayed 0.20
                    self.assertEqual(engine.gui_active_view, "queue")
                    busy_state = engine.get_gui_state_payload()
                    self.assertAlmostEqual(busy_state["progress"], 0.20, places=2)
                    self.assertEqual(busy_state["speed"], "Speed: 4.50 MiB/s")
                    self.assertEqual(busy_state["queue_count"], 2)
                    self.assertIsNotNone(busy_state["queue_items"])
                    self.assertEqual(len(busy_state["queue_items"]), 2)

                    by_job = {item["job_id"]: item for item in busy_state["queue_items"]}
                    self.assertAlmostEqual(by_job[res_a["job_id"]]["progress"], 0.35, places=2)
                    self.assertAlmostEqual(by_job[res_b["job_id"]]["progress"], 0.75, places=2)

                    # Pause A via per-item GUI action; B remains Downloading
                    engine.handle_gui_action({"action": "direct_pause", "data": {"job_id": res_a["job_id"]}})
                    after_pause = {
                        item["job_id"]: item
                        for item in engine.get_gui_state_payload()["queue_items"]
                    }
                    self.assertEqual(after_pause[res_a["job_id"]]["status"], "Paused")
                    self.assertEqual(after_pause[res_b["job_id"]]["status"], "Downloading")

                    # Cancel A via per-item GUI action; B finishes cleanly
                    engine.handle_gui_action({"action": "direct_cancel", "data": {"job_id": res_a["job_id"]}})
                    release_b.set()

                    deadline = time.monotonic() + 3.0
                    while time.monotonic() < deadline:
                        st_b = engine.handle_direct_download_request({"sub_action": "status", "job_id": res_b["job_id"]})
                        if st_b["job"]["status"] == "completed":
                            break
                        time.sleep(0.02)

                    final_items = {
                        item["job_id"]: item
                        for item in engine.get_gui_state_payload()["queue_items"]
                    }
                    self.assertEqual(final_items[res_a["job_id"]]["status"], "Cancelled")
                    self.assertEqual(final_items[res_b["job_id"]]["status"], "Finished")
                    self.assertTrue(os.path.isfile(os.path.join(tmp_dir, "fileB.bin")))
                    self.assertFalse(os.path.exists(os.path.join(tmp_dir, "fileA.bin")))
        finally:
            with engine.state_lock:
                engine.state = "IDLE"
            engine.on_closing()

    def test_on_closing_resumes_and_terminates_direct_torrent_processes(self):
        engine = _create_isolated_engine()
        fake_proc = MagicMock()
        fake_proc.poll.return_value = None
        fake_proc.pid = 999991

        engine._ensure_direct_download_store()
        with engine._direct_download_lock:
            engine._direct_download_jobs["tor1"] = {
                "job_id": "tor1",
                "url": "magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567&dn=Test",
                "filename": "Test",
                "folder": ".",
                "output_path": "./Test",
                "status": "paused",
                "paused": True,
                "cancelled": False,
                "is_torrent": True,
            }
            engine._direct_download_processes["tor1"] = fake_proc

        engine.resume_download_process = MagicMock(return_value=True)
        engine.terminate_process_safely = MagicMock()
        engine.on_closing()

        self.assertTrue(engine._direct_download_jobs["tor1"]["cancelled"])
        self.assertEqual(engine._direct_download_jobs["tor1"]["status"], "cancelled")
        engine.resume_download_process.assert_any_call(fake_proc)
        engine.terminate_process_safely.assert_any_call(fake_proc)

    def test_direct_enqueue_from_intercept_modal_runs_sequentially_and_records_history(self):
        engine = _create_isolated_engine()
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                engine.url_entry.delete(0, "end")
                engine.url_entry.insert(0, "https://keep-existing.example/video")

                def fake_range_dl(url, destination, total_size, **kwargs):
                    with open(destination, "wb") as handle:
                        handle.write(b"z" * total_size)
                    return RangeDownloadResult(
                        path=destination,
                        size_bytes=total_size,
                        elapsed_seconds=0.2,
                        connections=8,
                    )

                with patch("engine_modules.bridge_queue.download_file_with_ranges", side_effect=fake_range_dl):
                    q1 = engine.handle_direct_download_request({
                        "sub_action": "enqueue",
                        "url": "https://cdn.example.com/part1.rar",
                        "filename": "part1.rar",
                        "folder": tmp_dir,
                        "connections": 8,
                        "supports_ranges": True,
                        "size_bytes": 128 * 1024,
                    })
                    q2 = engine.handle_direct_download_request({
                        "sub_action": "enqueue",
                        "url": "https://cdn.example.com/part2.rar",
                        "filename": "part2.rar",
                        "folder": tmp_dir,
                        "connections": 8,
                        "supports_ranges": True,
                        "size_bytes": 128 * 1024,
                    })
                    self.assertTrue(q1["ok"] and q1["queued"])
                    self.assertTrue(q2["ok"] and q2["queued"])
                    self.assertEqual(engine.gui_active_view, "queue")

                    deadline = time.monotonic() + 5.0
                    while time.monotonic() < deadline:
                        statuses = [item["status"] for item in engine.browser_download_queue]
                        if statuses == ["Finished", "Finished"]:
                            break
                        time.sleep(0.05)

                self.assertEqual([item["status"] for item in engine.browser_download_queue], ["Finished", "Finished"])
                self.assertEqual(engine.url_entry.get(), "https://keep-existing.example/video")
                self.assertTrue(os.path.isfile(os.path.join(tmp_dir, "part1.rar")))
                self.assertTrue(os.path.isfile(os.path.join(tmp_dir, "part2.rar")))
                self.assertEqual(len(engine.download_history), 2)
        finally:
            engine.on_closing()

    def test_extension_and_ui_handoff_contracts(self):
        node_script = r"""
const assert = require('assert');
const fs = require('fs');
const path = require('path');

const extDir = path.join(process.cwd(), 'Browser-Media-Extractor2');
const uiDir = path.join(process.cwd(), 'ui');
const sec = require(path.join(extDir, 'security.js'));

const tabSender = { id: 'ext-id', tab: { id: 7 } };
for (const sub of ['prepare', 'check_duplicate', 'browse_folder', 'start', 'enqueue', 'status', 'control']) {
  assert.strictEqual(
    sec.validateBackgroundMessage(
      { action: 'directDownloadRequest', payload: { sub_action: sub, url: 'https://example.com/file.zip' } },
      tabSender,
      'ext-id'
    ),
    true,
    `Expected sub_action ${sub} to be allowed`
  );
}

const bgSrc = fs.readFileSync(path.join(extDir, 'background.js'), 'utf8');
assert(bgSrc.includes("['prepare', 'start', 'enqueue'].includes(enriched.sub_action)"), 'background.js must enrich enqueue');

const overlaySrc = fs.readFileSync(path.join(extDir, 'overlay.js'), 'utf8');
assert(!overlaySrc.includes('dlMiniPill'), 'overlay.js must not keep dlMiniPill');
assert(!overlaySrc.includes("dlState.phase === 'downloading'"), 'overlay.js must not render in-page downloading modal');
assert(!overlaySrc.includes("dlState.phase === 'completed'"), 'overlay.js must not render in-page completed modal');
assert(overlaySrc.includes("sub_action: 'enqueue'"), 'overlay.js Add to Queue must use direct enqueue');
assert(overlaySrc.includes('closeInterceptDownloadModal('), 'overlay.js must close modal upon handoff');

const appJs = fs.readFileSync(path.join(uiDir, 'app.js'), 'utf8');
assert(appJs.includes('focus_window'), 'ui/app.js must invoke focus_window on focus_seq increment');
assert(appJs.includes('renderDirectConnections'), 'ui/app.js must render direct connection bars');
assert(appJs.includes('direct_pause'), 'ui/app.js must wire per-item direct_pause');
assert(appJs.includes('direct_cancel'), 'ui/app.js must wire per-item direct_cancel');
assert(appJs.includes('data-use-global-progress'), 'ui/app.js must isolate per-item direct progress bars');

const indexHtml = fs.readFileSync(path.join(uiDir, 'index.html'), 'utf8');
assert(indexHtml.includes('id="direct-connections-card"'), 'ui/index.html must include direct-connections-card');

console.log('HANDOFF_CONTRACTS_OK');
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
        self.assertIn("HANDOFF_CONTRACTS_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
