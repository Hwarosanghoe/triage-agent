"""후보마다 '같은 묶음인가'를 하나씩 판단합니다. (새 건, 후보 1건) 쌍마다 AI 호출 하나.

허용 목록이 아닌 같은 가명 흔적을 공유하는 캠페인 후보는 규칙으로 바로 묶습니다 (AI 안 부름).
"""
from __future__ import annotations

from ..rules import CONFIDENCE_MIN
from . import batch_of


def judge_same_cluster(state: dict, config) -> dict:
    batch = batch_of(config)
    new = batch.tickets[state["ticket_id"]]
    if state["rule_candidates"]:
        # 공유 흔적이 가장 많은 후보에 규칙으로 합류
        best = max(state["rule_candidates"], key=lambda c: len(c["rule_keys"]))
        return {"decision": {"by": "rule", "target": best, "evidence_markers": best["rule_keys"], "confidence": 1.0},
                "judge_log": [{"candidate": best["id"], "by": "rule", "same": True, "rule_keys": best["rule_keys"]}]}
    log = []
    for candidate in state["candidates"]:
        rep = batch.tickets[candidate["rep"]]
        out = batch.judge.same_cluster(new, rep, state["cluster_type"])
        log.append({"candidate": candidate["id"], "by": batch.judge.name, **out})
        if out["same"] and out["confidence"] >= CONFIDENCE_MIN:
            return {"decision": {"by": batch.judge.name, "target": candidate, **out}, "judge_log": log}
        if out["same"]:
            return {"decision": {"by": batch.judge.name, "target": candidate, "low_confidence": True, **out}, "judge_log": log}
    return {"decision": None, "judge_log": log}
