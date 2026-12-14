"""選択中の文字を取ってくる：クリップボードを退避 → 前面のアプリに Ctrl+C を送る → コピーされた文字を読む → クリップボードを元に戻す。

どのアプリでも同じように動くのがこの方法の利点（Sakura エディタや VS Code では UI Automation で選択範囲を読めないことが多い）。
待ち（コピーされるまで、ほかのアプリがクリップボードを閉じるまで）があるので、UI のスレッドではなく作業用のスレッドで呼ぶ。
"""

from __future__ import annotations

import ctypes
import time

from . import win32

# Ctrl+C を送ってからコピーされるまで待つ上限。何も選択していないと何もコピーされないので、ここまで待って諦める。
COPY_TIMEOUT = 0.5

# コンソール類：何も選択していないときの Ctrl+C が実行中のコマンドを止めてしまうので、Ctrl+Insert でコピーする。
CONSOLE_CLASSES = {
    "ConsoleWindowClass",               # conhost（cmd、PowerShell）
    "CASCADIA_HOSTING_WINDOW_CLASS",    # Windows ターミナル
    "mintty",                           # Git Bash
    "VirtualConsoleClass",              # ConEmu
    "PuTTY",
}


class GrabResult:
    def __init__(self) -> None:
        self.text: str | None = None
        self.app = ""
        self.key = ""
        self.ms = 0
        self.problem: str | None = None

    def __str__(self) -> str:
        """ログ用。選択した文字そのものは書かない（文字数だけ）。"""
        chars = len(self.text) if self.text else 0
        return f"取得 app={self.app} key={self.key} {self.ms}ms chars={chars}" + (f" {self.problem}" if self.problem else "")


def grab(owner, ctrl_insert_apps: frozenset[str]) -> GrabResult:
    """前面のアプリで選択されている文字。owner はクリップボードを開くときに使う自分のウィンドウ。"""
    start = time.perf_counter()
    result = GrabResult()
    try:
        foreground = win32.GetForegroundWindow()
        result.app = win32.process_name(foreground)
        insert = win32.class_name(foreground) in CONSOLE_CLASSES or result.app.lower() in ctrl_insert_apps
        result.key = "Ctrl+Insert" if insert else "Ctrl+C"

        backup = ClipboardBackup.capture(owner)
        if backup is None:
            result.problem = "クリップボードを退避できませんでした"
        elif backup.truncated:
            result.problem = "クリップボードが大きすぎて一部しか退避できませんでした"

        before = win32.GetClipboardSequenceNumber()
        send_copy(insert)
        while win32.GetClipboardSequenceNumber() == before:
            if time.perf_counter() - start > COPY_TIMEOUT:
                result.problem = "コピーされませんでした（選択なし）"
                return result         # クリップボードは変わっていないので戻す必要もない
            time.sleep(0.01)

        try:
            result.text = read_text(owner)
        finally:
            if backup is not None and not backup.restore(owner):
                result.problem = "クリップボードを元に戻せませんでした"
    except Exception as ex:     # noqa: BLE001  何が起きてもポップアップは出す
        result.problem = f"{type(ex).__name__}: {ex}"
    finally:
        result.ms = round((time.perf_counter() - start) * 1000)
    return result


# ----------------------------------------------------------------------
# キー入力の送信
# ----------------------------------------------------------------------

def _key(vk: int, up: bool, extended: bool) -> win32.INPUT:
    item = win32.INPUT()
    item.type = win32.INPUT_KEYBOARD
    item.u.ki.wVk = vk
    item.u.ki.wScan = win32.MapVirtualKeyW(vk, 0)       # MAPVK_VK_TO_VSC
    item.u.ki.dwFlags = (win32.KEYEVENTF_KEYUP if up else 0) | (win32.KEYEVENTF_EXTENDEDKEY if extended else 0)
    return item


def send_copy(insert: bool) -> None:
    """Ctrl+C（insert なら Ctrl+Insert）を送る。

    ユーザーはまだ Ctrl を押したままのことが多いので、そのときは C だけ送る
    （こちらで Ctrl を離すと、指は Ctrl に乗ったままなのにシステム上は離れたことになってしまう）。
    """
    key = win32.VK_INSERT if insert else ord("C")
    ctrl_held = win32.is_down(win32.VK_CONTROL)
    keys = []
    if not ctrl_held:
        keys.append(_key(win32.VK_CONTROL, up=False, extended=False))
    keys.append(_key(key, up=False, extended=insert))
    keys.append(_key(key, up=True, extended=insert))
    if not ctrl_held:
        keys.append(_key(win32.VK_CONTROL, up=True, extended=False))
    array = (win32.INPUT * len(keys))(*keys)
    win32.SendInput(len(keys), array, ctypes.sizeof(win32.INPUT))


# ----------------------------------------------------------------------
# クリップボード
# ----------------------------------------------------------------------

def _open(owner, timeout: float) -> bool:
    """クリップボードを開く（ほかのアプリが開いていたら少し待ってやり直す）。"""
    deadline = time.perf_counter() + timeout
    while not win32.OpenClipboard(owner):
        if time.perf_counter() > deadline:
            return False
        time.sleep(0.005)
    return True


