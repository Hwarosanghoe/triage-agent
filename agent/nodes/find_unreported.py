"""캠페인 묶음의 가명 흔적으로 게시글 풀을 검색해 아직 신고되지 않은 글을 찾습니다.

- 허용 목록이 아닌 contact·referral_code·link 가명을 공유하는 글: 규칙으로 추가 (찾은 글의 흔적으로 한 번 더 넓힘)
- 흔적은 안 겹치지만 아주 비슷한 글: Gemini 모드에서만 상위 MAX_CANDIDATES건을 AI로 확인하고 근거를 검증
"""
from __future__ import annotations

from ..rules import CONFIDENCE_MIN, MAX_CANDIDATES
from . import batch_of
from .verify import check_evidence

EXPAND_ROUNDS = 2
AI_MIN_SIMILARITY = 0.8


def find_unreported(state: dict, config) -> dict:
    batch = batch_of(config)
    cluster = batch.clusters.get(state.get("cluster_id") or "")
    if cluster is None or cluster.type != "abuse_campaign":
        return {}
    found = set(cluster.unreported)
    keys = batch.rule_keys(cluster.members)
    for _ in range(EXPAND_ROUNDS):
        new_posts = {p for k in keys for p in batch.pool_index.get(k, ())} - found
        if not new_posts:
            break
        for post_id in sorted(new_posts):
            shared = sorted(keys & batch.rule_keys([post_id], batch.pool))
            cluster.unreported.append(post_id)
            cluster.unreported_evidence.append({"post": post_id, "by": "rule", "markers": shared})
        found |= new_posts
        keys |= batch.rule_keys(sorted(new_posts), batch.pool)

    if batch.judge.name != "rule":
        rep = batch.representative(cluster)
        asked = batch.__dict__.setdefault("_asked_pool", set())
        scored = sorted(((batch.similarity(rep, post), pid) for pid, post in batch.pool.items()
                         if pid not in found and (cluster.id, pid) not in asked), reverse=True)
        for score, post_id in scored[:MAX_CANDIDATES]:
            if score < AI_MIN_SIMILARITY:
                break
            asked.add((cluster.id, post_id))
            post = batch.pool[post_id]
            out = batch.judge.same_cluster(post, rep, "abuse_campaign")
            decision = {"by": batch.judge.name, **out}
            if not (out["same"] and out["confidence"] >= CONFIDENCE_MIN):
                continue
            allowlisted = {m.value.lower() for m in post.markers + rep.markers if m.kind in ("official", "event_code")}
            if check_evidence(decision, [post.text, rep.text], allowlisted) or not any("#" in m for m in out["evidence_markers"]):
                continue
            cluster.unreported.append(post_id)
            cluster.unreported_evidence.append({"post": post_id, "by": batch.judge.name, "markers": out["evidence_markers"],
                                                "quote": out["evidence_quote"], "reason": out["reason"]})
    return {"unreported": len(cluster.unreported)}
