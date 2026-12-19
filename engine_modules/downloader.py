"""Core download execution, adaptive tuning, range transfers, and parallel streams."""

from .shared import *


class DownloadExecutionMixin:
    # -------------------- دوال التحميل (بدون تغيير) --------------------
    def parse_ytdlp_output(self, line, stream_key="Download"):
        cleaned = re.sub(r'^\[?download\]?\s*', '', line, flags=re.IGNORECASE)
        if is_completed_download_output(line):
            size_match = re.search(
                r'of\s+([\d.]+(?:MiB|KiB|GiB|MB|KB|GB|B))\b',
                cleaned,
                re.IGNORECASE,
            )
            if size_match:
                completed_size_str = size_match.group(1)
                completed_bytes = self.parse_size_to_bytes(completed_size_str)
                self.final_size_bytes += completed_bytes
                self.final_size_str = self.format_file_size(self.final_size_bytes)

        match = re.search(
            r'(\d+(?:\.\d+)?)%\s+of\s*~?\s*([\d.]+(?:MiB|KiB|GiB|MB|KB|GB|B))\s+at\s+([\d.]+(?:MiB|KiB|GiB|MB|KB|GB|B)/s)\s+ETA\s+([\d:]+)',
            cleaned, re.IGNORECASE)
        if match:
            percent = float(match.group(1))
            size = match.group(2)
            speed = match.group(3)
            eta = match.group(4)
            self.update_progress(percent, speed, size, eta, stream_key=stream_key)
            return True
        match2 = re.search(r'(\d+(?:\.\d+)?)%\s+at\s+([\d.]+(?:MiB|KiB|GiB|MB|KB|GB|B)/s)\s+ETA\s+([\d:]+)', cleaned,
                           re.IGNORECASE)
        if match2:
            percent = float(match2.group(1))
            speed = match2.group(2)
            text_eta = match2.group(3)
            self.update_progress(percent, speed, "--", text_eta, stream_key=stream_key)
            return True
        aria2_match = re.search(
            r'\[#\w+\s+[\d.]+(?:MiB|KiB|GiB|MB|KB|GB|B)/([\d.]+(?:MiB|KiB|GiB|MB|KB|GB|B))\((\d+)%\)\s+CN:\d+(?:\s+SD:\d+)?\s+DL:([\d.]+(?:MiB|KiB|GiB|MB|KB|GB|B))(?:\s+UL:[\d.]+(?:MiB|KiB|GiB|MB|KB|GB|B))?(?:\s+ETA:([\d:hms]+))?\]',
            line, re.IGNORECASE,
        )
        if aria2_match:
            size = aria2_match.group(1)
            percent = float(aria2_match.group(2))
            speed = f"{aria2_match.group(3)}/s"
            eta = aria2_match.group(4) or "--"
            self.update_progress(percent, speed, size, eta, stream_key=stream_key)
            return True
        match3 = re.search(r'(\d+(?:\.\d+)?)%', cleaned)
        if match3:
            percent = float(match3.group(1))
            self.update_progress(percent, "--", "--", "--", stream_key=stream_key)
            return True
        return False

    @staticmethod
    def parse_size_to_bytes(size_text):
        match = re.fullmatch(
            r'([\d.]+)(B|KiB|MiB|GiB|KB|MB|GB)',
            str(size_text or '').strip(),
            re.IGNORECASE,
        )
        if not match:
            return 0
        value = float(match.group(1))
        unit = match.group(2).lower()
        factors = {
            'b': 1,
            'kib': 1024,
            'mib': 1024 ** 2,
            'gib': 1024 ** 3,
            'kb': 1000,
            'mb': 1000 ** 2,
            'gb': 1000 ** 3,
        }
        return int(value * factors[unit])

    def _get_user_download_speed_limit(self):
        raw_limit = (
            self.max_download_limit_var.get()
            if hasattr(self, "max_download_limit_var")
            else "0"
        )
        return normalize_aria2_speed_limit(raw_limit)

    @staticmethod
    def _format_ytdlp_rate_bytes(bytes_per_sec):
        value = max(1024, int(bytes_per_sec))
        mib = 1024 * 1024
        if value >= mib and value % mib == 0:
            return f"{value // mib}M"
        return f"{max(1, int(round(value / 1024.0)))}K"

    def probe_direct_file_ranges(self, url, request_headers):
        """التحقق من الحجم ودعم النطاقات قبل بدء تنزيل مباشر متعدد الاتصالات."""
        return probe_direct_ranges(url, request_headers)

    def get_direct_media_output_path(self, output_path, url, output_name=""):
        """إنشاء اسم قصير وآمن لملف مباشر لا يملك قالباً من yt-dlp."""
        page_url = self.url_entry.get().strip()
        page_title = self.get_browser_capture_metadata(page_url).get("title", "")
        title = page_title or (self.video_info or {}).get("title") or "video"
        extension = os.path.splitext(urlparse(url).path)[1].lower() or ".mp4"
        filename = f"{self.safe_output_name(output_name or title)[:110]}{extension}"
        return self.next_available_path(os.path.join(output_path, filename))

    def download_direct_media_with_ranges(
        self, direct_url, output_path, referer, fallback_url, request_args,
        operation_id, output_name="",
    ):
        """تنزيل ملف مباشر بالنطاقات عند دعم الخادم لها، مع رجوع آمن للمسار المعتاد."""
        with self.state_lock:
            self.state = "DOWNLOADING"
        try:
            if not self.is_download_operation_active(operation_id):
                return
            self.reset_progress()
            self.download_start_time = time.time()
            self.final_size_str = "Unknown"
            self.final_size_bytes = 0
            if self.use_cookie_file_var.get() or self.use_browser_cookies_var.get():
                self.log_message(
                    "ℹ️ Direct file requires the selected cookie source; using the standard downloader."
                )
                self.download_worker(
                    fallback_url, output_path, None, request_args,
                    operation_id=operation_id,
                    output_name=output_name,
                )
                return
            headers = self.get_browser_capture_http_headers(referer)
            headers.update(self.get_headers_from_ytdlp_args(request_args))
            total_size = self.probe_direct_file_ranges(direct_url, headers)
            effective_connections = max(
                1,
                min(
                    DIRECT_FILE_CONNECTIONS,
                    self.adaptive_connections.max_connections,
                ),
            )
            effective_min_range_size = min(
                DIRECT_FILE_MINIMUM_RANGE_SIZE,
                max(64 * 1024, total_size // effective_connections),
            )
            if total_size < 64 * 1024:
                self.log_message(
                    "ℹ️ Direct file does not expose usable byte ranges; using the standard downloader."
                )
                self.download_worker(
                    fallback_url, output_path, None, request_args,
                    operation_id=operation_id,
                    output_name=output_name,
                )
                return

            output_file = self.get_direct_media_output_path(
                output_path, direct_url, output_name=output_name,
            )
            self.log_message(
                "Downloading direct file with verified parallel byte ranges..."
            )

            def report_progress(downloaded_bytes, expected_bytes, elapsed):
                speed_mib = downloaded_bytes / (1024 * 1024) / max(elapsed, 0.001)
                remaining_seconds = max(expected_bytes - downloaded_bytes, 0) / max(
                    speed_mib * 1024 * 1024,
                    1,
                )
                self.update_progress(
                    downloaded_bytes * 100 / expected_bytes,
                    f"{speed_mib:.2f}MiB/s",
                    self.format_file_size(downloaded_bytes),
                    self.format_remaining_time(remaining_seconds),
                )

            def report_connections(conn_snapshot):
                self._active_direct_connections = [dict(c) for c in (conn_snapshot or [])]
                self.app_state.update({"direct_connections": self._active_direct_connections})

            self._active_direct_connections = []
            self.app_state.update({"direct_connections": []})
            user_dl_bytes = parse_speed_limit_bytes_per_sec(
                self._get_user_download_speed_limit()
            )
            speed_kw = (
                {"max_speed_bytes_per_sec": user_dl_bytes}
                if user_dl_bytes > 0
                else {}
            )
            result = download_file_with_ranges(
                direct_url,
                output_file,
                total_size,
                headers=headers,
                connections=effective_connections,
                minimum_range_size=effective_min_range_size,
                cancel_check=lambda: not self.is_download_operation_active(operation_id),
                pause_check=lambda: self.download_paused,
                progress_callback=report_progress,
                connection_callback=report_connections,
                **speed_kw,
            )
            self.final_size_bytes = result.size_bytes
            self.final_size_str = self.format_file_size(self.final_size_bytes)
            self._last_succeeded_operation_id = operation_id
            paused_total = float(getattr(self, "_download_paused_seconds_total", 0.0) or 0.0)
            elapsed = max(0.001, float(result.elapsed_seconds) - paused_total)
            average_speed = self.final_size_bytes / (1024 * 1024) / elapsed
            self.log_message("✅ Direct file downloaded successfully with parallel ranges!")
            self.update_progress(100, "--", self.final_size_str, "00:00", force=True)
            self.update_stats_after_download(elapsed, average_speed, self.final_size_str)
            self.offer_file_verification(output_file, operation_id)
        except DirectRangeRateLimited as error:
            self.block_file_verification(operation_id)
            if self.is_download_operation_active(operation_id):
                self.log_message(
                    "⚠️ The direct server rate limited parallel ranges; "
                    f"using the standard downloader after {error.retry_after_seconds}s."
                )
                if error.retry_after_seconds:
                    if self.cancel_event.wait(min(error.retry_after_seconds, 120)):
                        return
                self.download_worker(
                    fallback_url,
                    output_path,
                    None,
                    request_args,
                    operation_id=operation_id,
                    output_name=output_name,
                )
                return
        except Exception as error:
            self.block_file_verification(operation_id)
            if not self.is_download_operation_active(operation_id):
                self.log_message("Download cancelled by user.")
            else:
                TECHNICAL_LOGGER.exception("Direct range download failed")
                self.log_message(
                    "⚠️ Parallel direct download was rejected by the server; "
                    "falling back to the standard downloader."
                )
                self.download_worker(
                    fallback_url, output_path, None, request_args,
                    operation_id=operation_id,
                    output_name=output_name,
                )
                return
            self.reset_progress()
        finally:
            self._active_direct_connections = []
            self.app_state.update({"direct_connections": []})
            if self.is_download_operation_active(operation_id):
                self.current_process = None
                self.download_btn.configure(state="normal")
                self.cancel_btn.configure(state="disabled")
                with self.state_lock:
                    self.state = "IDLE"

    def download_worker(
        self,
        url,
        output_path,
        format_code=None,
        request_args=None,
        adaptive_connections=None,
        adaptive_attempt=0,
        clean_restart=False,
        operation_id=None,
        adaptive_rate_limit_mib=None,
        allow_rate_probe=None,
        stable_rate_history=(),
        operation_started_at=None,
        fragment_recovery_attempt=0,
        stall_restart_attempt=0,
        probe_state=None,
        source_refresh_attempted=False,
        recovery_state=None,
        fragment_refresh_page_url="",
        output_name="",
        extra_ytdlp_args=None,
    ):
        if operation_id is None:
            operation_id = self.begin_download_operation()
        if not self.wait_for_download_resume(operation_id):
            return
        with self.state_lock:
            self.state = "DOWNLOADING"
        process = None
        output_template = ""
        try:
            attempt_started_at = time.time()
            operation_started_at = operation_started_at or attempt_started_at
            self.is_m3u8 = (
                self.is_m3u8_stream_url(url)
                if hasattr(self, "is_m3u8_stream_url")
                else ('.m3u8' in url.lower())
            )
            is_fragmented_stream = self.is_m3u8 or (
                self.is_mpd_stream_url(url)
                if hasattr(self, "is_mpd_stream_url")
                else ('.mpd' in url.lower())
            )
            self.download_start_time = operation_started_at
            self.final_size_str = "Unknown"
            self.final_size_bytes = 0
            produced_file_path = ""
            rate_limited = False
            rate_limit_events = 0
            server_retry_after_seconds = 0
            probe_upgrade_requested = False
            next_probe_rate_mib = 0
            connection_probe_requested = False
            connection_probe_fallback_requested = False
            next_probe_connections = 0
            next_connection_rate_limit_mib = 0
            progress_seen = False
            download_phase = DOWNLOAD_PHASE_STARTING
            unavailable_fragment = False
            range_rejected = False
            failed_fragment_number = None
            stalled_restart_requested = False
            last_fragment_number = -1
            first_fragment_number = -1
            last_fragment_percent = -1.0
            last_download_activity_at = time.monotonic()
            speed_samples = deque(maxlen=8)
            attempt_had_warning = False
            stable_rate_history = tuple(
                max(2, int(rate)) for rate in (stable_rate_history or ())
            )
            if probe_state is None:
                probe_state = {
                    'tuning_phase': 'normal',
                    'trial_number': 0,
                    'stable_rate_mib': 0,
                    'stable_throughput_mib': 0.0,
                    'stable_rate_variation_mib': 0.0,
                    'candidate_rate_mib': 0,
                    'failed_rates': set(),
                    'probing_disabled': False,
                    'probe_consumed': False,
                    'candidate_proven': False,
                    'stable_connections': 0,
                    'stable_connection_throughput_mib': 0.0,
                    'stable_connection_variation_mib': 0.0,
                    'candidate_connections': 0,
                    'failed_connections': set(),
                    'rate_confirmation_pending': False,
                    'connection_confirmation_pending': False,
                    'rate_stability_confirmation_active': False,
                    'connection_stability_confirmation_active': False,
                    'stable_connection_history': (),
                    'single_unlimited_probe_attempted': False,
                    'adaptive_tuning_triggered_by_rate_limit': False,
                    'total_rate_limit_mib': 0,
                    'transfer_identity': '',
                }
            else:
                probe_state.setdefault('tuning_phase', 'normal')
                probe_state.setdefault('trial_number', 0)
                probe_state.setdefault('stable_rate_mib', 0)
                probe_state.setdefault('stable_throughput_mib', 0.0)
                probe_state.setdefault('stable_rate_variation_mib', 0.0)
                probe_state.setdefault('candidate_rate_mib', 0)
                if not isinstance(probe_state.get('failed_rates'), set):
                    probe_state['failed_rates'] = set(
                        probe_state.get('failed_rates') or ()
                    )
                probe_state.setdefault('probing_disabled', False)
                probe_state.setdefault('probe_consumed', False)
                probe_state.setdefault('candidate_proven', False)
                probe_state.setdefault('stable_connections', 0)
                probe_state.setdefault('stable_connection_throughput_mib', 0.0)
                probe_state.setdefault('stable_connection_variation_mib', 0.0)
                if not isinstance(probe_state.get('failed_connections'), set):
                    probe_state['failed_connections'] = set(
                        probe_state.get('failed_connections') or ()
                    )
                probe_state.setdefault('candidate_connections', 0)
                probe_state.setdefault('rate_confirmation_pending', False)
                probe_state.setdefault('connection_confirmation_pending', False)
                probe_state.setdefault(
                    'rate_stability_confirmation_active',
                    False,
                )
                probe_state.setdefault(
                    'connection_stability_confirmation_active',
                    False,
                )
                probe_state['stable_connection_history'] = tuple(
                    max(1, int(value))
                    for value in probe_state.get(
                        'stable_connection_history',
                        (),
                    )
                )
                probe_state.setdefault('single_unlimited_probe_attempted', False)
                probe_state.setdefault(
                    'adaptive_tuning_triggered_by_rate_limit',
                    False,
                )
                probe_state.setdefault('total_rate_limit_mib', 0)
                probe_state.setdefault('transfer_identity', '')
            if not probe_state['stable_rate_mib'] and stable_rate_history:
                probe_state['stable_rate_mib'] = stable_rate_history[-1]
            with self.progress_update_lock:
                self.last_progress_update.clear()
                self.last_download_log_update.clear()

            if is_fragmented_stream:
                self.reset_progress()
                if recovery_state is None:
                    recovery_state = {
                        'output_template': self.get_download_output_template(
                            output_path,
                            url,
                            is_manifest=True,
                            output_name=output_name,
                        ),
                        'context_url': url,
                        'duration_seconds': self.expected_media_duration_seconds(url),
                        'media_expectation': (
                            self.expected_recovery_media_expectation(url)
                        ),
                        'refresh_page_url': str(
                            fragment_refresh_page_url or ""
                        ).strip(),
                        'fragment_retry_tracker': FragmentRetryTracker(),
                        'total_fragments': 0,
                    }
                recovery_state.setdefault('total_fragments', 0)
                output_template = recovery_state['output_template']
                connection_plan = (
                    self.adaptive_connections.initial_plan(url)
                    if adaptive_connections is None
                    else None
                )
                connection_count = (
                    connection_plan.connections
                    if connection_plan is not None
                    else int(adaptive_connections)
                )
                rate_limit_mib = (
                    max(0.0, float(connection_plan.rate_limit_mib or 0))
                    if connection_plan is not None
                    else max(0.0, float(adaptive_rate_limit_mib or 0))
                )
                # احترم عدد الاتصالات الذي اختاره المتحكم التكيفي. المحاولة
                # المقيدة الأولى تمرر اتصالين صراحة، وإذا رفضهما الخادم يجب
                # أن تبقى المحاولة التالية على اتصال واحد فعلياً.
                connection_count = max(1, connection_count)
                probe_state['trial_number'] += 1
                active_total_rate_limit_mib = (
                    rate_limit_mib * connection_count if rate_limit_mib > 0 else 0
                )
                probe_state['active_connections'] = connection_count
                probe_state['active_per_connection_rate_mib'] = rate_limit_mib
                probe_state['active_total_rate_limit_mib'] = (
                    active_total_rate_limit_mib
                )
                rate_probe_enabled = (
                    rate_limit_mib > 0
                    if allow_rate_probe is None
                    else bool(allow_rate_probe)
                )
                if probe_state['probing_disabled']:
                    rate_probe_enabled = False
                base_cmd = [
                    self.get_ytdlp_executable(),
                    "--concurrent-fragments", str(connection_count),
                    "--socket-timeout", str(FRAGMENT_SOCKET_TIMEOUT_SECONDS),
                    "--retries", "10",
                    "--fragment-retries", str(FRAGMENT_RETRY_ATTEMPTS),
                    "--retry-sleep", "fragment:exp=1:5",
                    "--file-access-retries", "5",
                    "--geo-bypass",
                    "--no-mtime",
                    "--trim-filenames", "140",
                    "-o", output_template,
                ]
                user_dl_limit = self._get_user_download_speed_limit()
                user_dl_bytes = parse_speed_limit_bytes_per_sec(user_dl_limit)
                if user_dl_bytes > 0:
                    user_per_conn_bytes = max(1024, user_dl_bytes // max(1, connection_count))
                    if rate_limit_mib > 0:
                        adaptive_bytes = int(round(rate_limit_mib * 1024 * 1024))
                        effective_bytes = min(adaptive_bytes, user_per_conn_bytes)
                    else:
                        effective_bytes = user_per_conn_bytes
                    base_cmd[1:1] = [
                        "--limit-rate",
                        self._format_ytdlp_rate_bytes(effective_bytes),
                    ]
                elif rate_limit_mib > 0:
                    base_cmd[1:1] = ["--limit-rate", f"{rate_limit_mib:g}M"]
                is_audio_extract = bool(
                    extra_ytdlp_args
                    and any(arg in ("-x", "--extract-audio") for arg in extra_ytdlp_args)
                )
                if self.is_m3u8:
                    base_cmd.insert(1, "--hls-prefer-native")
                if is_audio_extract:
                    base_cmd.append("--abort-on-unavailable-fragments")
                else:
                    base_cmd.extend(build_fragment_safety_args(self.is_m3u8))
                if format_code:
                    base_cmd.extend(["-f", format_code])
                if extra_ytdlp_args:
                    base_cmd.extend(extra_ytdlp_args)
                if rate_limit_mib > 0:
                    self.log_message(
                        f"Downloading the restricted stream with {connection_count} parallel "
                        f"connections and a {rate_limit_mib} MiB/s safety cap..."
                    )
                else:
                    self.log_message(
                        f"Downloading fragmented stream with {connection_count} stable parallel connections..."
                        + (f" with format {format_code}" if format_code else "")
                    )
                self.log_message(
                    "🧪 Fragment tuning trial "
                    f"{probe_state['trial_number']}: phase={probe_state['tuning_phase']}, "
                    f"connections={connection_count}, "
                    f"per-connection cap={rate_limit_mib or 'unlimited'} MiB/s, "
                    f"actual total cap={active_total_rate_limit_mib or 'unlimited'} MiB/s, "
                    "stable total target="
                    f"{probe_state['total_rate_limit_mib'] or 'not selected'} MiB/s."
                )
            else:
                rate_limit_mib = 0
                rate_probe_enabled = False
                self.reset_progress()
                base_cmd = [
                    self.get_ytdlp_executable(),
                    "--trim-filenames", "140",
                    "-o", self.get_download_output_template(
                        output_path, url, output_name=output_name,
                    ),
                ]
                user_dl_limit = self._get_user_download_speed_limit()
                aria2_path = self.find_executable("aria2c")
                if (
                    aria2_path
                    and self.config.get("use_aria2_for_direct_files", True)
                    and should_use_aria2_for_url(url)
                ):
                    base_cmd[1:1] = build_ytdlp_aria2_args(
                        aria2_path,
                        min(
                            DIRECT_FILE_CONNECTIONS,
                            self.adaptive_connections.max_connections,
                        ),
                        max_download_limit=user_dl_limit,
                    )
                    self.log_message(
                        "Using aria2c as the optional direct-file downloader."
                    )
                else:
                    if user_dl_limit != "0":
                        base_cmd[1:1] = ["--limit-rate", user_dl_limit]
                    if aria2_path and not should_use_aria2_for_url(url):
                        self.log_message(
                            "Using yt-dlp's native downloader for this YouTube-family URL."
                        )
                if format_code:
                    base_cmd.extend(["-f", format_code])
                if extra_ytdlp_args:
                    base_cmd.extend(extra_ytdlp_args)
                self.log_message("Downloading video..." + (f" with format {format_code}" if format_code else " (best quality)"))

            if request_args:
                base_cmd.extend(request_args)

            is_audio_only_job = bool(
                extra_ytdlp_args
                and any(arg in ("-x", "--extract-audio") for arg in extra_ytdlp_args)
            )
            subs_row_active = bool(
                (hasattr(self, "subs_frame") and self.subs_frame.winfo_ismapped())
                or (hasattr(self, "is_youtube_url") and self.is_youtube_url(url))
                or getattr(self, "available_sub_languages", None)
            )
            if (
                not is_audio_only_job
                and subs_row_active
                and hasattr(self, "embed_subs_var")
                and self.embed_subs_var.get()
            ):
                want_normal = bool(hasattr(self, "use_normal_subs_var") and self.use_normal_subs_var.get())
                want_auto = bool(hasattr(self, "use_auto_subs_var") and self.use_auto_subs_var.get())
                if not want_normal and not want_auto:
                    want_normal = True
                if want_normal and "--write-subs" not in base_cmd:
                    base_cmd.append("--write-subs")
                if want_auto and "--write-auto-subs" not in base_cmd:
                    base_cmd.append("--write-auto-subs")
                if "--embed-subs" not in base_cmd:
                    base_cmd.append("--embed-subs")
                if "--sub-langs" not in base_cmd:
                    raw_lang = str(
                        getattr(self, "selected_language", "")
                        or (self.sub_lang_var.get() if hasattr(self, "sub_lang_var") else "")
                        or ""
                    ).strip()
                    lang_arg = "all,-live_chat"
                    if raw_lang and raw_lang not in (
                        "Choose subtitle type",
                        "No subtitles available",
                        "Scanning subtitles...",
                    ):
                        if raw_lang.lower().startswith("all"):
                            lang_arg = "all,-live_chat"
                        else:
                            code_token = raw_lang.split(" ", 1)[0].split("(", 1)[0].strip()
                            if code_token:
                                lang_arg = code_token
                    base_cmd.extend(["--sub-langs", lang_arg])

            cmd = base_cmd + [url]
            self.log_message(f"Command: {self.format_command_for_log(cmd)}")

            flags = get_platform_flags()
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                errors='replace',
                **flags
            )
            if not self.register_download_process(operation_id, process):
                return

            process_output_queue = queue.Queue()

            def forward_process_output():
                try:
                    for output_line in process.stdout:
                        process_output_queue.put(output_line)
                finally:
                    process_output_queue.put(None)

            threading.Thread(target=forward_process_output, daemon=True).start()

            while True:
                try:
                    line = process_output_queue.get(timeout=1)
                except queue.Empty:
                    if not self.is_download_operation_active(operation_id):
                        self.terminate_process_safely(process)
                        break
                    self.update_running_elapsed()
                    if is_fragmented_stream and should_restart_fragment_stall(
                        download_phase,
                        progress_seen,
                        rate_limited,
                        unavailable_fragment,
                        time.monotonic() - last_download_activity_at,
                        FRAGMENT_STALL_SECONDS,
                        stall_restart_attempt,
                        FRAGMENT_STALL_RESTARTS,
                    ):
                        stalled_restart_requested = True
                        self.log_message(
                            f"⚠️ No download activity for {FRAGMENT_STALL_SECONDS}s; "
                            "using the single allowed restart while preserving progress."
                        )
                        self.terminate_process_safely(process)
                        break
                    continue
                if line is None:
                    break
                if not self.is_download_operation_active(operation_id):
                    self.terminate_process_safely(process)
                    self.log_message("Download cancelled by user.")
                    break
                line = line.strip()
                if not line:
                    continue
                total_fragments_match = re.search(
                    r"Total fragments:\s*(\d+)",
                    line,
                    re.IGNORECASE,
                )
                if is_fragmented_stream and total_fragments_match:
                    recovery_state["total_fragments"] = max(
                        int(recovery_state.get("total_fragments", 0) or 0),
                        int(total_fragments_match.group(1)),
                    )
                destination_match = re.search(r'Destination:\s*(.+)$', line)
                transfer_identity = extract_transfer_identity(line)
                if reset_probe_state_for_transfer(probe_state, transfer_identity):
                    speed_samples.clear()
                    attempt_had_warning = False
                    attempt_started_at = time.time()
                    progress_seen = False
                    download_phase = DOWNLOAD_PHASE_STARTING
                    first_fragment_number = -1
                    last_fragment_number = -1
                    last_fragment_percent = -1.0
                    stable_rate_history = ()
                    rate_probe_enabled = rate_limit_mib > 0
                    self.log_message(
                        "ℹ️ A new media track started; adaptive measurements were "
                        "reset so video and audio samples are never compared."
                    )
                speed_mib = extract_download_speed_mib(line)
                positive_transfer_activity = has_positive_download_activity(line)
                if speed_mib is not None and speed_mib > 0:
                    speed_samples.append(speed_mib)
                if is_probe_blocking_warning(line):
                    attempt_had_warning = True
                server_retry_after_seconds = max(
                    server_retry_after_seconds,
                    extract_retry_after_seconds(line),
                )
                previous_phase = download_phase
                download_phase = classify_download_phase(line, download_phase)
                if (
                    download_phase == DOWNLOAD_PHASE_POSTPROCESSING
                    and previous_phase != DOWNLOAD_PHASE_POSTPROCESSING
                ):
                    self.log_message('ℹ️ Post-processing started; fragment stall monitoring is paused.')
                line_is_rate_limited = is_rate_limit_output(line)
                if line_is_rate_limited:
                    self.block_file_verification(operation_id)
                    rate_limited = True
                    rate_limit_events += 1
                    failed_fragment_number = (
                        extract_failed_fragment_number(line)
                        or failed_fragment_number
                    )
                if is_fragmented_stream and is_range_not_satisfiable_output(line):
                    self.block_file_verification(operation_id)
                    range_rejected = True
                    unavailable_fragment = True
                    failed_fragment_number = (
                        extract_failed_fragment_number(line)
                        or (
                            last_fragment_number + 1
                            if last_fragment_number >= 0
                            else None
                        )
                        or failed_fragment_number
                    )
                if is_fragmented_stream and is_unavailable_fragment_output(line):
                    self.block_file_verification(operation_id)
                    unavailable_fragment = True
                    failed_fragment_number = (
                        extract_skipped_fragment_number(line)
                        or extract_failed_fragment_number(line)
                        or (
                            last_fragment_number + 1
                            if last_fragment_number >= 0
                            else None
                        )
                        or failed_fragment_number
                    )
                if is_fragmented_stream:
                    fragment_match = re.search(
                        r"\bfrag\s+(\d+)(?:/\d+)?", line, re.IGNORECASE
                    )
                    percent_match = re.search(r"(\d+(?:\.\d+)?)%", line)
                    current_fragment = (
                        int(fragment_match.group(1)) if fragment_match else last_fragment_number
                    )
                    current_percent = (
                        float(percent_match.group(1)) if percent_match else last_fragment_percent
                    )
                    approximate_frag_zero_marker = (
                        current_fragment == 0
                        and current_percent >= 100.0
                        and not positive_transfer_activity
                        and re.search(r'\bof\s*~', line, re.IGNORECASE) is not None
                    )
                    if (
                        not approximate_frag_zero_marker
                        and first_fragment_number < 0
                        and current_fragment >= 0
                    ):
                        first_fragment_number = current_fragment
                    fragment_advanced = (
                        not approximate_frag_zero_marker
                        and current_fragment > last_fragment_number
                    )
                    percent_advanced = (
                        not approximate_frag_zero_marker
                        and current_percent > last_fragment_percent + 0.05
                    )
                    if fragment_advanced or percent_advanced:
                        last_fragment_number = current_fragment
                        last_fragment_percent = current_percent
                    if (
                        fragment_advanced
                        or percent_advanced
                        or positive_transfer_activity
                    ):
                        progress_seen = True
                        last_download_activity_at = time.monotonic()
                merge_match = re.search(r'Merging formats into "(.+?)"', line)
                already_match = re.search(
                    r'^\[download\]\s+(.+?)\s+has already been downloaded\b',
                    line,
                    re.IGNORECASE,
                )
                if merge_match:
                    produced_file_path = merge_match.group(1)
                elif destination_match:
                    produced_file_path = destination_match.group(1).strip()
                elif already_match:
                    produced_file_path = already_match.group(1).strip().strip('"')
                parsed = self.parse_ytdlp_output(line, "Download")
                self.log_download_output("", line, parsed)
                self.update_running_elapsed()
                if is_fragmented_stream and range_rejected:
                    self.log_message(
                        "⚠️ A rejected fragment resume range was detected; "
                        "stopping immediately to clean only that incomplete fragment."
                    )
                    self.terminate_process_safely(process)
                    break
                if (
                    is_fragmented_stream
                    and unavailable_fragment
                    and extract_skipped_fragment_number(line) is not None
                ):
                    skipped_frag = extract_skipped_fragment_number(line)
                    recovery_state.setdefault("skipped_fragments", []).append(
                        skipped_frag
                    )
                # لا نسمح لمحاولة واحدة بأن تستهلك مئات الإعادات المتوازية
                # بعد أن يؤكد الخادم وجود حد للطلبات. نوقفها وننتقل إلى
                # خطة أهدأ بعد فترة تهدئة قابلة للإلغاء.
                if is_fragmented_stream and rate_limit_events >= 3:
                    self.log_message(
                        "⚠️ Rate limit confirmed; stopping this attempt early to protect the stream."
                    )
                    self.terminate_process_safely(process)
                    break
                if is_fragmented_stream and should_restart_fragment_stall(
                    download_phase,
                    progress_seen,
                    rate_limited,
                    unavailable_fragment,
                    time.monotonic() - last_download_activity_at,
                    FRAGMENT_STALL_SECONDS,
                    stall_restart_attempt,
                    FRAGMENT_STALL_RESTARTS,
                ):
                    stalled_restart_requested = True
                    self.log_message(
                        f"⚠️ No download activity for {FRAGMENT_STALL_SECONDS}s; "
                        "using the single allowed restart while preserving completed fragments."
                    )
                    self.terminate_process_safely(process)
                    break
                if (
                    is_fragmented_stream
                    and probe_state['adaptive_tuning_triggered_by_rate_limit']
                    and probe_state['tuning_phase'] == 'connection_confirmation'
                    and not rate_limited
                    and progress_seen
                    and rate_probe_window_ready(
                        time.time() - attempt_started_at,
                        max(0, last_fragment_number - first_fragment_number),
                        len(speed_samples),
                        attempt_had_warning,
                        CONNECTION_CONFIRMATION_SECONDS,
                    )
                ):
                    confirmed_throughput, confirmed_variation = (
                        throughput_measurement(speed_samples)
                    )
                    probe_state['stable_connections'] = connection_count
                    probe_state['stable_connection_throughput_mib'] = (
                        confirmed_throughput
                    )
                    probe_state['stable_connection_variation_mib'] = (
                        confirmed_variation
                    )
                    probe_state[
                        'connection_stability_confirmation_active'
                    ] = False
                    probe_state['candidate_connections'] = 0
                    probe_state['tuning_phase'] = 'locked'
                    self.log_message(
                        "✅ The last successful connection count passed the "
                        f"30-second confirmation: connections={connection_count}, "
                        f"measured={confirmed_throughput:.2f} MiB/s."
                    )
                if (
                    is_fragmented_stream
                    and probe_state['adaptive_tuning_triggered_by_rate_limit']
                    and probe_state['tuning_phase'] == 'rate_confirmation'
                    and rate_limit_mib > 0
                    and not rate_limited
                    and progress_seen
                    and rate_probe_window_ready(
                        time.time() - attempt_started_at,
                        max(0, last_fragment_number - first_fragment_number),
                        len(speed_samples),
                        attempt_had_warning,
                        RATE_CONFIRMATION_SECONDS,
                    )
                ):
                    confirmed_throughput, confirmed_variation = (
                        throughput_measurement(speed_samples)
                    )
                    confirmed_rate = int(rate_limit_mib)
                    probe_state['stable_rate_mib'] = confirmed_rate
                    probe_state['stable_throughput_mib'] = confirmed_throughput
                    probe_state['stable_rate_variation_mib'] = confirmed_variation
                    probe_state['total_rate_limit_mib'] = confirmed_rate
                    probe_state['rate_stability_confirmation_active'] = False
                    probe_state['stable_connections'] = 1
                    probe_state['stable_connection_throughput_mib'] = (
                        confirmed_throughput
                    )
                    probe_state['stable_connection_variation_mib'] = (
                        confirmed_variation
                    )
                    probe_state['stable_connection_history'] = (1,)
                    next_probe_connections = next_connection_step(1, None)
                    probe_state['candidate_connections'] = (
                        next_probe_connections
                    )
                    probe_state['tuning_phase'] = 'connections'
                    next_connection_rate_limit_mib = per_connection_rate_limit(
                        confirmed_rate,
                        next_probe_connections,
                    )
                    connection_probe_requested = True
                    self.log_message(
                        "✅ The last successful speed passed the 30-second "
                        f"confirmation at {confirmed_rate} MiB/s; starting the "
                        f"{next_probe_connections}-connection trial."
                    )
                    self.terminate_process_safely(process)
                    break
                if (
                    is_fragmented_stream
                    and probe_state['adaptive_tuning_triggered_by_rate_limit']
                    and rate_limit_mib > 0
                    and rate_probe_enabled
                    and not rate_limited
                    and progress_seen
                ):
                    candidate_rate = next_rate_limit_step(rate_limit_mib)
                    fragment_delta = max(
                        0,
                        last_fragment_number - first_fragment_number,
                    )
                    active_candidate = is_active_rate_probe(
                        rate_limit_mib,
                        probe_state['candidate_rate_mib'],
                    )
                    probe_window_ready = rate_probe_window_ready(
                        time.time() - attempt_started_at,
                        fragment_delta,
                        len(speed_samples),
                        attempt_had_warning,
                        rate_probe_minimum_seconds(rate_limit_mib),
                    )
                    if active_candidate and probe_window_ready:
                        current_throughput, current_variation = (
                            throughput_measurement(speed_samples)
                        )
                        stable_rate = int(probe_state['stable_rate_mib'] or 0)
                        stable_throughput = float(
                            probe_state['stable_throughput_mib'] or 0
                        )
                        stable_variation = float(
                            probe_state['stable_rate_variation_mib'] or 0
                        )
                        if not throughput_gain_is_confirmed(
                            stable_throughput,
                            stable_variation,
                            current_throughput,
                            current_variation,
                        ):
                            if not probe_state['rate_confirmation_pending']:
                                probe_state['rate_confirmation_pending'] = True
                                next_candidate_rate = next_rate_limit_step(
                                    rate_limit_mib
                                )
                                probe_state['candidate_rate_mib'] = (
                                    next_candidate_rate
                                )
                                next_probe_rate_mib = next_candidate_rate
                                probe_upgrade_requested = True
                                self.log_message(
                                    "🧪 The speed gain was inside the observed sample "
                                    "variation; running one confirmation trial at "
                                    f"{next_candidate_rate} MiB/s."
                                )
                            else:
                                probe_state['failed_rates'].add(rate_limit_mib)
                                probe_state['probing_disabled'] = True
                                probe_state['candidate_rate_mib'] = 0
                                probe_state['candidate_proven'] = False
                                probe_state['probe_consumed'] = True
                                probe_state['total_rate_limit_mib'] = stable_rate
                                probe_state['tuning_phase'] = 'rate_confirmation'
                                probe_state[
                                    'rate_stability_confirmation_active'
                                ] = True
                                next_probe_connections = 1
                                next_connection_rate_limit_mib = stable_rate
                                connection_probe_fallback_requested = True
                                rate_probe_enabled = False
                                self.log_message(
                                    "ℹ️ Two speed levels produced no measured gain; "
                                    f"confirming the last successful {stable_rate} MiB/s "
                                    "level for 30 seconds."
                                )
                            self.terminate_process_safely(process)
                            break
                        else:
                            probe_state['stable_rate_mib'] = rate_limit_mib
                            probe_state['stable_throughput_mib'] = current_throughput
                            probe_state[
                                'stable_rate_variation_mib'
                            ] = current_variation
                            probe_state['rate_confirmation_pending'] = False
                            probe_state['candidate_proven'] = True
                            next_candidate_rate = next_rate_limit_step(
                                rate_limit_mib
                            )
                            if (
                                next_candidate_rate > rate_limit_mib
                                and probe_state['trial_number']
                                < MAX_FRAGMENT_TUNING_TRIALS
                            ):
                                probe_state[
                                    'candidate_rate_mib'
                                ] = next_candidate_rate
                                probe_state['candidate_proven'] = False
                                probe_state['probe_consumed'] = True
                                next_probe_rate_mib = next_candidate_rate
                                probe_upgrade_requested = True
                                self.log_message(
                                    "🧪 Stable speed trial accepted: "
                                    f"cap={rate_limit_mib} MiB/s, measured="
                                    f"{current_throughput:.2f} MiB/s; next speed trial="
                                    f"{next_candidate_rate} MiB/s."
                                )
                                self.terminate_process_safely(process)
                                break
                            probe_state['probing_disabled'] = True
                            self.log_message(
                                "ℹ️ Fragment tuning reached its bounded trial count; "
                                "keeping the best measured configuration."
                            )
                    elif (
                        not active_candidate
                        and should_start_rate_probe(
                            time.time() - attempt_started_at,
                            fragment_delta,
                            len(speed_samples),
                            attempt_had_warning,
                            candidate_rate,
                            probe_state['failed_rates'],
                            probe_state['probe_consumed'],
                        )
                    ):
                        current_throughput, current_variation = (
                            throughput_measurement(speed_samples)
                        )
                        probe_state['stable_rate_mib'] = rate_limit_mib
                        probe_state['stable_throughput_mib'] = current_throughput
                        probe_state['stable_rate_variation_mib'] = (
                            current_variation
                        )
                        probe_state['candidate_rate_mib'] = candidate_rate
                        probe_state['candidate_proven'] = False
                        probe_state['probe_consumed'] = True
                        next_probe_rate_mib = candidate_rate
                        probe_upgrade_requested = candidate_rate > rate_limit_mib
                        if probe_upgrade_requested:
                            self.terminate_process_safely(process)
                            break
                if (
                    is_fragmented_stream
                    and probe_state['adaptive_tuning_triggered_by_rate_limit']
                    and rate_limit_mib <= 0
                    and probe_state['tuning_phase'] == 'normal'
                    and not rate_limited
                    and progress_seen
                    and rate_probe_window_ready(
                        time.time() - attempt_started_at,
                        max(0, last_fragment_number - first_fragment_number),
                        len(speed_samples),
                        attempt_had_warning,
                        CONNECTION_PROBE_MINIMUM_SECONDS,
                    )
                ):
                    current_throughput, current_variation = (
                        throughput_measurement(speed_samples)
                    )
                    stable_connections = int(
                        probe_state['stable_connections'] or 0
                    )
                    active_candidate = (
                        stable_connections > 0
                        and int(probe_state['candidate_connections'] or 0)
                        == connection_count
                    )
                    if active_candidate:
                        baseline_throughput = float(
                            probe_state['stable_connection_throughput_mib'] or 0
                        )
                        baseline_variation = float(
                            probe_state['stable_connection_variation_mib'] or 0
                        )
                        if throughput_gain_is_confirmed(
                            baseline_throughput,
                            baseline_variation,
                            current_throughput,
                            current_variation,
                        ):
                            probe_state['stable_connections'] = connection_count
                            probe_state[
                                'stable_connection_throughput_mib'
                            ] = current_throughput
                            probe_state[
                                'stable_connection_variation_mib'
                            ] = current_variation
                            probe_state['stable_connection_history'] = (
                                tuple(probe_state['stable_connection_history'])
                                + (connection_count,)
                            )
                            probe_state['connection_confirmation_pending'] = False
                            candidate_connections = next_connection_step(
                                connection_count,
                                None,
                            )
                            if (
                                candidate_connections > connection_count
                                and probe_state['trial_number']
                                < MAX_FRAGMENT_TUNING_TRIALS
                            ):
                                probe_state[
                                    'candidate_connections'
                                ] = candidate_connections
                                next_probe_connections = candidate_connections
                                connection_probe_requested = True
                                self.log_message(
                                    "🧪 Connection trial accepted: "
                                    f"{connection_count} connections sustained "
                                    f"{current_throughput:.2f} MiB/s; next trial uses "
                                    f"{candidate_connections}."
                                )
                                self.terminate_process_safely(process)
                                break
                            probe_state['tuning_phase'] = 'locked'
                            probe_state['candidate_connections'] = 0
                            self.log_message(
                                "ℹ️ Fragment tuning reached its bounded trial count at "
                                f"{connection_count} with {current_throughput:.2f} MiB/s."
                            )
                        else:
                            probe_state['failed_connections'].add(connection_count)
                            probe_state['tuning_phase'] = (
                                'connection_confirmation'
                            )
                            probe_state[
                                'connection_stability_confirmation_active'
                            ] = True
                            probe_state['candidate_connections'] = 0
                            next_probe_connections = stable_connections
                            connection_probe_fallback_requested = True
                            self.log_message(
                                "ℹ️ The connection trial produced no measured gain; "
                                f"confirming the last successful {stable_connections} "
                                "connections for 30 seconds."
                            )
                            self.terminate_process_safely(process)
                            break
                    else:
                        probe_state['stable_connections'] = connection_count
                        probe_state[
                            'stable_connection_throughput_mib'
                        ] = current_throughput
                        probe_state[
                            'stable_connection_variation_mib'
                        ] = current_variation
                        probe_state['stable_connection_history'] = (
                            connection_count,
                        )
                        probe_state['connection_confirmation_pending'] = False
                        candidate_connections = next_connection_step(
                            connection_count,
                            None,
                        )
                        if (
                            candidate_connections > connection_count
                            and probe_state['trial_number']
                            < MAX_FRAGMENT_TUNING_TRIALS
                        ):
                            probe_state[
                                'candidate_connections'
                            ] = candidate_connections
                            next_probe_connections = candidate_connections
                            connection_probe_requested = True
                            self.log_message(
                                "🧪 Normal fragmented baseline verified: "
                                f"{connection_count} connections at "
                                f"{current_throughput:.2f} MiB/s; probing "
                                f"{candidate_connections} connections."
                            )
                            self.terminate_process_safely(process)
                            break
                        probe_state['tuning_phase'] = 'locked'

                if (
                    is_fragmented_stream
                    and probe_state['adaptive_tuning_triggered_by_rate_limit']
                    and rate_limit_mib > 0
                    and probe_state['tuning_phase'] == 'connections'
                    and not rate_limited
                    and progress_seen
                    and rate_probe_window_ready(
                        time.time() - attempt_started_at,
                        max(0, last_fragment_number - first_fragment_number),
                        len(speed_samples),
                        attempt_had_warning,
                        CONNECTION_PROBE_MINIMUM_SECONDS,
                    )
                ):
                    current_throughput, current_variation = (
                        throughput_measurement(speed_samples)
                    )
                    stable_connections = int(
                        probe_state['stable_connections'] or 1
                    )
                    baseline_throughput = float(
                        probe_state['stable_connection_throughput_mib'] or 0
                    )
                    baseline_variation = float(
                        probe_state['stable_connection_variation_mib'] or 0
                    )
                    gain_confirmed = throughput_gain_is_confirmed(
                        baseline_throughput,
                        baseline_variation,
                        current_throughput,
                        current_variation,
                    )
                    if gain_confirmed:
                        probe_state['stable_connections'] = connection_count
                        probe_state[
                            'stable_connection_throughput_mib'
                        ] = current_throughput
                        probe_state[
                            'stable_connection_variation_mib'
                        ] = current_variation
                        probe_state['stable_connection_history'] = (
                            tuple(probe_state['stable_connection_history'])
                            + (connection_count,)
                        )
                        probe_state['connection_confirmation_pending'] = False
                        candidate_connections = next_connection_step(
                            connection_count,
                            None,
                        )
                        if (
                            candidate_connections > connection_count
                            and probe_state['trial_number']
                            < MAX_FRAGMENT_TUNING_TRIALS
                        ):
                            probe_state[
                                'candidate_connections'
                            ] = candidate_connections
                            next_probe_connections = candidate_connections
                            next_connection_rate_limit_mib = (
                                next_connection_trial_rate_limit(
                                    int(
                                        probe_state['total_rate_limit_mib']
                                        or 0
                                    ),
                                    int(probe_state['stable_rate_mib'] or 0),
                                    candidate_connections,
                                )
                            )
                            connection_probe_requested = True
                            self.log_message(
                                "🧪 Restricted connection trial accepted: "
                                f"connections={connection_count}, measured="
                                f"{current_throughput:.2f} MiB/s; next connections="
                                f"{candidate_connections}."
                            )
                            self.terminate_process_safely(process)
                            break
                        probe_state['candidate_connections'] = 0
                        probe_state['tuning_phase'] = 'locked'
                    else:
                        probe_state['failed_connections'].add(connection_count)
                        probe_state['tuning_phase'] = 'connection_confirmation'
                        probe_state[
                            'connection_stability_confirmation_active'
                        ] = True
                        probe_state['candidate_connections'] = 0
                        next_probe_connections = stable_connections
                        next_connection_rate_limit_mib = (
                            per_connection_rate_limit(
                                int(
                                    probe_state['total_rate_limit_mib']
                                    or probe_state['stable_rate_mib']
                                    or rate_limit_mib
                                ),
                                stable_connections,
                            )
                        )
                        connection_probe_fallback_requested = True
                        self.log_message(
                            "ℹ️ The restricted connection trial produced no measured "
                            f"gain; confirming {stable_connections} connections for "
                            "30 seconds."
                        )
                        self.terminate_process_safely(process)
                        break

            process.wait()
            return_code = process.returncode
            self.unregister_download_process(operation_id, process)
            paused_total = float(getattr(self, "_download_paused_seconds_total", 0.0) or 0.0)
            elapsed = max(0.001, (time.time() - operation_started_at) - paused_total)

            if not self.is_download_operation_active(operation_id):
                return

            if stalled_restart_requested:
                if self.cancel_event.wait(3):
                    return
                if not self.is_download_operation_active(operation_id):
                    return
                self.download_worker(
                    url,
                    output_path,
                    format_code,
                    request_args,
                    connection_count,
                    adaptive_attempt,
                    False,
                    operation_id,
                    rate_limit_mib,
                    rate_probe_enabled,
                    stable_rate_history,
                    operation_started_at,
                    fragment_recovery_attempt,
                    stall_restart_attempt + 1,
                    probe_state,
                    source_refresh_attempted,
                    recovery_state,
                    output_name=output_name,
                    **({"extra_ytdlp_args": extra_ytdlp_args} if extra_ytdlp_args else {}),
                )
                return

            if connection_probe_fallback_requested:
                if probe_state['tuning_phase'] == 'rate_confirmation':
                    self.log_message(
                        "🧪 Starting the 30-second confirmation for the last "
                        f"successful speed: {next_connection_rate_limit_mib:g} MiB/s."
                    )
                elif probe_state['tuning_phase'] == 'connection_confirmation':
                    self.log_message(
                        "🧪 Starting the 30-second confirmation for the last "
                        f"successful connection count: {next_probe_connections}."
                    )
                else:
                    self.log_message(
                        "ℹ️ Returning to the last useful fragmented connection level: "
                        f"{next_probe_connections}."
                    )
                self.download_worker(
                    url,
                    output_path,
                    format_code,
                    request_args,
                    next_probe_connections,
                    adaptive_attempt,
                    False,
                    operation_id,
                    next_connection_rate_limit_mib,
                    False,
                    stable_rate_history,
                    operation_started_at,
                    fragment_recovery_attempt,
                    stall_restart_attempt,
                    probe_state,
                    source_refresh_attempted,
                    recovery_state,
                    output_name=output_name,
                    **({"extra_ytdlp_args": extra_ytdlp_args} if extra_ytdlp_args else {}),
                )
                return

            if connection_probe_requested:
                self.log_message(
                    "🧪 Starting the next fragmented connection trial with "
                    f"{next_probe_connections} connections."
                )
                self.download_worker(
                    url,
                    output_path,
                    format_code,
                    request_args,
                    next_probe_connections,
                    adaptive_attempt,
                    False,
                    operation_id,
                    next_connection_rate_limit_mib,
                    False,
                    stable_rate_history,
                    operation_started_at,
                    fragment_recovery_attempt,
                    stall_restart_attempt,
                    probe_state,
                    source_refresh_attempted,
                    recovery_state,
                    output_name=output_name,
                    **({"extra_ytdlp_args": extra_ytdlp_args} if extra_ytdlp_args else {}),
                )
                return

            if probe_upgrade_requested:
                self.log_message(
                    f"ℹ️ The {rate_limit_mib} MiB/s level remained stable; "
                    f"probing at {next_probe_rate_mib} MiB/s."
                )
                self.download_worker(
                    url,
                    output_path,
                    format_code,
                    request_args,
                    connection_count,
                    adaptive_attempt,
                    False,
                    operation_id,
                    next_probe_rate_mib,
                    True,
                    stable_rate_history + (rate_limit_mib,),
                    operation_started_at,
                    fragment_recovery_attempt,
                    stall_restart_attempt,
                    probe_state,
                    source_refresh_attempted,
                    recovery_state,
                    output_name=output_name,
                    **({"extra_ytdlp_args": extra_ytdlp_args} if extra_ytdlp_args else {}),
                )
                return

            if (
                return_code == 0
                and is_fragmented_stream
                and not unavailable_fragment
            ):
                final_found_path = ""
                for attempt in range(5):
                    if produced_file_path and self.is_valid_fragmented_final_output(
                        output_template,
                        produced_file_path,
                    ):
                        final_found_path = produced_file_path
                        break
                    found = self.find_fragmented_final_output(output_template)
                    if found:
                        final_found_path = found
                        break
                    if attempt < 4:
                        time.sleep(0.5)
                produced_file_path = final_found_path

            if (
                return_code == 0
                and is_fragmented_stream
                and not unavailable_fragment
                and not produced_file_path
            ):
                self.log_message(
                    "❌ The download process exited with code 0, but no final output "
                    "file exists; partial artifacts were preserved."
                )
                self.reset_progress()
                return

            skipped_fragments_list = []
            if recovery_state is not None:
                skipped_fragments_list = recovery_state.get("skipped_fragments") or []
            if (
                return_code == 0
                and is_fragmented_stream
                and skipped_fragments_list
            ):
                skipped_retry_count = recovery_state.get(
                    "skipped_fragment_retry_count", 0
                )
                if skipped_retry_count < SKIPPED_FRAGMENT_RETRY_ALLOWED:
                    recovery_state["skipped_fragment_retry_count"] = (
                        skipped_retry_count + 1
                    )
                    unique_skipped = sorted(set(skipped_fragments_list))
                    skipped_text = ", ".join(str(f) for f in unique_skipped[:10])
                    if len(unique_skipped) > 10:
                        skipped_text += f" (+{len(unique_skipped) - 10} more)"
                    retry_delay = 10
                    self.log_message(
                        f"⚠️ Download completed, but fragments {skipped_text} were "
                        f"unavailable. Retrying once in {retry_delay}s "
                        f"to recover missing segments..."
                    )
                    if self.cancel_event.wait(retry_delay):
                        return
                    if not self.is_download_operation_active(operation_id):
                        return
                    self.download_worker(
                        url,
                        output_path,
                        format_code,
                        request_args,
                        connection_count,
                        adaptive_attempt,
                        False,
                        operation_id,
                        rate_limit_mib,
                        rate_probe_enabled,
                        stable_rate_history,
                        operation_started_at,
                        fragment_recovery_attempt,
                        stall_restart_attempt,
                        probe_state,
                        source_refresh_attempted,
                        recovery_state,
                        output_name=output_name,
                        **({"extra_ytdlp_args": extra_ytdlp_args} if extra_ytdlp_args else {}),
                    )
                    return
                unique_skipped = sorted(set(skipped_fragments_list))
                self.log_message(
                    f"Skipped fragments {unique_skipped} remain unavailable; "
                    "the incomplete output was rejected and preserved for diagnosis."
                )
                self.reset_progress()
                return

            if return_code == 0 and not unavailable_fragment and not skipped_fragments_list:
                if is_fragmented_stream:
                    media_expectation = with_fragment_duration_tolerance(
                        recovery_state.get("media_expectation"),
                        recovery_state.get("total_fragments", 0),
                    )
                    recovery_state["media_expectation"] = media_expectation
                    validation_started_at = time.time()
                    self.log_message(
                        "ℹ️ Transfer finished; checking final file metadata."
                    )
                    native_output_valid, validation_reason = (
                        self.validate_completed_file(
                            produced_file_path,
                            operation_id=operation_id,
                            full_read=False,
                        )
                    )
                    if not native_output_valid:
                        self.log_message(
                            "❌ Native fragmented output was rejected before success: "
                            f"{validation_reason}. Partial files were preserved."
                        )
                        self.reset_progress()
                        return
                    self.log_message(
                        "✅ Final file metadata passed the lightweight check."
                    )
                    validation_elapsed = time.time() - validation_started_at
                    paused_total = float(getattr(self, "_download_paused_seconds_total", 0.0) or 0.0)
                    total_operation_elapsed = max(0.001, (time.time() - operation_started_at) - paused_total)
                    successful_rate_limit_mib = rate_limit_mib
                    unproven_rate_candidate = (
                        is_active_rate_probe(
                            rate_limit_mib,
                            probe_state['candidate_rate_mib'],
                        )
                        and (
                            attempt_had_warning
                            or not probe_state['candidate_proven']
                        )
                    )
                    if unproven_rate_candidate:
                        probe_state['failed_rates'].add(rate_limit_mib)
                        probe_state['probing_disabled'] = True
                        probe_state['candidate_rate_mib'] = 0
                        probe_state['candidate_proven'] = False
                        probe_state['probe_consumed'] = True
                        successful_rate_limit_mib = int(
                            probe_state['stable_rate_mib'] or 0
                        )
                    native_size_bytes = self.final_size_bytes
                    native_size_str = self.final_size_str
                    if produced_file_path and os.path.isfile(produced_file_path):
                        native_size_bytes = os.path.getsize(produced_file_path)
                        native_size_str = self.format_file_size(native_size_bytes)
                    commit_succeeded = False
                    with self.download_operation_lock:
                        operation_active = (
                            operation_id == self.download_operation_id
                            and not self.cancel_event.is_set()
                        )
                        if operation_active:
                            self._download_success_commit_operation_id = operation_id
                            try:
                                self.final_size_bytes = native_size_bytes
                                self.final_size_str = native_size_str
                                self.adaptive_connections.record_success(
                                    url,
                                    connection_count,
                                    NATIVE_TRANSPORT,
                                    successful_rate_limit_mib,
                                    MEDIA_FRAGMENTED,
                                    0,
                                )
                                self.save_config()
                                commit_succeeded = True
                            finally:
                                if commit_succeeded:
                                    self._download_committed_operation_id = operation_id
                                    self._last_succeeded_operation_id = operation_id
                                self._download_success_commit_operation_id = None
                    if not commit_succeeded:
                        return
                    try:
                        self.update_progress(100, "--", "--", "--")
                        avg_speed_mib = 0
                        if native_size_bytes > 0 and total_operation_elapsed > 0:
                            avg_speed_mib = (
                                native_size_bytes / (1024 * 1024)
                            ) / total_operation_elapsed
                        observed_transfer_mib, _ = throughput_measurement(
                            speed_samples
                        )
                        transfer_operation_avg_mib = 0
                        if native_size_bytes > 0 and elapsed > 0:
                            transfer_operation_avg_mib = (
                                native_size_bytes / (1024 * 1024)
                            ) / elapsed
                        self.update_stats_after_download(
                            total_operation_elapsed,
                            avg_speed_mib,
                            native_size_str,
                            elapsed,
                            validation_elapsed,
                            observed_transfer_mib,
                            transfer_operation_avg_mib,
                        )
                    except Exception as error:
                        TECHNICAL_LOGGER.warning(
                            "Could not update committed native download UI: %s",
                            error,
                        )
                    try:
                        self.log_message("✅ Download completed successfully!")
                    except Exception as error:
                        TECHNICAL_LOGGER.warning(
                            "Could not log committed native download success: %s",
                            error,
                        )
                    try:
                        cleanup_failures = (
                            self.cleanup_committed_native_fragmented_artifacts(
                                operation_id,
                                output_template,
                                produced_file_path,
                            )
                        )
                    except Exception as error:
                        cleanup_failures = []
                        TECHNICAL_LOGGER.warning(
                            "Could not clean committed native fragment artifacts: %s",
                            error,
                        )
                    if cleanup_failures:
                        self.log_message(
                            "⚠️ Download completed, but some temporary fragment "
                            "files could not be removed: "
                            + ", ".join(
                                os.path.basename(path)
                                for path in cleanup_failures
                            )
                        )
                    self.offer_file_verification(
                        produced_file_path,
                        operation_id,
                    )
                else:
                    if produced_file_path and not os.path.isfile(produced_file_path) and output_path:
                        rebased_candidate = os.path.join(output_path, os.path.basename(produced_file_path))
                        if os.path.isfile(rebased_candidate):
                            produced_file_path = rebased_candidate
                    if not (produced_file_path and os.path.isfile(produced_file_path)):
                        found = self.find_fragmented_final_output(
                            self.get_download_output_template(
                                output_path, url, output_name=output_name,
                            )
                        )
                        if found:
                            produced_file_path = found
                    if not (produced_file_path and os.path.isfile(produced_file_path)) and output_path and os.path.isdir(output_path):
                        try:
                            recent_files = [
                                entry.path for entry in os.scandir(output_path)
                                if entry.is_file()
                                and not entry.name.lower().endswith((".part", ".ytdl", ".aria2", ".tmp"))
                                and entry.stat().st_mtime >= (operation_started_at - 2.0)
                                and entry.stat().st_size > 0
                            ]
                            if recent_files:
                                produced_file_path = max(recent_files, key=os.path.getmtime)
                        except OSError:
                            pass
                    if produced_file_path and os.path.isfile(produced_file_path):
                        self.final_size_bytes = os.path.getsize(produced_file_path)
                        self.final_size_str = self.format_file_size(self.final_size_bytes)
                    self._last_succeeded_operation_id = operation_id
                    self.log_message("✅ Download completed successfully!")
                    self.update_progress(100, "--", "--", "--")
                    avg_speed_mib = 0
                    if self.final_size_bytes > 0 and elapsed > 0:
                        avg_speed_mib = (
                            self.final_size_bytes / (1024 * 1024)
                        ) / elapsed
                    self.update_stats_after_download(
                        elapsed,
                        avg_speed_mib,
                        self.final_size_str,
                    )
                    self.offer_file_verification(
                        produced_file_path,
                        operation_id,
                    )
            else:
                fragment_failure_kind = choose_fragment_failure_kind(
                    rate_limited,
                    unavailable_fragment,
                )
                if (
                    is_fragmented_stream
                    and fragment_failure_kind == RECOVERY_UNAVAILABLE_FRAGMENT
                ):
                    fragment_text = (
                        str(failed_fragment_number)
                        if failed_fragment_number is not None
                        else "unknown"
                    )
                    retry_tracker = recovery_state.setdefault(
                        "fragment_retry_tracker",
                        FragmentRetryTracker(),
                    )
                    if not isinstance(retry_tracker, FragmentRetryTracker):
                        retry_tracker = FragmentRetryTracker()
                        recovery_state["fragment_retry_tracker"] = retry_tracker
                    fragment_attempt = retry_tracker.current_attempt(
                        failed_fragment_number
                    )
                    recovery_delay = fragment_recovery_delay(fragment_attempt)
                    if range_rejected:
                        recovery_delay = 0
                        probe_state['candidate_proven'] = False
                        removed_fragments, cleanup_failures = (
                            self.cleanup_failed_fragment_artifacts(
                                output_template,
                                failed_fragment_number,
                            )
                        )
                        if removed_fragments:
                            self.log_message(
                                f"ℹ️ Removed the stale resume data for fragment "
                                f"{fragment_text}; the same transfer settings will be "
                                "retried without restarting the whole file."
                            )
                        if cleanup_failures:
                            recovery_delay = None
                            self.log_message(
                                f"⚠️ The stale resume data for fragment {fragment_text} "
                                "could not be removed; the speed trial was invalidated."
                            )
                    if recovery_delay is not None:
                        retry_tracker.record_retry(failed_fragment_number)
                        self.log_message(
                            f"⚠️ Fragment {fragment_text} returned no media data; "
                            f"retrying after {recovery_delay}s without losing progress."
                        )
                        if self.cancel_event.wait(recovery_delay):
                            return
                        if not self.is_download_operation_active(operation_id):
                            return
                        self.download_worker(
                            url,
                            output_path,
                            format_code,
                            request_args,
                            connection_count,
                            adaptive_attempt,
                            False,
                            operation_id,
                            rate_limit_mib,
                            rate_probe_enabled,
                            stable_rate_history,
                            operation_started_at,
                            fragment_attempt + 1,
                            stall_restart_attempt,
                            probe_state,
                            source_refresh_attempted,
                            recovery_state,
                            output_name=output_name,
                            **({"extra_ytdlp_args": extra_ytdlp_args} if extra_ytdlp_args else {}),
                        )
                        return
                    if not source_refresh_attempted:
                        refreshed_url = self.refresh_fragmented_stream_url(
                            url,
                            format_code,
                            request_args,
                            recovery_state.get("refresh_page_url", ""),
                            operation_id,
                        )
                        if refreshed_url:
                            self.bind_recovery_state_to_refreshed_url(
                                recovery_state,
                                refreshed_url,
                            )
                            self.log_message(
                                "ℹ️ A refreshed stream URL was found; trying it once."
                            )
                            self.download_worker(
                                refreshed_url,
                                output_path,
                                format_code,
                                request_args,
                                connection_count,
                                adaptive_attempt,
                                False,
                                operation_id,
                                rate_limit_mib,
                                False,
                                stable_rate_history,
                                operation_started_at,
                                fragment_recovery_attempt,
                                stall_restart_attempt,
                                probe_state,
                                True,
                                recovery_state,
                                output_name=output_name,
                            )
                            return
                    if not self.recovery_state_is_bound_to_url(
                        recovery_state,
                        url,
                    ):
                        self.log_message(
                            "⚠️ Sequential recovery was not started because "
                            "its source URL context changed; partial files were preserved."
                        )
                        return
                    safe_duration, media_expectation = (
                        self.refresh_recovery_media_state(
                            recovery_state,
                            request_args,
                            operation_id,
                        )
                    )
                    self.log_message(
                        "ℹ️ Trying sequential stream recovery using FFmpeg..."
                    )
                    recovery_observation = {
                        "rate_limited": bool(
                            recovery_state.pop(
                                "source_probe_rate_limited",
                                False,
                            )
                        ),
                        "retry_after_seconds": int(
                            recovery_state.pop(
                                "source_probe_retry_after_seconds",
                                0,
                            )
                            or 0
                        ),
                    }
                    recovered_path = self.run_fragmented_recovery_transport(
                        url,
                        output_template,
                        request_args,
                        operation_id,
                        safe_duration,
                        True,
                        media_expectation,
                        recovery_observation,
                    )
                    if recovered_path:
                        recovery_stem = output_template.split(".%(ext)s", 1)[0]
                        recovery_candidate = f"{recovery_stem}.recovery.mp4.part"

                        def cleanup_cancelled_recovery():
                            (
                                promotion_failures,
                                cleanup_failures,
                            ) = self.cleanup_cancelled_recovery_promotion(
                                recovered_path,
                                recovery_candidate,
                                output_template,
                            )
                            if promotion_failures:
                                self.log_message(
                                    "⚠️ A cancelled recovery output could not be removed: "
                                    + ", ".join(
                                        os.path.basename(path)
                                        for path in promotion_failures
                                    )
                                )
                            if cleanup_failures:
                                self.log_message(
                                    "⚠️ Some temporary recovery files could not be removed: "
                                    + ", ".join(
                                        os.path.basename(path)
                                        for path in cleanup_failures
                                    )
                                )

                        if not self.is_download_operation_active(operation_id):
                            cleanup_cancelled_recovery()
                            return
                        produced_file_path = recovered_path
                        try:
                            recovered_size_bytes = os.path.getsize(recovered_path)
                            recovered_size_str = self.format_file_size(
                                recovered_size_bytes
                            )
                        except Exception:
                            cleanup_cancelled_recovery()
                            raise
                        if not self.is_download_operation_active(operation_id):
                            cleanup_cancelled_recovery()
                            return
                        commit_succeeded = False
                        cleanup_failures = []
                        with self.download_operation_lock:
                            operation_active = (
                                operation_id == self.download_operation_id
                                and not self.cancel_event.is_set()
                            )
                            if operation_active:
                                self._download_success_commit_operation_id = (
                                    operation_id
                                )
                                try:
                                    self.final_size_bytes = recovered_size_bytes
                                    self.final_size_str = recovered_size_str
                                    self.adaptive_connections.record_success(
                                        url,
                                        connection_count,
                                        SEQUENTIAL_TRANSPORT,
                                        0,
                                        MEDIA_FRAGMENTED,
                                        0,
                                    )
                                    self.save_config()
                                    commit_succeeded = True
                                except Exception:
                                    cleanup_cancelled_recovery()
                                    raise
                                finally:
                                    if commit_succeeded:
                                        self._download_committed_operation_id = (
                                            operation_id
                                        )
                                        self._last_succeeded_operation_id = operation_id
                                    self._download_success_commit_operation_id = None
                        if not commit_succeeded:
                            cleanup_cancelled_recovery()
                            return
                        self.release_recovery_promotion_reservation(
                            recovered_path
                        )
                        try:
                            self.update_progress(100, "--", "--", "--")
                            avg_speed_mib = 0
                            if recovered_size_bytes > 0 and elapsed > 0:
                                avg_speed_mib = (
                                    recovered_size_bytes / (1024 * 1024)
                                ) / elapsed
                            self.update_stats_after_download(
                                elapsed,
                                avg_speed_mib,
                                recovered_size_str,
                            )
                            self.offer_file_verification(
                                recovered_path,
                                operation_id,
                            )
                        except Exception as error:
                            TECHNICAL_LOGGER.warning(
                                "Could not update committed recovery UI: %s",
                                error,
                            )
                        try:
                            self.log_message(
                                "✅ Download completed successfully after "
                                "validated recovery!"
                            )
                        except Exception as error:
                            TECHNICAL_LOGGER.warning(
                                "Could not log committed recovery success: %s",
                                error,
                            )
                        try:
                            cleanup_failures.extend(
                                self._cleanup_recovery_artifact_when_safe(
                                    recovery_stem,
                                    recovery_candidate,
                                    successful=True,
                                    emit_warning=False,
                                )
                            )
                            cleanup_failures.extend(
                                self.cleanup_fragment_attempt(
                                    output_template,
                                    produced_file_path,
                                    excluded_candidates=(recovery_candidate,),
                                )
                            )
                        except Exception as error:
                            TECHNICAL_LOGGER.warning(
                                "Could not clean committed fragment artifacts: %s",
                                error,
                            )
                        if cleanup_failures:
                            self.log_message(
                                "⚠️ Download completed, but some temporary fragment "
                                "files could not be removed: "
                                + ", ".join(
                                    os.path.basename(path)
                                    for path in cleanup_failures
                                )
                            )
                        return
                    if recovery_observation.get("rate_limited"):
                        try:
                            self.adaptive_connections.record_rate_limit(
                                url,
                                1,
                                SEQUENTIAL_TRANSPORT,
                                0,
                                allow_sequential=False,
                                media_kind=MEDIA_FRAGMENTED,
                                retry_after_seconds=recovery_observation.get(
                                    "retry_after_seconds",
                                    0,
                                ),
                            )
                            self.save_config()
                        except Exception as error:
                            TECHNICAL_LOGGER.warning(
                                "Could not persist sequential rate limit: %s",
                                error,
                            )
                    self.log_message(
                        f"❌ Fragment {fragment_text} remained unavailable after all recovery attempts; "
                        "the partial download was preserved and no incomplete file was accepted."
                    )
                    self.reset_progress()
                    return
                if (
                    is_fragmented_stream
                    and fragment_failure_kind == RECOVERY_RATE_LIMIT
                    and adaptive_attempt < 12
                ):
                    probe_state['adaptive_tuning_triggered_by_rate_limit'] = True
                    stable_rate = int(probe_state['stable_rate_mib'] or 0)
                    rate_limited_probe = is_active_rate_probe(
                        rate_limit_mib,
                        probe_state['candidate_rate_mib'],
                    )
                    tuning_phase = probe_state['tuning_phase']
                    if tuning_phase == 'rate_confirmation':
                        remaining_candidates = consume_matching_stable_rate(
                            stable_rate_history,
                            int(rate_limit_mib),
                        )
                        fallback_rate_mib = (
                            remaining_candidates[-1]
                            if remaining_candidates
                            else 2
                        )
                        probe_state['stable_rate_mib'] = fallback_rate_mib
                        probe_state['total_rate_limit_mib'] = fallback_rate_mib
                        probe_state['candidate_rate_mib'] = 0
                        probe_state['candidate_proven'] = False
                        probe_state['tuning_phase'] = 'rate_confirmation'
                        probe_state['rate_stability_confirmation_active'] = True
                        fallback_connections = 1
                        remaining_history = remaining_candidates
                        fallback_probe_allowed = False
                        retry_description = (
                            "with the preceding successful speed "
                            f"{fallback_rate_mib} MiB/s for another 30-second "
                            "confirmation"
                        )
                    elif tuning_phase == 'connection_confirmation':
                        connection_history = tuple(
                            probe_state['stable_connection_history']
                        )
                        remaining_connections = (
                            connection_history[:-1]
                            if (
                                connection_history
                                and connection_history[-1] == connection_count
                            )
                            else connection_history
                        )
                        fallback_connections = (
                            remaining_connections[-1]
                            if remaining_connections
                            else 1
                        )
                        probe_state['stable_connection_history'] = (
                            remaining_connections
                        )
                        fallback_rate_mib = (
                            per_connection_rate_limit(
                                int(probe_state['total_rate_limit_mib'] or 2),
                                fallback_connections,
                            )
                            if rate_limit_mib > 0
                            else 0
                        )
                        lock_probe_state(
                            probe_state,
                            fallback_connections,
                            int(probe_state['total_rate_limit_mib'] or 0),
                        )
                        remaining_history = stable_rate_history
                        fallback_probe_allowed = False
                        retry_description = (
                            "with the preceding successful connection count "
                            f"{fallback_connections}, now locked for this file"
                        )
                    elif (
                        tuning_phase in {'normal', 'connections'}
                        and int(probe_state['stable_connections'] or 0) > 0
                        and int(probe_state['candidate_connections'] or 0)
                        == connection_count
                    ):
                        fallback_connections = max(
                            1,
                            int(probe_state['stable_connections'] or 1),
                        )
                        fallback_rate_mib = (
                            per_connection_rate_limit(
                                int(
                                    probe_state['total_rate_limit_mib']
                                    or probe_state['stable_rate_mib']
                                    or rate_limit_mib
                                ),
                                fallback_connections,
                            )
                            if tuning_phase == 'connections'
                            else 0
                        )
                        probe_state['failed_connections'].add(connection_count)
                        lock_probe_state(
                            probe_state,
                            fallback_connections,
                            int(
                                probe_state['total_rate_limit_mib']
                                or probe_state['stable_rate_mib']
                                or 0
                            ),
                        )
                        remaining_history = stable_rate_history
                        fallback_probe_allowed = False
                        retry_description = (
                            "locking the last successful combined configuration: "
                            f"{fallback_connections} connections"
                            + (
                                f" with a {fallback_rate_mib} MiB/s discovered "
                                "per-connection safety rate"
                                if fallback_rate_mib > 0
                                else " without a client speed cap"
                            )
                        )
                    elif (
                        tuning_phase == 'rate'
                        and rate_limited_probe
                        and stable_rate > 0
                    ):
                        probe_state['failed_rates'].add(rate_limit_mib)
                        probe_state['candidate_rate_mib'] = 0
                        probe_state['candidate_proven'] = False
                        probe_state['total_rate_limit_mib'] = stable_rate
                        probe_state['tuning_phase'] = 'rate_confirmation'
                        probe_state['rate_stability_confirmation_active'] = True
                        probe_state['stable_connections'] = 1
                        probe_state[
                            'stable_connection_throughput_mib'
                        ] = float(
                            probe_state['stable_throughput_mib'] or 0
                        )
                        probe_state[
                            'stable_connection_variation_mib'
                        ] = float(
                            probe_state['stable_rate_variation_mib'] or 0
                        )
                        probe_state['candidate_connections'] = 0
                        fallback_connections = 1
                        fallback_rate_mib = stable_rate
                        remaining_history = stable_rate_history
                        fallback_probe_allowed = False
                        retry_description = (
                            f"with the last successful speed {stable_rate} MiB/s "
                            "for a 30-second confirmation"
                        )
                    elif rate_limited_probe:
                        probe_state['failed_rates'].add(rate_limit_mib)
                        probe_state['probing_disabled'] = True
                        probe_state['candidate_rate_mib'] = 0
                        probe_state['candidate_proven'] = False
                        probe_state['probe_consumed'] = True
                        fallback_connections = max(1, connection_count)
                        fallback_rate_mib = stable_rate
                        remaining_history = consume_matching_stable_rate(
                            stable_rate_history,
                            stable_rate,
                        )
                        fallback_probe_allowed = False
                        retry_description = (
                            f"at the last stable level of {fallback_rate_mib} MiB/s "
                            f"after the {rate_limit_mib} MiB/s probe was rate-limited"
                        )
                    elif (
                        rate_limit_mib <= 0
                        and probe_state['single_unlimited_probe_attempted']
                        and connection_count == 1
                    ):
                        probe_state['tuning_phase'] = 'rate'
                        probe_state['stable_rate_mib'] = 0
                        probe_state['stable_throughput_mib'] = 0.0
                        probe_state['stable_rate_variation_mib'] = 0.0
                        probe_state['candidate_rate_mib'] = 0
                        probe_state['failed_rates'] = set()
                        probe_state['probing_disabled'] = False
                        probe_state['probe_consumed'] = False
                        probe_state['candidate_proven'] = False
                        probe_state['stable_connections'] = 1
                        probe_state['candidate_connections'] = 0
                        probe_state['total_rate_limit_mib'] = 0
                        fallback_connections = 1
                        fallback_rate_mib = 2
                        remaining_history = ()
                        fallback_probe_allowed = True
                        retry_description = (
                            "because one uncapped connection was also rate-limited; "
                            "starting the speed search at "
                            f"{fallback_rate_mib} MiB/s"
                        )
                    elif rate_limit_mib <= 0:
                        probe_state['tuning_phase'] = 'normal'
                        probe_state['stable_rate_mib'] = 0
                        probe_state['stable_throughput_mib'] = 0.0
                        probe_state['stable_rate_variation_mib'] = 0.0
                        probe_state['candidate_rate_mib'] = 0
                        probe_state['failed_rates'] = set()
                        probe_state['probing_disabled'] = False
                        probe_state['probe_consumed'] = False
                        probe_state['candidate_proven'] = False
                        probe_state['stable_connections'] = 0
                        probe_state['stable_connection_throughput_mib'] = 0.0
                        probe_state['stable_connection_variation_mib'] = 0.0
                        probe_state['candidate_connections'] = 0
                        probe_state['connection_confirmation_pending'] = False
                        probe_state['total_rate_limit_mib'] = 0
                        probe_state['single_unlimited_probe_attempted'] = True
                        fallback_connections = 1
                        fallback_rate_mib = 0
                        remaining_history = ()
                        fallback_probe_allowed = False
                        retry_description = (
                            "with one uncapped connection to isolate whether the "
                            "server rejected concurrency or transfer speed"
                        )
                    elif stable_rate_history:
                        # عند فشل اختبار سرعة أعلى، ارجع إلى آخر سرعة مستقرة
                        # من دون زيادة عدد الاتصالات الذي أثبت الخادم تحمله.
                        fallback_connections = max(1, connection_count)
                        fallback_rate_mib = stable_rate_history[-1]
                        remaining_history = stable_rate_history[:-1]
                        fallback_probe_allowed = False
                        lock_probe_state(
                            probe_state,
                            fallback_connections,
                            fallback_rate_mib,
                        )
                        retry_description = (
                            f"at the last stable level of {fallback_rate_mib} MiB/s "
                            f"with {fallback_connections} parallel connections"
                        )
                    elif connection_count > 1:
                        fallback_connections = 1
                        fallback_rate_mib = max(2, rate_limit_mib)
                        remaining_history = ()
                        # بعد أن يستقر الاتصال الواحد، اختبر سرعات أعلى تدريجياً.
                        fallback_probe_allowed = True
                        retry_description = (
                            f"with one connection capped at {fallback_rate_mib} MiB/s"
                        )
                    else:
                        fallback_connections = 1
                        fallback_rate_mib = 2
                        remaining_history = ()
                        fallback_probe_allowed = False
                        lock_probe_state(
                            probe_state,
                            fallback_connections,
                            fallback_rate_mib,
                        )
                        retry_description = "at the minimum safe level"

                    fallback_plan = self.adaptive_connections.record_rate_limit(
                        url,
                        connection_count,
                        NATIVE_TRANSPORT,
                        rate_limit_mib,
                        False,
                        MEDIA_FRAGMENTED,
                        fallback_connections=fallback_connections,
                        fallback_rate_limit_mib=fallback_rate_mib,
                        retry_after_seconds=server_retry_after_seconds,
                        probe_allowed=fallback_probe_allowed,
                    )
                    self.log_message(
                        f"⚠️ Server rate limit detected; retrying {retry_description} "
                        f"after a {fallback_plan.cooldown_seconds}s cooldown."
                    )
                    if self.cancel_event.wait(fallback_plan.cooldown_seconds):
                        self.log_message("Download cancelled during adaptive cooldown.")
                        return
                    if not self.is_download_operation_active(operation_id):
                        return
                    self.download_worker(
                        url,
                        output_path,
                        format_code,
                        request_args,
                        fallback_plan.connections,
                        adaptive_attempt + 1,
                        False,
                        operation_id,
                        fallback_plan.rate_limit_mib,
                        fallback_plan.probe_allowed,
                        remaining_history,
                        operation_started_at,
                        fragment_recovery_attempt,
                        stall_restart_attempt,
                        probe_state,
                        source_refresh_attempted,
                        recovery_state,
                        output_name=output_name,
                        **({"extra_ytdlp_args": extra_ytdlp_args} if extra_ytdlp_args else {}),
                    )
                    return
                self.log_message(f"❌ Download failed with error code {return_code}")
                self.window.after(0, lambda: self.set_status("Download failed", "error"))
                self.reset_progress()
        except Exception as e:
            if self.is_download_operation_active(operation_id):
                self.log_message(f"❌ Error: {str(e)}")
                self.window.after(0, lambda: self.set_status("Download failed", "error"))
        finally:
            if process is not None:
                self.unregister_download_process(operation_id, process)
            with self.download_operation_lock:
                restore_committed_operation = (
                    self._download_committed_operation_id == operation_id
                )
                restore_cancelled_operation = (
                    self._download_cancelled_operation_id == operation_id
                )
                operation_active = (
                    operation_id == self.download_operation_id
                    and not self.cancel_event.is_set()
                )
                if (
                    operation_active
                    or restore_committed_operation
                    or restore_cancelled_operation
                ):
                    self.download_btn.configure(state="normal")
                    self.cancel_btn.configure(state="disabled")
                    with self.state_lock:
                        self.state = "IDLE"
                if restore_committed_operation:
                    self._download_committed_operation_id = None
                if restore_cancelled_operation:
                    self._download_cancelled_operation_id = None

    @staticmethod
    def format_file_size(size_bytes):
        if size_bytes >= 1024 ** 3:
            return f"{size_bytes / (1024 ** 3):.2f} GiB"
        return f"{size_bytes / (1024 ** 2):.2f} MiB"

    @staticmethod
    def format_remaining_time(seconds):
        seconds = max(0, int(round(seconds)))
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        if hours:
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return f"{minutes:02d}:{seconds:02d}"

    @staticmethod
    def safe_output_name(name):
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name or '').strip(' .')
        return name[:140] or 'video'

    @staticmethod
    def normalize_custom_output_name(name):
        name = str(name or "").strip()
        if not name:
            return ""
        stem, extension = os.path.splitext(name)
        if extension.lower() in {
            ".mp4", ".mkv", ".webm", ".mov", ".avi", ".flv", ".ts",
            ".m4v", ".mp3", ".m4a", ".aac", ".opus", ".ogg", ".wav",
        }:
            name = stem
        return DownloadExecutionMixin.safe_output_name(name)

    def refresh_fragmented_stream_url(
        self,
        current_url,
        format_code,
        request_args,
        page_url,
        operation_id=None,
    ):
        page_url = str(page_url or "").strip()
        parsed_page_url = urlparse(page_url)
        if (
            not page_url
            or page_url == current_url
            or parsed_page_url.scheme.lower() not in ('http', 'https')
            or not parsed_page_url.netloc
        ):
            return ''
        executable = self.get_ytdlp_executable()
        command = [executable, '-g', '--no-playlist', '--no-warnings']
        if format_code:
            command.extend(['-f', str(format_code)])
        command.extend(list(request_args or ()))
        command.append(page_url)
        try:
            result = self._run_recovery_validation_command(
                command,
                60,
                operation_id,
            )
        except (OSError, subprocess.SubprocessError):
            return ''
        if result is None or result.returncode != 0:
            return ''
        for candidate in result.stdout.splitlines():
            candidate = candidate.strip()
            parsed_candidate = urlparse(candidate)
            if (
                candidate != current_url
                and parsed_candidate.scheme.lower() in ("http", "https")
                and parsed_candidate.netloc
                and self.is_manifest_stream_url(candidate)
            ):
                return candidate
        return ''

    def get_download_output_template(
        self, output_path, url, is_manifest=False, output_name="",
    ):
        """إرجاع قالب إخراج قصير وآمن حتى لا يتحول رابط البث إلى اسم ملف."""
        if output_name:
            filename = f"{self.safe_output_name(output_name)}.%(ext)s"
            return os.path.join(output_path, filename)
        if not is_manifest:
            return os.path.join(output_path, "%(title)s.%(ext)s")

        # عنوان الصفحة القادم من الإضافة هو السياق الصحيح للرابط الملتقط. لا نستخدم
        # عنوان تحليل سابق كي لا يرث بث جديد اسم فيديو قديم.
        page_title = self.get_browser_capture_metadata(url).get("title", "")
        info_title = str((self.video_info or {}).get("title") or "").strip()
        if info_title in ("N/A", "--", "Video title unavailable"):
            info_title = ""
        title = page_title or info_title or "stream"
        fingerprint = hashlib.sha256(url.encode("utf-8", errors="ignore")).hexdigest()[:10]
        filename = f"{self.safe_output_name(title)[:110]}-{fingerprint}.%(ext)s"
        return os.path.join(output_path, filename)

    @staticmethod
    def is_valid_fragmented_final_output(output_template, candidate_path):
        """التحقق الصارم من تطابق ملف نهائي مع قالب البث ومجلده."""
        marker = ".%(ext)s"
        if marker not in output_template or not candidate_path:
            return False
        template_stem = os.path.abspath(output_template.split(marker, 1)[0])
        output_directory = os.path.dirname(template_stem)
        canonical_output_directory = os.path.normcase(
            os.path.realpath(output_directory)
        )
        stem_prefix = f"{os.path.basename(template_stem)}."
        candidate = os.path.abspath(str(candidate_path))
        basename = os.path.basename(candidate)
        if not os.path.normcase(basename).startswith(
            os.path.normcase(stem_prefix)
        ):
            return False
        extension = basename[len(stem_prefix):].casefold()
        media_extensions = {
            "3gp", "aac", "avi", "flac", "flv", "m4a", "m4v", "mka",
            "mkv", "mov", "mp3", "mp4", "mpeg", "mpg", "oga", "ogg",
            "ogv", "opus", "ts", "wav", "webm", "wmv",
        }
        if extension not in media_extensions:
            return False
        if (
            os.path.normcase(os.path.dirname(os.path.realpath(candidate)))
            != canonical_output_directory
        ):
            return False
        return os.path.isfile(candidate)

    @staticmethod
    def find_fragmented_final_output(output_template):
        """اكتشاف ملف وسائط نهائي وحيد يطابق ساق قالب البث حرفياً."""
        marker = ".%(ext)s"
        if marker not in output_template:
            return ""
        template_stem = os.path.abspath(output_template.split(marker, 1)[0])
        output_directory = os.path.dirname(template_stem)
        matches = []
        try:
            entries = os.scandir(output_directory)
        except OSError:
            return ""
        with entries:
            for entry in entries:
                candidate = os.path.abspath(entry.path)
                if DownloadExecutionMixin.is_valid_fragmented_final_output(
                    output_template,
                    candidate,
                ):
                    matches.append(candidate)
        if not matches:
            return ""
        if len(matches) == 1:
            return matches[0]
        try:
            return max(matches, key=os.path.getmtime)
        except OSError:
            return matches[0]

    @staticmethod
    def remove_owned_recovery_promotion(
        promoted_path,
        expected_recovery_path,
        output_template,
    ):
        if not getattr(promoted_path, "recovery_promotion_owned", False):
            return []
        final_path = os.path.abspath(str(promoted_path))
        source_path = os.path.abspath(
            getattr(promoted_path, "recovery_source_path", "")
        )
        expected_recovery_path = os.path.abspath(expected_recovery_path)
        output_directory = os.path.normcase(
            os.path.realpath(
                os.path.dirname(
                    os.path.abspath(output_template.split(".%(ext)s", 1)[0])
                )
            )
        )
        if (
            not source_path
            or os.path.normcase(os.path.realpath(source_path))
            != os.path.normcase(os.path.realpath(expected_recovery_path))
            or os.path.normcase(os.path.dirname(os.path.realpath(final_path)))
            != output_directory
            or os.path.normcase(os.path.dirname(os.path.realpath(source_path)))
            != output_directory
        ):
            return []
        for attempt in range(5):
            try:
                if not (
                    os.path.isfile(final_path)
                    and os.path.isfile(source_path)
                    and os.path.samefile(final_path, source_path)
                ):
                    return []
                os.remove(final_path)
                return []
            except OSError:
                if attempt < 4:
                    time.sleep(0.25)
        try:
            still_owned = (
                os.path.isfile(final_path)
                and os.path.isfile(source_path)
                and os.path.samefile(final_path, source_path)
            )
        except OSError:
            still_owned = False
        return [final_path] if still_owned else []

    def release_recovery_promotion_reservation(self, promoted_path):
        artifact_identity = getattr(
            promoted_path,
            "recovery_artifact_identity",
            "",
        )
        reservation = getattr(
            promoted_path,
            "recovery_artifact_reservation",
            None,
        )
        if not artifact_identity or reservation is None:
            return []
        with self.recovery_artifact_lock:
            tracked = self._recovery_artifact_processes.get(
                artifact_identity,
                set(),
            )
            tracked.discard(reservation)
            if tracked:
                self._recovery_artifact_processes[artifact_identity] = tracked
            else:
                self._recovery_artifact_processes.pop(artifact_identity, None)
        promoted_path.recovery_artifact_reservation = None
        return []

    def cleanup_cancelled_recovery_promotion(
        self,
        promoted_path,
        recovery_candidate,
        output_template,
    ):
        """Roll back a promotion without deleting evidence needed to retry it."""
        promotion_failures = self.remove_owned_recovery_promotion(
            promoted_path,
            recovery_candidate,
            output_template,
        )
        if promotion_failures:
            artifact_identity = getattr(
                promoted_path,
                "recovery_artifact_identity",
                "",
            ) or os.path.normcase(os.path.realpath(recovery_candidate))
            with self.recovery_artifact_lock:
                self._quarantine_recovery_artifact_locked(
                    artifact_identity,
                    os.path.abspath(recovery_candidate),
                )
            self.release_recovery_promotion_reservation(promoted_path)
            return promotion_failures, []

        self.release_recovery_promotion_reservation(promoted_path)
        recovery_stem = output_template.split(".%(ext)s", 1)[0]
        cleanup_failures = self._cleanup_recovery_artifact_when_safe(
            recovery_stem,
            recovery_candidate,
            emit_warning=False,
        )
        return [], cleanup_failures

    @staticmethod
    def cleanup_fragment_attempt(
        output_template,
        produced_file_path="",
        extra_candidates=(),
        excluded_candidates=(),
    ):
        """حذف ملفات المحاولة الجزئية فقط، مع عدم لمس أي ملف نهائي."""
        template_stem = os.path.abspath(
            output_template.split(".%(ext)s", 1)[0]
        )
        output_directory = os.path.dirname(template_stem)
        canonical_output_directory = os.path.normcase(
            os.path.realpath(output_directory)
        )
        stem_prefix = f"{os.path.basename(template_stem)}."
        produced_path = (
            os.path.abspath(produced_file_path) if produced_file_path else ""
        )
        canonical_produced_path = (
            os.path.normcase(os.path.realpath(produced_path))
            if produced_path
            else ""
        )
        canonical_excluded_paths = {
            os.path.normcase(os.path.realpath(os.path.abspath(path)))
            for path in (excluded_candidates or ())
            if path
        }
        candidates = {
            os.path.abspath(path)
            for path in (extra_candidates or ())
            if path
        }
        try:
            candidates.update(
                os.path.abspath(entry.path)
                for entry in os.scandir(output_directory)
            )
        except OSError:
            pass

        failures = []
        for candidate in sorted(candidates):
            candidate = os.path.abspath(candidate)
            canonical_candidate = os.path.normcase(os.path.realpath(candidate))
            if (
                os.path.normcase(os.path.dirname(canonical_candidate))
                != canonical_output_directory
            ):
                continue
            basename = os.path.basename(candidate)
            if not basename.startswith(stem_prefix):
                continue
            temporary_suffix = basename[len(stem_prefix):]
            if not (
                temporary_suffix.endswith(".part")
                or re.search(r"\.part-frag\d+$", temporary_suffix, re.I)
                or temporary_suffix.endswith(".ytdl")
            ):
                continue
            if (
                canonical_produced_path
                and canonical_candidate == canonical_produced_path
            ):
                continue
            if canonical_candidate in canonical_excluded_paths:
                continue
            if produced_path and os.path.exists(candidate) and os.path.exists(produced_path):
                try:
                    if os.path.samefile(candidate, produced_path):
                        continue
                except OSError:
                    pass
            removed = False
            for attempt in range(5):
                try:
                    if os.path.isfile(candidate):
                        os.remove(candidate)
                    removed = True
                    break
                except OSError:
                    if attempt < 4:
                        time.sleep(0.25)
            if not removed and os.path.isfile(candidate):
                failures.append(candidate)
        return failures

    @staticmethod
    def cleanup_failed_fragment_artifacts(
        output_template: str,
        fragment_number: int | None,
    ) -> tuple[list[str], list[str]]:
        """Remove only the owned partial files for one rejected fragment."""
        try:
            fragment = int(fragment_number)
        except (TypeError, ValueError):
            return [], []
        if fragment < 0 or ".%(ext)s" not in str(output_template or ""):
            return [], []

        template_stem = os.path.abspath(output_template.split(".%(ext)s", 1)[0])
        output_directory = os.path.dirname(template_stem)
        canonical_output_directory = os.path.normcase(
            os.path.realpath(output_directory)
        )
        stem_prefix = f"{os.path.basename(template_stem)}."
        fragment_suffix = re.compile(
            rf"\.part-frag{fragment}(?:\.part)?$",
            re.IGNORECASE,
        )
        candidates = []
        try:
            with os.scandir(output_directory) as entries:
                for entry in entries:
                    if not entry.is_file():
                        continue
                    if not entry.name.startswith(stem_prefix):
                        continue
                    if fragment_suffix.search(entry.name):
                        candidates.append(os.path.abspath(entry.path))
        except OSError:
            return [], []

        removed = []
        failures = []
        for candidate in sorted(candidates):
            canonical_candidate = os.path.normcase(os.path.realpath(candidate))
            if (
                os.path.normcase(os.path.dirname(canonical_candidate))
                != canonical_output_directory
            ):
                continue
            last_error = None
            for attempt in range(
                len(FRAGMENT_CLEANUP_RETRY_DELAYS_SECONDS) + 1
            ):
                try:
                    os.remove(candidate)
                    removed.append(candidate)
                    last_error = None
                    break
                except FileNotFoundError:
                    last_error = None
                    break
                except OSError as error:
                    last_error = error
                    if attempt < len(FRAGMENT_CLEANUP_RETRY_DELAYS_SECONDS):
                        time.sleep(
                            FRAGMENT_CLEANUP_RETRY_DELAYS_SECONDS[attempt]
                        )
            if last_error is not None and os.path.exists(candidate):
                failures.append(candidate)
                TECHNICAL_LOGGER.warning(
                    "Rejected fragment cleanup failed after bounded retries: "
                    "file=%s error=%r",
                    os.path.basename(candidate),
                    last_error,
                )
        return removed, failures

    def cleanup_committed_native_fragmented_artifacts(
        self,
        operation_id,
        output_template,
        produced_file_path,
    ):
        """Remove resume artifacts only after this operation is committed."""
        with self.download_operation_lock:
            if self._download_committed_operation_id != operation_id:
                return []
        recovery_stem = output_template.split(".%(ext)s", 1)[0]
        recovery_candidate = f"{recovery_stem}.recovery.mp4.part"
        cleanup_failures = self._cleanup_recovery_artifact_when_safe(
            recovery_stem,
            recovery_candidate,
            successful=True,
            emit_warning=False,
        )
        cleanup_failures.extend(
            self.cleanup_fragment_attempt(
                output_template,
                produced_file_path,
                excluded_candidates=(recovery_candidate,),
            )
        )
        return cleanup_failures

    @staticmethod
    def next_available_path(path):
        if not os.path.exists(path):
            return path
        root, extension = os.path.splitext(path)
        index = 1
        while os.path.exists(f"{root} ({index}){extension}"):
            index += 1
        return f"{root} ({index}){extension}"

    def _restore_cancelled_download_ui(self, operation_id):
        with self.download_operation_lock:
            restore_cancelled_operation = (
                self._download_cancelled_operation_id == operation_id
            )
            operation_active = (
                operation_id == self.download_operation_id
                and not self.cancel_event.is_set()
            )
            if operation_active or restore_cancelled_operation:
                self.current_process = None
                self.pause_download_btn.configure(state="disabled", text="Pause")
                self.download_btn.configure(state="normal")
                self.cancel_btn.configure(state="disabled")
                with self.state_lock:
                    self.state = "IDLE"
            if restore_cancelled_operation:
                self._download_cancelled_operation_id = None

    def get_fragmented_stream_format_ids(self, url, request_args, operation_id=None):
        """تحديد أفضل مساري فيديو وصوت منفصلين لقائمة بث مباشرة عند توفرهما."""
        executable = self.get_ytdlp_executable()
        command = [executable, "-J", "--no-progress", "--quiet"]
        command.extend(request_args or [])
        command.append(url)
        flags = get_platform_flags()
        process = None
        try:
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                **flags,
            )
            if operation_id is not None and not self.register_download_process(
                operation_id, process
            ):
                raise RuntimeError("Download cancelled by user")

            stdout_chunks = []
            stderr_chunks = []

            def _read_pipe(pipe, collector):
                try:
                    if pipe is not None:
                        collector.append(pipe.read())
                except Exception:
                    pass

            stdout_thread = threading.Thread(
                target=_read_pipe, args=(process.stdout, stdout_chunks), daemon=True
            )
            stderr_thread = threading.Thread(
                target=_read_pipe, args=(process.stderr, stderr_chunks), daemon=True
            )
            stdout_thread.start()
            stderr_thread.start()

            deadline = time.monotonic() + 30.0
            while process.poll() is None:
                if (
                    operation_id is not None
                    and not self.is_download_operation_active(operation_id)
                ):
                    self.terminate_process_safely(process, timeout=1.0)
                    raise RuntimeError("Download cancelled by user")
                if time.monotonic() >= deadline:
                    self.terminate_process_safely(process, timeout=1.0)
                    raise RuntimeError("Stream track inspection timed out after 30s")
                time.sleep(0.1)

            stdout_thread.join(timeout=2.0)
            stderr_thread.join(timeout=2.0)
            stdout_text = "".join(stdout_chunks)
            stderr_text = "".join(stderr_chunks)
            if process.returncode != 0:
                raise RuntimeError(
                    stderr_text.strip()[-300:] or "Could not inspect stream formats"
                )
            info = json.loads(stdout_text)
            formats = info.get("formats", [])
            requested_formats = info.get("requested_formats") or []
        finally:
            if operation_id is not None and process is not None:
                self.unregister_download_process(operation_id, process)

        def is_audio_track(item):
            vcodec = str(item.get("vcodec") or "").lower()
            resolution = str(item.get("resolution") or "").lower()
            acodec = str(item.get("acodec") or "").lower()
            if acodec == "none":
                return False
            if vcodec == "none" or resolution == "audio only":
                return True
            fid = str(item.get("format_id") or "").lower()
            if fid.startswith("audio") and not (item.get("height") or item.get("width")):
                return True
            return False

        def is_video_track(item):
            if is_audio_track(item):
                return False
            vcodec = str(item.get("vcodec") or "").lower()
            if vcodec == "none":
                return False
            resolution = str(item.get("resolution") or "").lower()
            if resolution == "audio only":
                return False
            height = item.get("height") or 0
            width = item.get("width") or 0
            if height > 0 or width > 0:
                return True
            if vcodec and vcodec not in ("none", "unknown"):
                return True
            return False

        requested_video = next(
            (
                item for item in requested_formats
                if isinstance(item, dict) and is_video_track(item) and item.get("format_id")
            ),
            None,
        )
        requested_audio = next(
            (
                item for item in requested_formats
                if isinstance(item, dict) and is_audio_track(item) and item.get("format_id")
            ),
            None,
        )
        if requested_video and requested_audio:
            return str(requested_video.get("format_id", "")), str(requested_audio.get("format_id", ""))

        video_formats = [item for item in formats if is_video_track(item)]
        audio_formats = [item for item in formats if is_audio_track(item)]
        if not video_formats or not audio_formats:
            return None, None

        video = max(
            video_formats,
            key=lambda item: (
                item.get("height") or 0,
                item.get("fps") or 0,
                item.get("tbr") or 0,
            ),
        )
        audio = max(
            audio_formats,
            key=lambda item: (
                item.get("abr") or item.get("tbr") or 0,
                item.get("preference") or 0,
                item.get("language_preference") or 0,
                item.get("asr") or 0,
            ),
        )
        return str(video.get("format_id", "")), str(audio.get("format_id", ""))

    def download_m3u8_with_parallel_fallback(
        self,
        url,
        output_path,
        request_args,
        operation_id,
        fragment_refresh_page_url="",
        output_name="",
    ):
        """تشغيل المسارين بالتوازي لقوائم البث، ثم الرجوع للطريقة الموثوقة إن لم تتوفر مسارات منفصلة."""
        if not self.wait_for_download_resume(operation_id):
            self._restore_cancelled_download_ui(operation_id)
            return
        try:
            video_format, audio_format = self.get_fragmented_stream_format_ids(
                url, request_args, operation_id=operation_id
            )
        except Exception as error:
            if not self.is_download_operation_active(operation_id):
                self._restore_cancelled_download_ui(operation_id)
                return
            self.log_message(f"⚠️ Could not inspect separate m3u8 tracks; using standard download: {str(error)}")
            video_format, audio_format = None, None

        if not self.is_download_operation_active(operation_id):
            self._restore_cancelled_download_ui(operation_id)
            return

        if video_format and audio_format:
            self.log_message("✅ Separate m3u8 video and audio tracks found; starting parallel download.")
            completed = self.download_video_and_audio_parallel(
                url,
                output_path,
                video_format,
                audio_format,
                request_args,
                operation_id=operation_id,
                fragment_refresh_page_url=fragment_refresh_page_url,
                output_name=output_name,
            )
            if completed:
                return
            if not self.is_download_operation_active(operation_id):
                self._restore_cancelled_download_ui(operation_id)
                return
            self.log_message("⚠️ Parallel m3u8 download failed; retrying once with the standard downloader.")
        else:
            self.log_message("ℹ️ Separate m3u8 tracks were not available; using the standard downloader.")

        self.download_worker(
            url,
            output_path,
            None,
            request_args,
            operation_id=operation_id,
            fragment_refresh_page_url=fragment_refresh_page_url,
            output_name=output_name,
        )

    def download_video_and_audio_parallel(
        self,
        url,
        output_path,
        video_format,
        audio_format,
        request_args,
        adaptive_total_connections=None,
        adaptive_attempt=0,
        operation_id=None,
        fragment_refresh_page_url="",
        output_name="",
    ):
        """تنزيل مساري البث معاً ثم دمجهما في ملف واحد."""
        if operation_id is None:
            operation_id = self.begin_download_operation()
        if not self.wait_for_download_resume(operation_id):
            return False
        with self.state_lock:
            self.state = "DOWNLOADING"
        temp_dir = None
        try:
            self.download_start_time = time.time()
            timing_start = time.monotonic()
            def log_timing(stage):
                self.log_message(f"⏱️ Timing — {stage}: {time.monotonic() - timing_start:.2f}s")
            self.final_size_str = "Unknown"
            self.final_size_bytes = 0
            with self.progress_update_lock:
                self.last_progress_update.clear()
                self.last_download_log_update.clear()
            self.reset_progress()
            self.update_progress(0, "--", "--", "--")
            os.makedirs(output_path, exist_ok=True)
            temp_dir = tempfile.mkdtemp(prefix=".video_downloader_", dir=output_path)
            log_timing("temporary workspace ready")
            connection_plan = (
                self.adaptive_connections.initial_plan(url)
                if adaptive_total_connections is None
                else None
            )
            total_connections = (
                connection_plan.connections
                if connection_plan is not None
                else int(adaptive_total_connections)
            )
            if (
                connection_plan is not None
                and not connection_plan.rate_limit_mib
                and total_connections >= DEFAULT_CONNECTIONS
            ):
                max_allowed = max(
                    total_connections,
                    int(
                        getattr(
                            self.adaptive_connections,
                            "max_connections",
                            total_connections,
                        )
                        or total_connections
                    ),
                )
                total_connections = min(max_allowed, total_connections + 4)
            video_connections, audio_connections = allocate_parallel_stream_connections(
                total_connections,
                video_weight=2 / 3,
            )

            ytdlp_bin = self.get_ytdlp_executable()
            user_dl_bytes = parse_speed_limit_bytes_per_sec(
                self._get_user_download_speed_limit()
            )
            shared_stream_connections = max(1, video_connections + audio_connections)
            per_conn_rate_arg = (
                self._format_ytdlp_rate_bytes(user_dl_bytes // shared_stream_connections)
                if user_dl_bytes > 0
                else ""
            )

            def build_stream_command(connection_count, format_code, output_template):
                is_direct_stream_url = str(format_code or "").strip().startswith(("http://", "https://"))
                target_stream_url = str(format_code).strip() if is_direct_stream_url else url
                command = [
                    ytdlp_bin,
                    "--concurrent-fragments", str(connection_count),
                    "--socket-timeout", "60",
                    "--retries", "10",
                    "--fragment-retries", str(FRAGMENT_RETRY_ATTEMPTS),
                    "--retry-sleep", "fragment:exp=1:5",
                    "--file-access-retries", "5",
                    "--geo-bypass",
                    "--abort-on-unavailable-fragments",
                    "--no-mtime",
                ]
                if per_conn_rate_arg:
                    command.extend(["--limit-rate", per_conn_rate_arg])
                is_m3u8_target = (
                    self.is_m3u8_stream_url(target_stream_url)
                    if hasattr(self, "is_m3u8_stream_url")
                    else ('.m3u8' in target_stream_url.lower())
                )
                if is_m3u8_target:
                    command.append("--hls-prefer-native")
                    command.append("--hls-use-mpegts")
                command.extend(request_args or [])
                if is_direct_stream_url:
                    return command + ["-o", output_template, target_stream_url]
                return command + ["-f", format_code, "-o", output_template, target_stream_url]

            def format_with_fallback(format_code, fallback_selector):
                code = str(format_code or "").strip()
                if not code:
                    return fallback_selector
                if code.startswith(("http://", "https://")) or "/" in code:
                    return code
                return f"{code}/{fallback_selector}"

            video_cmd = build_stream_command(
                video_connections,
                format_with_fallback(video_format, "bestvideo"),
                os.path.join(temp_dir, "video.%(ext)s"),
            )
            audio_cmd = build_stream_command(
                audio_connections,
                format_with_fallback(audio_format, "bestaudio"),
                os.path.join(temp_dir, "audio.%(ext)s"),
            )

            self.log_message(
                "Downloading video and audio with an adaptive shared budget of "
                f"{total_connections} connections ({video_connections} video + {audio_connections} audio)..."
            )
            self.log_message(f"Video command: {self.format_command_for_log(video_cmd)}")
            self.log_message(f"Audio command: {self.format_command_for_log(audio_cmd)}")
            flags = get_platform_flags()
            video_process = subprocess.Popen(video_cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', **flags)
            audio_process = subprocess.Popen(audio_cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', **flags)
            if not self.register_download_process(operation_id, video_process):
                self.terminate_process_safely(audio_process)
                return False
            if not self.register_download_process(operation_id, audio_process):
                self.terminate_process_safely(video_process)
                return False
            log_timing("video and audio processes started")
            self.current_process = video_process
            self.parallel_processes = [video_process, audio_process]

            output_queue = queue.Queue()
            def forward_output(label, process):
                for line in process.stdout:
                    output_queue.put((label, line))
                output_queue.put((label, None))

            for label, process in (("Video", video_process), ("Audio", audio_process)):
                threading.Thread(target=forward_output, args=(label, process), daemon=True).start()

            active = {"Video", "Audio"}
            first_fragment_seen = set()
            rate_limited_streams = set()
            server_retry_after_seconds = 0
            while active:
                if not self.is_download_operation_active(operation_id):
                    self.terminate_process_safely(video_process)
                    self.terminate_process_safely(audio_process)
                    return False
                label, line = output_queue.get()
                if line is None:
                    active.discard(label)
                    log_timing(f"{label.lower()} downloader finished")
                    continue
                line = line.strip()
                server_retry_after_seconds = max(
                    server_retry_after_seconds,
                    extract_retry_after_seconds(line),
                )
                line_is_rate_limited = is_rate_limit_output(line)
                if line_is_rate_limited:
                    self.block_file_verification(operation_id)
                    rate_limited_streams.add(label)
                if (
                    "[download]" in line
                    and not line_is_rate_limited
                    and label not in first_fragment_seen
                ):
                    first_fragment_seen.add(label)
                    log_timing(f"first {label.lower()} fragment received")
                parsed = self.parse_ytdlp_output(line, label) if line else False
                if line:
                    self.log_download_output(label, line, parsed)

            video_process.wait()
            audio_process.wait()
            if not self.is_download_operation_active(operation_id) or video_process.returncode != 0 or audio_process.returncode != 0:
                if rate_limited_streams and self.is_download_operation_active(operation_id):
                    fallback_plan = self.adaptive_connections.record_rate_limit(
                        url,
                        total_connections,
                        NATIVE_TRANSPORT,
                        0,
                        False,
                        MEDIA_FRAGMENTED,
                        fallback_connections=1,
                        fallback_rate_limit_mib=2,
                        retry_after_seconds=server_retry_after_seconds,
                        probe_allowed=True,
                    )
                    self.log_message(
                        "⚠️ A rate limit affected the parallel tracks; switching to "
                        "one connection for same-download speed learning, starting at "
                        f"{fallback_plan.rate_limit_mib} MiB/s after a "
                        f"{fallback_plan.cooldown_seconds}s cooldown."
                    )
                    if self.cancel_event.wait(fallback_plan.cooldown_seconds):
                        return False
                    if not self.is_download_operation_active(operation_id):
                        return False
                    self.download_worker(
                        url,
                        output_path,
                        None,
                        request_args,
                        fallback_plan.connections,
                        adaptive_attempt + 1,
                        False,
                        operation_id,
                        fallback_plan.rate_limit_mib,
                        True,
                        (),
                        self.download_start_time,
                        probe_state={
                            'tuning_phase': 'rate',
                            'stable_connections': 1,
                        },
                        fragment_refresh_page_url=fragment_refresh_page_url,
                        output_name=output_name,
                    )
                    return True
                self.log_message("❌ Parallel download did not complete; the final merge was skipped.")
                self.reset_progress()
                return False

            video_files = [path for path in glob.glob(os.path.join(temp_dir, "video.*")) if not path.endswith('.part')]
            audio_files = [path for path in glob.glob(os.path.join(temp_dir, "audio.*")) if not path.endswith('.part')]
            if not video_files or not audio_files:
                raise RuntimeError("The downloaded video or audio file could not be located")
            video_path = max(video_files, key=os.path.getsize)
            audio_path = max(audio_files, key=os.path.getsize)
            title = (
                output_name
                or self.get_browser_capture_metadata(url).get("title")
                or (self.video_info or {}).get("title")
                or "video"
            )
            final_path = self.next_available_path(os.path.join(output_path, f"{self.safe_output_name(title)}.mp4"))

            log_timing("merge started")
            self.log_message("Merging the completed video and audio tracks...")
            ffmpeg_bin = self.find_executable("ffmpeg") or "ffmpeg"
            merge_process = subprocess.run(
                [ffmpeg_bin, "-y", "-i", video_path, "-i", audio_path, "-c", "copy", final_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding='utf-8',
                errors='replace',
                **flags,
            )
            if merge_process.returncode != 0:
                raise RuntimeError(merge_process.stderr.strip()[-300:] or "FFmpeg merge failed")
            log_timing("merge finished")

            paused_total = float(getattr(self, "_download_paused_seconds_total", 0.0) or 0.0)
            elapsed = max(0.001, (time.time() - self.download_start_time) - paused_total)
            self.final_size_bytes = os.path.getsize(final_path)
            self.final_size_str = self.format_file_size(self.final_size_bytes)
            self._last_succeeded_operation_id = operation_id
            average_speed = (self.final_size_bytes / (1024 * 1024)) / elapsed if elapsed > 0 else 0
            self.adaptive_connections.record_success(url, total_connections)
            self.save_config()
            self.log_message("✅ Video and audio were downloaded in parallel and merged successfully!")
            self.update_progress(100, "--", "--", "--")
            self.update_stats_after_download(elapsed, average_speed, self.final_size_str)
            self.offer_file_verification(final_path, operation_id)
            return True
        except Exception as error:
            self.log_message(f"❌ Parallel download error: {str(error)}")
            self.reset_progress()
            return False
        finally:
            for process in (locals().get("video_process"), locals().get("audio_process")):
                if process is not None:
                    self.unregister_download_process(operation_id, process)
            if self.is_download_operation_active(operation_id):
                self.parallel_processes = []
            if temp_dir:
                shutil.rmtree(temp_dir, ignore_errors=True)
            if self.is_download_operation_active(operation_id):
                self.window.after(0, lambda: self.download_btn.configure(state="normal"))
                self.window.after(0, lambda: self.cancel_btn.configure(state="disabled"))
                with self.state_lock:
                    self.state = "IDLE"

    def download_torrent_source(self, source, output_path, operation_id=None, output_name=""):
        """Download the actual content of a .torrent file or Magnet link using aria2c P2P."""
        if operation_id is None:
            operation_id = self.begin_download_operation()
        if not self.wait_for_download_resume(operation_id):
            return False
        with self.state_lock:
            self.state = "DOWNLOADING"
        process = None
        try:
            self.download_start_time = time.time()
            self.final_size_str = "Unknown"
            self.final_size_bytes = 0
            with self.progress_update_lock:
                self.last_progress_update.clear()
                self.last_download_log_update.clear()
            self.reset_progress()
            self.update_progress(0, "--", "--", "--", force=True)
            self.app_state.update({"p2p_stats": "Connecting to DHT / PEX / Trackers..."})

            aria2_bin = self.find_executable("aria2c") or os.path.join(APP_DIRECTORY, "aria2c.exe")
            if not os.path.isfile(aria2_bin):
                raise RuntimeError("aria2c.exe is required for BitTorrent/Magnet downloads.")

            base_dir = os.path.abspath(output_path or os.path.expanduser("~/Downloads"))
            if output_name:
                target_dir = os.path.join(base_dir, self.safe_output_name(output_name))
            else:
                target_dir = base_dir
            os.makedirs(target_dir, exist_ok=True)

            try:
                before_entries = {entry.name for entry in os.scandir(target_dir)}
            except OSError:
                before_entries = set()

            dl_limit_raw = self.max_download_limit_var.get() if hasattr(self, "max_download_limit_var") else "0"
            ul_limit_raw = self.max_upload_limit_var.get() if hasattr(self, "max_upload_limit_var") else "0"
            dl_limit = normalize_aria2_speed_limit(dl_limit_raw)
            ul_limit = normalize_aria2_speed_limit(ul_limit_raw)

            command = build_aria2_torrent_command(
                aria2_bin,
                source,
                target_dir,
                max_download_limit=dl_limit,
                max_upload_limit=ul_limit,
            )
            title = (
                output_name
                or (self.video_info or {}).get("title")
                or extract_magnet_display_name(source)
            )
            dl_desc = "Unlimited" if dl_limit == "0" else f"{dl_limit}/s"
            ul_desc = "Unlimited" if ul_limit == "0" else f"{ul_limit}/s"
            self.log_message(
                f"🧲 Starting P2P BitTorrent/Magnet download: {title} "
                f"(DL Limit: {dl_desc}, UL Limit: {ul_desc})"
            )

            flags = get_platform_flags()
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                **flags,
            )
            if not self.register_download_process(operation_id, process):
                return False

            completed_paths = []
            last_total_str = "--"
            last_downloaded_str = "0B"
            last_seeders = 0
            last_peers = 0

            for raw_line in process.stdout:
                if not self.is_download_operation_active(operation_id):
                    self.terminate_process_safely(process)
                    break
                line = raw_line.strip()
                if not line:
                    continue
                complete_match = re.search(r"Download complete:\s*(.+)$", line)
                if complete_match:
                    candidate_path = complete_match.group(1).strip()
                    if candidate_path and not candidate_path.lower().endswith(".torrent"):
                        completed_paths.append(candidate_path)

                snap = parse_aria2_torrent_output(line)
                if snap is not None:
                    last_seeders = snap.seeders
                    last_peers = snap.peers
                    if snap.total_str and snap.total_str != "--":
                        last_total_str = snap.total_str
                    if snap.downloaded_str:
                        last_downloaded_str = snap.downloaded_str
                    size_display = (
                        f"{snap.downloaded_str} / {snap.total_str}"
                        if snap.total_str and snap.total_str != "--"
                        else snap.downloaded_str
                    )
                    self.update_progress(
                        snap.percent,
                        snap.download_speed,
                        size_display,
                        snap.eta,
                        stream_key="Torrent",
                    )
                    phase_prefix = "Fetching Magnet Metadata · " if snap.is_metadata_phase else ""
                    self.app_state.update(
                        {
                            "p2p_stats": (
                                f"{phase_prefix}Active Seeders: {snap.seeders} · "
                                f"Active Peers: {snap.peers} · UL: {snap.upload_speed}"
                            )
                        }
                    )
                self.log_download_output("Torrent", line, parsed=bool(snap))

            process.wait()
            if not self.is_download_operation_active(operation_id):
                self.log_message("Download cancelled by user.")
                self.reset_progress()
                return False

            if process.returncode != 0:
                self.log_message(f"❌ Torrent download failed (exit code {process.returncode}).")
                self.set_status("Torrent download failed", "error")
                self.reset_progress()
                return False

            recorded_path = ""
            for candidate in reversed(completed_paths):
                if os.path.exists(candidate):
                    recorded_path = os.path.abspath(candidate)
                    break
            if not recorded_path:
                try:
                    new_entries = [
                        os.path.abspath(entry.path)
                        for entry in os.scandir(target_dir)
                        if entry.name not in before_entries and not entry.name.endswith(".aria2")
                    ]
                    if new_entries:
                        recorded_path = max(new_entries, key=os.path.getmtime)
                except OSError:
                    pass
            if not recorded_path and os.path.isdir(target_dir):
                recorded_path = target_dir

            total_bytes = 0
            if recorded_path and os.path.isfile(recorded_path):
                try:
                    total_bytes = os.path.getsize(recorded_path)
                except OSError:
                    total_bytes = 0
            elif recorded_path and os.path.isdir(recorded_path):
                for root_dir, _dirs, files in os.walk(recorded_path):
                    for fname in files:
                        if fname.endswith(".aria2"):
                            continue
                        try:
                            total_bytes += os.path.getsize(os.path.join(root_dir, fname))
                        except OSError:
                            pass
            if total_bytes <= 0:
                total_bytes = self.parse_size_to_bytes(last_total_str) or self.parse_size_to_bytes(last_downloaded_str)

            self.final_size_bytes = total_bytes
            self.final_size_str = (
                self.format_file_size(total_bytes)
                if total_bytes > 0
                else (last_total_str if last_total_str != "--" else last_downloaded_str)
            )
            paused_total = float(getattr(self, "_download_paused_seconds_total", 0.0) or 0.0)
            elapsed = max(0.001, (time.time() - self.download_start_time) - paused_total)
            average_speed = (total_bytes / (1024 * 1024)) / elapsed if total_bytes > 0 else 0.0
            self._last_succeeded_operation_id = operation_id
            self.update_progress(100, "--", self.final_size_str, "00:00", force=True)
            self.app_state.update(
                {
                    "p2p_stats": f"Completed · Peak Active Seeders: {last_seeders} · Peers: {last_peers}"
                }
            )
            self.update_stats_after_download(elapsed, average_speed, self.final_size_str)
            if recorded_path:
                self.record_download_history(
                    recorded_path,
                    title=title,
                    media_type="Torrent",
                    url=source,
                )
                if hasattr(self, "offer_completed_output"):
                    self.offer_completed_output(
                        recorded_path,
                        operation_id=operation_id,
                    )
            self.log_message(f"✅ Torrent download completed: {recorded_path or target_dir}")
            return True
        except Exception as error:
            self.log_message(f"❌ Torrent download error: {error}")
            self.set_status("Torrent download error", "error")
            self.reset_progress()
            return False
        finally:
            if process is not None:
                self.unregister_download_process(operation_id, process)
            if self.is_download_operation_active(operation_id):
                self.current_process = None
                self.pause_download_btn.configure(state="disabled", text="Pause")
                self.download_btn.configure(state="normal")
                self.cancel_btn.configure(state="disabled")
                with self.state_lock:
                    self.state = "IDLE"

    def start_download(self):
        url = self.url_entry.get().strip()
        if not url: return
        if self.is_pure_playlist_url(url):
            self.open_playlist_dialog()
            return
        q_format = str(getattr(self, "queue_current_format_code", "") or "").strip() or None
        self.queue_current_format_code = ""
        output_path = self.folder_var.get()
        output_name = self.normalize_custom_output_name(self.filename_var.get())
        referer = self.referer_entry.get().strip() if self.use_referer_var.get() else ""
        try:
            request_args = self.build_ytdlp_request_args(referer)
        except ValueError as error:
            self.notify_user(str(error), "warning", "Headers")
            return
        fragment_refresh_page_url = self.get_fragment_refresh_page_url(url)
        self.set_status("Download in progress...", "download")
        self.download_btn.configure(state="disabled")
        self.pause_download_btn.configure(state="normal", text="Pause", command=self.pause_download)
        self.cancel_btn.configure(state="normal")
        operation_id = self.begin_download_operation()
        with self.state_lock:
            self.state = "DOWNLOADING"
        if is_torrent_source(url):
            threading.Thread(
                target=self.download_torrent_source,
                args=(url, output_path, operation_id, output_name),
                daemon=True,
            ).start()
            return
        if q_format == "bestaudio/best":
            threading.Thread(
                target=self.download_worker,
                args=(url, output_path, None, request_args),
                kwargs={
                    "operation_id": operation_id,
                    "fragment_refresh_page_url": fragment_refresh_page_url,
                    "output_name": output_name,
                    "extra_ytdlp_args": ["-x", "--audio-format", "mp3"],
                },
                daemon=True,
            ).start()
            return
        if not self.is_direct_media and self.is_direct_media_url(url):
            self.direct_video_url = url
            self.is_direct_media = True
        video_choice = self.video_format_var.get().strip()
        audio_choice = self.audio_format_var.get().strip()
        raw_v_match = re.match(r'^([^:]+):', video_choice)
        raw_a_match = re.match(r'^([^:]+):', audio_choice)
        raw_v_key = raw_v_match.group(1).strip() if raw_v_match else ""
        raw_a_key = raw_a_match.group(1).strip() if raw_a_match else ""
        video_match = (
            raw_v_match
            if video_choice not in (
                "Select video format", "No formats", "Scanning stream qualities...",
                "Combined direct file", "Combined stream", "Full Torrent / Magnet Content",
            )
            else None
        )
        audio_match = (
            raw_a_match
            if audio_choice not in (
                "Select audio format", "No formats", "Scanning audio tracks...",
                "Included in stream", "Included in direct file", "Not applicable (Torrent)",
            )
            else None
        )
        if video_match and video_match.group(1).strip().startswith(("direct_video_", "extract_", "hls_")):
            video_match = None
        if audio_match and audio_match.group(1).strip().startswith(("extract_", "hls_audio_", "direct_")):
            audio_match = None
        is_m3u8_url = (
            self.is_m3u8_stream_url(url)
            if hasattr(self, "is_m3u8_stream_url")
            else ('.m3u8' in url.lower())
        )
        is_mpd_url = (
            self.is_mpd_stream_url(url)
            if hasattr(self, "is_mpd_stream_url")
            else ('.mpd' in url.lower())
        )
        is_fragmented_stream = is_m3u8_url or is_mpd_url
        m3u8_variants = getattr(self, "m3u8_variant_urls", {})
        m3u8_audios = getattr(self, "m3u8_audio_urls", {})
        video_only_ids = getattr(self, "video_only_format_ids", set())
        if self.is_direct_media and self.is_direct_media_url(self.direct_video_url):
            threading.Thread(
                target=self.download_direct_media_with_ranges,
                args=(
                    self.direct_video_url, output_path, referer, url,
                    request_args, operation_id, output_name,
                ),
                daemon=True,
            ).start()
        elif is_m3u8_url and not q_format and raw_v_key in m3u8_variants and (raw_v_key in video_only_ids or m3u8_audios) and m3u8_audios:
            selected_audio_url = m3u8_audios.get(raw_a_key) or next(iter(m3u8_audios.values()))
            threading.Thread(
                target=self.download_video_and_audio_parallel,
                args=(
                    url, output_path, m3u8_variants[raw_v_key], selected_audio_url,
                    request_args, None, 0, operation_id,
                    fragment_refresh_page_url, output_name,
                ),
                daemon=True,
            ).start()
        elif is_m3u8_url and not q_format and raw_v_key in m3u8_variants:
            threading.Thread(
                target=self.download_worker,
                args=(m3u8_variants[raw_v_key], output_path, None, request_args),
                kwargs={
                    "operation_id": operation_id,
                    "fragment_refresh_page_url": fragment_refresh_page_url,
                    "output_name": output_name,
                },
                daemon=True,
            ).start()
        elif is_fragmented_stream and video_match and not q_format:
            v_code = video_match.group(1).strip()
            a_code = audio_match.group(1).strip() if audio_match else "bestaudio"
            if v_code in video_only_ids or audio_match:
                threading.Thread(
                    target=self.download_video_and_audio_parallel,
                    args=(
                        url, output_path, v_code, a_code,
                        request_args, None, 0, operation_id,
                        fragment_refresh_page_url,
                        output_name,
                    ),
                    daemon=True,
                ).start()
            else:
                threading.Thread(
                    target=self.download_worker,
                    args=(url, output_path, v_code, request_args),
                    kwargs={
                        "operation_id": operation_id,
                        "fragment_refresh_page_url": fragment_refresh_page_url,
                        "output_name": output_name,
                    },
                    daemon=True,
                ).start()
        elif is_m3u8_url and not q_format:
            threading.Thread(
                target=self.download_m3u8_with_parallel_fallback,
                args=(
                    url,
                    output_path,
                    request_args,
                    operation_id,
                    fragment_refresh_page_url,
                    output_name,
                ),
                daemon=True,
            ).start()
        else:
            threading.Thread(
                target=self.download_worker,
                args=(url, output_path, q_format, request_args),
                kwargs={
                    "operation_id": operation_id,
                    "fragment_refresh_page_url": fragment_refresh_page_url,
                    "output_name": output_name,
                },
                daemon=True,
            ).start()

    def download_selected_video_format(self):
        choice = self.video_format_var.get().strip()
        if choice in ("Select video format", "No formats", "Scanning stream qualities..."):
            self.notify_user("Please select a valid video format first.", "warning", "Download Video")
            return
        if choice in ("Combined direct file", "Combined stream", "Full Torrent / Magnet Content"):
            self.start_download()
            return
        match = re.match(r'^([^:]+):', choice)
        if not match:
            self.start_download()
            return
        format_key = match.group(1).strip()
        url = self.url_entry.get().strip()
        if not url:
            return
        if format_key.startswith("direct_video_") or is_torrent_source(url):
            self.start_download()
            return
        video_only_ids = getattr(self, "video_only_format_ids", set())
        m3u8_variants = getattr(self, "m3u8_variant_urls", {})
        m3u8_audios = getattr(self, "m3u8_audio_urls", {})
        m3u8_heights = getattr(self, "m3u8_variant_heights", {})
        parallel_m3u8_pair = None
        if format_key in m3u8_variants:
            if (format_key in video_only_ids or m3u8_audios) and m3u8_audios:
                audio_choice = self.audio_format_var.get().strip()
                aud_match = re.match(r'^([^:]+):', audio_choice)
                aud_key = aud_match.group(1).strip() if aud_match else ""
                selected_audio_url = m3u8_audios.get(aud_key) or next(iter(m3u8_audios.values()))
                parallel_m3u8_pair = (m3u8_variants[format_key], selected_audio_url)
                format_code = None
            elif format_key in video_only_ids and format_key in m3u8_heights:
                h_val = m3u8_heights[format_key]
                format_code = f"bestvideo[height={h_val}]+bestaudio/best[height={h_val}]/best"
            else:
                url = m3u8_variants[format_key]
                format_code = None
        elif format_key.startswith("hls_stream_"):
            format_code = None
        elif format_key in video_only_ids:
            audio_choice = self.audio_format_var.get().strip()
            aud_match = re.match(r'^([^:]+):', audio_choice)
            aud_id = aud_match.group(1).strip() if aud_match else ""
            if (
                aud_id
                and not aud_id.startswith(("extract_", "hls_audio_", "direct_"))
                and audio_choice not in (
                    "Select audio format", "No formats", "Scanning audio tracks...",
                    "Included in stream", "Included in direct file", "Not applicable (Torrent)",
                )
            ):
                format_code = f"{format_key}+{aud_id}/{format_key}+bestaudio/{format_key}"
            else:
                format_code = f"{format_key}+bestaudio/{format_key}"
        else:
            format_code = format_key
        output_name = self.normalize_custom_output_name(self.filename_var.get())
        referer = self.referer_entry.get().strip() if self.use_referer_var.get() else ""
        try:
            request_args = self.build_ytdlp_request_args(referer)
        except ValueError as error:
            self.notify_user(str(error), "warning", "Headers")
            return
        fragment_refresh_page_url = self.get_fragment_refresh_page_url(url)
        self.set_status("Download in progress...", "download")
        self.download_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        operation_id = self.begin_download_operation()
        with self.state_lock:
            self.state = "DOWNLOADING"
        self.pause_download_btn.configure(state="normal", text="Pause", command=self.pause_download)
        if parallel_m3u8_pair is not None:
            threading.Thread(
                target=self.download_video_and_audio_parallel,
                args=(
                    url, self.folder_var.get(), parallel_m3u8_pair[0], parallel_m3u8_pair[1],
                    request_args, None, 0, operation_id,
                    fragment_refresh_page_url, output_name,
                ),
                daemon=True,
            ).start()
            return
        threading.Thread(
            target=self.download_worker,
            args=(url, self.folder_var.get(), format_code, request_args),
            kwargs={
                "operation_id": operation_id,
                "fragment_refresh_page_url": fragment_refresh_page_url,
                "output_name": output_name,
            },
            daemon=True,
        ).start()

    def download_selected_audio_format(self):
        choice = self.audio_format_var.get().strip()
        if not choice or choice in (
            "Select audio format", "No formats", "Scanning audio tracks...",
            "Included in stream", "Included in direct file", "Not applicable (Torrent)",
        ):
            self.notify_user("Please select a valid audio format first.", "warning", "Download Audio")
            return
        match = re.match(r'^([^:]+):', choice)
        if not match:
            return
        format_key = match.group(1).strip()
        url = self.url_entry.get().strip()
        if not url:
            return
        output_name = self.normalize_custom_output_name(self.filename_var.get())
        referer = self.referer_entry.get().strip() if self.use_referer_var.get() else ""
        try:
            request_args = self.build_ytdlp_request_args(referer)
        except ValueError as error:
            self.notify_user(str(error), "warning", "Headers")
            return

        m3u8_audios = getattr(self, "m3u8_audio_urls", {})
        extra_ytdlp_args = None
        if format_key in m3u8_audios:
            target_url = m3u8_audios[format_key]
            format_code = None
            extra_ytdlp_args = ["-x"]
        elif format_key.startswith("extract_"):
            target_url = (
                self.direct_video_url
                if (getattr(self, "is_direct_media", False) and getattr(self, "direct_video_url", None))
                else url
            )
            is_single_stream_source = bool(
                getattr(self, "is_m3u8", False)
                or ".m3u8" in target_url.lower()
                or getattr(self, "is_direct_media", False)
            )
            format_code = None if is_single_stream_source else "bestaudio/best"
            if format_key == "extract_copy" or format_key.startswith("extract_stream_"):
                extra_ytdlp_args = ["-x"]
                stream_match = re.match(r'^extract_stream_(\d+)$', format_key)
                if stream_match:
                    a_idx = int(stream_match.group(1))
                    if a_idx > 0:
                        extra_ytdlp_args.extend([
                            "--postprocessor-args",
                            f"ExtractAudio:-map 0:a:{a_idx}",
                        ])
            else:
                target_codec = format_key.split("_", 1)[1].lower()
                extra_ytdlp_args = ["-x", "--audio-format", target_codec, "--audio-quality", "0"]
        else:
            target_url = url
            format_code = format_key

        fragment_refresh_page_url = self.get_fragment_refresh_page_url(target_url)
        self.set_status("Download in progress...", "download")
        self.download_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        operation_id = self.begin_download_operation()
        with self.state_lock:
            self.state = "DOWNLOADING"
        self.pause_download_btn.configure(state="normal", text="Pause", command=self.pause_download)
        kwargs = {
            "operation_id": operation_id,
            "fragment_refresh_page_url": fragment_refresh_page_url,
            "output_name": output_name,
        }
        if extra_ytdlp_args:
            kwargs["extra_ytdlp_args"] = extra_ytdlp_args
        threading.Thread(
            target=self.download_worker,
            args=(target_url, self.folder_var.get(), format_code, request_args),
            kwargs=kwargs,
            daemon=True,
        ).start()
