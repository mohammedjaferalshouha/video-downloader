"""Request arguments, GUI state & actions, browser capture context, queue, and history."""

from .shared import *


class BridgeAndQueueMixin:
    # -------------------- دوال أخرى --------------------
    def toggle_referer_entry(self):
        if self.use_referer_var.get():
            self.referer_entry.pack(side="left", fill="x", expand=True, padx=(0, 10), pady=5)
            self.referer_entry.configure(state="normal")
        else:
            self.referer_entry.pack_forget()
            self.referer_entry.configure(state="disabled")
            self.referer_var.set("")

    def toggle_advanced_auth_frame(self):
        """إظهار الخيارات النادرة عند الحاجة من دون ازدحام الواجهة الرئيسية."""
        self.advanced_auth_visible = not self.advanced_auth_visible
        if self.advanced_auth_visible:
            self.advanced_auth_frame.pack(
                fill="x",
                pady=(0, 10),
                before=self.subs_frame,
            )
            self.advanced_auth_button.configure(text="Advanced request options ▾")
        else:
            self.advanced_auth_frame.pack_forget()
            self.advanced_auth_button.configure(text="Advanced request options ▸")

    def toggle_cookie_file_entry(self):
        state = "normal" if self.use_cookie_file_var.get() else "disabled"
        self.cookie_file_entry.configure(state=state)
        self.cookie_file_button.configure(state=state)


    def build_ytdlp_request_args(self, referer=""):
        """إعداد خيارات الوصول الاختيارية لعملية yt-dlp الحالية."""
        headers = {}

        def set_header(name, value):
            if name and value:
                headers[name.strip().lower()] = (name.strip(), value.strip())

        if referer:
            set_header("Referer", referer)

        # تستعمل هذه الرؤوس فقط بعد اختيار رابط من إضافة المتصفح.
        # تبقى في الذاكرة ولا تُنسخ إلى حقل الرؤوس أو سجل التنزيل.
        if self.url_entry.get().strip() == self.browser_capture_url:
            for name, value in self.browser_capture_headers.items():
                if name.lower() != "referer" and value:
                    set_header(name, value)

        args = []

        if self.use_cookie_file_var.get():
            cookie_file = self.cookie_file_var.get().strip()
            if not cookie_file or not os.path.isfile(cookie_file):
                raise ValueError("Select a valid cookie file first")
            args.extend(["--cookies", cookie_file])
        elif self.use_browser_cookies_var.get():
            browser = self.browser_cookies_var.get().strip().lower()
            if browser:
                args.extend(["--cookies-from-browser", browser])

        raw_headers = self.custom_headers_entry.get().strip()
        if raw_headers:
            for header in raw_headers.split("|"):
                name, separator, value = header.strip().partition(":")
                if not separator or not name.strip() or not value.strip():
                    raise ValueError(
                        "Extra headers must use the format: Name: Value | Name: Value"
                    )
                # الإدخال اليدوي يتقدم على السياق الملتقط عند تطابق اسم الرأس.
                set_header(name, value)

        for name, value in headers.values():
            name_lower = name.lower()
            if name_lower == "user-agent":
                args.extend(["--user-agent", value])
            elif name_lower == "referer":
                args.extend(["--referer", value])
            else:
                args.extend(["--add-header", f"{name}:{value}"])
        return args

    def start_browser_media_bridge(self):
        return start_browser_media_bridge(self)

    def get_gui_state_payload(self):
        """Return a JSON-safe snapshot assembled from AppState and engine data."""
        try:
            self._ensure_direct_download_store()
            if hasattr(self, "flush_log_queue"):
                self.flush_log_queue()
            snapshot = self.app_state.snapshot()
            with self.download_history_lock:
                history_items = list(reversed(self.download_history))
            with self.dependency_progress_lock:
                progress_state = dict(self.dependency_progress)
            with self.dependency_prompt_lock:
                dependency_prompt = dict(self.dependency_prompt) if self.dependency_prompt else None
            progress_age = (
                max(0.0, time.monotonic() - float(progress_state.get("last_activity", 0.0) or 0.0))
                if progress_state.get("active") else 0.0
            )
            preview_process_alive = bool(
                self.preview_process is not None and self.preview_process.poll() is None
            )
            web_preview_active = bool(
                getattr(self, "web_preview_active", False)
                and getattr(self, "web_preview_video_url", "")
            )
            preview_active = bool(self.preview_active) or web_preview_active
            if not web_preview_active and self.preview_process is not None and not preview_process_alive:
                preview_active = False
            preview_attached = bool(
                not web_preview_active
                and getattr(self, "preview_window_attached", False)
                and preview_process_alive
            )
            preview_starting = bool(
                not web_preview_active and preview_process_alive and not preview_active
            )
            preview_hwnd = (
                0
                if web_preview_active
                else (int(getattr(self, "ffplay_hwnd", 0) or 0) if (preview_process_alive or preview_active) else 0)
            )
            queue_items = self._build_gui_queue_items()
            total_queue_count = self._compute_total_active_queue_count()
            dynamic_state = {
                "ok": True,
                "preview_active": preview_active,
                "preview_attached": preview_attached,
                "preview_starting": preview_starting,
                "preview_hwnd": preview_hwnd,
                "preview_paused": bool(self.preview_paused),
                "web_preview": {
                    "active": web_preview_active,
                    "kind": str(getattr(self, "web_preview_kind", "") or "") if web_preview_active else "",
                    "video_url": str(getattr(self, "web_preview_video_url", "") or "") if web_preview_active else "",
                    "audio_url": str(getattr(self, "web_preview_audio_url", "") or "") if web_preview_active else "",
                    "paused": bool(self.preview_paused) if web_preview_active else False,
                    "muted": bool(getattr(self, "web_preview_muted", False)) if web_preview_active else False,
                    "generation": int(getattr(self, "web_preview_generation", 0) or 0),
                },
                "dependency_prompt": dependency_prompt,
                "dependency_progress": {
                    "active": bool(progress_state.get("active")),
                    "title": str(progress_state.get("title", "")),
                    "message": str(progress_state.get("message", "")),
                    "percentage": progress_state.get("percentage"),
                    "stalled": bool(progress_state.get("active")) and progress_age >= 20,
                    "stale_seconds": int(progress_age),
                },
                "merge_state": dict(self.gui_merge_state) if self.gui_merge_state else None,
                "queue_count": total_queue_count,
                "focus_seq": int(getattr(self, "_gui_focus_seq", 0) or 0),
                "direct_connections": list(getattr(self, "_active_direct_connections", None) or []),
                "active_view": self.gui_active_view,
                "download_paused": bool(self.download_paused),
                "pause_enabled": self.state in {"DOWNLOADING", "PAUSED"},
                "queue_items": queue_items if self.gui_active_view == "queue" else None,
                "history_items": history_items if self.gui_active_view == "history" else None,
                "playlist": {
                    "status": self.gui_playlist.get("status", "idle"),
                    "title": self.gui_playlist.get("title", ""),
                    "entries": self.gui_playlist.get("entries", []),
                    "error": self.gui_playlist.get("error", ""),
                } if self.gui_active_view == "playlist" else None,
                "language_options": self.language_values or ["Choose subtitle type"],
                "selected_language": str(snapshot.get("selected_language", "") or ""),
                "thumbnail": str(snapshot.get("thumbnail", "") or ""),
            }
            self.app_state.update(dynamic_state)
            result = self.app_state.snapshot()
            state_lock = getattr(self, "state_lock", None)
            if state_lock is not None:
                with state_lock:
                    current_state = getattr(self, "state", "IDLE")
            else:
                current_state = getattr(self, "state", "IDLE")
            if current_state == "IDLE":
                self._apply_mirrored_direct_job_to_snapshot(result)
            return result
        except Exception as error:
            TECHNICAL_LOGGER.exception("Could not create GUI state snapshot")
            return {"ok": False, "error": str(error)}

    def handle_gui_action(self, payload):
        action = payload.get("action")
        data = payload.get("data", {})
        if isinstance(data, dict):
            if "host_hwnd" in data and data["host_hwnd"]:
                try:
                    self._gui_host_hwnd = int(data["host_hwnd"])
                except Exception:
                    pass
            if "rect" in data and isinstance(data["rect"], dict):
                self._gui_preview_rect = data["rect"]

        if action == "sync_preview_rect":
            rect = data.get("rect")
            if rect and isinstance(rect, dict):
                self._gui_preview_rect = rect
                if getattr(self, "ffplay_hwnd", None):
                    try:
                        user32, _ = self.get_preview_user32()
                        if hasattr(self, "_compute_webview_preview_screen_rect"):
                            parent_hwnd = getattr(self, "_gui_host_hwnd", None) or user32.FindWindowW(None, "Video Downloader - v2.0")
                            rx, ry, rw, rh = self._compute_webview_preview_screen_rect(user32, parent_hwnd, rect)
                        elif rect.get("hidden") or int(rect.get("width", 180)) <= 0 or int(rect.get("height", 112)) <= 0:
                            rx, ry, rw, rh = -10000, -10000, 10, 10
                        else:
                            rx = int(rect.get("x", 0))
                            ry = int(rect.get("y", 0))
                            rw = max(10, int(rect.get("width", 180)))
                            rh = max(10, int(rect.get("height", 112)))
                        user32.MoveWindow(self.ffplay_hwnd, rx, ry, rw, rh, True)
                    except Exception:
                        pass
            return {
                "ok": True,
                "preview_hwnd": int(getattr(self, "ffplay_hwnd", 0) or 0),
            }

        if action == "dependency_response":
            return self.resolve_dependency_prompt(data)

        if action in {"save_log", "save_technical_log"}:
            filepath = str(data.get("path", "")).strip() if isinstance(data, dict) else ""
            method = self.save_technical_log if action == "save_technical_log" else self.save_download_log
            self.window.after(0, lambda: method(filepath))
            return {"ok": bool(filepath)}

        if action == "shutdown":
            # Dependency confirmation waits occupy the runtime scheduler, so shutdown must
            # run on this HTTP worker to release that wait and stop the bridge.
            self.on_closing()
            return {"ok": True}

        if action == "set_fields":
            self.app_state.set_fields(data)
            def _apply():
                url_changed = False
                if "url" in data and hasattr(self, "url_entry"):
                    if self.url_entry.get() != data["url"]:
                        self.url_entry.delete(0, "end")
                        self.url_entry.insert(0, data["url"])
                        url_changed = True
                if "use_referer" in data and hasattr(self, "use_referer_var"):
                    self.use_referer_var.set(data["use_referer"])
                    self.toggle_referer_entry()
                if "referer" in data and hasattr(self, "referer_var"):
                    self.referer_var.set(data["referer"])
                if "folder" in data and hasattr(self, "folder_var"):
                    folder_val = str(data.get("folder", "") or "").strip()
                    self.folder_var.set(folder_val)
                    if folder_val and self.config.get("last_download_folder") != folder_val:
                        self.config["last_download_folder"] = folder_val
                        if hasattr(self, "save_config"):
                            self.save_config()
                if "filename" in data and hasattr(self, "filename_var"):
                    self.filename_var.set(data["filename"])
                if "max_download_limit" in data and hasattr(self, "max_download_limit_var"):
                    val = str(data.get("max_download_limit", "") or "").strip()
                    self.max_download_limit_var.set(val)
                    self.config["max_download_limit"] = val
                if "max_upload_limit" in data and hasattr(self, "max_upload_limit_var"):
                    val = str(data.get("max_upload_limit", "") or "").strip()
                    self.max_upload_limit_var.set(val)
                    self.config["max_upload_limit"] = val
                if "use_browser_cookies" in data and hasattr(self, "use_browser_cookies_var"):
                    self.use_browser_cookies_var.set(data["use_browser_cookies"])
                if "browser_cookies" in data and hasattr(self, "browser_cookies_var"):
                    self.browser_cookies_var.set(data["browser_cookies"])
                if "use_cookie_file" in data and hasattr(self, "use_cookie_file_var"):
                    self.use_cookie_file_var.set(data["use_cookie_file"])
                    self.toggle_cookie_file_entry()
                if "cookie_file" in data and hasattr(self, "cookie_file_var"):
                    self.cookie_file_var.set(data["cookie_file"])
                if "custom_headers" in data and hasattr(self, "custom_headers_entry"):
                    if self.custom_headers_entry.get() != data["custom_headers"]:
                        self.custom_headers_entry.delete(0, "end")
                        self.custom_headers_entry.insert(0, data["custom_headers"])
                subs_source_changed = False
                if "normal_subs" in data and hasattr(self, "use_normal_subs_var"):
                    new_normal = bool(data["normal_subs"])
                    if bool(self.use_normal_subs_var.get()) != new_normal:
                        subs_source_changed = True
                    self.use_normal_subs_var.set(new_normal)
                if "auto_subs" in data and hasattr(self, "use_auto_subs_var"):
                    new_auto = bool(data["auto_subs"])
                    if bool(self.use_auto_subs_var.get()) != new_auto:
                        subs_source_changed = True
                    self.use_auto_subs_var.set(new_auto)
                if "embed_subs" in data and hasattr(self, "embed_subs_var"):
                    self.embed_subs_var.set(bool(data["embed_subs"]))
                if "selected_language" in data:
                    self.selected_language = data["selected_language"]
                    if hasattr(self, "sub_lang_var"):
                        self.sub_lang_var.set(data["selected_language"])
                if "selected_video_format" in data and data["selected_video_format"] and hasattr(self, "video_format_var"):
                    self.video_format_var.set(str(data["selected_video_format"]))
                if "selected_audio_format" in data and data["selected_audio_format"] and hasattr(self, "audio_format_var"):
                    self.audio_format_var.set(str(data["selected_audio_format"]))
                if subs_source_changed:
                    self.on_subtitle_source_change()
                if url_changed and callable(getattr(self, "on_url_change", None)):
                    self.on_url_change()
            _apply()
            return {"ok": True}

        if action == "queue":
            self.window.after(0, lambda: setattr(self, "gui_active_view", "queue"))
            return {"ok": True}
        if action == "history":
            self.window.after(0, lambda: setattr(self, "gui_active_view", "history"))
            return {"ok": True}
        if action == "home":
            self.window.after(0, lambda: setattr(self, "gui_active_view", "downloader"))
            return {"ok": True}
        if action == "remove_queue_item":
            item_id = str(data.get("id", ""))
            self.window.after(0, lambda: self.remove_browser_queue_item(item_id))
            return {"ok": True}
        if action == "queue_clear":
            self.window.after(0, self.clear_browser_download_queue)
            return {"ok": True}
        if action == "history_remove":
            item_id = str(data.get("id", ""))
            self.window.after(0, lambda: self.remove_history_item(item_id))
            return {"ok": True}
        if action in {"history_open_file", "history_open_folder"}:
            item_id = str(data.get("id", ""))
            self.window.after(0, lambda: self.open_history_item(item_id, action == "history_open_folder"))
            return {"ok": True}
        if action in {"open_output_location", "open_output_file"}:
            target_path = str(data.get("path", "")).strip() if isinstance(data, dict) else ""
            open_folder = (action == "open_output_location")
            self.window.after(0, lambda: self.open_completed_output(target_path, open_folder=open_folder))
            return {"ok": True}
        if action == "playlist_enqueue":
            self.window.after(0, lambda: self.enqueue_gui_playlist(data))
            return {"ok": True}
        if action == "download_subtitle_direct":
            subtitle_url = str(data.get("url", "")).strip()
            subtitle_referer = str(data.get("referer", "")).strip()
            subtitle_headers = data.get("headers") if isinstance(data.get("headers"), dict) else None
            self.window.after(
                0,
                lambda: self.download_subtitle_direct(
                    subtitle_url,
                    referer=subtitle_referer,
                    headers=subtitle_headers,
                ),
            )
            return {"ok": True}
        if action == "merge_submit":
            self.window.after(0, lambda: self.start_gui_merge(data))
            return {"ok": True}
        if action == "merge_close":
            self.window.after(0, self.close_gui_merge)
            return {"ok": True}
        action_map = {
            "analyze": self.analyze_video_info,
            "download": self.start_download,
            "verify_file": self.start_file_verification,
            "playlist": self.open_playlist_dialog,
            "download_subtitle": self.open_subtitle_dialog,
            "merge_av": self.open_merge_dialog,
            "merge_all": self.open_merge_all_dialog,
            "pause_download": self.pause_download,
            "resume_download": self.resume_download,
            "queue_start": self.start_browser_download_queue,
            "queue_pause": self.pause_browser_download_queue,
            "cancel": self.cancel_task,
            "clear_all": self.clear_all,
            "update": self.check_for_updates,
            "toggle_live_preview": self.toggle_live_preview,
            "preview_pause": self.toggle_preview_pause,
            "preview_mute": self.toggle_preview_mute,
            "close_preview": self.close_preview,
            "preview_fallback_native": lambda: self.fallback_to_native_preview(
                str((data or {}).get("reason") or "unsupported format")
            ),
        }
        if action in action_map:
            self.window.after(0, action_map[action])
            return {"ok": True}

        if action == "download_video_format":
            fmt = data.get("format", "")
            def _dl_v():
                if fmt and hasattr(self, "video_format_var"):
                    self.video_format_var.set(fmt)
                self.download_selected_video_format()
            self.window.after(0, _dl_v)
            return {"ok": True}

        if action == "download_audio_format":
            fmt = data.get("format", "")
            def _dl_a():
                if fmt and hasattr(self, "audio_format_var"):
                    self.audio_format_var.set(fmt)
                self.download_selected_audio_format()
            self.window.after(0, _dl_a)
            return {"ok": True}

        if action == "direct_download":
            return self.handle_direct_download_request(data if isinstance(data, dict) else payload)
        if action in {"direct_pause", "direct_resume", "direct_cancel"}:
            job_id = str(data.get("job_id", "")).strip() if isinstance(data, dict) else ""
            cmd = action.split("_", 1)[1]
            return self.control_direct_download_job(job_id, cmd)
        if action == "direct_remove":
            job_id = str(data.get("job_id", "")).strip() if isinstance(data, dict) else ""
            return self.remove_direct_download_job(job_id)
        if action in {"direct_open_file", "direct_open_folder"}:
            job_id = str(data.get("job_id", "")).strip() if isinstance(data, dict) else ""
            path = str(data.get("path", "")).strip() if isinstance(data, dict) else ""
            cmd = "open_folder" if action == "direct_open_folder" else "open_file"
            return self.handle_direct_download_request({
                "sub_action": "control",
                "command": cmd,
                "job_id": job_id,
                "path": path,
            })

        return {"ok": False, "error": f"Unknown action {action}"}


    def inspect_browser_media_context(self, media_context):
        """Inspect a direct media or variant URL using the streams ffprobe can read."""
        if not media_context or media_context.capture_kind != "media":
            return {"ok": False}

        probe_executable = self.find_executable("ffprobe") or "ffprobe"
        request_headers = dict(media_context.headers or {})
        if media_context.referer and not any(
            name.lower() == "referer" for name in request_headers
        ):
            request_headers["Referer"] = media_context.referer

        parsed_path = urlparse(media_context.url).path.lower()
        media_ct = str(getattr(media_context, "content_type", "") or "").lower()
        is_m3u8_url = (
            "mpegurl" in media_ct
            or (
                self.is_m3u8_stream_url(media_context.url)
                if hasattr(self, "is_m3u8_stream_url")
                else parsed_path.endswith(".m3u8")
            )
        )
        is_mpd_url = (
            "dash+xml" in media_ct
            or (
                self.is_mpd_stream_url(media_context.url)
                if hasattr(self, "is_mpd_stream_url")
                else parsed_path.endswith(".mpd")
            )
        )
        if is_m3u8_url or is_mpd_url:
            try:
                resp = requests.get(
                    media_context.url,
                    headers=request_headers,
                    timeout=5,
                )
                if resp.status_code == 200 and resp.text:
                    manifest_text = resp.text
                    if is_m3u8_url or "#EXTM3U" in manifest_text:
                        if re.search(
                            r"(?mi)^#EXT-X-(?:STREAM-INF|I-FRAME-STREAM-INF):",
                            manifest_text,
                        ):
                            heights = [
                                int(match.group(2))
                                for match in re.finditer(
                                    r"RESOLUTION\s*=\s*(\d+)x(\d+)",
                                    manifest_text,
                                    re.IGNORECASE,
                                )
                                if int(match.group(2)) >= 100
                            ]
                            if not heights:
                                heights = [
                                    int(match.group(1))
                                    for match in re.finditer(
                                        r"\b(2160|1440|1080|720|480|360|240)p\b",
                                        manifest_text,
                                        re.IGNORECASE,
                                    )
                                ]
                            quality = f"{max(heights)}p" if heights else ""
                            return {
                                "ok": True,
                                "type": "📋 Master Playlist",
                                "quality": quality,
                            }
                    if is_mpd_url or "<MPD" in manifest_text:
                        if re.search(r"<(?:[\w.-]+:)?MPD[\s>]", manifest_text, re.IGNORECASE):
                            has_video_mpd = bool(
                                re.search(
                                    r'(?:mimeType\s*=\s*"[^"]*video|contentType\s*=\s*"video"|width\s*=\s*"\d+"|height\s*=\s*"\d+")',
                                    manifest_text,
                                    re.IGNORECASE,
                                )
                            )
                            has_audio_mpd = bool(
                                re.search(
                                    r'(?:mimeType\s*=\s*"[^"]*audio|contentType\s*=\s*"audio"|AudioChannelConfiguration|audioSamplingRate)',
                                    manifest_text,
                                    re.IGNORECASE,
                                )
                            )
                            heights = [
                                int(match.group(1))
                                for match in re.finditer(
                                    r'\bheight\s*=\s*"(\d+)"',
                                    manifest_text,
                                    re.IGNORECASE,
                                )
                                if int(match.group(1)) >= 100
                            ]
                            quality = f"{max(heights)}p" if heights else ""
                            if has_video_mpd and has_audio_mpd:
                                mpd_type = "🎬 Video + Audio"
                            elif has_video_mpd:
                                mpd_type = "🎥 Video Only"
                            elif has_audio_mpd:
                                mpd_type = "🎵 Audio Only"
                            else:
                                mpd_type = "🎬 Video + Audio"
                            return {
                                "ok": True,
                                "type": mpd_type,
                                "quality": quality,
                            }
            except Exception:
                pass

        command = [
            probe_executable,
            "-v", "error",
            "-rw_timeout", "10000000",
            "-probesize", "4000000",
            "-analyzeduration", "3000000",
            "-read_intervals", "%+1",
            *self.get_ffmpeg_stream_request_args(
                media_context.referer,
                allow_unusual_hls_segments=bool(is_m3u8_url or is_mpd_url),
                request_headers=request_headers,
                include_browser_capture_headers=False,
            ),
            "-print_format", "json",
            "-show_entries", "stream=codec_type,width,height",
            "-show_streams",
            media_context.url,
        ]
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=12,
                check=False,
                **get_platform_flags(),
            )
            if result.returncode != 0 or not result.stdout:
                return {"ok": False}
            probe_data = json.loads(result.stdout)
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, ValueError):
            return {"ok": False}

        streams = probe_data.get("streams", [])
        if not isinstance(streams, list):
            return {"ok": False}
        has_video = any(
            isinstance(stream, dict) and stream.get("codec_type") == "video"
            for stream in streams
        )
        has_audio = any(
            isinstance(stream, dict) and stream.get("codec_type") == "audio"
            for stream in streams
        )
        if has_video and has_audio:
            media_type = "🎬 Video + Audio"
        elif has_video:
            media_type = "🎥 Video Only"
        elif has_audio:
            media_type = "🎵 Audio Only"
        else:
            return {"ok": False}

        heights = [
            int(stream.get("height"))
            for stream in streams
            if isinstance(stream, dict)
            and stream.get("codec_type") == "video"
            and str(stream.get("height", "")).isdigit()
            and int(stream.get("height")) >= 100
        ]
        quality = f"{max(heights)}p" if heights else ""
        return {"ok": True, "type": media_type, "quality": quality}

    def apply_browser_media_capture(self, payload, from_queue=False):
        """وضع الرابط وسياق طلبه في الواجهة عند ضغط المستخدم زر الإرسال في الإضافة."""
        if not from_queue:
            self._request_gui_focus()
        self.clear_mirrored_direct_job()
        media_url = payload.get("url", "").strip()
        if media_url and media_url != self.url_entry.get().strip():
            interrupted_analysis = False
            with self.state_lock:
                self.analysis_id += 1
                if self.state == "ANALYZING":
                    self.state = "IDLE"
                    interrupted_analysis = True
                self.current_analysis_url = ""
                self.video_info = None
                self.manifest_duration_url = ""
                self.manifest_duration_seconds = 0.0
            self.cancel_analysis_processes()
            self.close_preview(clear_snapshot=True)
            if interrupted_analysis:
                if hasattr(self, "analyze_btn"):
                    self.analyze_btn.configure(state="normal")
                if hasattr(self, "download_btn"):
                    self.download_btn.configure(state="normal")
        referer = payload.get("referer", "").strip()
        capture_kind = payload.get("kind", "media")
        if capture_kind not in {"media", "page", "subtitle", "playlist"}:
            capture_kind = "media"
        received_headers = payload.get("headers", {})
        if not isinstance(received_headers, dict):
            received_headers = {}

        # لا نمرر رؤوس النقل أو رؤوس المتصفح غير المفيدة إلى yt-dlp.
        allowed_headers = {}
        for name, value in received_headers.items():
            if not isinstance(name, str) or not isinstance(value, str):
                continue
            normalized = name.strip().lower()
            if normalized in {"cookie", "authorization", "origin", "user-agent"} or normalized.startswith("x-"):
                allowed_headers[name.strip()] = value.strip()
            elif normalized == "referer" and not referer:
                referer = value.strip()
        # رابط الصفحة وقائمة التشغيل والروابط المغناطيسية يعالجان من دون فرض مرجع أو رؤوس خاصة.
        if capture_kind in {"page", "playlist"} or is_magnet_url(media_url):
            referer = ""
            allowed_headers = {}

        self.browser_capture_headers = allowed_headers
        self.browser_capture_url = media_url
        self.browser_capture_kind = capture_kind
        self.browser_capture_referer = referer
        raw_context = payload.get("mediaContext", {})
        self.browser_capture_context = raw_context.copy() if isinstance(raw_context, dict) else {}
        self.browser_capture_content_type = str(
            self.browser_capture_context.get("contentType", "") or payload.get("contentType", "")
        ).strip().lower()
        raw_metadata = payload.get("pageMetadata", {})
        self.browser_capture_metadata = {
            key: value.strip()
            for key, value in raw_metadata.items()
            if key in {"title", "thumbnail", "duration"} and isinstance(value, str) and value.strip()
        } if isinstance(raw_metadata, dict) else {}

        self.applying_browser_capture = True
        try:
            self.url_entry.delete(0, "end")
            self.url_entry.insert(0, media_url)
            self.use_referer_var.set(bool(referer))
            self.toggle_referer_entry()
            self.referer_var.set(referer)
            self.on_url_change()
        finally:
            self.applying_browser_capture = False

        quality = self.browser_capture_context.get("quality", "")
        media_type = self.browser_capture_context.get("mediaType", "")
        if capture_kind == "page":
            self.log_message("✅ Browser Media Extractor sent the page URL to the app.")
        elif capture_kind == "playlist":
            self.log_message("✅ Browser Media Extractor sent the playlist to the app.")
            self.window.after(100, self.open_playlist_dialog)
        elif capture_kind == "subtitle":
            self.log_message("✅ Browser Media Extractor sent the selected subtitle context to the app.")
        else:
            details = " | ".join(detail for detail in (media_type, quality) if detail)
            suffix = f" ({details})" if details else ""
            self.log_message(f"✅ Browser Media Extractor sent the selected media context to the app.{suffix}")

    def enqueue_browser_download(self, payload):
        """أضف سياق رابط واحد إلى قائمة الانتظار من دون استبدال الرابط الحالي."""
        if not isinstance(payload, dict) or not str(payload.get("url", "")).strip():
            return
        if payload.get("kind", "media") != "media":
            return
        context = payload.get("mediaContext", {})
        context = context if isinstance(context, dict) else {}
        metadata = payload.get("pageMetadata", {})
        metadata = metadata if isinstance(metadata, dict) else {}
        raw_url = str(payload.get("url", "")).strip()
        title = str(metadata.get("title", "")).strip()
        if not title and is_magnet_url(raw_url):
            title = extract_magnet_display_name(raw_url)
        media_type = str(context.get("mediaType", "")).strip()
        quality = str(context.get("quality", "")).strip()
        self.browser_download_queue.append({
            "id": secrets.token_hex(8),
            "payload": payload,
            "title": title or "Video title unavailable",
            "media_type": media_type,
            "quality": quality,
            "status": "Pending",
        })
        self._request_gui_focus()
        if self.webview_hosted:
            self.gui_active_view = "queue"
        self.update_browser_queue_view()
        self.log_message(f"📥 Added to download queue: {title or 'Video title unavailable'}")
        if not self.browser_queue_running:
            self.start_browser_download_queue()

    def load_download_history(self):
        try:
            with open(DOWNLOAD_HISTORY_PATH, "r", encoding="utf-8") as history_file:
                data = json.load(history_file)
            return [item for item in data if isinstance(item, dict) and item.get("path")][-500:]
        except (OSError, json.JSONDecodeError, TypeError):
            return []

    def save_download_history(self):
        try:
            with self.download_history_lock:
                snapshot = list(self.download_history[-500:])
            temporary_path = f"{DOWNLOAD_HISTORY_PATH}.tmp"
            with open(temporary_path, "w", encoding="utf-8") as history_file:
                json.dump(snapshot, history_file, ensure_ascii=False, indent=2)
            os.replace(temporary_path, DOWNLOAD_HISTORY_PATH)
        except OSError as error:
            TECHNICAL_LOGGER.warning("Could not save download history: %s", error)

    def record_download_history(self, path, title=None, media_type=None, url=None):
        if not path or not (os.path.isfile(path) or os.path.isdir(path)):
            return False
        try:
            absolute_path = os.path.abspath(path)
            if os.path.isdir(absolute_path):
                file_size = 0
                for root, _dirs, files in os.walk(absolute_path):
                    for fname in files:
                        try:
                            file_size += os.path.getsize(os.path.join(root, fname))
                        except OSError:
                            pass
            else:
                file_size = os.path.getsize(absolute_path)
            if file_size <= 0:
                return False
        except OSError:
            return False

        display_title = str(title or os.path.splitext(os.path.basename(absolute_path))[0]).strip()
        if not media_type:
            extension = os.path.splitext(absolute_path)[1].lower()
            media_type = "Audio" if extension in {".aac", ".flac", ".m4a", ".mp3", ".ogg", ".opus", ".wav"} else "Video"
        normalized_path = os.path.normcase(os.path.normpath(absolute_path))
        with self.download_history_lock:
            self.download_history = [
                entry for entry in self.download_history
                if os.path.normcase(os.path.normpath(str(entry.get("path", "")))) != normalized_path
            ]
            entry_data = {
                "id": secrets.token_hex(8),
                "title": display_title or os.path.basename(absolute_path),
                "path": absolute_path,
                "media_type": str(media_type or "Download"),
                "size": file_size,
                "completed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "status": "Completed",
            }
            if url:
                entry_data["url"] = str(url).strip()
            self.download_history.append(entry_data)
            self.download_history = self.download_history[-500:]
        self.save_download_history()
        return True

    def remove_history_item(self, item_id):
        with self.download_history_lock:
            before_count = len(self.download_history)
            self.download_history = [
                item for item in self.download_history if item.get("id") != item_id
            ]
            changed = len(self.download_history) != before_count
        if changed:
            self.save_download_history()

    def open_completed_output(self, path="", open_folder=True):
        target_path = str(path or "").strip()
        if not target_path:
            lock = getattr(self, "file_verification_lock", None)
            if lock is not None:
                with lock:
                    target_path = str(
                        getattr(self, "completed_output_path", "")
                        or getattr(self, "file_verification_path", "")
                        or ""
                    ).strip()
            else:
                target_path = str(
                    getattr(self, "completed_output_path", "")
                    or getattr(self, "file_verification_path", "")
                    or ""
                ).strip()
        if not target_path and hasattr(self, "_get_mirrored_direct_job"):
            mirrored = self._get_mirrored_direct_job(active_only=False)
            if mirrored and mirrored.get("status") == "completed":
                target_path = str(mirrored.get("output_path") or "").strip()
        if not target_path and open_folder and hasattr(self, "folder_var"):
            target_path = str(self.folder_var.get() or "").strip()

        if not target_path:
            self.set_status("The downloaded file is no longer available.", "warning")
            return False

        abs_path = os.path.abspath(target_path)
        try:
            if open_folder:
                if os.path.isfile(abs_path):
                    if sys.platform == "win32":
                        subprocess.Popen(["explorer", f"/select,{os.path.normpath(abs_path)}"])
                    elif sys.platform == "darwin":
                        subprocess.Popen(["open", "-R", abs_path])
                    else:
                        subprocess.Popen(["xdg-open", os.path.dirname(abs_path)])
                    return True
                folder_target = abs_path if os.path.isdir(abs_path) else os.path.dirname(abs_path)
                if folder_target and os.path.isdir(folder_target):
                    if sys.platform == "win32":
                        os.startfile(os.path.normpath(folder_target))
                    elif sys.platform == "darwin":
                        subprocess.Popen(["open", folder_target])
                    else:
                        subprocess.Popen(["xdg-open", folder_target])
                    return True
                self.set_status("The downloaded file is no longer available.", "warning")
                return False
            else:
                if not os.path.exists(abs_path):
                    self.set_status("The downloaded file is no longer available.", "warning")
                    return False
                if sys.platform == "win32":
                    os.startfile(os.path.normpath(abs_path))
                elif sys.platform == "darwin":
                    subprocess.Popen(["open", abs_path])
                else:
                    subprocess.Popen(["xdg-open", abs_path])
                return True
        except (OSError, AttributeError) as error:
            self.set_status(f"Could not open the downloaded file: {error}", "error")
            return False

    def open_history_item(self, item_id, open_folder=False):
        item = next((entry for entry in self.download_history if entry.get("id") == item_id), None)
        path = str(item.get("path", "")) if item else ""
        if not path or not os.path.exists(os.path.dirname(path) if open_folder and not os.path.exists(path) else path):
            self.set_status("The downloaded file is no longer available.", "warning")
            return
        self.open_completed_output(path, open_folder=open_folder)

    def open_browser_download_queue(self):
        self.gui_active_view = "queue"
        return True

    def close_browser_download_queue(self):
        window = self.browser_queue_window
        self.browser_queue_window = None
        self.browser_queue_items_frame = None
        if window is not None:
            try:
                window.destroy()
            except Exception:
                pass

    def update_browser_queue_view(self):
        pending_count = self._compute_total_active_queue_count()
        if hasattr(self, "browser_queue_btn") and self.browser_queue_btn is not None:
            self.browser_queue_btn.configure(text=f"Download Queue ({pending_count})")
        if hasattr(self, "app_state") and self.app_state is not None:
            self.app_state.update({"queue_count": pending_count})

    def remove_browser_queue_item(self, item_id):
        raw_id = str(item_id or "").strip()
        if raw_id.startswith("direct:"):
            self.remove_direct_download_job(raw_id.split(":", 1)[1])
            return
        if raw_id == self.browser_queue_current_id:
            return
        target = next((item for item in self.browser_download_queue if item.get("id") == raw_id), None)
        if target and target.get("direct_job_id"):
            self._ensure_direct_download_store()
            with self._direct_download_lock:
                djob = self._direct_download_jobs.get(str(target.get("direct_job_id")))
                if djob and djob.get("status") in {"completed", "cancelled", "error"}:
                    djob["dismissed_from_queue"] = True
        self.browser_download_queue = [
            item for item in self.browser_download_queue if item.get("id") != raw_id
        ]
        self.update_browser_queue_view()

    def clear_browser_download_queue(self):
        self._ensure_direct_download_store()
        with self._direct_download_lock:
            for job in self._direct_download_jobs.values():
                if job.get("status") in {"completed", "cancelled", "error"}:
                    job["dismissed_from_queue"] = True
        self.browser_download_queue = [
            item for item in self.browser_download_queue
            if item.get("id") == self.browser_queue_current_id
        ]
        if self.browser_queue_current_id is None:
            self.browser_queue_running = False
        self.update_browser_queue_view()

    def start_browser_download_queue(self):
        if not self.browser_queue_running and self.browser_queue_current_id is None:
            self._queue_batch_completed_paths = []
        self.browser_queue_running = True
        if self.browser_queue_current_id:
            current_item = next(
                (entry for entry in self.browser_download_queue if entry.get("id") == self.browser_queue_current_id),
                None,
            )
            if current_item and current_item.get("kind") == "direct" and current_item.get("direct_job_id"):
                self.control_direct_download_job(current_item["direct_job_id"], "resume")
                return
        if self.download_paused:
            self.resume_download()
        self.process_next_browser_queue_item()

    def pause_browser_download_queue(self):
        self.browser_queue_running = False
        if self.browser_queue_current_id:
            current_item = next(
                (entry for entry in self.browser_download_queue if entry.get("id") == self.browser_queue_current_id),
                None,
            )
            if current_item and current_item.get("kind") == "direct" and current_item.get("direct_job_id"):
                self.control_direct_download_job(current_item["direct_job_id"], "pause")
                return
            self.pause_download()

    def process_next_browser_queue_item(self):
        if not self.browser_queue_running or self.browser_queue_current_id is not None:
            return
        with self.state_lock:
            current_state = self.state
        if current_state != "IDLE" or self._has_active_direct_download():
            self.browser_queue_poll_id = self.window.after(750, self.process_next_browser_queue_item)
            return

        item = next((entry for entry in self.browser_download_queue if entry.get("status") == "Pending"), None)
        if item is None:
            self.browser_queue_running = False
            if hasattr(self, "_pre_queue_filename"):
                self.filename_var.set(getattr(self, "_pre_queue_filename", ""))
                delattr(self, "_pre_queue_filename")
            batch_paths = list(getattr(self, "_queue_batch_completed_paths", None) or [])
            if len(batch_paths) > 1 and hasattr(self, "offer_completed_output"):
                last_p = batch_paths[-1]
                batch_dir = last_p if os.path.isdir(last_p) else os.path.dirname(last_p)
                if not batch_dir and hasattr(self, "folder_var"):
                    batch_dir = str(self.folder_var.get() or "").strip()
                if batch_dir and os.path.isdir(batch_dir):
                    self.offer_completed_output(batch_dir, is_multi_file=True)
            self.update_browser_queue_view()
            return

        if item.get("kind") == "direct":
            self.browser_queue_current_id = item["id"]
            item["status"] = "Downloading"
            self.update_browser_queue_view()
            direct_cfg = dict(item.get("direct_payload") or {})
            direct_cfg["sub_action"] = "start"
            direct_cfg["_from_queue"] = True
            direct_cfg["_queue_item_id"] = item["id"]
            res = self.handle_direct_download_request(direct_cfg)
            if not res.get("ok") or not res.get("job_id"):
                item["status"] = "Failed to start"
                item["error"] = str(res.get("error") or "Could not start direct download")
                self.browser_queue_current_id = None
                self.update_browser_queue_view()
                self.browser_queue_poll_id = self.window.after(100, self.process_next_browser_queue_item)
                return
            item["direct_job_id"] = res["job_id"]
            self.browser_queue_operation_id = None
            self.update_browser_queue_view()
            self.browser_queue_poll_id = self.window.after(300, self.poll_browser_download_queue)
            return

        self.browser_queue_current_id = item["id"]
        item["status"] = "Downloading"
        self.update_browser_queue_view()
        payload = item["payload"]
        queue_title = str(item.get("title", "")).strip()
        if not hasattr(self, "_pre_queue_filename"):
            self._pre_queue_filename = self.filename_var.get()
        self.filename_var.set("" if queue_title == "Video title unavailable" else queue_title)
        self.queue_current_format_code = item.get("format_code", "")
        self.apply_browser_media_capture(payload, from_queue=True)

        previous_operation_id = self.download_operation_id
        with self.state_lock:
            self.state = "DOWNLOADING"
        try:
            self.start_download()
        except Exception as error:
            TECHNICAL_LOGGER.exception("Queue item failed to start: %s", error)
            if hasattr(self, "log_message"):
                self.log_message(f"❌ Failed to start queued download: {error}")
        if self.download_operation_id == previous_operation_id:
            with self.state_lock:
                self.state = "IDLE"
            item["status"] = "Failed to start"
            self.browser_queue_current_id = None
            self.update_browser_queue_view()
            self.browser_queue_poll_id = self.window.after(100, self.process_next_browser_queue_item)
            return

        self.browser_queue_operation_id = self.download_operation_id
        self.browser_queue_poll_id = self.window.after(500, self.poll_browser_download_queue)

    def poll_browser_download_queue(self):
        if self.browser_queue_current_id is None:
            return
        item = next(
            (entry for entry in self.browser_download_queue if entry.get("id") == self.browser_queue_current_id),
            None,
        )
        if item is None:
            self.browser_queue_current_id = None
            return
        if item.get("kind") == "direct":
            self._ensure_direct_download_store()
            direct_job_id = str(item.get("direct_job_id") or "")
            with self._direct_download_lock:
                djob = dict(self._direct_download_jobs.get(direct_job_id) or {}) if direct_job_id else {}
            if not djob:
                item["status"] = "Error"
                self.browser_queue_current_id = None
                self.browser_queue_operation_id = None
                self.update_browser_queue_view()
                if self.browser_queue_running:
                    self.browser_queue_poll_id = self.window.after(100, self.process_next_browser_queue_item)
                return
            dstatus = djob.get("status", "")
            if dstatus in {"starting", "downloading", "paused"}:
                item["status"] = "Paused" if dstatus == "paused" else "Downloading"
                self.update_browser_queue_view()
                self.browser_queue_poll_id = self.window.after(300, self.poll_browser_download_queue)
                return
            was_cancelled = (dstatus == "cancelled")
            item["status"] = "Finished" if dstatus == "completed" else ("Cancelled" if was_cancelled else "Error")
            item["output_path"] = djob.get("output_path", "")
            item["error"] = djob.get("error", "")
            if dstatus == "completed" and item["output_path"]:
                if not hasattr(self, "_queue_batch_completed_paths") or self._queue_batch_completed_paths is None:
                    self._queue_batch_completed_paths = []
                self._queue_batch_completed_paths.append(item["output_path"])
                if hasattr(self, "offer_completed_output"):
                    self.offer_completed_output(item["output_path"])
            self.browser_queue_current_id = None
            self.browser_queue_operation_id = None
            self.update_browser_queue_view()
            if was_cancelled:
                self.browser_queue_running = False
            if self.browser_queue_running:
                self.browser_queue_poll_id = self.window.after(100, self.process_next_browser_queue_item)
            return

        if (
            self.cancel_event.is_set()
            and self.browser_queue_operation_id is not None
            and self.download_operation_id != self.browser_queue_operation_id
        ):
            with self.state_lock:
                self.state = "IDLE"
            item["status"] = "Cancelled"
            self.browser_queue_current_id = None
            self.browser_queue_operation_id = None
            self.browser_queue_running = False
            self.update_browser_queue_view()
            return
        with self.state_lock:
            current_state = self.state
        if current_state != "IDLE":
            self.browser_queue_poll_id = self.window.after(500, self.poll_browser_download_queue)
            return

        was_cancelled = self.cancel_event.is_set()
        op_id = self.browser_queue_operation_id
        committed_id = getattr(self, "_download_committed_operation_id", None)
        last_succeeded_id = getattr(self, "_last_succeeded_operation_id", None)
        did_succeed = (op_id is not None and (committed_id == op_id or last_succeeded_id == op_id))
        item["status"] = "Cancelled" if was_cancelled else ("Finished" if did_succeed else "Error")
        if did_succeed:
            completed_path = str(
                getattr(self, "completed_output_path", "")
                or getattr(self, "file_verification_path", "")
                or ""
            ).strip()
            if completed_path:
                item["output_path"] = completed_path
                if not hasattr(self, "_queue_batch_completed_paths") or self._queue_batch_completed_paths is None:
                    self._queue_batch_completed_paths = []
                self._queue_batch_completed_paths.append(completed_path)
        if not was_cancelled and not did_succeed and not item.get("error"):
            item["error"] = "Download failed"
        self.browser_queue_current_id = None
        self.browser_queue_operation_id = None
        if hasattr(self, "_pre_queue_filename") and (was_cancelled or not self.browser_queue_running):
            self.filename_var.set(getattr(self, "_pre_queue_filename", ""))
            delattr(self, "_pre_queue_filename")
        self.update_browser_queue_view()
        if was_cancelled:
            self.browser_queue_running = False
        if self.browser_queue_running:
            self.browser_queue_poll_id = self.window.after(100, self.process_next_browser_queue_item)

    def clear_browser_capture_context(self):
        """منع استعمال مرجع أو رؤوس قديمة بعد لصق رابط مختلف يدوياً."""
        captured_referer = self.browser_capture_referer
        self.browser_capture_headers = {}
        self.browser_capture_url = ""
        self.browser_capture_metadata = {}
        self.browser_capture_kind = ""
        self.browser_capture_referer = ""
        self.browser_capture_context = {}
        self.browser_capture_content_type = ""
        if captured_referer and self.referer_var.get().strip() == captured_referer:
            self.use_referer_var.set(False)
            self.toggle_referer_entry()

    def get_browser_capture_metadata(self, url):
        """إرجاع بيانات الصفحة فقط إن كانت تخص رابط الوسيط الحالي أو أحد مساراته الفرعية."""
        clean = str(url or "").strip()
        if not clean:
            return {}
        if clean == self.browser_capture_url:
            return self.browser_capture_metadata.copy()
        if clean in getattr(self, "m3u8_variant_urls", {}).values() or clean in getattr(self, "m3u8_audio_urls", {}).values():
            return self.browser_capture_metadata.copy()
        return {}

    def get_fragment_refresh_page_url(self, media_url):
        """Freeze the page URL only when it belongs to the captured media URL."""
        if str(media_url or "").strip() != self.browser_capture_url:
            return ""
        page_url = str(
            self.browser_capture_context.get("pageUrl", "") or ""
        ).strip()
        parsed_page_url = urlparse(page_url)
        if (
            parsed_page_url.scheme.lower() not in ("http", "https")
            or not parsed_page_url.netloc
        ):
            return ""
        return page_url

    @staticmethod
    def parse_iso_duration(value):
        """تحويل مدة شائعة من بيانات الصفحة إلى ثوانٍ عندما تكون متاحة."""
        if str(value).strip().isdigit():
            return int(str(value).strip())
        match = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", value or "", re.I)
        if not match:
            return 0
        hours, minutes, seconds = (int(part or 0) for part in match.groups())
        return hours * 3600 + minutes * 60 + seconds

    def get_browser_capture_http_headers(self, referer=""):
        """استخدام سياق المتصفح عند طلب صورة مرتبطة بالفيديو."""
        headers = {}
        for name, value in self.browser_capture_headers.items():
            if value:
                headers[name] = value
        if referer:
            headers["Referer"] = referer
        return headers

    @staticmethod
    def get_headers_from_ytdlp_args(request_args):
        """تحويل الرؤوس التي تم التحقق منها لطلبات الملف المباشر."""
        headers = {}
        args = list(request_args or [])
        for index, value in enumerate(args[:-1]):
            next_value = str(args[index + 1] or "").strip()
            if value == "--referer" and next_value:
                headers["Referer"] = next_value
                continue
            if value == "--user-agent" and next_value:
                headers["User-Agent"] = next_value
                continue
            if value != "--add-header":
                continue
            name, separator, header_value = next_value.partition(":")
            if separator and name.strip() and header_value.strip():
                headers[name.strip()] = header_value.strip()
        return headers

    def get_ffmpeg_stream_request_args(
        self,
        referer="",
        allow_unusual_hls_segments=False,
        request_headers=None,
        include_browser_capture_headers=True,
    ):
        """تحويل سياق المتصفح إلى خيارات آمنة تستعملها أدوات FFmpeg للبث."""
        headers = (
            self.get_browser_capture_http_headers(referer)
            if include_browser_capture_headers
            else {}
        )
        if include_browser_capture_headers and hasattr(self, "custom_headers_entry"):
            try:
                raw_custom = self.custom_headers_entry.get().strip()
                if raw_custom:
                    for part in raw_custom.split("|"):
                        h_name, sep, h_val = part.strip().partition(":")
                        if sep and h_name.strip() and h_val.strip():
                            for existing_name in list(headers):
                                if existing_name.lower() == h_name.strip().lower():
                                    headers.pop(existing_name)
                            headers[h_name.strip()] = h_val.strip()
            except Exception:
                pass
        for name, value in dict(request_headers or {}).items():
            for existing_name in list(headers):
                if existing_name.lower() == name.lower():
                    headers.pop(existing_name)
            headers[name] = value
        user_agent = ""
        header_lines = []

        for name, value in headers.items():
            normalized = name.strip().lower()
            if normalized == "user-agent":
                user_agent = value.strip()
                continue
            # هذه الرؤوس تتحكم بها أداة الاتصال نفسها وقد تمنع الاستجابة إذا أُرسلت كما هي.
            if normalized in {"host", "content-length", "connection", "accept-encoding"}:
                continue
            if name.strip() and value.strip():
                header_lines.append(f"{name.strip()}: {value.strip()}")

        args = []
        if user_agent:
            args.extend(["-user_agent", user_agent])
        if header_lines:
            args.extend(["-headers", "\r\n".join(header_lines) + "\r\n"])
        if allow_unusual_hls_segments:
            # الخيار السابق allowed_extensions يخص ملف القائمة، بينما الخطأ
            # الفعلي يخص امتدادات المقاطع؛ لذلك يجب ضبط الاثنين التاليين فقط.
            args.extend([
                "-allowed_segment_extensions", "ALL",
                "-extension_picky", "0",
            ])
        return args

    # -------------------- Direct Browser Download Manager --------------------
    def _ensure_direct_download_store(self):
        if not hasattr(self, "_direct_download_lock") or self._direct_download_lock is None:
            self._direct_download_lock = threading.Lock()
        if not hasattr(self, "_direct_download_jobs") or self._direct_download_jobs is None:
            self._direct_download_jobs = {}
        if not hasattr(self, "_direct_download_processes") or self._direct_download_processes is None:
            self._direct_download_processes = {}
        if not hasattr(self, "_gui_focus_seq"):
            self._gui_focus_seq = 0
        if not hasattr(self, "_mirrored_direct_job_id"):
            self._mirrored_direct_job_id = ""

    def _request_gui_focus(self):
        self._ensure_direct_download_store()
        with self._direct_download_lock:
            self._gui_focus_seq = int(getattr(self, "_gui_focus_seq", 0) or 0) + 1
            seq = self._gui_focus_seq
        if hasattr(self, "app_state") and self.app_state is not None:
            self.app_state.update({"focus_seq": seq})
        return seq

    def _has_active_direct_download(self):
        self._ensure_direct_download_store()
        with self._direct_download_lock:
            return any(
                job.get("status") in {"starting", "downloading", "paused"}
                for job in self._direct_download_jobs.values()
            )

    def _compute_total_active_queue_count(self):
        self._ensure_direct_download_store()
        queue_list = getattr(self, "browser_download_queue", None) or []
        queue_count = sum(
            item.get("status") in {"Pending", "Downloading", "Paused"}
            for item in queue_list
        )
        with self._direct_download_lock:
            standalone_active = sum(
                1
                for job in self._direct_download_jobs.values()
                if not job.get("queue_item_id")
                and not job.get("dismissed_from_queue")
                and job.get("status") in {"starting", "downloading", "paused"}
            )
        return queue_count + standalone_active

    @staticmethod
    def _map_direct_job_to_queue_status(job_status):
        mapping = {
            "starting": "Downloading",
            "downloading": "Downloading",
            "paused": "Paused",
            "completed": "Finished",
            "cancelled": "Cancelled",
            "error": "Error",
        }
        return mapping.get(str(job_status or "").lower(), "Pending")

    def _build_gui_queue_items(self):
        self._ensure_direct_download_store()
        with self._direct_download_lock:
            jobs_snapshot = {
                jid: {
                    **dict(job),
                    "connections_detail": [dict(c) for c in job.get("connections_detail", [])],
                }
                for jid, job in self._direct_download_jobs.items()
            }

        items = []
        for item in getattr(self, "browser_download_queue", None) or []:
            row = {
                "id": item.get("id", ""),
                "title": item.get("title", "Video title unavailable"),
                "media_type": item.get("media_type", ""),
                "quality": item.get("quality", ""),
                "status": item.get("status", "Pending"),
                "is_direct": bool(item.get("kind") == "direct"),
                "output_path": str(item.get("output_path", "") or ""),
            }
            djob_id = str(item.get("direct_job_id") or "")
            djob = jobs_snapshot.get(djob_id) if djob_id else None
            if djob is not None:
                row["is_direct"] = True
                row["job_id"] = djob_id
                row["status"] = self._map_direct_job_to_queue_status(djob.get("status"))
                row["progress"] = round(min(1.0, max(0.0, float(djob.get("percent") or 0.0) / 100.0)), 4)
                row["speed"] = djob.get("speed_formatted", "")
                row["size"] = f"{djob.get('downloaded_formatted', '0 B')} / {djob.get('total_formatted', 'Unknown')}"
                row["eta"] = djob.get("eta_formatted", "--:--")
                row["engine"] = djob.get("engine", "")
                row["output_path"] = djob.get("output_path", "")
                row["error"] = djob.get("error", "")
            elif item.get("kind") == "direct":
                row["progress"] = 1.0 if row["status"] == "Finished" else 0.0
                row["output_path"] = item.get("output_path", "")
                row["error"] = item.get("error", "")
            items.append(row)

        for jid, djob in jobs_snapshot.items():
            if djob.get("queue_item_id") or djob.get("dismissed_from_queue"):
                continue
            raw_url = str(djob.get("url") or "")
            is_tor = bool(djob.get("is_torrent"))
            ext = os.path.splitext(str(djob.get("filename") or ""))[1].lstrip(".").upper() or "FILE"
            media_type = (
                "🧲 Magnet P2P"
                if is_magnet_url(raw_url)
                else ("🧲 BitTorrent" if is_tor else f"📦 Direct ({ext})")
            )
            total_c = int(djob.get("total_connections") or djob.get("connections_requested") or 1)
            quality = "P2P" if is_tor else f"{total_c}x"
            items.append({
                "id": f"direct:{jid}",
                "job_id": jid,
                "is_direct": True,
                "title": djob.get("filename") or "Direct Download",
                "media_type": media_type,
                "quality": quality,
                "status": self._map_direct_job_to_queue_status(djob.get("status")),
                "progress": round(min(1.0, max(0.0, float(djob.get("percent") or 0.0) / 100.0)), 4),
                "speed": djob.get("speed_formatted", ""),
                "size": f"{djob.get('downloaded_formatted', '0 B')} / {djob.get('total_formatted', 'Unknown')}",
                "eta": djob.get("eta_formatted", "--:--"),
                "engine": djob.get("engine", ""),
                "output_path": djob.get("output_path", ""),
                "error": djob.get("error", ""),
            })
        return items

    def clear_mirrored_direct_job(self):
        self._ensure_direct_download_store()
        with self._direct_download_lock:
            self._mirrored_direct_job_id = ""

    def clear_terminal_mirrored_direct_job(self):
        self._ensure_direct_download_store()
        with self._direct_download_lock:
            mid = str(self._mirrored_direct_job_id or "")
            if not mid:
                return
            job = self._direct_download_jobs.get(mid)
            if not job or job.get("status") in {"completed", "cancelled", "error"}:
                self._mirrored_direct_job_id = ""

    def _get_mirrored_direct_job(self, active_only=False):
        self._ensure_direct_download_store()
        with self._direct_download_lock:
            mid = str(self._mirrored_direct_job_id or "")
            if mid:
                candidate = self._direct_download_jobs.get(mid)
                if candidate and candidate.get("status") in {"starting", "downloading", "paused"}:
                    return {
                        **dict(candidate),
                        "connections_detail": [dict(c) for c in candidate.get("connections_detail", [])],
                    }
            for jid in reversed(list(self._direct_download_jobs.keys())):
                candidate = self._direct_download_jobs[jid]
                if candidate.get("status") in {"starting", "downloading", "paused"}:
                    self._mirrored_direct_job_id = jid
                    return {
                        **dict(candidate),
                        "connections_detail": [dict(c) for c in candidate.get("connections_detail", [])],
                    }
            if active_only:
                return None
            if mid:
                candidate = self._direct_download_jobs.get(mid)
                if candidate and not candidate.get("dismissed_from_queue"):
                    return {
                        **dict(candidate),
                        "connections_detail": [dict(c) for c in candidate.get("connections_detail", [])],
                    }
            return None

    def _apply_mirrored_direct_job_to_snapshot(self, result):
        mirrored = self._get_mirrored_direct_job(active_only=False)
        if not mirrored:
            return
        job_status = str(mirrored.get("status") or "").lower()
        pct = min(100.0, max(0.0, float(mirrored.get("percent") or 0.0)))
        filename = str(mirrored.get("filename") or "Download")
        is_tor = bool(mirrored.get("is_torrent"))
        elapsed = max(0.0, float(mirrored.get("elapsed_seconds") or 0.0))
        if elapsed < 60:
            time_str = f"{elapsed:.1f}s"
        else:
            time_str = f"{int(elapsed // 60)}m {int(elapsed % 60)}s"
        downloaded_str = str(mirrored.get("downloaded_formatted") or "0 B")
        total_str = str(mirrored.get("total_formatted") or "Unknown")

        if job_status in {"starting", "downloading", "paused"}:
            result["progress"] = round(pct / 100.0, 4)
            result["speed"] = "Speed: Paused" if job_status == "paused" else f"Speed: {mirrored.get('speed_formatted') or '0 B/s'}"
            result["size"] = f"Size: {downloaded_str} / {total_str}"
            result["eta"] = f"ETA: {mirrored.get('eta_formatted') or '--:--'}"
            result["total_time"] = f"Elapsed: {time_str}"
            if is_tor:
                result["p2p_stats"] = f"🧲 {mirrored.get('engine') or 'P2P Swarm'} ({filename})"
                result["direct_connections"] = []
            else:
                active_c = int(mirrored.get("active_connections") or 0)
                total_c = int(mirrored.get("total_connections") or mirrored.get("connections_requested") or 1)
                result["p2p_stats"] = f"⚡ {active_c}/{total_c} Connections · {mirrored.get('engine') or 'Direct'} · {filename}"
                result["direct_connections"] = [dict(c) for c in (mirrored.get("connections_detail") or [])]

            if job_status == "paused":
                result["status"] = f"Paused: {filename} ({pct:.1f}%)"
                result["status_color"] = STATUS_WARNING_COLOR
                result["download_paused"] = True
                result["pause_enabled"] = True
                result["cancel_enabled"] = True
            else:
                result["status"] = (
                    f"Downloading: {filename} ({pct:.1f}%)"
                    if job_status == "downloading"
                    else f"Starting download: {filename}..."
                )
                result["status_color"] = STATUS_DOWNLOAD_COLOR
                result["download_paused"] = False
                result["pause_enabled"] = (job_status == "downloading")
                result["cancel_enabled"] = True
        elif job_status == "completed":
            result["progress"] = 1.0
            result["speed"] = "Speed: 0 B/s"
            result["size"] = f"Size: {total_str}"
            result["eta"] = "ETA: 00:00"
            result["total_time"] = f"Total time: {time_str}"
            dl_bytes = int(mirrored.get("downloaded_bytes") or mirrored.get("total_bytes") or 0)
            if dl_bytes > 0 and elapsed > 0:
                result["avg_speed"] = f"Overall avg: {self._format_direct_bytes(dl_bytes / elapsed)}/s"
            result["p2p_stats"] = ""
            result["direct_connections"] = []
            result["status"] = f"Download complete: {filename}"
            result["status_color"] = STATUS_SUCCESS_COLOR
            result["download_paused"] = False
            result["pause_enabled"] = False
            result["cancel_enabled"] = False
            out_path = str(mirrored.get("output_path") or "").strip()
            if out_path and os.path.exists(out_path):
                result["completed_output_path"] = out_path
                result["open_location_visible"] = True
                result["open_file_visible"] = os.path.isfile(out_path)
        elif job_status == "cancelled":
            result["progress"] = 0.0
            result["speed"] = "Speed: --"
            result["eta"] = "ETA: --"
            result["p2p_stats"] = ""
            result["direct_connections"] = []
            result["status"] = f"Download cancelled: {filename}"
            result["status_color"] = STATUS_WARNING_COLOR
            result["download_paused"] = False
            result["pause_enabled"] = False
            result["cancel_enabled"] = False
        elif job_status == "error":
            result["progress"] = round(pct / 100.0, 4)
            result["speed"] = "Speed: --"
            result["eta"] = "ETA: --"
            result["p2p_stats"] = ""
            result["direct_connections"] = []
            err_text = str(mirrored.get("error") or "Download failed")
            result["status"] = f"Download failed ({filename}): {err_text}"
            result["status_color"] = STATUS_ERROR_COLOR
            result["download_paused"] = False
            result["pause_enabled"] = False
            result["cancel_enabled"] = False

    def pause_mirrored_direct_download(self):
        mirrored = self._get_mirrored_direct_job(active_only=True)
        if not mirrored or mirrored.get("status") != "downloading":
            return False
        res = self.control_direct_download_job(mirrored["job_id"], "pause")
        return bool(res.get("ok"))

    def resume_mirrored_direct_download(self):
        mirrored = self._get_mirrored_direct_job(active_only=True)
        if not mirrored or mirrored.get("status") != "paused":
            return False
        res = self.control_direct_download_job(mirrored["job_id"], "resume")
        return bool(res.get("ok"))

    def cancel_mirrored_direct_download(self):
        mirrored = self._get_mirrored_direct_job(active_only=True)
        if not mirrored:
            return False
        res = self.control_direct_download_job(mirrored["job_id"], "cancel")
        return bool(res.get("ok"))

    def control_direct_download_job(self, job_id, command):
        self._ensure_direct_download_store()
        cmd = str(command or "").strip().lower()
        jid = str(job_id or "").strip()
        if not jid or cmd not in {"pause", "resume", "cancel"}:
            return {"ok": False, "error": "Invalid direct download control command"}

        with self._direct_download_lock:
            job = self._direct_download_jobs.get(jid)
            proc = self._direct_download_processes.get(jid)
            if not job:
                return {"ok": False, "error": "Download job not found"}

            queue_item_id = str(job.get("queue_item_id") or "")
            if cmd == "pause" and job["status"] == "downloading":
                job["paused"] = True
                job["status"] = "paused"
                job["speed_bytes_per_sec"] = 0.0
                job["speed_formatted"] = "Paused"
                if proc is not None and hasattr(self, "suspend_download_process"):
                    self.suspend_download_process(proc)
            elif cmd == "resume" and job["status"] == "paused":
                job["paused"] = False
                job["status"] = "downloading"
                if proc is not None and hasattr(self, "resume_download_process"):
                    self.resume_download_process(proc)
            elif cmd == "cancel" and job["status"] not in {"completed", "cancelled"}:
                was_paused = bool(job.get("paused"))
                job["cancelled"] = True
                job["paused"] = False
                job["status"] = "cancelled"
                job["active_connections"] = 0
                job["speed_bytes_per_sec"] = 0.0
                job["speed_formatted"] = "0 B/s"
                if proc is not None:
                    if was_paused and hasattr(self, "resume_download_process"):
                        self.resume_download_process(proc)
                    if hasattr(self, "terminate_process_safely"):
                        self.terminate_process_safely(proc)

        if queue_item_id and hasattr(self, "browser_download_queue"):
            q_item = next(
                (entry for entry in self.browser_download_queue if entry.get("id") == queue_item_id),
                None,
            )
            if q_item is not None:
                if cmd == "pause" and job["status"] == "paused":
                    q_item["status"] = "Paused"
                elif cmd == "resume" and job["status"] == "downloading":
                    q_item["status"] = "Downloading"
                    self.browser_queue_running = True
                elif cmd == "cancel":
                    q_item["status"] = "Cancelled"
                    if getattr(self, "browser_queue_current_id", None) == queue_item_id:
                        self.browser_queue_current_id = None
                        self.browser_queue_operation_id = None
                        self.browser_queue_running = False

        if hasattr(self, "update_browser_queue_view"):
            self.update_browser_queue_view()
        return {"ok": True, "job": self._serialize_direct_job(job)}

    def remove_direct_download_job(self, job_id):
        self._ensure_direct_download_store()
        jid = str(job_id or "").strip()
        if not jid:
            return {"ok": False, "error": "Missing job_id"}
        with self._direct_download_lock:
            job = self._direct_download_jobs.get(jid)
            if not job:
                return {"ok": False, "error": "Download job not found"}
            if job.get("status") in {"starting", "downloading", "paused"}:
                return {"ok": False, "error": "Cancel active download before removing"}
            job["dismissed_from_queue"] = True
            if self._mirrored_direct_job_id == jid:
                self._mirrored_direct_job_id = ""
        if hasattr(self, "update_browser_queue_view"):
            self.update_browser_queue_view()
        return {"ok": True}

    def cancel_all_direct_downloads(self):
        self._ensure_direct_download_store()
        with self._direct_download_lock:
            active_ids = [
                jid for jid, job in self._direct_download_jobs.items()
                if job.get("status") not in {"completed", "cancelled", "error"}
            ]
            orphan_procs = list(self._direct_download_processes.values())
        for jid in active_ids:
            self.control_direct_download_job(jid, "cancel")
        for proc in orphan_procs:
            if proc is not None:
                if hasattr(self, "resume_download_process"):
                    self.resume_download_process(proc)
                if hasattr(self, "terminate_process_safely"):
                    self.terminate_process_safely(proc)

    @staticmethod
    def _format_direct_bytes(num_bytes):
        try:
            value = float(max(0, int(num_bytes or 0)))
        except (TypeError, ValueError):
            return "0 B"
        if value <= 0:
            return "0 B"
        for unit in ("B", "KB", "MB", "GB", "TB"):
            if value < 1024.0 or unit == "TB":
                if unit == "B":
                    return f"{int(value)} B"
                return f"{value:.2f} {unit}"
            value /= 1024.0
        return f"{value:.2f} TB"

    @staticmethod
    def _format_direct_eta(seconds):
        try:
            sec = int(round(float(seconds)))
        except (TypeError, ValueError):
            return "--:--"
        if sec < 0 or sec > 360000:
            return "--:--"
        hours, rem = divmod(sec, 3600)
        minutes, secs = divmod(rem, 60)
        if hours > 0:
            return f"{hours:02d}:{minutes:02d}:{secs:02d}"
        return f"{minutes:02d}:{secs:02d}"

    @staticmethod
    def _sanitize_direct_filename(filename, fallback_url=""):
        raw = str(filename or "").strip()
        if not raw and fallback_url:
            try:
                raw = os.path.basename(urlparse(str(fallback_url)).path)
            except Exception:
                raw = ""
        raw = os.path.basename(raw.replace("\\", "/"))
        cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", raw).strip(" .")
        if not cleaned:
            cleaned = "download.bin"
        if len(cleaned) > 180:
            stem, ext = os.path.splitext(cleaned)
            cleaned = f"{stem[:160]}{ext[:20]}"
        return cleaned

    @staticmethod
    def _next_available_direct_path(path):
        if not os.path.exists(path):
            return path
        folder, filename = os.path.split(path)
        stem, ext = os.path.splitext(filename)
        counter = 1
        while True:
            candidate = os.path.join(folder, f"{stem} ({counter}){ext}")
            if not os.path.exists(candidate):
                return candidate
            counter += 1

    def _default_direct_download_folder(self):
        folder = ""
        if hasattr(self, "folder_var"):
            try:
                folder = str(self.folder_var.get() or "").strip()
            except Exception:
                folder = ""
        if not folder and hasattr(self, "config") and isinstance(self.config, dict):
            folder = str(self.config.get("last_download_folder") or "").strip()
        if not folder:
            folder = os.path.expanduser("~/Downloads")
        return os.path.abspath(folder)

    @staticmethod
    def _clean_direct_request_headers(raw_headers, referer=""):
        cleaned = {}
        if isinstance(raw_headers, dict):
            for name, value in raw_headers.items():
                if not isinstance(name, str) or not isinstance(value, str):
                    continue
                n = name.strip()
                v = value.strip()
                if not n or not v or "\r" in n or "\n" in n or "\r" in v or "\n" in v:
                    continue
                lower = n.lower()
                if lower in {"cookie", "authorization", "origin", "user-agent", "referer"} or lower.startswith("x-"):
                    cleaned[n] = v
        if referer and not any(k.lower() == "referer" for k in cleaned):
            cleaned["Referer"] = str(referer).strip()
        return cleaned

    def _check_duplicate_download(self, url, folder, filename):
        folder_abs = os.path.abspath(folder or self._default_direct_download_folder())
        safe_name = self._sanitize_direct_filename(filename, url)
        target_path = os.path.join(folder_abs, safe_name)
        normalized_target = os.path.normcase(os.path.normpath(target_path))

        exists_on_disk = False
        disk_size = 0
        disk_mtime = ""
        if os.path.isfile(target_path):
            try:
                disk_size = os.path.getsize(target_path)
                if disk_size > 0:
                    exists_on_disk = True
                    disk_mtime = datetime.fromtimestamp(os.path.getmtime(target_path)).astimezone().isoformat(timespec="seconds")
            except OSError:
                pass

        history_match = None
        history_list = getattr(self, "download_history", None)
        history_lock = getattr(self, "download_history_lock", None)
        if isinstance(history_list, list):
            if history_lock:
                with history_lock:
                    entries = list(history_list)
            else:
                entries = list(history_list)
            clean_url = str(url or "").split("#", 1)[0].strip()
            for entry in reversed(entries):
                if not isinstance(entry, dict):
                    continue
                entry_path = str(entry.get("path", "") or "").strip()
                entry_url = str(entry.get("url", "") or "").split("#", 1)[0].strip()
                norm_entry_path = os.path.normcase(os.path.normpath(entry_path)) if entry_path else ""
                same_path = bool(norm_entry_path and norm_entry_path == normalized_target)
                same_url = bool(clean_url and entry_url and clean_url == entry_url)
                same_basename = bool(
                    entry_path
                    and os.path.basename(entry_path).lower() == safe_name.lower()
                    and norm_entry_path == normalized_target
                )
                if same_path or same_url or same_basename:
                    if not entry_path or os.path.isfile(entry_path):
                        history_match = entry
                        break

        exists_in_history = history_match is not None
        existing_path = target_path if exists_on_disk else (str(history_match.get("path", "")) if history_match else "")
        existing_size = disk_size if exists_on_disk else int((history_match or {}).get("size", 0) or 0)
        completed_at = str((history_match or {}).get("completed_at", "") or disk_mtime)
        has_duplicate = bool(exists_on_disk or exists_in_history)
        suggested_new_name = (
            os.path.basename(self._next_available_direct_path(target_path))
            if exists_on_disk else safe_name
        )

        return {
            "exists": has_duplicate,
            "exists_on_disk": exists_on_disk,
            "exists_in_history": exists_in_history,
            "existing_path": existing_path,
            "existing_size_bytes": existing_size,
            "existing_size_formatted": self._format_direct_bytes(existing_size) if existing_size > 0 else "",
            "completed_at": completed_at,
            "suggested_new_filename": suggested_new_name,
        }

    def _pick_direct_download_folder(self, initial_folder=""):
        start_dir = os.path.abspath(initial_folder or self._default_direct_download_folder())
        if not os.path.isdir(start_dir):
            start_dir = self._default_direct_download_folder()
        if sys.platform != "win32":
            return start_dir
        try:
            ps_script = (
                "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$f = New-Object System.Windows.Forms.Form; "
                "$f.TopMost = $true; $f.ShowInTaskbar = $false; $f.WindowState = 'Minimized'; "
                "$d = New-Object System.Windows.Forms.FolderBrowserDialog; "
                "$d.Description = 'Select Save Folder'; "
                "$d.ShowNewFolderButton = $true; "
                f"$d.SelectedPath = '{start_dir.replace(chr(39), chr(39)+chr(39))}'; "
                "if ($d.ShowDialog($f) -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $d.SelectedPath }; "
                "$f.Dispose()"
            )
            flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-STA", "-Command", ps_script],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=120,
                creationflags=flags,
            )
            chosen = (proc.stdout or "").strip()
            if chosen and os.path.isdir(chosen):
                return os.path.abspath(chosen)
        except Exception as error:
            TECHNICAL_LOGGER.warning("Folder dialog failed: %s", error)
        return ""

    def _serialize_direct_job(self, job):
        with self._direct_download_lock:
            snapshot = dict(job)
            snapshot["connections_detail"] = [dict(c) for c in job.get("connections_detail", [])]
        return snapshot

    def _run_direct_download_job(self, job_id, request_headers):
        self._ensure_direct_download_store()
        with self._direct_download_lock:
            job = self._direct_download_jobs.get(job_id)
        if not job:
            return

        url = job["url"]
        destination = job["output_path"]
        requested_connections = max(1, min(16, int(job.get("connections_requested") or 8)))
        supports_ranges = bool(job.get("supports_ranges"))
        total_size = int(job.get("total_bytes") or 0)
        max_speed_bytes_per_sec = parse_speed_limit_bytes_per_sec(
            job.get("max_download_limit")
        )

        def is_cancelled():
            with self._direct_download_lock:
                return bool(job.get("cancelled"))

        def is_paused():
            with self._direct_download_lock:
                return bool(job.get("paused"))

        last_speed_time = time.monotonic()
        last_speed_bytes = 0
        smoothed_speed = 0.0

        def on_progress(downloaded_bytes, expected_bytes, elapsed):
            nonlocal last_speed_time, last_speed_bytes, smoothed_speed
            now = time.monotonic()
            dt = now - last_speed_time
            if dt >= 0.18 or downloaded_bytes >= expected_bytes:
                delta_bytes = max(0, downloaded_bytes - last_speed_bytes)
                instant_speed = delta_bytes / max(dt, 0.001)
                smoothed_speed = instant_speed if smoothed_speed <= 0 else (smoothed_speed * 0.65 + instant_speed * 0.35)
                last_speed_time = now
                last_speed_bytes = downloaded_bytes
            effective_speed = smoothed_speed if smoothed_speed > 0 else (downloaded_bytes / max(elapsed, 0.001))
            total = max(int(expected_bytes or 0), total_size)
            pct = round((downloaded_bytes * 100.0) / total, 1) if total > 0 else 0.0
            remaining_bytes = max(0, total - downloaded_bytes) if total > 0 else 0
            eta_sec = (remaining_bytes / effective_speed) if (total > 0 and effective_speed > 1) else -1

            with self._direct_download_lock:
                if job.get("cancelled"):
                    return
                if not job.get("paused"):
                    job["status"] = "downloading"
                job["downloaded_bytes"] = int(downloaded_bytes)
                if total > 0:
                    job["total_bytes"] = total
                    job["total_formatted"] = self._format_direct_bytes(total)
                job["downloaded_formatted"] = self._format_direct_bytes(downloaded_bytes)
                job["percent"] = min(100.0, max(0.0, pct))
                job["speed_bytes_per_sec"] = round(effective_speed, 1)
                job["speed_formatted"] = f"{self._format_direct_bytes(effective_speed)}/s"
                job["eta_seconds"] = max(0, int(eta_sec)) if eta_sec >= 0 else 0
                job["eta_formatted"] = self._format_direct_eta(eta_sec) if eta_sec >= 0 else "--:--"
                job["elapsed_seconds"] = round(elapsed, 1)

        def on_connections(conn_snapshot):
            active = sum(1 for item in conn_snapshot if item.get("status") in {"downloading", "connecting", "retrying"})
            with self._direct_download_lock:
                job["connections_detail"] = conn_snapshot
                job["active_connections"] = active
                job["total_connections"] = len(conn_snapshot)

        try:
            if total_size <= 0 or not supports_ranges:
                probed = probe_direct_download_metadata(url, headers=request_headers)
                if probed.get("size_bytes", 0) > 0:
                    total_size = int(probed["size_bytes"])
                supports_ranges = bool(probed.get("supports_ranges"))
                with self._direct_download_lock:
                    if total_size > 0:
                        job["total_bytes"] = total_size
                        job["total_formatted"] = self._format_direct_bytes(total_size)
                    job["supports_ranges"] = supports_ranges

            os.makedirs(os.path.dirname(destination), exist_ok=True)
            speed_kw = (
                {"max_speed_bytes_per_sec": max_speed_bytes_per_sec}
                if max_speed_bytes_per_sec > 0
                else {}
            )
            result = None
            if supports_ranges and total_size >= 64 * 1024 and requested_connections > 1:
                attempt_plan = [requested_connections]
                step_down = requested_connections
                while step_down > 2:
                    step_down = max(2, step_down // 2)
                    if step_down not in attempt_plan:
                        attempt_plan.append(step_down)
                last_rate_limit_wait = 0.0
                for plan_conns in attempt_plan:
                    with self._direct_download_lock:
                        job["engine"] = f"Parallel Byte-Ranges ({plan_conns}x)"
                        job["status"] = "downloading"
                        job["downloaded_bytes"] = 0
                    try:
                        result = download_file_with_ranges(
                            url=url,
                            destination=destination,
                            total_size=total_size,
                            headers=request_headers,
                            connections=plan_conns,
                            minimum_range_size=256 * 1024,
                            cancel_check=is_cancelled,
                            pause_check=is_paused,
                            progress_callback=on_progress,
                            connection_callback=on_connections,
                            **speed_kw,
                        )
                        break
                    except DirectRangeCancelled:
                        raise
                    except DirectRangeRateLimited as rl_err:
                        if is_cancelled():
                            raise DirectRangeCancelled("Cancelled")
                        last_rate_limit_wait = max(1.5, float(rl_err.retry_after_seconds or 0))
                        wait_end = time.monotonic() + last_rate_limit_wait
                        while time.monotonic() < wait_end:
                            if is_cancelled():
                                raise DirectRangeCancelled("Cancelled")
                            time.sleep(min(0.2, wait_end - time.monotonic()))
                        continue
                    except DirectRangeError:
                        if is_cancelled():
                            raise DirectRangeCancelled("Cancelled")
                        break
                if result is None:
                    if is_cancelled():
                        raise DirectRangeCancelled("Cancelled")
                    with self._direct_download_lock:
                        job["engine"] = "Direct Stream (Fallback)"
                        job["downloaded_bytes"] = 0
                    result = download_file_single_stream(
                        url=url,
                        destination=destination,
                        expected_size=total_size,
                        headers=request_headers,
                        cancel_check=is_cancelled,
                        pause_check=is_paused,
                        progress_callback=on_progress,
                        connection_callback=on_connections,
                        **speed_kw,
                    )
            else:
                with self._direct_download_lock:
                    job["engine"] = "Direct Stream (1x)"
                    job["status"] = "downloading"
                result = download_file_single_stream(
                    url=url,
                    destination=destination,
                    expected_size=total_size,
                    headers=request_headers,
                    cancel_check=is_cancelled,
                    pause_check=is_paused,
                    progress_callback=on_progress,
                    connection_callback=on_connections,
                    **speed_kw,
                )

            with self._direct_download_lock:
                job["status"] = "completed"
                job["percent"] = 100.0
                job["downloaded_bytes"] = result.size_bytes
                job["total_bytes"] = result.size_bytes
                job["downloaded_formatted"] = self._format_direct_bytes(result.size_bytes)
                job["total_formatted"] = self._format_direct_bytes(result.size_bytes)
                job["eta_seconds"] = 0
                job["eta_formatted"] = "00:00"
                job["active_connections"] = 0
                job["elapsed_seconds"] = round(result.elapsed_seconds, 1)

            try:
                self.record_download_history(
                    result.path,
                    title=job.get("filename") or os.path.basename(result.path),
                    media_type="Direct File",
                    url=url,
                )
            except Exception:
                pass
            if hasattr(self, "log_message"):
                try:
                    self.log_message(f"✅ Browser direct download completed: {result.path}")
                except Exception:
                    pass
        except DirectRangeCancelled:
            with self._direct_download_lock:
                job["status"] = "cancelled"
                job["active_connections"] = 0
                job["speed_bytes_per_sec"] = 0.0
                job["speed_formatted"] = "0 B/s"
            if hasattr(self, "log_message"):
                try:
                    self.log_message(f"⚠️ Browser direct download cancelled: {job.get('filename', '')}")
                except Exception:
                    pass
        except Exception as error:
            with self._direct_download_lock:
                job["status"] = "error"
                job["error"] = str(error)
                job["active_connections"] = 0
                job["speed_bytes_per_sec"] = 0.0
                job["speed_formatted"] = "0 B/s"
            if hasattr(self, "log_message"):
                try:
                    self.log_message(f"❌ Browser direct download failed ({job.get('filename', '')}): {error}")
                except Exception:
                    pass
        finally:
            if hasattr(self, "update_browser_queue_view"):
                try:
                    self.update_browser_queue_view()
                except Exception:
                    pass

    def _run_torrent_direct_job(self, job_id, request_headers):
        self._ensure_direct_download_store()
        with self._direct_download_lock:
            job = self._direct_download_jobs.get(job_id)
        if not job:
            return

        raw_url = str(job.get("url") or "").strip()
        target_dir = os.path.abspath(str(job.get("folder") or self._default_direct_download_folder()))
        custom_folder_name = str(job.get("filename") or "").strip()
        if custom_folder_name.lower().endswith(".torrent"):
            custom_folder_name = custom_folder_name[:-8].strip()
        dl_limit = normalize_aria2_speed_limit(job.get("max_download_limit"))
        ul_limit = normalize_aria2_speed_limit(job.get("max_upload_limit"))

        temp_torrent_file = ""
        process = None
        started_at = time.monotonic()
        try:
            os.makedirs(target_dir, exist_ok=True)
            try:
                before_entries = {entry.name for entry in os.scandir(target_dir)}
            except OSError:
                before_entries = set()

            aria2_bin = self.find_executable("aria2c") if hasattr(self, "find_executable") else None
            if not aria2_bin:
                aria2_bin = os.path.join(APP_DIRECTORY, "aria2c.exe")
            if not os.path.isfile(aria2_bin):
                raise RuntimeError("aria2c.exe is required for BitTorrent/Magnet downloads.")

            source_arg = raw_url
            parsed_url = urlparse(raw_url)
            if parsed_url.scheme.lower() in {"http", "https"} and is_torrent_file_source(raw_url):
                fd, temp_torrent_file = tempfile.mkstemp(prefix="browser_torrent_", suffix=".torrent")
                os.close(fd)
                download_file_single_stream(
                    url=raw_url,
                    destination=temp_torrent_file,
                    expected_size=0,
                    headers=request_headers,
                )
                source_arg = temp_torrent_file

            command = build_aria2_torrent_command(
                aria2_bin,
                source_arg,
                target_dir,
                max_download_limit=dl_limit,
                max_upload_limit=ul_limit,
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
            with self._direct_download_lock:
                self._direct_download_processes[job_id] = process
                if job.get("cancelled"):
                    self.terminate_process_safely(process)
                    return
                job["status"] = "downloading"

            completed_paths = []
            for raw_line in process.stdout:
                with self._direct_download_lock:
                    cancelled = bool(job.get("cancelled"))
                if cancelled:
                    self.terminate_process_safely(process)
                    break
                line = raw_line.strip()
                if not line:
                    continue
                complete_match = re.search(r"Download complete:\s*(.+)$", line)
                if complete_match:
                    cpath = complete_match.group(1).strip()
                    if cpath and not cpath.lower().endswith(".torrent"):
                        completed_paths.append(cpath)

                snap = parse_aria2_torrent_output(line)
                if snap is not None:
                    elapsed = max(0.1, time.monotonic() - started_at)
                    with self._direct_download_lock:
                        if job.get("cancelled"):
                            break
                        if not job.get("paused"):
                            job["status"] = "downloading"
                        job["percent"] = snap.percent
                        job["downloaded_formatted"] = snap.downloaded_str
                        if snap.total_str and snap.total_str != "--":
                            job["total_formatted"] = snap.total_str
                        job["speed_formatted"] = snap.download_speed
                        job["upload_speed_formatted"] = snap.upload_speed
                        job["eta_formatted"] = snap.eta
                        job["seeders"] = snap.seeders
                        job["peers"] = snap.peers
                        job["active_connections"] = snap.peers
                        job["total_connections"] = snap.seeders
                        job["elapsed_seconds"] = round(elapsed, 1)
                        phase_label = "Magnet Metadata · " if snap.is_metadata_phase else "P2P · "
                        job["engine"] = (
                            f"{phase_label}Active Seeders: {snap.seeders} · "
                            f"Peers: {snap.peers} · UL: {snap.upload_speed}"
                        )

            process.wait()
            with self._direct_download_lock:
                if job.get("cancelled"):
                    job["status"] = "cancelled"
                    job["speed_formatted"] = "0 B/s"
                    return
            if process.returncode != 0:
                raise RuntimeError(f"Torrent download exited with code {process.returncode}")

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
            if not recorded_path:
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

            with self._direct_download_lock:
                job["status"] = "completed"
                job["percent"] = 100.0
                job["output_path"] = recorded_path
                if total_bytes > 0:
                    job["downloaded_bytes"] = total_bytes
                    job["total_bytes"] = total_bytes
                    job["downloaded_formatted"] = self._format_direct_bytes(total_bytes)
                    job["total_formatted"] = self._format_direct_bytes(total_bytes)
                job["eta_formatted"] = "00:00"
                job["speed_formatted"] = "0 B/s"
                job["elapsed_seconds"] = round(max(0.1, time.monotonic() - started_at), 1)

            try:
                self.record_download_history(
                    recorded_path,
                    title=custom_folder_name or os.path.basename(recorded_path),
                    media_type="Torrent",
                    url=raw_url,
                )
            except Exception:
                pass
            if hasattr(self, "log_message"):
                try:
                    self.log_message(f"✅ Browser torrent download completed: {recorded_path}")
                except Exception:
                    pass
        except Exception as error:
            with self._direct_download_lock:
                was_cancelled = bool(job.get("cancelled"))
                if was_cancelled:
                    job["status"] = "cancelled"
                else:
                    job["status"] = "error"
                    job["error"] = str(error)
                job["speed_formatted"] = "0 B/s"
            if hasattr(self, "log_message"):
                try:
                    if was_cancelled:
                        self.log_message(f"⚠️ Browser torrent download cancelled: {job.get('filename', '')}")
                    else:
                        self.log_message(f"❌ Browser torrent download failed ({job.get('filename', '')}): {error}")
                except Exception:
                    pass
        finally:
            with self._direct_download_lock:
                self._direct_download_processes.pop(job_id, None)
            if temp_torrent_file and os.path.isfile(temp_torrent_file):
                try:
                    os.remove(temp_torrent_file)
                except OSError:
                    pass
            if hasattr(self, "update_browser_queue_view"):
                try:
                    self.update_browser_queue_view()
                except Exception:
                    pass

    def handle_direct_download_request(self, payload):
        """Handle in-page browser download modal requests (prepare, browse, start, status, control)."""
        self._ensure_direct_download_store()
        if not isinstance(payload, dict):
            return {"ok": False, "error": "Invalid payload"}

        sub_action = str(payload.get("sub_action") or payload.get("action") or "").strip().lower()

        if sub_action == "prepare":
            raw_url = str(payload.get("url") or "").strip()
            if is_torrent_source(raw_url):
                is_mag = is_magnet_url(raw_url)
                display_name = str(payload.get("filename") or "").strip() or extract_magnet_display_name(raw_url)
                if display_name.lower().endswith(".torrent"):
                    display_name = display_name[:-8].strip() or "Torrent-Package"
                filename = self._sanitize_direct_filename(display_name, "")
                folder = os.path.abspath(str(payload.get("folder") or "").strip() or self._default_direct_download_folder())
                duplicate = self._check_duplicate_download(raw_url, folder, filename)
                dl_limit = self.max_download_limit_var.get() if hasattr(self, "max_download_limit_var") else ""
                ul_limit = self.max_upload_limit_var.get() if hasattr(self, "max_upload_limit_var") else ""
                return {
                    "ok": True,
                    "url": raw_url,
                    "final_url": raw_url,
                    "filename": filename,
                    "extension": "MAGNET" if is_mag else "TORRENT",
                    "folder": folder,
                    "full_path": os.path.join(folder, filename),
                    "size_bytes": 0,
                    "size_formatted": "Magnet P2P Swarm" if is_mag else "BitTorrent Package",
                    "content_type": "application/x-bittorrent",
                    "supports_ranges": False,
                    "is_torrent": True,
                    "torrent_kind": "magnet" if is_mag else "torrent",
                    "max_download_limit": dl_limit,
                    "max_upload_limit": ul_limit,
                    "default_connections": 8,
                    "max_connections": 16,
                    "duplicate": duplicate,
                }
            parsed = urlparse(raw_url)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                return {"ok": False, "error": "Invalid download URL"}
            referer = str(payload.get("referer") or "").strip()
            headers = self._clean_direct_request_headers(payload.get("headers"), referer)
            probed = probe_direct_download_metadata(raw_url, headers=headers)

            browser_filename = str(payload.get("filename") or "").strip()
            chosen_name = browser_filename or probed.get("filename") or "download.bin"
            filename = self._sanitize_direct_filename(chosen_name, probed.get("final_url") or raw_url)

            browser_size = 0
            try:
                browser_size = max(0, int(payload.get("file_size") or 0))
            except (TypeError, ValueError):
                browser_size = 0
            size_bytes = max(int(probed.get("size_bytes") or 0), browser_size)
            supports_ranges = bool(probed.get("supports_ranges"))
            content_type = str(probed.get("content_type") or payload.get("mime") or "").strip()

            folder = str(payload.get("folder") or "").strip() or self._default_direct_download_folder()
            folder = os.path.abspath(folder)
            duplicate = self._check_duplicate_download(raw_url, folder, filename)
            ext = os.path.splitext(filename)[1].lstrip(".").upper() or "FILE"

            return {
                "ok": True,
                "url": raw_url,
                "final_url": probed.get("final_url") or raw_url,
                "filename": filename,
                "extension": ext,
                "folder": folder,
                "full_path": os.path.join(folder, filename),
                "size_bytes": size_bytes,
                "size_formatted": self._format_direct_bytes(size_bytes) if size_bytes > 0 else "Unknown",
                "content_type": content_type,
                "supports_ranges": supports_ranges,
                "default_connections": 8 if supports_ranges else 1,
                "max_connections": 16 if supports_ranges else 1,
                "duplicate": duplicate,
            }

        if sub_action == "check_duplicate":
            raw_url = str(payload.get("url") or "").strip()
            folder = os.path.abspath(str(payload.get("folder") or "").strip() or self._default_direct_download_folder())
            filename = self._sanitize_direct_filename(payload.get("filename"), raw_url)
            duplicate = self._check_duplicate_download(raw_url, folder, filename)
            return {
                "ok": True,
                "folder": folder,
                "filename": filename,
                "full_path": os.path.join(folder, filename),
                "duplicate": duplicate,
            }

        if sub_action == "browse_folder":
            current_folder = str(payload.get("folder") or "").strip() or self._default_direct_download_folder()
            chosen = self._pick_direct_download_folder(current_folder)
            if not chosen:
                return {"ok": False, "cancelled": True, "folder": current_folder}
            raw_url = str(payload.get("url") or "").strip()
            filename = self._sanitize_direct_filename(payload.get("filename"), raw_url)
            duplicate = self._check_duplicate_download(raw_url, chosen, filename)
            return {
                "ok": True,
                "folder": chosen,
                "filename": filename,
                "full_path": os.path.join(chosen, filename),
                "duplicate": duplicate,
            }

        if sub_action == "enqueue":
            raw_url = str(payload.get("url") or "").strip()
            is_tor = is_torrent_source(raw_url)
            parsed = urlparse(raw_url)
            if not is_tor and (parsed.scheme not in {"http", "https"} or not parsed.netloc):
                return {"ok": False, "error": "Invalid download URL"}
            folder = os.path.abspath(str(payload.get("folder") or "").strip() or self._default_direct_download_folder())
            filename = self._sanitize_direct_filename(payload.get("filename"), raw_url if not is_tor else "")
            duplicate_mode = str(payload.get("duplicate_mode") or "rename").strip().lower()
            try:
                connections = max(1, min(16, int(payload.get("connections") or 8)))
            except (TypeError, ValueError):
                connections = 8
            try:
                expected_size = max(0, int(payload.get("size_bytes") or 0))
            except (TypeError, ValueError):
                expected_size = 0
            supports_ranges = bool(payload.get("supports_ranges", True)) and not is_tor
            referer = str(payload.get("referer") or "").strip()
            headers = self._clean_direct_request_headers(payload.get("headers"), referer)
            dl_limit = normalize_aria2_speed_limit(
                payload.get("max_download_limit")
                if "max_download_limit" in payload
                else (self.max_download_limit_var.get() if hasattr(self, "max_download_limit_var") else "0")
            )
            ul_limit = normalize_aria2_speed_limit(
                payload.get("max_upload_limit")
                if "max_upload_limit" in payload
                else (self.max_upload_limit_var.get() if hasattr(self, "max_upload_limit_var") else "0")
            )
            ext = os.path.splitext(filename)[1].lstrip(".").upper() or "FILE"
            media_type = (
                "🧲 Magnet P2P"
                if is_magnet_url(raw_url)
                else ("🧲 BitTorrent" if is_tor else f"📦 Direct ({ext})")
            )
            quality = "P2P" if is_tor else (f"{connections}x" if (supports_ranges and connections > 1) else "1x")
            direct_payload = {
                "url": raw_url,
                "referer": referer,
                "headers": headers,
                "filename": filename,
                "folder": folder,
                "connections": connections,
                "duplicate_mode": duplicate_mode,
                "size_bytes": expected_size,
                "supports_ranges": supports_ranges,
                "max_download_limit": dl_limit,
                "max_upload_limit": ul_limit,
            }
            if not hasattr(self, "browser_download_queue") or self.browser_download_queue is None:
                self.browser_download_queue = []
            queue_entry = {
                "id": secrets.token_hex(8),
                "kind": "direct",
                "direct_payload": direct_payload,
                "direct_job_id": "",
                "payload": {"url": raw_url, "kind": "direct"},
                "title": filename,
                "media_type": media_type,
                "quality": quality,
                "status": "Pending",
            }
            self.browser_download_queue.append(queue_entry)
            self._request_gui_focus()
            if getattr(self, "webview_hosted", False):
                self.gui_active_view = "queue"
            if hasattr(self, "update_browser_queue_view"):
                self.update_browser_queue_view()
            if hasattr(self, "log_message"):
                self.log_message(f"📥 Added to download queue: {filename}")
            if hasattr(self, "start_browser_download_queue") and not getattr(self, "browser_queue_running", False):
                self.start_browser_download_queue()
            return {
                "ok": True,
                "queued": True,
                "id": queue_entry["id"],
                "filename": filename,
                "folder": folder,
            }

        if sub_action == "start":
            raw_url = str(payload.get("url") or "").strip()
            is_tor = is_torrent_source(raw_url)
            parsed = urlparse(raw_url)
            if not is_tor and (parsed.scheme not in {"http", "https"} or not parsed.netloc):
                return {"ok": False, "error": "Invalid download URL"}
            folder = os.path.abspath(str(payload.get("folder") or "").strip() or self._default_direct_download_folder())
            filename = self._sanitize_direct_filename(payload.get("filename"), raw_url if not is_tor else "")
            duplicate_mode = str(payload.get("duplicate_mode") or "rename").strip().lower()
            target_path = os.path.join(folder, filename)
            if not is_tor and duplicate_mode != "overwrite" and os.path.exists(target_path):
                target_path = self._next_available_direct_path(target_path)
                filename = os.path.basename(target_path)

            try:
                connections = max(1, min(16, int(payload.get("connections") or 8)))
            except (TypeError, ValueError):
                connections = 8
            try:
                expected_size = max(0, int(payload.get("size_bytes") or 0))
            except (TypeError, ValueError):
                expected_size = 0
            supports_ranges = bool(payload.get("supports_ranges", True)) and not is_tor
            referer = str(payload.get("referer") or "").strip()
            headers = self._clean_direct_request_headers(payload.get("headers"), referer)
            dl_limit = normalize_aria2_speed_limit(
                payload.get("max_download_limit")
                if "max_download_limit" in payload
                else (self.max_download_limit_var.get() if hasattr(self, "max_download_limit_var") else "0")
            )
            ul_limit = normalize_aria2_speed_limit(
                payload.get("max_upload_limit")
                if "max_upload_limit" in payload
                else (self.max_upload_limit_var.get() if hasattr(self, "max_upload_limit_var") else "0")
            )
            from_queue = bool(payload.get("_from_queue"))
            queue_item_id = str(payload.get("_queue_item_id") or "")

            job_id = secrets.token_hex(8)
            job = {
                "job_id": job_id,
                "url": raw_url,
                "filename": filename,
                "folder": folder,
                "output_path": target_path,
                "status": "starting",
                "percent": 0.0,
                "downloaded_bytes": 0,
                "total_bytes": expected_size,
                "downloaded_formatted": "0 B",
                "total_formatted": (
                    "Magnet P2P Swarm"
                    if is_magnet_url(raw_url)
                    else ("BitTorrent Package" if is_tor else (self._format_direct_bytes(expected_size) if expected_size > 0 else "Unknown"))
                ),
                "speed_bytes_per_sec": 0.0,
                "speed_formatted": "0 B/s",
                "upload_speed_formatted": "0 B/s",
                "eta_seconds": 0,
                "eta_formatted": "--:--",
                "connections_requested": connections,
                "active_connections": 0,
                "total_connections": 0 if is_tor else (connections if supports_ranges else 1),
                "supports_ranges": supports_ranges,
                "is_torrent": is_tor,
                "seeders": 0,
                "peers": 0,
                "max_download_limit": dl_limit,
                "max_upload_limit": ul_limit,
                "engine": (
                    "P2P · Connecting to DHT / PEX / Trackers..."
                    if is_tor
                    else (f"Parallel Byte-Ranges ({connections}x)" if (supports_ranges and connections > 1) else "Direct Stream (1x)")
                ),
                "connections_detail": [],
                "error": "",
                "paused": False,
                "cancelled": False,
                "elapsed_seconds": 0.0,
                "queue_item_id": queue_item_id,
                "dismissed_from_queue": False,
            }
            with self._direct_download_lock:
                self._direct_download_jobs[job_id] = job
                self._mirrored_direct_job_id = job_id

            if not from_queue:
                self._request_gui_focus()
                if getattr(self, "webview_hosted", False):
                    slock = getattr(self, "state_lock", None)
                    if slock is not None:
                        with slock:
                            cur_state = getattr(self, "state", "IDLE")
                    else:
                        cur_state = getattr(self, "state", "IDLE")
                    self.gui_active_view = "downloader" if cur_state == "IDLE" else "queue"
            if hasattr(self, "log_message"):
                try:
                    self.log_message(f"⬇ Browser download started: {filename} ({job['engine']})")
                except Exception:
                    pass
            if hasattr(self, "update_browser_queue_view"):
                try:
                    self.update_browser_queue_view()
                except Exception:
                    pass

            worker_fn = self._run_torrent_direct_job if is_tor else self._run_direct_download_job
            threading.Thread(
                target=worker_fn,
                args=(job_id, headers),
                daemon=True,
                name=f"direct-dl-{job_id[:6]}",
            ).start()
            return {"ok": True, "job_id": job_id, "job": self._serialize_direct_job(job)}

        if sub_action == "status":
            job_id = str(payload.get("job_id") or "").strip()
            with self._direct_download_lock:
                job = self._direct_download_jobs.get(job_id)
            if not job:
                return {"ok": False, "error": "Download job not found"}
            return {"ok": True, "job": self._serialize_direct_job(job)}

        if sub_action == "control":
            command = str(payload.get("command") or "").strip().lower()
            job_id = str(payload.get("job_id") or "").strip()
            if command in {"pause", "resume", "cancel"}:
                return self.control_direct_download_job(job_id, command)

            with self._direct_download_lock:
                job = self._direct_download_jobs.get(job_id) if job_id else None

            if command in {"open_file", "open_folder"}:
                target_path = str(payload.get("path") or (job or {}).get("output_path") or "").strip()
                if not target_path:
                    return {"ok": False, "error": "File path not provided"}
                target_path = os.path.abspath(target_path)
                if command == "open_file":
                    if not os.path.exists(target_path):
                        return {"ok": False, "error": "File does not exist on disk"}
                    try:
                        if sys.platform == "win32":
                            os.startfile(target_path)
                        elif sys.platform == "darwin":
                            subprocess.Popen(["open", target_path])
                        else:
                            subprocess.Popen(["xdg-open", target_path])
                        return {"ok": True}
                    except Exception as error:
                        return {"ok": False, "error": str(error)}
                else:
                    folder_path = os.path.dirname(target_path) if os.path.splitext(target_path)[1] else target_path
                    try:
                        if sys.platform == "win32":
                            if os.path.isfile(target_path):
                                subprocess.Popen(["explorer", f"/select,{os.path.normpath(target_path)}"])
                            elif os.path.isdir(folder_path):
                                os.startfile(folder_path)
                            else:
                                return {"ok": False, "error": "Folder does not exist on disk"}
                        elif sys.platform == "darwin":
                            subprocess.Popen(["open", folder_path])
                        else:
                            subprocess.Popen(["xdg-open", folder_path])
                        return {"ok": True}
                    except Exception as error:
                        return {"ok": False, "error": str(error)}

        return {"ok": False, "error": f"Unsupported direct download action: {sub_action}"}
