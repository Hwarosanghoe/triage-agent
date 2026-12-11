"""정책 변경 재확인 세트 만들기 (README 6절 "정책 변경 재확인 절차").

개발용(data/dev/, data/handmade/dev/)과 직접 쓴 예시(data/recheck/extra_cases.jsonl)에서 고정 시드로 30건을 뽑아
data/recheck/recheck_set.jsonl에 씁니다. 시험지(data/golden/, data/handmade/golden/)는 쓰지 않습니다.

구성: 정상 문의 10(공식 이벤트 코드·공식 연락처·공식 링크 사례 포함), 스팸 8, 결제·계정 5, 피싱 4, 애매한 사례(P2.x) 3.
한 번 정하면 바꾸지 않습니다. 바꿀 때는 DECISION_LOG.md에 기록합니다. 이미 있으면 --force 없이는 덮어쓰지 않습니다.

    python -m scripts.data.make_recheck
"""
from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCES = {"dev": ROOT / "data" / "dev" / "tickets.jsonl", "handmade-dev": ROOT / "data" / "handmade" / "dev" / "tickets.jsonl"}
EXTRA = ROOT / "data" / "recheck" / "extra_cases.jsonl"
OUT = ROOT / "data" / "recheck" / "recheck_set.jsonl"
SEED = 20261211
FIELDS = ("ticket_id", "channel", "subject", "body", "created_at")
OFFICIAL = re.compile(r"hwaro\.example|1588-0000|WINTER2026|HELLO2026", re.I)


def _read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _row(item: dict, group: str, source: str, note: str = "") -> dict:
    row = {k: item.get(k) for k in FIELDS}
    row.update(group=group, category=item.get("category"), policy_clause=item.get("policy_clause"),
               source=source, note=note or item.get("note", ""))
    return row


def build(seed: int = SEED) -> list[dict]:
    rng = random.Random(seed)
    pools = {name: _read(path) for name, path in SOURCES.items()}
    if any("golden" in str(path) for path in SOURCES.values()):
        raise RuntimeError("재확인 세트에 시험지를 쓰면 안 됩니다")

    def pick(source: str, n: int, cond, group: str, note: str = "") -> list[dict]:
        items = sorted((t for t in pools[source] if cond(t)), key=lambda t: t["ticket_id"])
        if len(items) < n:
            raise ValueError(f"{source}에서 {group} 후보가 {n}건보다 적습니다 ({len(items)}건)")
        return [_row(t, group, source, note) for t in rng.sample(items, n)]

    request = lambda t: t["category"] == "request" and not t.get("cluster_id")  # noqa: E731
    rows = []
    # 정상 10: 한국어 공식 흔적 사례 5 + 직접 쓴 공식 링크 사례 2 + 영어 일반 문의 3
    rows += pick("handmade-dev", 5, lambda t: request(t) and OFFICIAL.search(t["subject"] + " " + t["body"]),
                 "normal", "공식 이벤트 코드·공식 연락처를 쓴 정상 문의")
    extra = _read(EXTRA)
    rows += [_row(t, t["group"], "extra") for t in extra if t["group"] == "normal"]
    rows += pick("dev", 3, request, "normal")
    # 스팸 8: 한국어 4 + 영어 4
    rows += pick("handmade-dev", 4, lambda t: t["category"] == "spam", "spam")
    rows += pick("dev", 4, lambda t: t["category"] == "spam", "spam")
    # 결제·계정 5: 한국어 3 + 영어 2
    rows += pick("handmade-dev", 3, lambda t: t["category"] == "billing", "billing")
    rows += pick("dev", 2, lambda t: t["category"] == "billing", "billing")
    # 피싱 4: 한국어 2 + 영어 2
    rows += pick("handmade-dev", 2, lambda t: t["category"] == "security", "phishing")
    rows += pick("dev", 2, lambda t: t["category"] == "security", "phishing")
    # 애매한 사례 3: 개발용에 P2.x 정답이 없어 직접 쓴 예시
    rows += [_row(t, t["group"], "extra") for t in extra if t["group"] == "ambiguous"]
    counts = {g: sum(r["group"] == g for r in rows) for g in ("normal", "spam", "billing", "phishing", "ambiguous")}
    if counts != {"normal": 10, "spam": 8, "billing": 5, "phishing": 4, "ambiguous": 3}:
        raise ValueError(f"구성이 맞지 않습니다: {counts}")
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--force", action="store_true", help="이미 있는 재확인 세트를 덮어씀 (DECISION_LOG에 기록 필요)")
    args = parser.parse_args()
    if OUT.exists() and not args.force:
        raise SystemExit(f"{OUT.relative_to(ROOT)}이 이미 있습니다. 재확인 세트는 고정입니다 (바꾸려면 --force, DECISION_LOG 기록).")
    rows = build()
    OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(json.dumps({"rows": len(rows), "seed": SEED, "out": str(OUT.relative_to(ROOT))}, ensure_ascii=False))


if __name__ == "__main__":
    main()
