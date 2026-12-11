"""사전 안전 필터(Gate 0)와 통계 검증(Gate 2). 실제 AI를 부르지 않습니다."""
import json

import pytest

from agent.conformal import CalibrationError, ConformalVerifier, calibration_path, label_of, load_verifier
from agent.judges import RuleJudge, _clean_classify
from agent.nodes.check_policy_clause import decide_route, gate2
from agent.rules import encoding_broken
from agent.run import run_batch
from scripts.eval.build_calibration import build

KEY = "test-key"


def _verifier():
    # 정상은 점수가 낮고(0.0~0.2) 스팸은 높게(0.8~1.0) 보정
    pairs = [(i / 50, "legitimate") for i in range(11)] + [(1 - i / 50, "spam") for i in range(11)]
    return ConformalVerifier(alpha=0.1).fit(pairs)


def test_p_values_match_reference_formula():
    v = _verifier()
    r = v.predict(0.95)
    # 스팸 비순응 0.05: 보정 스팸 점수(0.0~0.2) 중 0.05 이상은 8개 → (8+1)/12
    assert r["p_values"]["spam"] == round(9 / 12, 4)
    # 정상 비순응 0.95: 보정 정상 점수 중 0.95 이상은 0개 → 1/12 < 0.1
    assert r["p_values"]["legitimate"] == round(1 / 12, 4)
    assert r["prediction_set"] == ["spam"] and r["status"] == "SINGLE_CLASS"


def test_ambiguous_score_is_not_confirmed():
    v = _verifier()
    assert v.check("spam", 0.95)["confirmed"]
    assert v.check("request", 0.05)["confirmed"]
    mid = v.check("spam", 0.5)
    assert not mid["confirmed"] and mid["status"] == "EMPTY_SET"
    assert not v.check("request", 0.95)["confirmed"]   # 정상이라 했는데 점수는 스팸 쪽


def test_fit_needs_minimum_per_label():
    with pytest.raises(CalibrationError, match="spam"):
        ConformalVerifier().fit([(0.1, "legitimate")] * 12 + [(0.9, "spam")] * 3)


def test_save_load_roundtrip(tmp_path):
    v = _verifier()
    v.meta = {"policy_version": "abc", "mode": "gemini"}
    v.save(calibration_path("abc", "gemini", tmp_path))
    loaded = load_verifier("abc", "gemini", tmp_path)
    assert loaded.scores == v.scores and loaded.meta["policy_version"] == "abc"
    assert load_verifier("other", "gemini", tmp_path) is None


def test_label_of_excludes_security_billing():
    assert label_of("spam") == "spam" and label_of("incident") == "legitimate"
    assert label_of("security") is None and label_of("billing") is None


def test_gate2_routes_unconfirmed_to_review():
    v = _verifier()
    route = decide_route("광고 글", "spam", "P1.2", 0.9, spam_score=0.5, verifier=v)
    assert route["route"] == "review_queue" and "통계 검증 미확정" in route["reasons"][-1]
    ok = decide_route("광고 글", "spam", "P1.2", 0.9, spam_score=0.97, verifier=v)
    assert ok["route"] == "cluster" and ok["conformal"]["confirmed"]


def test_gate2_skips_rule_backed_and_missing_calibration():
    v = _verifier()
    skipped = gate2("spam", 0.5, v, rule_backed=True)
    assert skipped["status"] == "SKIPPED" and skipped["confirmed"] and "규칙" in skipped["skip"]
    assert gate2("spam", 0.5, None, rule_backed=False)["skip"] == "기준선 없음"
    assert gate2("billing", 0.5, v, rule_backed=False) is None
    assert decide_route("광고 글", "spam", "P1.2", 0.9, spam_score=0.5, verifier=None)["route"] == "cluster"


def test_security_and_billing_come_before_gate2():
    v = _verifier()
    route = decide_route("비밀번호를 입력하세요 환불", "security", "P3.1", 0.9, spam_score=0.5, verifier=v)
    assert route["route"] == "security_review"


def test_encoding_broken_rule():
    assert encoding_broken("") == "본문이 비어 있음"
    assert encoding_broken("??? ???? ?? ???? ???") is not None
    assert encoding_broken("결제 화면 �� 깨짐") is not None
    assert encoding_broken("로그인이 안 돼요? 왜 그럴까요?") is None


