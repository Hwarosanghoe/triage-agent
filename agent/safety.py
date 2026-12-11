"""AI로 보내도 되는 텍스트인지 확인합니다.

Gemini 무료 등급은 보낸 내용이 Google 제품 개선에 쓰이므로, 마스킹을 거친 텍스트만 보냅니다.
- 마스킹 함수(agent/markers.py)만 MaskedText를 만듭니다. llm.py는 MaskedText만 받습니다.
- 그래도 마스킹 규칙이 놓친 값이 있을 수 있어, 보내기 직전에 원문처럼 보이는 값을 한 번 더 찾습니다.
"""
from __future__ import annotations

import re


class MaskedText(str):
    """마스킹을 거친 텍스트 표시. 일반 문자열과 구별하려고 씁니다."""
    __slots__ = ()


class UnmaskedInputError(ValueError):
    """마스킹되지 않은 텍스트를 AI로 보내려 할 때 납니다."""


# 마스킹 뒤에 남아 있으면 안 되는 모양 (허용 목록 값은 예외로 넘겨받음)
_LEAK_PATTERNS = {
    "이메일": re.compile(r"[\w.+-]+@[A-Za-z\d-]+(?:\.[A-Za-z\d-]+)+"),
    "전화번호": re.compile(r"(?<![\w-])\+?\d[\d\s().-]{7,}\d(?![\w-])"),
    "링크": re.compile(r"\b(?:https?://|www\.)\S+|\b[a-z0-9-]+\.(?:com|net|org|io|kr|ly|me|xyz|top|link|co)/\S*", re.I),
    "토큰": re.compile(r"\b(?:sk-[A-Za-z\d_-]{10,}|gh[pousr]_[A-Za-z\d_]{10,}|AIza[\w-]{20,}|eyJ[\w-]+\.[\w-]+\.[\w-]+)\b"),
}


def find_leaks(text: str, allowed: frozenset[str] = frozenset()) -> list[str]:
    """원문 개인정보처럼 보이는 값의 종류를 돌려줍니다. 허용 목록 값은 제외합니다."""
    found = []
    for name, pattern in _LEAK_PATTERNS.items():
        for match in pattern.finditer(text):
            value = match.group(0)
            if name == "전화번호" and len(re.sub(r"\D", "", value)) < 9:
                continue
            if any(a.lower() in value.lower() for a in allowed):
                continue
            found.append(name)
            break
    return found


def assert_masked(text: object, allowed: frozenset[str] = frozenset()) -> MaskedText:
    if not isinstance(text, MaskedText):
        raise UnmaskedInputError("마스킹을 거치지 않은 텍스트는 AI로 보낼 수 없습니다 (MaskedText 아님)")
    leaks = find_leaks(text, allowed)
    if leaks:
        raise UnmaskedInputError("마스킹 뒤에도 원문처럼 보이는 값이 있습니다: " + ", ".join(leaks))
    return text
