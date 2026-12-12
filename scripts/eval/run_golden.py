"""시험용 세트(golden) 실행과 채점. 기능 동결 뒤에만 씁니다.

    python -m scripts.eval.run_golden --set en --mode gemini --after-freeze                 # 영어 시험용, 통계 검증 켬
    python -m scripts.eval.run_golden --set en --mode gemini --after-freeze --no-conformal  # 통계 검증 끔 (비교용)
    python -m scripts.eval.run_golden --set ko --mode gemini --after-freeze                 # 한국어 시험용

- 에이전트 실행기(`agent.run`)는 시험지를 거부하므로, 시험지는 이 평가 스크립트로만 돌립니다.
- 동결 태그(`freeze-1211`) 이후 에이전트 코드·정책 문서·통계 검증 기준선이 바뀌었으면 실행하지 않습니다.
  시험용 결과가 동결된 코드로 나왔다는 것을 보장하기 위해서입니다.
- 화면에는 건수와 지표 숫자만 출력합니다. 시험지 본문·브리핑은 출력하지 않고 파일(logs/runs/, git 제외)에만 씁니다.
- 실패 목록(`logs/eval/golden-*_failures.md`)에는 건 ID·정답·결과·실패 종류만 들어가고 본문은 없습니다.
  이 목록을 보고 규칙·프롬프트를 고치지 않습니다. 원인 분석(본문 확인)은 사람이 합니다.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from collections import Counter
from pathlib import Path

from agent.conformal import calibration_path, load_verifier
from agent.judges import GeminiJudge, RuleJudge
from agent.markers import pseudonym_key
from agent.policy import policy_version
from agent.rules import PSEUDONYM_SHOW_LEN
from agent.run import ROOT, run_batch, to_brief, to_json
from agent.run import read_jsonl as read_agent_fields   # 에이전트 입력: 정답 필드를 읽자마자 버림
from scripts.eval.eval_clusters import evaluate, failures, failures_markdown
from scripts.eval.eval_clusters import read_jsonl as read_with_truth   # 채점: 정답 필드 포함

FREEZE_TAG = "freeze-1211"
# 동결 뒤 바뀌면 안 되는 것: 에이전트 코드(프롬프트·규칙·허용 목록 포함), 정책 문서, 통계 검증 기준선
FROZEN_PATHS = ["agent", "docs/spam_policy.md", "data/calibration"]
SETS = {
    "en": (Path("data/golden/tickets.jsonl"), Path("data/golden/posts.jsonl")),
    "ko": (Path("data/handmade/golden/tickets.jsonl"), Path("data/handmade/golden/posts.jsonl")),
}


def frozen_changes(root: Path = ROOT, tag: str = FREEZE_TAG) -> list[str]:
    """동결 태그 이후 바뀐(커밋 안 된 것 포함) 동결 대상 파일 목록. 태그가 없으면 예외."""
    subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{tag}^{{commit}}"], cwd=root, check=True,
                   capture_output=True)
    out = subprocess.run(["git", "diff", "--name-only", tag, "--", *FROZEN_PATHS], cwd=root, check=True,
                         capture_output=True, text=True).stdout
    return [line for line in out.splitlines() if line.strip()]


def run_set(tickets_path: Path, pool_path: Path | None, mode: str, conformal: bool, name: str, out_dir: Path,
            judge=None) -> tuple[dict, dict]:
    """시험용 세트를 돌려 실행 결과(JSON)와 메타를 돌려주고 파일에 씁니다. 화면 출력은 하지 않습니다."""
    tickets = read_agent_fields(tickets_path)
    posts = read_agent_fields(pool_path) if pool_path and pool_path.exists() else []
    judge = judge or (GeminiJudge() if mode == "gemini" else RuleJudge())
    usage_before = judge.llm.usage_today() if mode == "gemini" else 0
    version = policy_version(judge.policy_path)
    verifier = load_verifier(version, mode) if conformal else None
    status = ({"status": "off"} if not conformal else
              {"status": "no_calibration", "expected": str(calibration_path(version, mode))} if verifier is None else
              {"status": "on", "alpha": verifier.alpha, "counts": {k: len(v) for k, v in verifier.scores.items()},
               "built_from": verifier.meta.get("built_from")})
    batch = run_batch(tickets, posts, pseudonym_key(), judge, embed=mode == "gemini", verifier=verifier)
    meta = {"name": name, "mode": mode, "batch": tickets_path.as_posix(),
            "pool": pool_path.as_posix() if posts else None, "tickets": len(tickets), "posts": len(posts),
            "pseudonym_show": PSEUDONYM_SHOW_LEN, "policy_version": version, "conformal": status,
            "freeze_tag": FREEZE_TAG,
            "ai_calls": (judge.llm.usage_today() - usage_before) if mode == "gemini" else 0}
    run = to_json(batch, meta)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = out_dir / f"{name}-{mode}"
    stem.with_suffix(".json").write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
    stem.with_suffix(".md").write_text(to_brief(batch, meta), encoding="utf-8")
    return run, meta


def score(run: dict, tickets_path: Path, pool_path: Path | None, failures_path: Path | None) -> dict:
    """채점: 지표 숫자와 실패 종류별 건수만 돌려줍니다. 실패 목록은 파일로만 씁니다."""
    truth = read_with_truth(tickets_path)
    pool = read_with_truth(pool_path) if pool_path and pool_path.exists() else []
    metrics = evaluate(run, truth, pool)["metrics"]
    summary = {"metrics": metrics}
    if failures_path:
        rows = failures(run, truth, pool)
        failures_path.parent.mkdir(parents=True, exist_ok=True)
        failures_path.write_text(failures_markdown(rows, failures_path.stem.replace("_failures", "")), encoding="utf-8")
        summary["failures"] = {"file": failures_path.as_posix(), "count": len(rows),
                               "by_kind": dict(Counter(r["kind"] for r in rows))}
    return summary


def main() -> None:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description="시험용 세트 실행·채점 (기능 동결 뒤)")
    parser.add_argument("--set", choices=sorted(SETS), required=True, help="en: 영어 시험지, ko: 한국어 시험용")
    parser.add_argument("--mode", choices=["rule", "gemini"], default="gemini")
    parser.add_argument("--no-conformal", action="store_true", help="통계 검증(Gate 2)을 끄고 실행 (켠 것과 비교용)")
    parser.add_argument("--after-freeze", action="store_true", help="기능 동결 뒤임을 확인 (없으면 실행하지 않음)")
    parser.add_argument("--out", type=Path, default=ROOT / "logs" / "runs")
    args = parser.parse_args()
    if not args.after_freeze:
        raise SystemExit("시험용 세트는 기능 동결 뒤에만 돌립니다. 확인했다면 --after-freeze를 붙여 주세요.")
    try:
        changed = frozen_changes()
    except subprocess.CalledProcessError:
        raise SystemExit(f"동결 태그 {FREEZE_TAG}가 없습니다.")
    if changed:
        raise SystemExit(f"동결 태그 {FREEZE_TAG} 이후 동결 대상이 바뀌어 실행하지 않습니다: {', '.join(changed)}")

    tickets_path, pool_path = SETS[args.set]
    if not (ROOT / tickets_path).exists():
        raise SystemExit(f"시험용 파일이 없습니다: {tickets_path}")
    name = f"golden-{args.set}" + ("-off" if args.no_conformal else "")
    try:
        run, meta = run_set(ROOT / tickets_path, ROOT / pool_path, args.mode, not args.no_conformal, name, args.out)
    except Exception as error:  # 한도 초과 등: 받은 답은 캐시에 남아 다음 실행에서 이어집니다
        raise SystemExit(f"실행 실패({type(error).__name__}). 결과 파일은 쓰지 않았습니다. "
                         "받은 답은 캐시에 남아 다시 돌리면 남은 부분만 호출합니다.")
    run["meta"]["batch"] = tickets_path.as_posix()   # 비교표(compare_runs)가 같은 입력인지 확인하는 값
    (args.out / f"{name}-{args.mode}.json").write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = score(run, ROOT / tickets_path, ROOT / pool_path,
                    ROOT / "logs" / "eval" / f"{name}-{args.mode}_failures.md")
    print(json.dumps({"set": args.set, "mode": args.mode, "conformal": meta["conformal"]["status"],
                      "tickets": meta["tickets"], "posts": meta["posts"], "ai_calls": meta["ai_calls"],
                      "policy_version": meta["policy_version"], "freeze_tag": FREEZE_TAG,
                      "run": f"logs/runs/{name}-{args.mode}.json", **summary}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
