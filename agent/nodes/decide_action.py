"""행동 결정과 승인 필요 여부 (규칙). AI 출력으로 바꿀 수 없습니다."""
from __future__ import annotations

import random

from ..rules import BIG_CLUSTER, RANDOM_CHECKS
from . import batch_of

ACTIONS = {
    "incident": ("상태 공지 발송, 공통 원인(Problem) 등록 제안", "공지 발송"),
    "abuse_campaign": ("묶음 단위 격리·제재 제안 (미신고 글 포함)", "제재·격리"),
    "repeat": ("공통 답변 일괄 발송 제안", "일괄 답변 발송"),
}


def pick_random_checks(cluster) -> list[str]:
    """10건 이상 묶음: 무작위 3건을 열어 봐야 승인 가능. 캠페인은 미신고 글을 하나 이상 포함."""
    if cluster.size < BIG_CLUSTER:
        return []
    rng = random.Random(cluster.id + ":" + ",".join(sorted(cluster.members + cluster.unreported)))
    if cluster.type == "abuse_campaign" and cluster.unreported:
        picks = [rng.choice(sorted(cluster.unreported))]
        rest = sorted(set(cluster.members + cluster.unreported) - set(picks))
        return picks + rng.sample(rest, RANDOM_CHECKS - 1)
    return rng.sample(sorted(cluster.members), RANDOM_CHECKS)


def decide_action(state: dict, config) -> dict:
    batch = batch_of(config)
    cluster = batch.clusters.get(state.get("cluster_id") or "")
    if cluster is None:
        return {"action": "담당 큐 배정", "approval": []}
    action, approval = ACTIONS[cluster.type]
    cluster.action = action
    cluster.approval = [approval] + (["큰 묶음: 무작위 확인"] if cluster.size >= BIG_CLUSTER else [])
    cluster.random_checks = pick_random_checks(cluster)
    return {"action": action, "approval": cluster.approval}
