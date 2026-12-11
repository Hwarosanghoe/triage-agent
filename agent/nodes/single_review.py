"""결제·계정: 묶음에 넣지 않고 한 건씩 사람이 봅니다. 장애 묶음과의 연결은 배치 끝(link_related)에서."""
from __future__ import annotations


def single_review(state: dict, config) -> dict:
    return {"queue": "Billing and Payments", "priority": "medium", "action": "개별 검토 (환불·보상은 사람이 한 건씩 승인)",
            "approval": ["결제·계정 건"]}
