"""보고서 그래프: 평가 결과 파일만 읽고 PNG 4개와 근거 요약을 만듭니다. 데이터 파일은 읽지 않습니다."""
import json
import sys

import pytest

pytest.importorskip("matplotlib")
from scripts.eval import report_charts  # noqa: E402


def _metrics(fp, review, recall):
    pair = {"precision": 1.0, "recall": recall, "f1": 0.9, "pred_pairs": 1, "true_pairs": 1}
    return {"spam_gate": {"total": 20, "TP": 5, "FP": fp, "TN": 10, "FN": 0, "review": review, "security": 1,
                          "precision": 5 / (5 + fp), "recall": 1.0, "FPR": fp / (fp + 10), "coverage": 0.8,
                          "selective_risk": 0.05},
            "category_accuracy": 0.9, "cluster_pairs_planted": pair,
            "cluster_pairs_by_type": {"abuse_campaign": pair, "repeat": pair, "incident": pair},
            "decisions": {"tickets": 20, "clusters": 3, "singles": 7}}


def test_report_reads_result_files_only(tmp_path, monkeypatch):
    on = tmp_path / "on.log"
    on.write_text(json.dumps({"set": "en", "metrics": _metrics(1, 4, 0.8)}), encoding="utf-8")
    off = tmp_path / "off.log"
    # eval_clusters 표준 출력처럼 지표 뒤에 실패 목록 줄이 붙어도 읽습니다
    off.write_text(json.dumps(_metrics(1, 0, 0.8)) + "\n" + json.dumps({"failures": "x", "count": 2}), encoding="utf-8")
    rule = tmp_path / "rule.log"
    rule.write_text(json.dumps({"metrics": _metrics(3, 0, 0.4)}), encoding="utf-8")
    out = tmp_path / "report"
    monkeypatch.setattr(sys, "argv", ["report_charts", "--on", str(on), "--off", str(off), "--rule", str(rule),
                                      "--out", str(out), "--minutes-per-decision", "2"])
    report_charts.main()
    names = sorted(p.name for p in out.iterdir())
    assert names == ["1_spam_accuracy.png", "2_gate2_on_off.png", "3_vs_keyword.png", "4_decisions_time.png", "summary.md"]
    text = (out / "summary.md").read_text(encoding="utf-8")
    assert "20번 | 10번 (묶음 3 + 개별 7)" in text and "가정: 결정 1번 2분" in text


def test_report_rejects_non_metric_file(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"ticket_id": "T-1", "body": "x"}), encoding="utf-8")
    with pytest.raises(SystemExit):
        report_charts.load_metrics(bad)
