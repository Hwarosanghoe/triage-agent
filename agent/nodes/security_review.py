"""보안(피싱·사칭): 묶지 않고, 공개 답변 초안도 만들지 않습니다. 결제 표시는 그대로 남깁니다."""
from __future__ import annotations


def security_review(state: dict, config) -> dict:
    return {"queue": "Security", "priority": "high", "action": "보안 담당 확인 (공개 답변 초안 없음)",
            "approval": ["보안 의심 건"]}
