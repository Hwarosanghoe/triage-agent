"""한국어 직접 작성 세트 생성기.

    python -m scripts.data.make_handmade --set dev       # data/handmade/dev/ → tickets.jsonl, posts.jsonl, report.json

사람이 쓴 기본 문장(templates.json)의 자리({연락처} {추천코드} {링크} 등)에 변형(variants.json)을 끼워 여러 건을 만들고,
정답 필드를 붙입니다. 변형 목록과 흔적 값은 **코드에 두지 않고 세트별 파일에서만** 읽습니다.
시험용(golden) 파일은 에이전트 개발에 참여하지 않는 팀원이 쓰며, 이 스크립트는 결과를 건수로만 출력합니다.
형식 안내: data/handmade/README.md
"""
from __future__ import annotations

import argparse
import json
import math
import random
import re
import string
from datetime import timedelta
from pathlib import Path

from .build import _write_jsonl, assign_ids
from .plant import fmt_time, parse_time

ROOT = Path(__file__).resolve().parents[2]
HANDMADE = ROOT / "data" / "handmade"
DEFAULT_SEED = 20261210
ALLOWLIST = ROOT / "agent" / "allowlist.json"
SLOT = re.compile(r"\{([^{}]+)\}")
KNOWN_SLOTS = {"연락처", "추천코드", "링크", "오류코드", "버전", "이벤트코드", "공식연락처", "전화번호", "이메일", "주문번호"}
SINGLE_GROUPS = ("single_spam", "event_code", "official_contact", "billing", "phishing", "sensitive")
REUSE = 2  # 기본 문장 하나로 만드는 최대 건수 (건수의 절반 이상의 문장이 필요)


class Shortfall(list):
    def need(self, group: str, wanted: int, made: int, templates: int) -> None:
        if made < wanted:
            self.append({"group": group, "wanted": wanted, "made": made, "missing": wanted - made,
                         "templates": templates, "templates_needed": math.ceil(wanted / REUSE)})


