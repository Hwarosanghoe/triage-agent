"""묶음 단위 큐·우선순위 배정 (규칙). 미신고 글 수가 정해진 뒤(find_unreported 뒤)에 돕니다."""
from __future__ import annotations

from ..rules import SINGLE_PRIORITY, cluster_priority
from . import batch_of

QUEUE_OF = {"incident": "Technical Support", "request": "Customer Service", "spam": "Abuse Filter",
            "abuse_campaign": "Abuse Filter", "repeat": "Customer Service"}


def route_queue(state: dict, config) -> dict:
    batch = batch_of(config)
    cluster = batch.clusters.get(state.get("cluster_id") or "")
    if cluster is None:
        return {"queue": QUEUE_OF[state["category"]], "priority": SINGLE_PRIORITY[state["category"]]}
    cluster.queue = QUEUE_OF[cluster.type]
    cluster.priority = cluster_priority("repeat" if cluster.type == "repeat" else cluster.type, cluster.size)
    return {"queue": cluster.queue, "priority": cluster.priority}
