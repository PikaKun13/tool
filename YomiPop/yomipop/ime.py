"""Windows の日本語 IME（Microsoft IME）の IFELanguage で読みを取る。オフラインで、辞書ファイルも要らない。

COM オブジェクトは作ったスレッドからしか使えないので、専用のスレッドを 1 本立てて、読みの問い合わせはそこへ送る。
初回の呼び出しだけ 80ms ほどかかるので、スレッドを立てたときに一度呼んでおく（2 回目からは 1 文数 ms）。
"""

from __future__ import annotations

import ctypes
import queue
import threading
from concurrent.futures import Future

from . import kana, win32
from .settings import log

_IID_IFELANGUAGE = "{019F7152-E6DB-11d0-83C3-00C04FDDB82E}"

# IFELanguage の vtable：IUnknown（0〜2）、Open、Close、GetJMorphResult、GetConversionModeCaps、GetPhonetic、GetConversion
_RELEASE, _OPEN, _CLOSE, _GET_PHONETIC = 2, 3, 4, 7

# IME のプロセスが入れ替わった（更新・再起動）などで COM の接続が切れたときの HRESULT：開き直して 1 回だけやり直す
_DISCONNECTED = {-2147417848, -2147023174, -2147220995, -2147418094}   # RPC_E_DISCONNECTED など

_Proto0 = ctypes.WINFUNCTYPE(win32.HRESULT, ctypes.c_void_p)
_ProtoRelease = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)
_ProtoPhonetic = ctypes.WINFUNCTYPE(win32.HRESULT, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long, ctypes.c_long,
                                    ctypes.POINTER(ctypes.c_void_p))


class _IFELanguage:
    """IFELanguage を vtable から直接呼ぶ薄い包み。"""

    def __init__(self, pointer: ctypes.c_void_p):
        self._p = pointer
        vtable = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        self._release = _ProtoRelease(vtable[_RELEASE])
        self._open = _Proto0(vtable[_OPEN])
        self._close = _Proto0(vtable[_CLOSE])
        self._phonetic = _ProtoPhonetic(vtable[_GET_PHONETIC])

    def open(self) -> int:
        return self._open(self._p)

    def close(self) -> None:
        self._close(self._p)

    def release(self) -> None:
        self._release(self._p)

    def phonetic(self, text: str) -> tuple[int, str | None]:
        source = win32.SysAllocString(text)
        result = ctypes.c_void_p()
        try:
            hr = self._phonetic(self._p, source, 1, -1, ctypes.byref(result))
        finally:
            win32.SysFreeString(source)
        if not result.value:
            return hr, None
        try:
            return hr, ctypes.wstring_at(result.value, win32.SysStringLen(result.value))
        finally:
            win32.SysFreeString(result.value)


class ImeReader:
    """読みの問い合わせを受けるスレッド。read() はどのスレッドから呼んでもよい（答えが出るまで待つ）。"""

    def __init__(self) -> None:
        self._requests: queue.Queue = queue.Queue()
        self._ready = threading.Event()
        self._ime: _IFELanguage | None = None
        self.error: str | None = None
        self._thread = threading.Thread(target=self._run, name="YomiPop.Ime", daemon=True)
        self._thread.start()

    @property
    def available(self) -> bool:
        self._ready.wait(5)
        return self._ime is not None

    def read(self, text: str, timeout: float = 10) -> str | None:
        """text の読み（カタカナ）。IME が使えなければ None。"""
        if not self.available:
            return None
        future: Future = Future()
        self._requests.put((text, future))
        return future.result(timeout)

    def close(self) -> None:
        self._requests.put(None)

    # ------------------------------------------------------------------
    # IME のスレッド
    # ------------------------------------------------------------------

    def _run(self) -> None:
        win32.CoInitializeEx(None, win32.COINIT_APARTMENTTHREADED)
        try:
            self._open()
            self._ready.set()
            while True:
                item = self._requests.get()
                if item is None:
                    break
                text, future = item
                try:
                    future.set_result(self._read(text))
                except Exception as ex:       # noqa: BLE001  呼び出し側に例外として渡す
                    future.set_exception(ex)
        finally:
            self._ready.set()
            self._dispose()
            win32.CoUninitialize()

    def _open(self) -> None:
        clsid = win32.GUID()
        hr = win32.CLSIDFromProgID("MSIME.Japan", ctypes.byref(clsid))
        if hr < 0:
            self.error = "MSIME.Japan が登録されていません（日本語 IME が入っていない）"
            return
        iid = win32.GUID.parse(_IID_IFELANGUAGE)
        pointer = ctypes.c_void_p()
        hr = win32.CoCreateInstance(ctypes.byref(clsid), None, win32.CLSCTX_SERVER, ctypes.byref(iid),
                                    ctypes.byref(pointer))
        if hr < 0 or not pointer.value:
            self.error = f"IME を作れませんでした（0x{hr & 0xFFFFFFFF:08X}）"
            return
        ime = _IFELanguage(pointer)
        hr = ime.open()
        if hr < 0:
            ime.release()
            self.error = f"IFELanguage.Open に失敗しました（0x{hr & 0xFFFFFFFF:08X}）"
            return
        self._ime = ime
        self.error = None
        self._phonetic("日本語")       # 初回の遅さをここで済ませておく

    def _dispose(self) -> None:
        if self._ime is None:
            return
        try:
            self._ime.close()
            self._ime.release()
        except OSError:
            pass
        self._ime = None

    def _read(self, text: str) -> str:
        """文ごとに IME に聞く（長すぎると IME は何も返さない）。漢字を含まない部分は IME に聞かずにそのままカタカナにする。

        読めなかった部分は原文のまま残す。
        """
        out = []
        for piece in kana.split(text):
            if not kana.has_kanji(piece):
                out.append(piece)
                continue
            reading = self._phonetic(piece)
            out.append(piece if reading is None else kana.restore_width(reading, piece))
        return kana.to_katakana("".join(out))

    def _phonetic(self, text: str) -> str | None:
        for _ in range(2):
            if self._ime is None:
                return None
            try:
                hr, result = self._ime.phonetic(text)
            except OSError as ex:          # COM 側で例外が起きた（アクセス違反など）
                hr, result = -1, None
                log(f"IME の呼び出しに失敗: {ex}")
            if hr >= 0 and result:
                return result
            if hr not in _DISCONNECTED:
                return None
            log(f"IME の接続が切れました（0x{hr & 0xFFFFFFFF:08X}）。開き直します")
            self._dispose()
            self._open()
        return None
