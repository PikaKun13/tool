"""全体のマウス・キーボードを見張る低レベルフック。

- Ctrl + 右クリック：その右クリック（押す・離す）を握りつぶしてアプリには渡さず（右クリックメニューが出ない）、on_trigger を呼ぶ。
- ポップアップの表示中に、その外でクリック / ホイール / キー入力があったら on_dismiss を呼ぶ（Esc は握りつぶす）。
  ポップアップの上のホイールは on_wheel に回す（フォーカスのないウィンドウにはホイールが届かないことがあるため）。

フックのコールバックは専用スレッドで受ける。コールバックが遅れるとシステム全体のマウスが引っかかり、
一定時間を超えると Windows に黙ってフックを外されるので、ここでは判定だけして、処理は UI のスレッドへ送る（on_* はすぐ戻ること）。

Python のコールバックは C# より重いので、マウスのフックは「Ctrl を押しているあいだ」と「ポップアップの表示中」だけ掛ける。
ふだんのマウス操作（1 秒に数百回届く移動）では Python のコードはまったく動かない。キーボードのフックは常に掛けておく。
"""

from __future__ import annotations

import ctypes
import threading
from typing import Callable

from . import win32
from .settings import log

_WM_UPDATE = win32.WM_APP + 1        # フックのスレッドへ：マウスのフックを掛ける / 外すかを決め直す
_REFRESH_MS = 60_000                 # この間隔でフックを掛け直す（Windows に黙って外されていても戻るように）

_PRESS_OR_WHEEL = {win32.WM_LBUTTONDOWN, win32.WM_RBUTTONDOWN, win32.WM_MBUTTONDOWN, win32.WM_XBUTTONDOWN,
                   win32.WM_MOUSEWHEEL, win32.WM_MOUSEHWHEEL}


def _is_modifier(vk: int) -> bool:
    return 0x10 <= vk <= 0x12 or 0xA0 <= vk <= 0xA5 or vk in (win32.VK_LWIN, win32.VK_RWIN)


def _only_ctrl_held() -> bool:
    """Ctrl だけ。Ctrl+Shift などは別の操作（Chrome の Ctrl+Shift+C は要素の検証）に化けるので対象外。"""
    return (win32.is_down(win32.VK_CONTROL) and not win32.is_down(win32.VK_SHIFT)
            and not win32.is_down(win32.VK_MENU) and not win32.is_down(win32.VK_LWIN)
            and not win32.is_down(win32.VK_RWIN))