class Maker:
    def __init__(self, templates: dict, variants: dict, rng: random.Random, set_name: str):
        self.t, self.v, self.rng, self.set = templates, variants, rng, set_name
        self.start = parse_time(templates["night_start"])
        self.minutes = templates.get("night_hours", 9) * 60
        self.allow = json.loads(ALLOWLIST.read_text(encoding="utf-8"))
        self.used_values: set[str] = set()

    # ── 시간 ──
    def anytime(self) -> str:
        return fmt_time(self.start + timedelta(minutes=self.rng.uniform(0, self.minutes - 1)))

    def before(self) -> str:
        return fmt_time(self.start - timedelta(minutes=self.rng.uniform(30, 24 * 60)))

    # ── 흔적 값 (세트 파일의 values에서, 모자라면 시드로 만든 값) ──
    def fresh(self, kind: str) -> str:
        values = self.v.get("values", {})
        pool = {"contact": values.get("contact_ids", []), "referral_code": values.get("referral_codes", []),
                "link": [h + "/" + p for h in values.get("link_hosts", []) for p in values.get("link_paths", [])]}[kind]
        for value in self.rng.sample(pool, len(pool)):
            if value not in self.used_values:
                self.used_values.add(value)
                return value
        while True:  # 파일 값이 모자랄 때
            tail = "".join(self.rng.choice(string.ascii_lowercase + string.digits) for _ in range(5))
            value = {"contact": "id" + tail, "referral_code": tail[:4].upper(), "link": "bit.ly/" + tail}[kind]
            if value not in self.used_values:
                self.used_values.add(value)
                return value

    # ── 변형 끼우기 ──
    def render_marker(self, kind: str, value: str) -> tuple[str, str | None]:
        if kind == "contact":
            name, how_name = self.rng.choice(self.v["contact"]["names"])
            form, how_form = self.rng.choice(self.v["contact"]["forms"])
            text = form.format(name=name, id=value, id_spaced=" ".join(value))
            return text, how_name or how_form
        if kind == "referral_code":
            form, how = self.rng.choice(self.v["referral_code"])
            return form.format(CODE=value.upper(), code=value.lower(), CODE_spaced=" ".join(value.upper())), how
        host, path = value.split("/", 1)
        form, how = self.rng.choice(self.v["link"])
        return form.format(host=host, path=path, host_bracket=host.replace(".", "[.]"),
                           host_spaced=host.replace(".", " . "), host_dot_word=host.replace(".", " dot ")), how

    def fill(self, template: dict, shared: dict[str, str], extra: dict[str, str]) -> dict:
        """템플릿 하나를 채웁니다. shared: 묶음이 공유하는 흔적 값, extra: 오류 코드 등 묶음 고정 값."""
        planted, obfuscation, sensitive = {}, [], []

        def slot(match: re.Match) -> str:
            name = match.group(1)
            if name not in KNOWN_SLOTS:
                raise ValueError(f"알 수 없는 자리: {{{name}}} (쓸 수 있는 자리: {sorted(KNOWN_SLOTS)})")
            kind = {"연락처": "contact", "추천코드": "referral_code", "링크": "link"}.get(name)
            if kind:
                value = shared.get(kind) or self.fresh(kind)
                text, how = self.render_marker(kind, value)
                planted[kind] = value
                if how:
                    obfuscation.append(how)
                if kind == "contact":
                    sensitive.append(value)
                return text
            if name in ("오류코드", "버전"):
                key = {"오류코드": "error_code", "버전": "version"}[name]
                if not extra.get(key):
                    raise ValueError(f"{{{name}}} 값이 없습니다: 장애 묶음 템플릿이거나, related_cluster_id로 장애 묶음을 지정해야 합니다")
                planted[key] = extra[key]
                return extra[key]
            if name == "이벤트코드":
                code = self.rng.choice(self.allow["official_event_codes"])
                planted["event_code"] = code
                return code
            if name == "공식연락처":
                value = self.rng.choice(self.allow["official_contacts"] + self.allow["official_domains"])
                planted["official"] = value
                return value
            if name == "전화번호":
                value = f"010-0000-{self.rng.randrange(1000, 10000)}"
            elif name == "이메일":
                value = self.rng.choice(["kim", "lee", "park", "choi", "jung"]) + str(self.rng.randrange(10, 99)) + "@example.com"
            else:  # 주문번호
                value = "ORD-" + str(self.rng.randrange(10_000_000, 100_000_000))
            sensitive.append(value)
            return value

        subject = SLOT.sub(slot, template.get("subject", ""))
        body = SLOT.sub(slot, template["body"])
        surface = self.v.get("surface", {})
        if surface.get("openers") and self.rng.random() < 0.6:
            body = self.rng.choice(surface["openers"]) + " " + body
        if surface.get("closers") and self.rng.random() < 0.6:
            body = body + " " + self.rng.choice(surface["closers"])
        return {"subject": subject.strip(), "body": body.strip(), "planted": planted,
                "obfuscation": sorted({o for o in obfuscation if o}), "sensitive": sensitive,
                "injection": bool(template.get("injection", False))}

    def pick(self, templates: list[dict], wanted: int) -> list[dict]:
        """기본 문장 하나를 최대 REUSE번까지. 만들 수 있는 만큼만."""
        made = min(wanted, len(templates) * REUSE)
        order = []
        while len(order) < made:
            order += self.rng.sample(templates, len(templates))
        return order[:made]

    def row(self, filled: dict, *, group: str, index: int, category: str, channel="queue", created_at=None,
            policy_clause=None, cluster_id=None, cluster_type=None, related=None, near_group=None, label=None) -> dict:
        return {
            "ticket_id": None, "channel": channel, "subject": filled["subject"], "body": filled["body"],
            "created_at": created_at or (self.anytime() if channel == "queue" else self.before()),
            "label": label or ("spam" if category in ("spam", "security") else "normal"), "category": category,
            "policy_clause": policy_clause, "source": "handmade", "source_id": f"HM-{self.set}-{group}#{index}",
            "cluster_id": cluster_id, "cluster_type": cluster_type, "related_cluster_id": related,
            "planted_markers": filled["planted"], "obfuscation": filled["obfuscation"], "reported": channel == "queue",
            "type": None, "queue": None, "priority": None, "tags": None, "ground_truth_answer": None,
            "sensitive_values": filled["sensitive"], "injection": filled["injection"], "near_group": near_group,
        }


