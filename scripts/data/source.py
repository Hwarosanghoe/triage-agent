"""원천 데이터 읽기, 정리, 중복 제거, 분리.

원천(`data/raw/report_data/`)은 읽기만 합니다. 여기서 만든 것은 모두 메모리 위의 복사본입니다.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
from dataclasses import dataclass, field
from pathlib import Path

# ── 정리 ──────────────────────────────────────────────

_HEADER_LINE = re.compile(r"^\s*(?:subject|from|to|cc|bcc|date|reply-to|x-[\w-]+)\s*:.*$", re.I | re.M)
_GERMAN = re.compile(r"\b(?:der|die|das|und|ich|nicht|bitte|wir|Sie|mit|für|ist)\b")


def clean_text(text: str | None) -> str:
    """원천 글자 그대로의 `\\n`을 줄바꿈으로 바꾸고 공백을 정리합니다."""
    if not text:
        return ""
    text = text.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\t", " ")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def to_post(text: str, limit: int = 600) -> str:
    """스팸 메일을 게시글 형식으로: 메일 헤더 줄과 서명 아래를 지우고 길이를 줄입니다."""
    text = _HEADER_LINE.sub("", text)
    text = re.split(r"\n--\s*\n", text, maxsplit=1)[0]
    text = clean_text(text)
    if len(text) > limit:
        cut = text.rfind(" ", 0, limit)
        text = text[: cut if cut > limit // 2 else limit].rstrip()
    return text


def is_english(subject: str, body: str) -> bool:
    return len(_GERMAN.findall(subject + " " + body)) < 3


def dedupe_key(subject: str, body: str) -> str:
    joined = re.sub(r"\s+", " ", (subject + "\n" + body).lower()).strip()
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


# ── 원천 레코드 ────────────────────────────────────────

@dataclass
class Raw:
    source_id: str
    subject: str
    body: str
    label: str
    type: str | None = None
    queue: str | None = None
    priority: str | None = None
    tags: list | None = None
    answer: str | None = None
    key: str = field(default="", repr=False)


def _load_json(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_tickets(path: Path, spam: bool) -> tuple[list[Raw], dict]:
    """정리 → 빈 본문·영어 아닌 건 제외 → 중복 제거. 통계도 돌려줍니다."""
    rows = _load_json(path)
    stats = {"raw": len(rows), "empty_body": 0, "non_english": 0, "duplicate": 0}
    seen: set[str] = set()
    out: list[Raw] = []
    for row in sorted(rows, key=lambda r: r["ticket_id"]):
        subject = clean_text(row.get("subject"))
        body = clean_text(row.get("body"))
        if spam:
            body = to_post(body)
        if len(body) < 20:
            stats["empty_body"] += 1
            continue
        if not is_english(subject, body):
            stats["non_english"] += 1
            continue
        key = dedupe_key(subject, body)
        if key in seen:
            stats["duplicate"] += 1
            continue
        seen.add(key)
        out.append(Raw(
            source_id=row["ticket_id"], subject=subject, body=body, label=row.get("label") or ("spam" if spam else "normal"),
            type=row.get("type"), queue=row.get("queue"), priority=row.get("priority"), tags=row.get("tags"),
            answer=clean_text(row.get("ground_truth_answer")) or None, key=key,
        ))
    stats["kept"] = len(out)
    return out, stats


def split(items: list, rng: random.Random, sizes: dict[str, int]) -> dict[str, list]:
    """섞은 뒤 앞에서부터 잘라 겹치지 않게 나눕니다. 남은 건은 'rest'."""
    items = list(items)
    rng.shuffle(items)
    out, start = {}, 0
    for name, size in sizes.items():
        if start + size > len(items):
            raise ValueError(f"원천이 부족합니다: {name}에 {size}건 필요, 남은 건 {len(items) - start}")
        out[name] = items[start:start + size]
        start += size
    out["rest"] = items[start:]
    return out


# ── 정상 문의의 정답 분류 ──────────────────────────────

def category_of(raw: Raw) -> str:
    if raw.queue == "Billing and Payments":
        return "billing"
    if raw.type in ("Incident", "Problem"):
        return "incident"
    return "request"


def shingles(text: str, n: int = 3) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {" ".join(words[i:i + n]) for i in range(max(0, len(words) - n + 1))}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def pick_distinct(pool: list[Raw], count: int, exclude: re.Pattern | None = None, limit: float = 0.35) -> list[Raw]:
    """배경 문의끼리 거의 같은 글이 들어가지 않게 고릅니다.

    배경 건은 정답이 '단독'이므로, 서로 비슷하면 에이전트가 묶어도 오답이 됩니다.
    심은 묶음과 주제가 겹치는 글(exclude)도 뺍니다.
    """
    chosen: list[Raw] = []
    chosen_sh: list[set] = []
    for raw in pool:
        if len(chosen) == count:
            break
        text = raw.subject + " " + raw.body
        if exclude and exclude.search(text):
            continue
        sh = shingles(text)
        if any(jaccard(sh, other) > limit for other in chosen_sh):
            continue
        chosen.append(raw)
        chosen_sh.append(sh)
    if len(chosen) < count:
        raise ValueError(f"배경 문의가 부족합니다: {count}건 필요, {len(chosen)}건 고름")
    return chosen
