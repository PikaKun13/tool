"""トレイアイコンと、そのメニュー。

メニューはネイティブの HMENU なので、見た目はシステムのほかのトレイメニューと同じで、ダークモードにも追従する。
アイコンは assets\\ の .ico（tools\\make_icons.ps1 で作ったもの）から、今の DPI に合う大きさを読む。
"""

from __future__ import annotations

import ctypes
import os
from typing import Callable

from . import autostart, host, theme, win32
from .settings import APP_DIR, log

_ICON = os.path.join(APP_DIR, "assets", "YomiPop.ico")
_ICON_PAUSED = os.path.join(APP_DIR, "assets", "YomiPop-paused.ico")

_CMD_PAUSE, _CMD_SETTINGS, _CMD_AUTOSTART, _CMD_EXIT = 1, 2, 3, 4


class TrayIcon:
    def __init__(self, window: host.HostWindow, on_pause: Callable[[bool], None], on_settings: Callable[[], None],
                 on_exit: Callable[[], None]):
        self._window = window
        self._on_pause = on_pause
        self._on_settings = on_settings
        self._on_exit = on_exit
        self.paused = False
        self._icon = None
        self._added = False
        window.handlers[host.WM_TRAY] = self._on_message
        # エクスプローラーが再起動したら、アイコンを置き直す
        window.handlers[win32.RegisterWindowMessageW("TaskbarCreated")] = lambda w, l: (self._add(), 0)[1]

    def _data(self, flags: int) -> win32.NOTIFYICONDATAW:
        data = win32.NOTIFYICONDATAW()
        data.cbSize = ctypes.sizeof(data)
        data.hWnd = self._window.hwnd
        data.uID = 1
        data.uFlags = flags
        return data

    def show(self) -> None:
        self._load_icon()
        self._add()

    def _add(self) -> None:
        data = self._data(win32.NIF_MESSAGE | win32.NIF_ICON | win32.NIF_TIP | win32.NIF_SHOWTIP)
        data.uCallbackMessage = host.WM_TRAY
        data.hIcon = self._icon
        data.szTip = self._tip()
        self._added = bool(win32.Shell_NotifyIconW(win32.NIM_ADD, ctypes.byref(data)))
        if not self._added:
            log("トレイアイコンを追加できませんでした")
            return
        data.uVersion = win32.NOTIFYICON_VERSION_4
        win32.Shell_NotifyIconW(win32.NIM_SETVERSION, ctypes.byref(data))

    def refresh(self) -> None:
        """アイコンを描き直す（一時停止の切り替え、DPI が変わったとき）。"""
        self._load_icon()
        data = self._data(win32.NIF_ICON | win32.NIF_TIP | win32.NIF_SHOWTIP)
        data.hIcon = self._icon
        data.szTip = self._tip()
        win32.Shell_NotifyIconW(win32.NIM_MODIFY, ctypes.byref(data))

    def notify(self, title: str, text: str, error: bool = False) -> None:
        data = self._data(win32.NIF_INFO)
        data.szInfoTitle = title[:63]
        data.szInfo = text[:255]
        data.dwInfoFlags = win32.NIIF_WARNING if error else win32.NIIF_INFO
        win32.Shell_NotifyIconW(win32.NIM_MODIFY, ctypes.byref(data))

    def remove(self) -> None:
        # 片付けないとトレイに「幽霊」アイコンが残り、マウスを乗せるまで消えない
        if self._added:
            win32.Shell_NotifyIconW(win32.NIM_DELETE, ctypes.byref(self._data(0)))
            self._added = False
        if self._icon:
            win32.DestroyIcon(self._icon)
            self._icon = None

    def _tip(self) -> str:
        return "YomiPop（一時停止中）" if self.paused else "YomiPop\nCtrl + 右クリックで読みを表示"

    def _load_icon(self) -> None:
        size = win32.small_icon_size()
        icon = win32.LoadImageW(None, _ICON_PAUSED if self.paused else _ICON, win32.IMAGE_ICON, size, size,
                                win32.LR_LOADFROMFILE)
        if not icon:
            log("アイコンを読み込めませんでした")
            return
        if self._icon:
            win32.DestroyIcon(self._icon)
        self._icon = icon

    def _on_message(self, wparam: int, lparam: int) -> int:
        event = lparam & 0xFFFF
        if event in (win32.WM_CONTEXTMENU, win32.NIN_SELECT, win32.NIN_KEYSELECT):
            x = ctypes.c_short(wparam & 0xFFFF).value
            y = ctypes.c_short((wparam >> 16) & 0xFFFF).value
            self._menu(x, y)
        return 0

    def _menu(self, x: int, y: int) -> None:
        win32.set_menu_dark_mode(not theme.taskbar_is_light())
        menu = win32.CreatePopupMenu()
        try:
            win32.AppendMenuW(menu, win32.MF_STRING | win32.MF_GRAYED, 0, "文字を選んで Ctrl + 右クリック")
            win32.AppendMenuW(menu, win32.MF_SEPARATOR, 0, None)
            win32.AppendMenuW(menu, win32.MF_STRING | (win32.MF_CHECKED if self.paused else 0), _CMD_PAUSE, "一時停止")
            win32.AppendMenuW(menu, win32.MF_STRING, _CMD_SETTINGS, "設定ファイルを開く")
            win32.AppendMenuW(menu, win32.MF_STRING | (win32.MF_CHECKED if autostart.is_enabled() else 0),
                              _CMD_AUTOSTART, "スタートアップに登録")
            win32.AppendMenuW(menu, win32.MF_SEPARATOR, 0, None)
            win32.AppendMenuW(menu, win32.MF_STRING, _CMD_EXIT, "終了")
            # 前面にしておかないと、メニューの外をクリックしてもメニューが閉じない
            win32.SetForegroundWindow(self._window.hwnd)
            command = win32.TrackPopupMenuEx(menu, win32.TPM_RIGHTBUTTON | win32.TPM_RETURNCMD | win32.TPM_NONOTIFY,
                                             x, y, self._window.hwnd, None)
            win32.PostMessageW(self._window.hwnd, win32.WM_NULL, 0, 0)
        finally:
            win32.DestroyMenu(menu)

        if command == _CMD_PAUSE:
            self.paused = not self.paused
            self._on_pause(self.paused)
            self.refresh()
        elif command == _CMD_SETTINGS:
            self._on_settings()
        elif command == _CMD_AUTOSTART:
            try:
                autostart.set_enabled(not autostart.is_enabled())
            except OSError as ex:
                self.notify("YomiPop", f"スタートアップの設定に失敗しました：{ex}", error=True)
        elif command == _CMD_EXIT:
            self._on_exit()
