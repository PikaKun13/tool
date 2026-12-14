"""トレイに常駐し、文字を選んで Ctrl + 右クリックすると、その読みをカタカナでポップアップに出す。
Chrome・VS Code・サクラエディタでは、右クリックメニューの項目からも出せる（bridge.py と integrations\\）。

インスタンスは 1 つだけ：もう一度起動すると、動いているほうが「すでに起動しています」と知らせる。

スレッド：
- UI（メイン）：ポップアップ・トレイ・見えないウィンドウ。ほかのスレッドからの結果は HostWindow.post で受け取る
- フック：低レベルのマウス / キーボードフック（hook.py）
- 作業：クリップボードを使う処理（選択範囲の取得、読みのコピー）と読みの問い合わせを 1 件ずつ
- IME：読みの問い合わせ（ime.py）
- 通信：翻訳（translator.py）
- 窓口：右クリックメニューからの受け付け（bridge.py）
"""

from __future__ import annotations

import ctypes
import queue
import subprocess
import sys
import threading
import traceback

from . import autostart, clipboard, kana, settings, theme, win32
from .bridge import Bridge
from .host import HostWindow
from .hook import InputHook
from .ime import ImeReader
from .popup import Popup
from .settings import Settings, log
from .translator import Translator
from .tray import TrayIcon

MUTEX_NAME = "Local\\YomiPop.SingleInstance"
PING_EVENT_NAME = "Local\\YomiPop.Ping"
EXIT_EVENT_NAME = "Local\\YomiPop.Exit"
EXIT_ARG = "--exit"

# 読みを出すのは先頭からこの文字数まで（それ以上は「…」）。翻訳は translator.MAX_CHARS まで。
MAX_READING_CHARS = 1000
# 選択範囲のコピーがこれより長くかかったら、先にポップアップを「…」で出しておく。
LOADING_DELAY_MS = 120
_TIMER_LOADING = 1


