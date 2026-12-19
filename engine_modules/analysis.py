"""URL classification, media metadata inspection, snapshot capture, and format analysis."""

from .shared import *


class MediaAnalysisMixin:
    _NON_MEDIA_STATIC_SUFFIXES = (
        ".gif", ".png", ".jpg", ".jpeg", ".svg", ".ico", ".webp", ".css", ".js", ".woff", ".woff2"
    )
    _MEDIA_QUERY_KEYS = ("url", "r_file", "file", "src", "manifest", "stream", "u", "link", "target", "uri")
    _DISGUISED_M3U8_RE = re.compile(
        r"(?:\.m3u8(?:\.(?:png|jpg|jpeg|webp|gif|bmp|txt|bin))?|/(?:master|playlist|index|manifest|chunklist)(?:[_-][a-z0-9]+)*\.txt)$",
        re.IGNORECASE,
    )
    _DISGUISED_MPD_RE = re.compile(
        r"\.mpd(?:\.(?:png|jpg|jpeg|webp|gif|bmp|txt|bin))?$",
        re.IGNORECASE,
    )

    @staticmethod
    def is_drm_protected_stream_url(url, manifest_text=""):
        """اكتشاف مسارات وعلامات التشفير المحمية (DRM: Widevine / FairPlay / CENC)."""
        lower_url = str(url or "").lower()
        if any(token in lower_url for token in ("/bccenc/", "/fairplay/", "/widevine/", "/playready/")):
            return True
        if manifest_text:
            if any(
                k in manifest_text
                for k in (
                    "METHOD=SAMPLE-AES",
                    "com.widevine",
                    "SAMPLE-AES-CTR",
                    "cbcs",
                    "cenc",
                    "ContentProtection",
                    "cenc:default_KID",
                )
            ):
                return True
        return False

    @staticmethod
    def is_m3u8_stream_url(url):
        """تمييز روابط M3U8 المباشرة أو المموهة أو المهربة داخل معاملات الاستعلام (Proxy / Tar)."""
        if not url or not isinstance(url, str):
            return False
        try:
            parsed = urlparse(url.strip())
            path = (parsed.path or "").lower()
            if MediaAnalysisMixin._DISGUISED_M3U8_RE.search(path) or path.endswith("/m3u8"):
                return True
            if path.endswith(MediaAnalysisMixin._NON_MEDIA_STATIC_SUFFIXES):
                return False
            qs = parse_qs(parsed.query)
            for key in MediaAnalysisMixin._MEDIA_QUERY_KEYS:
                for raw_val in qs.get(key, []):
                    clean_val = unquote(str(raw_val or "")).split("?")[0].split("#")[0].lower()
                    if MediaAnalysisMixin._DISGUISED_M3U8_RE.search(clean_val):
                        return True
            for raw_type in qs.get("r_type", []):
                if "mpegurl" in unquote(str(raw_type or "")).lower():
                    return True
        except Exception:
            pass
        return False

    @staticmethod
    def is_mpd_stream_url(url):
        """تمييز روابط MPD المباشرة أو المموهة أو المهربة داخل معاملات الاستعلام."""
        if not url or not isinstance(url, str):
            return False
        try:
            parsed = urlparse(url.strip())
            path = (parsed.path or "").lower()
            if MediaAnalysisMixin._DISGUISED_MPD_RE.search(path) or path.endswith("/mpd"):
                return True
            if path.endswith(MediaAnalysisMixin._NON_MEDIA_STATIC_SUFFIXES):
                return False
            qs = parse_qs(parsed.query)
            for key in MediaAnalysisMixin._MEDIA_QUERY_KEYS:
                for raw_val in qs.get(key, []):
                    clean_val = unquote(str(raw_val or "")).split("?")[0].split("#")[0].lower()
                    if MediaAnalysisMixin._DISGUISED_MPD_RE.search(clean_val):
                        return True
            for raw_type in qs.get("r_type", []):
                if "dash+xml" in unquote(str(raw_type or "")).lower():
                    return True
        except Exception:
            pass
        return False

    @staticmethod
    def is_manifest_stream_url(url):
        """تمييز روابط البث التي تحتاج لقطة مأخوذة من الوسيط لا من صورة الصفحة."""
        return MediaAnalysisMixin.is_m3u8_stream_url(url) or MediaAnalysisMixin.is_mpd_stream_url(url)

    @staticmethod
    def is_direct_media_url(url):
        """تمييز ملف وسائط واحد عن صفحة فيديو أو قائمة بث مجزأة."""
        if not url or not isinstance(url, str):
            return False
        direct_exts = (".mp4", ".webm", ".mkv", ".mov")
        parsed = urlparse(url.strip())
        path = (parsed.path or "").lower()
        if path.endswith(direct_exts):
            return True
        if path.endswith(MediaAnalysisMixin._NON_MEDIA_STATIC_SUFFIXES):
            return False
        try:
            qs = parse_qs(parsed.query)
            for key in MediaAnalysisMixin._MEDIA_QUERY_KEYS:
                for raw_val in qs.get(key, []):
                    clean_val = unquote(str(raw_val or "")).split("?")[0].split("#")[0].lower()
                    if clean_val.endswith(direct_exts):
                        return True
        except Exception:
            pass
        return False

    @staticmethod
    def format_command_for_log(command):
        """عرض الأمر في السجل من دون كشف قيم المصادقة الحساسة."""
        sensitive_headers = {"authorization", "cookie", "x-api-key", "x-mb-token"}
        safe_command = list(command)
        for index, value in enumerate(safe_command[:-1]):
            if value == "--add-header":
                header_name, _, header_value = safe_command[index + 1].partition(":")
                if header_name.lower() in sensitive_headers and header_value:
                    safe_command[index + 1] = f"{header_name}:***"
        return " ".join(safe_command)

    def is_youtube_url(self, url):
        """Return True only for YouTube URLs, including youtu.be short links."""
        normalized_url = url.strip()
        if "://" not in normalized_url:
            normalized_url = f"//{normalized_url}"
        hostname = urlparse(normalized_url).hostname
        if not hostname:
            return False
        hostname = hostname.lower()
        return hostname == "youtu.be" or hostname.endswith(".youtu.be") or hostname == "youtube.com" or hostname.endswith(".youtube.com")

    @staticmethod
    def is_playlist_url(url):
        """Check if the given URL contains playlist parameters or points to a playlist."""
        if not url or not isinstance(url, str):
            return False
        try:
            parsed = urlparse(url.strip())
            qs = parse_qs(parsed.query)
            if "list" in qs and qs["list"] and qs["list"][0]:
                return True
            path = parsed.path.lower()
            if "/playlist" in path or "/sets/" in path:
                return True
        except Exception:
            pass
        return False

    @staticmethod
    def is_pure_playlist_url(url):
        """Return True if the URL is solely a playlist (not a specific video within a playlist)."""
        if not url or not isinstance(url, str):
            return False
        try:
            parsed = urlparse(url.strip())
            qs = parse_qs(parsed.query)
            has_list = bool("list" in qs and qs["list"] and qs["list"][0])
            has_video = bool("v" in qs and qs["v"] and qs["v"][0])
            path = parsed.path.lower()
            if has_list and not has_video:
                return True
            if "/playlist" in path and not has_video:
                return True
        except Exception:
            pass
        return False

    def set_subtitles_frame_visibility(self, visible):
        """Show or hide the subtitles controls while preserving their original position."""
        if visible:
            if not self.subs_frame.winfo_manager():
                self.subs_frame.pack(fill="x", pady=(0, 10), before=self.folder_frame)
        else:
            self.subs_frame.pack_forget()

    def _update_cached_thumbnail_base64(self, image):
        try:
            pil_img = getattr(image, "_light_image", None) or getattr(image, "_dark_image", None) or (image if hasattr(image, "save") else None)
            if pil_img is not None:
                import io, base64
                buf = io.BytesIO()
                if pil_img.mode in ("RGBA", "P"):
                    pil_img = pil_img.convert("RGB")
                pil_img.save(buf, format="JPEG", quality=85)
                b64 = base64.b64encode(buf.getvalue()).decode("ascii")
                self._cached_thumbnail_base64 = f"data:image/jpeg;base64,{b64}"
                self.app_state.update({"thumbnail": self._cached_thumbnail_base64})
                return
        except Exception as e:
            TECHNICAL_LOGGER.warning("Thumbnail base64 encoding failed | %s", e)
        self._cached_thumbnail_base64 = ""
        self.app_state.update({"thumbnail": ""})

    def show_thumbnail(self, image, analysis_id=None, remember=True):
        if analysis_id is not None and not self.is_current_analysis(analysis_id):
            return
        self.thumbnail_image = image
        self.thumbnail_label.configure(image=image, text="")
        if remember:
            self.static_thumbnail_image = image
            self.static_thumbnail_analysis_id = (
                self.analysis_id if analysis_id is None else analysis_id
            )
        self._update_cached_thumbnail_base64(image)

    def clear_thumbnail(self, text="No Preview Available", forget_saved=True):
        self.thumbnail_image = None
        self._thumbnail_text = str(text)
        self.thumbnail_label.configure(image=None, text=self._thumbnail_text)
        if forget_saved:
            self.static_thumbnail_image = None
            self.static_thumbnail_analysis_id = 0
            self.verified_snapshot_url = ""
            self.verified_snapshot_analysis_id = 0
        self._cached_thumbnail_base64 = ""
        self.app_state.update({"thumbnail": ""})

    def restore_static_thumbnail(self, fallback_text="No Preview Available"):
        image = self.static_thumbnail_image
        if image is not None and self.static_thumbnail_analysis_id == self.analysis_id:
            self.show_thumbnail(image, self.analysis_id, remember=False)
            return True
        self.clear_thumbnail(fallback_text, forget_saved=False)
        return False

    def schedule_analysis_ui(self, analysis_id, callback):
        """تنفيذ تحديث واجهة فقط إذا بقي التحليل الذي أنشأه هو الحالي."""
        def guarded_callback():
            if self.is_current_analysis(analysis_id):
                callback()
        self.window.after(0, guarded_callback)

    def register_analysis_process(self, analysis_id, process):
        if not process:
            return False
        with self.analysis_process_lock:
            active = self.is_current_analysis(analysis_id)
            if active:
                self.analysis_processes.setdefault(analysis_id, set()).add(process)
        if not active:
            self.terminate_process_safely(process)
        return active

    def unregister_analysis_process(self, analysis_id, process):
        with self.analysis_process_lock:
            processes = self.analysis_processes.get(analysis_id)
            if processes is not None:
                processes.discard(process)
                if not processes:
                    self.analysis_processes.pop(analysis_id, None)

    def cancel_analysis_processes(self, invalidate=False):
        if invalidate:
            with self.state_lock:
                self.analysis_id += 1
                if self.state == "ANALYZING":
                    self.state = "IDLE"
        with self.analysis_process_lock:
            processes = {
                process
                for operation_processes in self.analysis_processes.values()
                for process in operation_processes
            }
            self.analysis_processes.clear()
        for process in processes:
            self.terminate_process_safely(process)


    def is_current_analysis(self, analysis_id):
        with self.state_lock:
            return analysis_id == self.analysis_id

    def store_analysis_video_info(self, analysis_id, url, video_info):
        """Store analyzed media facts only while both analysis ID and URL match."""
        with self.state_lock:
            if (
                analysis_id != self.analysis_id
                or str(url or "").strip() != self.current_analysis_url
            ):
                return False
            self.video_info = video_info
            return True

    def finish_analysis(self, analysis_id):
        with self.state_lock:
            if analysis_id != self.analysis_id:
                return False
            self.state = "IDLE"
            return True

    def on_url_change(self, event=None):
        url = self.url_entry.get().strip()
        cancel_stale_analysis = False
        with self.state_lock:
            if url != self.current_analysis_url:
                self.is_direct_media = False
                self.direct_video_url = None
            if self.current_analysis_url and url != self.current_analysis_url:
                self.analysis_id += 1
                if self.state == "ANALYZING":
                    self.state = "IDLE"
                self.current_analysis_url = ""
                self.video_info = None
                self.manifest_duration_url = ""
                self.manifest_duration_seconds = 0.0
                cancel_stale_analysis = True
            is_idle = self.state == "IDLE"
        if cancel_stale_analysis:
            self.available_sub_languages = []
            if hasattr(self, "refresh_subtitle_language_options"):
                self.refresh_subtitle_language_options()
            self.cancel_analysis_processes()
            self.close_preview(clear_snapshot=True)
        elif not url and getattr(self, "available_sub_languages", None):
            self.available_sub_languages = []
            if hasattr(self, "refresh_subtitle_language_options"):
                self.refresh_subtitle_language_options()
        self.web_preview_video_url = ""
        self.web_preview_audio_url = ""
        self.web_preview_active = False
        self.web_preview_muted = False
        if is_idle:
            self.analyze_btn.configure(state="normal")
            self.set_status("Ready", "ready")
        if (
            not self.applying_browser_capture
            and self.browser_capture_url
            and url != self.browser_capture_url
        ):
            self.clear_browser_capture_context()
        has_analyzed_subs_for_url = bool(
            url
            and url == self.current_analysis_url
            and getattr(self, "available_sub_languages", None)
        )
        self.set_subtitles_frame_visibility(
            bool(url and (self.is_youtube_url(url) or has_analyzed_subs_for_url))
        )
        if is_idle and '.m3u8' in url.lower():
            self.set_status(
                "m3u8 link detected • preview and information are limited",
                "warning",
            )







    # -------------------- دوال جلب المعلومات --------------------
    def get_video_info_json(self, url, request_args=None, analysis_id=None):
        cmd = [self.get_ytdlp_executable(), "--dump-json", "--no-playlist", "--no-progress", "--quiet"]
        if request_args:
            cmd.extend(request_args)
        cmd.append(url)
        flags = get_platform_flags()
        process = None
        try:
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding='utf-8',
                errors='replace',
                **flags
            )
            if analysis_id is not None and not self.register_analysis_process(
                analysis_id, process
            ):
                raise RuntimeError("Analysis was superseded by a newer request")
            try:
                stdout, stderr = process.communicate(timeout=30)
            except subprocess.TimeoutExpired:
                self.terminate_process_safely(process, timeout=0.5)
                raise RuntimeError("Media information request timed out")
            if process.returncode != 0:
                err_text = stderr.strip()
                err_lower = err_text.lower()
                if "drm protected" in err_lower or "this video is drm" in err_lower or "unsupported drm" in err_lower:
                    raise RuntimeError("⚠️ This content is DRM protected and cannot be downloaded.")
                raise Exception(f"yt-dlp error: {err_text}")
            try:
                return json.loads(stdout)
            except Exception:
                for line in stdout.splitlines():
                    line = line.strip()
                    if line:
                        try:
                            return json.loads(line)
                        except Exception:
                            continue
                raise Exception("Failed to parse JSON")
        finally:
            if analysis_id is not None and process is not None:
                self.unregister_analysis_process(analysis_id, process)

    @staticmethod
    def estimate_format_size_bytes(format_data, duration_seconds):
        """تقدير حجم مسار واحد من حجمه المعلن أو من معدل البيانات ومدته."""
        if not isinstance(format_data, dict) or not duration_seconds:
            return 0
        declared_size = format_data.get("filesize") or format_data.get("filesize_approx")
        if declared_size:
            try:
                return float(declared_size)
            except (TypeError, ValueError):
                return 0

        bitrate_kbps = format_data.get("tbr") or format_data.get("vbr") or format_data.get("abr")
        if not bitrate_kbps:
            bandwidth = format_data.get("bandwidth")
            if bandwidth:
                try:
                    bitrate_kbps = float(bandwidth) / 1000
                except (TypeError, ValueError):
                    bitrate_kbps = 0
        try:
            return float(bitrate_kbps or 0) * 1000 * float(duration_seconds) / 8
        except (TypeError, ValueError):
            return 0

    def estimate_media_size_bytes(self, data, duration_seconds=0):
        """حساب حجم تقريبي للمسارات الافتراضية قبل بدء التنزيل."""
        if not isinstance(data, dict):
            return 0
        try:
            duration = float(data.get("duration") or duration_seconds or 0)
        except (TypeError, ValueError):
            duration = 0
        if duration <= 0:
            return 0

        declared_size = data.get("filesize") or data.get("filesize_approx")
        if declared_size:
            try:
                return float(declared_size)
            except (TypeError, ValueError):
                pass

        formats = data.get("formats") or []
        video_only = [
            item for item in formats
            if item.get("vcodec") not in (None, "none")
            and item.get("acodec") in (None, "none")
            and item.get("height")
        ]
        video_with_audio = [
            item for item in formats
            if item.get("vcodec") not in (None, "none") and item.get("height")
        ]
        video_candidates = video_only or video_with_audio
        if not video_candidates:
            return 0

        video = max(
            video_candidates,
            key=lambda item: (
                item.get("height") or 0,
                item.get("fps") or 0,
                item.get("tbr") or item.get("vbr") or 0,
            ),
        )
        total_size = self.estimate_format_size_bytes(video, duration)
        if not total_size:
            return 0

        # إذا كان مسار الفيديو لا يحمل صوتاً، نضيف أفضل مسار صوت مستقل كما يفعل التنزيل.
        if video.get("acodec") in (None, "none"):
            audio_candidates = [
                item for item in formats
                if item.get("acodec") not in (None, "none")
                and item.get("vcodec") in (None, "none")
            ]
            if audio_candidates:
                audio = max(
                    audio_candidates,
                    key=lambda item: (item.get("abr") or item.get("tbr") or 0, item.get("asr") or 0),
                )
                audio_size = self.estimate_format_size_bytes(audio, duration)
                if audio_size:
                    total_size += audio_size
        return total_size

    def start_manifest_size_estimate(self, url, analysis_id, request_args, duration_seconds):
        """يجلب تقدير الحجم في الخلفية كي لا يبطئ تحليل رابط البث."""
        def estimate():
            try:
                data = self.get_video_info_json(url, request_args, analysis_id)
                detected_duration = extract_media_duration_seconds(
                    {
                        "format": {"duration": data.get("duration")},
                        "streams": data.get("formats", []),
                    },
                    duration_seconds,
                )
                recovery_media_expectation = (
                    extract_recovery_media_expectation(
                        data,
                        detected_duration or duration_seconds,
                    )
                )
                if detected_duration or recovery_media_expectation is not None:
                    with self.state_lock:
                        if (
                            analysis_id != self.analysis_id
                            or self.current_analysis_url != url
                        ):
                            return
                        media_info, safe_duration = (
                            self.merge_manifest_media_facts(
                                self.video_info,
                                url,
                                self.manifest_duration_url,
                                self.manifest_duration_seconds,
                                detected_duration,
                                duration_seconds,
                                recovery_media_expectation,
                            )
                        )
                        if safe_duration:
                            self.manifest_duration_url = url
                            self.manifest_duration_seconds = safe_duration
                        self.video_info = media_info
                size_bytes = self.estimate_media_size_bytes(
                    data,
                    detected_duration or duration_seconds,
                )
                if not size_bytes or not self.is_current_analysis(analysis_id):
                    return
                size_text = self.format_file_size(size_bytes)
                self.schedule_analysis_ui(
                    analysis_id,
                    lambda: self.info_size_label.configure(text=f"Approx. Size: {size_text}"),
                )
                self.log_message(f"📦 Estimated stream size: {size_text}")
            except Exception:
                # لا نجعل التقدير الإضافي يؤثر على التحليل أو التنزيل عند رفض مصدر ما.
                return

        threading.Thread(target=estimate, daemon=True).start()

    def get_formats_json(self, url, request_args=None, analysis_id=None):
        video_list = []
        audio_list = []
        try:
            cmd = [self.get_ytdlp_executable(), "-J", "--flat-playlist", "--no-progress", "--quiet"]
            if hasattr(self, "is_pure_playlist_url") and not self.is_pure_playlist_url(url):
                cmd.append("--no-playlist")
            if request_args:
                cmd.extend(request_args)
            cmd.append(url)
            flags = get_platform_flags()
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding='utf-8',
                errors='replace',
                **flags
            )
            if analysis_id is not None and not self.register_analysis_process(
                analysis_id, process
            ):
                return [], []
            try:
                stdout, stderr = process.communicate(timeout=30)
            except subprocess.TimeoutExpired:
                self.terminate_process_safely(process, timeout=0.5)
                return [], []
            finally:
                if analysis_id is not None:
                    self.unregister_analysis_process(analysis_id, process)
            if process.returncode != 0:
                return [], []
            data = json.loads(stdout)
            if 'entries' in data and data['entries']:
                video_data = data['entries'][0]
                if 'formats' in video_data:
                    formats = video_data['formats']
                else:
                    return [], []
            else:
                if 'formats' in data:
                    formats = data['formats']
                else:
                    return [], []

            self.video_only_format_ids = getattr(self, "video_only_format_ids", set())
            video_entries = {}
            audio_entries = []
            seen_audio_ids = set()
            muxed_audio_candidates = []

            for fmt in formats:
                format_id = str(fmt.get('format_id', '')).strip()
                if not format_id:
                    continue
                vcodec = str(fmt.get('vcodec') or 'none').strip()
                acodec = str(fmt.get('acodec') or 'none').strip()
                height = int(fmt.get('height') or 0)
                width = int(fmt.get('width') or 0)
                ext = str(fmt.get('ext') or '').strip()
                filesize = fmt.get('filesize') or fmt.get('filesize_approx') or 0
                tbr = fmt.get('tbr') or 0
                vbr = fmt.get('vbr') or 0
                abr = fmt.get('abr') or 0
                bitrate = abr or tbr or vbr or 0
                v_bitrate = vbr or tbr or 0
                format_note = str(fmt.get('format_note') or '')
                language = str(fmt.get('language') or '').strip()

                if (
                    ext.lower() == 'mhtml'
                    or 'sb' in format_id.lower()
                    or 'mhtml' in format_note.lower()
                    or 'storyboard' in format_note.lower()
                ):
                    continue

                if vcodec.lower() != 'none' and (height >= 100 or width >= 100):
                    has_audio = acodec.lower() not in ('none', '')
                    if not has_audio:
                        self.video_only_format_ids.add(format_id)
                    else:
                        ac_short = acodec.split('.')[0].upper() if acodec.lower() != 'unknown' else 'AAC'
                        muxed_audio_candidates.append((ac_short, float(abr or tbr or 0)))

                    size_str = ""
                    if filesize and filesize > 0:
                        if filesize < 1024 ** 2:
                            size_str = f" ({filesize / 1024:.2f}KB)"
                        elif filesize < 1024 ** 3:
                            size_str = f" ({filesize / (1024 ** 2):.2f}MB)"
                        else:
                            size_str = f" ({filesize / (1024 ** 3):.2f}GB)"
                    elif v_bitrate and v_bitrate > 0:
                        if v_bitrate >= 1000:
                            size_str = f" ({v_bitrate / 1000:.1f}Mbps)"
                        else:
                            size_str = f" ({int(round(v_bitrate))}kbps)"

                    vcodec_short = vcodec.split('.')[0].upper() if vcodec.lower() not in ('none', 'unknown', '') else ""
                    acodec_short = acodec.split('.')[0].upper() if acodec.lower() not in ('none', 'unknown', '') else ""
                    codec_str = ""
                    if vcodec_short:
                        codec_str = f" [{vcodec_short}+{acodec_short}]" if (has_audio and acodec_short) else f" [{vcodec_short}]"
                    res_str = f"{height}p" if height else f"{width}w"
                    ext_str = f" {ext.upper()}" if ext else ""
                    desc = f"{format_id}: {res_str}{ext_str}{codec_str}{size_str}"
                    dedupe_key = (height or width, ext.upper(), vcodec_short, has_audio)
                    sort_score = (height or width, 1 if has_audio else 0, float(v_bitrate or 0), float(filesize or 0))
                    if dedupe_key not in video_entries or sort_score > video_entries[dedupe_key][0]:
                        video_entries[dedupe_key] = (sort_score, desc)

                elif vcodec.lower() in ('none', '') and acodec.lower() not in ('none', ''):
                    if format_id in seen_audio_ids:
                        continue
                    seen_audio_ids.add(format_id)
                    size_str = ""
                    if filesize and filesize > 0:
                        if filesize < 1024 ** 2:
                            size_str = f" ({filesize / 1024:.2f}KB)"
                        elif filesize < 1024 ** 3:
                            size_str = f" ({filesize / (1024 ** 2):.2f}MB)"
                        else:
                            size_str = f" ({filesize / (1024 ** 3):.2f}GB)"
                    codec_short = acodec.split('.')[0].upper() if acodec.lower() != 'unknown' else (ext.upper() or 'AUDIO')
                    bit_str = f" {int(round(bitrate))}kbps" if bitrate else ""
                    ext_str = f" {ext.upper()}" if ext else ""
                    lang_str = f" [{language}]" if language and language.lower() not in ('und', 'none', 'unknown') else ""
                    desc = f"{format_id}: {codec_short}{bit_str}{ext_str}{lang_str}{size_str}"
                    pref_score = float(fmt.get('preference') or fmt.get('language_preference') or 0)
                    audio_entries.append((float(bitrate or 0), float(filesize or 0), pref_score, desc))

            for _, desc in sorted(video_entries.values(), key=lambda item: item[0], reverse=True):
                video_list.append(desc)

            audio_entries.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
            audio_list = [item[3] for item in audio_entries]

            if not audio_list and (video_list or muxed_audio_candidates):
                if muxed_audio_candidates:
                    muxed_audio_candidates.sort(key=lambda item: item[1], reverse=True)
                    best_acodec, best_abr = muxed_audio_candidates[0]
                    abr_str = f" {int(round(best_abr))}kbps" if best_abr > 0 else ""
                    audio_list.append(f"extract_copy: {best_acodec}{abr_str} (Original Audio)")
                else:
                    audio_list.append("extract_copy: Original Audio Stream")
                audio_list.extend([
                    "extract_m4a: M4A (AAC Audio)",
                    "extract_mp3: MP3 (High Quality Audio)",
                    "extract_opus: OPUS Audio",
                    "extract_wav: WAV (Lossless PCM)",
                ])

            return video_list, audio_list
        except Exception as e:
            self.log_message(f"Error in get_formats_json: {str(e)}")
            return [], []

    # -------------------- دوال التحليل (المعدلة) --------------------
    def analyze_video_info(self):
        # أي عمليات مساعدة متبقية من تحليل مكتمل لا يجوز أن تتداخل مع الرابط الجديد.
        self.cancel_analysis_processes()
        with self.state_lock:
            if self.state not in ("IDLE",):
                self.notify_user("Cannot analyze while another task is running.", "warning", "Analyze")
                return
            self.state = "ANALYZING"
            self.analysis_id += 1
            analysis_id = self.analysis_id

        url = self.url_entry.get().strip()
        if not url:
            self.notify_user("Please enter a video URL.", "warning", "Analyze")
            self.finish_analysis(analysis_id)
            return

        if self.is_pure_playlist_url(url):
            self.finish_analysis(analysis_id)
            self.open_playlist_dialog()
            return
        with self.state_lock:
            if analysis_id != self.analysis_id:
                return
            self.current_analysis_url = url
            self.video_info = None
            self.manifest_duration_url = ""
            self.manifest_duration_seconds = 0.0

        referer = self.referer_entry.get().strip() if self.use_referer_var.get() else ""
        try:
            request_args = self.build_ytdlp_request_args(referer)
        except ValueError as error:
            self.notify_user(str(error), "warning", "Headers")
            self.finish_analysis(analysis_id)
            return
        self.set_status("Analyzing video information...", "analysis")
        self.info_frame.pack(fill="x", pady=15, before=self.log_text)

        self.close_preview()
        self.clear_thumbnail("Loading preview...")
        self.info_title_label.configure(text="Title: --")
        self.info_duration_label.configure(text="Duration: --")
        self.info_resolution_label.configure(text="Resolution: --")
        self.info_size_label.configure(text="Approx. Size: --")
        self.info_format_label.configure(text="Format: --")

        self.video_format_option.configure(values=["Scanning stream qualities..."], state="disabled")
        self.video_format_var.set("Scanning stream qualities...")
        self.audio_format_option.configure(values=["Scanning audio tracks..."], state="disabled")
        self.audio_format_var.set("Scanning audio tracks...")
        self.download_video_btn.configure(state="disabled")
        self.download_audio_btn.configure(state="disabled")

        self.download_btn.configure(state="disabled")
        self.analyze_btn.configure(state="disabled")
        captured_ct = (
            str(getattr(self, "browser_capture_content_type", "") or "").lower()
            if url == getattr(self, "browser_capture_url", "")
            else ""
        )
        self.is_m3u8 = self.is_m3u8_stream_url(url) or ("mpegurl" in captured_ct)
        self.is_manifest_stream = self.is_manifest_stream_url(url) or self.is_m3u8 or ("dash+xml" in captured_ct)
        self.is_direct_media = False
        self.direct_video_url = None
        self.direct_formats_inspected = False
        for map_attr in ("m3u8_variant_urls", "m3u8_audio_urls", "m3u8_variant_heights", "video_only_format_ids"):
            if hasattr(self, map_attr):
                getattr(self, map_attr).clear()
        is_youtube = self.is_youtube_url(url)

            # ---- تفعيل زر Live لجميع الروابط ----
        self.live_preview_btn.configure(state="normal")

        # تظهر خيارات الترجمة تلقائياً لروابط يوتيوب، أو بعد التحليل إذا اكتُشفت ترجمات.
        self.available_sub_languages = []
        if hasattr(self, "refresh_subtitle_language_options"):
            self.refresh_subtitle_language_options()
        self.set_subtitles_frame_visibility(is_youtube)

        if is_torrent_source(url):
            self.analyze_torrent_source(url, analysis_id)
        elif self.is_m3u8:
            self.analyze_m3u8(url, analysis_id, referer, request_args)
        else:
            # روابط MPD تمر بالتحليل المعتاد للصيغ، لكن صورتها يجب أن تؤخذ من الفيديو نفسه.
            if self.is_manifest_stream and not self.is_drm_protected_stream_url(url):
                self.start_stream_snapshot(url, analysis_id, referer, "MPD")
            self.analyze_normal(url, analysis_id, request_args, referer)

    def analyze_torrent_source(self, source, analysis_id):
        self.live_preview_btn.configure(state="disabled")
        self.video_format_option.configure(values=["Full Torrent / Magnet Content"], state="disabled")
        self.video_format_var.set("Full Torrent / Magnet Content")
        self.audio_format_option.configure(values=["Not applicable (Torrent)"], state="disabled")
        self.audio_format_var.set("Not applicable (Torrent)")
        self.download_video_btn.configure(state="disabled")
        self.download_audio_btn.configure(state="disabled")

        def worker():
            aria2_bin = self.find_executable("aria2c") or "aria2c"
            info = inspect_torrent_source(aria2_bin, source)
            title = info.get("title") or "Torrent Download"
            is_mag = info.get("kind") == "magnet"
            kind_label = "Magnet Link (P2P / DHT / PEX)" if is_mag else "BitTorrent Package (.torrent)"
            file_count = int(info.get("file_count") or 0)
            files_text = f"{file_count} file(s)" if file_count > 0 else "P2P Swarm Metadata"
            size_text = info.get("total_size_str") or "--"
            files_list = info.get("files") or []

            def apply_ui():
                self.video_info = {"title": title, "is_torrent": True}
                self.clear_thumbnail("BitTorrent / Magnet P2P")
                self.info_title_label.configure(text=f"Title: {title}")
                self.info_duration_label.configure(text=f"Files: {files_text}")
                self.info_resolution_label.configure(text="Transport: P2P (DHT + PEX + Trackers)")
                self.info_size_label.configure(text=f"Approx. Size: {size_text}")
                self.info_format_label.configure(text=f"Format: {kind_label}")
                self.download_video_btn.configure(state="normal")
                self.download_btn.configure(state="normal")
                self.log_message(f"🧲 Analyzed {kind_label}: {title} | Size: {size_text}")
                for item in files_list[:10]:
                    self.log_message(f"   • [{item.get('index')}] {item.get('path')} ({item.get('size')})")
                if len(files_list) > 10:
                    self.log_message(f"   • ... and {len(files_list) - 10} more file(s)")
                self.finish_analysis(analysis_id)
                self.analyze_btn.configure(state="normal")
                self.set_status("Torrent ready to download", "ready")

            self.schedule_analysis_ui(analysis_id, apply_ui)

        threading.Thread(target=worker, daemon=True).start()

    # -------------------- تحليل m3u8 --------------------
    def analyze_m3u8(self, url, analysis_id, referer, request_args):
        self.web_preview_video_url = ""
        self.web_preview_audio_url = ""
        self.web_preview_active = False
        self.web_preview_muted = False
        # تفعيل الخيارات في الواجهة مع قيم أولية لحين فحص الجودات المتوفرة
        self.video_format_option.configure(values=["Scanning stream qualities..."])
        self.video_format_var.set("Scanning stream qualities...")
        self.audio_format_option.configure(values=["Scanning audio tracks..."])
        self.audio_format_var.set("Scanning audio tracks...")
        self.video_format_option.configure(state="disabled")
        self.audio_format_option.configure(state="disabled")
        self.download_video_btn.configure(state="disabled")
        self.download_audio_btn.configure(state="disabled")

        # بدء اللقطة فوراً وبشكل مستقل، حتى لا تؤخر جاهزية التحليل.
        self.start_stream_snapshot(url, analysis_id, referer, "m3u8")

        def fetch_m3u8_info():
            process = None
            analysis_failed = False
            drm_detected = False
            forbidden_403 = False
            m3u8_formatted_list = []
            try:
                self.log_message(f"🔍 Analyzing m3u8 stream: {url}")

                # ---- 1. فحص مباشر للملف الرئيسي (Master Playlist) واكتشاف الجودات والتشفير ----
                m3u8_video_formats = []
                m3u8_audio_formats = []
                self.m3u8_variant_urls = getattr(self, "m3u8_variant_urls", {})
                self.m3u8_audio_urls = getattr(self, "m3u8_audio_urls", {})
                self.m3u8_variant_heights = getattr(self, "m3u8_variant_heights", {})
                self.video_only_format_ids = getattr(self, "video_only_format_ids", set())
                self.m3u8_variant_urls.clear()
                self.m3u8_audio_urls.clear()
                self.m3u8_variant_heights.clear()
                try:
                    headers = self.get_browser_capture_http_headers(referer)
                    headers.update(self.get_headers_from_ytdlp_args(request_args))
                    resp = requests.get(url, headers=headers, timeout=8)
                    if resp.status_code == 403:
                        forbidden_403 = True
                    if resp.status_code == 200:
                        m3u8_text = resp.text
                        if self.is_drm_protected_stream_url(url, m3u8_text):
                            drm_detected = True
                            self.log_message("⚠️ Warning: Stream uses DRM encryption (SAMPLE-AES / Widevine).")
                            self.schedule_analysis_ui(
                                analysis_id,
                                lambda: self.set_status("⚠️ This content is DRM protected and cannot be downloaded.", "warning")
                            )

                        lines = [l.strip() for l in m3u8_text.splitlines() if l.strip()]
                        parsed_audio_tracks = []
                        for line_idx, line in enumerate(lines):
                            if line.startswith("#EXT-X-MEDIA:") and "TYPE=AUDIO" in line.upper():
                                uri_match = re.search(r'URI="([^"]+)"', line, re.I)
                                if not uri_match:
                                    continue
                                audio_uri = uri_match.group(1).strip()
                                if not audio_uri:
                                    continue
                                full_audio_url = urljoin(url, audio_uri)
                                name_match = re.search(r'NAME="([^"]+)"', line, re.I)
                                group_match = re.search(r'GROUP-ID="([^"]+)"', line, re.I)
                                lang_match = re.search(r'LANGUAGE="([^"]+)"', line, re.I)
                                ch_match = re.search(r'CHANNELS="([^"]+)"', line, re.I)
                                is_default = 1 if re.search(r'\bDEFAULT=YES\b', line, re.I) else 0
                                is_autoselect = 1 if re.search(r'\bAUTOSELECT=YES\b', line, re.I) else 0
                                track_name = (
                                    (name_match.group(1).strip().strip("'\" ") if name_match else "")
                                    or (group_match.group(1).strip().strip("'\" ") if group_match else "")
                                    or "Audio Track"
                                )
                                lang_val = lang_match.group(1).strip().strip("'\" ") if lang_match else ""
                                ch_val = ch_match.group(1).strip().strip("'\" ") if ch_match else ""
                                lang_str = f" [{lang_val}]" if lang_val and lang_val.lower() not in ("und", "unknown") else ""
                                ch_str = f" {ch_val}ch" if ch_val else ""
                                parsed_audio_tracks.append((
                                    -is_default,
                                    -is_autoselect,
                                    line_idx,
                                    full_audio_url,
                                    f"{track_name}{ch_str}{lang_str} (HLS Audio)",
                                ))
                        parsed_audio_tracks.sort(key=lambda item: (item[0], item[1], item[2]))
                        for _, _, _, full_audio_url, label_suffix in parsed_audio_tracks:
                            aud_key = f"hls_audio_{len(m3u8_audio_formats) + 1}"
                            self.m3u8_audio_urls[aud_key] = full_audio_url
                            m3u8_audio_formats.append(f"{aud_key}: {label_suffix}")

                        for idx, line in enumerate(lines):
                            if line.startswith("#EXT-X-STREAM-INF:"):
                                inf = line[len("#EXT-X-STREAM-INF:"):]
                                res_match = re.search(r'RESOLUTION=(\d+)x(\d+)', inf, re.I)
                                bw_match = re.search(r'BANDWIDTH=(\d+)', inf, re.I)
                                codecs_match = re.search(r'CODECS="([^"]+)"', inf, re.I)
                                audio_group_match = re.search(r'AUDIO="([^"]+)"', inf, re.I)
                                height = int(res_match.group(2)) if res_match else 0
                                width = int(res_match.group(1)) if res_match else 0
                                bw = int(bw_match.group(1)) if bw_match else 0
                                codecs_raw = codecs_match.group(1).strip() if codecs_match else ""
                                if idx + 1 < len(lines):
                                    var_url = lines[idx + 1]
                                    if not var_url.startswith("#"):
                                        full_var_url = urljoin(url, var_url)
                                        bw_str = f"{bw/1000000:.1f}Mbps" if bw >= 1000000 else (f"{int(bw/1000)}kbps" if bw else "")
                                        base_key = f"hls_{height or (idx + 1)}"
                                        fmt_key = f"{base_key}_{len(m3u8_video_formats) + 1}" if base_key in self.m3u8_variant_urls else base_key
                                        codec_tags = []
                                        has_audio_codec = False
                                        for c_token in codecs_raw.split(","):
                                            c_low = c_token.strip().lower()
                                            if not c_low:
                                                continue
                                            if c_low.startswith(("avc1", "h264")):
                                                codec_tags.append("H264")
                                            elif c_low.startswith(("hev1", "hvc1", "hevc")):
                                                codec_tags.append("HEVC")
                                            elif c_low.startswith(("vp09", "vp9")):
                                                codec_tags.append("VP9")
                                            elif c_low.startswith("av01"):
                                                codec_tags.append("AV1")
                                            elif c_low.startswith("mp4a"):
                                                codec_tags.append("AAC")
                                                has_audio_codec = True
                                            elif c_low.startswith("ec-3"):
                                                codec_tags.append("EAC3")
                                                has_audio_codec = True
                                            elif c_low.startswith("ac-3"):
                                                codec_tags.append("AC3")
                                                has_audio_codec = True
                                            elif c_low.startswith("opus"):
                                                codec_tags.append("OPUS")
                                                has_audio_codec = True
                                        codec_str = f" [{'+'.join(codec_tags)}]" if codec_tags else ""
                                        bw_part = f" ({bw_str})" if bw_str else ""
                                        desc = f"{fmt_key}: {height}p{codec_str}{bw_part}" if height else f"{fmt_key}: Stream{codec_str}{bw_part}"
                                        self.m3u8_variant_urls[fmt_key] = full_var_url
                                        if height:
                                            self.m3u8_variant_heights[fmt_key] = height
                                        if (audio_group_match and m3u8_audio_formats) or (m3u8_audio_formats and not has_audio_codec) or (codecs_raw and not has_audio_codec):
                                            self.video_only_format_ids.add(fmt_key)
                                        m3u8_video_formats.append((height, bw, desc))
                except Exception as ex:
                    self.log_message(f"ℹ️ Direct M3U8 probe note: {str(ex)}")

                # إذا لم نجد جودات متعددة بالفحص المباشر، نحاول عبر yt-dlp
                if not m3u8_video_formats:
                    try:
                        y_video, y_audio = self.get_formats_json(url, request_args, analysis_id)
                        if y_video and y_video != ["No formats"]:
                            m3u8_formatted_list = y_video
                        else:
                            m3u8_formatted_list = []
                        if y_audio and not m3u8_audio_formats:
                            for aud_item in y_audio:
                                if not aud_item.startswith("extract_"):
                                    m3u8_audio_formats.append(aud_item)
                    except Exception:
                        m3u8_formatted_list = []
                else:
                    m3u8_video_formats.sort(key=lambda x: (x[0], x[1]), reverse=True)
                    m3u8_formatted_list = [item[2] for item in m3u8_video_formats]

                cmd = [
                    "ffprobe", "-v", "quiet", "-rw_timeout", "15000000",
                    *self.get_ffmpeg_stream_request_args(
                        referer,
                        allow_unusual_hls_segments=True,
                    ),
                    "-print_format", "json", "-show_format", "-show_streams", url,
                ]
                flags = get_platform_flags()
                process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace', **flags)
                if not self.register_analysis_process(analysis_id, process):
                    return
                try:
                    stdout, _ = process.communicate(timeout=15)
                except subprocess.TimeoutExpired:
                    self.terminate_process_safely(process, timeout=0.5)
                    stdout = ""
                    self.log_message("⚠️ Stream inspection timed out; showing page metadata instead.")
                
                page_metadata = self.get_browser_capture_metadata(url)
                raw_title = page_metadata.get("title", "").strip()
                title = raw_title or "m3u8 Stream"
                metadata_duration = self.parse_iso_duration(page_metadata.get("duration", ""))
                detected_duration = float(metadata_duration or 0)
                recovery_media_expectation = None
                resolution = "N/A"
                size_str = "Unavailable before download"
                format_str = "Source: M3U8 (DRM 🔒)" if drm_detected else "Source: M3U8 | Output: MP4"
                
                if process.returncode == 0 and stdout:
                    try:
                        data = json.loads(stdout)
                        detected_duration = extract_media_duration_seconds(
                            data,
                            detected_duration,
                        )
                        recovery_media_expectation = (
                            extract_recovery_media_expectation(
                                data,
                                detected_duration,
                            )
                        )
                        if 'streams' in data:
                            video_streams = [s for s in data['streams'] if s.get('codec_type') == 'video']
                            audio_streams = [s for s in data['streams'] if s.get('codec_type') == 'audio']
                            if video_streams:
                                best_v = max(
                                    video_streams,
                                    key=lambda s: int(s.get('width') or 0) * int(s.get('height') or 0),
                                )
                                resolution = f"{best_v.get('width', 0)}x{best_v.get('height', 0)}"
                                if not m3u8_formatted_list:
                                    for v_idx, vs in enumerate(video_streams):
                                        vh = int(vs.get('height') or 0)
                                        vc = str(vs.get('codec_name') or 'H264').upper()
                                        vbw = int(float(vs.get('bit_rate') or 0))
                                        bw_part = f" ({vbw / 1000000:.1f}Mbps)" if vbw >= 1000000 else (f" ({vbw // 1000}kbps)" if vbw > 0 else "")
                                        v_key = f"hls_{vh or (v_idx + 1)}"
                                        if v_key in self.m3u8_variant_urls:
                                            v_key = f"{v_key}_{v_idx + 1}"
                                        self.m3u8_variant_urls[v_key] = url
                                        v_desc = f"{v_key}: {vh}p [{vc}]{bw_part}" if vh else f"{v_key}: Stream [{vc}]{bw_part}"
                                        m3u8_formatted_list.append(v_desc)
                            for a_idx, a_stream in enumerate(audio_streams):
                                acodec = str(a_stream.get('codec_name') or 'AAC').upper()
                                try:
                                    abitrate = int(float(a_stream.get('bit_rate') or 0) / 1000)
                                except (TypeError, ValueError):
                                    abitrate = 0
                                try:
                                    asample = int(float(a_stream.get('sample_rate') or 0))
                                except (TypeError, ValueError):
                                    asample = 0
                                achannels = int(a_stream.get('channels') or 0)
                                tags = a_stream.get('tags') or {}
                                alang = str(tags.get('language') or tags.get('LANGUAGE') or '').strip()
                                bit_part = f" {abitrate}kbps" if abitrate > 0 else ""
                                sr_part = f" {asample // 1000}kHz" if asample >= 1000 else ""
                                ch_part = f" {achannels}ch" if achannels > 0 else ""
                                lang_part = f" [{alang}]" if alang and alang.lower() not in ('und', 'unknown') else ""
                                m3u8_audio_formats.append(
                                    f"extract_stream_{a_idx}: {acodec}{bit_part}{sr_part}{ch_part}{lang_part} (Original Audio)"
                                )
                    except Exception as error:
                        self.log_message(f"⚠️ Could not inspect stream metadata: {str(error)}")

                if not m3u8_audio_formats:
                    m3u8_audio_formats.append("extract_copy: Original Stream Audio")
                for std_audio in (
                    "extract_m4a: M4A (AAC Audio)",
                    "extract_mp3: MP3 (High Quality Audio)",
                    "extract_aac: AAC (Raw Audio)",
                    "extract_wav: WAV (Lossless PCM)",
                ):
                    if std_audio not in m3u8_audio_formats:
                        m3u8_audio_formats.append(std_audio)
                
                if not self.is_current_analysis(analysis_id):
                    return
                duration_seconds = int(round(detected_duration))
                duration = (
                    f"{duration_seconds // 60}m {duration_seconds % 60}s"
                    if duration_seconds else "Live / N/A"
                )
                if detected_duration or recovery_media_expectation is not None:
                    with self.state_lock:
                        if (
                            analysis_id != self.analysis_id
                            or self.current_analysis_url != url
                        ):
                            return
                        media_info = {"title": title}
                        if detected_duration:
                            media_info["duration"] = detected_duration
                            self.manifest_duration_url = url
                            self.manifest_duration_seconds = detected_duration
                        if recovery_media_expectation is not None:
                            media_info["recovery_media_expectation"] = (
                                recovery_media_expectation
                            )
                        self.video_info = media_info
                self.schedule_analysis_ui(analysis_id, lambda: self.info_title_label.configure(text=f"Title: {title}"))
                self.schedule_analysis_ui(analysis_id, lambda: self.info_duration_label.configure(text=f"Duration: {duration}"))
                self.schedule_analysis_ui(analysis_id, lambda: self.info_resolution_label.configure(text=f"Resolution: {resolution}"))
                self.schedule_analysis_ui(analysis_id, lambda: self.info_size_label.configure(text=f"Approx. Size: {size_str}"))
                self.schedule_analysis_ui(analysis_id, lambda: self.info_format_label.configure(text=f"Format: {format_str}"))
                
                def update_m3u8_dropdowns():
                    if m3u8_formatted_list:
                        self.video_format_option.configure(values=m3u8_formatted_list, state="normal")
                        self.video_format_var.set(m3u8_formatted_list[0])
                        self.download_video_btn.configure(state="normal")
                        self.log_message(f"✅ Discovered {len(m3u8_formatted_list)} M3U8 quality layer(s).")
                    else:
                        self.video_format_option.configure(values=["Combined stream"], state="normal")
                        self.video_format_var.set("Combined stream")
                        self.download_video_btn.configure(state="normal")
                    self.audio_format_option.configure(values=m3u8_audio_formats, state="normal")
                    self.audio_format_var.set(m3u8_audio_formats[0])
                    self.download_audio_btn.configure(state="normal")

                self.schedule_analysis_ui(analysis_id, update_m3u8_dropdowns)
                self.start_manifest_size_estimate(
                    url, analysis_id, request_args, detected_duration
                )
                
            except Exception as e:
                analysis_failed = True
                err_low = str(e).lower()
                if "403" in err_low and ("forbidden" in err_low or "http error 403" in err_low):
                    forbidden_403 = True
                self.log_message(f"❌ m3u8 analysis error: {str(e)}")
            finally:
                if process is not None:
                    self.unregister_analysis_process(analysis_id, process)
                if self.finish_analysis(analysis_id):
                    self.window.after(0, lambda: self.analyze_btn.configure(state="normal"))
                    self.window.after(0, lambda: self.download_btn.configure(state="normal"))
                    m3u8_403_blocked = (
                        forbidden_403
                        and not m3u8_formatted_list
                        and (analysis_failed or process is None or process.returncode != 0)
                    )
                    if drm_detected:
                        limited_message = "⚠️ This content is DRM protected and cannot be downloaded."
                        limited_kind = "warning"
                    elif m3u8_403_blocked:
                        limited_message = "⚠️ Access denied (HTTP 403) • Link expired or blocked — refresh page and recapture"
                        limited_kind = "error"
                    elif analysis_failed:
                        limited_message = "m3u8 analysis failed"
                        limited_kind = "error"
                    else:
                        limited_message = "m3u8 link • ready"
                        limited_kind = "warning"
                    self.window.after(
                        0,
                        lambda: self.set_status(limited_message, limited_kind),
                    )

        threading.Thread(target=fetch_m3u8_info, daemon=True).start()

    # -------------------- دالة التقاط صورة ثابتة --------------------
    def start_stream_snapshot(self, url, analysis_id, referer, stream_kind):
        if not self.is_current_analysis(analysis_id):
            return
        threading.Thread(
            target=self.capture_stream_snapshot,
            args=(url, analysis_id, referer, stream_kind),
            daemon=True,
        ).start()

    def start_direct_media_inspection(self, url, analysis_id, referer):
        """فحص ملف وسائط مباشر دون الاعتماد على صورة الصفحة أو محلل الصيغ العام."""
        def inspect():
            process = None
            try:
                cmd = [
                    "ffprobe", "-v", "error", "-rw_timeout", "20000000",
                    *self.get_ffmpeg_stream_request_args(referer),
                    "-print_format", "json",
                    "-show_entries", "format=duration,size,format_name,bit_rate:stream=index,codec_type,codec_name,profile,width,height,bit_rate,sample_rate,channels:stream_tags=language,title",
                    "-show_streams", "-show_format", url,
                ]
                process = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    **get_platform_flags(),
                )
                if not self.register_analysis_process(analysis_id, process):
                    return
                try:
                    stdout, stderr = process.communicate(timeout=20)
                except subprocess.TimeoutExpired:
                    self.terminate_process_safely(process, timeout=0.5)
                    self.log_message("⚠️ Direct-file metadata inspection timed out; download remains available.")
                    return
                if process.returncode != 0 or not stdout:
                    detail = stderr.strip() or "No media metadata returned."
                    TECHNICAL_LOGGER.warning("Direct media inspection failure | %s", detail)
                    self.log_message("⚠️ Direct-file metadata was unavailable; download remains available.")
                    return

                data = json.loads(stdout)
                media_format = data.get("format") or {}
                streams = data.get("streams") or []
                video_streams = [
                    stream for stream in streams
                    if stream.get("codec_type") == "video"
                ]
                audio_streams = [
                    stream for stream in streams
                    if stream.get("codec_type") == "audio"
                ]
                video_stream = video_streams[0] if video_streams else {}
                try:
                    duration_seconds = int(float(media_format.get("duration") or 0))
                except (TypeError, ValueError):
                    duration_seconds = 0
                try:
                    size_bytes = int(float(media_format.get("size") or 0))
                except (TypeError, ValueError):
                    size_bytes = 0

                if not self.is_current_analysis(analysis_id):
                    return
                if duration_seconds:
                    self.schedule_analysis_ui(
                        analysis_id,
                        lambda: self.info_duration_label.configure(
                            text=f"Duration: {duration_seconds // 60}m {duration_seconds % 60}s"
                        ),
                    )
                width = video_stream.get("width") or 0
                height = video_stream.get("height") or 0
                if width and height:
                    self.schedule_analysis_ui(
                        analysis_id,
                        lambda: self.info_resolution_label.configure(
                            text=f"Resolution: {width}x{height}"
                        ),
                    )
                if size_bytes:
                    self.schedule_analysis_ui(
                        analysis_id,
                        lambda: self.info_size_label.configure(
                            text=f"Approx. Size: {self.format_file_size(size_bytes)}"
                        ),
                    )

                ext_label = os.path.splitext(urlparse(url).path)[1].lstrip(".").upper() or "MP4"
                direct_video_formats = []
                for v_idx, vs in enumerate(video_streams):
                    vcodec = str(vs.get("codec_name") or "VIDEO").upper()
                    vh = int(vs.get("height") or 0)
                    vw = int(vs.get("width") or 0)
                    try:
                        vbw = int(float(vs.get("bit_rate") or media_format.get("bit_rate") or 0))
                    except (TypeError, ValueError):
                        vbw = 0
                    res_part = f"{vh}p " if vh else (f"{vw}x{vh} " if (vw and vh) else "")
                    bw_part = f" ({vbw / 1000000:.1f}Mbps)" if vbw >= 1000000 else (f" ({vbw // 1000}kbps)" if vbw > 0 else "")
                    sz_part = f" ({self.format_file_size(size_bytes)})" if size_bytes > 0 else ""
                    direct_video_formats.append(f"direct_video_{v_idx}: {res_part}{ext_label} [{vcodec}]{bw_part}{sz_part}")
                if not direct_video_formats:
                    sz_part = f" ({self.format_file_size(size_bytes)})" if size_bytes > 0 else ""
                    direct_video_formats.append(f"direct_video_0: Direct Video {ext_label}{sz_part}")

                direct_audio_formats = []
                for a_idx, a_stream in enumerate(audio_streams):
                    acodec = str(a_stream.get("codec_name") or "AUDIO").upper()
                    try:
                        abw = int(float(a_stream.get("bit_rate") or 0) / 1000)
                    except (TypeError, ValueError):
                        abw = 0
                    try:
                        asr = int(float(a_stream.get("sample_rate") or 0))
                    except (TypeError, ValueError):
                        asr = 0
                    ach = int(a_stream.get("channels") or 0)
                    tags = a_stream.get("tags") or {}
                    alang = str(tags.get("language") or tags.get("LANGUAGE") or "").strip()
                    bit_part = f" {abw}kbps" if abw > 0 else ""
                    sr_part = f" {asr // 1000}kHz" if asr >= 1000 else ""
                    ch_part = f" {ach}ch" if ach > 0 else ""
                    lang_part = f" [{alang}]" if alang and alang.lower() not in ("und", "unknown") else ""
                    direct_audio_formats.append(
                        f"extract_stream_{a_idx}: {acodec}{bit_part}{sr_part}{ch_part}{lang_part} (Original Audio)"
                    )
                if not direct_audio_formats:
                    direct_audio_formats.append("extract_copy: Original Audio Stream")
                for std_audio in (
                    "extract_m4a: M4A (AAC Audio)",
                    "extract_mp3: MP3 (High Quality Audio)",
                    "extract_opus: OPUS Audio",
                    "extract_wav: WAV (Lossless PCM)",
                ):
                    if std_audio not in direct_audio_formats:
                        direct_audio_formats.append(std_audio)

                def apply_direct_formats_ui():
                    self.direct_formats_inspected = True
                    self.video_format_option.configure(values=direct_video_formats, state="normal")
                    self.video_format_var.set(direct_video_formats[0])
                    self.audio_format_option.configure(values=direct_audio_formats, state="normal")
                    self.audio_format_var.set(direct_audio_formats[0])
                    self.download_video_btn.configure(state="normal")
                    self.download_audio_btn.configure(state="normal")

                self.schedule_analysis_ui(analysis_id, apply_direct_formats_ui)
                self.log_message("✅ Direct-file metadata inspected successfully.")
            except (OSError, subprocess.SubprocessError, ValueError, json.JSONDecodeError) as error:
                TECHNICAL_LOGGER.warning("Direct media inspection failure | %s", error)
                self.log_message("⚠️ Direct-file metadata inspection failed; download remains available.")
            finally:
                if process is not None:
                    self.unregister_analysis_process(analysis_id, process)

        threading.Thread(target=inspect, daemon=True).start()

    @staticmethod
    def is_nearly_black_snapshot(image):
        """عدم قبول شاشة سوداء خالصة، مع إبقاء المشاهد الداكنة الفعلية صالحة."""
        grayscale = image.convert("L").resize((64, 64))
        pixels = list(grayscale.get_flattened_data())
        return bool(pixels) and (sum(pixels) / len(pixels)) < 8 and max(pixels) < 28

    def capture_stream_snapshot(self, url, analysis_id, referer="", stream_kind="stream"):
        try:
            self.log_message(f"📸 Capturing a real frame near 20 seconds from {stream_kind}...")
            # نبدأ قرب الثانية العشرين لتجنب الشاشة السوداء في المقدمة. إذا رفض
            # المصدر نقطة البداية أو أعاد إطاراً أسود، نجرب نقطة قريبة واحدة فقط.
            snapshot_attempts = ((20, 25), (24, 12))
            image = None
            failure_details = []

            for attempt_index, (offset, timeout_seconds) in enumerate(snapshot_attempts):
                if not self.is_current_analysis(analysis_id):
                    return
                cmd = [
                    "ffmpeg", "-v", "error", "-rw_timeout", "20000000",
                    *self.get_ffmpeg_stream_request_args(
                        referer,
                        allow_unusual_hls_segments=(stream_kind.lower() == "m3u8"),
                    ),
                    "-ss", str(offset), "-i", url,
                    "-an", "-sn", "-dn", "-frames:v", "1", "-pix_fmt", "rgb24",
                    "-f", "image2pipe", "-vcodec", "png", "-",
                ]
                flags = get_platform_flags()
                process = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    **flags
                )
                if not self.register_analysis_process(analysis_id, process):
                    return
                try:
                    stdout_data, stderr_data = process.communicate(timeout=timeout_seconds)
                except subprocess.TimeoutExpired:
                    self.terminate_process_safely(process, timeout=0.5)
                    detail = f"Snapshot at {offset}s timed out after {timeout_seconds}s."
                    failure_details.append(detail)
                    TECHNICAL_LOGGER.warning("Stream snapshot failure | %s", detail)
                    if attempt_index + 1 < len(snapshot_attempts):
                        self.log_message(f"⚠️ {detail} Retrying a nearby frame.")
                        continue
                    break
                finally:
                    self.unregister_analysis_process(analysis_id, process)

                if not self.is_current_analysis(analysis_id):
                    return

                if process.returncode != 0 or not stdout_data:
                    full_error_text = stderr_data.decode("utf-8", errors="replace").strip()
                    full_error_text = full_error_text.replace("\r", " ").replace("\n", " ")
                    detail = full_error_text or "No frame data returned."
                    failure_details.append(f"{offset}s: {detail}")
                    # يُحفظ الخطأ كاملاً في السجل التقني بعد تنقية الرابط، بينما
                    # تبقى الواجهة مختصرة حتى لا تتحول إلى سطر طويل غير قابل للقراءة.
                    TECHNICAL_LOGGER.warning(
                        "Stream snapshot failure | offset=%ss | returncode=%s | %s",
                        offset, process.returncode, detail,
                    )
                    summary = detail[:180]
                    if attempt_index + 1 < len(snapshot_attempts):
                        self.log_message(
                            f"⚠️ Snapshot at {offset}s failed: {summary} Retrying a nearby frame."
                        )
                        continue
                    self.log_message(f"⚠️ Snapshot at {offset}s failed: {summary}")
                    break

                try:
                    candidate = Image.open(io.BytesIO(stdout_data))
                    candidate.load()
                    if not self.is_nearly_black_snapshot(candidate):
                        image = candidate
                        break
                    if attempt_index == 0:
                        self.log_message("⚠️ Frame at 20s was nearly black; trying 24s once.")
                        continue
                except Exception as error:
                    detail = f"Snapshot at {offset}s could not be decoded: {str(error)}"
                    failure_details.append(detail)
                    TECHNICAL_LOGGER.warning("Stream snapshot failure | %s", detail)
                    if attempt_index + 1 < len(snapshot_attempts):
                        self.log_message(f"⚠️ {detail} Retrying a nearby frame.")
                        continue
                    self.log_message(f"⚠️ {detail}")
                    break

                # لا نعيد محاولة ثانية إذا كان الإطار البديل أيضاً أسود.
                break

            if image is None:
                if self.is_current_analysis(analysis_id):
                    if failure_details:
                        TECHNICAL_LOGGER.info(
                            "Stream snapshot attempts exhausted | %s",
                            " | ".join(failure_details),
                        )
                    self.log_message("⚠️ No valid frame was available near 20 seconds.")
                    self.schedule_analysis_ui(
                        analysis_id,
                        lambda: self.clear_thumbnail(
                            "🎬 Snapshot unavailable\n(no valid frame near 20s)"
                        ),
                    )
                return

            try:
                target_width, target_height = 280, 210
                img = crop_and_resize_image(image, target_width, target_height)
                ctk_img = img

                if not self.is_current_analysis(analysis_id):
                    return
                self.verified_snapshot_url = url
                self.verified_snapshot_analysis_id = analysis_id
                self.schedule_analysis_ui(
                    analysis_id,
                    lambda image=ctk_img: self.show_thumbnail(image, analysis_id),
                )
                self.log_message("✅ Real video snapshot captured near 20 seconds.")

            except Exception as e:
                self.log_message(f"❌ Failed to process snapshot image: {str(e)}")
                if self.is_current_analysis(analysis_id):
                    self.schedule_analysis_ui(
                        analysis_id,
                        lambda: self.clear_thumbnail("🖼️ Snapshot error"),
                    )
        except Exception as e:
            self.log_message(f"❌ Snapshot error: {str(e)}")
            if self.is_current_analysis(analysis_id):
                self.schedule_analysis_ui(
                    analysis_id,
                    lambda: self.clear_thumbnail("❌ Snapshot failed"),
                )

    @staticmethod
    def _select_web_preview_streams(info_data):
        """Pick direct browser-playable video + audio URLs when single pre-merged preview fails."""
        if not isinstance(info_data, dict):
            return "", ""
        formats = info_data.get("formats") or []
        if not isinstance(formats, list) or not formats:
            return "", ""

        def _is_direct_http(fmt):
            proto = str(fmt.get("protocol") or "").lower()
            raw_url = str(fmt.get("url") or "").strip()
            if not raw_url.startswith(("http://", "https://")):
                return False
            return proto in ("http", "https", "")

        # 1. If a combined browser-playable video+audio format exists, prefer it directly.
        combined = []
        for fmt in formats:
            if not isinstance(fmt, dict) or not _is_direct_http(fmt):
                continue
            vc = str(fmt.get("vcodec") or "none").lower()
            ac = str(fmt.get("acodec") or "none").lower()
            ext = str(fmt.get("ext") or "").lower()
            if vc != "none" and ac != "none" and ext in ("mp4", "webm"):
                h = int(fmt.get("height") or 0)
                pref_ext = 2 if ext == "mp4" else 1
                pref_h = h if 0 < h <= 720 else (720 - abs(h - 720) // 10 if h > 720 else 0)
                combined.append((pref_ext, pref_h, fmt["url"].strip()))
        if combined:
            combined.sort(key=lambda x: (x[0], x[1]), reverse=True)
            return combined[0][2], ""

        # 2. Otherwise pick separate browser-playable video (<=720p H.264 MP4 preferred) + audio (M4A/AAC preferred).
        video_candidates = []
        audio_candidates = []
        for fmt in formats:
            if not isinstance(fmt, dict) or not _is_direct_http(fmt):
                continue
            vc = str(fmt.get("vcodec") or "none").lower()
            ac = str(fmt.get("acodec") or "none").lower()
            ext = str(fmt.get("ext") or "").lower()
            u = fmt["url"].strip()
            if vc != "none" and ac == "none" and ext in ("mp4", "webm"):
                h = int(fmt.get("height") or 0)
                codec_rank = 3 if (ext == "mp4" and vc.startswith(("avc1", "h264"))) else (
                    2 if vc.startswith(("vp9", "vp09")) else (1 if vc.startswith("av01") else 0)
                )
                in_preview_cap = 1 if 0 < h <= 720 else 0
                height_score = h if in_preview_cap else (-h if h > 0 else -99999)
                video_candidates.append((in_preview_cap, codec_rank, height_score, u))
            elif ac != "none" and vc == "none" and ext in ("m4a", "mp4", "webm", "opus"):
                codec_rank = 3 if (ext in ("m4a", "mp4") and ac.startswith(("mp4a", "aac"))) else (
                    2 if ac.startswith("opus") else 1
                )
                abr = float(fmt.get("abr") or fmt.get("tbr") or 0.0)
                abr_score = abr if abr <= 160 else (160.0 - (abr - 160.0) * 0.01)
                audio_candidates.append((codec_rank, abr_score, u))

        if not video_candidates:
            return "", ""
        video_candidates.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
        best_video_url = video_candidates[0][3]
        best_audio_url = ""
        if audio_candidates:
            audio_candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
            best_audio_url = audio_candidates[0][2]
        return best_video_url, best_audio_url

    # -------------------- تحليل الروابط العادية (المعدلة) --------------------
    def analyze_normal(self, url, analysis_id, request_args, referer=""):
        self.web_preview_video_url = ""
        self.web_preview_audio_url = ""
        self.web_preview_active = False
        self.web_preview_muted = False
        def fetch_info():
            analysis_failed = False
            drm_detected = False
            forbidden_403 = False
            try:
                if self.is_drm_protected_stream_url(url):
                    drm_detected = True
                elif self.is_mpd_stream_url(url) and requests is not None:
                    try:
                        mpd_headers = self.get_browser_capture_http_headers(referer)
                        mpd_headers.update(self.get_headers_from_ytdlp_args(request_args))
                        mpd_resp = requests.get(url, headers=mpd_headers, timeout=6)
                        if mpd_resp.status_code == 200 and self.is_drm_protected_stream_url(url, mpd_resp.text):
                            drm_detected = True
                    except Exception:
                        pass

                if drm_detected:
                    self.log_message("⚠️ Warning: Stream uses DRM encryption (Widevine / CENC / PlayReady).")
                    fmt_text = "Format: Source: MPD (DRM 🔒)" if self.is_mpd_stream_url(url) else "Format: DRM 🔒"
                    def apply_drm_ui():
                        self.info_format_label.configure(text=fmt_text)
                        self.clear_thumbnail("🔒 DRM Protected\n(cannot be downloaded)")
                        self.video_format_option.configure(values=["DRM protected"], state="disabled")
                        self.video_format_var.set("DRM protected")
                        self.audio_format_option.configure(values=["DRM protected"], state="disabled")
                        self.audio_format_var.set("DRM protected")
                        self.download_video_btn.configure(state="disabled")
                        self.download_audio_btn.configure(state="disabled")
                    self.schedule_analysis_ui(analysis_id, apply_drm_ui)
                    return

                # جلب معلومات الفيديو
                data = self.get_video_info_json(url, request_args, analysis_id)
                if not self.store_analysis_video_info(
                    analysis_id,
                    url,
                    data,
                ):
                    return
                page_metadata = self.get_browser_capture_metadata(url)
                raw_title = page_metadata.get('title') or data.get('title', 'N/A')
                title = str(raw_title)
                duration = data.get('duration', 0) or self.parse_iso_duration(page_metadata.get('duration', ''))
                dur_sec = int(round(float(duration))) if duration else 0
                dur_str = f"{dur_sec//60}m {dur_sec%60}s" if dur_sec else "N/A"
                resolution = "N/A"
                ext = "N/A" # وضع قيمة افتراضية للصيغة في حال لم يجدها
                if 'formats' in data:
                    # تصفية الصيغ التي تحتوي على فيديو فقط ولها أبعاد معلومة
                    video_only_formats = [f for f in data['formats'] if f.get('vcodec') != 'none' and f.get('height')]
                    if video_only_formats:
                        # اختيار الصيغة التي تمتلك أعلى ارتفاع (أعلى جودة)
                        best_format = max(video_only_formats, key=lambda f: f.get('height'))
                        resolution = f"{best_format.get('width', '?')}x{best_format.get('height')}"
                        # جلب امتداد/صيغة أفضل جودة للفيديو الأصلي وتحويلها لأحرف كبيرة
                        ext = best_format.get('ext', 'N/A').upper()
                size_bytes = data.get('filesize') or data.get('filesize_approx', 0)
                if not size_bytes:
                    size_bytes = self.estimate_media_size_bytes(data, duration)
                if size_bytes:
                    one_gb = 1024 ** 3
                    if size_bytes < one_gb:
                        # يعرض بالميجابايت كرقم صحيح بدون فاصلة عشرية إذا كان أقل من 1 جيجا
                        size_str = f"{int(size_bytes / (1024**2))} MB"
                    else:
                        # يعرض بالجيجابايت
                        gb_value = size_bytes / one_gb
                        if gb_value.is_integer():
                            # إذا كان الرقم صحيح تماماً (مثل 1 جيجا بالضبط)
                            size_str = f"{int(gb_value)} GB"
                        else:
                            # إذا كان هناك كسر عشري يعرض بـ 3 خانات دقيقة (مثل 1.480 GB)
                            size_str = f"{gb_value:.3f} GB"
                else:
                    size_str = "N/A"
                    ext = data.get('ext', 'N/A')

                self.schedule_analysis_ui(analysis_id, lambda: self.info_title_label.configure(text=f"Title: {title}"))
                self.schedule_analysis_ui(analysis_id, lambda: self.info_duration_label.configure(text=f"Duration: {dur_str}"))
                self.schedule_analysis_ui(analysis_id, lambda: self.info_resolution_label.configure(text=f"Resolution: {resolution}"))
                self.schedule_analysis_ui(analysis_id, lambda: self.info_size_label.configure(text=f"Approx. Size: {size_str}"))
                self.schedule_analysis_ui(analysis_id, lambda: self.info_format_label.configure(text=f"Format: {ext}"))

                # ---- جلب قائمة اللغات المتاحة للترجمات مع التمييز بينها ----
                normal_subs = list(data.get('subtitles', {}).keys())
                auto_subs = list(data.get('automatic_captions', {}).keys())
                
                # الاحتفاظ بالمسارين عند توفر اللغة كترجمة عادية وتلقائية معاً.
                # الوسم جزء من القيمة الداخلية كي لا يختار التنزيل المسار الخطأ.
                marked_langs = [f"{lang} [Normal]" for lang in normal_subs]
                marked_langs.extend(f"{lang} [AI]" for lang in auto_subs)
                
                marked_langs = sorted(marked_langs, key=self.get_language_display_name)
                self.log_message(f"📝 Available subtitle languages: {marked_langs}")
                
                self.available_sub_languages = marked_langs
                has_subs_to_show = bool(marked_langs) or self.is_youtube_url(url)
                self.schedule_analysis_ui(
                    analysis_id,
                    lambda: self.set_subtitles_frame_visibility(has_subs_to_show),
                )
                self.schedule_analysis_ui(analysis_id, self.refresh_subtitle_language_options)

                if self.is_playlist_url(url) or data.get("_type") == "playlist" or "entries" in data or "playlist" in data:
                    self.schedule_analysis_ui(analysis_id, lambda: self.info_playlist_btn.pack(fill="x", pady=(6, 0)))
                else:
                    self.schedule_analysis_ui(analysis_id, lambda: self.info_playlist_btn.pack_forget())

                # ---- استخراج الرابط المباشر باستخدام yt-dlp -g ----
                try:
                    self.log_message("🔗 Extracting direct video URL...")
                    cmd_extract = [self.get_ytdlp_executable(), "-g", "-f", "best", "--no-playlist", "--no-warnings"]
                    cmd_extract.extend(request_args)
                    cmd_extract.append(url)

                    flags = get_platform_flags()
                    process_extract = subprocess.Popen(
                        cmd_extract,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                        encoding='utf-8',
                        errors='replace',
                        **flags
                    )
                    if not self.register_analysis_process(analysis_id, process_extract):
                        return
                    try:
                        stdout_extract, stderr_extract = process_extract.communicate(timeout=30)
                    except subprocess.TimeoutExpired:
                        self.terminate_process_safely(process_extract, timeout=0.5)
                        self.log_message("⚠️ Direct URL extraction timed out; downloading remains available.")
                        return
                    finally:
                        self.unregister_analysis_process(analysis_id, process_extract)

                    if not self.is_current_analysis(analysis_id):
                        return

                    if process_extract.returncode == 0 and stdout_extract.strip():
                        self.direct_video_url = stdout_extract.strip().split('\n')[0]  # أخذ أول رابط
                        self.web_preview_video_url = ""
                        self.web_preview_audio_url = ""
                        self.log_message(f"✅ Direct URL extracted: {self.direct_video_url[:80]}...")
                        self.is_direct_media = self.is_direct_media_url(self.direct_video_url)
                        if self.is_direct_media:
                            # الملف المباشر يحتاج لقطة من الوسيط نفسه، لا صورة الصفحة.
                            self.start_stream_snapshot(
                                self.direct_video_url, analysis_id, referer, "MP4"
                            )
                            self.start_direct_media_inspection(
                                self.direct_video_url, analysis_id, referer
                            )
                    else:
                        self.direct_video_url = None
                        self.is_direct_media = False
                        wp_video, wp_audio = self._select_web_preview_streams(data)
                        if wp_video:
                            self.web_preview_video_url = wp_video
                            self.web_preview_audio_url = wp_audio
                            if wp_audio:
                                self.log_message("✅ Embedded web live-preview ready (synced video + audio).")
                            else:
                                self.log_message("✅ Embedded web live-preview ready.")
                        else:
                            self.web_preview_video_url = ""
                            self.web_preview_audio_url = ""
                            self.log_message("⚠️ Live-preview link is unavailable; downloading is not affected.")
                except Exception as e:
                    self.direct_video_url = None
                    self.is_direct_media = False
                    wp_video, wp_audio = self._select_web_preview_streams(data)
                    if wp_video:
                        self.web_preview_video_url = wp_video
                        self.web_preview_audio_url = wp_audio
                        self.log_message("✅ Embedded web live-preview ready (synced video + audio).")
                    else:
                        self.web_preview_video_url = ""
                        self.web_preview_audio_url = ""
                        self.log_message(f"⚠️ Direct URL extraction error: {str(e)}")

                # صورة الصفحة قد تكون إعلاناً أو غلافاً غير متعلق بالفيديو؛ لا نستعملها للبث.
                thumb_url = page_metadata.get('thumbnail') or data.get('thumbnail')
                if self.is_manifest_stream or self.is_direct_media:
                    thumb_url = ""
                if thumb_url:
                    thumbnail_headers = self.get_browser_capture_http_headers(referer)
                    def load_thumb():
                        try:
                            if not self.is_current_analysis(analysis_id):
                                return
                            resp = requests.get(thumb_url, headers=thumbnail_headers, timeout=10)
                            if resp.status_code == 200:
                                img = Image.open(io.BytesIO(resp.content))
                                
                                target_width, target_height = 280, 210
                                img = crop_and_resize_image(img, target_width, target_height)
                                ctk_img = img
                                self.schedule_analysis_ui(
                                    analysis_id,
                                    lambda image=ctk_img: self.show_thumbnail(image, analysis_id),
                                )
                            else:
                                self.schedule_analysis_ui(
                                    analysis_id,
                                    lambda: self.clear_thumbnail("No preview available"),
                                )
                        except Exception as e:
                            self.log_message(f"Failed loading thumbnail: {str(e)}")
                            self.schedule_analysis_ui(
                                analysis_id,
                                lambda: self.clear_thumbnail("No preview available"),
                            )
                    threading.Thread(target=load_thumb, daemon=True).start()
                elif not self.is_manifest_stream and not self.is_direct_media:
                    self.schedule_analysis_ui(
                        analysis_id,
                        lambda: self.clear_thumbnail("No preview available"),
                    )

                def update_menus():
                    if self.is_direct_media:
                        if getattr(self, "direct_formats_inspected", False):
                            return
                        ext_label = os.path.splitext(urlparse(self.direct_video_url or url).path)[1].lstrip(".").upper() or "MP4"
                        default_direct_v = [f"direct_video_0: Direct Video {ext_label}"]
                        default_direct_a = [
                            "extract_copy: Original Audio Stream",
                            "extract_m4a: M4A (AAC Audio)",
                            "extract_mp3: MP3 (High Quality Audio)",
                            "extract_opus: OPUS Audio",
                            "extract_wav: WAV (Lossless PCM)",
                        ]
                        self.video_format_option.configure(values=default_direct_v, state="normal")
                        self.video_format_var.set(default_direct_v[0])
                        self.audio_format_option.configure(values=default_direct_a, state="normal")
                        self.audio_format_var.set(default_direct_a[0])
                        self.download_video_btn.configure(state="normal")
                        self.download_audio_btn.configure(state="normal")
                        return
                    v_vals = video_formats if video_formats else ["No formats"]
                    a_vals = audio_formats if audio_formats else ["No formats"]
                    self.video_format_option.configure(values=v_vals, state="normal" if video_formats else "disabled")
                    self.video_format_var.set(v_vals[0])
                    self.audio_format_option.configure(values=a_vals, state="normal" if audio_formats else "disabled")
                    self.audio_format_var.set(a_vals[0])
                    self.download_video_btn.configure(state="normal" if video_formats else "disabled")
                    self.download_audio_btn.configure(state="normal" if audio_formats else "disabled")

                if self.is_direct_media:
                    self.schedule_analysis_ui(analysis_id, update_menus)
                else:
                    video_formats, audio_formats = self.get_formats_json(
                        url, request_args, analysis_id
                    )
                    self.schedule_analysis_ui(analysis_id, update_menus)

            except Exception as e:
                err_low = str(e).lower()
                if "drm" in err_low:
                    drm_detected = True
                    self.log_message("⚠️ Warning: Stream uses DRM encryption.")
                else:
                    analysis_failed = True
                    if "403" in err_low and ("forbidden" in err_low or "http error 403" in err_low):
                        forbidden_403 = True
                    self.log_message(f"Analyze error: {str(e)}")
                self.direct_video_url = None
                def apply_fail_menus():
                    label = "DRM protected" if drm_detected else "No formats"
                    self.video_format_option.configure(values=[label], state="disabled")
                    self.video_format_var.set(label)
                    self.audio_format_option.configure(values=[label], state="disabled")
                    self.audio_format_var.set(label)
                    self.download_video_btn.configure(state="disabled")
                    self.download_audio_btn.configure(state="disabled")
                self.schedule_analysis_ui(analysis_id, apply_fail_menus)
            finally:
                if self.finish_analysis(analysis_id):
                    self.window.after(0, lambda: self.analyze_btn.configure(state="normal"))
                    self.window.after(0, lambda: self.download_btn.configure(state="normal"))
                    if drm_detected:
                        final_status = "⚠️ This content is DRM protected and cannot be downloaded."
                        final_kind = "warning"
                    elif analysis_failed:
                        final_status = (
                            "⚠️ Access denied (HTTP 403) • Link expired or blocked — refresh page and recapture"
                            if forbidden_403
                            else "Analysis failed"
                        )
                        final_kind = "error"
                    else:
                        final_status = "Ready"
                        final_kind = "ready"
                    self.window.after(
                        0,
                        lambda: self.set_status(final_status, final_kind),
                    )
        threading.Thread(target=fetch_info, daemon=True).start()
