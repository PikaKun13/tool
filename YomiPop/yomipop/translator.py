"""Google 翻訳で訳す。

- 設定に API キー（GoogleApiKey）があれば、公式の Cloud Translation API（v2）を使う。
- なければ、Google 翻訳の Web 版などが使っている無料の窓口（translate.googleapis.com、client=gtx）を使う。
  API キーは要らないが公式の API ではないので、Google が断ってくる（429）ことがある。そのときはそう表示する。

接続（TCP + TLS）は使い回す。ポップアップにマウスが入った時点で張っておけば（warm）、「翻訳」を押してから訳が出るまでが速い。
Windows のプロキシ設定（設定 → ネットワーク → プロキシ）があれば、それを通す。
通信は専用のスレッドで 1 件ずつ行う（接続を 1 本だけ使い回すため）。
"""

from __future__ import annotations

import http.client
import queue
import socket
import ssl
import threading
import time
import urllib.parse
import urllib.request
from typing import Callable

from . import google_response, kana
from .settings import log

FREE_HOST = "translate.googleapis.com"
FREE_PATH = "/translate_a/single?client=gtx&sl=auto&dt=t&tl="
API_HOST = "translation.googleapis.com"
API_PATH = "/language/translate/v2?key="
MAX_CHARS = 5000
TIMEOUT = 10


class TranslateError(Exception):
    """ポップアップにそのまま出す、利用者向けの説明つきの失敗。"""


class Translator:
    def __init__(self) -> None:
        self.target = "zh-CN"
        self.api_key = ""
        self._cache: dict[tuple[str, str], str] = {}
        self._conn: http.client.HTTPSConnection | None = None
        self._conn_host = ""
        self._last_warm = 0.0
        self._jobs: queue.Queue = queue.Queue()
        self._context = ssl.create_default_context()      # Windows の証明書ストアを使う
        threading.Thread(target=self._run, name="YomiPop.Net", daemon=True).start()

    def translate(self, text: str, done: Callable[[str | None, str | None], None]) -> None:
        """訳を取りに行き、終わったら done(訳, None) か done(None, 失敗の説明) を通信のスレッドで呼ぶ。"""
        self._jobs.put((text, self.target, self.api_key, done))

    def warm(self) -> None:
        """接続だけ先に張っておく。本文は何も送らない。1 分に 1 回まで。"""
        now = time.monotonic()
        if now - self._last_warm < 60:
            return
        self._last_warm = now
        self._jobs.put(("", "", self.api_key, None))

    # ------------------------------------------------------------------
    # 通信のスレッド
    # ------------------------------------------------------------------

    def _run(self) -> None:
        while True:
            text, target, api_key, done = self._jobs.get()
            if done is None:              # warm：まだつながっていなければ接続だけ張る
                host = API_HOST if api_key else FREE_HOST
                if self._conn is None or self._conn.sock is None or self._conn_host != host:
                    try:
                        self._connection(host).connect()
                    except (OSError, http.client.HTTPException):
                        self._close()
                continue
            try:
                result, problem = self._translate(text, target, api_key), None
            except TranslateError as ex:
                result, problem = None, str(ex)
            try:
                done(result, problem)
            except Exception as ex:        # noqa: BLE001
                log(f"翻訳の結果を渡せませんでした: {ex!r}")

    def _translate(self, text: str, target: str, api_key: str) -> str:
        text, _ = kana.truncate(text, MAX_CHARS)
        key = (target, text)
        if key in self._cache:
            return self._cache[key]

        # 長い文でも URL の長さ制限に掛からないように、本文は POST で送る
        if api_key:
            host = API_HOST
            path = API_PATH + urllib.parse.quote(api_key, safe="")
            body = urllib.parse.urlencode({"q": text, "target": target, "format": "text"})
        else:
            host = FREE_HOST
            path = FREE_PATH + urllib.parse.quote(target)
            body = urllib.parse.urlencode({"q": text})
        try:
            status, payload = self._post(host, path, body.encode("utf-8"))
        except (TimeoutError, socket.timeout) as ex:
            log(f"翻訳に失敗: {ex!r}")
            raise TranslateError("時間内に応答がありませんでした") from ex
        except (OSError, http.client.HTTPException) as ex:
            log(f"翻訳に失敗: {ex!r}")
            raise TranslateError("Google 翻訳に接続できません") from ex

        answer = payload.decode("utf-8", errors="replace")
        if status != 200:
            raise TranslateError(_describe_status(status, answer, api_key))
        try:
            result = google_response.parse_v2(answer) if api_key else google_response.parse(answer)
        except ValueError as ex:
            log(f"翻訳の応答を読めません: {ex}")
            raise TranslateError("応答を読み取れませんでした") from ex
        if len(self._cache) >= 200:
            self._cache.clear()
        self._cache[key] = result
        return result

    def _post(self, host: str, path: str, body: bytes) -> tuple[int, bytes]:
        headers = {"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8", "User-Agent": "YomiPop"}
        for attempt in range(2):
            reused = self._conn is not None and self._conn.sock is not None and self._conn_host == host
            conn = self._connection(host)
            try:
                conn.request("POST", path, body, headers)
                response = conn.getresponse()
                payload = response.read()
                if response.will_close:
                    self._close()
                return response.status, payload
            except (OSError, http.client.HTTPException):
                self._close()
                # 使い回した接続が、向こうで切られていた（しばらく使っていなかった）：張り直して 1 回だけやり直す
                if not reused or attempt == 1:
                    raise
        raise AssertionError("unreachable")

    def _connection(self, host: str) -> http.client.HTTPSConnection:
        if self._conn is not None and self._conn_host != host:
            self._close()
        if self._conn is None:
            proxy = _proxy_for(host)
            if proxy:
                conn = http.client.HTTPSConnection(proxy[0], proxy[1], timeout=TIMEOUT, context=self._context)
                conn.set_tunnel(host, 443)
            else:
                conn = http.client.HTTPSConnection(host, 443, timeout=TIMEOUT, context=self._context)
            self._conn = conn
            self._conn_host = host
        return self._conn

    def _close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except OSError:
                pass
        self._conn = None


def _describe_status(status: int, answer: str, api_key: str) -> str:
    """HTTP のエラーを、ポップアップに出す説明にする（ログには英語の詳細も残す）。"""
    detail = google_response.error_message_v2(answer) if api_key else None
    log(f"翻訳に失敗: HTTP {status}" + (f" {detail}" if detail else ""))
    if not api_key:
        if status == 429:
            return "Google 翻訳の無料の窓口に断られました（429）。設定ファイルに API キーを書くと公式の API を使います"
        return f"Google 翻訳がエラーを返しました（{status}）"
    if status == 400 and detail and "API key" in detail:
        return "API キーが正しくありません（設定ファイルの GoogleApiKey）"
    if status == 403:
        return "この API キーでは翻訳できません（Cloud Translation API が有効か、キーの制限を確認してください）"
    if status == 429:
        return "公式 API の回数制限に達しました（429）"
    return f"Google 翻訳がエラーを返しました（{status}）"


def _proxy_for(host: str) -> tuple[str, int] | None:
    """環境変数か Windows のプロキシ設定にある HTTPS 用のプロキシ（ホスト, ポート）。なければ None。"""
    try:
        if urllib.request.proxy_bypass(host):
            return None
        url = urllib.request.getproxies().get("https")
    except OSError:
        return None
    if not url:
        return None
    if "://" not in url:
        url = "http://" + url
    parsed = urllib.parse.urlsplit(url)
    if not parsed.hostname:
        return None
    return parsed.hostname, parsed.port or 8080
