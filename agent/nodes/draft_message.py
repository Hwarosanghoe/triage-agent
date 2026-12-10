"""공지·답변 초안. 건마다 AI를 부르지 않도록 여기서는 규칙 틀만 채우고,
AI 초안은 배치 끝에 묶음마다 한 번 만듭니다 (run.finalize). 보안·캠페인은 공개 초안을 만들지 않습니다."""
from __future__ import annotations

from . import batch_of

TEMPLATES = {
    "incident": "현재 일부 이용자에게 {feature} 관련 문제가 발생하고 있습니다. 원인을 확인하고 있으며, 진행 상황을 다시 안내드리겠습니다.",
    "repeat": "문의 주신 내용에 대한 안내입니다. [담당자 확인 필요: 공통 답변 내용]",
}


def draft_message(state: dict, config) -> dict:
    batch = batch_of(config)
    cluster = batch.clusters.get(state.get("cluster_id") or "")
    if cluster is None or cluster.type not in TEMPLATES or cluster.draft_by == "ai":
        return {}
    codes = sorted({m.value for t in cluster.members for m in batch.tickets[t].kinds("error_code")})
    cluster.draft = TEMPLATES[cluster.type].format(feature=", ".join(codes) or "서비스")
    cluster.draft_by = "template"
    return {}
