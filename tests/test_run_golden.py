"""시험용 세트 실행기: 동결 확인, 화면 출력 없음, 채점 (가짜 데이터·규칙 모드, 실제 API 안 부름)."""
import json
import subprocess
import sys

import pytest

from scripts.eval import run_golden

KEY = "test-key"


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")


def rows():
    base = {"channel": "queue", "subject": "검색 오류"}
    return [
        {**base, "ticket_id": "G-1", "body": "검색하면 ERR-50488 나와요", "created_at": "2026-12-09T01:00:00Z",
         "category": "incident", "cluster_id": "INC-G", "cluster_type": "incident"},
        {**base, "ticket_id": "G-2", "body": "검색 결과가 안 나와요 ERR-50488", "created_at": "2026-12-09T01:10:00Z",
         "category": "incident", "cluster_id": "INC-G", "cluster_type": "incident"},
        {**base, "ticket_id": "G-3", "subject": "환불", "body": "결제가 두 번 됐어요 환불해 주세요",
         "created_at": "2026-12-09T01:20:00Z", "category": "billing"},
    ]


def test_run_set_writes_files_prints_nothing_and_scores(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PSEUDONYM_KEY", KEY)
    tickets = tmp_path / "data" / "golden" / "tickets.jsonl"
    write(tickets, rows())
    run, meta = run_golden.run_set(tickets, tmp_path / "data" / "golden" / "posts.jsonl", "rule", False,
                                   "golden-en", tmp_path / "runs")
    assert capsys.readouterr().out == ""                        # 시험지 내용을 화면에 내지 않음
    assert (tmp_path / "runs" / "golden-en-rule.json").exists() and meta["freeze_tag"] == run_golden.FREEZE_TAG
    assert meta["conformal"]["status"] == "off" and meta["posts"] == 0
    summary = run_golden.score(run, tickets, None, tmp_path / "eval" / "golden-en-rule_failures.md")
    assert summary["metrics"]["billing_leak"] == {"billing": 1, "clustered": 0}
    text = (tmp_path / "eval" / "golden-en-rule_failures.md").read_text(encoding="utf-8")
    assert "검색하면" not in text and "환불해 주세요" not in text   # 실패 목록에 본문 없음


def test_main_refuses_without_after_freeze(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["run_golden", "--set", "en"])
    with pytest.raises(SystemExit, match="after-freeze"):
        run_golden.main()


def test_main_refuses_when_frozen_paths_changed(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["run_golden", "--set", "en", "--after-freeze"])
    monkeypatch.setattr(run_golden, "frozen_changes", lambda: ["agent/rules.py"])
    with pytest.raises(SystemExit, match="agent/rules.py"):
        run_golden.main()


def test_frozen_changes_detects_edits(tmp_path):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    (tmp_path / "agent").mkdir()
    (tmp_path / "agent" / "rules.py").write_text("A = 1\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("x\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-q", "-m", "init")
    git("tag", "freeze-test")
    (tmp_path / "README.md").write_text("문서는 바뀌어도 됨\n", encoding="utf-8")
    assert run_golden.frozen_changes(tmp_path, "freeze-test") == []
    (tmp_path / "agent" / "rules.py").write_text("A = 2\n", encoding="utf-8")
    assert run_golden.frozen_changes(tmp_path, "freeze-test") == ["agent/rules.py"]
    with pytest.raises(subprocess.CalledProcessError):
        run_golden.frozen_changes(tmp_path, "no-such-tag")
