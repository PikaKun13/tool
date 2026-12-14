"""右クリックメニュー（Chrome・VS Code・サクラエディタに足した項目）から、選んだ文字を受け取る窓口。

127.0.0.1 だけで待ち受ける小さな HTTP サーバー。POST /read に text=…（application/x-www-form-urlencoded）を送ると、
マウスの位置に読みのポップアップが出る。各アプリの側は integrations\\ にある。

ほかのウェブページから勝手に送られないように：
- X-YomiPop ヘッダーが必要（ウェブページの fetch が独自のヘッダーを付けると、先に OPTIONS で問い合わせが来る。
  それには答えないので、本体は送られない）
- Origin が付いていたら chrome-extension:// だけ受け付ける
- Host は 127.0.0.1 / localhost だけ（DNS リバインディング対策）

待ち受けは 1 本のスレッドで、接続が来るまで寝ている（タイマーで起きたりしないので、待機中の CPU は 0）。
"""

from __future__ import annotations

import http.server
import socket
import socketserver
import sys
import threading
import urllib.parse
from typing import Callable

from .settings import log

PORT = 48211
HEADER = "X-YomiPop"
_MAX_BYTES = 256 * 1024


class _Server(socketserver.TCPServer):
    # Windows の SO_REUSEADDR は、ほかのプロセスが同じポートを横取りできてしまう。代わりに独占して使う
    allow_reuse_address = False
    timeout = None          # handle_request() で、次の接続までずっと待つ

    def __init__(self, port: int, on_text: Callable[[str, str], None]):
        self.on_text = on_text
        self.hosts: frozenset[str] = frozenset()
        self.stopping = False
        super().__init__(("127.0.0.1", port), _Handler, bind_and_activate=False)
        try:
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            self.server_bind()
            self.server_activate()
        except OSError:
            self.server_close()
            raise
        port = self.server_address[1]
        self.hosts = frozenset({f"127.0.0.1:{port}", f"localhost:{port}"})

    def handle_error(self, request, client_address) -> None:
        log(f"右クリックメニューの窓口で例外: {sys.exc_info()[1]!r}")


class _Handler(http.server.BaseHTTPRequestHandler):
    server: _Server
    server_version = "YomiPop"
    sys_version = ""
    timeout = 5             # 途中で止まった相手に、窓口を塞がれたままにしない

    def do_POST(self) -> None:      # noqa: N802
        status = self._accept()
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _accept(self) -> int:
        try:
            length = int(self.headers.get("Content-Length") or "")
        except ValueError:
            return 411
        if not 0 <= length <= _MAX_BYTES:
            return 413
        # 断るときも本文は読み切っておく（読み残したまま閉じると、相手には返事より先に接続のリセットが届くことがある）
        body = self.rfile.read(length)

        if (self.headers.get("Host") or "").lower() not in self.server.hosts:
            return 403
        origin = self.headers.get("Origin")
        if origin and not origin.startswith("chrome-extension://"):
            return 403
        client = self.headers.get(HEADER)
        if not client:
            return 403
        if self.path != "/read":
            return 404
        try:
            fields = urllib.parse.parse_qs(body.decode("ascii"), keep_blank_values=True, errors="strict",
                                           max_num_fields=8)
        except (UnicodeDecodeError, ValueError):
            return 400
        self.server.on_text(fields.get("text", [""])[0], client[:16])
        return 204

    def log_message(self, format: str, *args) -> None:     # noqa: A002  標準エラーには何も書かない（pythonw では行き場がない）
        pass


class Bridge:
    def __init__(self, on_text: Callable[[str, str], None], port: int = PORT):
        """on_text(text, client) は窓口のスレッドから呼ばれる。client は "chrome" / "vscode" / "sakura" など。"""
        self._on_text = on_text
        self._port = port
        self._server: _Server | None = None
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        return self._server.server_address[1] if self._server else self._port

    def start(self) -> bool:
        try:
            self._server = _Server(self._port, self._on_text)
        except OSError as ex:
            log(f"右クリックメニューの窓口を開けませんでした（ポート {self._port}）: {ex}")
            return False
        self._thread = threading.Thread(target=self._serve, args=(self._server,), name="YomiPop.Bridge", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        server, self._server = self._server, None
        if server is None:
            return
        server.stopping = True
        try:
            # 接続を 1 本来させて、待っているスレッドを起こす（Windows では、よそのスレッドでソケットを閉じても
            # select の待ちが解けるとは限らない）
            socket.create_connection(server.server_address, timeout=1).close()
        except OSError:
            pass
        if self._thread is not None:
            self._thread.join(2)
            self._thread = None

    @staticmethod
    def _serve(server: _Server) -> None:
        try:
            while not server.stopping:
                server.handle_request()
        finally:
            server.server_close()
