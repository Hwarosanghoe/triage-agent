"""검토 큐: 모든 건이 마지막에 들어오는 곳. 결과를 배치에 기록합니다 (마스킹된 값만)."""
from __future__ import annotations

from . import batch_of

KEEP = ("category", "policy_clause", "confidence", "spam_score", "gate0", "conformal", "classify_reason", "security_rule", "billing_rule", "route", "billing",
        "clause_ok", "reasons", "cluster_id", "queue", "priority", "action", "approval", "judge_log", "injection", "masked")


def review_queue(state: dict, config) -> dict:
    batch = batch_of(config)
    record = {k: state.get(k) for k in KEEP}
    if record["route"] == "review_queue":
        record.update(queue=record.get("queue") or "Review", priority=record.get("priority") or "medium",
                      action="사람 검토", approval=["근거 검증 실패·조항 확인 실패·확신도 낮음·통계 검증 미확정"])
    if record["injection"]:
        record["reasons"] = (record.get("reasons") or []) + ["본문에 지시문 있음 (데이터로만 취급)"]
    batch.results[state["ticket_id"]] = record
    return {}
