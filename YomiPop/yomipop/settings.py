"""設定（YomiPop.ini）とログ。

YomiPop.pyw と同じフォルダーに置く。そこに書き込めないときは %LOCALAPPDATA%\\YomiPop に置く。
ini を保存すると、次の Ctrl + 右クリックから反映される。
"""

from __future__ import annotations

import datetime
import os
import threading

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULT_TARGET = "zh-CN"
DEFAULT_CTRL_INSERT_APPS = "Code.exe"

_log_lock = threading.Lock()


def _can_write(directory: str) -> bool:
    probe = os.path.join(directory, ".yomipop-write-test")
    try:
        with open(probe, "w", encoding="utf-8"):
            pass
        os.remove(probe)
        return True
    except OSError:
        return False


def _pick_data_directory() -> str:
    if _can_write(APP_DIR):
        return APP_DIR
    local = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "YomiPop")
    os.makedirs(local, exist_ok=True)
    return local


DATA_DIR = _pick_data_directory()
INI_PATH = os.path.join(DATA_DIR, "YomiPop.ini")
LOG_PATH = os.path.join(DATA_DIR, "YomiPop.log")


def _parse_apps(text: str) -> frozenset[str]:
    names = text.replace(";", ",").replace(" ", ",").split(",")
    return frozenset((n if n.lower().endswith(".exe") else n + ".exe").lower() for n in names if n.strip())


class Settings:
    def __init__(self) -> None:
        self.translate_to = DEFAULT_TARGET
        # Ctrl+C ではなく Ctrl+Insert でコピーするアプリの exe 名（小文字）
        self.ctrl_insert_apps = _parse_apps(DEFAULT_CTRL_INSERT_APPS)
        # 公式の Cloud Translation API のキー。空なら無料の窓口を使う
        self.google_api_key = ""
        self._stamp: float | None = None

    @classmethod
    def load(cls) -> "Settings":
        settings = cls()
        try:
            if not os.path.exists(INI_PATH):
                return settings
            settings._stamp = os.path.getmtime(INI_PATH)
            values = {}
            with open(INI_PATH, encoding="utf-8-sig") as f:
                for raw in f:
                    line = raw.strip()
                    if line.startswith(";") or "=" not in line:
                        continue
                    key, value = line.split("=", 1)
                    values[key.strip().lower()] = value.strip()
            if values.get("translateto"):
                settings.translate_to = values["translateto"]
            if "ctrlinsertapps" in values:
                settings.ctrl_insert_apps = _parse_apps(values["ctrlinsertapps"])
            settings.google_api_key = values.get("googleapikey", "")
        except (OSError, UnicodeDecodeError) as ex:
            log(f"設定の読み込みに失敗: {ex}")
        return settings

    def reload_if_changed(self) -> "Settings":
        """ini が書き換えられていたら読み直したものを、そうでなければ自分を返す。"""
        try:
            if os.path.exists(INI_PATH) and os.path.getmtime(INI_PATH) != self._stamp:
                return Settings.load()
        except OSError:
            pass
        return self


def write_defaults_if_missing() -> None:
    """初回起動時に、説明つきの ini を置いておく（どこを書き換えればいいか分かるように）。"""
    if os.path.exists(INI_PATH):
        return
    try:
        with open(INI_PATH, "w", encoding="utf-8", newline="\r\n") as f:
            f.write(
                "; YomiPop の設定。保存すると、次の Ctrl + 右クリックから反映されます。\n"
                "\n"
                "; 翻訳先の言語（Google 翻訳の言語コード）。zh-CN = 簡体字中国語、zh-TW = 繁体字中国語、en = 英語、ko = 韓国語\n"
                f"TranslateTo={DEFAULT_TARGET}\n"
                "\n"
                "; Google Cloud Translation API のキー。書くと公式の API で翻訳します（毎月 50 万字まで無料。Google Cloud の\n"
                "; プロジェクトで Cloud Translation API を有効にし、課金を設定してキーを作る）。\n"
                "; 空のままなら、Google 翻訳の無料の窓口を使います（API キー不要。ただし Google に断られることがあります）。\n"
                "GoogleApiKey=\n"
                "\n"
                "; 選択範囲を Ctrl+C ではなく Ctrl+Insert でコピーするアプリ（exe 名をカンマ区切り）。\n"
                "; VS Code は、ターミナルで何も選択していないときの Ctrl+C が実行中のコマンドを止めてしまうため。\n"
                "; コマンドプロンプトや Windows ターミナルなどのコンソールは、ここに書かなくても Ctrl+Insert を使います。\n"
                f"CtrlInsertApps={DEFAULT_CTRL_INSERT_APPS}\n")
    except OSError:
        pass


def log(message: str) -> None:
    """ログ。1 MB を超えたら作り直す。選択した文字そのものは書かない。"""
    with _log_lock:
        try:
            if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 1024 * 1024:
                os.remove(LOG_PATH)
            stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with open(LOG_PATH, "a", encoding="utf-8", newline="\r\n") as f:
                f.write(f"{stamp} {message}\n")
        except OSError:
            pass
