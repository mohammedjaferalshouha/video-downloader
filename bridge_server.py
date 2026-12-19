"""Authenticated loopback HTTP bridge used by the browser extension and web UI."""

from __future__ import annotations

import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from media_context import MediaContext, MediaContextError


def create_bridge_handler(app):
    class BrowserMediaBridgeHandler(BaseHTTPRequestHandler):
        extension_client_header = "X-Browser-Media-Extractor"

        def _allowed_origin(self):
            origin = self.headers.get("Origin", "")
            if origin.startswith(("chrome-extension://", "moz-extension://")):
                return origin
            return None

        def _bridge_client_origin(self):
            extension_origin = self._allowed_origin()
            if extension_origin:
                return extension_origin
            if (
                not self.headers.get("Origin")
                and self.headers.get(self.extension_client_header) == "1"
            ):
                return "*"
            return None

        def _reply(self, status, payload):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            allowed_origin = self._bridge_client_origin()
            if allowed_origin:
                self.send_header("Access-Control-Allow-Origin", allowed_origin)
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):
            if self.path.startswith("/preview-proxy") and self.client_address[0] == "127.0.0.1":
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Range, Content-Type")
                self.end_headers()
                return
            allowed_origin = self._bridge_client_origin()
            if not allowed_origin:
                self.send_response(403)
                self.end_headers()
                return
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", allowed_origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header(
                "Access-Control-Allow-Headers",
                "Content-Type, X-Bridge-Token, X-Browser-Media-Extractor",
            )
            self.end_headers()

        def _authorized_local_client(self):
            return bool(
                self._bridge_client_origin()
                and self.client_address[0] == "127.0.0.1"
            )

        def _authorized_token(self):
            provided = self.headers.get("X-Bridge-Token", "")
            return secrets.compare_digest(provided, app.browser_bridge_token)

        def do_HEAD(self):
            if self.path.startswith("/preview-proxy") and self.client_address[0] == "127.0.0.1":
                if hasattr(app, "serve_preview_proxy"):
                    app.serve_preview_proxy(self, head_only=True)
                    return
            self.send_response(404)
            self.end_headers()

        def do_GET(self):
            if self.path.startswith("/preview-proxy"):
                if self.client_address[0] != "127.0.0.1" or not hasattr(app, "serve_preview_proxy"):
                    self._reply(403, {"ok": False})
                    return
                app.serve_preview_proxy(self, head_only=False)
                return
            if not self._authorized_local_client():
                self._reply(403, {"ok": False})
                return
            if self.path == "/bridge-info":
                self._reply(200, {"ok": True, "token": app.browser_bridge_token})
                return
            if not self._authorized_token():
                self._reply(403, {"ok": False})
                return
            if self.path == "/gui/state":
                self._reply(200, app.get_gui_state_payload())
                return
            self._reply(404, {"ok": False})

        def do_POST(self):
            if not self._authorized_local_client() or self.path not in {
                "/capture", "/queue", "/inspect", "/gui/action", "/direct-download",
            }:
                self._reply(403, {"ok": False})
                return
            if not self._authorized_token():
                self._reply(403, {"ok": False})
                return
            try:
                content_length = int(self.headers.get("Content-Length", "0"))
                if content_length <= 0 or content_length > 524288:
                    raise ValueError("Invalid request size")
                raw_payload = json.loads(self.rfile.read(content_length).decode("utf-8"))
                if self.path == "/gui/action":
                    self._reply(200, app.handle_gui_action(raw_payload))
                    return
                if self.path == "/direct-download":
                    self._reply(200, app.handle_direct_download_request(raw_payload))
                    return
                media_context = MediaContext.from_bridge_payload(raw_payload)
                payload = media_context.as_app_payload()
                if self.path == "/inspect":
                    self._reply(200, app.inspect_browser_media_context(media_context))
                    return
                if self.path == "/queue":
                    app.window.after(0, lambda payload=payload: app.enqueue_browser_download(payload))
                    self._reply(200, {"ok": True, "queued": True})
                else:
                    app.window.after(0, lambda payload=payload: app.apply_browser_media_capture(payload))
                    self._reply(200, {"ok": True})
            except (ValueError, MediaContextError, json.JSONDecodeError):
                self._reply(400, {"ok": False})

        def log_message(self, format, *args):
            return

    return BrowserMediaBridgeHandler


def start_browser_media_bridge(app):
    app.browser_bridge_server = None
    app.browser_bridge_port = None
    handler = create_bridge_handler(app)
    for port in range(8765, 8776):
        try:
            app.browser_bridge_server = ThreadingHTTPServer(("127.0.0.1", port), handler)
            app.browser_bridge_port = port
            break
        except OSError:
            continue
    if not app.browser_bridge_server:
        app.log_message("⚠️ Browser Media Extractor bridge could not find a free local port.")
        return False
    app.browser_bridge_thread = threading.Thread(
        target=app.browser_bridge_server.serve_forever,
        daemon=True,
        name="browser-media-bridge",
    )
    app.browser_bridge_thread.start()
    app.log_message(
        f"Browser Media Extractor bridge is ready on local port {app.browser_bridge_port}."
    )
    return True


def stop_browser_media_bridge(app):
    server = getattr(app, "browser_bridge_server", None)
    if not server:
        return
    server.shutdown()
    server.server_close()
    app.browser_bridge_server = None
