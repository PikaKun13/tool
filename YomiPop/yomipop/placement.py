"""ポップアップの位置（物理ピクセル）。

ふだんはマウスの右下、はみ出す向きだけ左 / 上に反転し、最後に作業領域の中に収める。
"""

from __future__ import annotations


def decide(anchor_x: int, anchor_y: int, width: int, height: int,
           work_right: int, work_bottom: int, offset: int) -> tuple[bool, bool]:
    """この大きさを右下に置くと作業領域からはみ出すか（flip_x, flip_y）。

    開くときに一度だけ決め、あとで大きさが変わっても（訳が出たときなど）向きは保つ。
    """
    return anchor_x + offset + width > work_right, anchor_y + offset + height > work_bottom


def compute(anchor_x: int, anchor_y: int, width: int, height: int,
            work_left: int, work_top: int, work_right: int, work_bottom: int,
            offset: int, flip_x: bool, flip_y: bool) -> tuple[int, int]:
    x = anchor_x - offset - width if flip_x else anchor_x + offset
    y = anchor_y - offset - height if flip_y else anchor_y + offset
    x = max(work_left, min(x, work_right - width))
    y = max(work_top, min(y, work_bottom - height))
    return x, y
