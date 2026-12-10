"""정책 조항 확인과 개별 처리 경로 결정 (규칙). AI 출력으로 이 규칙을 끌 수 없습니다.

순서: 보안 → 결제 → 조항 확인 실패·HUMAN_REVIEW·확신도 낮음 → 묶음 후보 검색.
"""
from __future__ import annotations

from ..policy import check_clause
from ..rules import CONFIDENCE_MIN, single_route
from . import batch_of


def check_policy_clause(state: dict, config) -> dict:
    batch = batch_of(config)
    prepared = batch.tickets[state["ticket_id"]]
    route = single_route(prepared.text, state["category"], state["policy_clause"])
    clause = check_clause(state["category"], state["policy_clause"])
    reasons = list(route.reasons)
    if route.route:
        return {"route": route.route, "billing": route.billing, "clause_ok": clause.ok, "reasons": reasons}
    if not clause.ok:
        return {"route": "review_queue", "billing": False, "clause_ok": False, "reasons": reasons + ["조항 확인 실패: " + clause.reason]}
    if clause.verdict == "HUMAN_REVIEW":
        return {"route": "review_queue", "billing": False, "clause_ok": True, "reasons": reasons + ["정책상 사람 검토: " + clause.reason]}
    if state["confidence"] < CONFIDENCE_MIN:
        return {"route": "review_queue", "billing": False, "clause_ok": True,
                "reasons": reasons + [f"분류 확신도 낮음 ({state['confidence']:.2f})"]}
    return {"route": "cluster", "billing": False, "clause_ok": True, "reasons": reasons}
