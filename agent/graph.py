"""LangGraph 그래프 (README 4절 파이프라인).

START → preprocess(normalize→extract_markers→pseudonymize→mask_pii) → classify(security_rule+billing_rule+AI)
      → check_policy_clause ─┬─ security_review ─┐
                             ├─ single_review ───┤
                             ├─ review_queue ←───┤ (조항 확인 실패·HUMAN_REVIEW·확신도 낮음)
                             └─ retrieve_candidates → judge_same_cluster → verify ─┬─ review_queue (검증 실패)
                                    find_unreported ←──────────────────────────────┘
                                    → embedding_check → route_queue → decide_action → draft_message → review_queue → END
배치가 끝나면 run.finalize가 link_related(결제 건 ↔ 장애 묶음 연결)와 묶음별 마무리를 합니다.
"""
from __future__ import annotations

import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from .nodes.check_policy_clause import check_policy_clause
from .nodes.classify import classify
from .nodes.decide_action import decide_action
from .nodes.draft_message import draft_message
from .nodes.embedding_check import embedding_check
from .nodes.find_unreported import find_unreported
from .nodes.judge_same_cluster import judge_same_cluster
from .nodes.preprocess import preprocess
from .nodes.retrieve_candidates import retrieve_candidates
from .nodes.review_queue import review_queue
from .nodes.route_queue import route_queue
from .nodes.security_review import security_review
from .nodes.single_review import single_review
from .nodes.verify import verify


class TicketState(TypedDict, total=False):
    ticket_id: str
    masked: int
    injection: bool
    category: str
    policy_clause: str
    confidence: float
    spam_score: float
    gate0: str | None
    conformal: dict | None
    classify_reason: str
    security_rule: bool
    billing_rule: bool
    route: str
    billing: bool
    clause_ok: bool
    reasons: list[str]
    cluster_type: str
    rule_candidates: list[dict]
    candidates: list[dict]
    decision: dict | None
    judge_log: Annotated[list[dict], operator.add]
    verified: bool
    cluster_id: str | None
    unreported: int
    queue: str
    priority: str
    action: str
    approval: list[str]


def _after_check(state: TicketState) -> str:
    return {"security_review": "security_review", "single_review": "single_review",
            "review_queue": "review_queue"}.get(state["route"], "retrieve_candidates")


def _after_verify(state: TicketState) -> str:
    return "find_unreported" if state.get("verified") else "review_queue"


def build_graph():
    graph = StateGraph(TicketState)
    for name, node in [("preprocess", preprocess), ("classify", classify), ("check_policy_clause", check_policy_clause),
                       ("security_review", security_review), ("single_review", single_review),
                       ("retrieve_candidates", retrieve_candidates), ("judge_same_cluster", judge_same_cluster),
                       ("verify", verify), ("find_unreported", find_unreported), ("embedding_check", embedding_check),
                       ("route_queue", route_queue), ("decide_action", decide_action), ("draft_message", draft_message),
                       ("review_queue", review_queue)]:
        graph.add_node(name, node)
    graph.add_edge(START, "preprocess")
    graph.add_edge("preprocess", "classify")
    graph.add_edge("classify", "check_policy_clause")
    graph.add_conditional_edges("check_policy_clause", _after_check,
                                ["security_review", "single_review", "review_queue", "retrieve_candidates"])
    graph.add_edge("security_review", "review_queue")
    graph.add_edge("single_review", "review_queue")
    graph.add_edge("retrieve_candidates", "judge_same_cluster")
    graph.add_edge("judge_same_cluster", "verify")
    graph.add_conditional_edges("verify", _after_verify, ["find_unreported", "review_queue"])
    for a, b in [("find_unreported", "embedding_check"), ("embedding_check", "route_queue"), ("route_queue", "decide_action"),
                 ("decide_action", "draft_message"), ("draft_message", "review_queue")]:
        graph.add_edge(a, b)
    graph.add_edge("review_queue", END)
    return graph.compile()
