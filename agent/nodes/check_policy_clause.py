"""정책 조항 확인과 개별 처리 경로 결정 (규칙). AI 출력으로 이 규칙을 끌 수 없습니다.

순서: 보안 → 결제 → 조항 확인 실패·HUMAN_REVIEW·확신도 낮음 → 묶음 후보 검색.
"""
from __future__ import annotations

from pathlib import Path

from ..policy import POLICY_PATH, check_clause
from ..rules import CONFIDENCE_MIN, single_route
from . import batch_of


def check_policy_clause(state: dict, config) -> dict:
    batch = batch_of(config)
    prepared = batch.tickets[state["ticket_id"]]
    policy_path = getattr(batch.judge, "policy_path", POLICY_PATH)
    return decide_route(prepared.text, state["category"], state["policy_clause"], state["confidence"], policy_path)


def decide_route(text: str, category: str, policy_clause: str | None, confidence: float,
                 policy_path: Path = POLICY_PATH) -> dict:
    """분류 결과로 경로를 정합니다 (규칙). 정책 변경 재확인(scripts/eval/policy_recheck.py)도 이 함수를 씁니다."""
    route = single_route(text, category, policy_clause)
    clause = check_clause(category, policy_clause, policy_path)
    reasons = list(route.reasons)
    if route.route:
        return {"route": route.route, "billing": route.billing, "clause_ok": clause.ok, "reasons": reasons}
    if not clause.ok:
        return {"route": "review_queue", "billing": False, "clause_ok": False, "reasons": reasons + ["조항 확인 실패: " + clause.reason]}
    if clause.verdict == "HUMAN_REVIEW":
        return {"route": "review_queue", "billing": False, "clause_ok": True, "reasons": reasons + ["정책상 사람 검토: " + clause.reason]}
    if confidence < CONFIDENCE_MIN:
        return {"route": "review_queue", "billing": False, "clause_ok": True,
                "reasons": reasons + [f"분류 확신도 낮음 ({confidence:.2f})"]}
    return {"route": "cluster", "billing": False, "clause_ok": True, "reasons": reasons}
