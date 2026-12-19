"""Main DownloadEngine orchestrator composed from focused domain mixins."""

from engine_modules import (
    BridgeAndQueueMixin,
    DependencyManagementMixin,
    DownloadExecutionMixin,
    LivePreviewMixin,
    MediaAnalysisMixin,
    MediaToolsAndMergeMixin,
    RecoveryAndVerificationMixin,
)
from engine_modules.shared import *


class DownloadEngine(
    DependencyManagementMixin,
    LivePreviewMixin,
    BridgeAndQueueMixin,
    RecoveryAndVerificationMixin,
    MediaAnalysisMixin,
    DownloadExecutionMixin,
    MediaToolsAndMergeMixin,
):
    def __init__(self, app_state=None):
        mark_startup("engine_init_enter")
        self.window = RuntimeWindow()
        self.app_state = app_state or AppState()
        self._closing = False
        TECHNICAL_LOGGER.info(
            "Application started | Python=%s | Platform=%s",
            sys.version.split()[0], platform.platform(),
        )

        self.state = "IDLE"
        self.state_lock = threading.Lock()
        self.analysis_id = 0
        self.current_analysis_url = ""

        self.current_process = None
        self.parallel_processes = []
        self.cancel_event = threading.Event()
        self.download_resume_event = threading.Event()
        self.download_resume_event.set()
        self.download_pause_lock = threading.RLock()
        self.download_paused = False
        self.suspended_download_processes = []
        self.download_operation_lock = threading.RLock()
        self.download_operation_id = 0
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
        self.completed_output_path = ""
        self.completed_output_is_dir = False
        self.log_queue = queue.Queue(maxsize=LOG_QUEUE_MAX_ENTRIES)
        self.log_history = deque(maxlen=LOG_HISTORY_MAX_ENTRIES)
        self.log_history_lock = threading.Lock()
        self.progress_update_lock = threading.Lock()
        self.last_progress_update = {}
        self.last_download_log_update = {}
        self.download_log_interval = 0.5
        self.config_path = os.path.join(APP_DIRECTORY, "config.json")
        self.config = self.load_config()
        mark_startup("configuration_loaded")
        self.adaptive_connections = AdaptiveConnectionStore(self.config)
        default_downloads_dir = os.path.normpath(os.path.expanduser("~/Downloads"))
        saved_folder = str(self.config.get("last_download_folder") or "").strip()
        if not saved_folder or not os.path.isdir(saved_folder):
            saved_folder = default_downloads_dir
            self.config["last_download_folder"] = saved_folder
        else:
            saved_folder = os.path.normpath(saved_folder)
            self.config["last_download_folder"] = saved_folder
        self.folder_var = StateValue(
            saved_folder,
            self.app_state,
            "folder",
        )
        self.filename_var = StateValue("", self.app_state, "filename")
        self.max_download_limit_var = StateValue(
            self.config.get("max_download_limit", ""),
            self.app_state,
            "max_download_limit",
        )
        self.max_upload_limit_var = StateValue(
            self.config.get("max_upload_limit", ""),
            self.app_state,
            "max_upload_limit",
        )
        self.is_m3u8 = False
        self.is_direct_media = False
        self.direct_video_url = None
        self.m3u8_variant_urls = getattr(self, "m3u8_variant_urls", {})
        self.m3u8_audio_urls = getattr(self, "m3u8_audio_urls", {})
        self.m3u8_variant_heights = getattr(self, "m3u8_variant_heights", {})
        self.video_only_format_ids = getattr(self, "video_only_format_ids", set())
        self.m3u8_variant_urls.clear()
        self.m3u8_audio_urls.clear()
        self.m3u8_variant_heights.clear()
        self.video_only_format_ids.clear()
        self.direct_formats_inspected = False
        self.download_start_time = None
        self.final_size_str = "Unknown"
        self.final_size_bytes = 0
        self.thumbnail_label = None
        self.thumbnail_image = None
        self.video_format_var = StateValue("Select video format", self.app_state, "selected_video_format")
        self.audio_format_var = StateValue("Select audio format", self.app_state, "selected_audio_format")
        self.referer_var = StateValue("", self.app_state, "referer")
        self.use_referer_var = StateValue(False, self.app_state, "use_referer")
        self.use_browser_cookies_var = StateValue(False, self.app_state, "use_browser_cookies")
        self.browser_cookies_var = StateValue("chrome", self.app_state, "browser_cookies")
        self.use_cookie_file_var = StateValue(False, self.app_state, "use_cookie_file")
        self.cookie_file_var = StateValue("", self.app_state, "cookie_file")
        # سياق الطلب الذي تستلمه الإضافة المحلية من المتصفح. لا يُعرض ولا يُكتب في السجل.
        self.browser_capture_headers = {}
        self.browser_capture_url = ""
        self.browser_capture_metadata = {}
        self.browser_capture_kind = ""
        self.browser_capture_referer = ""
        self.browser_capture_context = {}
        self.applying_browser_capture = False
        self.browser_download_queue = []
        self.browser_queue_running = False
        self.browser_queue_current_id = None
        self.browser_queue_operation_id = None
        self.browser_queue_window = None
        self.browser_queue_items_frame = None
        self.browser_queue_poll_id = None
        self.webview_hosted = True
        self.gui_active_view = "downloader"
        self.gui_playlist = {"status": "idle", "title": "", "entries": [], "error": ""}
        self.gui_playlist_generation = 0
        self.download_history = self.load_download_history()
        mark_startup("download_history_loaded")
        self.download_history_lock = threading.RLock()
        self.inline_update_label = "Checking dependencies..."
        self.dependency_prompt_lock = threading.RLock()
        self.dependency_prompt = None
        self.dependency_prompt_counter = 0
        self._dependency_prompt_event = None
        self._dependency_prompt_result = False
        self.dependency_progress_lock = threading.RLock()
        self.dependency_progress = {
            "active": False,
            "title": "",
            "message": "",
            "percentage": None,
            "last_activity": 0.0,
        }
        self.gui_merge_state = None
        self.browser_bridge_server = None
        self.browser_bridge_thread = None
        self.browser_bridge_port = None
        self.browser_bridge_token = secrets.token_urlsafe(32)

        self.use_normal_subs_var = StateValue(False, self.app_state, "normal_subs")
        self.use_auto_subs_var = StateValue(False, self.app_state, "auto_subs")
        self.embed_subs_var = StateValue(False, self.app_state, "embed_subs")
        self.sub_lang_var = StateValue("", self.app_state, "selected_language")
        self.language_values = []
        self.language_dropdown = None

        self.video_info = None
        self.manifest_duration_url = ""
        self.manifest_duration_seconds = 0.0
        self.available_sub_languages = []

        # ---- متغيرات المعاينة الحية ----
        self.preview_process = None
        self.ffplay_hwnd = None
        self.current_preview_url = ""
        self.preview_active = False
        self.preview_paused = False
        self.web_preview_active = False
        self.web_preview_muted = False
        self.web_preview_kind = ""
        self.web_preview_video_url = ""
        self.web_preview_audio_url = ""
        self.web_preview_generation = 0
        self._preview_proxy_lock = threading.RLock()
        self._preview_proxy_session = None
        self._last_preview_native_args = None
        self.preview_control_height = 35
        self.pause_preview_btn = None
        self.preview_window_title = None
        self.preview_attach_attempts = 0
        self.preview_sync_after_id = None
        self.preview_window_attached = False
        self.preview_media_verified = False
        self.preview_generation = 0
        self.preview_aux_process_lock = threading.Lock()
        self.preview_aux_processes = {}
        self.analysis_process_lock = threading.Lock()
        self.analysis_processes = {}
        self.static_thumbnail_image = None
        self.static_thumbnail_analysis_id = 0
        self.verified_snapshot_url = ""
        self.verified_snapshot_analysis_id = 0
        self._cached_thumbnail_base64 = ""

        # ---- متغير لتخزين الرابط المباشر المستخرج من yt-dlp ----
        self.direct_video_url = None
        self.m3u8_variant_urls = {}
        self.m3u8_audio_urls = {}
        self.m3u8_variant_heights = {}
        self.video_only_format_ids = set()
        self.direct_formats_inspected = False

        install_runtime_controls(self)
        mark_startup("runtime_controls_installed")
        self.start_browser_media_bridge()
        mark_startup("browser_bridge_started")

        # ---- مزامنة أبعاد المعاينة الحية مع مساحة العرض ----
        self.window.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.after_id = self.window.after(100, self.process_log_queue)
        self.url_entry.bind("<KeyRelease>", self.on_url_change)
        self.url_entry.bind("<ButtonRelease>", self.on_url_change)
        self.url_entry.bind("<<Paste>>", self.on_url_change)

        self.window.after(100, self.ensure_dependencies)
        threading.Thread(
            target=self._cleanup_orphaned_temp_workspaces,
            daemon=True,
        ).start()
        mark_startup("engine_init_complete")

    def _cleanup_orphaned_temp_workspaces(self, min_age_seconds=60.0):
        """Remove stale .video_downloader_* parallel workspaces left by force-closed runs."""
        with self.state_lock:
            if self.state != "IDLE":
                return
        candidates = []
        try:
            current_folder = str(self.folder_var.get() or "").strip()
            if current_folder:
                candidates.append(current_folder)
        except Exception:
            pass
        candidates.append(os.path.expanduser("~/Downloads"))
        seen_dirs = set()
        now_ts = time.time()
        for base_dir in candidates:
            if not base_dir:
                continue
            norm_base = os.path.normcase(os.path.abspath(base_dir))
            if norm_base in seen_dirs or not os.path.isdir(base_dir):
                continue
            seen_dirs.add(norm_base)
            try:
                with os.scandir(base_dir) as entries:
                    for entry in entries:
                        if not entry.name.startswith(".video_downloader_"):
                            continue
                        if not entry.is_dir(follow_symlinks=False):
                            continue
                        try:
                            age = now_ts - entry.stat(follow_symlinks=False).st_mtime
                            if age < float(min_age_seconds):
                                continue
                            shutil.rmtree(entry.path, ignore_errors=True)
                        except OSError:
                            continue
            except OSError:
                continue


    def begin_download_operation(self, clear_verification_offer=True):
        """إنشاء معرّف يمنع أي محاولة قديمة من الاستيقاظ بعد المسح."""
        if hasattr(self, "clear_mirrored_direct_job"):
            self.clear_mirrored_direct_job()
        if clear_verification_offer:
            self.clear_file_verification_offer()
            with self.file_verification_lock:
                self.file_verification_blocked_operation_ids.clear()
        with self.download_operation_lock:
            self.download_operation_id += 1
            operation_id = self.download_operation_id
            self.adaptive_connections.reset_runtime_profiles()
            self.cancel_event.clear()
            self.download_paused = False
            self._download_paused_seconds_total = 0.0
            self._download_pause_started_at = None
            self.download_resume_event.set()
            self._download_committed_operation_id = None
            self._download_cancelled_operation_id = None
            self.download_processes[operation_id] = set()
        return operation_id

    def is_download_operation_active(self, operation_id):
        with self.download_operation_lock:
            return (
                operation_id == self.download_operation_id
                and not self.cancel_event.is_set()
            )

    def register_download_process(self, operation_id, process):
        with self.download_operation_lock:
            active = (
                operation_id == self.download_operation_id
                and not self.cancel_event.is_set()
            )
            if active:
                self.download_processes.setdefault(operation_id, set()).add(process)
                self.current_process = process
        if not active:
            self.terminate_process_safely(process)
        elif self.download_paused and not self.suspend_download_process(process):
            if process.poll() is None:
                self.window.after(0, self.abort_download_pause)
        return active

    def suspend_download_process(self, process):
        if process is None or process.poll() is not None:
            return False
        try:
            if psutil is not None:
                root = psutil.Process(process.pid)
                process_tree = [root, *root.children(recursive=True)]
                suspended = []
                for child in reversed(process_tree):
                    try:
                        child.suspend()
                        suspended.append(child)
                    except psutil.NoSuchProcess:
                        continue
                    except psutil.Error as error:
                        for suspended_process in reversed(suspended):
                            try:
                                suspended_process.resume()
                            except psutil.Error:
                                pass
                        TECHNICAL_LOGGER.warning("Could not pause downloader process tree: %s", error)
                        return False
                with self.download_pause_lock:
                    self.suspended_download_processes.extend(suspended)
                return bool(suspended)
            if sys.platform == "win32":
                ntdll = ctypes.WinDLL("ntdll")
                suspend_process = ntdll.NtSuspendProcess
                suspend_process.argtypes = [wintypes.HANDLE]
                suspend_process.restype = wintypes.LONG
                result = suspend_process(wintypes.HANDLE(int(process._handle)))
                if result != 0:
                    TECHNICAL_LOGGER.warning("NtSuspendProcess returned status 0x%08X", result & 0xFFFFFFFF)
                return result == 0
            os.kill(process.pid, signal.SIGSTOP)
            return True
        except (AttributeError, OSError, ValueError) as error:
            TECHNICAL_LOGGER.warning("Could not pause downloader process: %s", error)
            return False
        except Exception as error:
            TECHNICAL_LOGGER.warning("Could not pause downloader process: %s", error)
            return False

    def resume_download_process(self, process):
        try:
            if psutil is not None:
                if process is None:
                    with self.download_pause_lock:
                        suspended = list(self.suspended_download_processes)
                        self.suspended_download_processes.clear()
                    for suspended_process in reversed(suspended):
                        try:
                            suspended_process.resume()
                        except psutil.Error:
                            continue
                    return True
                target_pids = {int(process.pid)}
                try:
                    root = psutil.Process(process.pid)
                    target_pids.update(child.pid for child in root.children(recursive=True))
                except psutil.Error:
                    pass
                with self.download_pause_lock:
                    to_resume = [p for p in self.suspended_download_processes if p.pid in target_pids]
                    self.suspended_download_processes = [
                        p for p in self.suspended_download_processes if p.pid not in target_pids
                    ]
                if not to_resume and process.poll() is None:
                    try:
                        root = psutil.Process(process.pid)
                        to_resume = [root, *root.children(recursive=True)]
                    except psutil.Error:
                        to_resume = []
                for suspended_process in reversed(to_resume):
                    try:
                        suspended_process.resume()
                    except psutil.Error:
                        continue
                return True
            if process is None or process.poll() is not None:
                return False
            if sys.platform == "win32":
                ntdll = ctypes.WinDLL("ntdll")
                resume_process = ntdll.NtResumeProcess
                resume_process.argtypes = [wintypes.HANDLE]
                resume_process.restype = wintypes.LONG
                return resume_process(wintypes.HANDLE(int(process._handle))) == 0
            os.kill(process.pid, signal.SIGCONT)
            return True
        except (AttributeError, OSError, ValueError) as error:
            TECHNICAL_LOGGER.warning("Could not resume downloader process: %s", error)
            return False
        except Exception as error:
            TECHNICAL_LOGGER.warning("Could not resume downloader process: %s", error)
            return False

    def pause_download(self):
        with self.state_lock:
            main_downloading = (self.state == "DOWNLOADING")
            is_idle = (self.state == "IDLE")
            if main_downloading:
                self.state = "PAUSED"
        if not main_downloading:
            if is_idle and hasattr(self, "pause_mirrored_direct_download"):
                return self.pause_mirrored_direct_download()
            return False
        with self.download_operation_lock:
            if self.download_paused:
                return True
            self.download_paused = True
            self._download_pause_started_at = time.time()
            self.download_resume_event.clear()
            processes = {
                process
                for process_set in self.download_processes.values()
                for process in process_set
            }
            if self.current_process is not None:
                processes.add(self.current_process)
            processes.update(self.parallel_processes)
        pause_failed = False
        for process in processes:
            if process is not None and process.poll() is None:
                pause_failed = not self.suspend_download_process(process) or pause_failed
        if pause_failed:
            self.abort_download_pause()
            return False
        if self.browser_queue_current_id:
            item = next(
                (entry for entry in self.browser_download_queue if entry.get("id") == self.browser_queue_current_id),
                None,
            )
            if item:
                item["status"] = "Paused"
                self.update_browser_queue_view()
        if hasattr(self, "pause_download_btn"):
            self.pause_download_btn.configure(text="Resume", command=self.resume_download, state="normal")
        self.set_status("Download paused", "warning")
        return True

    def abort_download_pause(self):
        with self.download_operation_lock:
            if not self.download_paused:
                return
            self.download_paused = False
            self._download_paused_seconds_total = 0.0
            self._download_pause_started_at = None
            self.download_resume_event.set()
            processes = {
                process
                for process_set in self.download_processes.values()
                for process in process_set
            }
            if self.current_process is not None:
                processes.add(self.current_process)
            processes.update(self.parallel_processes)
        for process in processes:
            self.resume_download_process(process)
        with self.state_lock:
            if self.state == "PAUSED":
                self.state = "DOWNLOADING"
        if hasattr(self, "pause_download_btn"):
            self.pause_download_btn.configure(text="Pause", command=self.pause_download)
        if self.browser_queue_current_id:
            item = next(
                (entry for entry in self.browser_download_queue if entry.get("id") == self.browser_queue_current_id),
                None,
            )
            if item:
                item["status"] = "Downloading"
                self.update_browser_queue_view()
        self.set_status("Could not pause this download. It is still running.", "error")

    def resume_download(self):
        with self.download_operation_lock:
            if not self.download_paused:
                was_main_paused = False
            else:
                was_main_paused = True
                self.download_paused = False
                if getattr(self, "_download_pause_started_at", None):
                    self._download_paused_seconds_total = float(getattr(self, "_download_paused_seconds_total", 0.0) or 0.0) + max(0.0, time.time() - float(self._download_pause_started_at))
                self._download_pause_started_at = None
                self.download_resume_event.set()
                processes = {
                    process
                    for process_set in self.download_processes.values()
                    for process in process_set
                }
                if self.current_process is not None:
                    processes.add(self.current_process)
                processes.update(self.parallel_processes)
        if not was_main_paused:
            with self.state_lock:
                is_idle = (self.state == "IDLE")
            if is_idle and hasattr(self, "resume_mirrored_direct_download"):
                return self.resume_mirrored_direct_download()
            return False
        for process in processes:
            self.resume_download_process(process)
        with self.state_lock:
            if self.state == "PAUSED":
                self.state = "DOWNLOADING"
        if self.browser_queue_current_id:
            self.browser_queue_running = True
            item = next(
                (entry for entry in self.browser_download_queue if entry.get("id") == self.browser_queue_current_id),
                None,
            )
            if item:
                item["status"] = "Downloading"
                self.update_browser_queue_view()
        if hasattr(self, "pause_download_btn"):
            self.pause_download_btn.configure(text="Pause", command=self.pause_download)
        self.set_status("Download in progress...", "download")
        return True

    def wait_for_download_resume(self, operation_id):
        while self.download_paused and self.is_download_operation_active(operation_id):
            self.download_resume_event.wait(0.2)
        return self.is_download_operation_active(operation_id)

    def unregister_download_process(self, operation_id, process):
        with self.download_operation_lock:
            processes = self.download_processes.get(operation_id)
            if processes is not None:
                processes.discard(process)
                if not processes:
                    self.download_processes.pop(operation_id, None)
            if self.current_process is process:
                self.current_process = None

    def cancel_active_download(self):
        """إلغاء العملية الحالية وفترات انتظارها وإنهاء شجرة عملياتها."""
        with self.download_operation_lock:
            if (
                self._download_success_commit_operation_id is not None
                or self._download_committed_operation_id
                == self.download_operation_id
            ):
                return
            if not self.cancel_event.is_set():
                self._download_cancelled_operation_id = (
                    self.download_operation_id
                )
            self.download_operation_id += 1
            self.cancel_event.set()
            self.download_paused = False
            self._download_paused_seconds_total = 0.0
            self._download_pause_started_at = None
            self.download_resume_event.set()
            processes = {
                process
                for operation_processes in self.download_processes.values()
                for process in operation_processes
            }
            if self.current_process is not None:
                processes.add(self.current_process)
            processes.update(self.parallel_processes)
            self.download_processes.clear()
            self.parallel_processes = []
        if psutil is not None:
            self.resume_download_process(None)
        else:
            for process in processes:
                self.resume_download_process(process)
        for process in processes:
            self.terminate_process_safely(process)
        with self.download_operation_lock:
            self.current_process = None

    def clear_all(self):
        # المسح يعني إلغاء التحميل الجاري أو التهدئة المؤجلة أيضاً. كان فحص
        # العملية وحدها يسمح لخيط نائم بأن يستيقظ لاحقاً ويبدأ رابطاً قديماً.
        self.clear_file_verification_offer()
        with self.state_lock:
            was_idle = (self.state == "IDLE")
        if was_idle and hasattr(self, "cancel_mirrored_direct_download"):
            self.cancel_mirrored_direct_download()
        if hasattr(self, "clear_mirrored_direct_job"):
            self.clear_mirrored_direct_job()
        self.cancel_active_download()

        with self.state_lock:
            self.analysis_id += 1
            self.state = "IDLE"
            self.current_analysis_url = ""
            self.video_info = None
            self.manifest_duration_url = ""
            self.manifest_duration_seconds = 0.0
        self.cancel_analysis_processes()
        self.log_text.delete("1.0", "end")
        with self.log_history_lock:
            self.log_history.clear()
        try:
            while True:
                self.log_queue.get_nowait()
        except queue.Empty:
            pass
        self.url_entry.delete(0, "end")
        self.filename_var.set("")
        self.on_url_change()
        self.referer_var.set("")
        self.use_referer_var.set(False)
        self.referer_entry.pack_forget()
        self.referer_entry.configure(state="disabled")
        self.use_browser_cookies_var.set(False)
        self.browser_cookies_var.set("chrome")
        self.use_cookie_file_var.set(False)
        self.cookie_file_var.set("")
        self.toggle_cookie_file_entry()
        self.clear_browser_capture_context()
        self.custom_headers_entry.delete(0, "end")
        self.use_normal_subs_var.set(False)
        self.use_auto_subs_var.set(False)
        self.embed_subs_var.set(False)
        self.available_sub_languages = []
        self.refresh_subtitle_language_options()
        self.progress_bar.set(0)
        self.speed_label.configure(text="Speed: --")
        self.size_label.configure(text="Size: --")
        self.eta_label.configure(text="ETA: --")
        self.total_time_label.configure(text="Total time: --")
        self.avg_speed_label.configure(text="Overall avg: --")
        self._last_elapsed_update = 0
        if self.info_frame.winfo_ismapped():
            self.info_frame.pack_forget()
        if hasattr(self, "info_playlist_btn"):
            self.info_playlist_btn.pack_forget()
        self.info_title_label.configure(text="Title: --")
        self.info_duration_label.configure(text="Duration: --")
        self.info_resolution_label.configure(text="Resolution: --")
        self.info_size_label.configure(text="Approx. Size: --")
        self.info_format_label.configure(text="Format: --")
        self.video_format_var.set("Select video format")
        self.audio_format_var.set("Select audio format")
        self.video_format_option.configure(values=["No formats"])
        self.audio_format_option.configure(values=["No formats"])
        
        self.video_format_option.configure(state="normal")
        self.audio_format_option.configure(state="normal")
        self.download_video_btn.configure(state="normal")
        self.download_audio_btn.configure(state="normal")

        self.is_m3u8 = False
        self.is_direct_media = False
        self.direct_video_url = None
        self.m3u8_variant_urls = getattr(self, "m3u8_variant_urls", {})
        self.m3u8_audio_urls = getattr(self, "m3u8_audio_urls", {})
        self.m3u8_variant_heights = getattr(self, "m3u8_variant_heights", {})
        self.video_only_format_ids = getattr(self, "video_only_format_ids", set())
        self.m3u8_variant_urls.clear()
        self.m3u8_audio_urls.clear()
        self.m3u8_variant_heights.clear()
        self.video_only_format_ids.clear()
        self.direct_formats_inspected = False
        self.final_size_str = "Unknown"
        self.final_size_bytes = 0
        self.download_start_time = None
        self.download_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")
        self.log_message("Cleared all data and reset interface.")
        self.close_preview(clear_snapshot=True)
        # إخفاء شريط الترجمة عند مسح البيانات لأن الرابط أصبح فارغاً
        if hasattr(self, 'subs_frame'):
            self.set_subtitles_frame_visibility(False)


    def record_log_entry(self, message):
        """حفظ كل سطر مرة واحدة بعد تنقيته، حتى إن لم يُعرض مباشرة في الواجهة."""
        timestamp = datetime.now().strftime("%H:%M:%S")
        # سجل المشاركة قد يُرسل إلى الدعم أو إلى شخص آخر؛ لا نترك فيه تواقيع
        # الروابط المؤقتة أو معرّفات الجلسة حتى لو جاء السطر من أداة خارجية.
        entry = f"[{timestamp}] {redact_technical_text(message)}"
        with self.log_history_lock:
            self.log_history.append(entry)
        return entry

    def enqueue_log_entry(self, entry):
        """إضافة غير حاجبة مع إسقاط أقدم سطر مرئي عند امتلاء الصف."""
        try:
            self.log_queue.put_nowait(entry)
            return
        except queue.Full:
            pass
        try:
            self.log_queue.get_nowait()
        except queue.Empty:
            pass
        try:
            self.log_queue.put_nowait(entry)
        except queue.Full:
            pass

    def log_message(self, message, force=False):
        entry = self.record_log_entry(message)
        self.enqueue_log_entry(entry)
        TECHNICAL_LOGGER.info("Application event | %s", message)

    def log_download_output(self, label, line, parsed=False):
        """حفظ خرج التحميل كاملاً مع عرض تقدّم مختصر لا يعيق عملية التنزيل."""
        normalized = line.lower()
        is_progress = parsed or "[download]" in normalized
        is_important = (
            "error" in normalized
            or "warning" in normalized
            or "failed" in normalized
            or "destination:" in normalized
            or "100%" in normalized
        )

        prefix = f"[{label}] " if label else ""
        if not is_progress or is_important:
            entry = self.record_log_entry(f"{prefix}{line}")
            self.enqueue_log_entry(entry)
            if "error" in normalized or "warning" in normalized or "failed" in normalized:
                TECHNICAL_LOGGER.warning("Downloader output | %s", entry)
            return

        stream_key = label or "Download"
        now = time.monotonic()
        with self.progress_update_lock:
            last_update = self.last_download_log_update.get(stream_key, 0)
            if now - last_update < self.download_log_interval:
                return
            self.last_download_log_update[stream_key] = now
        entry = self.record_log_entry(f"{prefix}{line}")
        self.enqueue_log_entry(entry)

    def flush_log_queue(self):
        entries = []
        try:
            while len(entries) < 250:
                entries.append(self.log_queue.get_nowait())
        except queue.Empty:
            pass
        if entries:
            with self.log_history_lock:
                self.log_text.insert("end", "\n".join(entries) + "\n")
                try:
                    line_count = int(self.log_text.index("end-1c").split(".", 1)[0])
                    excess = line_count - LOG_WIDGET_MAX_LINES
                    if excess > 0:
                        self.log_text.delete("1.0", f"{excess + 1}.0")
                except Exception as error:
                    TECHNICAL_LOGGER.debug("Could not trim visible download log: %s", error)
                self.log_text.see("end")
                self.app_state.update({"logs": self.log_text.get("1.0", "end-1c")})

    def process_log_queue(self):
        self.flush_log_queue()
        self.after_id = self.window.after(100, self.process_log_queue)

    def save_download_log(self, filepath=None):
        self.flush_log_queue()
        with self.log_history_lock:
            history = list(self.log_history)
        if not history:
            self.notify_user("There is no log to save yet.", "warning", "Download Log")
            return False
        if not filepath:
            self.notify_user("Choose a location in the web app to save the log.", "warning", "Download Log")
            return False
        try:
            with open(filepath, "w", encoding="utf-8") as logfile:
                logfile.write("\n".join(history) + "\n")
            self.log_message(f"📄 Download log saved to: {filepath}")
            return True
        except OSError as error:
            self.notify_user(f"Could not save the log: {error}", "error", "Download Log")
            return False

    def save_technical_log(self, filepath=None):
        for handler in TECHNICAL_LOGGER.handlers:
            try:
                handler.flush()
            except Exception:
                pass
        if not os.path.isfile(TECHNICAL_LOG_PATH):
            self.notify_user("There is no technical log to save yet.", "warning", "Technical Log")
            return False
        if not filepath:
            self.notify_user("Choose a location in the web app to save the log.", "warning", "Technical Log")
            return False
        try:
            shutil.copyfile(TECHNICAL_LOG_PATH, filepath)
            self.log_message(f"📄 Technical log saved to: {filepath}")
            return True
        except OSError as error:
            TECHNICAL_LOGGER.error("Technical log export failed", exc_info=True)
            self.notify_user(f"Could not save the technical log: {error}", "error", "Technical Log")
            return False

    def update_progress(self, percent, speed="--", size="--", eta="--", stream_key="Download", force=False):
        """تحديث مرئي محدود زمنيًا حتى لا تصبح الواجهة عنق زجاجة للبث المجزأ."""
        now = time.monotonic()
        with self.progress_update_lock:
            last_update = self.last_progress_update.get(stream_key, 0)
            if not force and percent < 100 and now - last_update < self.download_log_interval:
                return
            self.last_progress_update[stream_key] = now

        def apply_update():
            self.progress_bar.set(percent / 100.0)
            self.speed_label.configure(text=f"Speed: {speed}")
            self.size_label.configure(text=f"Size: {size}")
            self.eta_label.configure(text=f"ETA: {eta}")

        if threading.current_thread() is threading.main_thread():
            apply_update()
        else:
            self.window.after(0, apply_update)

    def start_indeterminate_progress(self):
        self.progress_bar.configure(mode="indeterminate")
        self.progress_bar.start()

    def stop_indeterminate_progress(self):
        self.progress_bar.stop()
        self.progress_bar.configure(mode="determinate")
        self.progress_bar.set(1)

    def reset_progress(self):
        self.progress_bar.stop()
        self.progress_bar.configure(mode="determinate")
        self.progress_bar.set(0)
        self.app_state.update({"p2p_stats": ""})

    def update_stats_after_download(
        self,
        elapsed_seconds,
        avg_speed_mib,
        total_size_str,
        transfer_elapsed_seconds=None,
        validation_elapsed_seconds=0,
        observed_transfer_mib=0,
        transfer_operation_avg_mib=0,
    ):
        self.window.after(0, lambda: self.set_status("Download complete", "success"))
        if elapsed_seconds < 60:
            time_str = f"{elapsed_seconds:.1f}s"
        else:
            minutes = int(elapsed_seconds // 60)
            seconds = int(elapsed_seconds % 60)
            time_str = f"{minutes}m {seconds}s"
        self.total_time_label.configure(text=f"Total time: {time_str}")
        if avg_speed_mib > 0:
            avg_speed_str = f"{avg_speed_mib:.2f} MiB/s"
        else:
            avg_speed_str = "--"
        self.avg_speed_label.configure(text=f"Overall avg: {avg_speed_str}")
        self.log_message(f"📊 Download stats: Time = {time_str}, Avg speed = {avg_speed_str}, Size = {total_size_str}")
        if transfer_elapsed_seconds is not None:
            transfer_elapsed = max(0.0, float(transfer_elapsed_seconds))
            validation_elapsed = max(0.0, float(validation_elapsed_seconds))
            observed_transfer = max(0.0, float(observed_transfer_mib))
            transfer_operation_avg = max(
                0.0,
                float(transfer_operation_avg_mib),
            )
            self.log_message(
                "📊 Timing breakdown: transfer operation="
                f"{transfer_elapsed:.1f}s, validation={validation_elapsed:.1f}s, "
                f"total user wait={max(0.0, float(elapsed_seconds)):.1f}s."
            )
            if observed_transfer > 0:
                self.log_message(
                    "📊 Final observed transfer throughput="
                    f"{observed_transfer:.2f} MiB/s; transfer-operation effective "
                    f"average={transfer_operation_avg:.2f} MiB/s; "
                    f"overall effective average={avg_speed_str}."
                )

    def update_running_elapsed(self):
        """تحديث الوقت الكلي المُنقَضي أثناء التحميل LiveData."""
        if not self.download_start_time:
            return
        now = time.monotonic()
        if hasattr(self, '_last_elapsed_update') and now - self._last_elapsed_update < 2.0:
            return
        self._last_elapsed_update = now
        paused_total = float(getattr(self, "_download_paused_seconds_total", 0.0) or 0.0)
        pause_started = getattr(self, "_download_pause_started_at", None)
        if pause_started:
            paused_total += max(0.0, time.time() - float(pause_started))
        elapsed = max(0.0, (time.time() - self.download_start_time) - paused_total)
        if elapsed < 60:
            time_str = f"{elapsed:.0f}s"
        else:
            minutes = int(elapsed // 60)
            seconds = int(elapsed % 60)
            time_str = f"{minutes}m {seconds}s"
        self.total_time_label.configure(text=f"Total time: {time_str}")


    def cancel_task(self):
        self.clear_file_verification_offer()
        with self.state_lock:
            was_idle = (self.state == "IDLE")
        if was_idle and hasattr(self, "cancel_mirrored_direct_download"):
            self.cancel_mirrored_direct_download()
        self.cancel_active_download()
        with self.state_lock:
            self.state = "IDLE"
        if hasattr(self, "pause_download_btn"):
            self.pause_download_btn.configure(state="disabled", text="Pause", command=self.pause_download)
        if hasattr(self, "download_btn"):
            self.download_btn.configure(state="normal")
        if hasattr(self, "cancel_btn"):
            self.cancel_btn.configure(state="disabled")
        if hasattr(self, "analyze_btn"):
            self.analyze_btn.configure(state="normal")
        self.cancel_analysis_processes(invalidate=True)
        self.close_preview()
        self.set_status("Task cancelled", "warning")

    def on_closing(self):
        if self._closing:
            return
        self._closing = True
        # إبطال خيوط التهدئة أولاً حتى لا تبدأ عملية جديدة بعد إغلاق النافذة.
        with self.dependency_prompt_lock:
            self.dependency_prompt = None
            self.app_state.update({"dependency_prompt": None})
            if self._dependency_prompt_event:
                self._dependency_prompt_event.set()
                self._dependency_prompt_event = None
        if hasattr(self, "cancel_all_direct_downloads"):
            self.cancel_all_direct_downloads()
        self.cancel_active_download()
        self.cancel_analysis_processes(invalidate=True)
        self.close_preview()
        stop_browser_media_bridge(self)
        if hasattr(self, 'after_id'):
            self.window.after_cancel(self.after_id)
        self.window.destroy()


    def run(self):
        self.window.mainloop()
