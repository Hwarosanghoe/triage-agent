"""tracker(기록·되돌리기)와 검토 화면 서버의 승인 규칙 테스트. AI를 부르지 않습니다."""
import json

import pytest

from app.server import App, marker_label, view_state
from tracker.store import ReviewError, Tracker


def _ticket(tid, cluster=None, route="cluster", category="spam"):
    return {"ticket_id": tid, "created_at": "2026-12-10T01:00:00Z", "subject": f"제목 {tid}", "body": "본문 [연락처#abcdef]",
            "markers": ["[연락처#abcdef]"], "category": category, "policy_clause": "P1.2", "confidence": 0.9,
            "classify_reason": "", "security_rule": False, "billing_rule": False, "route": route, "billing": False,
            "clause_ok": True, "reasons": [], "cluster_id": cluster, "queue": "Abuse Filter", "priority": "high",
            "action": "격리 제안", "approval": [], "judge_log": [], "injection": False, "masked": 1}


@pytest.fixture
def run_file(tmp_path):
    big = [f"T-{i:02d}" for i in range(8)]
    result = {
        "meta": {"name": "test", "mode": "rule", "policy_version": "abc123def456"},
        "tickets": [_ticket(t, "C-001") for t in big] + [_ticket("T-20", "C-002"), _ticket("T-21", "C-002"),
                    _ticket("T-30", None, "security_review", "security")],
        "clusters": [
            {"id": "C-001", "type": "abuse_campaign", "size": 10, "members": big, "unreported": ["P-1", "P-2"],
             "priority": "high", "queue": "Abuse Filter", "action": "격리 제안", "approval": ["제재·격리"],
             "random_checks": ["T-01", "P-1", "T-05"], "warnings": [], "draft": None, "draft_by": None,
             "evidence": [{"ticket": "T-01", "by": "rule", "with": "T-00", "markers": ["contact:abcdef0123456789"],
                           "quote": "", "reason": ""}], "unreported_evidence": []},
            {"id": "C-002", "type": "repeat", "size": 2, "members": ["T-20", "T-21"], "unreported": [],
             "priority": "low", "queue": "Customer Service", "action": "일괄 답변 제안", "approval": ["일괄 답변 발송"],
             "random_checks": [], "warnings": [], "draft": "공통 답변", "draft_by": "ai", "evidence": [],
             "unreported_evidence": []},
        ],
        "unreported_posts": {"P-1": {"subject": "", "body": "글 1"}, "P-2": {"subject": "", "body": "글 2"}},
    }
    path = tmp_path / "run.json"
    path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.fixture
def tr(tmp_path, run_file):
    tracker = Tracker(tmp_path / "t.db")
    return tracker, tracker.load_run(run_file)


def test_big_cluster_needs_random_checks(tr):
    t, run = tr
    with pytest.raises(ReviewError, match="무작위"):
        t.review_cluster(run, "C-001", "approve", confirmed=True)
    for item in ("T-01", "P-1"):
        t.open_item(run, "C-001", item)
    with pytest.raises(ReviewError, match="T-05"):
        t.review_cluster(run, "C-001", "approve", confirmed=True)
    t.open_item(run, "C-001", "T-05")
    assert t.review_cluster(run, "C-001", "approve", confirmed=True)["status"] == "approved"


def test_approval_needs_confirmation(tr):
    t, run = tr
    with pytest.raises(ReviewError, match="확인"):
        t.review_cluster(run, "C-002", "approve")
    c = t.review_cluster(run, "C-002", "approve", confirmed=True, draft="고친 답변")
    assert c["status"] == "approved" and c["draft"] == "고친 답변"
    assert all(t.ticket(run, m)["status"] == "approved" for m in ("T-20", "T-21"))


def test_open_item_outside_cluster_rejected(tr):
    t, run = tr
    with pytest.raises(ReviewError):
        t.open_item(run, "C-001", "T-20")


