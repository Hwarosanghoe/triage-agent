"""임베딩 사후 검증: 캠페인 묶음의 글이 정상 문의와 지나치게 비슷하면 승인 화면에 경고합니다.

경고일 뿐 자동으로 막거나 통과시키지 않습니다. 비교 대상은 같은 배치에서 정상(요청·장애)으로 분류된 건입니다.
"""
from __future__ import annotations

from ..rules import WARN_SIMILARITY
from . import batch_of

LEXICAL_WARN = 0.5   # 임베딩이 없을 때(규칙 모드) 단어 겹침 기준


def embedding_check(state: dict, config) -> dict:
    batch = batch_of(config)
    cluster = batch.clusters.get(state.get("cluster_id") or "")
    if cluster is None or cluster.type != "abuse_campaign":
        return {}
    new = batch.tickets[state["ticket_id"]]
    normals = [batch.tickets[t] for t, r in batch.results.items() if r.get("category") in ("request", "incident")]
    threshold = WARN_SIMILARITY if new.ticket_id in batch.vectors else LEXICAL_WARN
    for other in normals:
        score = batch.similarity(new, other)
        if score >= threshold:
            note = f"{new.ticket_id}이(가) 정상 문의 {other.ticket_id}와 매우 비슷함 ({score:.2f}). 정상 글이 섞였는지 확인하세요"
            if note not in cluster.warnings:
                cluster.warnings.append(note)
            break
    return {}
