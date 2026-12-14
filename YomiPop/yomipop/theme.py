"""Windows のライト / ダークとアクセントカラーに追従する配色。

背景は単色なので、半透明の色（ホバーの影など）はあらかじめ背景と混ぜた不透明な色にしておく。
"""

from __future__ import annotations

import winreg

Color = tuple[int, int, int]

_PERSONALIZE = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
_ACCENT = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Accent"

# 開発用のスクリーンショットでダーク / ライトを強制する。None = システムに追従。
force_dark: bool | None = None


def mix(base: Color, over: Color, alpha: float) -> Color:
    """base の上に over を不透明度 alpha（0〜1）で重ねた色。"""
    return tuple(round(b + (o - b) * alpha) for b, o in zip(base, over))  # type: ignore[return-value]


class Theme:
    def __init__(self, dark: bool, accent_text: Color | None):
        self.dark = dark
        if dark:
            self.background: Color = (0x2B, 0x2B, 0x2B)
            self.text: Color = (0xFF, 0xFF, 0xFF)
            self.secondary: Color = (0xB4, 0xB4, 0xB4)
            self.tertiary: Color = (0x8F, 0x8F, 0x8F)
            white = (0xFF, 0xFF, 0xFF)
            self.separator = mix(self.background, white, 0x24 / 255)
            self.hover = mix(self.background, white, 0x14 / 255)
            self.pressed = mix(self.background, white, 0x0C / 255)
            self.thumb = mix(self.background, white, 0x50 / 255)
            fallback = (0x60, 0xCD, 0xFF)
        else:
            self.background = (0xF9, 0xF9, 0xF9)
            self.text = (0x1A, 0x1A, 0x1A)
            self.secondary = (0x6A, 0x6A, 0x6A)
            self.tertiary = (0x8C, 0x8C, 0x8C)
            black = (0, 0, 0)
            self.separator = mix(self.background, black, 0x1A / 255)
            self.hover = mix(self.background, black, 0x0F / 255)
            self.pressed = mix(self.background, black, 0x08 / 255)
            self.thumb = mix(self.background, black, 0x40 / 255)
            fallback = (0x00, 0x5F, 0xB8)
        # ボタンの文字：ダークでは 1 段明るいアクセントカラー、ライトでは 1 段暗いもの（Win11 のリンク色と同じ選び方）
        self.accent_text: Color = accent_text or fallback


def current() -> Theme:
    dark = force_dark if force_dark is not None else not _read_bool(_PERSONALIZE, "AppsUseLightTheme", True)
    return Theme(dark, _accent_shade(1 if dark else 4))


def taskbar_is_light() -> bool:
    """タスクバーがライトかダークか（「アプリ」のライト / ダークとは別の設定）。"""
    return _read_bool(_PERSONALIZE, "SystemUsesLightTheme", False)


def _read_bool(path: str, name: str, fallback: bool) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            value, kind = winreg.QueryValueEx(key, name)
            if kind == winreg.REG_DWORD:
                return value != 0
    except OSError:
        pass
    return fallback


def _accent_shade(index: int) -> Color | None:
    """AccentPalette は 8 個の RGBA：明3 明2 明1 基本色 暗1 暗2 暗3（未使用）。"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _ACCENT) as key:
            palette, kind = winreg.QueryValueEx(key, "AccentPalette")
            if kind == winreg.REG_BINARY and len(palette) >= 32:
                return palette[index * 4], palette[index * 4 + 1], palette[index * 4 + 2]
    except OSError:
        pass
    return None
