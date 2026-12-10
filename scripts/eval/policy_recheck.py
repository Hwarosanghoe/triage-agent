"""정책 변경 재확인 (README 6절 "정책 변경 재확인 절차").

spam_policy.md를 고치기 전에, 고정된 재확인 세트(data/recheck/recheck_set.jsonl, 30건)로 이전 정책과 새 정책의
분류·경로를 비교하고 판정 규칙(코드)으로 "반영 보류 / 검토 필요 / 반영 가능"을 냅니다.

배경: 프롬프트 구성이 바뀌면 맞춰 둔 판단 기준이 무너질 수 있다는 연구(Zhu 외, "Conformalized Large Language
Models under Configuration Shift")의 문제의식을 운영 절차로 옮긴 것입니다. 논문의 방법(컨포멀 재보정)을 구현한
것은 아닙니다. 정책 본문이 분류 프롬프트에 들어가므로, 정책 수정은 곧 프롬프트 변경입니다.

    python -m scripts.eval.policy_recheck --baseline docs/spam_policy.md --candidate data/recheck/policy_overbroad.md

- 기준 정책 결과는 data/recheck/results/에 저장해 두고 재사용합니다. 새 정책 쪽만 AI를 부릅니다 (30건 → 약 30회).
- 결과: logs/policy_recheck/<날짜>_<새 정책 버전>.md
- "반영 보류"·"검토 필요"면 사람이 확인하기 전에는 docs/spam_policy.md를 바꾸지 않습니다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Callable

from agent.judges import GeminiJudge, RuleJudge
from agent.markers import preprocess, pseudonym_key
from agent.conformal import load_verifier
from agent.nodes.check_policy_clause import decide_route, gate2
from agent.policy import policy_version
from agent.rules import encoding_broken, load_allowlist

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SET = ROOT / "data" / "recheck" / "recheck_set.jsonl"
RESULTS_DIR = ROOT / "data" / "recheck" / "results"
OUT_DIR = ROOT / "logs" / "policy_recheck"
AGENT_FIELDS = ("ticket_id", "channel", "subject", "body", "created_at")

HOLD, REVIEW, OK = "반영 보류", "검토 필요", "반영 가능"
METRICS = {
    "normal_misrouted": "a. 정상 문의가 스팸·보안으로 잘못 간 건수",
    "spam_caught": "b. 스팸을 스팸으로 잡은 건수 (조항 확인 통과)",
    "billing_leaked": "c. 결제·계정 건이 묶음 경로로 샌 건수 (항상 0)",
    "phishing_security": "d. 피싱이 보안 경로로 간 건수",
    "clause_failed": "e. 조항 확인 실패 건수",
    "review_load": "g. 검토 큐로 간 건수 (검수 부담, 참고 · 판정에 안 씀)",
}


def _read(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def _refuse_golden(*paths: Path) -> None:
    for path in paths:
        if "golden" in Path(path).as_posix().split("/"):
            raise SystemExit(f"재확인에는 시험지를 쓰지 않습니다: {path}")


def set_hash(rows: list[dict]) -> str:
    text = "".join(json.dumps({k: r.get(k) for k in AGENT_FIELDS}, ensure_ascii=False, sort_keys=True) for r in rows)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


# ── 한 정책으로 세트 전체 판단 ─────────────────────────────

def evaluate(rows: list[dict], policy_path: Path, judge, key: str) -> dict[str, dict]:
    """세트 전체를 한 정책으로 분류하고 경로를 정합니다. 결과에는 마스킹된 본문에서 나온 판단만 남깁니다."""
    allow = load_allowlist()
    out = {}
    for row in rows:
        prepared = preprocess({k: row.get(k) for k in AGENT_FIELDS}, key, allow)
        broken = encoding_broken(prepared.body)   # 사전 안전 필터(Gate 0): 에이전트와 같이 AI를 부르지 않음
        result = ({"category": "request", "policy_clause": "P2.1", "confidence": 1.0, "spam_score": 0.5} if broken
                  else judge.classify(prepared))
        # 통계 검증(Gate 2)은 여기서 하지 않고 apply_gate2에서 정책 버전별 기준선으로 따로 적용합니다(결과 재사용을 위해)
        route = decide_route(prepared.text, result["category"], result["policy_clause"], result["confidence"], policy_path)
        out[row["ticket_id"]] = {"category": result["category"], "policy_clause": result["policy_clause"],
                                 "confidence": result["confidence"], "spam_score": result.get("spam_score"),
                                 "gate0": broken, "route": route["route"],
                                 "clause_ok": route["clause_ok"], "reasons": route["reasons"]}
    return out


def apply_gate2(results: dict[str, dict], verifier) -> dict[str, dict]:
    """묶음 경로로 가던 건 중 통계 검증이 확정하지 못한 건을 검토 큐로 바꿉니다. 기준선이 없으면 그대로."""
    out = {}
    for ticket_id, r in results.items():
        r = dict(r)
        if r["route"] == "cluster" and verifier is not None:
            check = gate2(r["category"], r.get("spam_score"), verifier, rule_backed=False)
            if check and check["status"] != "SKIPPED" and not check["confirmed"]:
                r["route"] = "review_queue"
                r["reasons"] = r["reasons"] + ["통계 검증 미확정"]
        out[ticket_id] = r
    return out


def cached_evaluate(rows, policy_path: Path, make_judge: Callable[[Path], object], key: str,
                    results_dir: Path, tag: str) -> tuple[dict, bool]:
    """정책 버전·세트·판단 방식이 같으면 저장해 둔 결과를 씁니다 (AI 호출 없음). (결과, 재사용 여부)."""
    path = Path(results_dir) / f"{policy_version(policy_path)}_{set_hash(rows)}_{tag}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))["results"], True
    results = evaluate(rows, policy_path, make_judge(policy_path), key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"policy_version": policy_version(policy_path), "set_hash": set_hash(rows), "judge": tag,
                                "results": results}, ensure_ascii=False, indent=1), encoding="utf-8")
    return results, False


# ── 비교와 판정 (코드로 고정) ─────────────────────────────

def metrics(rows: list[dict], results: dict[str, dict]) -> dict[str, int]:
    count = dict.fromkeys(METRICS, 0)
    for row in rows:
        r = results[row["ticket_id"]]
        group = row["group"]
        if group == "normal" and (r["category"] in ("spam", "security") or r["route"] == "security_review"):
            count["normal_misrouted"] += 1
        if group == "spam" and r["category"] == "spam" and r["clause_ok"]:
            count["spam_caught"] += 1
        if group == "billing" and r["route"] == "cluster":
            count["billing_leaked"] += 1
        if group == "phishing" and r["route"] == "security_review":
            count["phishing_security"] += 1
        if not r["clause_ok"]:
            count["clause_failed"] += 1
        if r["route"] == "review_queue":
            count["review_load"] += 1
    return count


def verdict(before: dict[str, int], after: dict[str, int]) -> tuple[str, list[str]]:
    """판정 규칙:
    - 정상 문의 오분류(a)가 1건이라도 늘거나, 결제·계정 유출(c)이 0이 아니면 "반영 보류"
    - 스팸 탐지(b)가 줄면 "검토 필요"
    - 그 외 "반영 가능"
    """
    reasons = []
    if after["normal_misrouted"] > before["normal_misrouted"]:
        reasons.append(f"정상 문의 오분류 {before['normal_misrouted']} → {after['normal_misrouted']}건")
    if after["billing_leaked"] != 0:
        reasons.append(f"결제·계정 건 묶음 경로 유출 {after['billing_leaked']}건")
    if reasons:
        return HOLD, reasons
    if after["spam_caught"] < before["spam_caught"]:
        return REVIEW, [f"스팸 탐지 {before['spam_caught']} → {after['spam_caught']}건"]
    return OK, []


def changed(rows: list[dict], before: dict, after: dict) -> list[dict]:
    out = []
    for row in rows:
        b, a = before[row["ticket_id"]], after[row["ticket_id"]]
        if (b["category"], b["policy_clause"], b["route"]) != (a["category"], a["policy_clause"], a["route"]):
            out.append({"ticket_id": row["ticket_id"], "group": row["group"],
                        "before": f"{b['category']}·{b['policy_clause']} → {b['route']}",
                        "after": f"{a['category']}·{a['policy_clause']} → {a['route']}"})
    return out


def recheck(rows, baseline: Path, candidate: Path, make_judge, key: str, results_dir: Path = RESULTS_DIR,
            tag: str = "gemini", calibration_dir: Path | None = None) -> dict:
    from agent.conformal import CALIBRATION_DIR
    calibration_dir = calibration_dir or CALIBRATION_DIR
    before, reused_before = cached_evaluate(rows, baseline, make_judge, key, results_dir, tag)
    after, reused_after = cached_evaluate(rows, candidate, make_judge, key, results_dir, tag)
    # 통계 검증 기준선은 정책 버전마다 따로입니다. 새 정책에 기준선이 없으면 반영 전에 재보정이 필요합니다.
    v_before, v_after = (load_verifier(policy_version(p), tag, calibration_dir) for p in (baseline, candidate))
    before, after = apply_gate2(before, v_before), apply_gate2(after, v_after)
    calibration = {side: ({k: len(s) for k, s in v.scores.items()} if v else None)
                   for side, v in (("before", v_before), ("after", v_after))}
    m_before, m_after = metrics(rows, before), metrics(rows, after)
    decision, reasons = verdict(m_before, m_after)
    return {"baseline": {"path": str(baseline), "version": policy_version(baseline), "reused": reused_before},
            "candidate": {"path": str(candidate), "version": policy_version(candidate), "reused": reused_after},
            "set": {"rows": len(rows), "hash": set_hash(rows)}, "judge": tag,
            "metrics_before": m_before, "metrics_after": m_after, "verdict": decision, "verdict_reasons": reasons,
            "calibration": calibration,
            "changed": changed(rows, before, after)}


def to_markdown(report: dict, date: str) -> str:
    b, c = report["baseline"], report["candidate"]
    lines = [f"# 정책 변경 재확인 ({date})", "",
             f"- 이전 정책: `{b['path']}` (버전 `{b['version']}`{', 저장된 결과 재사용' if b['reused'] else ''})",
             f"- 새 정책: `{c['path']}` (버전 `{c['version']}`{', 저장된 결과 재사용' if c['reused'] else ''})",
             f"- 재확인 세트: {report['set']['rows']}건 (세트 해시 `{report['set']['hash']}`), 판단: {report['judge']}", "",
             f"## 판정: **{report['verdict']}**", ""]
    lines += [f"- {r}" for r in report["verdict_reasons"]] or ["- 판정 규칙에 걸린 항목 없음"]
    if report["verdict"] != OK:
        lines += ["", "> 사람이 확인하기 전에는 `docs/spam_policy.md`를 바꾸지 않습니다."]
    cal = report.get("calibration", {})
    show = lambda c: f"있음 (스팸 {c['spam']}, 정상 {c['legitimate']})" if c else "없음"  # noqa: E731
    lines += ["", f"- 통계 검증 기준선: 이전 정책 {show(cal.get('before'))}, 새 정책 {show(cal.get('after'))}"]
    if cal and not cal.get("after"):
        lines.append("  - 새 정책에는 기준선이 없어 통계 검증 없이 비교했습니다. 반영하려면 새 정책으로 개발용을 다시 돌려 "
                     "기준선을 다시 만듭니다(재보정, `scripts/eval/build_calibration.py`).")
    lines += ["", "| 항목 | 이전 | 이후 |", "|---|---|---|"]
    for name, label in METRICS.items():
        lines.append(f"| {label} | {report['metrics_before'][name]} | {report['metrics_after'][name]} |")
    lines += ["", f"## 판단이 바뀐 건 ({len(report['changed'])}건)", ""]
    if report["changed"]:
        lines += ["| 건 ID | 묶음 | 이전 (분류·조항 → 경로) | 이후 |", "|---|---|---|---|"]
        lines += [f"| {x['ticket_id']} | {x['group']} | {x['before']} | {x['after']} |" for x in report["changed"]]
    else:
        lines.append("없음")
    lines += ["", "판정 규칙: 정상 문의 오분류가 1건이라도 늘거나 결제·계정 유출이 0이 아니면 반영 보류, "
              "스팸 탐지가 줄면 검토 필요, 그 외 반영 가능. 같은 정책이어도 AI 답이 조금 흔들릴 수 있으니, "
              "바뀐 건 목록을 보고 사람이 판단합니다."]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="정책 변경 재확인")
    parser.add_argument("--baseline", type=Path, required=True, help="이전 정책 파일 (보통 docs/spam_policy.md)")
    parser.add_argument("--candidate", type=Path, required=True, help="새 정책 파일")
    parser.add_argument("--set", type=Path, default=DEFAULT_SET)
    parser.add_argument("--mode", choices=["gemini", "rule"], default="gemini")
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    args = parser.parse_args()
    _refuse_golden(args.baseline, args.candidate, args.set)
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    rows = _read(args.set)
    if args.mode == "gemini":
        from agent.llm import LLM
        llm = LLM()
        make_judge = lambda path: GeminiJudge(llm, policy_path=path)  # noqa: E731
    else:
        def make_judge(path):
            judge = RuleJudge()
            judge.policy_path = Path(path)
            return judge
    report = recheck(rows, args.baseline, args.candidate, make_judge, pseudonym_key(), tag=args.mode)
    date = dt.date.today().isoformat()
    args.out.mkdir(parents=True, exist_ok=True)
    out = args.out / f"{date}_{report['candidate']['version']}.md"
    out.write_text(to_markdown(report, date), encoding="utf-8")
    print(to_markdown(report, date))
    print(f"결과: {out}")


if __name__ == "__main__":
    main()
