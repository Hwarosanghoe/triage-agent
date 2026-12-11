"""실행 결과(logs/runs/*.json)를 정답 필드와 비교합니다. 정답 필드는 이 평가 코드만 읽습니다.

    python -m scripts.eval.eval_clusters --run logs/runs/dev-rule.json --truth data/dev/tickets.jsonl --pool data/dev/posts.jsonl

출력은 지표 숫자뿐입니다.
- 개발용 틀린 사례: --show-errors (화면 출력)
- 실패 사례 목록: --failures logs/eval/<이름>_failures.md (건 ID, 정답, 결과, 실패 종류만. 본문은 쓰지 않음)
  시험지에는 기능 동결 뒤에만 --after-freeze와 함께 씁니다. 목록을 보고 규칙을 고치지 않습니다.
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
    # 심은 묶음 기준: 정답 묶음이 없는 배경 문의끼리 묶은 쌍은 정답이 불확실해 빼고 셉니다
    # (원천 배경 문의에는 거의 같은 질문이 많지만 정답은 모두 "단독").
    planted = {tid for tid, t in by_id.items() if t.get("cluster_id")}
    background_pairs = {p for p in pred_pairs if p[0] not in planted and p[1] not in planted}
    out["cluster_pairs_planted"] = {**prf(pred_pairs - background_pairs, true_pairs),
                                    "background_pairs_excluded": len(background_pairs)}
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


def failures(run: dict, truth: list[dict], pool_truth: list[dict]) -> list[dict]:
    """건별 실패 목록. 본문은 넣지 않고 ID, 정답, 결과, 실패 종류만 남깁니다."""
    by_id = {t["ticket_id"]: t for t in truth}
    results = {t["ticket_id"]: t for t in run["tickets"]}
    members = defaultdict(list)
    for tid, r in results.items():
        if r.get("cluster_id"):
            members[r["cluster_id"]].append(tid)
    # 예측 묶음마다 다수 정답 묶음, 정답 묶음마다 다수 예측 묶음
    major_truth = {cid: Counter(by_id[m].get("cluster_id") for m in ms if m in by_id).most_common(1)[0][0]
                   for cid, ms in members.items()}
    pred_of = defaultdict(Counter)
    for tid, t in by_id.items():
        if t.get("cluster_id") and results.get(tid, {}).get("cluster_id"):
            pred_of[t["cluster_id"]][results[tid]["cluster_id"]] += 1
    major_pred = {cid: c.most_common(1)[0][0] for cid, c in pred_of.items()}

    rows = []

    def add(tid: str, kind: str, t: dict, r: dict) -> None:
        rows.append({"id": tid, "kind": kind, "truth_category": t.get("category"), "truth_cluster": t.get("cluster_id"),
                     "truth_clause": t.get("policy_clause"), "category": r.get("category"), "clause": r.get("policy_clause"),
                     "confidence": r.get("confidence"), "route": r.get("route"), "cluster": r.get("cluster_id"),
                     "conformal": (r.get("conformal") or {}).get("status")})

    for tid, t in by_id.items():
        r = results.get(tid, {})
        if r.get("category") != t.get("category"):
            add(tid, "분류 오류", t, r)
        if t.get("category") == "billing" and r.get("cluster_id"):
            add(tid, "결제 유출", t, r)
        if t.get("category") == "security" and r.get("route") != "security_review":
            add(tid, "보안 누락", t, r)
        pred, true = r.get("cluster_id"), t.get("cluster_id")
        if pred and major_truth.get(pred) != true:
            add(tid, "잘못 묶음" if true or major_truth.get(pred) else "배경끼리 묶음(정답 불확실)", t, r)
        if true and len([x for x in by_id.values() if x.get("cluster_id") == true]) > 1 and pred != major_pred.get(true):
            add(tid, "못 묶음", t, r)
        if r.get("route") == "review_queue" and t.get("category") in ("spam", "request", "incident") \
                and not str(t.get("policy_clause") or "").startswith("P2"):
            add(tid, "검토 큐로 기권", t, r)

    found = {}
    for cluster in run["clusters"]:
        if cluster["type"] == "abuse_campaign":
            major = Counter(by_id[m].get("cluster_id") for m in cluster["members"] if m in by_id).most_common(1)
            for post in cluster["unreported"]:
                found[post] = major[0][0] if major else None
    for p in pool_truth:
        empty = {"category": None, "cluster_id": found.get(p["ticket_id"])}
        if p.get("cluster_type") == "abuse_campaign" and found.get(p["ticket_id"]) != p["cluster_id"]:
            add(p["ticket_id"], "미신고 누락", p, empty)
        elif p["ticket_id"] in found and p.get("cluster_id") != found[p["ticket_id"]]:
            add(p["ticket_id"], "미신고 오탐", p, empty)
    return rows


def failures_markdown(rows: list[dict], title: str) -> str:
    kinds = Counter(r["kind"] for r in rows)
    lines = [f"# 실패 사례 목록: {title}", "",
             "본문은 넣지 않았습니다. 원인을 보려면 건 ID로 원본을 찾습니다. 이 목록을 보고 규칙·프롬프트를 고치지 않습니다.", "",
             "| 실패 종류 | 건수 |", "|---|---|"]
    lines += [f"| {k} | {n} |" for k, n in kinds.most_common()]
    lines += ["", "| 건 ID | 실패 종류 | 정답 분류 | 정답 묶음 | 정답 조항 | 결과 분류 | 결과 조항 | 확신도 | 경로 | 결과 묶음 | 통계 검증 |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    cell = lambda v: "" if v is None else str(v)  # noqa: E731
    for r in sorted(rows, key=lambda r: (r["kind"], r["id"])):
        lines.append("| " + " | ".join(cell(r[k]) for k in ("id", "kind", "truth_category", "truth_cluster", "truth_clause",
                                                            "category", "clause", "confidence", "route", "cluster",
                                                            "conformal")) + " |")
    return "\n".join(lines) + "\n"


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
    parser.add_argument("--failures", type=Path, help="실패 사례 목록(.md)을 쓸 경로. 화면에는 건수만 출력")
    parser.add_argument("--after-freeze", action="store_true", help="시험지 실패 목록 허용 (기능 동결 뒤에만)")
    args = parser.parse_args()
    golden = "golden" in args.truth.parts
    if args.show_errors and golden:
        raise SystemExit("시험지의 틀린 사례는 화면에 출력하지 않습니다. 동결 뒤 --failures --after-freeze를 씁니다.")
    if args.failures and golden and not args.after_freeze:
        raise SystemExit("시험지 실패 목록은 기능 동결 뒤에만 만듭니다 (--after-freeze).")
    run = json.loads(args.run.read_text(encoding="utf-8"))
    truth, pool = read_jsonl(args.truth), read_jsonl(args.pool) if args.pool else []
    result = evaluate(run, truth, pool)
    print(json.dumps(result["metrics"], ensure_ascii=False, indent=2))
    if args.show_errors:
        print(json.dumps(result["errors"], ensure_ascii=False, indent=2))
    if args.failures:
        rows = failures(run, truth, pool)
        args.failures.parent.mkdir(parents=True, exist_ok=True)
        args.failures.write_text(failures_markdown(rows, args.run.stem), encoding="utf-8")
        print(json.dumps({"failures": str(args.failures), "count": len(rows),
                          "by_kind": dict(Counter(r["kind"] for r in rows))}, ensure_ascii=False))


if __name__ == "__main__":
    main()
