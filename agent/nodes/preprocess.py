"""normalize → extract_markers → pseudonymize → mask_pii (모두 규칙).

네 단계를 한 노드에서 합니다. 단계 사이에 원래 값을 그래프 상태로 넘기지 않기 위해서입니다.
원래 입력은 batch.inbox에서 꺼내 쓰고 바로 지웁니다.
"""
from __future__ import annotations

from ..markers import preprocess as run_preprocess
from . import batch_of


def preprocess(state: dict, config) -> dict:
    batch = batch_of(config)
    item = batch.inbox.pop(state["ticket_id"])
    prepared = run_preprocess(item, batch.key, batch.allow)
    batch.tickets[prepared.ticket_id] = prepared
    return {"masked": prepared.masked_count, "injection": prepared.injection}
