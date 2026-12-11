"""어댑터(scripts/data) 테스트. 실제 원천 데이터 없이 작은 가짜 원천으로 돌립니다."""
from __future__ import annotations

import json
import random
import re
from datetime import timedelta
from pathlib import Path

import pytest

from scripts.data import build as adapter
from scripts.data.plant import parse_time
from scripts.data.source import clean_text, dedupe_key

ROOT = Path(__file__).resolve().parents[1]
WORDS = ("alpha bravo delta echo golf hotel india juliet kilo lima metro nova oscar polar quartz radar sierra tango "
         "ultra vector whisky xenon yankee zulu amber birch cedar dune ember fjord grove harbor iris jade knoll "
         "lagoon maple nectar opal pine quill ridge slate tundra umber vale willow yarrow zephyr").split()
THEME_WORDS = {"pharma": "cheap viagra pills no prescription", "finance": "mortgage refinance stock invest now",
               "software": "cheap software windows office photoshop"}
SIZES = {"background": {"dev": 10, "golden": 12}, "pool_background": {"dev": 3, "golden": 3},
         "single_spam": {"dev": 3, "golden": 3}, "pool_single_spam": {"dev": 1, "golden": 1},
         "parts": {"golden": 60, "dev": 50}}


def _words(rng: random.Random, n: int) -> str:
    return " ".join(rng.choice(WORDS) for _ in range(n))


def make_raw(root: Path) -> Path:
    rng = random.Random(1)
    raw = root / "report_data"
    (raw / "dataset").mkdir(parents=True)
    types = ["Incident", "Request", "Problem", "Change"]
    queues = ["Technical Support", "Customer Service", "Billing and Payments", "Product Support"]
    normal = []
    for i in range(1, 181):
        normal.append({"ticket_id": f"TCK-NORM-{i:05d}", "subject": None if i % 7 == 0 else _words(rng, 3),
                       "body": _words(rng, 25) + "\\n\\nThanks", "type": types[i % 4], "queue": queues[i % 4],
                       "priority": "medium", "tags": ["x"], "label": "normal", "ground_truth_answer": "answer " + _words(rng, 5)})
    normal.append(dict(normal[0], ticket_id="TCK-NORM-99999"))  # 완전히 같은 글 (중복 제거 대상)
    spam = []
    i = 0
    for theme, words in THEME_WORDS.items():
        for _ in range(60):
            i += 1
            spam.append({"ticket_id": f"TCK-SPAM-{i:05d}", "subject": words.split()[0] + " deal " + _words(rng, 2),
                         "body": words + " " + _words(rng, 30), "type": "Spam/Abuse", "queue": "Abuse Filter",
                         "priority": "low", "tags": [], "label": "spam", "ground_truth_answer": None})
    for _ in range(6):
        i += 1
        spam.append({"ticket_id": f"TCK-SPAM-{i:05d}", "subject": "account notice", "label": "spam",
                     "body": "please verify your password at our page " + _words(rng, 10), "type": "Spam/Abuse"})
    (raw / "dataset" / "normal_tickets.json").write_text(json.dumps(normal), encoding="utf-8")
    (raw / "dataset" / "spam_tickets.json").write_text(json.dumps(spam), encoding="utf-8")
    (raw / "data" / "dev").mkdir(parents=True)
    (raw / "data" / "post_pool").mkdir(parents=True)
    sample = [
        {"ticket_id": "TCK-INC-001", "channel": "queue", "subject": "Login down", "body": "ERR-50213 on login",
         "created_at": "2026-12-09T09:11:00Z", "label": "normal", "source": "ticket", "cluster_id": "INC-01",
         "cluster_type": "incident", "related_cluster_id": None, "planted_markers": {"error_code": "ERR-50213"},
         "obfuscation": [], "reported": True, "type": "Incident", "queue": "Technical Support", "priority": "high",
         "ground_truth_answer": None},
        {"ticket_id": "TCK-NORM-001", "channel": "queue", "subject": "Account Disruption", "body": "Portal offline\\nCannot log in",
         "created_at": "2026-12-09T10:01:00Z", "label": "normal", "source": "ticket", "cluster_id": None,
         "cluster_type": None, "related_cluster_id": None, "planted_markers": {}, "obfuscation": [], "reported": True,
         "type": "Incident", "queue": "Technical Support", "priority": "high", "ground_truth_answer": None},
    ]
    (raw / "data" / "dev" / "sample_batch.jsonl").write_text("".join(json.dumps(r) + "\n" for r in sample), encoding="utf-8")
    (raw / "data" / "post_pool" / "posts.jsonl").write_text("", encoding="utf-8")
    return raw


