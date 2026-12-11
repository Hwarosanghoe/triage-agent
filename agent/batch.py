"""배치 하나의 공유 상태: 전처리된 티켓, 게시글 풀 색인, 묶음, 결과.

LangGraph 그래프는 티켓 한 건씩 돌고, 건 사이에 이어지는 정보(기존 묶음 등)는 이 객체에 둡니다.
원래 값(마스킹 전 본문)은 `inbox`에만 잠시 있고, 전처리 노드가 꺼내 쓴 뒤 지웁니다.
그래프 상태와 결과 파일에는 마스킹된 텍스트만 들어갑니다.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime

from .judges import Judge, RuleJudge, jaccard, words
from .markers import Prepared, preprocess
from .rules import RULE_BUNDLE_KINDS, Allowlist, load_allowlist

CLUSTER_OF = {"incident": "incident", "spam": "abuse_campaign", "request": "repeat"}


def parse_time(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


@dataclass
class Cluster:
    id: str
    type: str                                   # incident | abuse_campaign | repeat
    members: list[str]                          # 처리 큐 ticket_id
    evidence: list[dict] = field(default_factory=list)
    unreported: list[str] = field(default_factory=list)   # 게시글 풀 ticket_id
    unreported_evidence: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    priority: str | None = None
    queue: str | None = None
    action: str | None = None
    approval: list[str] = field(default_factory=list)
    random_checks: list[str] = field(default_factory=list)
    draft: str | None = None
    draft_by: str | None = None

    @property
    def size(self) -> int:
        return len(self.members) + len(self.unreported)


@dataclass
class Batch:
    key: str
    judge: Judge = field(default_factory=RuleJudge)
    allow: Allowlist = field(default_factory=load_allowlist)
    inbox: dict[str, dict] = field(default_factory=dict)        # 원래 입력 (전처리 전까지만)
    tickets: dict[str, Prepared] = field(default_factory=dict)
    results: dict[str, dict] = field(default_factory=dict)
    clusters: dict[str, Cluster] = field(default_factory=dict)
    cluster_of: dict[str, str] = field(default_factory=dict)    # ticket_id → cluster_id
    open_singles: dict[str, str] = field(default_factory=dict)  # 아직 안 묶인 건: ticket_id → category
    pool: dict[str, Prepared] = field(default_factory=dict)
    pool_index: dict[str, set[str]] = field(default_factory=dict)  # 흔적 키 → 게시글 ID
    vectors: dict[str, list[float]] = field(default_factory=dict)  # 임베딩 (Gemini 모드)
    log: list[dict] = field(default_factory=list)
    cluster_seq: int = 0
    verifier: object | None = None   # 통계 검증 기준선 (agent/conformal.py). 없으면 건너뛰고 경고

    # ── 입력 ──
    def index_pool(self, posts: list[dict]) -> None:
        """게시글 풀을 처리 큐와 같은 키·같은 규칙으로 색인합니다 (처리하지 않음)."""
        for item in posts:
            post = preprocess(_agent_fields(item), self.key, self.allow)
            self.pool[post.ticket_id] = post
            for marker in post.markers:
                if marker.kind in RULE_BUNDLE_KINDS:
                    self.pool_index.setdefault(marker.key, set()).add(post.ticket_id)

    def new_cluster(self, cluster_type: str, members: list[str]) -> Cluster:
        # 합치기로 묶음이 지워져도 ID가 겹치지 않게, 지금까지 만든 개수로 번호를 매깁니다
        self.cluster_seq += 1
        cluster = Cluster(id=f"C-{self.cluster_seq:03d}", type=cluster_type, members=list(members))
        self.clusters[cluster.id] = cluster
        for member in members:
            self.cluster_of[member] = cluster.id
            self.open_singles.pop(member, None)
        return cluster

    def join(self, cluster: Cluster, ticket_id: str) -> None:
        cluster.members.append(ticket_id)
        self.cluster_of[ticket_id] = cluster.id
        self.open_singles.pop(ticket_id, None)

    def merge(self, into: Cluster, other: Cluster) -> None:
        """other 묶음을 into로 합칩니다 (같은 장애가 둘로 쪼개졌을 때)."""
        if into.id == other.id:
            return
        for member in other.members:
            into.members.append(member)
            self.cluster_of[member] = into.id
        into.evidence.extend(other.evidence)
        into.unreported.extend(u for u in other.unreported if u not in into.unreported)
        into.unreported_evidence.extend(other.unreported_evidence)
        into.warnings.extend(other.warnings)
        del self.clusters[other.id]

    # ── 비교 ──
    def representative(self, cluster: Cluster) -> Prepared:
        return self.tickets[cluster.members[0]]

    def similarity(self, a: Prepared, b: Prepared) -> float:
        if a.ticket_id in self.vectors and b.ticket_id in self.vectors:
            return cosine(self.vectors[a.ticket_id], self.vectors[b.ticket_id])
        return jaccard(words(a.text), words(b.text))

    def rule_keys(self, ids: list[str], source: dict[str, Prepared] | None = None) -> set[str]:
        source = source or self.tickets
        return {m.key for i in ids for m in source[i].markers if m.kind in RULE_BUNDLE_KINDS}

    def shares_rule_keys(self, ticket_id: str) -> bool:
        """허용 목록이 아닌 연락처·추천 코드·링크 가명을 다른 건이나 게시글 풀과 공유하는지 (규칙 묶기 근거)."""
        mine = self.rule_keys([ticket_id])
        if not mine:
            return False
        if any(key in self.pool_index for key in mine):
            return True
        others = [t for t in self.tickets if t != ticket_id]
        return bool(mine & self.rule_keys(others))


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


AGENT_FIELDS = ("ticket_id", "channel", "subject", "body", "created_at")


def _agent_fields(item: dict) -> dict:
    """에이전트는 다섯 필드만 읽습니다. 정답 필드는 여기서 버립니다."""
    return {k: item.get(k) for k in AGENT_FIELDS}
