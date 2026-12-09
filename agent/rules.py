"""판정 규칙과 숫자 기준 (CLAUDE.md "숫자 기준" 표와 같은 값).

숫자 기준은 이 파일의 상수로만 씁니다. 값을 바꾸면 README·CLAUDE.md 표도 같이 고칩니다.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

# ── 숫자 기준 ──
BIG_CLUSTER = 10              # 큰 묶음: 우선순위 high, 무작위 확인
RANDOM_CHECKS = 3             # 무작위 확인 건수
PSEUDONYM_STORE_LEN = 16      # 가명 저장 길이
PSEUDONYM_SHOW_LEN = 6        # 가명 화면 표시 길이
SPACED_JOIN_MIN = 4           # 띄어쓰기 붙이기 최소 글자 수
RELATED_WINDOW_HOURS = 2      # 결제 건 ↔ 장애 묶음 연결 시간대
INCIDENT_WINDOW_HOURS = 3     # 장애 묶기 시간 범위 (임시값, DECISION_LOG.md 참고)
MAX_CANDIDATES = 3            # AI에 묻는 후보 수

# ── 흔적 종류 (docs/data_schema.md "흔적 종류" 표) ──
# 가명 처리하는 종류
PSEUDONYMIZED_KINDS = frozenset({"contact", "referral_code", "link", "order_no", "uncertain"})
# 원문을 유지하는 종류 (허용 목록)
KEPT_KINDS = frozenset({"error_code", "version", "event_code", "official"})
# AI 없이 규칙으로 묶을 때 쓰는 종류. uncertain·order_no·허용 목록은 쓰지 않습니다.
RULE_BUNDLE_KINDS = frozenset({"contact", "referral_code", "link"})
MARKER_KINDS = PSEUDONYMIZED_KINDS | KEPT_KINDS


@dataclass(frozen=True)
class Marker:
    """전처리 뒤 남는 흔적. 가명 종류는 pid만, 허용 목록 종류는 value만 가집니다."""
    kind: str
    pid: str | None = None
    value: str | None = None

    def __post_init__(self):
        if self.kind not in MARKER_KINDS:
            raise ValueError(f"알 수 없는 흔적 종류: {self.kind}")
        if self.kind in PSEUDONYMIZED_KINDS and (self.pid is None or self.value is not None):
            raise ValueError(f"{self.kind}은(는) 가명(pid)만 가져야 합니다")
        if self.kind in KEPT_KINDS and (self.value is None or self.pid is not None):
            raise ValueError(f"{self.kind}은(는) 원문 값(value)만 가져야 합니다")

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.pid or self.value}"


def rule_bundle_keys(markers: list[Marker]) -> set[str]:
    """규칙 묶기에 쓸 흔적 키. contact·referral_code·link만 포함합니다."""
    return {m.key for m in markers if m.kind in RULE_BUNDLE_KINDS}


def shares_rule_marker(a: list[Marker], b: list[Marker]) -> set[str]:
    """두 건이 규칙 묶기용 흔적을 공유하면 그 키들을 돌려줍니다 (없으면 빈 집합)."""
    return rule_bundle_keys(a) & rule_bundle_keys(b)


# ── 허용 목록 (agent/allowlist.json) ──
ALLOWLIST_PATH = Path(__file__).with_name("allowlist.json")


@dataclass(frozen=True)
class Allowlist:
    contacts: frozenset[str]
    domains: frozenset[str]
    event_codes: frozenset[str]

    def is_official_contact(self, value: str) -> bool:
        return _norm_contact(value) in {_norm_contact(c) for c in self.contacts}

    def is_official_domain(self, link: str) -> bool:
        host = re.sub(r"^https?://", "", link.lower()).split("/")[0]
        return any(host == d or host.endswith("." + d) for d in self.domains)

    def is_official_event_code(self, code: str) -> bool:
        return code.upper() in self.event_codes


def _norm_contact(value: str) -> str:
    value = value.strip().lower()
    return re.sub(r"\D", "", value) if re.fullmatch(r"[\d\s()+.-]+", value) else value


@lru_cache(maxsize=1)
def load_allowlist(path: Path = ALLOWLIST_PATH) -> Allowlist:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return Allowlist(
        contacts=frozenset(data.get("official_contacts", [])),
        domains=frozenset(d.lower() for d in data.get("official_domains", [])),
        event_codes=frozenset(c.upper() for c in data.get("official_event_codes", [])),
    )


# ── 우선순위 (README 5절) ──
def cluster_priority(cluster_type: str, size: int) -> str:
    if cluster_type == "repeat":
        return "low"
    return "high" if size >= BIG_CLUSTER else "medium"


SINGLE_PRIORITY = {"incident": "medium", "request": "low", "spam": "medium", "billing": "medium", "security": "high"}
