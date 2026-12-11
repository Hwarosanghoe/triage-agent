"""같은 종류의 기존 묶음과 아직 안 묶인 건에서 후보를 찾습니다 (규칙·검색).

- 캠페인: 허용 목록이 아닌 contact·referral_code·link 가명을 공유하면 '규칙 묶기' 후보 (AI 안 부름)
- 장애: 장애 묶기 시간 범위(INCIDENT_WINDOW_HOURS) 안의 후보만
- 나머지는 유사도(임베딩 또는 단어 겹침)와 오류 코드 일치로 점수를 매겨 상위 MAX_CANDIDATES건만 AI에 묻습니다.
- 기존 묶음과 비교할 때 AI에 보여 줄 대표 글은 묶음의 첫 건이 아니라 **새 글과 가장 비슷한 멤버**입니다
  (첫 건만 보면 같은 문장의 글이 묶음에 있어도 증상이 다르다고 판단하는 문제가 있었음, DECISION_LOG 12/11).
  두 묶음을 합칠지 볼 때는 더 엄격하게 묶음의 첫 건(anchor)과 비교합니다(judge_same_cluster._merge_targets).
"""
from __future__ import annotations

from datetime import timedelta

from ..batch import CLUSTER_OF, parse_time
from ..rules import INCIDENT_WINDOW_HOURS, MAX_CANDIDATES
from . import batch_of

MIN_SCORE = 0.05


def retrieve_candidates(state: dict, config) -> dict:
    batch = batch_of(config)
    new = batch.tickets[state["ticket_id"]]
    cluster_type = CLUSTER_OF[state["category"]]
    now = parse_time(new.created_at)
    window = timedelta(hours=INCIDENT_WINDOW_HOURS)
    my_keys = batch.rule_keys([new.ticket_id])
    my_codes = {m.value for m in new.kinds("error_code")}

    options = []  # (멤버 id 목록, 후보 표시)
    for cluster in batch.clusters.values():
        if cluster.type == cluster_type:
            options.append((cluster.members, {"kind": "cluster", "id": cluster.id}))
    for ticket_id, category in batch.open_singles.items():
        if category == state["category"] and ticket_id != new.ticket_id:
            options.append(([ticket_id], {"kind": "ticket", "id": ticket_id}))

    def member_score(member_id: str) -> float:
        other = batch.tickets[member_id]
        shares_code = bool(my_codes & {m.value for m in other.kinds("error_code")})
        return batch.similarity(new, other) + (0.5 if shares_code else 0)

    rule, scored = [], []
    for members, ref in options:
        if cluster_type == "incident":
            last = max(parse_time(batch.tickets[m].created_at) for m in members)
            first = min(parse_time(batch.tickets[m].created_at) for m in members)
            if now - last > window or first - now > window:
                continue
        shared = my_keys & batch.rule_keys(members) if cluster_type == "abuse_campaign" else set()
        if shared:
            rule.append({**ref, "rep": members[0], "anchor": members[0], "rule_keys": sorted(shared), "score": 1.0})
            continue
        codes = my_codes & {m.value for i in members for m in batch.tickets[i].kinds("error_code")}
        score, rep_id = max((member_score(i), i) for i in members)
        if score >= MIN_SCORE:
            scored.append({**ref, "rep": rep_id, "anchor": members[0], "rule_keys": [], "score": round(score, 3),
                           "codes": sorted(codes)})
    scored.sort(key=lambda c: -c["score"])
    return {"cluster_type": cluster_type, "rule_candidates": rule, "candidates": scored[:MAX_CANDIDATES]}
