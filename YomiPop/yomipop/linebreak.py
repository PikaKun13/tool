"""折り返し位置の計算（純粋な関数。文字幅は呼び出し側が GDI で測って渡す）。

日本語は文字の間ならどこでも折り返せるが、次の決まりだけは守る：
- 。や 」、ー、小さい ッ などは行頭に来ないようにする（行頭禁則）。( や 「 は行末に来ないようにする（行末禁則）
- 英単語の途中では折り返さない（1 行に入らないほど長い単語だけは途中で切る）
- 折り返した直後の空白は次の行の頭に出さない
"""

from __future__ import annotations

from typing import Sequence

NO_START = set("、。，．・：；？！゛゜ヽヾゝゞ々ー～）］｝」』】〕〉》〙〗’”,.:;?!)]}>…‥"
               "ぁぃぅぇぉっゃゅょゎゕゖァィゥェォッャュョヮヵヶㇰㇱㇲㇳㇴㇵㇶㇷㇸㇹㇺㇻㇼㇽㇾㇿ")
NO_END = set("（［｛「『【〔〈《〘〖‘“([{<")

# 禁則のために前の行から送り出す文字数の上限（これ以上は諦めてはみ出させない：行が極端に短くなるのを防ぐ）
_MAX_PUSH = 2


def is_word_char(c: str) -> bool:
    """英単語・数字の一部（この間では折り返さない）。CJK の文字は含めない。"""
    if c.isascii():
        return c.isalnum() or c in "_-'"
    return c.isalpha() and ord(c) < 0x2E80


def break_lines(text: str, extents: Sequence[int], width: int) -> list[tuple[int, int]]:
    """1 段落（改行を含まない）を幅 width に収まる行に分ける。

    extents[i] は text[:i + 1] の幅（GetTextExtentExPoint の累積幅）。戻り値は各行の (開始, 終了) の位置で、
    行末の空白は含めず、行頭の空白は飛ばす。空の段落は空の 1 行。
    """
    n = len(text)
    if n == 0:
        return [(0, 0)]
    lines: list[tuple[int, int]] = []
    start = 0
    while start < n:
        base = extents[start - 1] if start > 0 else 0
        end = start
        while end < n and extents[end] - base <= width:
            end += 1
        if end == start:
            end = start + 1      # 1 文字も入らない幅でも、最低 1 文字は置く
        if end >= n:
            lines.append((start, _trim_end(text, start, n)))
            break

        brk = end
        if text[brk] == " ":
            pass                                        # 空白で折り返す（空白は次の行の頭で捨てる）
        elif is_word_char(text[brk - 1]) and is_word_char(text[brk]):
            k = brk - 1
            while k > start and is_word_char(text[k - 1]):
                k -= 1
            if k > start:
                brk = k                                 # 単語ごと次の行へ
        else:
            pushed = 0
            while pushed < _MAX_PUSH and brk - 1 > start and (text[brk] in NO_START or text[brk - 1] in NO_END):
                brk -= 1
                pushed += 1
            if text[brk] in NO_START or text[brk - 1] in NO_END:
                brk = end                               # 送り出しきれない：禁則を諦めて元の位置で切る

        lines.append((start, _trim_end(text, start, brk)))
        start = brk
        while start < n and text[start] == " ":
            start += 1
    return lines


def _trim_end(text: str, start: int, end: int) -> int:
    while end > start and text[end - 1] == " ":
        end -= 1
    return end
