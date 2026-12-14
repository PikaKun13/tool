"""読みを出すポップアップ。一度だけ作り、あとは表示 / 非表示を繰り返す。

アクティブにならないウィンドウ（WS_EX_NOACTIVATE、クリックされても MA_NOACTIVATE）なので、
出ても、ボタンを押しても、元のアプリのフォーカスと選択範囲はそのまま。
外側のクリックや Esc で閉じる処理は InputHook が受け持つ（このウィンドウはキー入力を受け取らない）。

描画は GDI で自前で行う（文字の折り返し・スクロール・ボタン）。大きさは C# / WPF 版と同じ DIP の値を拡大率で掛けて決める。
Win11 では角丸と影を DWM が付ける（Win10 では角は四角、影は CS_DROPSHADOW）。
"""

from __future__ import annotations

import ctypes
import time
from typing import Callable

from . import kana, linebreak, placement, theme, win32
from .settings import log

MAX_ORIGINAL_CHARS = 400

_CLASS = "YomiPop.Popup"
_TIMER_ANIM = 1
_TIMER_COPIED = 2

# 大きさ（DIP。表示するディスプレイの拡大率を掛けて使う）
_MIN_W, _MAX_W, _MAX_VIEW_H = 200, 460, 380
_PAD_L, _PAD_T, _PAD_R, _PAD_B = 16, 12, 16, 6
_ORIGINAL_PX, _ORIGINAL_LINE, _ORIGINAL_MAX_LINES = 12, 17, 3
_READING_PX, _READING_GAP = 19, 3
_NOTE_PX, _NOTE_GAP = 12.5, 2
_TRANSLATION_PX, _TRANSLATION_LINE, _TRANSLATION_GAP, _SEPARATOR_GAP = 14, 21, 10, 9
_BUTTON_PX, _BUTTON_H, _BUTTON_MIN_W, _BUTTON_PAD, _BUTTON_GAP, _BUTTON_RADIUS = 12.5, 28, 44, 10, 2, 5
_ACTIONS_L, _ACTIONS_R, _ACTIONS_B = 12, 10, 10
_THUMB_W, _THUMB_MARGIN_R, _THUMB_MARGIN_V, _THUMB_MIN_H = 6, 2, 6, 24
_WHEEL_STEP = 48           # ホイール 1 目盛り（120）でのスクロール量

_JA_FONT = "Yu Gothic UI"
# 訳のフォント（翻訳先の言語ごと）。足りない文字は Windows のフォントリンクでほかのフォントから補われる
_TRANSLATION_FONTS = {"zh-cn": "Microsoft YaHei UI", "zh": "Microsoft YaHei UI", "zh-tw": "Microsoft JhengHei UI",
                      "zh-hk": "Microsoft JhengHei UI", "ja": _JA_FONT, "ko": "Malgun Gothic"}
_LATIN_FONT = "Segoe UI"


def translation_font_name(lang: str) -> str:
    return _TRANSLATION_FONTS.get(lang.lower(), _LATIN_FONT)


def _ease_out(t: float) -> float:
    return 1 - (1 - t) ** 3


class _Block:
    """折り返し済みの文章 1 つ（原文・読み・注記・訳）。y はスクロール領域の中での位置。"""

    def __init__(self, font, color: str, lines: list[str], y: int, line_h: int, text_h: int, fade: str = ""):
        self.font = font
        self.color = color
        self.lines = lines
        self.y = y
        self.line_h = line_h
        self.offset = (line_h - text_h) // 2       # 行の高さの中で文字を上下中央に
        self.fade = fade


