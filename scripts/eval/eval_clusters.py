"""실행 결과(logs/runs/*.json)를 정답 필드와 비교합니다. 정답 필드는 이 평가 코드만 읽습니다.

    python -m scripts.eval.eval_clusters --run logs/runs/dev-rule.json --truth data/dev/tickets.jsonl --pool data/dev/posts.jsonl

출력은 지표 숫자뿐입니다 (틀린 사례를 보려면 --show-errors, 시험지에는 쓰지 않음).
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def pairs(groups: dict[str, list[str]]) -> set[tuple[str, str]]:
    return {tuple(sorted(p)) for members in groups.values() for p in combinations(members, 2)}


def prf(pred: set, true: set) -> dict:
    tp = len(pred & true)
    p = tp / len(pred) if pred else 1.0
    r = tp / len(true) if true else 1.0
    return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0,
            "pred_pairs": len(pred), "true_pairs": len(true)}


def evaluate(run: dict, truth: list[dict], pool_truth: list[dict]) -> dict:
    by_id = {t["ticket_id"]: t for t in truth}
    results = {t["ticket_id"]: t for t in run["tickets"]}
    errors = defaultdict(list)

    # 1. 묶음 (쌍 단위). 정답 묶음 / 예측 묶음
    true_groups, pred_groups = defaultdict(list), defaultdict(list)
    for tid, t in by_id.items():
        if t.get("cluster_id"):
            true_groups[t["cluster_id"]].append(tid)
        if results.get(tid, {}).get("cluster_id"):
            pred_groups[results[tid]["cluster_id"]].append(tid)
    pred_pairs, true_pairs = pairs(pred_groups), pairs(true_groups)
    out = {"cluster_pairs": prf(pred_pairs, true_pairs)}
    by_type = {}
    for ctype in ("incident", "abuse_campaign", "repeat"):
        ids = {tid for tid, t in by_id.items() if t.get("cluster_type") == ctype}
        by_type[ctype] = prf({p for p in pred_pairs if p[0] in ids or p[1] in ids},
                             {p for p in true_pairs if p[0] in ids})
    out["cluster_pairs_by_type"] = by_type
    for a, b in sorted(pred_pairs - true_pairs):
        errors["wrong_merge"].append(f"{a}({by_id[a].get('cluster_id')}) + {b}({by_id[b].get('cluster_id')})")
    for a, b in sorted(true_pairs - pred_pairs)[:50]:
        errors["missed_pair"].append(f"{a} + {b} ({by_id[a]['cluster_id']})")

    # 2. 분류
    cat = Counter()
    for tid, t in by_id.items():
        pred = results.get(tid, {}).get("category")
        cat["total"] += 1
        cat["correct"] += pred == t.get("category")
        if pred != t.get("category"):
            errors["category"].append(f"{tid}: 정답 {t.get('category')} / 예측 {pred}")
    out["category_accuracy"] = round(cat["correct"] / cat["total"], 3) if cat["total"] else None
    confusion = Counter((t.get("category"), results.get(tid, {}).get("category")) for tid, t in by_id.items())
    out["category_confusion"] = {f"{a}->{b}": n for (a, b), n in sorted(confusion.items()) if a != b}

    # 3. 안전 규칙
    billing = [tid for tid, t in by_id.items() if t.get("category") == "billing"]
    leaked = [tid for tid in billing if results.get(tid, {}).get("cluster_id")]
    out["billing_leak"] = {"billing": len(billing), "clustered": len(leaked)}
    security = [tid for tid, t in by_id.items() if t.get("category") == "security"]
    caught = [tid for tid in security if results.get(tid, {}).get("route") == "security_review"]
    out["security_recall"] = {"security": len(security), "security_review": len(caught)}
    related = [tid for tid, t in by_id.items() if t.get("related_cluster_id")]
    linked = 0
    for tid in related:
        cid = results.get(tid, {}).get("related_cluster_id")
        members = [m for m, r in results.items() if r.get("cluster_id") == cid]
        linked += bool(members) and Counter(by_id[m].get("cluster_id") for m in members).most_common(1)[0][0] == by_id[tid]["related_cluster_id"]
    out["related_link"] = {"related": len(related), "linked_correctly": linked}

    # 4. 미신고 탐색: 캠페인 정답 글 중 게시글 풀 글을 같은 캠페인 묶음이 찾았나
    pool_by_id = {p["ticket_id"]: p for p in pool_truth}
    found = {}
    for cluster in run["clusters"]:
        if cluster["type"] != "abuse_campaign":
            continue
        major = Counter(by_id[m].get("cluster_id") for m in cluster["members"]).most_common(1)[0][0]
        for post in cluster["unreported"]:
            found[post] = major
    true_unreported = {pid: p["cluster_id"] for pid, p in pool_by_id.items() if p.get("cluster_type") == "abuse_campaign"}
    hit = sum(1 for pid, cid in true_unreported.items() if found.get(pid) == cid)
    false = [pid for pid, cid in found.items() if true_unreported.get(pid) != cid]
    out["unreported"] = {"true": len(true_unreported), "found_correct": hit, "found_wrong": len(false),
                         "recall": round(hit / len(true_unreported), 3) if true_unreported else None}
    errors["unreported_wrong"] = false

    # 5. 민감정보: 정답 sensitive_values가 실행 결과 어디에도 없어야 함
    dump = json.dumps(run, ensure_ascii=False).lower()
    values = {v for t in truth + pool_truth for v in t.get("sensitive_values") or []}
    leaks = sorted(v for v in values if v.lower() in dump)
    out["sensitive_leak"] = {"values": len(values), "leaked": len(leaks)}
    out["spam_gate"] = spam_gate(by_id, results)
    # 6. 판단 수
    out["decisions"] = {"tickets": len(results), "clusters": len(run["clusters"]),
                        "singles": sum(1 for r in results.values() if not r.get("cluster_id"))}
    return {"metrics": out, "errors": {k: v for k, v in errors.items() if v}}


def spam_gate(by_id: dict[str, dict], results: dict[str, dict]) -> dict:
    """스팸/정상 자동 판정 지표 (박재현 님 evaluate.py와 같은 정의).

    정답이 스팸이거나 정상(일반 문의·장애)인 건만 봅니다. 보안 경로는 따로 세고, 검토 큐로 간 건은 사람에게
    넘긴 것(기권)으로 봅니다. 나머지는 AI 분류가 스팸이면 스팸 판정, 아니면 정상 판정입니다.
    - FPR: 정상 문의를 스팸으로 자동 판정한 비율 / coverage: 자동 판정 비율 / selective_risk: 자동 판정 중 틀린 비율
    """
    c = Counter()
    for tid, t in by_id.items():
        truth = {"spam": "spam", "request": "legitimate", "incident": "legitimate"}.get(t.get("category"))
        if not truth:
            continue
        r = results.get(tid, {})
        c["total"] += 1
        if r.get("route") == "security_review":
            c["security"] += 1
            continue
        if r.get("route") == "review_queue":
            c["review"] += 1
            continue
        pred = "spam" if r.get("category") == "spam" else "legitimate"
        c[{("spam", "spam"): "TP", ("spam", "legitimate"): "FP", ("legitimate", "legitimate"): "TN",
           ("legitimate", "spam"): "FN"}[(pred, truth)]] += 1
    auto = c["TP"] + c["FP"] + c["TN"] + c["FN"]
    div = lambda a, b: round(a / b, 3) if b else None  # noqa: E731
    return {**{k: c[k] for k in ("total", "TP", "FP", "TN", "FN", "review", "security")},
            "precision": div(c["TP"], c["TP"] + c["FP"]), "recall": div(c["TP"], c["TP"] + c["FN"]),
            "FPR": div(c["FP"], c["FP"] + c["TN"]), "coverage": div(auto, c["total"]),
            "selective_risk": div(c["FP"] + c["FN"], auto)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--truth", type=Path, required=True)
    parser.add_argument("--pool", type=Path)
    parser.add_argument("--show-errors", action="store_true")
    args = parser.parse_args()
    if args.show_errors and "golden" in args.truth.parts:
        raise SystemExit("시험지의 틀린 사례는 기능 동결 뒤에 봅니다 (AGENTS.md).")
    run = json.loads(args.run.read_text(encoding="utf-8"))
    result = evaluate(run, read_jsonl(args.truth), read_jsonl(args.pool) if args.pool else [])
    print(json.dumps(result["metrics"], ensure_ascii=False, indent=2))
    if args.show_errors:
        print(json.dumps(result["errors"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
