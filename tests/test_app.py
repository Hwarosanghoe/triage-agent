"""검토 화면 서버: 직접 넣어 보기(규칙 모드)와 처음 상태로. 실제 API는 부르지 않습니다."""
import json
import secrets

import pytest

from app.server import DEFAULT_RUN, TRY_MAX_TICKETS, App, try_tickets
from tracker.store import ReviewError, Tracker

RAW = ["abc1234", "8k2q", "8K2Q", "010-0000-1234", "me@example.com", "secure-check", "ORD-20261201"]


def _try(items):
    return try_tickets(items, secrets.token_hex(32))


def test_try_keeps_raw_values_out_and_bundles_variants():
    result = _try([
        {"subject": "재택 부업 모집", "body": "ㅋr톡 abc1234 으로 문의, 추천코드 ref 8k2q, 010-0000-1234"},
        {"subject": "부업 안내", "body": "카 톡 abc1234 연락주세요. REF-8K2Q 입력하면 혜택"},
        {"subject": "연락처 변경", "body": "회신은 me@example.com, 주문번호 ORD-20261201 확인 부탁"},
    ])
    text = json.dumps(result, ensure_ascii=False)
    for raw in RAW:
        assert raw not in text
    assert [c["members"] for c in result["clusters"]] == [["TRY-01", "TRY-02"]]
    assert result["clusters"][0]["type"] == "abuse_campaign"


def test_try_security_before_billing_and_billing_not_bundled():
    result = _try([
        {"subject": "계정 보안 점검", "body": "계정이 정지됩니다. 비밀번호와 결제 카드 정보를 secure-check.xyz/login 에 입력하세요"},
        {"subject": "환불", "body": "두 번 결제됐어요 환불해 주세요"},
        {"subject": "환불 요청", "body": "결제가 두 번 됐습니다. 환불 부탁드립니다"},
    ])
    routes = {t["ticket_id"]: t["route"] for t in result["tickets"]}
    assert routes == {"TRY-01": "security_review", "TRY-02": "single_review", "TRY-03": "single_review"}
    assert result["tickets"][0]["billing"] is True   # 보안으로 가도 결제 표시는 남김
    assert result["clusters"] == []


def test_try_rejects_bad_input():
    with pytest.raises(ReviewError):
        _try([])
    with pytest.raises(ReviewError):
        _try([{"subject": "", "body": " "}])
    with pytest.raises(ReviewError):
        _try([{"body": "가"}] * (TRY_MAX_TICKETS + 1))
    with pytest.raises(ReviewError):
        _try([{"body": "가" * 2000}])


def test_reset_restores_initial_state(tmp_path):
    tracker = Tracker(tmp_path / "t.db")
    app = App(tracker, tracker.load_run(DEFAULT_RUN, reset=True))
    state = app.handle("GET", "/api/state", {})[1]
    target = next(t for t in state["tickets"] if not t["cluster_id"])
    app.handle("POST", f"/api/tickets/{target['ticket_id']}/review", {"action": "reject", "note": "체험"})
    changed = app.handle("GET", "/api/state", {})[1]
    assert next(t for t in changed["tickets"] if t["ticket_id"] == target["ticket_id"])["status"] == "rejected"
    status, after = app.handle("POST", "/api/reset", {})
    assert status == 200
    assert next(t for t in after["tickets"] if t["ticket_id"] == target["ticket_id"])["status"] == "pending"


def test_try_endpoint_through_app(tmp_path):
    tracker = Tracker(tmp_path / "t.db")
    app = App(tracker, tracker.load_run(DEFAULT_RUN, reset=True))
    status, result = app.handle("POST", "/api/try", {"tickets": [{"subject": "로그인 오류", "body": "v2.3.1 에서 ERR-50213"}]})
    assert status == 200 and result["tickets"][0]["category"] == "incident"
