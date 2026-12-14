"""開発用のオプション（常駐はしない）。

- YomiPop.pyw --demo out.png [dark|light] [translate | translation=…] [text=…]：
    メモ帳もどきのウィンドウの上にポップアップを出し、スクリーンショットを撮る（読みは実際の IME、訳は実際の Google 翻訳。
    translation= を付けると通信せずにその文を訳として出す：見た目だけ確かめるとき用）
- YomiPop.pyw --selftest out.txt：IME の読みと翻訳を実際に試し、結果と時間を書き出す
"""

from __future__ import annotations

import ctypes
import struct
import threading
import time
import zlib

from . import theme, win32

DEMO_TEXT = "今日は良い天気ですね。紅葉狩りに行きましょう。"


def try_run(argv: list[str]) -> bool:
    if argv[:1] == ["--demo"] and len(argv) >= 2:
        _demo(argv[1], argv[2:])
        return True
    if argv[:1] == ["--selftest"] and len(argv) >= 2:
        _selftest(argv[1])
        return True
    return False


# ----------------------------------------------------------------------
# --selftest
# ----------------------------------------------------------------------

def _selftest(path: str) -> None:
    from .ime import ImeReader
    from .settings import Settings
    from .translator import Translator

    lines = []
    start = time.perf_counter()
    ime = ImeReader()
    lines.append(f"IME: available={ime.available} error={ime.error} {(time.perf_counter() - start) * 1000:.0f}ms")
    for text in ["今日は良い天気ですね。", "iPhone 15を3台買った", "一日中", "人気のない場所", "東京特許許可局。" * 20]:
        start = time.perf_counter()
        reading = ime.read(text)
        lines.append(f"  {(time.perf_counter() - start) * 1000:5.1f}ms {text[:30]} → {reading}")

    translator = Translator()
    settings = Settings.load()
    translator.api_key = settings.google_api_key
    lines.append(f"翻訳: {'公式 API' if translator.api_key else '無料の窓口'} → {translator.target}")
    for text in ["今日は良い天気ですね。紅葉狩りに行きましょう。", "人気のない場所で待ち合わせた。"]:
        done = threading.Event()
        out: dict = {}
        start = time.perf_counter()
        translator.translate(text, lambda r, p: (out.update(result=r, problem=p), done.set()))
        done.wait(15)
        lines.append(f"  {(time.perf_counter() - start) * 1000:5.0f}ms {text} → {out}")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


# ----------------------------------------------------------------------
# --demo
# ----------------------------------------------------------------------

def _demo(path: str, options: list[str]) -> None:
    from .host import HostWindow
    from .ime import ImeReader
    from .popup import Popup
    from .translator import Translator

    if "dark" in options:
        theme.force_dark = True
    elif "light" in options:
        theme.force_dark = False
    text = next((o[5:] for o in options if o.startswith("text=")), DEMO_TEXT)

    from .app import describe

    host = HostWindow()
    ime = ImeReader()
    reading, note = describe(text, ime)
    area = win32.monitor_at(0, 0)
    scale = area.scale
    left, top = area.work.left + round(80 * scale), area.work.top + round(80 * scale)
    width, height = round(860 * scale), round(330 * scale)
    backdrop = _Backdrop(text, left, top, width, height, scale)

    bounds: list = []
    popup = Popup(on_copy=lambda r: None, on_translate=lambda t, token: None, on_hover=lambda: None,
                  on_bounds=lambda b: bounds.append(b) if b else None)
    anchor = backdrop.anchor
    popup.show_text(anchor, text, reading, note)
    _pump(0.4)
    given = next((o[12:] for o in options if o.startswith("translation=")), None)
    if given is not None:
        # 訳の見た目だけ確かめる（通信しない）
        popup._click("translate")
        popup.set_translation(popup._translation_token, given, None)
        _pump(0.4)
    elif "translate" in options:
        popup._click("translate")
        done = threading.Event()
        translator = Translator()
        from .settings import Settings
        translator.api_key = Settings.load().google_api_key
        token = popup._translation_token
        translator.translate(text, lambda r, p: host.post(lambda: (popup.set_translation(token, r, p), done.set())))
        deadline = time.perf_counter() + 15
        while not done.is_set() and time.perf_counter() < deadline:
            _pump(0.05)
        _pump(0.4)
    # ポップアップ（と影）がはみ出していたら背景のウィンドウを広げてから撮る（画面のほかの部分が写り込まないように）
    right, bottom = left + width, top + height
    if bounds:
        margin = round(32 * scale)
        right = max(right, bounds[-1][2] + margin)
        bottom = max(bottom, bounds[-1][3] + margin)
        win32.SetWindowPos(backdrop.hwnd, None, left, top, right - left, bottom - top,
                           win32.SWP_NOZORDER | win32.SWP_NOACTIVATE)
        _pump(0.2)
    capture(left, top, right - left, bottom - top, path)
    popup.hide()
    win32.DestroyWindow(backdrop.hwnd)
    ime.close()


