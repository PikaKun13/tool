"""Google 翻訳の応答を読む。

- 無料の窓口（translate_a/single?client=gtx&dt=t）：[[["訳文1","原文1",…],["訳文2","原文2",…]], null, "ja", …]。
  訳文は文ごとに分かれて来るので、つなげて返す。
- 公式の Cloud Translation API（v2）：{"data": {"translations": [{"translatedText": "…", …}]}}。
  失敗すると {"error": {"code": 400, "message": "…"}}。
"""

from __future__ import annotations

import json


def _load(body: str):
    try:
        return json.loads(body)
    except ValueError as ex:
        raise ValueError("応答が JSON ではありません") from ex


def parse(body: str) -> str:
    """無料の窓口の訳文。形が想定と違えば ValueError。"""
    root = _load(body)
    if not isinstance(root, list) or not root or not isinstance(root[0], list):
        raise ValueError("想定外の応答です")
    parts = []
    for segment in root[0]:
        if isinstance(segment, list) and segment and isinstance(segment[0], str):
            parts.append(segment[0])
    result = "".join(parts)
    if not result:
        raise ValueError("訳文が空です")
    return result


def parse_v2(body: str) -> str:
    """公式 API（v2、format=text）の訳文。形が想定と違えば ValueError。"""
    root = _load(body)
    try:
        result = root["data"]["translations"][0]["translatedText"]
    except (KeyError, IndexError, TypeError) as ex:
        raise ValueError("想定外の応答です") from ex
    if not isinstance(result, str) or not result:
        raise ValueError("訳文が空です")
    return result


def error_message_v2(body: str) -> str | None:
    """公式 API の失敗の応答に入っている説明（英語）。読めなければ None。"""
    try:
        message = json.loads(body)["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return None
    return message if isinstance(message, str) else None
