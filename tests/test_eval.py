"""평가 스크립트: 심은 묶음 지표, 실패 목록, 실행 비교표 (가짜 데이터)."""
import json

import pytest

from scripts.eval.compare_runs import compare
from scripts.eval.eval_clusters import evaluate, failures, failures_markdown


def truth_rows():
    return [
        {"ticket_id": "A1", "category": "incident", "cluster_id": "INC-1", "cluster_type": "incident"},
        {"ticket_id": "A2", "category": "incident", "cluster_id": "INC-1", "cluster_type": "incident"},
        {"ticket_id": "A3", "category": "incident", "cluster_id": "INC-1", "cluster_type": "incident"},
        {"ticket_id": "B1", "category": "request"},
        {"ticket_id": "B2", "category": "request"},
        {"ticket_id": "P1", "category": "billing"},
        {"ticket_id": "S1", "category": "security", "policy_clause": "P3.1"},
    ]


def run_of(**over):
    base = {
        "A1": {"category": "incident", "route": "cluster", "cluster_id": "C-1"},
        "A2": {"category": "incident", "route": "cluster", "cluster_id": "C-1"},
        "A3": {"category": "incident", "route": "cluster", "cluster_id": None},
        "B1": {"category": "request", "route": "cluster", "cluster_id": "C-2"},
        "B2": {"category": "request", "route": "cluster", "cluster_id": "C-2"},
        "P1": {"category": "billing", "route": "single_review", "cluster_id": None},
        "S1": {"category": "spam", "route": "cluster", "cluster_id": None},
    }
    base.update(over)
    tickets = [{"ticket_id": k, **v} for k, v in base.items()]
    clusters = {}
    for t in tickets:
        if t.get("cluster_id"):
            clusters.setdefault(t["cluster_id"], []).append(t["ticket_id"])
    return {"meta": {"mode": "gemini", "batch": "data/dev/tickets.jsonl", "policy_version": "x", "ai_calls": 0,
                     "conformal": {"status": "on"}},
            "tickets": tickets,
            "clusters": [{"id": c, "type": "incident", "members": m, "unreported": []} for c, m in clusters.items()]}


def test_planted_excludes_background_pairs():
    m = evaluate(run_of(), truth_rows(), [])["metrics"]
    assert m["cluster_pairs"]["precision"] < 1.0           # 배경 문의 B1+B2 쌍이 오답으로 계산됨
    assert m["cluster_pairs_planted"]["precision"] == 1.0  # 심은 묶음 기준에서는 빠짐
    assert m["cluster_pairs_planted"]["background_pairs_excluded"] == 1
    assert m["cluster_pairs_planted"]["recall"] == pytest.approx(1 / 3, abs=1e-3)


def test_failures_kinds_and_no_body():
    run = run_of(P1={"category": "billing", "route": "cluster", "cluster_id": "C-1"})
    rows = failures(run, truth_rows(), [])
    kinds = {(r["id"], r["kind"]) for r in rows}
    assert ("A3", "못 묶음") in kinds
    assert ("S1", "분류 오류") in kinds and ("S1", "보안 누락") in kinds
    assert ("P1", "결제 유출") in kinds and ("P1", "잘못 묶음") in kinds
    assert not any(r["id"] in ("B1", "B2") for r in rows)  # 배경끼리 묶음은 실패로 세지 않음
    text = failures_markdown(rows, "t")
    assert "body" not in json.dumps(rows) and "| A3 | 못 묶음 |" in text


def test_unreported_missed_and_wrong():
    run = run_of()
    run["clusters"].append({"id": "C-9", "type": "abuse_campaign", "members": ["A1"], "unreported": ["X2"]})
    pool = [{"ticket_id": "X1", "cluster_id": "CMP-1", "cluster_type": "abuse_campaign"},
            {"ticket_id": "X2", "cluster_id": None}]
    kinds = {(r["id"], r["kind"]) for r in failures(run, truth_rows(), pool)}
    assert ("X1", "미신고 누락") in kinds and ("X2", "미신고 오탐") in kinds


def test_compare_table_and_input_check(tmp_path):
    truth = tmp_path / "data" / "dev" / "tickets.jsonl"
    truth.parent.mkdir(parents=True)
    truth.write_text("\n".join(json.dumps(r) for r in truth_rows()), encoding="utf-8")
    run = run_of()
    run["meta"]["batch"] = truth.as_posix()
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_text(json.dumps(run), encoding="utf-8")
    run["meta"]["conformal"]["status"] = "off"
    b.write_text(json.dumps(run), encoding="utf-8")
    text = compare([a, b], truth, None)
    assert "통계 검증 켬" in text and "통계 검증 끔" in text and "| 심은 묶음 F1 |" in text
    run["meta"]["batch"] = "data/other.jsonl"
    b.write_text(json.dumps(run), encoding="utf-8")
    with pytest.raises(SystemExit):
        compare([a, b], truth, None)