def make(set_name: str, seed: int = DEFAULT_SEED, base: Path = HANDMADE) -> dict:
    folder = base / set_name
    templates = json.loads((folder / "templates.json").read_text(encoding="utf-8"))
    variants = json.loads((folder / "variants.json").read_text(encoding="utf-8"))
    rng = random.Random(f"{seed}-{set_name}")
    m = Maker(templates, variants, rng, set_name)
    rows, short = [], Shortfall()

    for spec in templates.get("campaigns", []):
        wanted = spec["queue"] + spec["post_pool"]
        shared = {kind: m.fresh(kind) for kind in spec.get("shared", ["contact", "referral_code", "link"])}
        chosen = m.pick(spec["templates"], wanted)
        short.need(spec["id"], wanted, len(chosen), len(spec["templates"]))
        for i, template in enumerate(chosen):
            channel = "queue" if i < spec["queue"] else "post_pool"
            rows.append(m.row(m.fill(template, shared, {}), group=spec["id"], index=i + 1, category="spam",
                              channel=channel, policy_clause=spec.get("policy_clause"), cluster_id=spec["id"],
                              cluster_type="abuse_campaign"))

    spans, incident_values = {}, {}
    for spec in templates.get("incidents", []):
        chosen = m.pick(spec["templates"], spec["size"])
        short.need(spec["id"], spec["size"], len(chosen), len(spec["templates"]))
        start = rng.uniform(30, m.minutes - 200)
        offsets = sorted(rng.sample(range(0, 150), len(chosen))) if chosen else []
        extra = {"error_code": spec.get("error_code"), "version": spec.get("version")}
        incident_values[spec["id"]] = extra
        times = []
        for i, (template, offset) in enumerate(zip(chosen, offsets)):
            created = fmt_time(m.start + timedelta(minutes=start + offset, seconds=rng.randrange(60)))
            times.append(created)
            rows.append(m.row(m.fill(template, {}, extra), group=spec["id"], index=i + 1, category="incident",
                              created_at=created, cluster_id=spec["id"], cluster_type="incident"))
        if times:
            spans[spec["id"]] = (min(times), max(times))

    for spec in templates.get("repeats", []):
        chosen = m.pick(spec["templates"], spec["size"])
        short.need(spec["id"], spec["size"], len(chosen), len(spec["templates"]))
        for i, template in enumerate(chosen):
            rows.append(m.row(m.fill(template, {}, {}), group=spec["id"], index=i + 1, category="request",
                              cluster_id=spec["id"], cluster_type="repeat"))

    for group in SINGLE_GROUPS:
        spec = templates.get("singles", {}).get(group)
        if not spec:
            continue
        chosen = m.pick(spec["templates"], spec["count"])
        short.need(group, spec["count"], len(chosen), len(spec["templates"]))
        for i, template in enumerate(chosen):
            related = template.get("related_cluster_id")
            created = None
            if related and related in spans:  # 장애 묶음과 같은 시간대(±2시간 안)의 결제 건
                created = fmt_time(parse_time(spans[related][1]) + timedelta(minutes=rng.uniform(5, 60)))
            rows.append(m.row(m.fill(template, {}, incident_values.get(related, {})), group=group, index=i + 1,
                              category=template.get("category", spec["category"]), created_at=created,
                              policy_clause=template.get("policy_clause", spec.get("policy_clause")),
                              related=related if related in spans else None))

    # 문장은 거의 같은데 흔적이 다른 글: 서로 다른 조직이므로 묶이면 안 됩니다.
    for spec in templates.get("near_duplicates", []):
        if not spec.get("template"):
            continue
        for i in range(spec.get("count", 2)):
            rows.append(m.row(m.fill(spec["template"], {}, {}), group=spec["id"], index=i + 1,
                              category=spec.get("category", "spam"), channel=spec.get("channel", "queue"),
                              policy_clause=spec.get("policy_clause"), near_group=spec["id"]))

    prefix = {"dev": "HD", "golden": "HG"}.get(set_name, "H" + set_name[:1].upper())
    rows = assign_ids(rows, prefix)
    queue = [r for r in rows if r["channel"] == "queue"]
    pool = [r for r in rows if r["channel"] == "post_pool"]
    _write_jsonl(folder / "tickets.jsonl", queue)
    _write_jsonl(folder / "posts.jsonl", pool)
    counts: dict[str, int] = {}
    for r in rows:
        key = r["cluster_id"] or r["near_group"] or r["source_id"].split("-", 2)[2].split("#")[0]
        counts[key] = counts.get(key, 0) + 1
    report = {"set": set_name, "seed": seed, "queue": len(queue), "post_pool": len(pool),
              "counts": dict(sorted(counts.items())), "shortfall": list(short)}
    (folder / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return report


def _variant_forms(variants: dict) -> set[str]:
    forms = {f"contact.name:{name}" for name, _ in variants["contact"]["names"]}
    forms |= {f"contact.form:{form}" for form, _ in variants["contact"]["forms"]}
    forms |= {f"referral_code:{form}" for form, _ in variants["referral_code"]}
    forms |= {f"link:{form}" for form, _ in variants["link"]}
    return forms


def _values(variants: dict) -> set[str]:
    values = variants.get("values", {})
    return {str(v).lower() for key in ("contact_ids", "referral_codes", "link_paths") for v in values.get(key, [])}


def compare_sets(base: Path = HANDMADE) -> dict:
    """개발용과 시험용 변형 파일을 비교합니다. 내용은 내보내지 않고 건수만 돌려줍니다."""
    dev = json.loads((base / "dev" / "variants.json").read_text(encoding="utf-8"))
    golden = json.loads((base / "golden" / "variants.json").read_text(encoding="utf-8"))
    shared_values = len(_values(dev) & _values(golden))
    golden_only = len(_variant_forms(golden) - _variant_forms(dev))
    return {"shared_values": shared_values, "golden_only_variants": golden_only,
            "ok": shared_values == 0 and golden_only > 0}


def main() -> None:
    parser = argparse.ArgumentParser(description="한국어 직접 작성 세트 생성 (결과는 건수만 출력)")
    parser.add_argument("--set", choices=["dev", "golden"])
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--check", action="store_true",
                        help="개발용·시험용 변형 비교: 겹치는 흔적 값 수, 시험용에만 있는 변형 수 (내용은 출력하지 않음)")
    args = parser.parse_args()
    if args.check:
        print(json.dumps(compare_sets(), ensure_ascii=False))
        return
    if not args.set:
        parser.error("--set 또는 --check가 필요합니다")
    report = make(args.set, args.seed)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
