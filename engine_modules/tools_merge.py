"""Subtitles, playlists, media merging, and safe subprocess termination."""

from .shared import *


class MediaToolsAndMergeMixin:
    # -------------------- دوال الترجمة (بدون تغيير) --------------------
    def download_subtitle_direct(self, subtitle_url, referer="", headers=None):
        parsed_url = urlparse(str(subtitle_url or "").strip())
        if parsed_url.scheme not in {"http", "https"} or not parsed_url.hostname:
            self.notify_user("Enter a valid direct subtitle URL.", "warning", "Subtitle")
            return False
        output_folder = self.folder_var.get().strip()
        if not output_folder:
            self.notify_user("Choose a download folder first.", "warning", "Subtitle")
            return False

        clean_sub_exts = (".vtt", ".webvtt", ".ass", ".ssa", ".ttml", ".dfxp")
        all_sub_exts = clean_sub_exts + (".srt",)
        disguise_exts = (".png", ".jpg", ".jpeg", ".webp", ".txt")

        def _strip_disguise(name):
            cleaned = str(name or "").strip()
            for d_ext in disguise_exts:
                for s_ext in all_sub_exts:
                    if cleaned.lower().endswith(s_ext + d_ext):
                        return cleaned[: -len(d_ext)]
            return cleaned

        raw_name = unquote(os.path.basename(parsed_url.path) or "")
        filename = _strip_disguise(raw_name)
        raw_target_path = parsed_url.path.lower()
        if not filename.lower().endswith(all_sub_exts):
            qs = parse_qs(parsed_url.query)
            for key in ("url", "file", "r_file", "src", "u", "link", "target", "uri"):
                found_nested = False
                for raw_val in qs.get(key, []):
                    nested_clean = unquote(str(raw_val or "")).split("?")[0].split("#")[0]
                    nested_base = _strip_disguise(os.path.basename(urlparse(nested_clean).path or nested_clean))
                    if nested_base and nested_base.lower().endswith(all_sub_exts):
                        filename = nested_base
                        raw_target_path = nested_clean.lower()
                        found_nested = True
                        break
                if found_nested:
                    break
        filename = re.sub(r'[\\/*?:"<>|]', "_", filename or "").strip(" .") or "subtitle.srt"
        stem, base_ext = os.path.splitext(filename)
        base_ext_lower = base_ext.lower()
        if base_ext_lower in clean_sub_exts or base_ext_lower == ".m3u8":
            final_ext = ".srt"
        elif base_ext_lower in {".srt", ".txt", ".xml"}:
            final_ext = base_ext_lower
        else:
            # Opaque token URLs with dots (e.g. /vt/v1.<hash>.<longtoken>) are not file extensions
            stem = filename
            final_ext = ".srt"
        # Cap stem length to prevent Windows MAX_PATH [Errno 22] on long token URLs
        stem = stem[:80].strip(" ._") or "subtitle"
        filename = f"{stem}{final_ext}"
        destination = self.next_available_path(os.path.join(output_folder, filename))
        partial_path = f"{destination}.part"

        effective_referer = str(referer or "").strip()
        if (
            not effective_referer
            and hasattr(self, "use_referer_var")
            and self.use_referer_var.get()
            and hasattr(self, "referer_entry")
        ):
            effective_referer = str(self.referer_entry.get() or "").strip()
        if not effective_referer:
            effective_referer = str(getattr(self, "browser_capture_referer", "") or "").strip()

        req_headers = {}
        if hasattr(self, "get_browser_capture_http_headers"):
            req_headers = dict(self.get_browser_capture_http_headers(effective_referer) or {})
        elif effective_referer:
            req_headers["Referer"] = effective_referer
        if isinstance(headers, dict):
            for h_name, h_val in headers.items():
                if isinstance(h_name, str) and isinstance(h_val, str) and h_name.strip() and h_val.strip():
                    req_headers[h_name.strip()] = h_val.strip()
        lower_keys = {k.lower() for k in req_headers}
        if effective_referer and "origin" not in lower_keys:
            ref_parsed = urlparse(effective_referer)
            if ref_parsed.scheme in {"http", "https"} and ref_parsed.netloc:
                req_headers["Origin"] = f"{ref_parsed.scheme}://{ref_parsed.netloc}"
                lower_keys.add("origin")
        if "user-agent" not in lower_keys:
            req_headers["User-Agent"] = (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )

        self.set_status("Downloading subtitle...", "download")
        self.log_message(f"Downloading direct subtitle: {os.path.basename(destination)}")

        def _decode_subtitle_response(resp):
            raw = getattr(resp, "content", None)
            if not isinstance(raw, (bytes, bytearray)):
                text_fallback = getattr(resp, "text", None)
                if isinstance(text_fallback, str):
                    return text_fallback
                raw = b""
            if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
                try:
                    return raw.decode("utf-16")
                except UnicodeDecodeError:
                    pass
            try:
                return raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                pass
            enc = str(resp.encoding or "").strip().lower()
            if enc and enc not in ("iso-8859-1", "latin-1", "latin1", "ascii"):
                try:
                    return raw.decode(enc)
                except (LookupError, UnicodeDecodeError):
                    pass
            for fallback_enc in ("cp1256", "windows-1252", "iso-8859-1"):
                try:
                    return raw.decode(fallback_enc)
                except UnicodeDecodeError:
                    continue
            return raw.decode("utf-8", errors="replace")

        def worker():
            try:
                os.makedirs(output_folder, exist_ok=True)
                with requests.get(subtitle_url, headers=req_headers, stream=True, timeout=30) as response:
                    response.raise_for_status()
                    content_type = str(response.headers.get("Content-Type", "") or "").lower()
                    is_hls_sub_playlist = (
                        raw_target_path.endswith(".m3u8")
                        or "mpegurl" in content_type
                    )
                    needs_srt_conversion = (
                        raw_target_path.endswith(clean_sub_exts)
                        or any(raw_target_path.endswith(ext + d_ext) for ext in clean_sub_exts for d_ext in disguise_exts)
                        or "text/vtt" in content_type
                        or "ttml" in content_type
                        or "x-ssa" in content_type
                        or destination.lower().endswith(".srt")
                    )
                    if is_hls_sub_playlist:
                        playlist_text = _decode_subtitle_response(response)
                        seg_urls = []
                        for raw_line in playlist_text.splitlines():
                            line = raw_line.strip()
                            if not line or line.startswith("#"):
                                continue
                            seg_urls.append(urljoin(response.url or subtitle_url, line))
                        if not seg_urls:
                            raise RuntimeError("HLS subtitle playlist contained no subtitle segments.")
                        combined_parts = []
                        for seg_url in seg_urls[:200]:
                            seg_resp = requests.get(seg_url, headers=req_headers, timeout=20)
                            seg_resp.raise_for_status()
                            combined_parts.append(_decode_subtitle_response(seg_resp))
                        content = self.convert_vtt_to_srt("\n\n".join(combined_parts))
                        with open(partial_path, "w", encoding="utf-8") as output_file:
                            output_file.write(content)
                    elif needs_srt_conversion:
                        body_text = _decode_subtitle_response(response)
                        if body_text.lstrip().startswith("#EXTM3U"):
                            seg_urls = [
                                urljoin(response.url or subtitle_url, ln.strip())
                                for ln in body_text.splitlines()
                                if ln.strip() and not ln.strip().startswith("#")
                            ]
                            if seg_urls:
                                parts = []
                                for seg_url in seg_urls[:200]:
                                    sr = requests.get(seg_url, headers=req_headers, timeout=20)
                                    sr.raise_for_status()
                                    parts.append(_decode_subtitle_response(sr))
                                body_text = "\n\n".join(parts)
                        content = self.convert_vtt_to_srt(body_text)
                        with open(partial_path, "w", encoding="utf-8") as output_file:
                            output_file.write(content)
                    else:
                        with open(partial_path, "wb") as output_file:
                            for chunk in response.iter_content(chunk_size=64 * 1024):
                                if chunk:
                                    output_file.write(chunk)
                if not os.path.isfile(partial_path) or os.path.getsize(partial_path) <= 0:
                    raise RuntimeError("The subtitle file was empty.")
                os.replace(partial_path, destination)
                self.record_download_history(destination, media_type="Subtitle")
                if hasattr(self, "offer_completed_output"):
                    self.offer_completed_output(destination)
                self.log_message(f"✅ Subtitle saved: {destination}")
                self.window.after(0, lambda: self.set_status("Subtitle downloaded", "success"))
            except Exception as error:
                try:
                    if os.path.exists(partial_path):
                        os.remove(partial_path)
                except OSError:
                    pass
                self.log_message(f"❌ Subtitle download failed: {error}")
                self.window.after(
                    0,
                    lambda message=str(error): self.set_status(f"Subtitle download failed: {message[:100]}", "error"),
                )

        threading.Thread(target=worker, daemon=True).start()
        return True

    @staticmethod
    def _format_srt_timestamp(raw_time):
        parts = str(raw_time or "").strip().rstrip("sS").split(":")
        h, m, s, ms = "00", "00", "00", "000"
        if len(parts) == 2:
            m = parts[0].zfill(2)
            sec_parts = re.split(r"[.,]", parts[1])
            s = sec_parts[0].zfill(2)
            ms = (sec_parts[1] if len(sec_parts) > 1 else "000").ljust(3, "0")[:3]
        elif len(parts) == 3:
            h = parts[0].zfill(2)
            m = parts[1].zfill(2)
            sec_parts = re.split(r"[.,]", parts[2])
            s = sec_parts[0].zfill(2)
            ms = (sec_parts[1] if len(sec_parts) > 1 else "000").ljust(3, "0")[:3]
        return f"{h}:{m}:{s},{ms}"

    def convert_vtt_to_srt(self, vtt_content):
        if not vtt_content or not isinstance(vtt_content, str):
            return ""
        cleaned = vtt_content.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff").strip()
        if not cleaned:
            return ""

        # 1. تحويل ملفات ASS / SSA إلى SRT قياسي
        if re.search(r"(?mi)^\[script info\]|^dialogue\s*:", cleaned):
            format_fields = ["layer", "start", "end", "style", "name", "marginl", "marginr", "marginv", "effect", "text"]
            srt_blocks = []
            counter = 1
            for raw_line in cleaned.splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                if re.match(r"(?i)^format\s*:", line):
                    cols = [c.strip().lower() for c in re.sub(r"(?i)^format\s*:", "", line).split(",")]
                    if "start" in cols and "end" in cols and "text" in cols:
                        format_fields = cols
                    continue
                if not re.match(r"(?i)^dialogue\s*:", line):
                    continue
                body = re.sub(r"(?i)^dialogue\s*:\s*", "", line)
                parts = body.split(",", len(format_fields) - 1)
                if len(parts) < len(format_fields):
                    continue
                start_idx = format_fields.index("start")
                end_idx = format_fields.index("end")
                text_idx = format_fields.index("text")
                text_val = re.sub(r"\{[^}]*\}", "", parts[text_idx])
                text_val = text_val.replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ").strip()
                if not text_val:
                    continue
                start_ts = self._format_srt_timestamp(parts[start_idx])
                end_ts = self._format_srt_timestamp(parts[end_idx])
                srt_blocks.append(f"{counter}\n{start_ts} --> {end_ts}\n{text_val}\n")
                counter += 1
            if srt_blocks:
                return "\n".join(srt_blocks)

        # 2. تحويل ملفات TTML / DFXP XML إلى SRT قياسي
        if re.search(r"(?i)<tt\b", cleaned) and re.search(r"(?i)<p\b[^>]*\bbegin\s*=", cleaned):
            srt_blocks = []
            counter = 1
            for match in re.finditer(r"(?is)<p\b([^>]*)>(.*?)</p>", cleaned):
                attrs, inner = match.group(1), match.group(2)
                begin_m = re.search(r'\bbegin\s*=\s*["\']([^"\']+)["\']', attrs, re.I)
                end_m = re.search(r'\bend\s*=\s*["\']([^"\']+)["\']', attrs, re.I)
                if not begin_m or not end_m:
                    continue
                text_val = re.sub(r"(?i)<br\s*/?>", "\n", inner)
                text_val = re.sub(r"<[^>]+>", "", text_val)
                text_val = (
                    text_val.replace("&amp;", "&")
                    .replace("&lt;", "<")
                    .replace("&gt;", ">")
                    .replace("&quot;", '"')
                    .replace("&#39;", "'")
                    .strip()
                )
                if not text_val:
                    continue
                start_ts = self._format_srt_timestamp(begin_m.group(1))
                end_ts = self._format_srt_timestamp(end_m.group(1))
                srt_blocks.append(f"{counter}\n{start_ts} --> {end_ts}\n{text_val}\n")
                counter += 1
            if srt_blocks:
                return "\n".join(srt_blocks)

        # 3. تحويل ملفات WebVTT إلى SRT قياسي
        lines = cleaned.splitlines()
        srt_lines = []
        counter = 1
        i = 0
        if lines and "WEBVTT" in lines[0]:
            i = 1
        while i < len(lines):
            line = lines[i].strip()
            if not line:
                i += 1
                continue
            if "-->" in line:
                timestamp_line = line.replace('.', ',')
                match = re.match(r'(\d{1,2}:\d{2}:\d{2}[,.]\d{1,3})\s*-->\s*(\d{1,2}:\d{2}:\d{2}[,.]\d{1,3})', timestamp_line)
                if not match:
                    match_short = re.match(r'(\d{1,2}:\d{2}[,.]\d{1,3})\s*-->\s*(\d{1,2}:\d{2}[,.]\d{1,3})', timestamp_line)
                    if match_short:
                        timestamp_line = f"{self._format_srt_timestamp(match_short.group(1))} --> {self._format_srt_timestamp(match_short.group(2))}"
                    else:
                        i += 1
                        continue
                else:
                    timestamp_line = f"{self._format_srt_timestamp(match.group(1))} --> {self._format_srt_timestamp(match.group(2))}"
                text_blocks = []
                i += 1
                while i < len(lines) and lines[i].strip():
                    text_line = lines[i].strip()
                    text_line = re.sub(r'<[^>]+>', '', text_line)
                    if text_line:
                        text_blocks.append(text_line)
                    i += 1
                if text_blocks:
                    srt_lines.append(str(counter))
                    srt_lines.append(timestamp_line)
                    srt_lines.extend(text_blocks)
                    srt_lines.append("")
                    counter += 1
            else:
                i += 1
        return "\n".join(srt_lines) if srt_lines else cleaned

    def open_playlist_dialog(self):
        self.open_playlist_in_ui()

    @staticmethod
    def get_playlist_entry_url(entry, source_url=""):
        """Resolve flat yt-dlp entries to a URL the downloader can open."""
        if not isinstance(entry, dict):
            return ""
        raw_candidates = [
            entry.get("webpage_url"),
            entry.get("original_url"),
            entry.get("url"),
        ]
        for candidate in raw_candidates:
            value = str(candidate or "").strip()
            if not value:
                continue
            parsed = urlparse(value)
            if parsed.scheme.lower() in {"http", "https"} and parsed.netloc:
                return value
            if value.startswith("//"):
                return f"https:{value}"
            if value.startswith("/") and source_url:
                joined = urljoin(source_url, value)
                joined_parsed = urlparse(joined)
                if joined_parsed.scheme.lower() in {"http", "https"} and joined_parsed.netloc:
                    return joined

        extractor = str(entry.get("ie_key") or entry.get("extractor_key") or "").lower()
        source_host = (urlparse(source_url).hostname or "").lower()
        is_youtube = (
            extractor.startswith("youtube")
            or source_host == "youtu.be"
            or source_host.endswith(".youtube.com")
            or source_host == "youtube.com"
        )
        if is_youtube:
            video_id = str(entry.get("id") or next(
                (candidate for candidate in raw_candidates if candidate),
                "",
            )).strip()
            if video_id:
                return f"https://www.youtube.com/watch?v={quote(video_id, safe='')}"
        return ""

    def open_playlist_in_ui(self):
        url = self.url_entry.get().strip()
        self.gui_active_view = "playlist"
        self.gui_playlist_generation += 1
        generation = self.gui_playlist_generation
        if not url:
            self.gui_playlist = {
                "status": "error",
                "title": "Playlist",
                "entries": [],
                "error": "Please enter a playlist URL first.",
            }
            return
        try:
            referer = self.referer_entry.get().strip() if self.use_referer_var.get() else ""
            request_args = self.build_ytdlp_request_args(referer)
        except ValueError as error:
            self.gui_playlist = {
                "status": "error", "title": "Playlist", "entries": [], "error": str(error)
            }
            return

        self.gui_playlist = {"status": "loading", "title": "Playlist", "entries": [], "error": ""}

        def fetch_worker():
            executable = self.get_ytdlp_executable()
            command = [executable, "-J", "--flat-playlist", "--no-warnings"]
            command.extend(request_args or [])
            command.append(url)
            try:
                result = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=45,
                    **get_platform_flags(),
                )
                if result.returncode != 0 or not result.stdout.strip():
                    raise RuntimeError(result.stderr.strip() or "Failed to load playlist info")
                data = json.loads(result.stdout)
                title = str(data.get("title") or "Playlist")
                entries = data.get("entries") or []
                if not entries and data.get("id"):
                    entries = [data]
                safe_entries = []
                for entry in entries:
                    if not isinstance(entry, dict):
                        continue
                    entry_url = self.get_playlist_entry_url(entry, url)
                    if not entry_url:
                        continue
                    safe_entries.append({
                        "id": str(entry.get("id", "")),
                        "title": str(entry.get("title") or "Video title unavailable"),
                        "url": entry_url,
                        "duration": entry.get("duration"),
                    })
                result_state = {
                    "status": "ready" if safe_entries else "error",
                    "title": title,
                    "entries": safe_entries,
                    "error": "No downloadable playlist items were found." if not safe_entries else "",
                }
            except Exception as error:
                result_state = {
                    "status": "error", "title": "Playlist", "entries": [], "error": str(error)
                }

            def publish_result():
                if generation == self.gui_playlist_generation:
                    self.gui_playlist = result_state

            self.window.after(0, publish_result)

        threading.Thread(target=fetch_worker, daemon=True).start()

    def enqueue_gui_playlist(self, data):
        selected_indexes = data.get("indexes", []) if isinstance(data, dict) else []
        try:
            selected_indexes = {int(index) for index in selected_indexes}
        except (TypeError, ValueError):
            selected_indexes = set()
        entries = self.gui_playlist.get("entries", [])
        selected = [(index, entry) for index, entry in enumerate(entries) if index in selected_indexes]
        if not selected:
            self.set_status("Select at least one playlist item.", "warning")
            return
        is_audio = bool(data.get("audio", False))
        add_prefix = bool(data.get("numbering", True))
        for index, entry in selected:
            title = entry.get("title") or "Video"
            numbered_title = f"{index + 1:02d} - {title}" if add_prefix else title
            item_url = entry.get("url") or self.get_playlist_entry_url(
                entry, self.url_entry.get().strip()
            )
            if not item_url:
                continue
            is_audio_label = "🎵 Audio Only" if is_audio else "🎬 Video + Audio"
            payload = {
                "url": item_url,
                "referer": "",
                "headers": {},
                "kind": "media",
                "pageMetadata": {"title": numbered_title},
                "mediaContext": {
                    "version": 2,
                    "mediaType": is_audio_label,
                    "quality": "Best",
                    "source": "playlist-downloader",
                    "pageUrl": item_url,
                },
            }
            self.browser_download_queue.append({
                "id": secrets.token_hex(8),
                "payload": payload,
                "title": numbered_title,
                "media_type": "Audio" if is_audio else "Video",
                "quality": "Best",
                "status": "Pending",
                "format_code": "bestaudio/best" if is_audio else "",
            })
        self.update_browser_queue_view()
        self.log_message(f"📥 Added {len(selected)} items from playlist to download queue.")
        if bool(data.get("start_now", False)):
            self.start_browser_download_queue()
        self.gui_active_view = "queue"

    def open_subtitle_dialog(self):
        with self.state_lock:
            if self.state not in ("IDLE",):
                self.notify_user("Cannot download subtitles while a task is running.", "warning", "Subtitle")
                return
        url = self.url_entry.get().strip()
        if not url:
            self.notify_user("Please enter a URL first.", "warning", "Subtitle")
            return

        is_yt = (
            self.is_youtube_url(url)
            if hasattr(self, "is_youtube_url")
            else ("youtube.com" in url.lower() or "youtu.be" in url.lower())
        )
        has_analyzed_subs = bool(
            getattr(self, "available_sub_languages", None)
            or (
                isinstance(getattr(self, "video_info", None), dict)
                and (
                    self.video_info.get("subtitles")
                    or self.video_info.get("automatic_captions")
                )
            )
        )
        if is_yt or has_analyzed_subs:
            if not self.video_info:
                self.notify_user("Please click Analyze first to load subtitle links securely.", "warning", "Subtitle")
                return
            if not self.use_normal_subs_var.get() and not self.use_auto_subs_var.get():
                self.notify_user("Choose normal subtitles or AI subtitles first.", "warning", "Subtitle")
                return

            output_folder = self.folder_var.get()
            target_lang = self.sub_lang_var.get()
            self.subtitle_btn.configure(state="disabled")
            self.log_message("⏳ Requesting subtitle via secure direct stream process...")

            def youtube_internal_sub_worker():
                try:
                    source_dictionaries = {
                        "normal": self.video_info.get("subtitles", {}),
                        "auto": self.video_info.get("automatic_captions", {}),
                    }
                    selected_sources = self.get_active_subtitle_sources()
                    if not selected_sources:
                        self.notify_user("Please select a subtitle source first.", "warning", "Subtitle")
                        return

                    # كل عنصر يحمل المصدر واللغة والصيغ؛ وبذلك لا يختلط المسار
                    # العادي مع التلقائي عند توافرهما للغة نفسها.
                    tracks_to_download = []
                    if target_lang == "all":
                        for source in selected_sources:
                            tracks_to_download.extend(
                                (source, lang, formats)
                                for lang, formats in source_dictionaries[source].items()
                            )
                    else:
                        source = self.get_subtitle_track_source(target_lang)
                        clean_target_lang = self.get_clean_subtitle_language(target_lang)
                        formats = source_dictionaries.get(source, {}).get(clean_target_lang)
                        if source and formats:
                            tracks_to_download.append((source, clean_target_lang, formats))

                    if not tracks_to_download:
                        self.log_message("❌ No matching subtitles database tracks discovered in the analyzed metadata.")
                        self.notify_user("No subtitles were found for this selection.", "error", "Subtitle")
                        return

                    video_title = self.video_info.get("title", "subtitle")
                    safe_title = re.sub(r'[\\/*?:"<>|]', "", video_title)

                    headers = {}
                    if self.use_referer_var.get():
                        referer = self.referer_entry.get().strip()
                        if referer:
                            headers["Referer"] = referer

                    success_count = 0
                    saved_filepaths = []
                    duplicate_languages = {
                        lang for _, lang, _ in tracks_to_download
                        if sum(track_lang == lang for _, track_lang, _ in tracks_to_download) > 1
                    }
                    for source, lang, formats in tracks_to_download:
                        vtt_url = None
                        for fmt in formats:
                            if fmt.get("ext") == "vtt":
                                vtt_url = fmt.get("url")
                                break
                        if not vtt_url and formats:
                            vtt_url = formats[0].get("url")
                        if not vtt_url:
                            continue

                        self.log_message(f"Downloading stream for language: {lang}...")
                        res = requests.get(vtt_url, headers=headers, timeout=15)
                        if res.status_code == 200:
                            srt_content = self.convert_vtt_to_srt(res.text)
                            source_suffix = f".{source}" if lang in duplicate_languages else ""
                            filename = f"{safe_title}.{lang}{source_suffix}.srt"
                            filepath = os.path.join(output_folder, filename)
                            with open(filepath, "w", encoding="utf-8") as f:
                                f.write(srt_content)
                            self.record_download_history(filepath, media_type="Subtitle")
                            saved_filepaths.append(filepath)
                            self.log_message(f"✅ Saved converted SRT track: {filename}")
                            success_count += 1
                        else:
                            self.log_message(f"⚠️ Failed to pull server content for '{lang}' (HTTP {res.status_code})")

                    if success_count > 0:
                        if hasattr(self, "offer_completed_output"):
                            if len(saved_filepaths) == 1:
                                self.offer_completed_output(saved_filepaths[0])
                            else:
                                self.offer_completed_output(output_folder, is_multi_file=True)
                        self.log_message("✅ Direct secure subtitle download completed successfully without video overhead!")
                        self.notify_user(
                            f"Successfully extracted and saved {success_count} subtitle track(s) to {output_folder}.",
                            "info",
                            "Subtitle",
                        )
                    else:
                        self.log_message("❌ Failed to download any of the selected tracks via direct connection.")
                        self.notify_user("Download process completed with no files saved.", "error", "Subtitle")
                except Exception as e:
                    self.log_message(f"❌ Subtitle system runtime exception: {str(e)}")
                    self.notify_user(str(e), "error", "Subtitle")
                finally:
                    self.subtitle_btn.configure(state="normal")

            threading.Thread(target=youtube_internal_sub_worker, daemon=True).start()

        else:
            self.notify_user("For direct subtitle files, use the web app subtitle URL form.", "warning", "Subtitle")

    # -------------------- دوال الدمج (بدون تغيير) --------------------
    def open_merge_dialog(self):
        with self.state_lock:
            if self.state != "IDLE":
                self.gui_merge_state = {
                    "mode": "av", "status": "error", "message": "Another task is running."
                }
                self.notify_user("Another task is running.", "warning", "Merge")
                return
        self.gui_merge_state = {"mode": "av", "status": "ready", "message": ""}

    def open_merge_all_dialog(self):
        with self.state_lock:
            if self.state != "IDLE":
                self.gui_merge_state = {
                    "mode": "all", "status": "error", "message": "Another task is running."
                }
                self.notify_user("Another task is running.", "warning", "Merge")
                return
        self.gui_merge_state = {"mode": "all", "status": "ready", "message": ""}

    def start_gui_merge(self, data):
        if not self.webview_hosted or not isinstance(data, dict):
            return False
        merge_state = self.gui_merge_state or {}
        mode = str(data.get("mode") or merge_state.get("mode") or "av").strip()
        with self.state_lock:
            if self.state != "IDLE":
                merge_state.update(status="error", message="Another task is running.")
                self.gui_merge_state = merge_state
                self.set_status("Another task is running.", "warning")
                return False

        video_path = str(data.get("video", "")).strip()
        audio_path = str(data.get("audio", "")).strip()
        subtitle_path = str(data.get("subtitle", "")).strip()
        output_path = str(data.get("output", "")).strip()
        if mode == "av":
            if not video_path or not audio_path or not output_path:
                self.gui_merge_state = {
                    "mode": mode,
                    "status": "error",
                    "message": "Choose the video, audio, and output files.",
                }
                return False
            input_files = [("video", video_path), ("audio", audio_path)]
        else:
            if not video_path or not subtitle_path or not output_path:
                self.gui_merge_state = {
                    "mode": mode,
                    "status": "error",
                    "message": "Choose the video, subtitle, and output files.",
                }
                return False
            input_files = [("video", video_path), ("subtitle", subtitle_path)]
            if audio_path:
                input_files.append(("audio", audio_path))

        abs_out = os.path.normcase(os.path.abspath(output_path))
        for label, filepath in input_files:
            if not os.path.isfile(filepath):
                self.gui_merge_state = {
                    "mode": mode,
                    "status": "error",
                    "message": f"The selected {label} file does not exist.",
                }
                return False
            if os.path.normcase(os.path.abspath(filepath)) == abs_out:
                self.gui_merge_state = {
                    "mode": mode,
                    "status": "error",
                    "message": f"The output file cannot be the same as the input {label} file.",
                }
                return False
        if not os.path.isdir(os.path.dirname(os.path.abspath(output_path))):
            self.gui_merge_state = {
                "mode": mode,
                "status": "error",
                "message": "The output folder does not exist.",
            }
            return False

        if mode == "av":
            command = [
                "ffmpeg", "-y", "-i", video_path, "-i", audio_path,
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "copy", "-c:a", "aac", output_path,
            ]
        elif str(data.get("subtitle_mode", "soft")) == "soft":
            out_ext = os.path.splitext(output_path)[1].lower()
            sub_ext = os.path.splitext(subtitle_path)[1].lower()
            if out_ext == ".mkv":
                sub_codec = "ass" if sub_ext in (".ass", ".ssa") else "srt"
            elif out_ext == ".webm":
                sub_codec = "webvtt"
            else:
                sub_codec = "mov_text"
            if audio_path:
                command = [
                    "ffmpeg", "-y", "-i", video_path, "-i", audio_path, "-i", subtitle_path,
                    "-map", "0:v:0", "-map", "1:a:0", "-map", "2:0",
                    "-c:v", "copy", "-c:a", "aac", "-c:s", sub_codec, output_path,
                ]
            else:
                command = [
                    "ffmpeg", "-y", "-i", video_path, "-i", subtitle_path,
                    "-map", "0:v:0", "-map", "0:a?", "-map", "1:0",
                    "-c:v", "copy", "-c:a", "copy", "-c:s", sub_codec, output_path,
                ]
        else:
            safe_subtitle = safe_path_for_ffmpeg(subtitle_path)
            filter_value = f"subtitles='{safe_subtitle}'"
            if audio_path:
                command = [
                    "ffmpeg", "-y", "-i", video_path, "-i", audio_path,
                    "-map", "0:v:0", "-map", "1:a:0",
                    "-vf", filter_value, "-c:v", "libx264", "-preset", "fast",
                    "-c:a", "aac", output_path,
                ]
            else:
                command = [
                    "ffmpeg", "-y", "-i", video_path,
                    "-map", "0:v:0", "-map", "0:a?",
                    "-vf", filter_value, "-c:v", "libx264", "-preset", "fast", "-c:a", "copy", output_path,
                ]

        self.gui_merge_state = {"mode": mode, "status": "running", "message": "Merging files..."}
        self.set_status("Merging files...", "download")
        return self.run_ffmpeg_command(command, None, None)

    def close_gui_merge(self):
        if self.gui_merge_state and self.gui_merge_state.get("status") == "running":
            return False
        self.gui_merge_state = None
        return True

    def validate_merge_request(self, input_files, output_path, feedback_label=None):
        """التحقق من المدخلات قبل إغلاق نافذة إعداد الدمج."""
        abs_out = os.path.normcase(os.path.abspath(output_path))
        for label, filepath in input_files:
            if not os.path.isfile(filepath):
                self.set_dialog_feedback(
                    feedback_label,
                    f"The selected {label} file does not exist.",
                    "error",
                )
                return False
            if os.path.normcase(os.path.abspath(filepath)) == abs_out:
                self.set_dialog_feedback(
                    feedback_label,
                    f"The output file cannot be the same as the input {label} file.",
                    "error",
                )
                return False
        output_directory = os.path.dirname(os.path.abspath(output_path))
        if not os.path.isdir(output_directory):
            self.set_dialog_feedback(feedback_label, "The output folder does not exist.", "error")
            return False
        return True

    def run_ffmpeg_command(self, cmd, dialog, feedback_label=None):
        """بدء الدمج ثم إغلاق نافذة الإعدادات بعد نجاح بدء العملية فقط."""
        try:
            flags = get_platform_flags()
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                errors='replace',
                **flags,
            )
        except Exception as error:
            self.log_message(f"❌ Could not start merge: {str(error)}")
            TECHNICAL_LOGGER.error("Could not start merge", exc_info=True)
            if self.webview_hosted and self.gui_merge_state is not None:
                self.gui_merge_state.update(status="error", message=str(error))
                self.set_status(f"Could not start merge: {error}", "error")
            else:
                self.set_dialog_feedback(feedback_label, str(error), "error")
            return False

        with self.state_lock:
            self.state = "MERGING"
        self.cancel_event.clear()
        self.current_process = process
        self.cancel_btn.configure(state="normal")
        self.log_message(f"Running: {' '.join(cmd)}")
        if not (self.webview_hosted and self.gui_merge_state is not None):
            try:
                dialog.grab_release()
                dialog.destroy()
            except Exception:
                pass

        def worker():
            succeeded = False
            return_code = None
            failure_detail = ""
            try:
                while True:
                    if self.cancel_event.is_set():
                        process.terminate()
                        break
                    line = process.stdout.readline()
                    if line:
                        self.log_message(line.strip())
                    else:
                        if process.poll() is not None: break
                        time.sleep(0.1)

                process.wait()
                return_code = process.returncode
                if isinstance(return_code, int) and return_code > 0x7FFFFFFF:
                    return_code = return_code - 0x100000000
                if process.returncode == 0:
                    succeeded = True
                    self.log_message("✅ Operation completed successfully!")
                else:
                    self.log_message(f"❌ Operation failed with code {return_code}")
            except Exception as e:
                failure_detail = str(e)
                self.log_message(f"❌ Error: {str(e)}")
            finally:
                def finish_merge_ui():
                    self.current_process = None
                    self.cancel_btn.configure(state="disabled")
                    with self.state_lock:
                        self.state = "IDLE"
                    if self.webview_hosted and self.gui_merge_state is not None:
                        if succeeded:
                            self.gui_merge_state.update(status="success", message="Merge completed successfully.")
                        elif self.cancel_event.is_set():
                            self.gui_merge_state.update(status="cancelled", message="Merge cancelled.")
                        elif failure_detail:
                            self.gui_merge_state.update(status="error", message=failure_detail)
                        else:
                            self.gui_merge_state.update(
                                status="error",
                                message=f"Merge failed (code {return_code}).",
                            )
                    if succeeded:
                        self.notify_user("Merge completed successfully.", "info", "Merge")
                    elif self.cancel_event.is_set():
                        self.set_status("Merge cancelled", "warning")
                    elif failure_detail:
                        self.notify_user(failure_detail, "error", "Merge")
                    else:
                        self.notify_user(f"Merge failed (code {return_code}).", "error", "Merge")
                self.window.after(0, finish_merge_ui)

        threading.Thread(target=worker, daemon=True).start()
        return True



    def terminate_process_safely(self, process, timeout=1.0):
        """إنهاء عملية فرعية والتأكد من عدم بقائها في الخلفية."""
        if not process:
            return True
        if process.poll() is not None:
            return True

        if sys.platform == "win32":
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=max(2.0, timeout + 1.0),
                    **get_platform_flags(),
                )
                process.wait(timeout=timeout)
                if process.poll() is not None:
                    return True
            except Exception as error:
                TECHNICAL_LOGGER.debug("Windows process tree termination attempt: %s", error)
            try:
                process.terminate()
                process.wait(timeout=timeout)
            except Exception:
                try:
                    process.kill()
                    process.wait(timeout=timeout)
                except Exception:
                    pass
            return process.poll() is not None

        # أنظمة POSIX (Linux / macOS)
        try:
            group_id = getattr(process, "_video_downloader_process_group_id", None)
            if group_id and group_id != os.getpgrp():
                os.killpg(group_id, signal.SIGTERM)
                process.wait(timeout=timeout)
                return True
        except Exception:
            pass
        try:
            process.terminate()
            process.wait(timeout=timeout)
        except Exception:
            try:
                process.kill()
                process.wait(timeout=timeout)
            except Exception:
                pass
        return process.poll() is not None
