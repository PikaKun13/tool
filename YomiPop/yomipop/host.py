"""見えないウィンドウ。UI のスレッドで動き、次のものを受け取る。

- ほかのスレッド（フック・クリップボード・IME・翻訳）からの仕事：post(fn, ...) で積み、UI のスレッドで順に実行する
- トレイアイコンのクリック
- システムの設定変更（ライト / ダーク、アクセントカラー、ディスプレイ）
"""

from __future__ import annotations

import ctypes
import queue
from typing import Callable

from . import win32
from .settings import log

WM_DISPATCH = win32.WM_APP + 1
WM_TRAY = win32.WM_APP + 2

_CLASS = "YomiPop.Host"


class HostWindow:
    def __init__(self) -> None:
        self._queue: queue.SimpleQueue = queue.SimpleQueue()
        # メッセージ → 処理（戻り値が None なら DefWindowProc に回す）
        self.handlers: dict[int, Callable[[int, int], int | None]] = {}
        self._proc = win32.WNDPROC(self._wndproc)
        hinstance = win32.GetModuleHandleW(None)
        wc = win32.WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(wc)
        wc.lpfnWndProc = self._proc
        wc.hInstance = hinstance
        wc.lpszClassName = _CLASS
        win32.RegisterClassExW(ctypes.byref(wc))
        # メッセージ専用ウィンドウ（HWND_MESSAGE）にはシステムの通知（WM_SETTINGCHANGE など）が届かないので、ふつうの隠しウィンドウにする
        self.hwnd = win32.CreateWindowExW(win32.WS_EX_TOOLWINDOW, _CLASS, "YomiPop", win32.WS_POPUP,
                                          0, 0, 0, 0, None, None, hinstance, None)

    def post(self, fn: Callable, *args) -> None:
        """fn(*args) を UI のスレッドで実行する。どのスレッドから呼んでもよく、待たずにすぐ戻る。"""
        self._queue.put((fn, args))
        win32.PostMessageW(self.hwnd, WM_DISPATCH, 0, 0)

    def _drain(self) -> None:
        while True:
            try:
                fn, args = self._queue.get_nowait()
            except queue.Empty:
                return
            try:
                fn(*args)
            except Exception:      # noqa: BLE001
                import traceback
                log("未処理の例外: " + traceback.format_exc().strip())

    def _wndproc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_DISPATCH:
                self._drain()
                return 0
            handler = self.handlers.get(msg)
            if handler is not None:
                result = handler(wparam, lparam)
                if result is not None:
                    return result
        except Exception:          # noqa: BLE001
            import traceback
            log("未処理の例外: " + traceback.format_exc().strip())
        return win32.DefWindowProcW(hwnd, msg, wparam, lparam)
