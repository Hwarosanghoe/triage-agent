"""어댑터: 팀원 데이터 저장소 → 평가·개발용 복사본.

    python -m scripts.data.build                 # 기본: data/raw/report_data → data/
    python -m scripts.data.build --seed 7        # 다른 시드로 (golden-v1 확정 전 실험용)

순서: 정리 → 중복 제거 → (정상) 시험지·개발용·과거 저장소로 겹치지 않게 분리 / (스팸) 시험지·개발용 분리
      → 묶음·흔적 심기 → 정답 보정 → ticket_id 새로 매기기 → 쓰기.
원천은 읽기만 합니다. 같은 시드면 같은 결과가 나옵니다 (시간·환경에 따라 달라지는 값 없음).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import subprocess
from pathlib import Path

from . import plant, specs
from datetime import timedelta

from .source import Raw, category_of, clean_text, jaccard, load_tickets, pick_distinct, shingles, split

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RAW = ROOT / "data" / "raw" / "report_data"
DEFAULT_OUT = ROOT / "data"
DEFAULT_SEED = 20261209

# 정상 문의 원천을 나누는 크기. 배경으로 고르고 남은 건은 버립니다 (과거 저장소에 넣지 않음).
PARTS = {"golden": 900, "dev": 600}
# 과거 저장소에서 시험지·개발용 글과 거의 같은 글을 뺄 때의 기준 (단어 3개 묶음 Jaccard)
PAST_NEAR_DUP = 0.6

PHISHING_HINT = re.compile(
    r"\b(?:password|log ?in|paypal|ebay|verify your|account (?:information|details|verification)|bank account|"
    r"update your (?:account|information|records)|suspend(?:ed)?|confirm your)\b", re.I)

AGENT_FIELDS = ("ticket_id", "channel", "subject", "body", "created_at")


def _git_commit(path: Path) -> str | None:
    try:
        return subprocess.run(["git", "-C", str(path), "rev-parse", "--short", "HEAD"], capture_output=True,
                              text=True, check=True).stdout.strip() or None
    except (OSError, subprocess.CalledProcessError):
        return None


def _write_jsonl(path: Path, rows: list[dict]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    path.write_bytes(text.encode("utf-8"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# ── 정답 보정 ─────────────────────────────────────────

def load_overrides(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def apply_overrides(rows: list[dict], overrides: list[dict], source_file: str) -> int:
    """source_file에 해당하는 보정만 적용. 원천 값이 기록(from)과 다르면 멈춥니다 (원천이 바뀐 것)."""
    by_id = {row["source_id"]: row for row in rows}
    applied = 0
    for item in overrides:
        if item["source_file"] != source_file:
            continue
        row = by_id.get(item["ticket_id"])
        if row is None:
            raise ValueError(f"보정 대상이 없습니다: {item['ticket_id']} ({source_file})")
        if row.get(item["field"]) != item["from"]:
            raise ValueError(f"보정 전 값이 기록과 다릅니다: {item['ticket_id']}.{item['field']} = {row.get(item['field'])!r}, "
                             f"기록 {item['from']!r}. 원천이 바뀌었는지 확인하세요.")
        row[item["field"]] = item["to"]
        applied += 1
    return applied


# ── ticket_id 새로 매기기 ──────────────────────────────

def assign_ids(rows: list[dict], prefix: str) -> list[dict]:
    """접수 시각 순으로 정렬하고 ID를 새로 매깁니다.

    원천 ID(TCK-SPAM-…, TCK-CMP-…)는 정답을 드러내므로 에이전트가 읽는 ticket_id에 쓰지 않습니다.
    원래 ID는 정답 필드 source_id에 남깁니다.
    """
    def order(row):
        return (row["created_at"], hashlib.sha256((row["subject"] + row["body"]).encode("utf-8")).hexdigest())

    queue = sorted((row for row in rows if row["channel"] == "queue"), key=order)
    pool = sorted((row for row in rows if row["channel"] == "post_pool"), key=order)
    for index, row in enumerate(queue, 1):
        row["ticket_id"] = f"T-{prefix}-{index:04d}"
    for index, row in enumerate(pool, 1):
        row["ticket_id"] = f"P-{prefix}-{index:04d}"
    return queue + pool


# ── 세트 하나 만들기 ───────────────────────────────────

def build_split(name: str, rng: random.Random, normal_part: list[Raw], spam_part: list[Raw], phishing_ids: set[str],
                sizes: dict) -> list[dict]:
    clock = plant.Clock(name, rng)
    rows, spans = plant.incidents(name, rng, clock)
    rows += plant.billing_related(name, rng, spans)
    rows += plant.repeats(name, rng, clock)
    rows += plant.security(name, rng, clock)
    rows += plant.confusers(name, clock)

    # 스팸: 피싱 후보(사람 확인 전)는 캠페인·단발 스팸 재료에서 뺍니다.
    usable = [raw for raw in spam_part if raw.source_id not in phishing_ids]
    by_theme: dict[str, list[Raw]] = {theme: [] for theme in specs.THEMES}
    for raw in usable:
        theme = plant.theme_of(raw)
        if theme:
            by_theme[theme].append(raw)
    rows += plant.campaigns(name, rng, clock, by_theme)
    used = {row["source_id"] for row in rows}
    rest_spam = [raw for raw in usable if raw.source_id not in used]
    n_single, n_pool_single = sizes["single_spam"][name], sizes["pool_single_spam"][name]
    if len(rest_spam) < n_single + n_pool_single:
        raise ValueError(f"{name}: 단발 스팸 재료가 부족합니다")
    rows += plant.single_spam(rest_spam[:n_single], clock)
    rows += plant.single_spam(rest_spam[n_single:n_single + n_pool_single], clock, channel="post_pool")

    # 정상 배경: 심은 묶음과 주제가 겹치는 글, 서로 거의 같은 글은 뺍니다.
    exclude = "|".join(spec["exclude"] for spec in specs.INCIDENTS[name] + specs.REPEATS[name])
    exclude += r"|WINTER2026|HELLO2026"
    picked = pick_distinct(normal_part, sizes["background"][name] + sizes["pool_background"][name], re.compile(exclude, re.I))
    rows += plant.background(picked[: sizes["background"][name]], clock)
    rows += plant.background(picked[sizes["background"][name]:], clock, channel="post_pool")
    return rows


def default_sizes() -> dict:
    return {"background": dict(specs.BACKGROUND), "pool_background": dict(specs.POOL_BACKGROUND),
            "single_spam": dict(specs.SINGLE_SPAM), "pool_single_spam": dict(specs.POOL_SINGLE_SPAM),
            "parts": dict(PARTS)}


def build(raw_dir: Path = DEFAULT_RAW, out_dir: Path = DEFAULT_OUT, seed: int = DEFAULT_SEED,
          sizes: dict | None = None, write_past: bool = True) -> dict:
    sizes = {**default_sizes(), **(sizes or {})}
    rng = random.Random(seed)
    normal, normal_stats = load_tickets(raw_dir / "dataset" / "normal_tickets.json", spam=False)
    spam, spam_stats = load_tickets(raw_dir / "dataset" / "spam_tickets.json", spam=True)

    # 1) 분리: 중복 제거 뒤, 겹치지 않게
    normal_parts = split(normal, random.Random(rng.random()), sizes["parts"])
    half = len(spam) // 2
    spam_parts = split(spam, random.Random(rng.random()), {"golden": half, "dev": len(spam) - half})

    # 2) 피싱 후보: 사람이 확인할 목록. 확인 결과(phishing_labels.json)가 있으면 반영
    review_dir = out_dir / "review"
    labels_path = review_dir / "phishing_labels.json"
    labels = json.loads(labels_path.read_text(encoding="utf-8")) if labels_path.exists() else {}
    candidates = [raw for raw in spam if PHISHING_HINT.search(raw.subject + " " + raw.body)]
    phishing_ids = {raw.source_id for raw in candidates if labels.get(raw.source_id) is not False}
    split_of = {raw.source_id: name for name in ("golden", "dev") for raw in spam_parts[name]}

    # 3) 세트별 심기
    outputs, manifest_sets = {}, {}
    for name, prefix in (("dev", "D"), ("golden", "G")):
        split_rng = random.Random(f"{seed}-{name}")
        rows = build_split(name, split_rng, normal_parts[name], spam_parts[name], phishing_ids, sizes)
        # 사람이 피싱으로 확인한 원천 스팸은 보안 건으로 추가
        clock = plant.Clock(name, split_rng)
        for raw in candidates:
            if labels.get(raw.source_id) is True and split_of.get(raw.source_id) == name:
                rows.append(plant.record(subject=raw.subject, body=raw.body, created_at=clock.anytime(), label="spam",
                                         category="security", policy_clause="P3.1", source="spam_email", raw=raw))
        rows = assign_ids(rows, prefix)
        outputs[name] = rows

    # 4) 과거 문의 저장소: 시험지·개발용에 쓰지 않은 정상 문의. 거의 같은 글도 뺍니다 (누수 방지)
    used_normal = [row for rows in outputs.values() for row in rows if row["source"] == "ticket"]
    used_sh = [shingles(row["subject"] + " " + row["body"]) for row in used_normal]
    past, near = [], 0
    past_clock = random.Random(f"{seed}-past")
    start = plant.parse_time(specs.NIGHT["dev"])
    for raw in normal_parts["rest"]:
        sh = shingles(raw.subject + " " + raw.body)
        if any(jaccard(sh, other) > PAST_NEAR_DUP for other in used_sh):
            near += 1
            continue
        created = plant.fmt_time(start - timedelta(days=past_clock.uniform(1, 90)))
        past.append({"ticket_id": raw.source_id, "channel": "past", "subject": raw.subject, "body": raw.body,
                     "created_at": created, "past_type": raw.type, "past_queue": raw.queue, "past_answer": raw.answer})
    past.sort(key=lambda row: (row["created_at"], row["ticket_id"]))

    # 5) 팀원 시연 샘플 15건: 정답 보정을 적용하고 같은 형식으로
    overrides = load_overrides(out_dir / "label_overrides.json")
    sample_rows, applied = [], 0
    sample_files = [("data/dev/sample_batch.jsonl", raw_dir / "data" / "dev" / "sample_batch.jsonl"),
                    ("data/post_pool/posts.jsonl", raw_dir / "data" / "post_pool" / "posts.jsonl")]
    for rel, path in sample_files:
        if not path.exists():
            continue
        rows = []
        for item in _read_jsonl(path):
            item = dict(item)
            item["source_id"] = item.pop("ticket_id")
            item["subject"] = clean_text(item.get("subject"))
            item["body"] = clean_text(item.get("body"))
            rows.append(item)
        applied += apply_overrides(rows, overrides, rel)
        for item in rows:
            raw = Raw(source_id=item["source_id"], subject=item["subject"], body=item["body"], label=item["label"],
                      type=item.get("type"), queue=item.get("queue"))
            category = "spam" if item["label"] == "spam" else category_of(raw)
            row = plant.record(channel=item["channel"], subject=item["subject"], body=item["body"],
                               created_at=item["created_at"], label=item["label"], category=category,
                               source=item.get("source") or "ticket", source_id=item["source_id"],
                               cluster_id=item.get("cluster_id"), cluster_type=item.get("cluster_type"),
                               related_cluster_id=item.get("related_cluster_id"),
                               planted_markers=item.get("planted_markers"), obfuscation=item.get("obfuscation"),
                               reported=item.get("reported", item["channel"] == "queue"))
            row.update(type=item.get("type"), queue=item.get("queue"), priority=item.get("priority"),
                       ground_truth_answer=item.get("ground_truth_answer"))
            sample_rows.append(row)
    sample_rows = assign_ids(sample_rows, "S")

    # 6) 쓰기
    hashes = {}
    for name, rows in outputs.items():
        hashes[f"{name}/tickets.jsonl"] = _write_jsonl(out_dir / name / "tickets.jsonl", [r for r in rows if r["channel"] == "queue"])
        hashes[f"{name}/posts.jsonl"] = _write_jsonl(out_dir / name / "posts.jsonl", [r for r in rows if r["channel"] == "post_pool"])
        manifest_sets[name] = summarize(rows)
    if sample_rows:
        hashes["sample/tickets.jsonl"] = _write_jsonl(out_dir / "sample" / "tickets.jsonl", [r for r in sample_rows if r["channel"] == "queue"])
        hashes["sample/posts.jsonl"] = _write_jsonl(out_dir / "sample" / "posts.jsonl", [r for r in sample_rows if r["channel"] == "post_pool"])
    if write_past:
        hashes["past/tickets.jsonl"] = _write_jsonl(out_dir / "past" / "tickets.jsonl", past)
    hashes["review/phishing_candidates.jsonl"] = _write_jsonl(review_dir / "phishing_candidates.jsonl", [
        {"source_id": raw.source_id, "split": split_of.get(raw.source_id), "subject": raw.subject, "body": raw.body,
         "is_phishing": labels.get(raw.source_id)} for raw in candidates])

    manifest = {
        "seed": seed, "report_data_commit": _git_commit(raw_dir),
        "cleaning": {"normal": normal_stats, "spam": spam_stats},
        "past": {"count": len(past), "removed_near_duplicates": near},
        "phishing_candidates": {"count": len(candidates), "labeled": len(labels)},
        "label_overrides_applied": applied,
        "sets": manifest_sets, "sha256": hashes,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return manifest


def summarize(rows: list[dict]) -> dict:
    queue = [r for r in rows if r["channel"] == "queue"]
    pool = [r for r in rows if r["channel"] == "post_pool"]
    clusters: dict[str, dict] = {}
    for row in rows:
        if row["cluster_id"]:
            item = clusters.setdefault(row["cluster_id"], {"type": row["cluster_type"], "queue": 0, "post_pool": 0})
            item[row["channel"]] += 1
    categories: dict[str, int] = {}
    for row in queue:
        categories[row["category"]] = categories.get(row["category"], 0) + 1
    return {"queue": len(queue), "post_pool": len(pool), "categories": dict(sorted(categories.items())),
            "clusters": dict(sorted(clusters.items())),
            "related": sorted({r["related_cluster_id"] for r in rows if r["related_cluster_id"]})}


def main() -> None:
    parser = argparse.ArgumentParser(description="팀원 데이터 → 평가·개발용 복사본")
    parser.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()
    if not (args.raw / "dataset").exists():
        raise SystemExit(f"원천 데이터가 없습니다: {args.raw}\n  git clone https://github.com/Hwarosanghoe/report_data data/raw/report_data")
    manifest = build(args.raw, args.out, args.seed)
    print(json.dumps({k: manifest[k] for k in ("seed", "report_data_commit", "cleaning", "past", "phishing_candidates",
                                                "label_overrides_applied", "sets")}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
