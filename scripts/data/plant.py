"""묶음·흔적 심기. 한 세트(dev 또는 golden)의 레코드를 만듭니다.

만든 레코드는 docs/data_schema.md 2절 형식이며, ticket_id는 build.py가 마지막에 새로 매깁니다.
"""
from __future__ import annotations

import random
import re
from datetime import datetime, timedelta, timezone

from . import specs
from .source import Raw, category_of

_CODE_CHARS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


# ── 시간 ──────────────────────────────────────────────

def parse_time(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def fmt_time(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Clock:
    def __init__(self, split: str, rng: random.Random):
        self.start = parse_time(specs.NIGHT[split])
        self.minutes = specs.NIGHT_HOURS * 60
        self.rng = rng

    def at(self, minute: float) -> str:
        return fmt_time(self.start + timedelta(minutes=minute, seconds=self.rng.randrange(60)))

    def anytime(self) -> str:
        return self.at(self.rng.uniform(0, self.minutes - 1))

    def before(self, max_hours: int = 24) -> str:
        return fmt_time(self.start - timedelta(minutes=self.rng.uniform(30, max_hours * 60)))


# ── 레코드 ────────────────────────────────────────────

def record(*, channel="queue", subject, body, created_at, label, category, source, source_id=None,
           policy_clause=None, cluster_id=None, cluster_type=None, related_cluster_id=None,
           planted_markers=None, obfuscation=None, reported=True, raw: Raw | None = None) -> dict:
    return {
        "ticket_id": None, "channel": channel, "subject": subject, "body": body, "created_at": created_at,
        "label": label, "category": category, "policy_clause": policy_clause, "source": source,
        "source_id": source_id or (raw.source_id if raw else None),
        "cluster_id": cluster_id, "cluster_type": cluster_type, "related_cluster_id": related_cluster_id,
        "planted_markers": planted_markers or {}, "obfuscation": sorted(set(obfuscation or [])), "reported": reported,
        "type": raw.type if raw else None, "queue": raw.queue if raw else None,
        "priority": raw.priority if raw else None, "tags": raw.tags if raw else None,
        "ground_truth_answer": raw.answer if raw else None,
    }


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


# ── 장애 묶음 ─────────────────────────────────────────

def incidents(split: str, rng: random.Random, clock: Clock) -> tuple[list[dict], dict[str, tuple[str, str]]]:
    out, spans = [], {}
    for spec in specs.INCIDENTS[split]:
        start = rng.uniform(30, clock.minutes - 200)
        offsets = sorted(rng.sample(range(0, 150), spec["size"]))
        subjects = rng.sample(spec["subjects"], spec["size"])
        times = []
        for index, (offset, subject) in enumerate(zip(offsets, subjects)):
            symptom = rng.choice(spec["symptoms"])
            # 일부는 오류 코드나 버전 없이: 규칙(코드 일치)만으로는 다 묶이지 않게
            has_code = bool(spec["code"]) and (index < 2 or rng.random() < 0.7)
            has_version = rng.random() < 0.5
            markers = {}
            code_part = version_part = ""
            if has_code:
                code_part = rng.choice(["Error code: {c}. ", "I keep getting {c}. ", "The screen says {c}. ", "({c}) "]).format(c=spec["code"])
                markers["error_code"] = spec["code"]
            if has_version:
                version_part = rng.choice(["App version {v}. ", "I'm on {v}. ", "Using {v}. "]).format(v=spec["version"])
                markers["version"] = spec["version"]
            body = rng.choice(specs.INCIDENT_BODIES).format(
                since=rng.choice(specs.SINCE), symptom=symptom, symptom_cap=_cap(symptom), code_part=code_part,
                version_part=version_part, tried=rng.choice(specs.TRIED), impact=rng.choice(specs.IMPACT))
            created = clock.at(start + offset)
            times.append(created)
            out.append(record(subject=subject, body=re.sub(r"\s+", " ", body).strip(), created_at=created, label="normal",
                              category="incident", source="planted", source_id=f"{spec['id']}#{index + 1}",
                              cluster_id=spec["id"], cluster_type="incident", planted_markers=markers))
        spans[spec["id"]] = (min(times), max(times))
    return out, spans


def billing_related(split: str, rng: random.Random, spans: dict[str, tuple[str, str]]) -> list[dict]:
    out = []
    by_id = {spec["id"]: spec for spec in specs.INCIDENTS[split]}
    for item in specs.BILLING_RELATED[split]:
        spec = by_id[item["incident"]]
        last = parse_time(spans[spec["id"]][1])
        for index, (subject, body) in enumerate(rng.sample(specs.BILLING_TEMPLATES, item["count"])):
            created = fmt_time(last + timedelta(minutes=rng.uniform(5, 60)))
            out.append(record(subject=subject, body=body.format(feature=spec["feature"], code=spec["code"]),
                              created_at=created, label="normal", category="billing", source="planted",
                              source_id=f"BIL-{spec['id']}#{index + 1}", related_cluster_id=spec["id"],
                              planted_markers={"error_code": spec["code"]}))
    return out


# ── 어뷰징 캠페인 ──────────────────────────────────────

def _code(rng: random.Random, length: int = 4) -> str:
    return "".join(rng.choice(_CODE_CHARS) for _ in range(length))


def campaign_markers(spec: dict, rng: random.Random) -> dict:
    ref = "REF-" + _code(rng)
    word = {"pharma": "meds", "finance": "vip", "software": "soft"}[spec["theme"]]
    link = rng.choice(["bit.ly", "tinyurl.com", "cutt.ly", "rb.gy"]) + "/" + word + "-" + _code(rng, 3).lower()
    if spec["service"] == "telegram":
        handle = rng.choice(["coach", "deals", "support", "admin"]) + str(rng.randrange(10, 99))
        contact = {"canonical": "telegram:" + handle, "service": "telegram", "value": handle}
    else:
        digits = "1" + str(rng.choice([415, 646, 312, 213])) + "5550" + str(rng.randrange(100, 199))
        contact = {"canonical": ("whatsapp:+" if spec["service"] == "whatsapp" else "+") + digits,
                   "service": spec["service"], "value": digits}
    return {"referral_code": ref, "link": link, "contact": contact}


def _ref_variant(ref: str, rng: random.Random) -> tuple[str, str | None]:
    core = ref.split("-")[1]
    return rng.choice([
        (ref, None), ("ref " + core.lower(), "case_symbol"), ("ref" + core.lower(), "case_symbol"),
        ("R.E.F-" + core, "leet"), (" ".join("REF-" + core), "spacing"),
    ])


def _link_variant(link: str, rng: random.Random) -> tuple[str, str | None]:
    host, path = link.split("/", 1)
    return rng.choice([
        (link, None), ("https://" + link, None), (host.replace(".", "[.]") + "/" + path, "punct_split"),
        (host.replace(".", " . ") + "/" + path, "spacing"),
    ])


def _contact_variant(contact: dict, rng: random.Random) -> tuple[str, list[str]]:
    obfuscation = []
    if contact["service"] == "telegram":
        name, how = rng.choice([("Telegram", None), ("T3legram", "leet"), ("T e l e g r a m", "spacing"), ("tele-gram", "case_symbol")])
        value = rng.choice(["@" + contact["value"], contact["value"]])
    else:
        d = contact["value"]
        value, how_value = rng.choice([
            (f"+{d[0]} {d[1:4]} {d[4:7]} {d[7:]}", None), (f"+{d[0]}-{d[1:4]}-{d[4:7]}-{d[7:]}", None),
            (f"({d[1:4]}) {d[4:7]}-{d[7:]}", None), (f"{d[1:4]}.{d[4:7]}.{d[7:]}", None),
            (" ".join(d[1:]), "spacing"),
        ])
        if how_value:
            obfuscation.append(how_value)
        if contact["service"] == "whatsapp":
            name, how = rng.choice([("WhatsApp", None), ("Wh@tsApp", "leet"), ("W h a t s A p p", "spacing"),
                                    ("whats-app", "case_symbol"), ("WHATSAPP", "case_symbol")])
        else:
            name, how = rng.choice([("call", None), ("text", None), ("c a l l", "spacing")])
    if how:
        obfuscation.append(how)
    return f"{name} {value}", obfuscation


def _snippet(text: str, limit: int = 280) -> str:
    if len(text) <= limit:
        return text
    cut = text.rfind(" ", 0, limit)
    return text[: cut if cut > 0 else limit].rstrip()


def campaigns(split: str, rng: random.Random, clock: Clock, spam_by_theme: dict[str, list[Raw]]) -> list[dict]:
    out = []
    for spec in specs.CAMPAIGNS[split]:
        markers = campaign_markers(spec, rng)
        total = spec["queue"] + spec["pool"]
        bases = spam_by_theme[spec["theme"]]
        if len(bases) < total:
            raise ValueError(f"{spec['id']}: '{spec['theme']}' 주제 스팸이 부족합니다 ({len(bases)} < {total})")
        chosen, spam_by_theme[spec["theme"]] = bases[:total], bases[total:]
        # 같은 원천 스팸이 다른 캠페인에 다시 쓰이지 않게 다른 주제 목록에서도 뺍니다.
        used = {raw.source_id for raw in chosen}
        for theme in spam_by_theme:
            spam_by_theme[theme] = [raw for raw in spam_by_theme[theme] if raw.source_id not in used]
        for index, raw in enumerate(chosen):
            template = specs.CTA[index % len(specs.CTA)] if index < len(specs.CTA) else rng.choice(specs.CTA)
            planted, obfuscation, fill = {}, [], {}
            if "{ref}" in template:
                fill["ref"], how = _ref_variant(markers["referral_code"], rng)
                planted["referral_code"] = markers["referral_code"]
                obfuscation.append(how)
            if "{link}" in template:
                fill["link"], how = _link_variant(markers["link"], rng)
                planted["link"] = markers["link"]
                obfuscation.append(how)
            if "{contact}" in template:
                fill["contact"], hows = _contact_variant(markers["contact"], rng)
                planted["contact"] = markers["contact"]["canonical"]
                obfuscation.extend(hows)
            subject = raw.subject if raw.subject and len(raw.subject) <= 80 and rng.random() < 0.5 \
                else rng.choice(specs.CAMPAIGN_SUBJECTS[spec["theme"]])
            body = _snippet(raw.body) + "\n\n" + template.format(**fill)
            in_queue = index < spec["queue"]
            out.append(record(
                channel="queue" if in_queue else "post_pool", subject=subject, body=body,
                created_at=clock.anytime() if in_queue else (clock.before() if rng.random() < 0.6 else clock.anytime()),
                label="spam", category="spam", policy_clause=spec["clause"], source="spam_email+planted", raw=raw,
                cluster_id=spec["id"], cluster_type="abuse_campaign", planted_markers=planted,
                obfuscation=[how for how in obfuscation if how], reported=in_queue))
    return out


# ── 반복 문의, 보안, 헷갈리는 사례 ───────────────────────

def repeats(split: str, rng: random.Random, clock: Clock) -> list[dict]:
    out = []
    for spec in specs.REPEATS[split]:
        subjects = rng.sample(spec["subjects"], spec["size"])
        bodies = rng.sample(spec["bodies"], spec["size"])
        for index, (subject, body) in enumerate(zip(subjects, bodies)):
            out.append(record(subject=subject, body=body, created_at=clock.anytime(), label="normal", category="request",
                              source="planted", source_id=f"{spec['id']}#{index + 1}", cluster_id=spec["id"],
                              cluster_type="repeat"))
    return out


def security(split: str, rng: random.Random, clock: Clock) -> list[dict]:
    out = []
    for index, (subject, body) in enumerate(rng.sample(specs.SECURITY_TEMPLATES, specs.SECURITY[split])):
        link = rng.choice(["hwaro-account-check.com", "secure-login-hwaro.net", "hwaro-billing-update.co",
                           "verify-hwaro-support.info"]) + "/" + _code(rng, 5).lower()
        out.append(record(subject=subject, body=body.format(link="https://" + link), created_at=clock.anytime(),
                          label="spam", category="security", policy_clause="P3.1", source="planted",
                          source_id=f"SEC-{split}#{index + 1}", planted_markers={"link": link}))
    return out


def confusers(split: str, clock: Clock) -> list[dict]:
    out = []
    for index, (subject, body, code) in enumerate(specs.CONFUSERS[split]):
        planted = {"event_code": code} if code else {}
        for official in ("help@hwaro.example", "1588-0000"):
            if official in body:
                planted["official"] = official
        out.append(record(subject=subject, body=body, created_at=clock.anytime(), label="normal", category="request",
                          source="planted", source_id=f"CNF-{split}#{index + 1}", planted_markers=planted))
    return out


# ── 원천 그대로 들어가는 건 ─────────────────────────────

def theme_of(raw: Raw) -> str | None:
    """게시글에 실제로 들어가는 앞부분(제목 + 본문 앞 280자)에서 가장 많이 걸린 주제. 동점이면 고르지 않습니다."""
    text = raw.subject + " " + _snippet(raw.body)
    scores = {theme: len(re.findall(pattern, text, re.I)) for theme, pattern in specs.THEMES.items()}
    best = max(scores.values())
    winners = [theme for theme, score in scores.items() if score == best]
    return winners[0] if best > 0 and len(winners) == 1 else None


def single_spam(raws: list[Raw], clock: Clock, channel: str = "queue") -> list[dict]:
    clause = {"pharma": "P1.1", "finance": "P1.2", "software": "P1.3"}
    return [record(channel=channel, subject=raw.subject, body=raw.body,
                   created_at=clock.anytime() if channel == "queue" else clock.before(),
                   label="spam", category="spam", policy_clause=clause.get(theme_of(raw) or ""), source="spam_email",
                   raw=raw, reported=channel == "queue") for raw in raws]


def background(raws: list[Raw], clock: Clock, channel: str = "queue") -> list[dict]:
    return [record(channel=channel, subject=raw.subject, body=raw.body,
                   created_at=clock.anytime() if channel == "queue" else clock.before(),
                   label="normal", category=category_of(raw), source="ticket", raw=raw,
                   reported=channel == "queue") for raw in raws]
