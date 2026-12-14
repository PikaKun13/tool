"""スタートアップ登録：HKCU の Run キーに「pythonw.exe YomiPop.pyw --background」を書く（値を消せば解除）。

Windows の「設定 → アプリ → スタートアップ」にも YomiPop として出て、そこからでもオン / オフできる。
"""

from __future__ import annotations

import os
import sys
import winreg

from .settings import APP_DIR

BACKGROUND_ARG = "--background"
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_VALUE = "YomiPop"


def _pythonw() -> str:
    """コンソールを開かない pythonw.exe（python.exe から起動されていても、同じフォルダーの pythonw.exe を使う）。"""
    exe = sys.executable
    folder, name = os.path.split(exe)
    if name.lower() == "python.exe":
        candidate = os.path.join(folder, "pythonw.exe")
        if os.path.exists(candidate):
            return candidate
    return exe


def command() -> str:
    script = os.path.join(APP_DIR, "YomiPop.pyw")
    return f'"{_pythonw()}" "{script}" {BACKGROUND_ARG}'


def is_enabled() -> bool:
    """登録されていて、しかも今動いているこの YomiPop を指している。"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, _VALUE)
    except OSError:
        return False
    return isinstance(value, str) and os.path.join(APP_DIR, "YomiPop.pyw").lower() in value.lower()


def set_enabled(enabled: bool) -> None:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, _VALUE, 0, winreg.REG_SZ, command())
        else:
            try:
                winreg.DeleteValue(key, _VALUE)
            except FileNotFoundError:
                pass
