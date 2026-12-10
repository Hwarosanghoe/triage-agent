"""같은 묶음 판단의 근거 검증 (규칙). 통과하면 묶음에 합류시킵니다.

- 근거 흔적·문장이 **마스킹된 본문**에 실제로 있는지
- 캠페인이 허용 목록 흔적(공식 이벤트 코드·공식 연락처)만으로 묶이지 않았는지
- 확신도가 낮지 않은지
실패하면 묶지 않고 검토 큐로 보냅니다.
"""
from __future__ import annotations

import re

from . import batch_of


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def check_evidence(decision: dict, texts: list[str], allowlisted: set[str]) -> str | None:
    """실패 이유를 돌려줍니다. 통과하면 None."""
    if decision.get("low_confidence"):
        return f"같은 묶음 판단 확신도 낮음 ({decision.get('confidence', 0):.2f})"
    if decision["by"] == "rule":
        return None
    joined = _squash(" ".join(texts))
    markers = [m for m in decision.get("evidence_markers", []) if m.strip()]
    quote = _squash(decision.get("evidence_quote", "").strip().strip('"'))
    missing = [m for m in markers if _squash(m) not in joined]
    if missing:
        return "근거 흔적이 본문에 없음: " + ", ".join(missing)
    if quote and quote not in joined:
        return "근거 문장이 본문에 없음"
    if not quote and not markers:
        return "근거가 비어 있음"
    if markers and all(_squash(m) in allowlisted for m in markers) and not quote:
        return "허용 목록 흔적만으로 묶음"
    return None


def verify(state: dict, config) -> dict:
    batch = batch_of(config)
    new = batch.tickets[state["ticket_id"]]
    decision = state.get("decision")
    if decision is None:
        batch.open_singles[new.ticket_id] = state["category"]
        return {"verified": True, "cluster_id": None}
    target = decision["target"]
    rep = batch.tickets[target["rep"]]
    allowlisted = {_squash(m.value) for t in (new, rep) for m in t.markers if m.kind in ("official", "event_code")}
    failure = check_evidence(decision, [new.text, rep.text], allowlisted)
    if state["cluster_type"] == "abuse_campaign" and decision["by"] != "rule" and not failure:
        # 캠페인은 허용 목록이 아닌 흔적 근거가 하나는 있어야 함 (문장만 비슷한 글은 다른 조직일 수 있음)
        evidence = [m for m in decision.get("evidence_markers", []) if _squash(m) not in allowlisted]
        if not any("#" in m for m in evidence):
            failure = "캠페인 근거에 공유 흔적(가명)이 없음"
    if failure:
        return {"verified": False, "cluster_id": None, "route": "review_queue", "reasons": state["reasons"] + ["근거 검증 실패: " + failure]}
    evidence = {"ticket": new.ticket_id, "by": decision["by"], "with": target["id"],
                "markers": decision.get("evidence_markers", []), "quote": decision.get("evidence_quote", ""),
                "reason": decision.get("reason", "")}
    if target["kind"] == "cluster":
        cluster = batch.clusters[target["id"]]
        batch.join(cluster, new.ticket_id)
    else:
        cluster = batch.new_cluster(state["cluster_type"], [target["id"], new.ticket_id])
    cluster.evidence.append(evidence)
    for other_id in decision.get("merge", []):
        other = batch.clusters.get(other_id)
        if other is not None and other.type == cluster.type and other.id != cluster.id:
            batch.merge(cluster, other)
            cluster.evidence.append({"ticket": new.ticket_id, "by": decision["by"], "with": other_id,
                                     "markers": [], "quote": "", "reason": f"{other_id} 묶음과 같은 장애로 판단되어 합침"})
    return {"verified": True, "cluster_id": cluster.id}
