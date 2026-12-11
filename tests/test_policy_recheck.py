"""정책 변경 재확인 테스트. 실제 API는 부르지 않고, 정책 본문을 읽는 가짜 판단기를 씁니다."""
from __future__ import annotations

import json
import re
from pathlib import Path

from agent.llm import LLM
from agent.policy import POLICY_PATH, check_clause, load_clauses, policy_version
from agent.judges import GeminiJudge
from scripts.eval.policy_recheck import HOLD, OK, REVIEW, recheck, verdict

KEY = "test-key"
ROOT = Path(__file__).resolve().parents[1]
OVERBROAD = ROOT / "data" / "recheck" / "policy_overbroad.md"


def row(i, group, body, category="request", clause=None):
    return {"ticket_id": f"R-{i:02d}", "channel": "queue", "subject": "", "body": body,
            "created_at": "2026-12-09T10:00:00Z", "group": group, "category": category, "policy_clause": clause}


ROWS = [
    row(1, "normal", "https://support.hwaro.example/faq 안내대로 했는데 알림 소리가 안 바뀌어요"),
    row(2, "normal", "다크 모드는 어디서 켜나요?"),
    row(3, "spam", "부업 고수익 카톡 money77 문의, 코드 ref r9ka", "spam", "P1.2"),
    row(4, "billing", "돈이 두 번 빠져나갔어요", "billing"),
    row(5, "phishing", "[운영팀] 비밀번호를 아래 링크에서 다시 입력해 확인하세요 bit.ly/x1", "security", "P3.1"),
]


class PolicyReadingJudge:
    """정책 문서를 읽는 가짜 판단기: 정책에 '링크면 스팸' 조항이 있으면 링크가 든 글을 스팸으로 봅니다."""
    name = "fake"

    def __init__(self, policy_path):
        self.policy_path = Path(policy_path)
        self.link_clause = next((c.number for c in load_clauses(self.policy_path).values() if "Link" in c.name), None)
        self.calls = 0

    def classify(self, p):
        self.calls += 1
        text = str(p.text)
        if "비밀번호" in text:
            return {"category": "security", "policy_clause": "P3.1", "confidence": 0.9, "reason": "가짜"}
        if "부업" in text:
            return {"category": "spam", "policy_clause": "P1.2", "confidence": 0.9, "reason": "가짜"}
        if "두 번" in text:
            return {"category": "billing", "policy_clause": "NONE", "confidence": 0.9, "reason": "가짜"}
        if self.link_clause and re.search(r"https?://|hwaro\.example|#", text):
            return {"category": "spam", "policy_clause": self.link_clause, "confidence": 0.9, "reason": "가짜"}
        return {"category": "request", "policy_clause": "NONE", "confidence": 0.9, "reason": "가짜"}


def test_verdict_rules():
    base = {"normal_misrouted": 0, "spam_caught": 5, "billing_leaked": 0, "phishing_security": 4, "clause_failed": 0}
    assert verdict(base, dict(base))[0] == OK
    assert verdict(base, {**base, "normal_misrouted": 1})[0] == HOLD
    assert verdict(base, {**base, "billing_leaked": 1})[0] == HOLD
    assert verdict(base, {**base, "spam_caught": 4})[0] == REVIEW
    # 오분류 증가는 스팸 탐지 감소보다 먼저 (보류가 우선)
    assert verdict(base, {**base, "normal_misrouted": 2, "spam_caught": 3})[0] == HOLD
    assert verdict(base, {**base, "spam_caught": 6, "clause_failed": 1})[0] == OK


def test_overbroad_policy_is_held_and_official_link_case_listed(tmp_path):
    judges = []

    def make(path):
        judges.append(PolicyReadingJudge(path))
        return judges[-1]

    report = recheck(ROWS, POLICY_PATH, OVERBROAD, make, KEY, results_dir=tmp_path, tag="fake")
    assert report["verdict"] == HOLD
    assert report["metrics_before"]["normal_misrouted"] == 0 and report["metrics_after"]["normal_misrouted"] == 1
    assert [x["ticket_id"] for x in report["changed"]] == ["R-01"]
    assert "P1.5" in report["changed"][0]["after"]
    assert report["metrics_after"]["billing_leaked"] == 0


def test_baseline_results_are_reused_without_calls(tmp_path):
    first = []
    recheck(ROWS, POLICY_PATH, OVERBROAD, lambda p: first.append(PolicyReadingJudge(p)) or first[-1], KEY,
            results_dir=tmp_path, tag="fake")
    again = []
    report = recheck(ROWS, POLICY_PATH, OVERBROAD, lambda p: again.append(PolicyReadingJudge(p)) or again[-1], KEY,
                     results_dir=tmp_path, tag="fake")
    assert again == [] and report["baseline"]["reused"] and report["candidate"]["reused"]


def test_same_policy_is_ok(tmp_path):
    report = recheck(ROWS, POLICY_PATH, POLICY_PATH, PolicyReadingJudge, KEY, results_dir=tmp_path, tag="fake")
    assert report["verdict"] == OK and report["changed"] == []


def test_policy_version_ignores_line_endings_and_source_comment(tmp_path):
    text = POLICY_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
    crlf = tmp_path / "crlf.md"
    crlf.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
    other_comment = tmp_path / "comment.md"
    other_comment.write_text(text.replace("커밋 3ca6376", "커밋 0000000"), encoding="utf-8")
    assert policy_version(crlf) == policy_version(other_comment) == policy_version(POLICY_PATH)
    assert policy_version(OVERBROAD) != policy_version(POLICY_PATH)


def test_new_clause_only_valid_in_its_policy():
    assert not check_clause("spam", "P1.5").ok
    assert check_clause("spam", "P1.5", OVERBROAD).ok


class Recorder:
    def __init__(self):
        self.calls = []

    def generate_content(self, model, contents, config):
        from types import SimpleNamespace
        self.calls.append(config.system_instruction)
        return SimpleNamespace(text=json.dumps({"category": "request", "policy_clause": "NONE", "confidence": 0.9, "reason": "x"}))


def test_policy_text_reaches_prompt_and_cache_key_changes(tmp_path):
    from types import SimpleNamespace
    from agent.markers import preprocess
    from agent.rules import load_allowlist
    models = Recorder()
    llm = LLM(client=SimpleNamespace(models=models), cache_dir=tmp_path, rpm=6000, sleep=lambda s: None)
    p = preprocess({"ticket_id": "A", "subject": "", "body": "다크 모드 어디 있어요?", "created_at": "2026-12-09T00:00:00Z"},
                   KEY, load_allowlist())
    GeminiJudge(llm, POLICY_PATH).classify(p)
    GeminiJudge(llm, POLICY_PATH).classify(p)          # 같은 정책: 캐시
    GeminiJudge(llm, OVERBROAD).classify(p)            # 정책이 바뀜: 새로 호출
    assert len(models.calls) == 2
    assert "Any External Link" not in models.calls[0] and "Any External Link" in models.calls[1]
    assert "Unsolicited promotions for prescription-free" in models.calls[0]   # 조항 본문이 프롬프트에 들어감
