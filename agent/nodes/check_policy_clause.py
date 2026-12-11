"""정책 조항 확인과 개별 처리 경로 결정 (규칙). AI 출력으로 이 규칙을 끌 수 없습니다.

순서: 보안 → 결제 → 조항 확인 실패·HUMAN_REVIEW·확신도 낮음 → 통계 검증(Gate 2) → 묶음 후보 검색.

통계 검증(agent/conformal.py, 박재현 님 Dual-Gate의 Gate 2): 스팸/정상 판정이 기준선으로 확정되지 않으면 검토 큐로.
- 같은 연락처·추천 코드·링크 가명을 다른 건이나 게시글 풀과 공유하는 스팸은 건너뜁니다. 흔적 공유가 AI 점수와
  독립된 강한 근거이고, 여기서 빼면 캠페인 묶기가 흩어지기 때문입니다(결과는 기록).
- 기준선이 없으면(새 정책 버전 등) 건너뛰고 기록만 남깁니다. 화면에 "통계 검증 없음"으로 보입니다.
"""
from __future__ import annotations

from pathlib import Path

from ..conformal import label_of
from ..policy import POLICY_PATH, check_clause
from ..rules import CONFIDENCE_MIN, single_route
from . import batch_of


def check_policy_clause(state: dict, config) -> dict:
    batch = batch_of(config)
    prepared = batch.tickets[state["ticket_id"]]
    policy_path = getattr(batch.judge, "policy_path", POLICY_PATH)
    rule_backed = state["category"] == "spam" and batch.shares_rule_keys(state["ticket_id"])
    return decide_route(prepared.text, state["category"], state["policy_clause"], state["confidence"], policy_path,
                        spam_score=state.get("spam_score"), verifier=batch.verifier, rule_backed=rule_backed)


def decide_route(text: str, category: str, policy_clause: str | None, confidence: float,
                 policy_path: Path = POLICY_PATH, *, spam_score: float | None = None, verifier=None,
                 rule_backed: bool = False) -> dict:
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
    conformal = gate2(category, spam_score, verifier, rule_backed)
    if conformal and conformal["status"] != "SKIPPED" and not conformal["confirmed"]:
        shown = "·".join(conformal["prediction_set"]) or "없음"
        return {"route": "review_queue", "billing": False, "clause_ok": True, "conformal": conformal,
                "reasons": reasons + [f"통계 검증 미확정: 예측 집합 {{{shown}}} (p 스팸 {conformal['p_values']['spam']}, "
                                      f"p 정상 {conformal['p_values']['legitimate']}, 스팸 점수 {conformal['spam_score']})"]}
    return {"route": "cluster", "billing": False, "clause_ok": True, "reasons": reasons, "conformal": conformal}


def gate2(category: str, spam_score: float | None, verifier, rule_backed: bool) -> dict | None:
    """통계 검증 결과. 대상이 아니면 None, 건너뛰면 status=SKIPPED와 이유."""
    if label_of(category) is None or spam_score is None:
        return None
    if rule_backed:
        result = verifier.check(category, spam_score) if verifier else {}
        return {**result, "status": "SKIPPED", "skip": "규칙 근거(흔적 공유)", "confirmed": True}
    if verifier is None:
        return {"status": "SKIPPED", "skip": "기준선 없음", "confirmed": True, "spam_score": spam_score}
    return verifier.check(category, spam_score)