def run(tmp: Path, name: str = "out") -> tuple[dict, Path]:
    raw = tmp / "raw" / "report_data" if (tmp / "raw" / "report_data").exists() else make_raw(tmp / "raw")
    out = tmp / name
    out.mkdir()
    (out / "label_overrides.json").write_text((ROOT / "data" / "label_overrides.json").read_text(encoding="utf-8"), encoding="utf-8")
    return adapter.build(raw, out, seed=7, sizes=SIZES), out


def load(out: Path, split: str) -> list[dict]:
    rows = []
    for name in ("tickets.jsonl", "posts.jsonl"):
        rows += [json.loads(line) for line in (out / split / name).read_text(encoding="utf-8").splitlines()]
    return rows


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("adapter")
    manifest, out = run(tmp)
    return manifest, out, tmp


def test_clean_text_restores_newlines():
    assert clean_text("Hi,\\n\\nline  two\\n\\n\\n\\nend") == "Hi,\n\nline two\n\nend"
    assert clean_text(None) == ""


def test_same_seed_same_output(built):
    manifest, _, tmp = built
    again, _ = run(tmp, "again")
    assert again["sha256"] == manifest["sha256"]


def test_duplicates_removed_and_splits_do_not_overlap(built):
    manifest, out, _ = built
    assert manifest["cleaning"]["normal"]["duplicate"] == 1
    used = {}
    for split in ("golden", "dev"):
        rows = [r for r in load(out, split) if r["source"] != "planted"]
        used[split] = {r["source_id"] for r in rows}
        keys = {dedupe_key(r["subject"], r["body"]) for r in rows if r["source"] == "ticket"}
        used[split + "_keys"] = keys
    past = [json.loads(line) for line in (out / "past" / "tickets.jsonl").read_text(encoding="utf-8").splitlines()]
    past_ids = {r["ticket_id"] for r in past}
    past_keys = {dedupe_key(r["subject"], r["body"]) for r in past}
    assert not used["golden"] & used["dev"]
    assert not (used["golden"] | used["dev"]) & past_ids
    assert not (used["golden_keys"] | used["dev_keys"]) & past_keys


def test_agent_fields_and_ids_hide_answers(built):
    _, out, _ = built
    for split, prefix in (("golden", "G"), ("dev", "D")):
        rows = load(out, split)
        ids = [r["ticket_id"] for r in rows]
        assert len(ids) == len(set(ids))
        for row in rows:
            assert re.fullmatch(rf"[TP]-{prefix}-\d{{4}}", row["ticket_id"])  # 원천 ID(TCK-SPAM 등)를 쓰지 않음
            assert row["channel"] in ("queue", "post_pool")
            assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", row["created_at"])
            assert isinstance(row["subject"], str) and row["body"]
            assert "\\n" not in row["body"]
        queue = [r for r in rows if r["channel"] == "queue"]
        assert [r["created_at"] for r in queue] == sorted(r["created_at"] for r in queue)


def test_cluster_sizes_cover_big_and_small(built):
    _, out, _ = built
    for split in ("golden", "dev"):
        sizes: dict[str, dict] = {}
        for row in load(out, split):
            if row["cluster_id"]:
                item = sizes.setdefault(row["cluster_id"], {"type": row["cluster_type"], "queue": 0, "post_pool": 0})
                item[row["channel"]] += 1
        incident = [s["queue"] for s in sizes.values() if s["type"] == "incident"]
        campaign = [s for s in sizes.values() if s["type"] == "abuse_campaign"]
        assert any(n >= 10 for n in incident) and any(n < 10 for n in incident)
        totals = [s["queue"] + s["post_pool"] for s in campaign]
        assert any(n >= 10 for n in totals) and any(n < 10 for n in totals)
        assert all(s["queue"] > 0 and s["post_pool"] > 0 for s in campaign)
        assert any(s["type"] == "repeat" for s in sizes.values())


