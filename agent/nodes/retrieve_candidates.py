"""같은 종류의 기존 묶음과 아직 안 묶인 건에서 후보를 찾습니다 (규칙·검색).

- 캠페인: 허용 목록이 아닌 contact·referral_code·link 가명을 공유하면 '규칙 묶기' 후보 (AI 안 부름)
- 장애: 장애 묶기 시간 범위(INCIDENT_WINDOW_HOURS) 안의 후보만
- 나머지는 유사도(임베딩 또는 단어 겹침)와 오류 코드 일치로 점수를 매겨 상위 MAX_CANDIDATES건만 AI에 묻습니다.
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

    options = []  # (멤버 id 목록, 대표 id, 후보 표시)
    for cluster in batch.clusters.values():
        if cluster.type == cluster_type:
            options.append((cluster.members, cluster.members[0], {"kind": "cluster", "id": cluster.id}))
    for ticket_id, category in batch.open_singles.items():
        if category == state["category"] and ticket_id != new.ticket_id:
            options.append(([ticket_id], ticket_id, {"kind": "ticket", "id": ticket_id}))

    rule, scored = [], []
    for members, rep_id, ref in options:
        if cluster_type == "incident":
            last = max(parse_time(batch.tickets[m].created_at) for m in members)
            first = min(parse_time(batch.tickets[m].created_at) for m in members)
            if now - last > window or first - now > window:
                continue
        shared = my_keys & batch.rule_keys(members) if cluster_type == "abuse_campaign" else set()
        if shared:
            rule.append({**ref, "rep": rep_id, "rule_keys": sorted(shared), "score": 1.0})
            continue
        codes = my_codes & {m.value for i in members for m in batch.tickets[i].kinds("error_code")}
        score = max(batch.similarity(new, batch.tickets[i]) for i in members[:5]) + (0.5 if codes else 0)
        if score >= MIN_SCORE:
            scored.append({**ref, "rep": rep_id, "rule_keys": [], "score": round(score, 3), "codes": sorted(codes)})
    scored.sort(key=lambda c: -c["score"])
    return {"cluster_type": cluster_type, "rule_candidates": rule, "candidates": scored[:MAX_CANDIDATES]}
