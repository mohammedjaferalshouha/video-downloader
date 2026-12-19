"""Fragmented stream recovery transport and completed file verification."""

from .shared import *


class RecoveryAndVerificationMixin:
    def expected_media_duration_seconds(self, url):
        normalized_url = str(url or "").strip()
        with self.state_lock:
            if normalized_url == self.manifest_duration_url:
                manifest_duration = self.manifest_duration_seconds
            else:
                manifest_duration = 0
            current_analysis_url = self.current_analysis_url
            video_info = dict(self.video_info or {})
        duration_candidates = []
        if math.isfinite(manifest_duration) and manifest_duration > 0:
            duration_candidates.append(float(manifest_duration))
        try:
            duration = float(video_info.get("duration") or 0)
        except (AttributeError, TypeError, ValueError):
            duration = 0
        if (
            normalized_url == current_analysis_url
            and math.isfinite(duration)
            and duration > 0
        ):
            duration_candidates.append(duration)
        stored_expectation = video_info.get("recovery_media_expectation")
        if (
            normalized_url == current_analysis_url
            and isinstance(stored_expectation, RecoveryMediaExpectation)
            and math.isfinite(stored_expectation.duration_seconds)
            and stored_expectation.duration_seconds > 0
        ):
            duration_candidates.append(stored_expectation.duration_seconds)
        metadata = self.get_browser_capture_metadata(normalized_url)
        metadata_duration = float(
            self.parse_iso_duration(str(metadata.get("duration", "") or ""))
        )
        if metadata_duration > 0:
            duration_candidates.append(metadata_duration)
        return max(duration_candidates, default=0)

    def expected_recovery_media_expectation(self, url):
        """Return source stream facts only for the currently analyzed URL."""
        normalized_url = str(url or "").strip()
        with self.state_lock:
            current_analysis_url = self.current_analysis_url
            video_info = dict(self.video_info or {})
        if normalized_url != current_analysis_url:
            return None

        duration = self.expected_media_duration_seconds(normalized_url)
        stored_expectation = video_info.get("recovery_media_expectation")
        if isinstance(stored_expectation, RecoveryMediaExpectation):
            duration = max(duration, stored_expectation.duration_seconds)
            if duration != stored_expectation.duration_seconds:
                return RecoveryMediaExpectation(
                    duration,
                    stored_expectation.video_frame_rate,
                    stored_expectation.requires_audio,
                    stored_expectation.audio_codec,
                    stored_expectation.audio_sample_rate,
                    stored_expectation.audio_samples_per_packet,
                )
            return stored_expectation
        return extract_recovery_media_expectation(video_info, duration)

    @staticmethod
    def merge_manifest_media_facts(
        media_info,
        url,
        manifest_duration_url,
        manifest_duration_seconds,
        detected_duration,
        fallback_duration,
        candidate_expectation,
    ):
        """Merge late manifest facts without lowering any trusted duration."""
        merged_info = dict(media_info or {})
        existing_expectation = merged_info.get(
            "recovery_media_expectation"
        )
        duration_candidates = [
            merged_info.get("duration"),
            detected_duration,
            fallback_duration,
        ]
        if str(manifest_duration_url or "").strip() == str(url or "").strip():
            duration_candidates.append(manifest_duration_seconds)
        for expectation in (existing_expectation, candidate_expectation):
            if isinstance(expectation, RecoveryMediaExpectation):
                duration_candidates.append(expectation.duration_seconds)

        safe_durations = []
        for duration in duration_candidates:
            try:
                duration = float(duration)
            except (TypeError, ValueError):
                continue
            if math.isfinite(duration) and duration > 0:
                safe_durations.append(duration)
        safe_duration = max(safe_durations, default=0)
        if safe_duration:
            merged_info["duration"] = safe_duration

        merged_expectation = choose_richer_recovery_expectation(
            existing_expectation,
            candidate_expectation,
        )
        if (
            isinstance(merged_expectation, RecoveryMediaExpectation)
            and safe_duration
            and safe_duration != merged_expectation.duration_seconds
        ):
            merged_expectation = RecoveryMediaExpectation(
                safe_duration,
                merged_expectation.video_frame_rate,
                merged_expectation.requires_audio,
                merged_expectation.audio_codec,
                merged_expectation.audio_sample_rate,
                merged_expectation.audio_samples_per_packet,
            )
        if merged_expectation is not None:
            merged_info["recovery_media_expectation"] = (
                merged_expectation
            )
        return merged_info, safe_duration

    def refresh_recovery_media_state(
        self,
        recovery_state,
        request_args=None,
        operation_id=None,
    ):
        """Refresh positive URL-bound source facts before recovery starts."""
        context_url = recovery_state["context_url"]
        cached_expectation = recovery_state.get("media_expectation")
        fresh_expectation = self.expected_recovery_media_expectation(
            context_url
        )
        source_probe_requested = request_args is not None
        probed_expectation = None
        if source_probe_requested:
            known_expectations = [
                expectation
                for expectation in (cached_expectation, fresh_expectation)
                if isinstance(expectation, RecoveryMediaExpectation)
            ]
            known_audio_required = (
                recovery_state.get("requires_audio_evidence") is True
                or any(
                    expectation.requires_audio
                    for expectation in known_expectations
                )
            )
            confirmed_video_only = (
                not known_audio_required
                and any(
                    not expectation.requires_audio
                    for expectation in known_expectations
                )
            )
            source_probe_observation = {}
            probed_expectation = self.probe_recovery_source_expectation(
                context_url,
                request_args,
                operation_id,
                recovery_state.get("duration_seconds", 0),
                confirmed_video_only=confirmed_video_only,
                probe_observation=source_probe_observation,
            )
            recovery_state["source_probe_rate_limited"] = bool(
                source_probe_observation.get("rate_limited")
            )
            recovery_state["source_probe_retry_after_seconds"] = int(
                source_probe_observation.get("retry_after_seconds", 0) or 0
            )
            if not RecoveryAndVerificationMixin.recovery_state_is_bound_to_url(
                recovery_state,
                context_url,
            ):
                probed_expectation = None
        if source_probe_requested:
            if (
                not isinstance(probed_expectation, RecoveryMediaExpectation)
                or (
                    known_audio_required
                    and not probed_expectation.requires_audio
                )
            ):
                media_expectation = None
            else:
                media_expectation = probed_expectation
                if probed_expectation.requires_audio:
                    recovery_state["requires_audio_evidence"] = True
        else:
            media_expectation = choose_richer_recovery_expectation(
                cached_expectation,
                fresh_expectation,
            )
        fresh_duration = self.expected_media_duration_seconds(context_url)
        duration_candidates = [
            recovery_state.get("duration_seconds", 0),
            fresh_duration,
        ]
        for expectation in (
            cached_expectation,
            fresh_expectation,
            probed_expectation,
        ):
            if isinstance(expectation, RecoveryMediaExpectation):
                duration_candidates.append(expectation.duration_seconds)
        safe_durations = []
        for duration in duration_candidates:
            try:
                duration = float(duration)
            except (TypeError, ValueError):
                continue
            if math.isfinite(duration) and duration > 0:
                safe_durations.append(duration)
        safe_duration = max(safe_durations, default=0)
        recovery_state["duration_seconds"] = safe_duration

        if (
            not isinstance(media_expectation, RecoveryMediaExpectation)
            or not safe_duration
        ):
            media_expectation = None
        elif safe_duration != media_expectation.duration_seconds:
            media_expectation = RecoveryMediaExpectation(
                safe_duration,
                media_expectation.video_frame_rate,
                media_expectation.requires_audio,
                media_expectation.audio_codec,
                media_expectation.audio_sample_rate,
                media_expectation.audio_samples_per_packet,
            )
        recovery_state["media_expectation"] = media_expectation
        return safe_duration, media_expectation

    @staticmethod
    def bind_recovery_state_to_refreshed_url(recovery_state, refreshed_url):
        """Invalidate source facts when a retry switches to a different URL."""
        normalized_url = str(refreshed_url or "").strip()
        if normalized_url and normalized_url != recovery_state.get("context_url"):
            previous_expectation = recovery_state.get("media_expectation")
            if (
                recovery_state.get("requires_audio_evidence") is True
                or (
                    isinstance(
                        previous_expectation,
                        RecoveryMediaExpectation,
                    )
                    and previous_expectation.requires_audio
                )
            ):
                recovery_state["requires_audio_evidence"] = True
            else:
                recovery_state.pop("requires_audio_evidence", None)
            recovery_state["context_url"] = normalized_url
            recovery_state["duration_seconds"] = 0
            recovery_state["media_expectation"] = None
        return recovery_state

    @staticmethod
    def recovery_state_is_bound_to_url(recovery_state, url):
        return (
            str(recovery_state.get("context_url") or "").strip()
            == str(url or "").strip()
        )

    @staticmethod
    def _process_has_exited(process):
        if process is None:
            return True
        try:
            return process.poll() is not None
        except (AttributeError, OSError, ValueError):
            return getattr(process, "returncode", None) is not None

    def _quarantine_recovery_artifact_locked(
        self,
        artifact_identity,
        recovery_path,
    ):
        entry = self._recovery_artifact_quarantine.get(artifact_identity)
        if entry is not None:
            return entry
        if len(self._recovery_artifact_quarantine) >= 128:
            oldest_identity = next(iter(self._recovery_artifact_quarantine))
            self._recovery_artifact_quarantine.pop(oldest_identity, None)
            self._recovery_cleanup_disabled = True
        entry = {
            "path": recovery_path,
            "warned": False,
        }
        self._recovery_artifact_quarantine[artifact_identity] = entry
        return entry

    def _release_recovery_artifact_reservation(
        self,
        artifact_identity,
        reservation,
    ):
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

    def _deferred_recovery_artifact_cleanup(
        self,
        artifact_identity,
        template_stem,
        recovery_path,
    ):
        deadline = time.time() + 300
        cleanup_failures = []
        while time.time() < deadline:
            with self.recovery_artifact_lock:
                if (
                    self._recovery_cleanup_disabled
                    or artifact_identity in self._recovery_artifact_quarantine
                ):
                    self._recovery_artifact_watchers.pop(
                        artifact_identity,
                        None,
                    )
                    return
                tracked_processes = self._recovery_artifact_processes.get(
                    artifact_identity,
                    set(),
                )
                active_processes = {
                    process
                    for process in tracked_processes
                    if not self._process_has_exited(process)
                }
                if active_processes:
                    self._recovery_artifact_processes[artifact_identity] = (
                        active_processes
                    )
                else:
                    self._recovery_artifact_processes.pop(
                        artifact_identity,
                        None,
                    )
                    cleanup_failures = self.cleanup_fragment_attempt(
                        f"{template_stem}.recovery.%(ext)s",
                        extra_candidates=(recovery_path,),
                    )
                    self._recovery_artifact_watchers.pop(
                        artifact_identity,
                        None,
                    )
                    break
            threading.Event().wait(0.05)
        else:
            with self.recovery_artifact_lock:
                self._quarantine_recovery_artifact_locked(
                    artifact_identity,
                    recovery_path,
                )
                self._recovery_artifact_processes.pop(
                    artifact_identity,
                    None,
                )
                self._recovery_artifact_watchers.pop(
                    artifact_identity,
                    None,
                )
        if cleanup_failures:
            self.log_message(
                "⚠️ Some temporary recovery files could not be removed: "
                + ", ".join(
                    os.path.basename(path) for path in cleanup_failures
                )
            )

    def _cleanup_recovery_artifact_when_safe(
        self,
        template_stem,
        recovery_path,
        process_to_check=None,
        successful=False,
        termination_confirmed=None,
        emit_warning=True,
    ):
        template_stem = os.path.abspath(template_stem)
        recovery_path = os.path.abspath(recovery_path)
        artifact_identity = os.path.normcase(os.path.realpath(recovery_path))
        watcher_to_start = None
        quarantine_warning = False
        with self.recovery_artifact_lock:
            if self._recovery_cleanup_disabled:
                self._recovery_artifact_processes.pop(artifact_identity, None)
                self._recovery_artifact_watchers.pop(artifact_identity, None)
                cleanup_failures = []
                cleanup_disabled = True
            else:
                cleanup_disabled = False
            quarantine_entry = self._recovery_artifact_quarantine.get(
                artifact_identity
            )
            if (
                not cleanup_disabled
                and termination_confirmed is False
                and quarantine_entry is None
            ):
                quarantine_entry = self._quarantine_recovery_artifact_locked(
                    artifact_identity,
                    recovery_path,
                )
                if self._recovery_cleanup_disabled:
                    cleanup_disabled = True
            if cleanup_disabled:
                cleanup_failures = []
            elif quarantine_entry is not None:
                self._recovery_artifact_processes.pop(artifact_identity, None)
                self._recovery_artifact_watchers.pop(artifact_identity, None)
                if emit_warning and not quarantine_entry["warned"]:
                    quarantine_entry["warned"] = True
                    quarantine_warning = True
                cleanup_failures = []
            else:
                tracked_processes = self._recovery_artifact_processes.setdefault(
                    artifact_identity,
                    set(),
                )
                if process_to_check is not None and not self._process_has_exited(
                    process_to_check
                ):
                    tracked_processes.add(process_to_check)
                active_processes = {
                    process
                    for process in tracked_processes
                    if not self._process_has_exited(process)
                }
                if active_processes:
                    self._recovery_artifact_processes[artifact_identity] = (
                        active_processes
                    )
                    existing_watcher = self._recovery_artifact_watchers.get(
                        artifact_identity
                    )
                    if existing_watcher is None:
                        watcher_to_start = threading.Thread(
                            target=self._deferred_recovery_artifact_cleanup,
                            args=(artifact_identity, template_stem, recovery_path),
                            daemon=True,
                        )
                        self._recovery_artifact_watchers[artifact_identity] = (
                            watcher_to_start
                        )
                    cleanup_failures = []
                else:
                    self._recovery_artifact_processes.pop(artifact_identity, None)
                    cleanup_failures = self.cleanup_fragment_attempt(
                        f"{template_stem}.recovery.%(ext)s",
                        extra_candidates=(recovery_path,),
                    )
        if watcher_to_start is not None:
            watcher_to_start.start()
        if quarantine_warning:
            self.log_message(
                "⚠️ Some temporary recovery files could not be removed safely "
                "because process-tree termination could not be confirmed: "
                + os.path.basename(recovery_path)
            )
        if cleanup_failures and emit_warning:
            warning_prefix = (
                "⚠️ Download completed, but some temporary fragment files could not be removed: "
                if successful
                else "⚠️ Some temporary recovery files could not be removed: "
            )
            self.log_message(
                warning_prefix + ", ".join(
                    os.path.basename(path) for path in cleanup_failures
                )
            )
        return cleanup_failures

    def _run_recovery_validation_command(
        self,
        command,
        timeout_seconds,
        operation_id=None,
        protected_artifact_path="",
    ):
        if operation_id is None:
            return subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds,
                **get_platform_flags(),
            )

        artifact_identity = (
            os.path.normcase(os.path.realpath(protected_artifact_path))
            if protected_artifact_path
            else ""
        )
        reservation = object()
        if artifact_identity:
            with self.recovery_artifact_lock:
                self._recovery_artifact_processes.setdefault(
                    artifact_identity,
                    set(),
                ).add(reservation)
        try:
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                **get_recovery_process_flags(),
            )
        except Exception:
            if artifact_identity:
                with self.recovery_artifact_lock:
                    tracked = self._recovery_artifact_processes.get(
                        artifact_identity,
                        set(),
                    )
                    tracked.discard(reservation)
                    if not tracked:
                        self._recovery_artifact_processes.pop(
                            artifact_identity,
                            None,
                        )
            raise
        if artifact_identity:
            with self.recovery_artifact_lock:
                tracked = self._recovery_artifact_processes.setdefault(
                    artifact_identity,
                    set(),
                )
                tracked.discard(reservation)
                tracked.add(process)
        mark_owned_recovery_process_group(process)

        def release_artifact_process(termination_confirmed=None):
            if not artifact_identity:
                return
            with self.recovery_artifact_lock:
                tracked = self._recovery_artifact_processes.get(
                    artifact_identity,
                    set(),
                )
                tracked.discard(process)
                if termination_confirmed is False:
                    self._quarantine_recovery_artifact_locked(
                        artifact_identity,
                        os.path.abspath(protected_artifact_path),
                    )
                    self._recovery_artifact_processes.pop(
                        artifact_identity,
                        None,
                    )
                    self._recovery_artifact_watchers.pop(
                        artifact_identity,
                        None,
                    )
                    return
                if not self._process_has_exited(process):
                    tracked.add(process)
                if tracked:
                    self._recovery_artifact_processes[artifact_identity] = tracked
                else:
                    self._recovery_artifact_processes.pop(
                        artifact_identity,
                        None,
                    )

        if not self.register_download_process(operation_id, process):
            termination_confirmed = self.terminate_process_safely(process)
            release_artifact_process(termination_confirmed)
            return None
        termination_confirmed = None
        try:
            deadline = time.monotonic() + timeout_seconds
            while True:
                if not self.is_download_operation_active(operation_id):
                    termination_confirmed = self.terminate_process_safely(process)
                    return None
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    termination_confirmed = self.terminate_process_safely(process)
                    return None
                try:
                    stdout, stderr = process.communicate(
                        timeout=min(0.25, remaining)
                    )
                    break
                except subprocess.TimeoutExpired:
                    continue
                except (OSError, subprocess.SubprocessError):
                    termination_confirmed = self.terminate_process_safely(process)
                    return None
        finally:
            self.unregister_download_process(operation_id, process)
            release_artifact_process(termination_confirmed)
        return subprocess.CompletedProcess(
            command,
            process.returncode,
            stdout,
            stderr,
        )

    def probe_recovery_source_expectation(
        self,
        url,
        request_args,
        operation_id,
        fallback_duration_seconds=0,
        *,
        confirmed_video_only=False,
        probe_observation=None,
    ):
        """Probe the exact recovery URL and observe its audio packet geometry."""
        headers = self.get_headers_from_ytdlp_args(request_args)
        referer = next(
            (
                value
                for name, value in headers.items()
                if name.strip().lower() == "referer"
            ),
            "",
        )
        probe_executable = self.find_executable("ffprobe") or "ffprobe"
        command = [
            probe_executable,
            "-v", "error",
            "-rw_timeout", "60000000",
            *build_ffmpeg_reconnect_args(),
            *self.get_ffmpeg_stream_request_args(
                referer,
                allow_unusual_hls_segments=True,
                request_headers=headers,
                include_browser_capture_headers=False,
            ),
            "-read_intervals", "%+1",
            "-print_format", "json",
            "-show_entries",
            (
                "format=duration:"
                "stream=index,codec_type,codec_name,profile,duration,"
                "avg_frame_rate,r_frame_rate,sample_rate,width,height,channels:"
                "packet=stream_index,duration_time"
            ),
            "-show_packets",
            "-show_streams",
            "-show_format",
            url,
        ]
        timeout_seconds = RECOVERY_SOURCE_PROBE_TIMEOUT_SECONDS
        try:
            result = self._run_recovery_validation_command(
                command,
                timeout_seconds,
                operation_id,
            )
            output_tracker = RecoveryOutputTracker()
            for line in str(
                getattr(result, "stderr", "") if result is not None else ""
            ).splitlines():
                output_tracker.observe(line)
            if isinstance(probe_observation, dict):
                probe_observation["rate_limited"] = (
                    output_tracker.rate_limited
                )
                probe_observation["retry_after_seconds"] = (
                    output_tracker.retry_after_seconds
                )
            if (
                result is None
                or result.returncode != 0
                or (result.stderr or "").strip()
            ):
                return None
            probe_data = json.loads(result.stdout or "{}")
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            return None
        streams = probe_data.get("streams")
        packets = probe_data.get("packets")
        format_data = probe_data.get("format")
        full_duration = extract_media_duration_seconds(
            {"format": format_data},
        )
        if (
            not isinstance(streams, list)
            or not isinstance(packets, list)
            or not full_duration
        ):
            return None
        has_audio = any(
            isinstance(stream, dict)
            and stream.get("codec_type") == "audio"
            for stream in streams
        )
        if has_audio:
            probe_data["has_audio"] = True
        elif confirmed_video_only:
            probe_data["has_audio"] = False
        else:
            probe_data.pop("has_audio", None)
        return extract_recovery_media_expectation(
            probe_data,
            full_duration,
        )

    def validate_recovery_output(
        self,
        path,
        media_expectation,
        missing_fragment_seen=True,
        operation_id=None,
    ):
        if not path or not os.path.isfile(path) or os.path.getsize(path) <= 0:
            return False, "recovery file is missing or empty"
        expected_duration = (
            media_expectation.duration_seconds
            if isinstance(media_expectation, RecoveryMediaExpectation)
            else 0
        )
        validation_timeout_seconds = min(
            6 * 60 * 60,
            max(10 * 60, expected_duration * 2),
        )

        probe_executable = self.find_executable("ffprobe") or "ffprobe"
        probe_command = [
            probe_executable,
            "-v", "error",
            "-print_format", "json",
            "-count_packets",
            "-show_entries",
            (
                "format=duration:"
                "stream=index,codec_type,codec_name,profile,duration,"
                "nb_read_packets,avg_frame_rate,r_frame_rate,sample_rate"
            ),
            "-show_streams",
            "-show_format",
            path,
        ]
        try:
            probe_result = self._run_recovery_validation_command(
                probe_command,
                validation_timeout_seconds,
                operation_id,
                path,
            )
            if probe_result is None or probe_result.returncode != 0:
                return False, "ffprobe could not validate the recovery file"
            data = json.loads(probe_result.stdout or "{}")
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            return False, "ffprobe could not validate the recovery file"

        accepted, reason = validate_recovery_probe_data(
            data,
            media_expectation,
        )
        if not accepted:
            return False, reason

        scan_executable = self.find_executable("ffmpeg") or "ffmpeg"
        scan_command = [
            scan_executable,
            "-v", "info",
            "-xerror",
            "-max_error_rate", "0",
            "-nostdin",
            "-err_detect", "explode",
            "-i", path,
            "-map", "0:v:0",
        ]
        if media_expectation.requires_audio:
            scan_command.extend([
                "-map", "0:a:0",
                "-af",
                (
                    "astats=metadata=0:reset=0:"
                    "measure_perchannel=none:"
                    "measure_overall=Number_of_samples"
                ),
            ])
        scan_command.extend([
            "-nostats",
            "-progress", "pipe:1",
            "-f", "null",
            "-",
        ])
        try:
            scan_result = self._run_recovery_validation_command(
                scan_command,
                validation_timeout_seconds,
                operation_id,
                path,
            )
        except (OSError, subprocess.SubprocessError):
            return False, "ffmpeg could not read the recovery file through its end"
        if (
            scan_result is None
            or scan_result.returncode != 0
        ):
            return False, "ffmpeg could not read the recovery file through its end"
        return validate_recovery_decode_output(
            scan_result.stdout,
            scan_result.stderr,
            media_expectation,
        )

    def validate_native_fragmented_output(
        self,
        path: str,
        media_expectation: RecoveryMediaExpectation | None,
        operation_id: int | None = None,
    ) -> tuple[bool, str]:
        """Validate a native fragmented result before it can be committed."""
        if isinstance(media_expectation, RecoveryMediaExpectation):
            return self.validate_recovery_output(
                path,
                media_expectation,
                missing_fragment_seen=False,
                operation_id=operation_id,
            )
        if not path or not os.path.isfile(path):
            return False, "native fragmented output is missing"
        try:
            file_size_bytes = os.path.getsize(path)
        except OSError:
            return False, "native fragmented output size could not be read"

        validation_timeout_seconds = 6 * 60 * 60
        probe_executable = self.find_executable("ffprobe") or "ffprobe"
        probe_command = [
            probe_executable,
            "-v", "error",
            "-print_format", "json",
            "-show_entries",
            "format=duration,size:stream=index,codec_type,codec_name,duration",
            "-show_streams",
            "-show_format",
            path,
        ]
        try:
            probe_result = self._run_recovery_validation_command(
                probe_command,
                validation_timeout_seconds,
                operation_id,
                path,
            )
            if probe_result is None or probe_result.returncode != 0:
                return False, "ffprobe could not validate the native output"
            probe_data = json.loads(probe_result.stdout or "{}")
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            return False, "ffprobe could not validate the native output"

        accepted, reason = validate_native_media_probe_data(
            probe_data,
            file_size_bytes,
        )
        if not accepted:
            return False, reason

        scan_executable = self.find_executable("ffmpeg") or "ffmpeg"
        scan_command = [
            scan_executable,
            "-v", "error",
            "-xerror",
            "-max_error_rate", "0",
            "-nostdin",
            "-err_detect", "explode",
            "-i", path,
            "-map", "0:v:0",
            "-map", "0:a:0?",
            "-f", "null",
            "-",
        ]
        try:
            scan_result = self._run_recovery_validation_command(
                scan_command,
                validation_timeout_seconds,
                operation_id,
                path,
            )
        except (OSError, subprocess.SubprocessError):
            return False, "ffmpeg could not read the native output through its end"
        if scan_result is None or scan_result.returncode != 0:
            return False, "ffmpeg could not read the native output through its end"
        return True, "native fragmented output is structurally valid"

    def validate_completed_file(
        self,
        path: str,
        operation_id: int | None = None,
        full_read: bool = True,
    ) -> tuple[bool, str]:
        """Validate a completed audio or video file; full decoding is opt-in."""
        if not path or not os.path.isfile(path):
            return False, "completed media file is missing"
        try:
            file_size_bytes = os.path.getsize(path)
        except OSError:
            return False, "completed media file size could not be read"

        probe_executable = self.find_executable("ffprobe") or "ffprobe"
        probe_command = [
            probe_executable,
            "-v", "error",
            "-print_format", "json",
            "-show_entries",
            "format=duration,size:stream=index,codec_type,codec_name,duration",
            "-show_streams",
            "-show_format",
            path,
        ]
        try:
            probe_result = self._run_recovery_validation_command(
                probe_command,
                10 * 60,
                operation_id,
                path,
            )
            if probe_result is None or probe_result.returncode != 0:
                return False, "ffprobe could not inspect the completed file"
            probe_data = json.loads(probe_result.stdout or "{}")
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            return False, "ffprobe could not inspect the completed file"

        accepted, reason = validate_completed_media_probe_data(
            probe_data,
            file_size_bytes,
        )
        if not accepted or not full_read:
            return accepted, reason

        expected_duration = extract_media_duration_seconds(probe_data)
        validation_timeout_seconds = min(
            6 * 60 * 60,
            max(10 * 60, expected_duration * 2),
        )
        scan_executable = self.find_executable("ffmpeg") or "ffmpeg"
        scan_command = [
            scan_executable,
            "-v", "error",
            "-xerror",
            "-max_error_rate", "0",
            "-nostdin",
            "-err_detect", "explode",
            "-i", path,
            "-map", "0:v:0?",
            "-map", "0:a:0?",
            "-f", "null",
            "-",
        ]
        try:
            scan_result = self._run_recovery_validation_command(
                scan_command,
                validation_timeout_seconds,
                operation_id,
                path,
            )
        except (OSError, subprocess.SubprocessError):
            return False, "ffmpeg could not read the completed file through its end"
        if scan_result is None or scan_result.returncode != 0:
            return False, "ffmpeg could not read the completed file through its end"
        return True, "completed file passed full-read verification"

    def run_fragmented_recovery_transport(
        self,
        url,
        output_template,
        request_args,
        operation_id,
        expected_duration_seconds,
        cleanup_on_success=True,
        media_expectation=None,
        recovery_observation=None,
    ):
        template_stem = os.path.abspath(
            output_template.split(".%(ext)s", 1)[0]
        )
        recovery_path = f"{template_stem}.recovery.mp4.part"
        artifact_identity = os.path.normcase(os.path.realpath(recovery_path))
        if isinstance(media_expectation, RecoveryMediaExpectation):
            expected_duration_seconds = media_expectation.duration_seconds
        try:
            expected_duration_seconds = float(expected_duration_seconds or 0)
        except (TypeError, ValueError):
            expected_duration_seconds = 0
        if not math.isfinite(expected_duration_seconds) or expected_duration_seconds < 0:
            expected_duration_seconds = 0
        if expected_duration_seconds <= 0:
            self.log_message(
                "⚠️ Sequential recovery was not started because the finite "
                "source duration is unknown; partial files were preserved."
            )
            return ""
        if not isinstance(media_expectation, RecoveryMediaExpectation):
            self.log_message(
                "⚠️ Sequential recovery was not started because the source "
                "video, frame-rate, or audio layout could not be verified; "
                "partial files were preserved."
            )
            return ""

        headers = self.get_headers_from_ytdlp_args(request_args)
        referer = next(
            (
                value
                for name, value in headers.items()
                if name.strip().lower() == "referer"
            ),
            "",
        )
        executable = self.find_executable("ffmpeg") or "ffmpeg"
        command = [
            executable,
            "-y",
            "-loglevel", "warning",
            "-rw_timeout", "60000000",
            *build_ffmpeg_reconnect_args(),
            *self.get_ffmpeg_stream_request_args(
                referer,
                allow_unusual_hls_segments=True,
                request_headers=headers,
                include_browser_capture_headers=False,
            ),
            "-i", url,
            *build_recovery_stream_selection_args(),
            "-c", "copy",
            "-f", "mp4",
            recovery_path,
        ]
        artifact_reservation = object()
        reservation_state = {
            "released": False,
            "transferred": False,
            "cleanup_complete": False,
            "process": None,
        }
        with self.recovery_artifact_lock:
            self._recovery_artifact_processes.setdefault(
                artifact_identity,
                set(),
            ).add(artifact_reservation)
        try:
            return self._run_reserved_fragmented_recovery_transport(
                command,
                output_template,
                template_stem,
                recovery_path,
                artifact_identity,
                artifact_reservation,
                reservation_state,
                operation_id,
                expected_duration_seconds,
                cleanup_on_success,
                media_expectation,
                recovery_observation,
            )
        finally:
            if not reservation_state["transferred"]:
                if not reservation_state["cleanup_complete"]:
                    process = reservation_state["process"]
                    termination_confirmed = None
                    if process is not None and not self._process_has_exited(process):
                        termination_confirmed = self.terminate_process_safely(
                            process
                        )
                    if process is not None:
                        try:
                            self.unregister_download_process(operation_id, process)
                        except Exception as error:
                            TECHNICAL_LOGGER.warning(
                                "Could not unregister failed recovery process: %s",
                                error,
                            )
                    self._release_recovery_artifact_reservation(
                        artifact_identity,
                        artifact_reservation,
                    )
                    reservation_state["released"] = True
                    self._cleanup_recovery_artifact_when_safe(
                        template_stem,
                        recovery_path,
                        process,
                        termination_confirmed=termination_confirmed,
                    )
                    reservation_state["cleanup_complete"] = True
                elif not reservation_state["released"]:
                    self._release_recovery_artifact_reservation(
                        artifact_identity,
                        artifact_reservation,
                    )
                    reservation_state["released"] = True

    def _run_reserved_fragmented_recovery_transport(
        self,
        command,
        output_template,
        template_stem,
        recovery_path,
        artifact_identity,
        artifact_reservation,
        reservation_state,
        operation_id,
        expected_duration_seconds,
        cleanup_on_success,
        media_expectation=None,
        recovery_observation=None,
    ):
        def release_artifact_reservation():
            if reservation_state["released"]:
                return
            self._release_recovery_artifact_reservation(
                artifact_identity,
                artifact_reservation,
            )
            reservation_state["released"] = True

        def cleanup_recovery_artifact(
            process_to_check=None,
            successful=False,
            termination_confirmed=None,
        ):
            release_artifact_reservation()
            failures = self._cleanup_recovery_artifact_when_safe(
                template_stem,
                recovery_path,
                process_to_check,
                successful,
                termination_confirmed,
            )
            reservation_state["cleanup_complete"] = True
            return failures

        try:
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                **get_recovery_process_flags(),
            )
        except OSError as error:
            self.log_message(f"⚠️ Sequential recovery could not start: {error}.")
            cleanup_recovery_artifact()
            return ""
        except Exception:
            release_artifact_reservation()
            raise
        reservation_state["process"] = process
        with self.recovery_artifact_lock:
            self._recovery_artifact_processes.setdefault(
                artifact_identity,
                set(),
            ).add(process)
        mark_owned_recovery_process_group(process)
        if not self.register_download_process(operation_id, process):
            termination_confirmed = self.terminate_process_safely(process)
            cleanup_recovery_artifact(
                process,
                termination_confirmed=termination_confirmed,
            )
            return ""
        # A finite VOD normally completes near its media duration. Allow three
        # times that duration plus reconnect overhead, with enough room for the
        # bounded HTTP retry budget and a hard six-hour cap.
        timeout_seconds = recovery_process_timeout_seconds(
            expected_duration_seconds
        )
        deadline = time.monotonic() + timeout_seconds
        reader_done = threading.Event()
        fatal_recovery_output = threading.Event()
        reader_failed = threading.Event()
        output_tracker = RecoveryOutputTracker()

        def drain_recovery_output():
            logging_enabled = True
            try:
                for output_line in process.stdout:
                    output_line = output_line.strip()
                    if output_line:
                        try:
                            output_event = output_tracker.observe(output_line)
                        except Exception:
                            reader_failed.set()
                            continue
                        if output_event.fatal_kind:
                            fatal_recovery_output.set()
                        if logging_enabled:
                            try:
                                self.log_download_output(
                                    "",
                                    output_line,
                                    False,
                                )
                            except Exception:
                                logging_enabled = False
            except Exception:
                reader_failed.set()
            finally:
                reader_done.set()

        reader_thread = threading.Thread(
            target=drain_recovery_output,
            daemon=True,
        )
        try:
            reader_thread.start()
        except Exception:
            termination_confirmed = self.terminate_process_safely(process)
            self.unregister_download_process(operation_id, process)
            cleanup_recovery_artifact(
                process,
                termination_confirmed=termination_confirmed,
            )
            raise
        recovery_failed = False
        fatal_message_logged = False
        reader_incomplete = False
        termination_confirmed = None
        try:
            while True:
                if not self.is_download_operation_active(operation_id):
                    termination_confirmed = self.terminate_process_safely(process)
                    recovery_failed = True
                    break
                if fatal_recovery_output.is_set():
                    self.log_message(
                        "⚠️ Sequential recovery skipped required media data or "
                        "reported a demuxing failure; the incomplete output was rejected."
                    )
                    fatal_message_logged = True
                    termination_confirmed = self.terminate_process_safely(process)
                    recovery_failed = True
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self.log_message(
                        "⚠️ Sequential recovery timed out before the finite media completed."
                    )
                    termination_confirmed = self.terminate_process_safely(process)
                    recovery_failed = True
                    break
                try:
                    process.wait(timeout=min(0.25, remaining))
                    break
                except subprocess.TimeoutExpired:
                    continue
                except (OSError, subprocess.SubprocessError) as error:
                    self.log_message(f"⚠️ Sequential recovery failed: {error}.")
                    termination_confirmed = self.terminate_process_safely(process)
                    recovery_failed = True
                    break
        finally:
            reader_completed_naturally = finish_recovery_output_reader(
                reader_done,
                reader_thread,
                process.stdout,
            )
            reader_incomplete = (
                not reader_completed_naturally or reader_failed.is_set()
            )
            self.unregister_download_process(operation_id, process)
        if fatal_recovery_output.is_set() and not fatal_message_logged:
            self.log_message(
                "⚠️ Sequential recovery skipped required media data or "
                "reported a demuxing failure; the incomplete output was rejected."
            )
        if reader_incomplete:
            self.log_message(
                "⚠️ Sequential recovery output could not be read through its end; "
                "the result was rejected."
            )
        recovery_failed = (
            recovery_failed
            or fatal_recovery_output.is_set()
            or reader_incomplete
        )
        if isinstance(recovery_observation, dict):
            recovery_observation["rate_limited"] = output_tracker.rate_limited
            recovery_observation["retry_after_seconds"] = (
                output_tracker.retry_after_seconds
            )
        if output_tracker.rate_limited and (
            recovery_failed or process.returncode != 0
        ):
            retry_after_text = (
                f" after a Retry-After delay of "
                f"{output_tracker.retry_after_seconds}s"
                if output_tracker.retry_after_seconds
                else ""
            )
            self.log_message(
                "⚠️ Sequential recovery remained rate limited"
                f"{retry_after_text}; partial files were preserved."
            )
        if (
            recovery_failed
            or process.returncode != 0
            or not self.is_download_operation_active(operation_id)
        ):
            cleanup_recovery_artifact(
                process,
                termination_confirmed=termination_confirmed,
            )
            return ""
        try:
            accepted, reason = self.validate_recovery_output(
                recovery_path,
                media_expectation,
                True,
                operation_id=operation_id,
            )
        except Exception:
            cleanup_recovery_artifact()
            raise
        if not accepted:
            if output_tracker.rate_limited:
                self.log_message(
                    "⚠️ Sequential recovery encountered HTTP rate limiting "
                    "and the resulting file failed completeness validation."
                )
            self.log_message(f"⚠️ Sequential recovery was rejected: {reason}.")
            cleanup_recovery_artifact()
            return ""
        if not self.is_download_operation_active(operation_id):
            cleanup_recovery_artifact()
            return ""

        while True:
            if not self.is_download_operation_active(operation_id):
                cleanup_recovery_artifact()
                return ""
            try:
                final_path = self.next_available_path(f"{template_stem}.mp4")
            except Exception:
                cleanup_recovery_artifact()
                raise
            if not self.is_download_operation_active(operation_id):
                cleanup_recovery_artifact()
                return ""
            try:
                os.link(recovery_path, final_path)
            except FileExistsError:
                continue
            except OSError as error:
                self.log_message(f"⚠️ Sequential recovery could not be promoted: {error}.")
                cleanup_recovery_artifact()
                return ""
            except Exception:
                cleanup_recovery_artifact()
                raise
            if not self.is_download_operation_active(operation_id):
                promoted_path = RecoveryPromotion(final_path, recovery_path)
                promotion_failures = self.remove_owned_recovery_promotion(
                    promoted_path,
                    recovery_path,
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
                cleanup_recovery_artifact()
                return ""
            break
        if cleanup_on_success:
            cleanup_recovery_artifact(successful=True)
        elif not reservation_state["released"]:
            reservation_state["transferred"] = True
        return RecoveryPromotion(
            final_path,
            recovery_path,
            artifact_identity,
            (
                artifact_reservation
                if reservation_state["transferred"]
                else None
            ),
        )


    def _schedule_file_verification_ui(self, callback):
        try:
            if threading.current_thread() is threading.main_thread():
                callback()
            else:
                self.window.after(0, callback)
        except Exception as error:
            TECHNICAL_LOGGER.debug(
                "Could not schedule file verification UI update: %s",
                error,
            )

    def _hide_file_verification_button_ui(self):
        if not hasattr(self, "verify_file_frame"):
            return
        self.verify_file_frame.pack_forget()
        self.verify_file_btn.configure(
            text="Verify File",
            state="normal",
            fg_color=UI_BUTTON,
            hover_color=UI_BUTTON_HOVER,
        )

    def offer_completed_output(self, path, operation_id=None, is_multi_file=False):
        if not path:
            return False
        if (
            operation_id is not None
            and hasattr(self, "is_download_operation_active")
            and not self.is_download_operation_active(operation_id)
        ):
            return False
        final_path = os.path.abspath(str(path).strip())
        if not os.path.exists(final_path):
            return False
        is_dir = bool(is_multi_file or os.path.isdir(final_path))
        if not is_dir:
            try:
                if os.path.getsize(final_path) <= 0:
                    return False
            except OSError:
                return False
        with self.file_verification_lock:
            self.completed_output_path = final_path
            self.completed_output_is_dir = is_dir
        if hasattr(self, "app_state") and self.app_state is not None:
            self.app_state.update({
                "completed_output_path": final_path,
                "open_location_visible": True,
                "open_file_visible": (not is_dir) and os.path.isfile(final_path),
            })
        return True

    def clear_file_verification_offer(self):
        with self.file_verification_lock:
            self.completed_output_path = ""
            self.completed_output_is_dir = False
        if hasattr(self, "app_state") and self.app_state is not None:
            self.app_state.update({
                "completed_output_path": "",
                "open_location_visible": False,
                "open_file_visible": False,
            })
        with self.file_verification_lock:
            self.file_verification_path = ""
            self.file_verification_offer_operation_id = None
        self._schedule_file_verification_ui(
            self._hide_file_verification_button_ui
        )

    def block_file_verification(self, operation_id):
        hide_current_offer = False
        with self.file_verification_lock:
            self.file_verification_blocked_operation_ids.add(operation_id)
            if self.file_verification_offer_operation_id == operation_id:
                self.file_verification_path = ""
                self.file_verification_offer_operation_id = None
                hide_current_offer = True
        if hide_current_offer:
            self._schedule_file_verification_ui(
                self._hide_file_verification_button_ui
            )

    def offer_file_verification(self, path, operation_id):
        if (
            not path
            or not self.is_download_operation_active(operation_id)
            or not os.path.isfile(path)
        ):
            return False
        try:
            if os.path.getsize(path) <= 0:
                return False
        except OSError:
            return False

        self.record_download_history(path)

        final_path = os.path.abspath(path)
        self.offer_completed_output(final_path, operation_id=operation_id)
        with self.file_verification_lock:
            if operation_id in self.file_verification_blocked_operation_ids:
                return False
            self.file_verification_path = final_path
            self.file_verification_offer_operation_id = operation_id

        def show_button():
            self.verify_file_btn.configure(
                text="Verify File",
                state="normal",
                fg_color=UI_BUTTON,
                hover_color=UI_BUTTON_HOVER,
            )
            self.verify_file_frame.pack(
                fill="x",
                pady=(0, 15),
                before=self.buttons_frame,
            )

        self._schedule_file_verification_ui(show_button)
        return True

    def start_file_verification(self):
        with self.file_verification_lock:
            path = self.file_verification_path
        if not path or not os.path.isfile(path):
            self.clear_file_verification_offer()
            self.log_message("⚠️ The completed file is no longer available for verification.")
            return

        operation_id = self.begin_download_operation(
            clear_verification_offer=False,
        )
        with self.state_lock:
            self.state = "VERIFYING"
        self.verify_file_btn.configure(
            text="Verifying...",
            state="disabled",
            fg_color=UI_BUTTON,
        )
        self.download_btn.configure(state="disabled")
        self.download_video_btn.configure(state="disabled")
        self.download_audio_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.log_message("ℹ️ Verifying the completed file through a full read...")

        threading.Thread(
            target=self._file_verification_worker,
            args=(path, operation_id),
            daemon=True,
        ).start()

    def _file_verification_worker(self, path, operation_id):
        accepted = False
        reason = "verification was cancelled"
        try:
            accepted, reason = self.validate_completed_file(
                path,
                operation_id=operation_id,
                full_read=True,
            )
        except Exception as error:
            TECHNICAL_LOGGER.exception("Manual file verification failed")
            reason = str(error) or "file verification failed"

        operation_active = self.is_download_operation_active(operation_id)
        if operation_active:
            if accepted:
                self.log_message("✅ File verification completed successfully.")
            else:
                self.log_message(f"❌ File verification failed: {reason}.")

        def finish_ui():
            with self.download_operation_lock:
                cancelled_without_replacement = self.cancel_event.is_set()
                still_current = operation_id == self.download_operation_id
            if not still_current and not cancelled_without_replacement:
                return
            self.download_btn.configure(state="normal")
            self.download_video_btn.configure(state="normal")
            self.download_audio_btn.configure(state="normal")
            self.cancel_btn.configure(state="disabled")
            with self.state_lock:
                self.state = "IDLE"
            if not operation_active:
                return
            if accepted:
                self.verify_file_btn.configure(
                    text="Verified",
                    state="disabled",
                    fg_color=UI_BUTTON,
                )
            else:
                self.verify_file_btn.configure(
                    text="Verify File",
                    state="normal",
                    fg_color=UI_BUTTON,
                    hover_color=UI_BUTTON_HOVER,
                )

        self._schedule_file_verification_ui(finish_ui)