def test_campaign_markers_are_in_text_and_pool_is_unreported(built):
    _, out, _ = built
    for split in ("golden", "dev"):
        for row in load(out, split):
            if row["cluster_type"] != "abuse_campaign":
                continue
            assert row["reported"] is (row["channel"] == "queue")
            flat = re.sub(r"[^a-z0-9]", "", (row["subject"] + row["body"]).lower())
            markers = row["planted_markers"]
            assert markers, row
            if "referral_code" in markers:
                assert markers["referral_code"].split("-")[1].lower() in flat
            if "link" in markers:
                assert markers["link"].split("/")[1].replace("-", "") in flat
            if "contact" in markers:
                value = markers["contact"].split(":")[-1].lstrip("+")
                assert re.sub(r"[^a-z0-9]", "", value.lower())[-7:] in flat


def test_golden_and_dev_use_different_markers(built):
    _, out, _ = built
    values = {}
    for split in ("golden", "dev"):
        values[split] = {v for r in load(out, split) for k, v in r["planted_markers"].items()
                         if k in ("referral_code", "link", "contact", "error_code")}
    assert not values["golden"] & values["dev"]


def test_billing_links_to_incident_within_window(built):
    _, out, _ = built
    for split in ("golden", "dev"):
        rows = load(out, split)
        related = [r for r in rows if r["related_cluster_id"]]
        assert related
        for row in related:
            assert row["category"] == "billing" and row["cluster_id"] is None
            members = [parse_time(r["created_at"]) for r in rows if r["cluster_id"] == row["related_cluster_id"]]
            moment = parse_time(row["created_at"])
            assert min(members) - timedelta(hours=2) <= moment <= max(members) + timedelta(hours=2)


def test_confusers_and_security_are_not_clusters(built):
    _, out, _ = built
    for split in ("golden", "dev"):
        rows = load(out, split)
        confusers = [r for r in rows if r["source_id"] and r["source_id"].startswith("CNF-")]
        assert confusers and all(r["category"] == "request" and r["cluster_id"] is None for r in confusers)
        security = [r for r in rows if r["category"] == "security"]
        assert security and all(r["policy_clause"] == "P3.1" and r["cluster_id"] is None for r in security)


def test_phishing_candidates_listed_and_not_used_as_spam(built):
    _, out, _ = built
    candidates = [json.loads(line) for line in (out / "review" / "phishing_candidates.jsonl").read_text(encoding="utf-8").splitlines()]
    ids = {c["source_id"] for c in candidates}
    assert len(ids) == 6 and all(c["is_phishing"] is None for c in candidates)
    for split in ("golden", "dev"):
        assert not ids & {r["source_id"] for r in load(out, split)}


def test_label_override_applied_to_sample(built):
    manifest, out, _ = built
    assert manifest["label_overrides_applied"] == 2
    rows = [json.loads(line) for line in (out / "sample" / "tickets.jsonl").read_text(encoding="utf-8").splitlines()]
    fixed = next(r for r in rows if r["source_id"] == "TCK-NORM-001")
    assert fixed["cluster_id"] == "INC-01" and fixed["cluster_type"] == "incident"
    assert fixed["body"] == "Portal offline\nCannot log in"
    assert all(r["ticket_id"].startswith("T-S-") for r in rows)


def test_override_stops_when_source_changed():
    rows = [{"source_id": "X", "cluster_id": "INC-09"}]
    override = [{"ticket_id": "X", "source_file": "f", "field": "cluster_id", "from": None, "to": "INC-01"}]
    with pytest.raises(ValueError):
        adapter.apply_overrides(rows, override, "f")
