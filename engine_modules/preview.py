"""Live stream preview window management and synchronization."""

import ipaddress
import secrets
import socket
from urllib.parse import parse_qs, quote, urljoin, urlparse

from .shared import *


_UNSUPPORTED_WEB_PREVIEW_EXTENSIONS = frozenset({
    ".mkv", ".avi", ".flv", ".wmv", ".mpg", ".mpeg", ".m2ts", ".vob", ".rmvb",
})
_DISGUISED_SEGMENT_MIMES = frozenset({
    "image/png", "image/jpeg", "image/jpg", "image/webp", "image/gif", "image/bmp",
    "text/plain", "text/html", "text/javascript", "application/javascript",
    "application/x-javascript",
})
_M3U8_URI_ATTR_RE = re.compile(r'URI="([^"]+)"', re.IGNORECASE)


class LivePreviewMixin:
    def _get_preview_proxy_lock(self):
        lock = getattr(self, "_preview_proxy_lock", None)
        if lock is None:
            lock = threading.RLock()
            self._preview_proxy_lock = lock
        return lock

    def _is_loopback_allowed_for_current_input(self, raw_url):
        try:
            parsed = urlparse(str(raw_url or "").strip())
            host = (parsed.hostname or "").strip().lower().rstrip(".")
            is_loopback = host in ("localhost", "127.0.0.1", "::1")
            if not is_loopback:
                return False
            bridge_port = int(getattr(self, "browser_bridge_port", 0) or 0)
            if parsed.port and int(parsed.port) == bridge_port:
                return False
            current_url = ""
            if hasattr(self, "url_entry") and self.url_entry:
                current_url = str(self.url_entry.get() or "").strip()
            cur_host = (urlparse(current_url).hostname or "").strip().lower().rstrip(".")
            return cur_host in ("localhost", "127.0.0.1", "::1")
        except Exception:
            return False

    @staticmethod
    def _is_safe_preview_proxy_url(raw_url, allow_loopback=False):
        """Allow public http(s) URLs; allow loopback only when explicitly authorized for local stream input."""
        try:
            parsed = urlparse(str(raw_url or "").strip())
            if parsed.scheme not in ("http", "https"):
                return False
            host = (parsed.hostname or "").strip().lower().rstrip(".")
            if not host or host in ("ip6-localhost", "ip6-loopback") or host.endswith((".localhost", ".local")):
                return False
            if host == "localhost":
                return bool(allow_loopback)
            try:
                ip = ipaddress.ip_address(host)
                if ip.is_loopback:
                    return bool(allow_loopback)
                return not (
                    ip.is_private
                    or ip.is_link_local
                    or ip.is_multicast
                    or ip.is_reserved
                    or ip.is_unspecified
                )
            except ValueError:
                pass
            return True
        except Exception:
            return False

    @staticmethod
    def _resolved_host_is_public(hostname, allow_loopback=False):
        """Defense-in-depth DNS resolution check against private/loopback rebinding."""
        try:
            infos = socket.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP)
            if not infos:
                return False
            for info in infos:
                ip_str = info[4][0]
                ip = ipaddress.ip_address(ip_str)
                if ip.is_loopback:
                    if not allow_loopback:
                        return False
                    continue
                if (
                    ip.is_private
                    or ip.is_link_local
                    or ip.is_multicast
                    or ip.is_reserved
                    or ip.is_unspecified
                ):
                    return False
            return True
        except Exception:
            return True

    @staticmethod
    def _is_browser_unsupported_direct_container(url):
        try:
            ext = os.path.splitext(urlparse(str(url or "")).path)[1].lower()
            return ext in _UNSUPPORTED_WEB_PREVIEW_EXTENSIONS
        except Exception:
            return False

    def _can_use_preview_proxy(self):
        return bool(getattr(self, "browser_bridge_port", None) and requests is not None)

    def _stop_preview_proxy_session(self):
        lock = self._get_preview_proxy_lock()
        responses_to_close = []
        with lock:
            session = getattr(self, "_preview_proxy_session", None)
            if session is not None:
                session["active"] = False
                responses_to_close = list(session.get("active_responses") or ())
                session["active_responses"].clear()
            self._preview_proxy_session = None
        for resp in responses_to_close:
            try:
                resp.close()
            except Exception:
                pass

    def _start_preview_proxy_session(self, root_url, kind, headers):
        """Create a single-use authenticated local proxy session for the active web preview."""
        allow_loopback = self._is_loopback_allowed_for_current_input(root_url)
        if not self._is_safe_preview_proxy_url(root_url, allow_loopback=allow_loopback):
            return None
        self._stop_preview_proxy_session()
        port = getattr(self, "browser_bridge_port", None)
        if not port:
            return None
        parsed = urlparse(root_url)
        host = (parsed.hostname or "").lower()
        sid = secrets.token_urlsafe(12)
        token = secrets.token_urlsafe(24)
        clean_headers = {}
        if isinstance(headers, dict):
            for k, v in headers.items():
                if isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip():
                    clean_headers[k.strip()] = v.strip()
        if "User-Agent" not in {k.title(): k for k in clean_headers}:
            clean_headers.setdefault(
                "User-Agent",
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            )
        session = {
            "sid": sid,
            "token": token,
            "active": True,
            "root_url": root_url,
            "kind": kind,
            "headers": clean_headers,
            "allow_loopback": allow_loopback,
            "allowed_urls": {root_url},
            "allowed_hosts": {host} if host else set(),
            "active_responses": set(),
            "proxy_base": f"http://127.0.0.1:{port}",
        }
        with self._get_preview_proxy_lock():
            self._preview_proxy_session = session
        return f"http://127.0.0.1:{port}/preview-proxy?sid={quote(sid, safe='')}&t={quote(token, safe='')}&u={quote(root_url, safe='')}"

    def _register_proxy_allowed_url(self, session, url):
        allow_loopback = bool(session.get("allow_loopback")) and self._is_loopback_allowed_for_current_input(url)
        if not self._is_safe_preview_proxy_url(url, allow_loopback=allow_loopback):
            return False
        host = (urlparse(url).hostname or "").lower()
        with self._get_preview_proxy_lock():
            if not session.get("active"):
                return False
            if len(session["allowed_urls"]) < 4000:
                session["allowed_urls"].add(url)
            if host and len(session["allowed_hosts"]) < 64:
                session["allowed_hosts"].add(host)
        return True

    def _rewrite_m3u8_for_preview_proxy(self, playlist_text, base_url, session):
        sid = quote(session["sid"], safe="")
        token = quote(session["token"], safe="")
        proxy_base = session["proxy_base"]

        def make_proxied(raw_ref):
            resolved = urljoin(base_url, raw_ref.strip())
            if not self._register_proxy_allowed_url(session, resolved):
                return raw_ref
            return f"{proxy_base}/preview-proxy?sid={sid}&t={token}&u={quote(resolved, safe='')}"

        out_lines = []
        for raw_line in playlist_text.splitlines():
            stripped = raw_line.strip()
            if not stripped:
                out_lines.append("")
                continue
            if stripped.startswith("#"):
                if 'URI="' in stripped or 'uri="' in stripped:
                    rewritten = _M3U8_URI_ATTR_RE.sub(
                        lambda m: f'URI="{make_proxied(m.group(1))}"',
                        raw_line,
                    )
                    out_lines.append(rewritten)
                else:
                    out_lines.append(raw_line)
            else:
                out_lines.append(make_proxied(stripped))
        return "\n".join(out_lines) + "\n"

    def serve_preview_proxy(self, handler, head_only=False):
        """Serve authenticated loopback preview streams (HLS manifests + segments + Range media)."""
        def send_err(code, msg="Forbidden"):
            try:
                body = msg.encode("utf-8")
                handler.send_response(code)
                handler.send_header("Content-Type", "text/plain; charset=utf-8")
                handler.send_header("Content-Length", str(len(body)))
                handler.send_header("Access-Control-Allow-Origin", "*")
                handler.end_headers()
                if not head_only:
                    handler.wfile.write(body)
            except Exception:
                pass

        try:
            parsed_req = urlparse(handler.path)
            params = parse_qs(parsed_req.query, keep_blank_values=False)
            sid = (params.get("sid") or [""])[0]
            token = (params.get("t") or [""])[0]
            target_url = (params.get("u") or [""])[0]
        except Exception:
            send_err(400, "Bad Request")
            return

        lock = self._get_preview_proxy_lock()
        with lock:
            session = getattr(self, "_preview_proxy_session", None)
            if not session or not session.get("active"):
                send_err(410, "Preview session closed")
                return
            if not (
                sid
                and token
                and secrets.compare_digest(sid, session["sid"])
                and secrets.compare_digest(token, session["token"])
            ):
                send_err(403, "Invalid preview token")
                return
            allow_loopback = bool(session.get("allow_loopback")) and self._is_loopback_allowed_for_current_input(target_url)
            if not self._is_safe_preview_proxy_url(target_url, allow_loopback=allow_loopback):
                send_err(403, "Blocked target URL")
                return
            target_host = (urlparse(target_url).hostname or "").lower()
            if (
                target_url not in session["allowed_urls"]
                and target_host not in session["allowed_hosts"]
            ):
                send_err(403, "URL not permitted in active preview session")
                return
            upstream_headers = dict(session["headers"])

        if not self._resolved_host_is_public(target_host, allow_loopback=allow_loopback):
            send_err(403, "Blocked private destination")
            return

        client_range = handler.headers.get("Range")
        if client_range:
            upstream_headers["Range"] = client_range

        upstream_resp = None
        try:
            if head_only:
                upstream_resp = requests.head(
                    target_url,
                    headers=upstream_headers,
                    timeout=(8, 15),
                    allow_redirects=True,
                )
            else:
                upstream_resp = requests.get(
                    target_url,
                    headers=upstream_headers,
                    stream=True,
                    timeout=(8, 25),
                    allow_redirects=True,
                )
            final_url = str(getattr(upstream_resp, "url", "") or target_url)
            final_allow_loopback = bool(session.get("allow_loopback")) and self._is_loopback_allowed_for_current_input(final_url)
            if not self._is_safe_preview_proxy_url(final_url, allow_loopback=final_allow_loopback):
                upstream_resp.close()
                send_err(403, "Blocked redirect target")
                return
            self._register_proxy_allowed_url(session, final_url)

            with lock:
                if not session.get("active"):
                    upstream_resp.close()
                    send_err(410, "Preview session closed")
                    return
                session["active_responses"].add(upstream_resp)

            status_code = int(upstream_resp.status_code)
            raw_ct = str(upstream_resp.headers.get("Content-Type") or "").strip()
            ct_base = raw_ct.split(";", 1)[0].strip().lower()

            if head_only:
                handler.send_response(status_code)
                handler.send_header("Content-Type", raw_ct or "application/octet-stream")
                for h_name in ("Content-Length", "Content-Range", "Accept-Ranges"):
                    h_val = upstream_resp.headers.get(h_name)
                    if h_val:
                        handler.send_header(h_name, h_val)
                handler.send_header("Access-Control-Allow-Origin", "*")
                handler.send_header("Cache-Control", "no-store")
                handler.end_headers()
                return

            # Peek small prefix to detect M3U8 manifests even behind disguised URLs/MIME types
            looks_m3u8_by_meta = (
                "mpegurl" in ct_base
                or ".m3u8" in final_url.lower()
                or (session.get("kind") == "hls" and target_url == session.get("root_url"))
            )
            if status_code == 200 and looks_m3u8_by_meta:
                raw_bytes = upstream_resp.content
                if raw_bytes.lstrip()[:7] == b"#EXTM3U":
                    text = raw_bytes.decode("utf-8", errors="replace")
                    rewritten = self._rewrite_m3u8_for_preview_proxy(text, final_url, session)
                    out_bytes = rewritten.encode("utf-8")
                    handler.send_response(200)
                    handler.send_header("Content-Type", "application/vnd.apple.mpegurl; charset=utf-8")
                    handler.send_header("Content-Length", str(len(out_bytes)))
                    handler.send_header("Access-Control-Allow-Origin", "*")
                    handler.send_header("Cache-Control", "no-store")
                    handler.end_headers()
                    handler.wfile.write(out_bytes)
                    return
                # Not actually an M3U8 text manifest (e.g. direct binary body)
                out_ct = "application/octet-stream" if ct_base in _DISGUISED_SEGMENT_MIMES else (raw_ct or "application/octet-stream")
                handler.send_response(status_code)
                handler.send_header("Content-Type", out_ct)
                handler.send_header("Content-Length", str(len(raw_bytes)))
                handler.send_header("Access-Control-Allow-Origin", "*")
                handler.send_header("Cache-Control", "no-store")
                handler.end_headers()
                handler.wfile.write(raw_bytes)
                return

            # Stream binary segments or Range-capable direct media in 64KB chunks
            chunk_iter = upstream_resp.iter_content(chunk_size=65536)
            first_chunk = b""
            for ch in chunk_iter:
                if ch:
                    first_chunk = ch
                    break

            # Secondary M3U8 detection for extensionless / disguised sub-playlists (e.g. .txt/.png)
            if status_code == 200 and first_chunk.lstrip()[:7] == b"#EXTM3U":
                rest_chunks = [first_chunk]
                total_len = len(first_chunk)
                for ch in chunk_iter:
                    if not session.get("active"):
                        return
                    if ch:
                        rest_chunks.append(ch)
                        total_len += len(ch)
                        if total_len > 8 * 1024 * 1024:
                            break
                text = b"".join(rest_chunks).decode("utf-8", errors="replace")
                rewritten = self._rewrite_m3u8_for_preview_proxy(text, final_url, session)
                out_bytes = rewritten.encode("utf-8")
                handler.send_response(200)
                handler.send_header("Content-Type", "application/vnd.apple.mpegurl; charset=utf-8")
                handler.send_header("Content-Length", str(len(out_bytes)))
                handler.send_header("Access-Control-Allow-Origin", "*")
                handler.send_header("Cache-Control", "no-store")
                handler.end_headers()
                handler.wfile.write(out_bytes)
                return

            if session.get("kind") == "hls" and (not ct_base or ct_base in _DISGUISED_SEGMENT_MIMES):
                out_ct = "video/mp2t" if (first_chunk[:1] == b"\x47") else "application/octet-stream"
            else:
                out_ct = raw_ct or "application/octet-stream"

            handler.send_response(status_code)
            handler.send_header("Content-Type", out_ct)
            for h_name in ("Content-Length", "Content-Range", "Accept-Ranges"):
                h_val = upstream_resp.headers.get(h_name)
                if h_val:
                    handler.send_header(h_name, h_val)
            handler.send_header("Access-Control-Allow-Origin", "*")
            handler.send_header("Cache-Control", "no-store")
            handler.end_headers()

            if first_chunk and session.get("active"):
                handler.wfile.write(first_chunk)
            for chunk in chunk_iter:
                if not session.get("active"):
                    break
                if chunk:
                    handler.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as err:
            TECHNICAL_LOGGER.debug("Preview proxy error for %s: %s", target_url[:80], err)
            send_err(502, "Preview proxy upstream error")
        finally:
            if upstream_resp is not None:
                with lock:
                    if session is not None:
                        session["active_responses"].discard(upstream_resp)
                try:
                    upstream_resp.close()
                except Exception:
                    pass

    def _activate_embedded_web_preview(self, kind, video_url, audio_url="", log_label=""):
        if self.preview_process and self.preview_process.poll() is None:
            self.terminate_process_safely(self.preview_process, timeout=0.5)
        self.preview_process = None
        self.ffplay_hwnd = None
        self.preview_window_attached = False
        self.web_preview_kind = kind
        self.web_preview_video_url = video_url
        self.web_preview_audio_url = audio_url
        self.web_preview_active = True
        self.preview_active = True
        self.preview_paused = False
        self.web_preview_muted = False
        self.web_preview_generation = int(getattr(self, "web_preview_generation", 0) or 0) + 1
        self.live_preview_btn.configure(text="⏹ Stop", fg_color=UI_BUTTON, state="normal")
        self.pause_preview_btn.configure(
            text="⏸ Pause", fg_color=UI_BUTTON, hover_color=UI_BUTTON_HOVER
        )
        if log_label:
            self.log_message(log_label)

    def fallback_to_native_preview(self, reason="unsupported format"):
        """Seamless automatic fallback from embedded web preview to native ffplay."""
        if not getattr(self, "web_preview_active", False):
            return False
        native_args = getattr(self, "_last_preview_native_args", None)
        self._stop_preview_proxy_session()
        self.web_preview_active = False
        self.web_preview_muted = False
        self.preview_active = False
        self.preview_paused = False
        if not native_args:
            self.log_message(f"⚠️ Embedded live preview could not play this stream ({reason}).")
            self.restore_static_thumbnail()
            return False
        preview_url, preview_headers, allow_unusual_hls = native_args
        self._last_preview_native_args = None
        self.log_message(f"⚠️ Switching live preview to native player fallback ({reason}).")
        if self.start_preview(
            preview_url,
            preview_headers,
            allow_unusual_hls_segments=allow_unusual_hls,
        ):
            if sys.platform == "win32":
                self.live_preview_btn.configure(text="Loading...", state="disabled")
            else:
                self.live_preview_btn.configure(text="⏹ Stop", fg_color=UI_BUTTON)
            return True
        return False

    # -------------------- دوال التحكم بالمعاينة الحية (المعدلة) --------------------
    def toggle_live_preview(self):
        if getattr(self, "web_preview_active", False):
            self.close_preview()
            self.live_preview_btn.configure(text="▶ Live", fg_color=UI_BUTTON)
            return
        if self.preview_process and self.preview_process.poll() is None:
            self.close_preview()
            self.live_preview_btn.configure(text="▶ Live", fg_color=UI_BUTTON)
        else:
            url = self.url_entry.get().strip()
            if not url:
                self.notify_user("No URL to preview.", "warning", "Preview")
                return

            is_m3u8_url = bool(
                self.is_m3u8
                or (hasattr(self, "is_m3u8_stream_url") and self.is_m3u8_stream_url(url))
            )
            is_mpd_url = bool(
                (hasattr(self, "is_mpd_stream_url") and self.is_mpd_stream_url(url))
                or ".mpd" in url.lower()
            )
            is_fragmented_stream = is_m3u8_url or is_mpd_url
            referer = self.referer_entry.get().strip() if self.use_referer_var.get() else ""
            preview_headers = dict(self.get_browser_capture_http_headers(referer) or {})
            if hasattr(self, "get_request_args") and hasattr(self, "get_headers_from_ytdlp_args"):
                try:
                    preview_headers.update(self.get_headers_from_ytdlp_args(self.get_request_args()))
                except Exception:
                    pass

            # 1. HLS (M3U8): use embedded HTML5 web player via authenticated local proxy first,
            #    with automatic native ffplay fallback on exotic/unsupported codecs.
            if is_m3u8_url:
                if LivePreviewMixin._can_use_preview_proxy(self):
                    proxied_url = LivePreviewMixin._start_preview_proxy_session(self, url, "hls", preview_headers)
                    if proxied_url:
                        self._last_preview_native_args = (url, preview_headers, True)
                        LivePreviewMixin._activate_embedded_web_preview(
                            self,
                            "hls",
                            proxied_url,
                            "",
                            "▶️ Embedded web live preview started (HLS stream).",
                        )
                        return
                preview_url = url
                self.log_message("▶️ Using the captured stream context for live preview.")
            # 2. DASH (MPD): keep native ffplay path.
            elif is_mpd_url:
                preview_url = url
                self.log_message("▶️ Using the captured stream context for live preview.")
            # 3. Direct media URL extracted from Analyze (MP4/WEBM/M3U8/etc.):
            #    use embedded web player via local proxy for browser-playable formats,
            #    with automatic native ffplay fallback for unsupported containers/codecs.
            elif self.direct_video_url:
                direct_is_hls = bool(
                    (hasattr(self, "is_m3u8_stream_url") and self.is_m3u8_stream_url(self.direct_video_url))
                    or ".m3u8" in self.direct_video_url.lower()
                )
                direct_kind = "hls" if direct_is_hls else "direct"
                if (
                    LivePreviewMixin._can_use_preview_proxy(self)
                    and (direct_is_hls or not LivePreviewMixin._is_browser_unsupported_direct_container(self.direct_video_url))
                ):
                    proxied_url = LivePreviewMixin._start_preview_proxy_session(
                        self, self.direct_video_url, direct_kind, preview_headers
                    )
                    if proxied_url:
                        self._last_preview_native_args = (self.direct_video_url, preview_headers, direct_is_hls)
                        LivePreviewMixin._activate_embedded_web_preview(
                            self,
                            direct_kind,
                            proxied_url,
                            "",
                            f"▶️ Embedded web live preview started ({'HLS' if direct_is_hls else 'direct'} stream).",
                        )
                        return
                preview_url = self.direct_video_url
                self.log_message("▶️ Using extracted direct URL for preview.")
            # 4. Split-track video+audio (e.g. YouTube, OK.ru): synced embedded web player.
            elif getattr(self, "web_preview_video_url", ""):
                self._last_preview_native_args = None
                audio_u = getattr(self, "web_preview_audio_url", "")
                LivePreviewMixin._activate_embedded_web_preview(
                    self,
                    "synced_av",
                    self.web_preview_video_url,
                    audio_u,
                    (
                        "▶️ Embedded web live preview started (synced video + audio)."
                        if audio_u
                        else "▶️ Embedded web live preview started."
                    ),
                )
                return
            else:
                if getattr(self, "video_info", None) and getattr(self, "current_analysis_url", "") == url:
                    self.notify_user(
                        "Live preview is unavailable for this link; downloading works normally.",
                        "warning",
                        "Preview",
                    )
                else:
                    self.notify_user(
                        "Please click Analyze first to extract the direct video URL.",
                        "warning",
                        "Preview",
                    )
                return
            if self.start_preview(
                preview_url,
                preview_headers,
                allow_unusual_hls_segments=is_m3u8_url,
            ):
                # في ويندوز ننتظر نجاح الربط داخل منطقة المعاينة قبل إعلان التشغيل.
                if sys.platform == "win32":
                    self.live_preview_btn.configure(text="Loading...", state="disabled")
                else:
                    self.live_preview_btn.configure(text="⏹ Stop", fg_color=UI_BUTTON)

    def _compute_webview_preview_screen_rect(self, user32, parent_hwnd, rect):
        import ctypes
        from ctypes import wintypes

        if not rect or rect.get("hidden") or int(rect.get("width", 180)) <= 0 or int(rect.get("height", 112)) <= 0:
            return -10000, -10000, 10, 10
        real_parent = parent_hwnd if (isinstance(parent_hwnd, int) and parent_hwnd > 0) else 0
        if real_parent and hasattr(user32, "IsIconic") and bool(user32.IsIconic(real_parent)) is True:
            return -10000, -10000, 10, 10
        rx = int(rect.get("x", 0))
        ry = int(rect.get("y", 0))
        rw = max(10, int(rect.get("width", 180)))
        rh = max(10, int(rect.get("height", 112)))
        if real_parent:
            try:
                pt = wintypes.POINT(rx, ry)
                if bool(user32.ClientToScreen(real_parent, ctypes.byref(pt))) is True:
                    rx, ry = int(pt.x), int(pt.y)
            except Exception:
                pass
        return rx, ry, rw, rh

    def sync_preview_position(self, event=None):
        """تطبيق أبعاد المعاينة بعد انتهاء تغيير الحجم، لا أثناء كل حركة."""
        self.preview_sync_after_id = None
        if (sys.platform != "win32" or not self.ffplay_hwnd or
                not self.preview_process or self.preview_process.poll() is not None):
            return
        try:
            if "--hidden" in sys.argv:
                rect = getattr(self, "_gui_preview_rect", None)
                if rect:
                    user32, _ = self.get_preview_user32()
                    parent_hwnd = getattr(self, "_gui_host_hwnd", None) or user32.FindWindowW(None, "Video Downloader - v2.0")
                    rx, ry, rw, rh = self._compute_webview_preview_screen_rect(user32, parent_hwnd, rect)
                    user32.MoveWindow(self.ffplay_hwnd, rx, ry, rw, rh, True)
                return
            self.left_frame.update_idletasks()
            width = max(1, self.left_frame.winfo_width())
            height = max(1, self.left_frame.winfo_height() - self.preview_control_height)
            user32, _ = self.get_preview_user32()
            user32.MoveWindow(
                self.ffplay_hwnd, 0, self.preview_control_height, width, height, True
            )
        except Exception:
            pass

    @staticmethod
    def get_preview_user32():
        """تهيئة دوال ويندوز بأنواع مقابض صحيحة على أنظمة 64 بت."""
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        enum_callback = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HWND, wintypes.LPARAM
        )
        user32.EnumWindows.argtypes = [enum_callback, wintypes.LPARAM]
        user32.EnumWindows.restype = wintypes.BOOL
        user32.GetWindowThreadProcessId.argtypes = [
            wintypes.HWND, ctypes.POINTER(wintypes.DWORD)
        ]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.IsIconic.restype = wintypes.BOOL
        user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        user32.FindWindowW.restype = wintypes.HWND
        user32.BringWindowToTop.argtypes = [wintypes.HWND]
        user32.BringWindowToTop.restype = wintypes.BOOL
        user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
        user32.ClientToScreen.restype = wintypes.BOOL
        user32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
        user32.SetParent.restype = wintypes.HWND
        user32.GetParent.argtypes = [wintypes.HWND]
        user32.GetParent.restype = wintypes.HWND
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongW.restype = ctypes.c_long
        user32.SetWindowLongW.argtypes = [
            wintypes.HWND, ctypes.c_int, ctypes.c_long
        ]
        user32.SetWindowLongW.restype = ctypes.c_long
        if hasattr(user32, "SetWindowLongPtrW"):
            user32.SetWindowLongPtrW.argtypes = [
                wintypes.HWND, ctypes.c_int, wintypes.HANDLE
            ]
            user32.SetWindowLongPtrW.restype = wintypes.HANDLE
        user32.SetWindowPos.argtypes = [
            wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, ctypes.c_uint,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL
        user32.MoveWindow.argtypes = [
            wintypes.HWND, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, wintypes.BOOL,
        ]
        user32.MoveWindow.restype = wintypes.BOOL
        user32.PostMessageW.argtypes = [
            wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
        ]
        user32.PostMessageW.restype = wintypes.BOOL
        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetAncestor.restype = wintypes.HWND
        return user32, enum_callback

    def is_preview_host_active(self):
        """اعتبار الواجهة والمشغل المضمّن مساحة واحدة، ومنع الأزرار خارجها."""
        try:
            if not self.window.winfo_viewable() or self.window.state() == "iconic":
                return False
            if sys.platform != "win32":
                return self.window.focus_displayof() is not None

            user32, _ = self.get_preview_user32()
            foreground = user32.GetForegroundWindow()
            if not foreground:
                return False
            host_windows = {self.window.winfo_id()}
            if hasattr(self, "preview_hover_window") and self.preview_hover_window:
                host_windows.add(self.preview_hover_window.winfo_id())
            if self.ffplay_hwnd:
                host_windows.add(self.ffplay_hwnd)

            # لا نعتمد على النافذة الجذرية فقط: بعد SetParent يصبح مشغّل الفيديو
            # ابناً للواجهة، وقد يكون هو النافذة ذات التركيز أثناء العرض أو الإيقاف.
            current_window = foreground
            visited = set()
            while current_window and current_window not in visited:
                if current_window in host_windows:
                    return True
                visited.add(current_window)
                current_window = user32.GetParent(current_window)
            return False
        except Exception:
            return False

    def on_preview_host_focus_out(self, event=None):
        """إخفاء الأزرار عند الانتقال إلى برنامج آخر، مع تأخير صغير لتجنب تبديل التركيز الداخلي."""
        self.window.after(50, self.hide_preview_buttons_if_inactive)

    def on_preview_host_hidden(self, event=None):
        """لا تبقى الأزرار مرئية عند تصغير البرنامج أو إخفائه."""
        self.hide_preview_buttons()

    def hide_preview_buttons_if_inactive(self):
        if not self.is_preview_host_active():
            self.hide_preview_buttons()

    def find_preview_window(self, include_hidden=False):
        """البحث عن نافذة المشغل بواسطة رقم عمليته، لا بعنوانها المتغير."""
        if sys.platform != "win32" or not self.preview_process:
            return None
        try:
            import ctypes
            from ctypes import wintypes

            target_pid = self.preview_process.pid
            found_window = []
            user32, callback_type = self.get_preview_user32()

            def find_window(hwnd, _):
                process_id = wintypes.DWORD()
                user32.GetWindowThreadProcessId(
                    hwnd, ctypes.byref(process_id)
                )
                if process_id.value == target_pid and (
                    include_hidden or user32.IsWindowVisible(hwnd)
                ):
                    found_window.append(hwnd)
                    return False
                return True

            user32.EnumWindows(callback_type(find_window), 0)
            return found_window[0] if found_window else None
        except Exception:
            return None

    def attach_preview_window(self):
        """ربط نافذة المشغل الخارجي داخل إطار المعاينة في ويندوز."""
        if (sys.platform != "win32" or not self.preview_process or
                self.preview_process.poll() is not None or self.ffplay_hwnd):
            return

        try:
            # بعض بثوث MPD تنشئ نافذة المشغل بعد وصول أول إطار فيديو، وليس عند بدء الصوت.
            # بعد مهلة قصيرة نقبل أيضاً نافذة غير مرئية لأنها بدأت خارج الشاشة عمداً.
            include_hidden = self.preview_attach_attempts >= 20
            hwnd = self.find_preview_window(include_hidden=include_hidden)
            if hwnd:
                GWL_STYLE = -16
                WS_CHILD = 0x40000000
                WS_POPUP = 0x80000000
                SWP_NOACTIVATE = 0x0010
                SWP_FRAMECHANGED = 0x0020
                SWP_SHOWWINDOW = 0x0040

                user32, _ = self.get_preview_user32()

                if "--hidden" in sys.argv:
                    parent_hwnd = getattr(self, "_gui_host_hwnd", None)
                    if not parent_hwnd:
                        parent_hwnd = user32.FindWindowW(None, "Video Downloader - v2.0")
                    if not parent_hwnd:
                        raise RuntimeError("Modern UI Form window not found for preview docking")

                    GWL_EXSTYLE = -20
                    GWLP_HWNDPARENT = -8
                    WS_CAPTION = 0x00C00000
                    WS_THICKFRAME = 0x00040000
                    WS_EX_TOOLWINDOW = 0x00000080
                    WS_EX_NOACTIVATE = 0x08000000
                    WS_EX_APPWINDOW = 0x00040000

                    style = user32.GetWindowLongW(hwnd, GWL_STYLE)
                    new_style = ctypes.c_long((style & ~(WS_CHILD | WS_CAPTION | WS_THICKFRAME)) | WS_POPUP).value
                    user32.SetWindowLongW(hwnd, GWL_STYLE, new_style)

                    ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                    new_ex_style = ctypes.c_long((ex_style & ~WS_EX_APPWINDOW) | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE).value
                    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_ex_style)

                    if hasattr(user32, "SetWindowLongPtrW"):
                        user32.SetWindowLongPtrW(hwnd, GWLP_HWNDPARENT, parent_hwnd)
                    else:
                        user32.SetWindowLongW(hwnd, GWLP_HWNDPARENT, parent_hwnd)

                    self.ffplay_hwnd = hwnd
                    self.preview_window_attached = True

                    rect = getattr(self, "_gui_preview_rect", None) or {}
                    rx, ry, rw, rh = self._compute_webview_preview_screen_rect(user32, parent_hwnd, rect)

                    user32.SetWindowPos(
                        hwnd, 0, rx, ry, rw, rh,
                        SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_SHOWWINDOW,
                    )
                    self.activate_preview_if_ready()
                    return

                parent_hwnd = self.left_frame.winfo_id()
                user32.SetParent(hwnd, parent_hwnd)
                style = user32.GetWindowLongW(hwnd, GWL_STYLE)
                new_style = ctypes.c_long((style & ~WS_POPUP) | WS_CHILD).value
                user32.SetWindowLongW(
                    hwnd, GWL_STYLE, new_style
                )
                if user32.GetParent(hwnd) != parent_hwnd:
                    raise RuntimeError("Windows rejected the preview parent window")

                self.ffplay_hwnd = hwnd
                self.preview_window_attached = True
                self.left_frame.update_idletasks()
                preview_height = max(
                    1, self.left_frame.winfo_height() - self.preview_control_height
                )
                user32.SetWindowPos(
                    hwnd, 0, 0, self.preview_control_height,
                    self.left_frame.winfo_width(), preview_height,
                    SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_SHOWWINDOW,
                )
                self.activate_preview_if_ready()
                return
        except Exception as error:
            # خطأ الربط قد يكون مؤقتاً أثناء تهيئة سطح الفيديو؛ نستمر في المحاولة.
            self.preview_attach_last_error = str(error)

        self.preview_attach_attempts += 1
        if self.preview_attach_attempts < 120:
            self.window.after(75, self.attach_preview_window)
        else:
            detail = getattr(self, "preview_attach_last_error", "")
            message = "⚠️ Preview window could not be attached after 9 seconds."
            if detail:
                message += f" Last error: {detail}"
            self.log_message(message)
            process = self.preview_process
            self.terminate_process_safely(process, timeout=0.5)
            self.finish_preview(process)

    def schedule_preview_position_sync(self, event=None):
        """تأجيل تحريك نافذة الفيديو حتى يستقر تغيير حجم النافذة."""
        if self.preview_sync_after_id:
            try:
                self.window.after_cancel(self.preview_sync_after_id)
            except Exception:
                pass
            self.preview_sync_after_id = None
        if not self.preview_active or not self.ffplay_hwnd:
            return
        self.preview_sync_after_id = self.window.after(
            120, self.sync_preview_position
        )

    def finish_preview(self, process):
        """تنظيف واجهة المعاينة بعد انتهاء العملية الحالية فقط."""
        if process is not self.preview_process:
            return
        if self.preview_sync_after_id:
            try:
                self.window.after_cancel(self.preview_sync_after_id)
            except Exception:
                pass
            self.preview_sync_after_id = None
        self.restore_static_thumbnail()
        self.live_preview_btn.configure(text="▶ Live", fg_color=UI_BUTTON, state="normal")
        self.preview_paused = False
        self.hide_preview_buttons()
        self.preview_process = None
        self.ffplay_hwnd = None
        self.preview_window_title = None
        self.preview_active = False
        self.preview_window_attached = False
        self.preview_media_verified = False

    def activate_preview_if_ready(self):
        """إظهار أدوات المعاينة فقط بعد ربط النافذة وفك إطار فيديو حقيقي."""
        if not self.preview_process or self.preview_process.poll() is not None:
            return
        if not self.preview_media_verified:
            return
        if sys.platform == "win32" and not self.preview_window_attached:
            return
        if self.preview_active:
            return
        self.preview_active = True
        self.show_preview_buttons()
        self.live_preview_btn.configure(text="⏹ Stop", fg_color=UI_BUTTON, state="normal")
        self.log_message("▶️ Live preview is active after a real video frame was verified.")

    def verify_preview_media(
        self, process, url, referer, request_headers, allow_unusual_hls_segments,
        preview_generation, analysis_id,
    ):
        """يتحقق من وجود إطار فيديو صالح قبل إعلان نجاح المعاينة الحية."""
        def verify():
            verified = False
            details = []
            for offset in (20, 24, 1):
                if (
                    preview_generation != self.preview_generation
                    or analysis_id != self.analysis_id
                    or process is not self.preview_process
                    or process.poll() is not None
                ):
                    return
                cmd = [
                    "ffmpeg", "-v", "error", "-rw_timeout", "15000000",
                    *self.get_ffmpeg_stream_request_args(
                        referer,
                        allow_unusual_hls_segments=allow_unusual_hls_segments,
                    ),
                    "-ss", str(offset), "-i", url,
                    "-an", "-sn", "-dn", "-frames:v", "1", "-pix_fmt", "rgb24",
                    "-f", "image2pipe", "-vcodec", "png", "-",
                ]
                try:
                    check_process = subprocess.Popen(
                        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        **get_platform_flags()
                    )
                    if not self.register_preview_aux_process(
                        preview_generation, check_process
                    ):
                        return
                    stdout_data, stderr_data = check_process.communicate(timeout=18)
                    if check_process.returncode == 0 and stdout_data:
                        image = Image.open(io.BytesIO(stdout_data))
                        image.load()
                        if not self.is_nearly_black_snapshot(image):
                            verified = True
                            break
                    details.append(f"{offset}s returned no usable frame")
                except subprocess.TimeoutExpired:
                    self.terminate_process_safely(check_process, timeout=0.5)
                    details.append(f"{offset}s timed out")
                except Exception as error:
                    details.append(f"{offset}s: {error}")
                finally:
                    if 'check_process' in locals():
                        self.unregister_preview_aux_process(
                            preview_generation, check_process
                        )

            def complete():
                if (
                    preview_generation != self.preview_generation
                    or analysis_id != self.analysis_id
                    or process is not self.preview_process
                    or process.poll() is not None
                ):
                    return
                if verified:
                    self.preview_media_verified = True
                    self.activate_preview_if_ready()
                    return
                summary = "; ".join(details) or "no usable video frame"
                TECHNICAL_LOGGER.warning("Live preview verification failed | %s", summary)
                self.log_message("⚠️ Live preview was stopped because no real video frame could be verified.")
                self.terminate_process_safely(process, timeout=0.5)
                self.finish_preview(process)
                self.restore_static_thumbnail(
                    "🎬 Preview unavailable\n(video frame could not be verified)"
                )

            self.window.after(0, complete)

        threading.Thread(target=verify, daemon=True).start()

    def start_preview(
        self,
        url,
        request_headers=None,
        allow_unusual_hls_segments=False,
    ):
        try:
            if not self.find_executable("ffplay"):
                self.log_message("⚠️ ffplay not found. Cannot preview.")
                return False
            
            preview_generation = self.begin_preview_generation()
            analysis_id = self.analysis_id
            self.current_preview_url = url
            
            if self.preview_process and self.preview_process.poll() is None:
                self.terminate_process_safely(self.preview_process, timeout=0.5)

            if "--hidden" in sys.argv and hasattr(self, "_gui_preview_rect") and self._gui_preview_rect:
                width = max(10, int(self._gui_preview_rect.get("width", 180)))
                height = max(10, int(self._gui_preview_rect.get("height", 112)))
            else:
                self.left_frame.update_idletasks()
                width = self.left_frame.winfo_width()
                height = self.left_frame.winfo_height()
                if width <= 1:
                    width = 280
                    height = 210
                height = max(1, height - self.preview_control_height)

            self.ffplay_hwnd = None
            self.preview_attach_attempts = 0
            self.preview_attach_last_error = ""
            self.preview_window_attached = False
            self.preview_media_verified = False
            self.preview_window_title = f"VideoDownloaderPreview-{time.monotonic_ns()}"

            cmd = [
                "ffplay",
                "-window_title", self.preview_window_title,
                "-noborder",
                "-x", str(width),
                "-y", str(height),
                "-v", "quiet",
            ]
            if request_headers:
                user_agent = request_headers.get("User-Agent") or request_headers.get("user-agent")
                if user_agent:
                    cmd.extend(["-user_agent", user_agent])
                header_lines = "\r\n".join(
                    f"{name}: {value}"
                    for name, value in request_headers.items()
                    if name and value and name.lower() != "user-agent"
                )
                if header_lines:
                    cmd.extend(["-headers", header_lines + "\r\n"])
            # بعض قوائم البث تستخدم امتدادات مموهة للمقاطع. هذه خيارات خاصة
            # بالمقاطع نفسها، وتُطبَّق على معاينة هذا النوع فقط؛ لا تغير التنزيل
            # ولا روابط الفيديو العادية أو قوائم DASH.
            if allow_unusual_hls_segments:
                cmd.extend([
                    "-allowed_segment_extensions", "ALL",
                    "-extension_picky", "0",
                ])
            cmd.append(url)
            # في ويندوز تبدأ النافذة خارج الشاشة، فلا يظهر أي وميض قبل ربطها
            # داخل إطار المعاينة. تظهر لأول مرة من خلال SetWindowPos بعد الربط.
            if sys.platform == "win32":
                cmd[8:8] = ["-left", "-10000", "-top", "-10000"]
            else:
                # خارج ويندوز تبقى المعاينة نافذة مستقلة في موضع الإطار.
                cmd[8:8] = [
                    "-left", str(self.left_frame.winfo_rootx()),
                    "-top", str(self.left_frame.winfo_rooty()),
                ]
            
            flags = get_platform_flags()
            self.preview_process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **flags)
            # لا نعلن نجاح المعاينة لمجرد إنشاء نافذة؛ يلزم فك إطار فيديو فعلياً.
            self.preview_active = False
            self.preview_paused = False
            self.pause_preview_btn.configure(
                text="⏸ Pause", fg_color=UI_BUTTON, hover_color=UI_BUTTON_HOVER
            )
            
            self.clear_thumbnail("🎥 Verifying live preview…", forget_saved=False)

            # ينتظر قليلاً حتى ينشئ المشغل نافذته، ثم يربطها بالإطار.
            if sys.platform == "win32":
                self.window.after(100, self.attach_preview_window)

            if (
                self.verified_snapshot_url == url
                and self.verified_snapshot_analysis_id == analysis_id
            ):
                self.preview_media_verified = True
                self.activate_preview_if_ready()
            else:
                self.verify_preview_media(
                    self.preview_process,
                    url,
                    (request_headers or {}).get("Referer", ""),
                    request_headers or {},
                    allow_unusual_hls_segments,
                    preview_generation,
                    analysis_id,
                )
            
            # البدء في التحقق من مرور الماوس أثناء المعاينة الحية
            self.window.after(100, self.check_hover_during_preview)
            
            process = self.preview_process

            def monitor_preview():
                if process:
                    process.wait()
                    self.window.after(0, lambda: self.finish_preview(process))
            threading.Thread(target=monitor_preview, daemon=True).start()
            if sys.platform == "win32":
                self.log_message("⏳ Live preview process launched; waiting for attachment.")
            else:
                self.log_message("▶️ Live preview started.")
            return True
        except Exception as e:
            self.log_message(f"❌ Failed to start preview: {str(e)}")
            self.preview_active = False
            self.live_preview_btn.configure(text="▶ Live", fg_color=UI_BUTTON, state="normal")
            return False


    def begin_preview_generation(self):
        self.cancel_preview_aux_processes(invalidate=True)
        return self.preview_generation

    def register_preview_aux_process(self, generation, process):
        if not process:
            return False
        with self.preview_aux_process_lock:
            active = generation == self.preview_generation
            if active:
                self.preview_aux_processes.setdefault(generation, set()).add(process)
        if not active:
            self.terminate_process_safely(process)
        return active

    def unregister_preview_aux_process(self, generation, process):
        with self.preview_aux_process_lock:
            processes = self.preview_aux_processes.get(generation)
            if processes is not None:
                processes.discard(process)
                if not processes:
                    self.preview_aux_processes.pop(generation, None)

    def cancel_preview_aux_processes(self, invalidate=True):
        with self.preview_aux_process_lock:
            if invalidate:
                self.preview_generation += 1
            processes = {
                process
                for generation_processes in self.preview_aux_processes.values()
                for process in generation_processes
            }
            self.preview_aux_processes.clear()
        for process in processes:
            self.terminate_process_safely(process)


    def close_preview(self, clear_snapshot=False):
        self.cancel_preview_aux_processes(invalidate=True)
        LivePreviewMixin._stop_preview_proxy_session(self)
        was_web_preview = bool(getattr(self, "web_preview_active", False))
        was_kind = str(getattr(self, "web_preview_kind", "") or "")
        self.web_preview_active = False
        self.web_preview_muted = False
        self._last_preview_native_args = None
        if clear_snapshot or was_kind in ("hls", "direct"):
            self.web_preview_kind = ""
            if clear_snapshot or was_kind in ("hls", "direct"):
                self.web_preview_video_url = ""
                self.web_preview_audio_url = ""
        if self.preview_sync_after_id:
            try:
                self.window.after_cancel(self.preview_sync_after_id)
            except Exception:
                pass
            self.preview_sync_after_id = None
        process = self.preview_process
        self.preview_process = None
        self.ffplay_hwnd = None
        self.preview_window_title = None
        self.preview_active = False
        if process and process.poll() is None:
            self.terminate_process_safely(process, timeout=0.5)
            self.log_message("🛑 Live preview stopped.")
        elif was_web_preview:
            self.log_message("🛑 Embedded live preview stopped.")
        self.live_preview_btn.configure(text="▶ Live", fg_color=UI_BUTTON, state="normal")
        self.preview_paused = False
        self.pause_preview_btn.configure(
            text="⏸ Pause", fg_color=UI_BUTTON, hover_color=UI_BUTTON_HOVER
        )
        self.hide_preview_buttons()
        if clear_snapshot:
            self.clear_thumbnail()
            self.log_message("🖼️ Preview snapshot cleared.")
        else:
            self.restore_static_thumbnail()

    def send_preview_key(self, virtual_key, character, scan_code):
        """إرسال اختصار للمشغّل المضمّن حتى لو كان التركيز على واجهة التطبيق."""
        if (sys.platform != "win32" or not self.preview_process or
                self.preview_process.poll() is not None or not self.ffplay_hwnd):
            return False
        try:
            WM_KEYDOWN = 0x0100
            WM_KEYUP = 0x0101
            WM_CHAR = 0x0102
            key_down = 1 | (scan_code << 16)
            key_up = key_down | (1 << 30) | (1 << 31)
            user32, _ = self.get_preview_user32()
            user32.PostMessageW(self.ffplay_hwnd, WM_KEYDOWN, virtual_key, key_down)
            user32.PostMessageW(self.ffplay_hwnd, WM_CHAR, ord(character), key_down)
            user32.PostMessageW(self.ffplay_hwnd, WM_KEYUP, virtual_key, key_up)
            return True
        except Exception:
            return False

    def handle_preview_keyboard(self, event):
        """اختصارات المعاينة عندما يكون البرنامج هو النافذة النشطة."""
        if not self.preview_active:
            return None
        key = event.keysym.lower()
        keycode = event.keycode
        if key == "space" or keycode == 32:
            self.toggle_preview_pause()
            return "break"
        # استخدام رقم المفتاح الفيزيائي يجعل الكتم يعمل حتى مع لوحة مفاتيح عربية.
        if key == "m" or keycode == 77:
            self.toggle_preview_mute()
            return "break"
        if key in ("x", "q", "escape") or keycode in (81, 88):
            self.close_preview()
            return "break"
        return None

    def toggle_preview_pause(self):
        if getattr(self, "web_preview_active", False):
            self.preview_paused = not self.preview_paused
            if self.preview_paused:
                self.pause_preview_btn.configure(
                    text="▶ Resume", fg_color=UI_BUTTON, hover_color=UI_BUTTON_HOVER
                )
            else:
                self.pause_preview_btn.configure(
                    text="⏸ Pause", fg_color=UI_BUTTON, hover_color=UI_BUTTON_HOVER
                )
            return
        if self.send_preview_key(0x20, " ", 0x39):
            self.preview_paused = not self.preview_paused
            if self.preview_paused:
                self.pause_preview_btn.configure(
                    text="▶ Resume", fg_color=UI_BUTTON, hover_color=UI_BUTTON_HOVER
                )
            else:
                self.pause_preview_btn.configure(
                    text="⏸ Pause", fg_color=UI_BUTTON, hover_color=UI_BUTTON_HOVER
                )

    def toggle_preview_mute(self):
        if getattr(self, "web_preview_active", False):
            self.web_preview_muted = not bool(getattr(self, "web_preview_muted", False))
            return
        self.send_preview_key(0x4D, "m", 0x32)




    def show_preview_buttons(self, event=None):
        """إظهار أدوات المعاينة داخل إطار البرنامج نفسه فقط."""
        if self.preview_active:
            self.live_preview_btn.place_forget()
            self.close_preview_btn.place(relx=0.0, y=5, x=2, anchor="nw")
            self.pause_preview_btn.place(relx=1.0, y=5, x=0, anchor="ne")
            self.close_preview_btn.lift()
            self.pause_preview_btn.lift()
        else:
            self.pause_preview_btn.place_forget()
            self.close_preview_btn.place(relx=0.0, y=5, x=2, anchor="nw")
            self.live_preview_btn.place(relx=1.0, y=5, x=0, anchor="ne")
            self.close_preview_btn.lift()
            self.live_preview_btn.lift()

    def hide_preview_buttons(self, event=None):
        self.close_preview_btn.place_forget()
        self.live_preview_btn.place_forget()
        self.pause_preview_btn.place_forget()

    def on_mouse_enter_preview(self, event=None):
        self.show_preview_buttons()

    def on_mouse_leave_preview(self, event=None):
        try:
            x = self.left_frame.winfo_pointerx() - self.left_frame.winfo_rootx()
            y = self.left_frame.winfo_pointery() - self.left_frame.winfo_rooty()
            w = self.left_frame.winfo_width()
            h = self.left_frame.winfo_height()
            if x < 0 or x >= w or y < 0 or y >= h:
                self.hide_preview_buttons()
        except Exception as error:
            TECHNICAL_LOGGER.debug("Preview hover leave check failed: %s", error)
            self.hide_preview_buttons()

    def check_hover_during_preview(self):
        if not self.preview_active:
            return
        try:
            x = self.left_frame.winfo_pointerx() - self.left_frame.winfo_rootx()
            y = self.left_frame.winfo_pointery() - self.left_frame.winfo_rooty()
            w = self.left_frame.winfo_width()
            h = self.left_frame.winfo_height()
            if 0 <= x < w and 0 <= y < h:
                self.show_preview_buttons()
            else:
                self.hide_preview_buttons()
        except Exception as error:
            TECHNICAL_LOGGER.debug("Preview hover polling failed: %s", error)
        self.window.after(100, self.check_hover_during_preview)