class InputHook:
    def __init__(self, on_trigger: Callable[[int, int], None], on_dismiss: Callable[[], None],
                 on_wheel: Callable[[int], None]):
        self._on_trigger = on_trigger
        self._on_dismiss = on_dismiss
        self._on_wheel = on_wheel
        self.enabled = True                       # False のあいだ（トレイの「一時停止」）は Ctrl + 右クリックを横取りしない
        self._popup: tuple[int, int, int, int] | None = None
        self._ctrl_left = self._ctrl_right = False
        self._swallow_right_up = False
        self._mouse_hook = None
        self._keyboard_hook = None
        self._module = None
        self._mouse_proc = win32.HOOKPROC(self._mouse)            # 回収されないように持っておく
        self._keyboard_proc = win32.HOOKPROC(self._keyboard)
        self._thread_id = 0
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()

    def start(self) -> bool:
        """フックを掛ける。失敗したら False。"""
        self._thread = threading.Thread(target=self._run, name="YomiPop.InputHook", daemon=True)
        self._thread.start()
        self._ready.wait(3)
        return bool(self._keyboard_hook)

    def stop(self) -> None:
        if self._thread_id:
            win32.PostThreadMessageW(self._thread_id, win32.WM_QUIT, 0, 0)
        if self._thread is not None:
            self._thread.join(1)
        self._thread = None
        self._thread_id = 0

    def set_popup_bounds(self, bounds: tuple[int, int, int, int] | None) -> None:
        """ポップアップの画面上の範囲（left, top, right, bottom。物理ピクセル）。None = 表示していない。"""
        self._popup = bounds
        self._wake()

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self._wake()

    def _wake(self) -> None:
        if self._thread_id:
            win32.PostThreadMessageW(self._thread_id, _WM_UPDATE, 0, 0)

    # ------------------------------------------------------------------
    # フックのスレッド
    # ------------------------------------------------------------------

    def _run(self) -> None:
        msg = win32.MSG()
        # PostThreadMessage を受けられるように、このスレッドのメッセージキューを先に作っておく
        win32.PeekMessageW(ctypes.byref(msg), None, 0, 0, win32.PM_NOREMOVE)
        self._thread_id = win32.GetCurrentThreadId()
        self._module = win32.GetModuleHandleW(None)
        self._keyboard_hook = win32.SetWindowsHookExW(win32.WH_KEYBOARD_LL, self._keyboard_proc, self._module, 0)
        if not self._keyboard_hook:
            log(f"キーボードのフックを掛けられませんでした（{ctypes.get_last_error()}）")
        self._ready.set()
        timer = win32.SetTimer(None, 0, _REFRESH_MS, None)
        # 低レベルフックは、このスレッドがメッセージを待っているあいだに呼ばれる
        while win32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == _WM_UPDATE:
                self._update_mouse_hook()
            elif msg.message == win32.WM_TIMER:
                self._refresh()
        win32.KillTimer(None, timer)
        if self._mouse_hook:
            win32.UnhookWindowsHookEx(self._mouse_hook)
        if self._keyboard_hook:
            win32.UnhookWindowsHookEx(self._keyboard_hook)
        self._mouse_hook = self._keyboard_hook = None

    def _wants_mouse(self) -> bool:
        return (self._popup is not None or self._swallow_right_up
                or (self.enabled and (self._ctrl_left or self._ctrl_right)))

    def _update_mouse_hook(self) -> None:
        wants = self._wants_mouse()
        if wants and not self._mouse_hook:
            self._mouse_hook = win32.SetWindowsHookExW(win32.WH_MOUSE_LL, self._mouse_proc, self._module, 0)
        elif not wants and self._mouse_hook:
            win32.UnhookWindowsHookEx(self._mouse_hook)
            self._mouse_hook = None

    def _refresh(self) -> None:
        """定期的に掛け直す。Ctrl を離したのを取りこぼしていたら、ここで直す。"""
        if (self._ctrl_left or self._ctrl_right) and not win32.is_down(win32.VK_CONTROL):
            self._ctrl_left = self._ctrl_right = False
        hook = win32.SetWindowsHookExW(win32.WH_KEYBOARD_LL, self._keyboard_proc, self._module, 0)
        if hook:
            if self._keyboard_hook:
                win32.UnhookWindowsHookEx(self._keyboard_hook)
            self._keyboard_hook = hook
        if self._mouse_hook:
            win32.UnhookWindowsHookEx(self._mouse_hook)
            self._mouse_hook = None
        self._update_mouse_hook()

    def _mouse(self, code: int, wparam: int, lparam: int) -> int:
        try:
            if code >= 0 and wparam != win32.WM_MOUSEMOVE:      # 移動はいちばん頻繁に来るので、何も読まずに通す
                info = win32.MSLLHOOKSTRUCT.from_address(lparam)
                x, y = info.pt.x, info.pt.y
                injected = info.flags & win32.LLMHF_INJECTED
                popup = self._popup
                inside = popup is not None and popup[0] <= x < popup[2] and popup[1] <= y < popup[3]

                if not injected and wparam == win32.WM_RBUTTONDOWN:
                    if self.enabled and _only_ctrl_held():
                        self._swallow_right_up = True
                        if not inside:
                            self._on_trigger(x, y)
                        return 1
                    self._swallow_right_up = False     # 念のため：離すほうを取りこぼしていても、ふつうの右クリックは邪魔しない
                    if (self._ctrl_left or self._ctrl_right) and not win32.is_down(win32.VK_CONTROL):
                        self._ctrl_left = self._ctrl_right = False      # Ctrl を離したのを取りこぼしていた
                        self._wake()
                elif not injected and wparam == win32.WM_RBUTTONUP and self._swallow_right_up:
                    self._swallow_right_up = False
                    self._wake()
                    return 1

                if popup is not None:
                    if inside and wparam == win32.WM_MOUSEWHEEL:
                        self._on_wheel(ctypes.c_short(info.mouseData >> 16).value)
                        return 1
                    if not inside and wparam in _PRESS_OR_WHEEL:
                        self._on_dismiss()
        except Exception as ex:     # noqa: BLE001  フックの中で例外を外に出さない
            log(f"マウスのフックで例外: {ex!r}")
        return win32.CallNextHookEx(None, code, wparam, lparam)

    def _keyboard(self, code: int, wparam: int, lparam: int) -> int:
        try:
            if code >= 0:
                info = win32.KBDLLHOOKSTRUCT.from_address(lparam)
                if not info.flags & win32.LLKHF_INJECTED:
                    vk = info.vkCode
                    down = wparam in (win32.WM_KEYDOWN, win32.WM_SYSKEYDOWN)
                    if vk in (win32.VK_LCONTROL, win32.VK_CONTROL):
                        if self._ctrl_left != down:
                            self._ctrl_left = down
                            self._wake()
                    elif vk == win32.VK_RCONTROL:
                        if self._ctrl_right != down:
                            self._ctrl_right = down
                            self._wake()
                    elif down and self._popup is not None and not _is_modifier(vk):
                        self._on_dismiss()
                        if vk == win32.VK_ESCAPE:
                            return 1      # Esc はポップアップを閉じるためだけに使い、アプリには渡さない
        except Exception as ex:     # noqa: BLE001
            log(f"キーボードのフックで例外: {ex!r}")
        return win32.CallNextHookEx(None, code, wparam, lparam)
