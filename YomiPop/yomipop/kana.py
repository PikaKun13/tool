"""文字種の判定・ひらがな→カタカナ・IME に渡す単位への分割。

IME や画面に依存しない純粋な関数なので単体テストできる。
"""

from __future__ import annotations

# IME（IFELanguage.GetPhonetic）に一度に渡す最大文字数。実測では 100 字は通り、125 字だと何も返らなかった。
MAX_CHUNK = 80

_SENTENCE_END = "。｡．！？!?…"
_TRAILER = _SENTENCE_END + "」』）)】〕〉》”’\"'"
_SOFT_BREAK = "、，,・ 　\t"
_NEWLINE = "\r\n"


# ----------------------------------------------------------------------
# 文字種
# ----------------------------------------------------------------------

def is_kanji(c: str) -> bool:
    """漢字（と 々 〆 ヶ のような、読みを IME に聞く必要がある文字）。第 2・第 3 面の CJK 拡張も含める。"""
    o = ord(c)
    return (0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF or 0xF900 <= o <= 0xFAFF
            or 0x20000 <= o <= 0x3FFFF or c in "々〆〇ヶヵ")


def is_kana(c: str) -> bool:
    o = ord(c)
    return 0x3041 <= o <= 0x309F or 0x30A0 <= o <= 0x30FF or 0x31F0 <= o <= 0x31FF or 0xFF66 <= o <= 0xFF9F


def has_kanji(text: str) -> bool:
    return any(is_kanji(c) for c in text)


def has_japanese(text: str) -> bool:
    return any(is_kanji(c) or is_kana(c) for c in text)


# ----------------------------------------------------------------------
# 変換
# ----------------------------------------------------------------------

def to_katakana(text: str) -> str:
    """ひらがなをカタカナにする（ぁ〜ゖ、ゝゞ）。ほかの文字はそのまま。"""
    return "".join(chr(ord(c) + 0x60) if ("ぁ" <= c <= "ゖ" or c in "ゝゞ") else c for c in text)


def restore_width(reading: str, original: str) -> str:
    """IME は英数字・記号・空白を全角にして返す（iPhone 15 → ｉＰｈｏｎｅ　１５）。

    原文に半角で書かれていた文字だけ半角に戻す（原文に全角の「？」があれば、それは全角のまま）。
    """
    out = []
    for c in reading:
        if "！" <= c <= "～":
            half = chr(ord(c) - 0xFEE0)
        elif c == "　":
            half = " "
        else:
            half = c
        out.append(half if half != c and c not in original and half in original else c)
    return "".join(out)


def truncate(text: str, limit: int) -> tuple[str, bool]:
    """先頭から最大 limit 文字と、切ったかどうか。"""
    if len(text) <= limit:
        return text, False
    return text[:limit], True


# ----------------------------------------------------------------------
# 分割
# ----------------------------------------------------------------------

def split(text: str, limit: int = MAX_CHUNK) -> list[str]:
    """IME に渡す単位に分ける。

    改行（の連続）はそれだけで 1 片、文は 。！？ などの後（続く 」 や ） も含める）で切る。
    limit 字を超える文は 、 や空白で、それもなければ limit 字ちょうどで切る。全部つなぐと元の文字列に戻る。
    """
    result: list[str] = []
    i, n = 0, len(text)
    while i < n:
        if text[i] in _NEWLINE:
            j = i
            while j < n and text[j] in _NEWLINE:
                j += 1
            result.append(text[i:j])
            i = j
            continue

        end = i
        while end < n and text[end] not in _NEWLINE:
            if text[end] in _SENTENCE_END:
                end += 1
                while end < n and text[end] in _TRAILER:
                    end += 1
                break
            end += 1
        _add_limited(result, text[i:end], limit)
        i = end
    return result


def _add_limited(result: list[str], sentence: str, limit: int) -> None:
    start = 0
    while len(sentence) - start > limit:
        cut = -1
        for k in range(start + limit, start + limit // 2, -1):
            if sentence[k - 1] in _SOFT_BREAK:
                cut = k
                break
        if cut < 0:
            cut = start + limit
        result.append(sentence[start:cut])
        start = cut
    if start < len(sentence):
        result.append(sentence[start:])
