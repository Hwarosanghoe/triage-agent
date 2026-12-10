"""security_rule + billing_rule + classify. 키워드 규칙은 AI 분류와 별도로 돌고 둘 다 기록합니다."""
from __future__ import annotations

from ..rules import billing_rule, security_rule
from . import batch_of


def classify(state: dict, config) -> dict:
    batch = batch_of(config)
    prepared = batch.tickets[state["ticket_id"]]
    out = batch.judge.classify(prepared)
    return {
        "category": out["category"], "policy_clause": out["policy_clause"], "confidence": out["confidence"],
        "classify_reason": out["reason"],
        "security_rule": security_rule(prepared.text), "billing_rule": billing_rule(prepared.text),
    }
