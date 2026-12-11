"""후보마다 '같은 묶음인가'를 하나씩 판단합니다. (새 건, 후보 1건) 쌍마다 AI 호출 하나.

허용 목록이 아닌 같은 가명 흔적을 공유하는 캠페인 후보는 규칙으로 바로 묶습니다 (AI 안 부름).
"""
from __future__ import annotations

from ..rules import CONFIDENCE_MIN
from . import batch_of


def _members(batch, candidate: dict) -> list[str]:
    return batch.clusters[candidate["id"]].members if candidate["kind"] == "cluster" else [candidate["id"]]


def _codes(batch, ids: list[str]) -> set[str]:
    return {m.value for i in ids for m in batch.tickets[i].kinds("error_code")}


def _merge_targets(batch, new, state, chosen: dict, log: list) -> list[str]:
    """장애만: 이미 합류할 곳을 찾은 뒤에도 남은 후보 중 '묶음'은 마저 판단해, 같다고 나오면 합칠 대상으로 남깁니다.
    같은 장애가 두 묶음으로 쪼개진 것을 새 건이 이어 주는 경우입니다. 후보는 원래 상위 3건 안이라 호출 상한은 그대로입니다.
    묶음 두 개를 합치는 것은 한 건을 넣는 것보다 큰 결정이라, 가장 비슷한 멤버가 아니라 그 묶음의 첫 건(anchor)과 비교합니다
    (가장 비슷한 멤버끼리 이으면 원인이 다른 묶음이 사슬처럼 이어지는 문제가 개발용에서 보였음, DECISION_LOG 12/11)."""
    merge = []
    mine = _codes(batch, [new.ticket_id] + _members(batch, chosen))
    rest = state["candidates"][state["candidates"].index(chosen) + 1:]
    for candidate in rest:
        if candidate["kind"] != "cluster" or candidate["id"] == chosen["id"]:
            continue
        theirs = _codes(batch, batch.clusters[candidate["id"]].members)
        if mine and theirs and not (mine & theirs):
            continue                      # 서로 다른 오류 코드를 말하는 묶음은 합치지 않음 (규칙, AI 안 부름)
        out = batch.judge.same_cluster(new, batch.tickets[candidate.get("anchor", candidate["rep"])], "incident")
        log.append({"candidate": candidate["id"], "by": batch.judge.name, "purpose": "merge", **out})
        if out["same"] and out["confidence"] >= CONFIDENCE_MIN:
            merge.append(candidate["id"])
    return merge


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
            decision = {"by": batch.judge.name, "target": candidate, **out}
            if state["cluster_type"] == "incident":
                decision["merge"] = _merge_targets(batch, new, state, candidate, log)
            return {"decision": decision, "judge_log": log}
        if out["same"]:
            return {"decision": {"by": batch.judge.name, "target": candidate, "low_confidence": True, **out}, "judge_log": log}
    return {"decision": None, "judge_log": log}
