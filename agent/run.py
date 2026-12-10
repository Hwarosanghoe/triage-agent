"""묶음 트리아지 실행.

    python -m agent.run --batch data/dev/tickets.jsonl --pool data/dev/posts.jsonl              # 규칙 모드 (AI 안 부름)
    python -m agent.run --batch data/sample/tickets.jsonl --pool data/sample/posts.jsonl --mode gemini

결과는 logs/runs/<이름>-<모드>.json(전체)과 .md(아침 브리핑)로 씁니다. 마스킹된 값만 들어갑니다.
입력 파일에서 에이전트가 읽는 필드는 ticket_id, channel, subject, body, created_at뿐입니다.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import timedelta
from pathlib import Path

from .batch import AGENT_FIELDS, Batch, parse_time
from .conformal import calibration_path, load_verifier
from .graph import build_graph
from .judges import GeminiJudge, RuleJudge, jaccard, words
from .markers import KIND_LABELS, label, pseudonym_key
from .nodes.decide_action import decide_action
from .nodes.draft_message import draft_message
from .nodes.find_unreported import find_unreported
from .nodes.route_queue import route_queue
from .policy import policy_version
from .rules import INCIDENT_WINDOW_HOURS, PSEUDONYM_SHOW_LEN, RELATED_WINDOW_HOURS

ROOT = Path(__file__).resolve().parents[1]


def read_jsonl(path: Path) -> list[dict]:
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    return [{k: row.get(k) for k in AGENT_FIELDS} for row in rows]   # 정답 필드는 읽자마자 버림


def run_batch(tickets: list[dict], posts: list[dict], key: str, judge=None, embed: bool = False,
              verifier=None) -> Batch:
    batch = Batch(key=key, judge=judge or RuleJudge(), verifier=verifier)
    batch.index_pool(posts)
    graph = build_graph()
    config = {"configurable": {"batch": batch}}
    ordered = sorted(tickets, key=lambda t: (t["created_at"], t["ticket_id"]))
    if embed:
        from .markers import preprocess
        prepared = [preprocess(t, key, batch.allow) for t in ordered]
        everything = prepared + list(batch.pool.values())
        vectors = batch.judge.llm.embed([p.text for p in everything], purpose="retrieve")
        batch.vectors = {p.ticket_id: v for p, v in zip(everything, vectors)}
    for item in ordered:
        batch.inbox[item["ticket_id"]] = item
        graph.invoke({"ticket_id": item["ticket_id"], "reasons": [], "judge_log": []}, config)
    finalize(batch)
    return batch


def link_related(batch: Batch) -> None:
    """배치 끝에 한 번: 결제 건을 같은 시간대(±2시간)이고 오류 코드나 내용이 겹치는 장애 묶음과 연결만 합니다."""
    window = timedelta(hours=RELATED_WINDOW_HOURS)
    incidents = [c for c in batch.clusters.values() if c.type == "incident"]
    for ticket_id, record in batch.results.items():
        if not record.get("billing"):
            continue
        ticket = batch.tickets[ticket_id]
        moment = parse_time(ticket.created_at)
        codes = {m.value for m in ticket.kinds("error_code")}
        best = None
        for cluster in incidents:
            times = [parse_time(batch.tickets[m].created_at) for m in cluster.members]
            if not (min(times) - window <= moment <= max(times) + window):
                continue
            cluster_codes = {m.value for t in cluster.members for m in batch.tickets[t].kinds("error_code")}
            overlap = max(jaccard(words(ticket.text), words(batch.tickets[m].text)) for m in cluster.members)
            if codes & cluster_codes or overlap >= 0.15:
                score = (1 if codes & cluster_codes else 0) + overlap
                if best is None or score > best[0]:
                    best = (score, cluster.id, sorted(codes & cluster_codes))
        if best:
            record["related_cluster_id"] = best[1]
            record["related_reason"] = ("같은 오류 코드 " + ", ".join(best[2])) if best[2] else "같은 시간대, 내용 겹침"


def merge_incidents(batch: Batch) -> None:
    """배치 끝 규칙 합치기: 같은 오류 코드를 공유하고 시간 범위가 INCIDENT_WINDOW_HOURS 안에서 겹치는 장애 묶음은 하나로 합칩니다.
    오류 코드는 허용 목록(원문 유지) 흔적이라 개인정보가 아니고, 같은 코드는 같은 장애의 강한 근거입니다. AI를 부르지 않습니다."""
    window = timedelta(hours=INCIDENT_WINDOW_HOURS)
    changed = True
    while changed:
        changed = False
        incidents = sorted((c for c in batch.clusters.values() if c.type == "incident"), key=lambda c: c.id)
        for i, a in enumerate(incidents):
            codes_a = {m.value for t in a.members for m in batch.tickets[t].kinds("error_code")}
            times_a = [parse_time(batch.tickets[t].created_at) for t in a.members]
            for b in incidents[i + 1:]:
                shared = codes_a & {m.value for t in b.members for m in batch.tickets[t].kinds("error_code")}
                if not shared:
                    continue
                times_b = [parse_time(batch.tickets[t].created_at) for t in b.members]
                if min(times_b) - max(times_a) > window or min(times_a) - max(times_b) > window:
                    continue
                batch.merge(a, b)
                a.evidence.append({"ticket": None, "by": "rule", "with": b.id, "markers": sorted(shared), "quote": "",
                                   "reason": f"{b.id} 묶음과 같은 오류 코드를 공유해 합침"})
                changed = True
                break
            if changed:
                break


def finalize(batch: Batch) -> None:
    """배치 끝 마무리: 나중에 묶인 건의 묶음 ID, 묶음 단위 미신고·우선순위·행동을 최신 구성으로 다시 계산."""
    config = {"configurable": {"batch": batch}}
    merge_incidents(batch)
    for ticket_id, record in batch.results.items():
        record["cluster_id"] = batch.cluster_of.get(ticket_id)
    for cluster in batch.clusters.values():
        category = {"incident": "incident", "abuse_campaign": "spam", "repeat": "request"}[cluster.type]
        state = {"cluster_id": cluster.id, "ticket_id": cluster.members[-1], "category": category}
        find_unreported(state, config)
        route_queue(state, config)
        decide_action(state, config)
        draft_message(state, config)
        if batch.judge.name != "rule" and cluster.type in ("incident", "repeat"):
            text = batch.judge.draft(cluster.type, [batch.tickets[m] for m in cluster.members])
            if text:
                cluster.draft, cluster.draft_by = text, "ai"
        for member in cluster.members:
            batch.results[member].update(queue=cluster.queue, priority=cluster.priority, action=cluster.action,
                                         approval=cluster.approval)
    link_related(batch)


# ── 결과 쓰기 ─────────────────────────────────────────

def _marker_view(markers) -> list[str]:
    return [label(m.kind, m.pid) if m.pid else f"{KIND_LABELS[m.kind]}:{m.value}" for m in markers]


def to_json(batch: Batch, meta: dict) -> dict:
    tickets = []
    for ticket_id, record in batch.results.items():
        t = batch.tickets[ticket_id]
        tickets.append({"ticket_id": ticket_id, "created_at": t.created_at, "subject": t.subject, "body": t.body,
                        "markers": _marker_view(t.markers), **record})
    clusters = []
    for c in batch.clusters.values():
        clusters.append({"id": c.id, "type": c.type, "size": c.size, "members": c.members, "unreported": c.unreported,
                         "priority": c.priority, "queue": c.queue, "action": c.action, "approval": c.approval,
                         "random_checks": c.random_checks, "warnings": c.warnings, "draft": c.draft, "draft_by": c.draft_by,
                         "evidence": c.evidence, "unreported_evidence": c.unreported_evidence})
    posts = {pid: {"subject": batch.pool[pid].subject, "body": batch.pool[pid].body}
             for c in batch.clusters.values() for pid in c.unreported}
    return {"meta": meta, "clusters": clusters, "tickets": tickets, "unreported_posts": posts}


TYPE_KO = {"incident": "장애 묶음", "abuse_campaign": "어뷰징 캠페인 묶음", "repeat": "반복 문의 묶음"}


def to_brief(batch: Batch, meta: dict) -> str:
    results = batch.results
    singles = [t for t, r in results.items() if not r.get("cluster_id")]
    routes = Counter(r["route"] if not r.get("cluster_id") else "cluster" for r in results.values())
    decisions = len(batch.clusters) + len([t for t in singles if results[t]["route"] != "cluster"])
    gate = {"on": "켬", "off": "끔", "no_calibration": "기준선 없음(건너뜀)"}.get(meta.get("conformal", {}).get("status"), "-")
    lines = [f"# 아침 브리핑 ({meta['name']}, {meta['mode']} 모드, 정책 버전 {meta.get('policy_version', '-')}, 통계 검증 {gate})", "",
             f"밤사이 들어온 {len(results)}건 → 묶음 {len(batch.clusters)}개 + 개별 {len(singles)}건. "
             f"**오늘 승인할 결정: {decisions}번** (묶음 {len(batch.clusters)}, 보안 {routes['security_review']}, "
             f"결제·계정 {routes['single_review']}, 검토 큐 {routes['review_queue']})", ""]
    order = {"high": 0, "medium": 1, "low": 2}
    for c in sorted(batch.clusters.values(), key=lambda c: (order.get(c.priority, 3), -c.size)):
        extra = f", 미신고 {len(c.unreported)}건 추가 발견" if c.unreported else ""
        lines.append(f"## {c.id} {TYPE_KO[c.type]} {c.size}건 ({c.priority}){extra}")
        lines.append(f"- 제안: {c.action} / 승인: {', '.join(c.approval)}")
        if c.random_checks:
            lines.append(f"- 승인 전 열어 볼 무작위 {len(c.random_checks)}건: {', '.join(c.random_checks)}")
        for w in c.warnings:
            lines.append(f"- ⚠ {w}")
        for m in c.members[:3]:
            lines.append(f"  - {m}: {batch.tickets[m].subject or batch.tickets[m].body[:60]}")
        if c.draft:
            lines.append(f"- 초안({c.draft_by}): {c.draft}")
        lines.append("")
    for route, title in (("security_review", "보안 확인"), ("single_review", "결제·계정 개별 검토"), ("review_queue", "검토 큐")):
        items = [t for t in singles if results[t]["route"] == route]
        if not items:
            continue
        lines.append(f"## {title} {len(items)}건")
        for t in items:
            r = results[t]
            related = f" → 관련 묶음 {r['related_cluster_id']} ({r['related_reason']})" if r.get("related_cluster_id") else ""
            lines.append(f"- {t}: {batch.tickets[t].subject or batch.tickets[t].body[:60]} — {'; '.join(r['reasons'])}{related}")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description="묶음 트리아지 실행")
    parser.add_argument("--batch", type=Path, required=True)
    parser.add_argument("--pool", type=Path)
    parser.add_argument("--mode", choices=["rule", "gemini"], default="rule")
    parser.add_argument("--name")
    parser.add_argument("--out", type=Path, default=ROOT / "logs" / "runs")
    parser.add_argument("--no-conformal", action="store_true", help="통계 검증(Gate 2)을 끄고 실행 (켠 것과 비교용)")
    args = parser.parse_args()
    for path in (args.batch, args.pool):
        if path and "golden" in Path(path).parts:
            raise SystemExit("시험지(golden)는 평가 스크립트(scripts/eval)로만 돌립니다.")
    tickets = read_jsonl(args.batch)
    posts = read_jsonl(args.pool) if args.pool else []
    judge = GeminiJudge() if args.mode == "gemini" else RuleJudge()
    usage_before = judge.llm.usage_today() if args.mode == "gemini" else 0
    version = policy_version(judge.policy_path)
    verifier = None if args.no_conformal else load_verifier(version, args.mode)
    conformal = ({"status": "off"} if args.no_conformal else
                 {"status": "no_calibration", "expected": str(calibration_path(version, args.mode).relative_to(ROOT))}
                 if verifier is None else
                 {"status": "on", "alpha": verifier.alpha, "counts": {k: len(v) for k, v in verifier.scores.items()},
                  "built_from": verifier.meta.get("built_from")})
    batch = run_batch(tickets, posts, pseudonym_key(), judge, embed=args.mode == "gemini", verifier=verifier)
    name = args.name or args.batch.parent.name
    meta = {"name": name, "mode": args.mode, "batch": str(args.batch), "pool": str(args.pool) if args.pool else None,
            "tickets": len(tickets), "posts": len(posts), "pseudonym_show": PSEUDONYM_SHOW_LEN,
            "policy_version": version, "conformal": conformal,
            "ai_calls": (judge.llm.usage_today() - usage_before) if args.mode == "gemini" else 0}
    args.out.mkdir(parents=True, exist_ok=True)
    stem = args.out / f"{name}-{args.mode}"
    stem.with_suffix(".json").write_text(json.dumps(to_json(batch, meta), ensure_ascii=False, indent=2), encoding="utf-8")
    brief = to_brief(batch, meta)
    stem.with_suffix(".md").write_text(brief, encoding="utf-8")
    print(brief.split("\n\n")[1])
    print(f"결과: {stem}.json, {stem}.md (AI 호출 {meta['ai_calls']}회, 정책 버전 {meta['policy_version']}, "
          f"통계 검증 {conformal['status']})")


if __name__ == "__main__":
    main()