def test_approve_excluding_moves_ticket_out_and_undo_restores(tr):
    t, run = tr
    for item in ("T-01", "P-1", "T-05"):
        t.open_item(run, "C-001", item)
    c = t.review_cluster(run, "C-001", "approve", confirmed=True, excluded=["T-03", "P-2"])
    assert "T-03" not in c["members"] and c["unreported"] == ["P-1"]
    moved = t.ticket(run, "T-03")
    assert moved["cluster_id"] is None and moved["split_from"] == "C-001" and moved["status"] == "pending"
    c = t.undo(run, "C-001")
    assert c["status"] == "pending" and "T-03" in c["members"] and c["unreported"] == ["P-1", "P-2"]
    assert t.ticket(run, "T-00")["status"] == "pending"


def test_split_then_undo(tr):
    t, run = tr
    c = t.review_cluster(run, "C-002", "split", ticket_id="T-21")
    assert c["members"] == ["T-20"]
    with pytest.raises(ReviewError, match="마지막"):
        t.review_cluster(run, "C-002", "split", ticket_id="T-20")
    assert t.undo(run, "C-002")["members"] == ["T-20", "T-21"]


def test_undo_blocked_when_split_ticket_handled_later(tr):
    t, run = tr
    t.review_cluster(run, "C-002", "split", ticket_id="T-21")
    t.review_ticket(run, "T-21", "approve")
    with pytest.raises(ReviewError, match="T-21"):
        t.undo(run, "C-002")
    t.undo(run, "T-21")
    assert t.undo(run, "C-002")["members"] == ["T-20", "T-21"]


def test_ticket_in_cluster_cannot_be_handled_alone(tr):
    t, run = tr
    with pytest.raises(ReviewError, match="묶음"):
        t.review_ticket(run, "T-20", "approve")
    assert t.review_ticket(run, "T-30", "approve")["status"] == "approved"
    with pytest.raises(ReviewError, match="이미"):
        t.review_ticket(run, "T-30", "reject")


def test_random_checks_refilled_after_split(tr):
    t, run = tr
    t.review_cluster(run, "C-001", "split", ticket_id="T-05")
    c = t.cluster(run, "C-001")
    # 한 건을 빼서 9건이 돼도 처음 크기(10건) 기준으로 확인이 남고, 빠진 T-05 대신 다른 건이 채워집니다.
    assert c["size"] == 9 and len(c["random_checks"]) == 3 and "T-05" not in c["random_checks"]
    assert t.cluster(run, "C-001")["random_checks"] == c["random_checks"]


def test_reload_keeps_review_state(tr, run_file):
    t, run = tr
    t.review_ticket(run, "T-30", "approve")
    assert t.load_run(run_file) == run and t.ticket(run, "T-30")["status"] == "approved"
    t.load_run(run_file, reset=True)
    assert t.ticket(run, "T-30")["status"] == "pending"


def test_view_shows_only_short_pseudonyms(tr):
    t, run = tr
    state = json.dumps(view_state(t.state(run)), ensure_ascii=False)
    assert "abcdef0123456789" not in state and "[연락처#abcdef]" in state
    assert marker_label("link:0123456789abcdef") == "[링크#012345]"
    assert marker_label("ERR-50213") == "ERR-50213"


def test_app_rejects_path_outside_runs(tr):
    t, run = tr
    app = App(t, run)
    for bad in ("../../.env", "samples/../../.env", "runs/../x.json", "other/x.json", "samples/없는파일.json"):
        with pytest.raises(ReviewError):
            app.handle("POST", "/api/load", {"file": bad})
    status, _ = app.handle("GET", "/api/nothing", {})
    assert status == 404


def test_app_confirmation_must_be_boolean(tr):
    t, run = tr
    app = App(t, run)
    with pytest.raises(ReviewError, match="확인"):
        app.handle("POST", "/api/clusters/C-002/review", {"action": "approve", "confirmed": "true"})
    status, data = app.handle("POST", "/api/clusters/C-002/review", {"action": "approve", "confirmed": True})
    assert status == 200 and next(c for c in data["clusters"] if c["id"] == "C-002")["status"] == "approved"