def _pump(seconds: float) -> None:
    msg = win32.MSG()
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        while win32.PeekMessageW(ctypes.byref(msg), None, 0, 0, win32.PM_REMOVE):
            win32.TranslateMessage(ctypes.byref(msg))
            win32.DispatchMessageW(ctypes.byref(msg))
        time.sleep(0.005)


class _Backdrop:
    """スクリーンショットの背景：文を選択した状態のメモ帳もどき。"""

    def __init__(self, text: str, x: int, y: int, w: int, h: int, scale: float):
        self._text = text
        self._scale = scale
        dark = theme.current().dark
        self._bg = (0x20, 0x20, 0x20) if dark else (0xFF, 0xFF, 0xFF)
        self._bar = (0x2D, 0x2D, 0x2D) if dark else (0xF3, 0xF3, 0xF3)
        self._fg = (0xE6, 0xE6, 0xE6) if dark else (0x1A, 0x1A, 0x1A)
        self._dim = (0x9A, 0x9A, 0x9A) if dark else (0x6A, 0x6A, 0x6A)
        self._select = (0x26, 0x4F, 0x78) if dark else (0xCC, 0xE8, 0xFF)
        self._proc = win32.WNDPROC(self._wndproc)
        hinstance = win32.GetModuleHandleW(None)
        wc = win32.WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(wc)
        wc.lpfnWndProc = self._proc
        wc.hInstance = hinstance
        wc.hCursor = win32.LoadCursorW(None, win32.IDC_ARROW)
        wc.lpszClassName = "YomiPop.DemoBackdrop"
        win32.RegisterClassExW(ctypes.byref(wc))
        self.hwnd = win32.CreateWindowExW(win32.WS_EX_TOPMOST | win32.WS_EX_TOOLWINDOW | win32.WS_EX_NOACTIVATE,
                                          wc.lpszClassName, "memo.txt", win32.WS_POPUP, x, y, w, h, None, None,
                                          hinstance, None)
        self._text_x, self._text_y = round(24 * scale), round(64 * scale)
        hdc = win32.GetDC(self.hwnd)
        font = self._font(16)
        old = win32.SelectObject(hdc, font)
        size = win32.SIZE()
        win32.GetTextExtentExPointW(hdc, text, win32.utf16_len(text), 0, None, None, ctypes.byref(size))
        win32.SelectObject(hdc, old)
        win32.ReleaseDC(self.hwnd, hdc)
        self._text_w, self._text_h = min(size.cx, w - 2 * self._text_x), size.cy
        self.anchor = (x + min(self._text_x + size.cx - round(30 * scale), w // 3), y + self._text_y + size.cy // 2)
        win32.ShowWindow(self.hwnd, win32.SW_SHOWNOACTIVATE)
        win32.UpdateWindow(self.hwnd)

    def _font(self, px: int) -> int:
        return win32.CreateFontW(-round(px * self._scale), 0, 0, 0, win32.FW_NORMAL, 0, 0, 0, win32.DEFAULT_CHARSET,
                                 0, 0, win32.CLEARTYPE_QUALITY, 0, "Yu Gothic UI")

    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == win32.WM_PAINT:
            ps = win32.PAINTSTRUCT()
            hdc = win32.BeginPaint(hwnd, ctypes.byref(ps))
            rect = win32.RECT()
            win32.GetClientRect(hwnd, ctypes.byref(rect))
            s = self._scale
            _fill(hdc, (0, 0, rect.right, rect.bottom), self._bg)
            _fill(hdc, (0, 0, rect.right, round(40 * s)), self._bar)
            win32.SetBkMode(hdc, win32.TRANSPARENT)
            title = self._font(13)
            old = win32.SelectObject(hdc, title)
            win32.SetTextColor(hdc, win32.rgb(self._dim))
            label = "memo.txt - メモ帳"
            win32.ExtTextOutW(hdc, round(16 * s), round(11 * s), 0, None, label, win32.utf16_len(label), None)
            body = self._font(16)
            win32.SelectObject(hdc, body)
            win32.DeleteObject(title)
            _fill(hdc, (self._text_x, self._text_y, self._text_x + self._text_w, self._text_y + self._text_h),
                  self._select)
            win32.SetTextColor(hdc, win32.rgb(self._fg))
            win32.ExtTextOutW(hdc, self._text_x, self._text_y, 0, None, self._text, win32.utf16_len(self._text), None)
            other = "読み方を知りたい文を選んで、Ctrl を押しながら右クリック。"
            win32.SetTextColor(hdc, win32.rgb(self._dim))
            win32.ExtTextOutW(hdc, self._text_x, self._text_y + round(40 * s), 0, None, other,
                              win32.utf16_len(other), None)
            win32.SelectObject(hdc, old)
            win32.DeleteObject(body)
            win32.EndPaint(hwnd, ctypes.byref(ps))
            return 0
        if msg == win32.WM_MOUSEACTIVATE:
            return win32.MA_NOACTIVATE
        return win32.DefWindowProcW(hwnd, msg, wparam, lparam)


def _fill(hdc, rect, color) -> None:
    brush = win32.CreateSolidBrush(win32.rgb(color))
    win32.FillRect(hdc, ctypes.byref(win32.RECT(*rect)), brush)
    win32.DeleteObject(brush)


# ----------------------------------------------------------------------
# スクリーンショット（PNG。標準ライブラリだけで書く）
# ----------------------------------------------------------------------

def capture(x: int, y: int, width: int, height: int, path: str) -> None:
    screen = win32.GetDC(None)
    mem = win32.CreateCompatibleDC(screen)
    info = win32.BITMAPINFOHEADER()
    info.biSize = ctypes.sizeof(info)
    info.biWidth, info.biHeight = width, -height          # 上の行から
    info.biPlanes, info.biBitCount = 1, 32
    bits = ctypes.c_void_p()
    bitmap = win32.CreateDIBSection(screen, ctypes.byref(info), win32.DIB_RGB_COLORS, ctypes.byref(bits), None, 0)
    old = win32.SelectObject(mem, bitmap)
    win32.BitBlt(mem, 0, 0, width, height, screen, x, y, win32.SRCCOPY | win32.CAPTUREBLT)
    win32.GdiFlush()
    data = ctypes.string_at(bits, width * height * 4)
    win32.SelectObject(mem, old)
    win32.DeleteObject(bitmap)
    win32.DeleteDC(mem)
    win32.ReleaseDC(None, screen)
    write_png(path, width, height, data)


def write_png(path: str, width: int, height: int, bgra: bytes) -> None:
    raw = bytearray()
    stride = width * 4
    for row in range(height):
        line = bgra[row * stride:(row + 1) * stride]
        rgb = bytearray(width * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = line[2::4], line[1::4], line[0::4]
        raw += b"\0" + rgb

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload))

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
                + chunk(b"IEND", b""))
