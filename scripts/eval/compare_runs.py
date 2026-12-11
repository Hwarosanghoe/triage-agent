"""여러 실행 결과를 한 표로 비교합니다 (규칙 모드 vs Gemini, 통계 검증 켬 vs 끔).

    python -m scripts.eval.compare_runs --truth data/dev/tickets.jsonl --pool data/dev/posts.jsonl \
        --runs logs/runs/dev-rule.json logs/runs/dev-gemini-off.json logs/runs/dev-gemini.json \
        --out logs/eval/dev_compare.md

모든 실행은 같은 입력(--truth)으로 돌린 것이어야 합니다. 출력은 지표 숫자뿐입니다.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from scripts.eval.eval_clusters import evaluate, read_jsonl


def label(run: dict, path: Path) -> str:
    meta = run["meta"]
    status = (meta.get("conformal") or {}).get("status")
    gate = {"on": "통계 검증 켬", "off": "통계 검증 끔", "no_calibration": "기준선 없음"}.get(status, "")
    return f"{meta['mode']}{' · ' + gate if gate and meta['mode'] != 'rule' else ''} ({path.stem})"


def rows(m: dict, meta: dict) -> list[tuple[str, str]]:
    pct = lambda v: "-" if v is None else f"{v:.3f}"  # noqa: E731
    cp, pl, bt, sg = m["cluster_pairs"], m["cluster_pairs_planted"], m["cluster_pairs_by_type"], m["spam_gate"]
    return [
        ("묶음 쌍 F1 (전체)", pct(cp["f1"])),
        ("심은 묶음 정밀도 / 재현율", f"{pct(pl['precision'])} / {pct(pl['recall'])}"),
        ("심은 묶음 F1", pct(pl["f1"])),
        ("장애 묶음 재현율", pct(bt["incident"]["recall"])),
        ("캠페인 묶음 재현율", pct(bt["abuse_campaign"]["recall"])),
        ("반복 문의 묶음 재현율", pct(bt["repeat"]["recall"])),
        ("분류 정확도", pct(m["category_accuracy"])),
        ("결제 건 묶음 유출", f"{m['billing_leak']['clustered']} / {m['billing_leak']['billing']}"),
        ("보안 건 보안 경로", f"{m['security_recall']['security_review']} / {m['security_recall']['security']}"),
        ("미신고 글 찾기 (오탐)", f"{m['unreported']['found_correct']} / {m['unreported']['true']} ({m['unreported']['found_wrong']})"),
        ("민감정보 유출", f"{m['sensitive_leak']['leaked']} / {m['sensitive_leak']['values']}"),
        ("정상 문의 스팸 오탐률 (FPR)", pct(sg["FPR"])),
        ("스팸·정상 자동 처리 비율", pct(sg["coverage"])),
        ("자동 처리 중 오류율", pct(sg["selective_risk"])),
        ("검토 큐로 넘긴 건", str(sg["review"])),
        ("사람이 내릴 결정 수 (묶음 + 단독)", f"{m['decisions']['clusters'] + m['decisions']['singles']} (건수 {m['decisions']['tickets']})"),
        ("이번 실행의 새 AI 호출", str(meta.get("ai_calls", "-"))),
    ]


def compare(runs: list[Path], truth_path: Path, pool_path: Path | None) -> str:
    truth = read_jsonl(truth_path)
    pool = read_jsonl(pool_path) if pool_path else []
    columns = []
    for path in runs:
        run = json.loads(path.read_text(encoding="utf-8"))
        if Path(run["meta"]["batch"]).as_posix() != truth_path.as_posix():
            raise SystemExit(f"{path}는 다른 입력으로 돌린 결과입니다: {run['meta']['batch']}")
        columns.append((label(run, path), rows(evaluate(run, truth, pool)["metrics"], run["meta"]),
                        run["meta"].get("policy_version")))
    versions = {v for _, _, v in columns}
    head = [f"# 실행 비교: {truth_path.as_posix()}", "",
            f"정책 버전: {', '.join(sorted(str(v) for v in versions))}. "
            "심은 묶음 지표는 정답 묶음이 없는 배경 문의끼리 묶은 쌍을 뺀 값입니다.", "",
            "| 지표 | " + " | ".join(c for c, _, _ in columns) + " |",
            "|---|" + "---|" * len(columns)]
    body = []
    for i, (name, _) in enumerate(columns[0][1]):
        body.append(f"| {name} | " + " | ".join(col[1][i][1] for col in columns) + " |")
    return "\n".join(head + body) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--truth", type=Path, required=True)
    parser.add_argument("--pool", type=Path)
    parser.add_argument("--runs", type=Path, nargs="+", required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    text = compare(args.runs, args.truth, args.pool)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
