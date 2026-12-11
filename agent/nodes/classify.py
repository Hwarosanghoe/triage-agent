"""security_rule + billing_rule + classify. 키워드 규칙은 AI 분류와 별도로 돌고 둘 다 기록합니다.

사전 안전 필터(Gate 0): 본문이 비었거나 인코딩이 깨졌으면 AI를 부르지 않고 P2.1(사람 검토)로 둡니다.
"""
from __future__ import annotations

from ..rules import billing_rule, encoding_broken, security_rule
from . import batch_of


def classify(state: dict, config) -> dict:
    batch = batch_of(config)
    prepared = batch.tickets[state["ticket_id"]]
    broken = encoding_broken(prepared.body)
    if broken:
        out = {"category": "request", "policy_clause": "P2.1", "confidence": 1.0, "spam_score": 0.5,
               "reason": f"사전 안전 필터: {broken} (AI 안 부름)"}
    else:
        out = batch.judge.classify(prepared)
    return {
        "category": out["category"], "policy_clause": out["policy_clause"], "confidence": out["confidence"],
        "spam_score": out.get("spam_score", 0.5), "classify_reason": out["reason"], "gate0": broken,
        "security_rule": security_rule(prepared.text), "billing_rule": billing_rule(prepared.text),
    }