class CountingJudge(RuleJudge):
    def __init__(self):
        self.calls = 0

    def classify(self, p):
        self.calls += 1
        return super().classify(p)


def test_gate0_skips_ai_and_routes_to_review():
    judge = CountingJudge()
    tickets = [{"ticket_id": "T-1", "channel": "queue", "subject": "문의", "body": "?? ??? ???? ?? ???",
                "created_at": "2026-12-10T01:00:00Z"},
               {"ticket_id": "T-2", "channel": "queue", "subject": "로그인", "body": "로그인이 안 돼요",
                "created_at": "2026-12-10T01:05:00Z"}]
    batch = run_batch(tickets, [], KEY, judge)
    assert judge.calls == 1
    r = batch.results["T-1"]
    assert r["route"] == "review_queue" and r["policy_clause"] == "P2.1" and r["gate0"]


def test_campaign_sharing_markers_skips_gate2():
    """같은 연락처를 공유하는 스팸은 점수가 애매해도 통계 검증을 건너뛰고 묶입니다."""
    class MidScoreJudge(RuleJudge):
        def classify(self, p):
            return {"category": "spam", "policy_clause": "P1.2", "confidence": 0.9, "spam_score": 0.5, "reason": ""}

    body = "고수익 부업 모집 카톡 abc123 로 연락 주세요"
    tickets = [{"ticket_id": f"T-{i}", "channel": "queue", "subject": "부업", "body": body,
                "created_at": f"2026-12-10T01:0{i}:00Z"} for i in range(3)]
    batch = run_batch(tickets, [], KEY, MidScoreJudge(), verifier=_verifier())
    first = batch.results["T-0"]
    assert first["route"] == "review_queue"          # 첫 건은 아직 공유 상대가 없어 통계 검증으로 걸림
    later = [batch.results[f"T-{i}"] for i in (1, 2)]
    assert all(r["route"] == "cluster" and r["conformal"]["skip"] == "규칙 근거(흔적 공유)" for r in later)
    assert len(batch.clusters) == 1


def test_clean_classify_fills_missing_spam_score():
    out = _clean_classify({"category": "spam", "policy_clause": "P1.2", "confidence": 0.8})
    assert out["spam_score"] == 0.8
    out = _clean_classify({"category": "request", "policy_clause": "NONE", "confidence": 0.8, "spam_score": 0.3})
    assert out["spam_score"] == 0.3


def test_build_calibration_from_dev_run(tmp_path, monkeypatch):
    truth = tmp_path / "data" / "dev" / "tickets.jsonl"
    truth.parent.mkdir(parents=True)
    rows = [{"ticket_id": f"S-{i}", "category": "spam"} for i in range(10)] + \
           [{"ticket_id": f"N-{i}", "category": "request"} for i in range(10)] + [{"ticket_id": "B-0", "category": "billing"}]
    truth.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    tickets = [{"ticket_id": f"S-{i}", "category": "spam", "spam_score": 0.9, "gate0": None} for i in range(10)] + \
              [{"ticket_id": f"N-{i}", "category": "incident", "spam_score": 0.1, "gate0": None} for i in range(10)] + \
              [{"ticket_id": "B-0", "category": "billing", "spam_score": 0.1, "gate0": None}]
    run = tmp_path / "run.json"
    run.write_text(json.dumps({"meta": {"policy_version": "pv1", "mode": "gemini", "batch": "data/dev/tickets.jsonl"},
                               "tickets": tickets}), encoding="utf-8")
    monkeypatch.setattr("scripts.eval.build_calibration.ROOT", tmp_path)
    path, counts = build([run], out_dir=tmp_path / "cal")
    assert counts == {"spam": 10, "legitimate": 10} and path.name == "pv1_gemini.json"
    run.write_text(json.dumps({"meta": {"policy_version": "pv1", "mode": "gemini", "batch": "data/golden/tickets.jsonl"},
                               "tickets": tickets}), encoding="utf-8")
    with pytest.raises(SystemExit, match="golden"):
        build([run], out_dir=tmp_path / "cal")