class Popup:
    def __init__(self, on_copy: Callable[[str], None], on_translate: Callable[[str, int], None],
                 on_hover: Callable[[], None], on_bounds: Callable[[tuple[int, int, int, int] | None], None]):
        self._on_copy = on_copy
        self._on_translate = on_translate
        self._on_hover = on_hover
        self._on_bounds = on_bounds
        self._theme = theme.current()
        self._fonts: dict[tuple[str, int], int] = {}
        self._scale = 1.0

        # 表示する内容
        self._text = ""                  # 翻訳する原文
        self._original: str | None = None
        self._reading: str | None = None
        self._note: str | None = None
        self._translation: str | None = None
        self._translation_dim = False    # 「翻訳中…」や失敗の説明は薄い色で
        self._translation_token = 0      # 「翻訳」を押すたびに増やす：古い訳が後から届いても出さない
        self.translation_lang = "zh-CN"  # 翻訳先の言語（訳のフォントを選ぶのに使う）
        self._actions = False
        self._copy_visible = False
        self._translate_enabled = True
        self._copy_label = "コピー"

        # 配置と描画の状態
        self._visible = False
        self._anchor = (0, 0)
        self._flip = (False, False)
        self._w = self._h = 0
        self._view_h = 0
        self._content_h = 0
        self._scroll = 0
        self._blocks: list[_Block] = []
        self._separator: tuple[int, int, int, int] | None = None
        self._buttons: dict[str, tuple[int, int, int, int]] = {}
        self._button_labels: dict[str, str] = {}
        self._hover: str | None = None
        self._pressed: str | None = None
        self._drag: tuple[int, int] | None = None        # つまみのドラッグ：(開始時のマウスの y, 開始時のスクロール位置)
        self._tracking = False
        self._hovered = False

        # アニメーション：名前 → (開始時刻, 長さ, 始値, 終値, イージング)
        self._anims: dict[str, tuple[float, float, float, float, bool]] = {}
        self._values = {"alpha": 1.0, "slide": 0.0, "translation": 1.0}
        self._fine_timer = False

        self._proc = win32.WNDPROC(self._wndproc)
        hinstance = win32.GetModuleHandleW(None)
        wc = win32.WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(wc)
        wc.style = win32.CS_DROPSHADOW
        wc.lpfnWndProc = self._proc
        wc.hInstance = hinstance
        wc.hCursor = win32.LoadCursorW(None, win32.IDC_ARROW)
        wc.lpszClassName = _CLASS
        win32.RegisterClassExW(ctypes.byref(wc))
        self._hand = win32.LoadCursorW(None, win32.IDC_HAND)
        self._arrow = wc.hCursor
        self.hwnd = win32.CreateWindowExW(
            win32.WS_EX_TOPMOST | win32.WS_EX_TOOLWINDOW | win32.WS_EX_NOACTIVATE, _CLASS, "YomiPop",
            win32.WS_POPUP, 0, 0, 1, 1, None, None, hinstance, None)
        win32.set_dwm_int(self.hwnd, win32.DWMWA_WINDOW_CORNER_PREFERENCE, win32.DWMWCP_ROUND)
        # システムの表示アニメーションを、自前のフェードに置き換える
        win32.set_dwm_int(self.hwnd, win32.DWMWA_TRANSITIONS_FORCEDISABLED, 1)
        self.apply_theme(self._theme)

    @property
    def visible(self) -> bool:
        return self._visible

    # ------------------------------------------------------------------
    # 表示する内容
    # ------------------------------------------------------------------

    def show_loading(self, anchor: tuple[int, int]) -> None:
        """選択範囲のコピーに時間がかかっているあいだの仮表示。"""
        self._reset()
        self._note = "…"
        self._open(anchor)

    def show_message(self, anchor: tuple[int, int], message: str) -> None:
        self._reset()
        self._note = message
        self._open(anchor)

    def show_text(self, anchor: tuple[int, int], text: str, reading: str | None, note: str | None) -> None:
        """選択した文とその読み。reading が None なら読みの代わりに note を出す（翻訳はできる）。"""
        self._reset()
        self._text = text
        shown, cut = kana.truncate(text, MAX_ORIGINAL_CHARS)
        self._original = shown + ("…" if cut else "")
        self._reading = reading
        self._note = note
        self._actions = True
        self._copy_visible = reading is not None
        self._open(anchor)

    def hide(self) -> None:
        if not self._visible:
            return
        self._visible = False
        self._stop_anims()
        if win32.GetCapture() == self.hwnd:
            win32.ReleaseCapture()
        win32.ShowWindow(self.hwnd, win32.SW_HIDE)
        self._on_bounds(None)

    def set_copied(self) -> None:
        """「コピー」が済んだ：1.2 秒だけ「コピーしました」にする。"""
        self._copy_label = "コピーしました"
        win32.SetTimer(self.hwnd, _TIMER_COPIED, 1200, None)
        self._relayout()

    def set_translation(self, token: int, result: str | None, problem: str | None) -> None:
        """訳が届いた。token が今の「翻訳」のものでなければ（そのあいだに閉じた、別の文になった）捨てる。"""
        if not self._visible or token != self._translation_token:
            return
        if result is not None:
            self._translation = result
            self._translation_dim = False
            self._animate("translation", 0.0, 1.0, 0.16, ease=False)
        else:
            self._translation = f"翻訳できませんでした：{problem}"
            self._translation_dim = True
            self._translate_enabled = True
        self._relayout()

    def scroll_by(self, wheel_delta: int) -> None:
        self._scroll_to(self._scroll - round(wheel_delta / 120 * _WHEEL_STEP * self._scale))

    def _reset(self) -> None:
        self._text = ""
        self._original = self._reading = self._note = self._translation = None
        self._translation_dim = False
        self._translation_token += 1
        self._actions = self._copy_visible = False
        self._translate_enabled = True
        self._copy_label = "コピー"
        win32.KillTimer(self.hwnd, _TIMER_COPIED)
        self._scroll = 0
        self._hover = self._pressed = None
        self._drag = None
        self._values["translation"] = 1.0
        self._anims.pop("translation", None)

    # ------------------------------------------------------------------
    # ボタン
    # ------------------------------------------------------------------

    def _click(self, button: str) -> None:
        if button == "copy" and self._reading:
            self._on_copy(self._reading)
        elif button == "translate" and self._text and self._translate_enabled:
            self._translate_enabled = False
            self._translation = "翻訳中…"
            self._translation_dim = True
            self._translation_token += 1
            self._relayout()
            self._on_translate(self._text, self._translation_token)

    def _button_enabled(self, button: str) -> bool:
        return button != "translate" or self._translate_enabled

    # ------------------------------------------------------------------
    # 見た目
    # ------------------------------------------------------------------

    def apply_theme(self, value: theme.Theme) -> None:
        self._theme = value
        win32.set_dwm_int(self.hwnd, win32.DWMWA_USE_IMMERSIVE_DARK_MODE, 1 if value.dark else 0)
        if self._visible:
            win32.InvalidateRect(self.hwnd, None, False)

    def _font(self, face: str, px: float) -> int:
        size = max(1, round(px * self._scale))
        key = (face, size)
        font = self._fonts.get(key)
        if font is None:
            font = win32.CreateFontW(-size, 0, 0, 0, win32.FW_NORMAL, 0, 0, 0, win32.DEFAULT_CHARSET, 0, 0,
                                     win32.CLEARTYPE_QUALITY, 0, face)
            self._fonts[key] = font
        return font

    def _px(self, dip: float) -> int:
        return round(dip * self._scale)

    # ------------------------------------------------------------------
    # 配置
    # ------------------------------------------------------------------

    def _open(self, anchor: tuple[int, int]) -> None:
        """anchor（マウスの位置）の右下に開く。はみ出すなら左 / 上に反転する。表示中なら内容だけ差し替えて置き直す。"""
        reopening = self._visible and anchor == self._anchor
        self._anchor = anchor
        area = win32.monitor_at(*anchor)
        if area.scale != self._scale:
            self._scale = area.scale
        self._theme = theme.current()
        win32.set_dwm_int(self.hwnd, win32.DWMWA_USE_IMMERSIVE_DARK_MODE, 1 if self._theme.dark else 0)
        self._layout()
        offset = self._px(2)
        work = area.work
        self._flip = placement.decide(anchor[0], anchor[1], self._w, self._h, work.right, work.bottom, offset)

        if reopening:
            self._animate("alpha", 0.5, 1.0, 0.10)
        else:
            self._values["slide"] = 6.0
            self._values["alpha"] = 0.0
            self._animate("slide", 6.0, 0.0, 0.14)
            self._animate("alpha", 0.0, 1.0, 0.14)
        self._visible = True
        self._hovered = False
        self._place(show=True)
        # 表示した直後に描いておく（前回の内容が 1 コマ見えないように）
        win32.UpdateWindow(self.hwnd)

    def _relayout(self) -> None:
        """内容が変わった（訳が出た、ボタンの文字が変わった）：大きさを測り直して、向きはそのままで置き直す。"""
        if not self._visible:
            return
        self._layout()
        self._place(show=False)
        win32.InvalidateRect(self.hwnd, None, False)

    def _place(self, show: bool) -> None:
        area = win32.monitor_at(*self._anchor)
        work = area.work
        x, y = placement.compute(self._anchor[0], self._anchor[1], self._w, self._h,
                                 work.left, work.top, work.right, work.bottom, self._px(2), *self._flip)
        flags = win32.SWP_NOACTIVATE | (win32.SWP_SHOWWINDOW if show else 0)
        win32.SetWindowPos(self.hwnd, win32.HWND_TOPMOST, x, y, self._w, self._h, flags)
        self._on_bounds((x, y, x + self._w, y + self._h))

    # ------------------------------------------------------------------
    # レイアウト（大きさと、何をどこに描くか）
    # ------------------------------------------------------------------

    def _layout(self) -> None:
        hdc = win32.GetDC(self.hwnd)
        try:
            self._layout_with(hdc)
        finally:
            win32.ReleaseDC(self.hwnd, hdc)

    def _layout_with(self, hdc) -> None:
        px = self._px
        pad_l, pad_r = px(_PAD_L), px(_PAD_R)

        # (フォント, 文字の色, 文, 行の高さ（None = フォントなり）, 上の間隔, 最大行数, フェードの名前)
        specs = []
        if self._original is not None:
            specs.append((self._font(_JA_FONT, _ORIGINAL_PX), "secondary", self._original, px(_ORIGINAL_LINE), 0,
                          _ORIGINAL_MAX_LINES, ""))
        if self._reading is not None:
            specs.append((self._font(_JA_FONT, _READING_PX), "text", self._reading, None,
                          px(_READING_GAP) if specs else 0, 0, ""))
        if self._note is not None:
            specs.append((self._font(_JA_FONT, _NOTE_PX), "tertiary", self._note, None,
                          px(_NOTE_GAP) if specs else 0, 0, ""))

        # ボタン（右寄せ）
        buttons: list[tuple[str, str]] = []
        if self._actions:
            if self._copy_visible:
                buttons.append(("copy", self._copy_label))
            buttons.append(("translate", "翻訳"))
        button_font = self._font(_JA_FONT, _BUTTON_PX)
        button_widths = [max(px(_BUTTON_MIN_W), _text_width(hdc, button_font, label) + 2 * px(_BUTTON_PAD))
                         for _, label in buttons]
        actions_w = (px(_ACTIONS_L) + sum(button_widths) + px(_BUTTON_GAP) * max(0, len(buttons) - 1)
                     + px(_ACTIONS_R)) if buttons else 0

        # 幅：いちばん長い行が折り返さずに入る幅（最小〜最大の範囲で）
        natural = 0
        for font, _, text, _, _, _, _ in specs:
            natural = max(natural, _natural_width(hdc, font, text))
        # 「翻訳中…」や失敗の説明は日本語なので、訳のフォントではなく日本語のフォントで
        face = _JA_FONT if self._translation_dim else translation_font_name(self.translation_lang)
        translation_font = self._font(face, _TRANSLATION_PX)
        if self._translation is not None:
            natural = max(natural, _natural_width(hdc, translation_font, self._translation))
        width = max(px(_MIN_W), min(px(_MAX_W), max(natural + pad_l + pad_r, actions_w)))
        text_w = width - pad_l - pad_r

        # 上から順に積む
        blocks = []
        y = px(_PAD_T)
        for font, color, text, line_h, gap, max_lines, fade in specs:
            y += gap
            text_h = _text_height(hdc, font)
            line_h = line_h or text_h
            lines = _wrap(hdc, font, text, text_w)
            if max_lines and len(lines) > max_lines:
                lines = lines[:max_lines]
                lines[-1] = _ellipsize(hdc, font, lines[-1], text_w)
            blocks.append(_Block(font, color, lines, y, line_h, text_h, fade))
            y += line_h * len(lines)

        self._separator = None
        if self._translation is not None:
            y += px(_TRANSLATION_GAP)
            thickness = max(1, px(1))
            self._separator = (pad_l, y, width - pad_r, y + thickness)
            y += thickness + px(_SEPARATOR_GAP)
            text_h = _text_height(hdc, translation_font)
            line_h = max(text_h, px(_TRANSLATION_LINE))
            lines = _wrap(hdc, translation_font, self._translation, text_w)
            color = "tertiary" if self._translation_dim else "text"
            blocks.append(_Block(translation_font, color, lines, y, line_h, text_h, "translation"))
            y += line_h * len(lines)

        self._content_h = y + px(_PAD_B)
        self._view_h = min(self._content_h, px(_MAX_VIEW_H))
        self._blocks = blocks
        self._scroll = max(0, min(self._scroll, self._content_h - self._view_h))

        self._buttons = {}
        height = self._view_h
        if buttons:
            right = width - px(_ACTIONS_R)
            top = self._view_h
            for (name, label), w in reversed(list(zip(buttons, button_widths))):
                self._buttons[name] = (right - w, top, right, top + px(_BUTTON_H))
                right -= w + px(_BUTTON_GAP)
            self._button_labels = dict(buttons)
            height += px(_BUTTON_H) + px(_ACTIONS_B)
        self._w, self._h = width, height

    # ------------------------------------------------------------------
    # 描画
    # ------------------------------------------------------------------

    def _paint(self, hdc) -> None:
        w, h = self._w, self._h
        mem = win32.CreateCompatibleDC(hdc)
        bitmap = win32.CreateCompatibleBitmap(hdc, w, h)
        old_bitmap = win32.SelectObject(mem, bitmap)
        try:
            t = self._theme
            alpha = self._values["alpha"]
            slide = round(self._values["slide"] * self._scale)
            _fill(mem, (0, 0, w, h), t.background)
            win32.SetBkMode(mem, win32.TRANSPARENT)

            # スクロールする部分（原文・読み・注記・訳）
            saved = win32.SaveDC(mem)
            win32.IntersectClipRect(mem, 0, slide, w, self._view_h + slide)
            top = slide - self._scroll
            for block in self._blocks:
                a = alpha * (self._values["translation"] if block.fade == "translation" else 1.0)
                win32.SetTextColor(mem, win32.rgb(theme.mix(t.background, getattr(t, block.color), a)))
                old_font = win32.SelectObject(mem, block.font)
                x = self._px(_PAD_L)
                for i, line in enumerate(block.lines):
                    ly = top + block.y + i * block.line_h
                    if ly + block.line_h < 0 or ly > self._view_h + slide:
                        continue      # 見えていない行は描かない
                    win32.ExtTextOutW(mem, x, ly + block.offset, 0, None, line, win32.utf16_len(line), None)
                win32.SelectObject(mem, old_font)
            if self._separator is not None:
                l, st, r, sb = self._separator
                _fill(mem, (l, st + top, r, sb + top), theme.mix(t.background, t.separator, alpha))
            thumb = self._thumb_rect()
            if thumb is not None:
                l, tt, r, tb = thumb
                _round_rect(mem, (l, tt + slide, r, tb + slide), self._px(3),
                            theme.mix(t.background, t.thumb, alpha))
            win32.RestoreDC(mem, saved)

            # ボタン
            font = self._font(_JA_FONT, _BUTTON_PX)
            old_font = win32.SelectObject(mem, font)
            for name, (l, bt, r, bb) in self._buttons.items():
                enabled = self._button_enabled(name)
                if enabled and (self._pressed == name or self._hover == name):
                    fill = t.pressed if self._pressed == name and self._hover == name else t.hover
                    _round_rect(mem, (l, bt + slide, r, bb + slide), self._px(_BUTTON_RADIUS),
                                theme.mix(t.background, fill, alpha))
                a = alpha * (1.0 if enabled else 0.4)
                win32.SetTextColor(mem, win32.rgb(theme.mix(t.background, t.accent_text, a)))
                label = self._button_labels[name]
                tw = _text_width(mem, font, label)
                th = _text_height(mem, font)
                win32.ExtTextOutW(mem, l + (r - l - tw) // 2, bt + slide + (bb - bt - th) // 2, 0, None,
                                  label, win32.utf16_len(label), None)
            win32.SelectObject(mem, old_font)

            win32.BitBlt(hdc, 0, 0, w, h, mem, 0, 0, win32.SRCCOPY)
        finally:
            win32.SelectObject(mem, old_bitmap)
            win32.DeleteObject(bitmap)
            win32.DeleteDC(mem)

    def _thumb_rect(self) -> tuple[int, int, int, int] | None:
        """スクロールバーのつまみ（長い文で、全部が入りきらないときだけ）。"""
        if self._content_h <= self._view_h:
            return None
        track_top = self._px(_THUMB_MARGIN_V)
        track_h = self._view_h - 2 * track_top
        thumb_h = max(self._px(_THUMB_MIN_H), track_h * self._view_h // self._content_h)
        span = self._content_h - self._view_h
        y = track_top + (track_h - thumb_h) * self._scroll // span
        right = self._w - self._px(_THUMB_MARGIN_R)
        return right - self._px(_THUMB_W), y, right, y + thumb_h

    def _scroll_to(self, value: int) -> None:
        value = max(0, min(value, self._content_h - self._view_h))
        if value != self._scroll:
            self._scroll = value
            win32.InvalidateRect(self.hwnd, None, False)

    # ------------------------------------------------------------------
    # アニメーション
    # ------------------------------------------------------------------

    def _animate(self, name: str, start: float, end: float, duration: float, ease: bool = True) -> None:
        self._values[name] = start
        self._anims[name] = (time.perf_counter(), duration, start, end, ease)
        if not self._fine_timer:
            # タイマーの粒度を 1ms にして、10ms ごとにコマを進める（ふだんの 15.6ms 刻みだとカクつく）
            win32.timeBeginPeriod(1)
            self._fine_timer = True
        win32.SetTimer(self.hwnd, _TIMER_ANIM, 10, None)

    def _tick(self) -> None:
        now = time.perf_counter()
        for name, (began, duration, start, end, ease) in list(self._anims.items()):
            t = min(1.0, (now - began) / duration)
            self._values[name] = start + (end - start) * (_ease_out(t) if ease else t)
            if t >= 1.0:
                del self._anims[name]
        if not self._anims:
            self._stop_anims()
        win32.InvalidateRect(self.hwnd, None, False)

    def _stop_anims(self) -> None:
        for name, (_, _, _, end, _) in self._anims.items():
            self._values[name] = end
        self._anims.clear()
        win32.KillTimer(self.hwnd, _TIMER_ANIM)
        if self._fine_timer:
            win32.timeEndPeriod(1)
            self._fine_timer = False

    # ------------------------------------------------------------------
    # マウス
    # ------------------------------------------------------------------

    def _button_at(self, x: int, y: int) -> str | None:
        for name, (l, t, r, b) in self._buttons.items():
            if l <= x < r and t <= y < b:
                return name
        return None

    def _mouse_move(self, x: int, y: int) -> None:
        if not self._hovered:
            self._hovered = True
            self._on_hover()        # 翻訳の接続を先に張っておく
        if not self._tracking:
            tme = win32.TRACKMOUSEEVENT(ctypes.sizeof(win32.TRACKMOUSEEVENT), win32.TME_LEAVE, self.hwnd, 0)
            self._tracking = bool(win32.TrackMouseEvent(ctypes.byref(tme)))
        if self._drag is not None:
            start_y, start_scroll = self._drag
            thumb = self._thumb_rect()
            if thumb is not None:
                track_h = self._view_h - 2 * self._px(_THUMB_MARGIN_V)
                movable = max(1, track_h - (thumb[3] - thumb[1]))
                self._scroll_to(start_scroll + (y - start_y) * (self._content_h - self._view_h) // movable)
            return
        hover = self._button_at(x, y)
        if hover != self._hover:
            self._hover = hover
            win32.InvalidateRect(self.hwnd, None, False)

    def _mouse_down(self, x: int, y: int) -> None:
        button = self._button_at(x, y)
        if button is not None and self._button_enabled(button):
            self._pressed = button
            win32.SetCapture(self.hwnd)
            win32.InvalidateRect(self.hwnd, None, False)
            return
        thumb = self._thumb_rect()
        if thumb is not None and thumb[0] - self._px(4) <= x and thumb[1] <= y < thumb[3]:
            self._drag = (y, self._scroll)
            win32.SetCapture(self.hwnd)

    def _mouse_up(self, x: int, y: int) -> None:
        pressed = self._pressed
        self._pressed = None
        self._drag = None
        if win32.GetCapture() == self.hwnd:
            win32.ReleaseCapture()
        if pressed is not None:
            win32.InvalidateRect(self.hwnd, None, False)
            if self._button_at(x, y) == pressed:
                self._click(pressed)

    # ------------------------------------------------------------------
    # ウィンドウ プロシージャ
    # ------------------------------------------------------------------

    def _wndproc(self, hwnd, msg, wparam, lparam):
        try:
            result = self._handle(msg, wparam, lparam)
            if result is not None:
                return result
        except Exception as ex:      # noqa: BLE001  ここで例外を外に出すと、ctypes が黙って 0 を返す
            log(f"ポップアップで例外: {ex!r}")
        return win32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _handle(self, msg: int, wparam: int, lparam: int) -> int | None:
        if msg == win32.WM_PAINT:
            ps = win32.PAINTSTRUCT()
            hdc = win32.BeginPaint(self.hwnd, ctypes.byref(ps))
            try:
                if self._w and self._h:
                    self._paint(hdc)
            finally:
                win32.EndPaint(self.hwnd, ctypes.byref(ps))
            return 0
        if msg == win32.WM_ERASEBKGND:
            return 1
        if msg == win32.WM_MOUSEACTIVATE:
            return win32.MA_NOACTIVATE           # ボタンを押してもアクティブにならない
        if msg == win32.WM_NCHITTEST:
            return win32.HTCLIENT
        if msg == win32.WM_SETCURSOR:
            point = win32.POINT()
            win32.GetCursorPos(ctypes.byref(point))
            rect = win32.RECT()
            win32.GetWindowRect(self.hwnd, ctypes.byref(rect))
            button = self._button_at(point.x - rect.left, point.y - rect.top)
            win32.SetCursor(self._hand if button and self._button_enabled(button) else self._arrow)
            return 1
        if msg == win32.WM_MOUSEMOVE:
            self._mouse_move(*_xy(lparam))
            return 0
        if msg == win32.WM_MOUSELEAVE:
            self._tracking = False
            if self._hover is not None:
                self._hover = None
                win32.InvalidateRect(self.hwnd, None, False)
            return 0
        if msg == win32.WM_LBUTTONDOWN:
            self._mouse_down(*_xy(lparam))
            return 0
        if msg == win32.WM_LBUTTONUP:
            self._mouse_up(*_xy(lparam))
            return 0
        if msg == win32.WM_CAPTURECHANGED:
            if self._pressed is not None or self._drag is not None:
                self._pressed = None
                self._drag = None
                win32.InvalidateRect(self.hwnd, None, False)
            return 0
        if msg == win32.WM_MOUSEWHEEL:
            self.scroll_by(ctypes.c_short(wparam >> 16).value)
            return 0
        if msg == win32.WM_TIMER:
            if wparam == _TIMER_ANIM:
                self._tick()
            elif wparam == _TIMER_COPIED:
                win32.KillTimer(self.hwnd, _TIMER_COPIED)
                self._copy_label = "コピー"
                self._relayout()
            return 0
        if msg == win32.WM_DPICHANGED:
            return 0                                # 大きさは表示するたびに自分で決めている
        return None


# ----------------------------------------------------------------------
# GDI の小道具
# ----------------------------------------------------------------------

def _xy(lparam: int) -> tuple[int, int]:
    return ctypes.c_short(lparam & 0xFFFF).value, ctypes.c_short((lparam >> 16) & 0xFFFF).value


def _fill(hdc, rect: tuple[int, int, int, int], color: theme.Color) -> None:
    brush = win32.CreateSolidBrush(win32.rgb(color))
    win32.FillRect(hdc, ctypes.byref(win32.RECT(*rect)), brush)
    win32.DeleteObject(brush)


def _round_rect(hdc, rect: tuple[int, int, int, int], radius: int, color: theme.Color) -> None:
    brush = win32.CreateSolidBrush(win32.rgb(color))
    old_brush = win32.SelectObject(hdc, brush)
    old_pen = win32.SelectObject(hdc, win32.GetStockObject(win32.NULL_PEN))
    l, t, r, b = rect
    # NULL_PEN だと右端と下端の 1 ピクセルが塗られないので、その分広げる
    win32.RoundRect(hdc, l, t, r + 1, b + 1, radius * 2, radius * 2)
    win32.SelectObject(hdc, old_pen)
    win32.SelectObject(hdc, old_brush)
    win32.DeleteObject(brush)


def _extents(hdc, font, text: str) -> list[int]:
    """text の先頭から各文字までの幅（累積）。1 文字ずつ（サロゲートペアは 1 文字として）。"""
    if not text:
        return []
    old = win32.SelectObject(hdc, font)
    try:
        buffer = ctypes.create_unicode_buffer(text)
        units = len(buffer) - 1
        widths = (ctypes.c_int * units)()
        size = win32.SIZE()
        win32.GetTextExtentExPointW(hdc, buffer, units, 0, None, widths, ctypes.byref(size))
    finally:
        win32.SelectObject(hdc, old)
    result = []
    unit = 0
    for c in text:
        unit += 2 if ord(c) > 0xFFFF else 1
        result.append(widths[unit - 1])
    return result


def _text_width(hdc, font, text: str) -> int:
    extents = _extents(hdc, font, text)
    return extents[-1] if extents else 0


def _text_height(hdc, font) -> int:
    old = win32.SelectObject(hdc, font)
    try:
        metrics = win32.TEXTMETRICW()
        win32.GetTextMetricsW(hdc, ctypes.byref(metrics))
        return metrics.tmHeight
    finally:
        win32.SelectObject(hdc, old)


def _natural_width(hdc, font, text: str) -> int:
    """折り返さないときの、いちばん長い行の幅。"""
    return max((_text_width(hdc, font, para) for para in text.split("\n")), default=0)


def _wrap(hdc, font, text: str, width: int) -> list[str]:
    lines = []
    for para in text.split("\n"):
        extents = _extents(hdc, font, para)
        for start, end in linebreak.break_lines(para, extents, width):
            lines.append(para[start:end])
    return lines


def _ellipsize(hdc, font, line: str, width: int) -> str:
    """最後の行を「…」で終わらせる（入りきらない分を削る）。"""
    ellipsis = _text_width(hdc, font, "…")
    extents = _extents(hdc, font, line)
    keep = len(line)
    while keep > 0 and extents[keep - 1] + ellipsis > width:
        keep -= 1
    return line[:keep].rstrip() + "…"
