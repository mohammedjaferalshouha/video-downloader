import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from bridge_server import create_bridge_handler


class BridgeStub:
    browser_bridge_token = "test-token"

    def __init__(self):
        self.window = type("Window", (), {"after": lambda *_args: None})()

    def get_gui_state_payload(self):
        return {"ok": True, "status": "Ready"}

    def handle_gui_action(self, payload):
        return {"ok": True, "action": payload.get("action")}

    def inspect_browser_media_context(self, context):
        return {"ok": True, "url": context.url}

    def enqueue_browser_download(self, payload):
        return None

    def apply_browser_media_capture(self, payload):
        return None


class BridgeServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = BridgeStub()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), create_bridge_handler(cls.app))
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def request(self, path, token=None, payload=None, origin=None):
        headers = {"X-Browser-Media-Extractor": "1"}
        if token is not None:
            headers["X-Bridge-Token"] = token
        if payload is not None:
            headers["Content-Type"] = "application/json"
        if origin:
            headers["Origin"] = origin
        data = json.dumps(payload).encode() if payload is not None else None
        request = Request(self.base_url + path, data=data, headers=headers)
        return urlopen(request, timeout=2)

    def test_bridge_info_and_state_require_local_bridge_header_and_token(self):
        with self.request("/bridge-info") as response:
            info = json.loads(response.read())
        self.assertEqual(info["token"], "test-token")

        with self.request("/gui/state", token="test-token") as response:
            state = json.loads(response.read())
        self.assertEqual(state["status"], "Ready")

        with self.assertRaises(HTTPError) as raised:
            self.request("/gui/state", token="wrong")
        self.assertEqual(raised.exception.code, 403)

    def test_action_endpoint_preserves_json_action_contract(self):
        with self.request(
            "/gui/action", token="test-token", payload={"action": "home", "data": {}}
        ) as response:
            result = json.loads(response.read())
        self.assertEqual(result, {"ok": True, "action": "home"})

    def test_ordinary_web_page_origin_is_rejected(self):
        with self.assertRaises(HTTPError) as raised:
            self.request("/bridge-info", origin="https://example.test")
        self.assertEqual(raised.exception.code, 403)


if __name__ == "__main__":
    unittest.main()
