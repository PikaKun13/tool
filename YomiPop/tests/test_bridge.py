"""右クリックメニューの窓口（bridge.py）。本物のソケットで、空いているポートを使う。"""

import http.client
import os
import sys
import threading
import unittest
import urllib.parse
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from yomipop.bridge import Bridge  # noqa: E402


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.received: list[tuple[str, str]] = []
        self.arrived = threading.Event()

        def on_text(text, client):
            self.received.append((text, client))
            self.arrived.set()

        self.bridge = Bridge(on_text, port=0)
        self.assertTrue(self.bridge.start())
        self.addCleanup(self.bridge.stop)

    def post(self, body: str, headers: dict | None = None, path: str = "/read", method: str = "POST") -> int:
        connection = http.client.HTTPConnection("127.0.0.1", self.bridge.port, timeout=3)
        try:
            base = {"Content-Type": "application/x-www-form-urlencoded", "X-YomiPop": "test"}
            base.update(headers or {})
            connection.request(method, path, body=body.encode("ascii"),
                               headers={k: v for k, v in base.items() if v is not None})
            return connection.getresponse().status
        finally:
            connection.close()

    def test_japanese_text_arrives(self):
        text = "今日は良い天気ですね。\n𠮷野家 & 100%"
        self.assertEqual(self.post(urllib.parse.urlencode({"text": text})), 204)
        self.assertTrue(self.arrived.wait(2))
        self.assertEqual(self.received, [(text, "test")])

    def test_javascript_style_encoding(self):
        # サクラエディタのマクロ（encodeURIComponent）は空白を %20 にする。URLSearchParams は + にする
        self.assertEqual(self.post("text=" + urllib.parse.quote("日本 語", safe="")), 204)
        self.assertEqual(self.post("text=" + urllib.parse.quote_plus("日本 語")), 204)
        self.assertEqual([text for text, _ in self.received], ["日本 語", "日本 語"])

    def test_without_header_is_refused(self):
        self.assertEqual(self.post("text=a", {"X-YomiPop": None}), 403)
        self.assertEqual(self.received, [])

    def test_web_page_origin_is_refused(self):
        self.assertEqual(self.post("text=a", {"Origin": "https://example.com"}), 403)
        self.assertEqual(self.post("text=a", {"Origin": "null"}), 403)
        self.assertEqual(self.post("text=a", {"Origin": "chrome-extension://abcdefghijklmnop"}), 204)
        self.assertEqual(len(self.received), 1)

    def test_other_host_name_is_refused(self):
        # DNS リバインディング：よその名前で 127.0.0.1 に来たもの
        self.assertEqual(self.post("text=a", {"Host": f"evil.example:{self.bridge.port}"}), 403)
        self.assertEqual(self.post("text=a", {"Host": f"localhost:{self.bridge.port}"}), 204)

    def test_preflight_is_not_answered(self):
        # ウェブページの fetch が独自のヘッダーを付けると来る問い合わせ。許可を返さないので本体は送られない
        connection = http.client.HTTPConnection("127.0.0.1", self.bridge.port, timeout=3)
        try:
            connection.request("OPTIONS", "/read", headers={"Origin": "https://example.com",
                                                            "Access-Control-Request-Headers": "x-yomipop"})
            response = connection.getresponse()
            self.assertNotEqual(response.status // 100, 2)
            self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
        finally:
            connection.close()

    def test_bad_requests(self):
        self.assertEqual(self.post("text=a", path="/other"), 404)
        self.assertEqual(self.post("text=%FF"), 400)        # UTF-8 になっていない
        self.assertEqual(self.post("", {"Content-Length": str(256 * 1024 + 1)}), 413)    # 長すぎる（本文は読まずに断る）
        self.assertEqual(self.received, [])

    def test_port_in_use(self):
        other = Bridge(lambda text, client: None, port=self.bridge.port)
        with mock.patch("yomipop.bridge.log") as log:      # 本物の YomiPop.log に書かない
            self.assertFalse(other.start())
        log.assert_called_once()


if __name__ == "__main__":
    unittest.main()