def read_text(owner) -> str | None:
    if not _open(owner, 0.5):
        return None
    try:
        handle = win32.GetClipboardData(win32.CF_UNICODETEXT)
        if not handle:
            return None
        pointer = win32.GlobalLock(handle)
        if not pointer:
            return None
        try:
            # 終端の NUL を信用せず、確保されている大きさの範囲だけ読む
            size = min(win32.GlobalSize(handle), 8_000_000) // 2 * 2
            text = ctypes.string_at(pointer, size).decode("utf-16-le", errors="replace")
            end = text.find("\0")
            return text if end < 0 else text[:end]
        finally:
            win32.GlobalUnlock(handle)
    finally:
        win32.CloseClipboard()


def set_text(owner, text: str) -> bool:
    if not _open(owner, 0.5):
        return False
    try:
        win32.EmptyClipboard()
        return _set_bytes(win32.CF_UNICODETEXT, (text + "\0").encode("utf-16-le"))
    finally:
        win32.CloseClipboard()


def _set_bytes(fmt: int, data: bytes) -> bool:
    """バイト列をそのままクリップボードに置く（OpenClipboard 済みであること）。"""
    handle = win32.GlobalAlloc(win32.GMEM_MOVEABLE, max(1, len(data)))
    if not handle:
        return False
    pointer = win32.GlobalLock(handle)
    if not pointer:
        win32.GlobalFree(handle)
        return False
    ctypes.memmove(pointer, data, len(data))
    win32.GlobalUnlock(handle)
    if win32.SetClipboardData(fmt, handle):
        return True           # 成功したらハンドルはシステムのもの
    win32.GlobalFree(handle)
    return False


class ClipboardBackup:
    """クリップボードの中身を形式ごとにまるごと写し取っておき、あとで書き戻す。

    文字だけでなく画像（DIB）やファイル（HDROP）も戻る。GDI ハンドルで渡される形式（CF_BITMAP など）は写せないが、
    同じ画像は DIB としても入っているので、DIB を戻せば Windows が CF_BITMAP を作り直す。
    """

    MAX_BYTES = 64 * 1024 * 1024
    # Excel などは要求されてはじめて各形式を作る（遅延レンダリング）ので、大きな範囲だと時間がかかる。ここで打ち切る。
    BUDGET = 0.3
    SKIPPED_NAMES = {"DataObject", "Ole Private Data", "OlePrivateData"}

    def __init__(self) -> None:
        self.items: list[tuple[int, bytes]] = []
        self.truncated = False

    @classmethod
    def capture(cls, owner) -> "ClipboardBackup | None":
        if not _open(owner, 0.3):
            return None
        backup = cls()
        try:
            start = time.perf_counter()
            total = 0
            fmt = 0
            while True:
                fmt = win32.EnumClipboardFormats(fmt)
                if not fmt:
                    break
                if cls._skip(fmt):
                    continue
                if time.perf_counter() - start > cls.BUDGET:
                    backup.truncated = True
                    break
                handle = win32.GetClipboardData(fmt)
                if not handle:
                    continue
                size = win32.GlobalSize(handle)
                if size <= 0:
                    continue
                if total + size > cls.MAX_BYTES:
                    backup.truncated = True
                    continue
                pointer = win32.GlobalLock(handle)
                if not pointer:
                    continue
                try:
                    backup.items.append((fmt, ctypes.string_at(pointer, size)))
                    total += size
                finally:
                    win32.GlobalUnlock(handle)
        finally:
            win32.CloseClipboard()
        return backup

    def restore(self, owner) -> bool:
        if not _open(owner, 0.5):
            return False
        try:
            win32.EmptyClipboard()
            if not self.items:
                return True       # もともと空だった
            for fmt, data in self.items:
                _set_bytes(fmt, data)
            # 書き戻しは新しいコピーではないので、Win+V のクリップボード履歴やクラウド同期に載せない
            for name in ("ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory",
                         "CanUploadToCloudClipboard"):
                _set_bytes(win32.RegisterClipboardFormatW(name), bytes(4))
            return True
        finally:
            win32.CloseClipboard()

    @classmethod
    def _skip(cls, fmt: int) -> bool:
        if fmt in (2, 3, 9, 14):        # CF_BITMAP、CF_METAFILEPICT、CF_PALETTE、CF_ENHMETAFILE（GDI ハンドル）
            return True
        if 0x0080 <= fmt <= 0x008E:     # CF_OWNERDISPLAY、CF_DSP*
            return True
        if 0x0200 <= fmt <= 0x03FF:     # CF_PRIVATEFIRST〜CF_GDIOBJLAST：中身はハンドルで、写しても意味がない
            return True
        if fmt >= 0xC000:
            buffer = ctypes.create_unicode_buffer(128)
            if win32.GetClipboardFormatNameW(fmt, buffer, 128) > 0 and buffer.value in cls.SKIPPED_NAMES:
                return True             # OLE の内部用（元のオブジェクトを指していて、書き戻すと壊れる）
        return False