def main(argv: list[str]) -> int:
    win32.SetProcessDpiAwarenessContext(win32.DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)
    sys.excepthook = lambda kind, value, tb: log("未処理の例外: " + "".join(traceback.format_exception(kind, value, tb)))
    threading.excepthook = lambda args: log(
        f"未処理の例外（{args.thread.name if args.thread else '?'}）: "
        + "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))

    from . import devtools
    if devtools.try_run(argv):
        return 0

    exit_only = EXIT_ARG in argv
    mutex = win32.CreateMutexW(None, True, MUTEX_NAME)
    first = ctypes.get_last_error() != win32.ERROR_ALREADY_EXISTS
    if not first or exit_only:
        # すでに 1 つ動いている：そちらに知らせて（または終了させて）、自分は終了する
        event = win32.OpenEventW(win32.EVENT_MODIFY_STATE, False, EXIT_EVENT_NAME if exit_only else PING_EVENT_NAME)
        if event:
            win32.SetEvent(event)
            win32.CloseHandle(event)
        win32.CloseHandle(mutex)
        return 0
    try:
        return App(background=autostart.BACKGROUND_ARG in argv).run()
    finally:
        win32.CloseHandle(mutex)


def describe(text: str, ime: ImeReader) -> tuple[str | None, str | None]:
    """選択された文の（読み, 注記）。読みが出せないときは読みが None で、注記にその理由が入る。"""
    if not kana.has_japanese(text):
        return None, "日本語が含まれていません"
    if not ime.available:
        return None, "日本語 IME（Microsoft IME）が見つからないため、読みを表示できません"
    target, cut = kana.truncate(text, MAX_READING_CHARS)
    try:
        reading = ime.read(target)
    except Exception as ex:      # noqa: BLE001
        log(f"読みを取れませんでした: {ex!r}")
        reading = None
    if reading is None:
        return None, "読みを取得できませんでした"
    return reading + ("…" if cut else ""), None


class App:
    def __init__(self, background: bool):
        self._background = background
        settings.write_defaults_if_missing()
        self._settings = Settings.load()
        self._host = HostWindow()
        self._translator = Translator()
        self._apply_settings()
        self._ime = ImeReader()            # 初回の遅さ（80ms ほど）は、IME のスレッドで今のうちに済ませる
        self._popup = Popup(on_copy=self._copy, on_translate=self._translate, on_hover=self._translator.warm,
                            on_bounds=self._on_bounds)
        self._popup.translation_lang = self._settings.translate_to
        self._session = 0
        self._loading: tuple[int, tuple[int, int]] | None = None
        self._jobs: queue.Queue = queue.Queue()
        threading.Thread(target=self._work, name="YomiPop.Work", daemon=True).start()

        post = self._host.post
        self._hook = InputHook(on_trigger=lambda x, y: post(self._on_trigger, x, y),
                               on_dismiss=lambda: post(self._dismiss),
                               on_wheel=lambda delta: post(self._popup.scroll_by, delta))
        self._bridge = Bridge(on_text=lambda text, client: post(self._on_menu, text, client))
        self._tray = TrayIcon(self._host, on_pause=self._on_pause, on_settings=self._open_settings,
                              on_exit=self._exit)
        self._foreground_proc = win32.WINEVENTPROC(lambda *args: self._dismiss())     # 回収されないように持っておく
        self._foreground_hook = None
        self._events: list = []

        handlers = self._host.handlers
        handlers[win32.WM_TIMER] = self._on_timer
        handlers[win32.WM_SETTINGCHANGE] = self._on_setting_change
        handlers[win32.WM_THEMECHANGED] = self._on_setting_change
        handlers[win32.WM_DISPLAYCHANGE] = self._on_setting_change

    def run(self) -> int:
        self._tray.show()
        if not self._hook.start():
            log("マウス / キーボードのフックを設定できませんでした")
            self._tray.notify("YomiPop", "マウスの監視を開始できませんでした。YomiPop を起動し直してください。", error=True)
        # ほかのウィンドウに切り替わったら閉じる（Alt+Tab、タスクバーのクリックなど）
        self._foreground_hook = win32.SetWinEventHook(win32.EVENT_SYSTEM_FOREGROUND, win32.EVENT_SYSTEM_FOREGROUND,
                                                      None, self._foreground_proc, 0, 0, win32.WINEVENT_OUTOFCONTEXT)
        self._listen_for_other_instances()
        self._bridge.start()        # 開けなくても（ポートが使われている）、Ctrl + 右クリックは使える
        if not self._background:
            self._welcome(again=False)      # 手動で起動したときは、起動したことと使い方を知らせる
        log(f"起動 Python {sys.version.split()[0]}")

        msg = win32.MSG()
        while win32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            win32.TranslateMessage(ctypes.byref(msg))
            win32.DispatchMessageW(ctypes.byref(msg))

        if self._foreground_hook:
            win32.UnhookWinEvent(self._foreground_hook)
        self._bridge.stop()
        self._hook.stop()
        self._tray.remove()
        self._ime.close()
        for event in self._events:
            win32.CloseHandle(event)
        return 0

    def _apply_settings(self) -> None:
        self._translator.target = self._settings.translate_to
        self._translator.api_key = self._settings.google_api_key
        if hasattr(self, "_popup"):
            self._popup.translation_lang = self._settings.translate_to

    # ------------------------------------------------------------------
    # Ctrl + 右クリック
    # ------------------------------------------------------------------

    def _on_trigger(self, x: int, y: int) -> None:
        anchor = (x, y)
        session = self._begin(anchor)
        apps = self._settings.ctrl_insert_apps
        self._jobs.put(lambda: self._grab(session, anchor, apps))

    def _on_menu(self, text: str, client: str) -> None:
        """右クリックメニュー（bridge.py）から。選択範囲はもう届いているので、クリップボードは使わない。

        出す場所は今のマウスの位置（メニューの項目をクリックしたところ）。一時停止中でも出す（自分で選んだ操作なので）。
        """
        point = win32.POINT()
        win32.GetCursorPos(ctypes.byref(point))
        anchor = (point.x, point.y)
        session = self._begin(anchor)
        log(f"右クリックメニュー（{client}）: {len(text)} 文字")
        self._jobs.put(lambda: self._read(session, anchor, text))

    def _begin(self, anchor: tuple[int, int]) -> int:
        """新しい問い合わせを始める。前のポップアップは閉じ、時間がかかったら「…」を出す。"""
        self._session += 1
        session = self._session
        self._popup.hide()
        self._settings = self._settings.reload_if_changed()
        self._apply_settings()
        self._loading = (session, anchor)
        win32.SetTimer(self._host.hwnd, _TIMER_LOADING, LOADING_DELAY_MS, None)
        return session

    def _on_timer(self, wparam: int, lparam: int) -> int | None:
        if wparam != _TIMER_LOADING:
            return None
        win32.KillTimer(self._host.hwnd, _TIMER_LOADING)
        if self._loading is not None and self._loading[0] == self._session:
            self._popup.show_loading(self._loading[1])
        return 0

    def _grab(self, session: int, anchor: tuple[int, int], apps: frozenset[str]) -> None:
        """（作業のスレッド）選択範囲を取って読みを出し、UI のスレッドに渡す。"""
        result = clipboard.grab(self._host.hwnd, apps)
        log(str(result))
        self._read(session, anchor, result.text or "")

    def _read(self, session: int, anchor: tuple[int, int], text: str) -> None:
        """（作業のスレッド）読みを出して、UI のスレッドに渡す。"""
        text = text.replace("\r\n", "\n").strip()
        reading, note = describe(text, self._ime) if text else (None, None)
        self._host.post(self._show_selection, session, anchor, text, reading, note)

    def _show_selection(self, session: int, anchor: tuple[int, int], text: str, reading: str | None,
                        note: str | None) -> None:
        if self._loading is not None and self._loading[0] == session:
            self._loading = None
        if session != self._session:
            return        # そのあいだに閉じられた / 次の Ctrl + 右クリックが来た
        if not text:
            self._popup.show_message(anchor, "テキストが選択されていません")
        else:
            self._popup.show_text(anchor, text, reading, note)

    def _dismiss(self) -> None:
        if not self._popup.visible:
            return
        self._session += 1
        self._popup.hide()

    def _on_bounds(self, bounds) -> None:
        self._hook.set_popup_bounds(bounds)

    # ------------------------------------------------------------------
    # ポップアップのボタン
    # ------------------------------------------------------------------

    def _copy(self, reading: str) -> None:
        session = self._session

        def job() -> None:
            if clipboard.set_text(self._host.hwnd, reading):
                self._host.post(lambda: self._popup.set_copied() if session == self._session else None)

        self._jobs.put(job)

    def _translate(self, text: str, token: int) -> None:
        self._translator.translate(text, lambda result, problem: self._host.post(
            self._popup.set_translation, token, result, problem))

    def _work(self) -> None:
        while True:
            job = self._jobs.get()
            try:
                job()
            except Exception:       # noqa: BLE001
                log("作業のスレッドで例外: " + traceback.format_exc().strip())

    # ------------------------------------------------------------------
    # トレイ・そのほか
    # ------------------------------------------------------------------

    def _on_pause(self, paused: bool) -> None:
        self._hook.set_enabled(not paused)
        self._dismiss()

    def _open_settings(self) -> None:
        settings.write_defaults_if_missing()
        try:
            subprocess.Popen(["notepad.exe", settings.INI_PATH])
        except OSError as ex:
            self._tray.notify("YomiPop", f"設定ファイルを開けませんでした：{ex}", error=True)

    def _on_setting_change(self, wparam: int, lparam: int) -> None:
        # ライト / ダーク、アクセントカラー、拡大率の切り替え。どれも安いので、何が変わったかは見ずに全部読み直す
        self._popup.apply_theme(theme.current())
        self._tray.refresh()
        return None

    def _welcome(self, again: bool) -> None:
        text = "YomiPop はすでに起動しています。" if again else "YomiPop を起動しました。"
        self._tray.notify("YomiPop", text + "文字を選んで Ctrl + 右クリックすると、読みがカタカナで出ます。")

    def _listen_for_other_instances(self) -> None:
        ping = win32.CreateEventW(None, False, False, PING_EVENT_NAME)
        exit_event = win32.CreateEventW(None, False, False, EXIT_EVENT_NAME)
        self._events = [ping, exit_event]

        def wait() -> None:
            handles = (win32.wt.HANDLE * 2)(ping, exit_event)
            while True:
                index = win32.WaitForMultipleObjects(2, handles, False, win32.INFINITE)
                if index == win32.WAIT_OBJECT_0:
                    self._host.post(self._welcome, True)
                elif index == win32.WAIT_OBJECT_0 + 1:
                    self._host.post(self._exit)
                    return
                else:
                    return

        threading.Thread(target=wait, name="YomiPop.Instances", daemon=True).start()

    def _exit(self) -> None:
        self._popup.hide()
        win32.PostQuitMessage(0)
