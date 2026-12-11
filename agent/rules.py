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
RELATED_WINDOW_HOURS = 2      # 결제 건 ↔ 장애 묶음 연결 시간대 (12/11 확정)
INCIDENT_WINDOW_HOURS = 3     # 장애 묶기 시간 범위 (12/11 확정, DECISION_LOG.md)
MAX_CANDIDATES = 3            # AI에 묻는 후보 수
CONFIDENCE_MIN = 0.6          # 확신도 기준: 이보다 낮은 분류·같은 묶음 판단은 검토 큐로 (12/11 확정)
WARN_SIMILARITY = 0.8         # 임베딩 경고: 캠페인 글이 정상 문의와 이 이상 비슷하면 경고 (코사인, 12/11 0.9→0.8 확정)
CONFORMAL_ALPHA = 0.1         # 통계 검증(Gate 2) 유의수준: p-value가 이 값보다 큰 분류만 예측 집합에 넣음
CONFORMAL_MIN = 10            # 통계 검증 기준선을 만들 때 분류(스팸·정상)마다 필요한 최소 건수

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


# ── 결제·보안 키워드 규칙과 개별 처리 경로 (README 4절) ──
# 키워드 규칙은 AI 분류와 **별도로** 돌고, 둘 중 하나라도 걸리면 해당 경로로 보냅니다.
# 판단 순서: 보안이 결제보다 먼저. 보안에 걸리면 결제 규칙에 걸려도 security_review로 보내고 결제 표시는 남깁니다.
# (피싱은 "카드 정보를 다시 입력하세요"처럼 결제 단어를 쓰는 경우가 많아, 결제를 먼저 보면 보안 경로로 가지 못함)

BILLING_PATTERN = re.compile(
    r"환불|결제|청구|카드|영수증|이중\s*결제|두\s*번\s*(?:결제|빠져|나갔)|구독\s*(?:해지|취소)|요금|"
    r"계정\s*(?:정지|도용|해킹|삭제|탈퇴|잠김|복구)|"
    r"\brefund|\bcharg(?:e|ed|es|ing)\b|\bbilling\b|\binvoice|\bpayment|\bsubscription|\breceipt|"
    r"\baccount\s+(?:suspended|hacked|locked|deleted|banned|recovery)",
    re.I,
)

SECURITY_PATTERN = re.compile(
    # 비밀번호·카드 정보를 "입력·확인하라"고 요구하는 문장만 잡습니다. "비밀번호 맞게 넣었는데 인증에서 멈춰요" 같은
    # 이용자의 장애 신고는 보안이 아닙니다 (요구형 어미가 있어야 함).
    r"피싱|사칭|"
    r"(?:비밀번호|(?:계좌|카드)\s*(?:정보|번호)).{0,20}(?:입력|확인|인증).{0,10}?(?:하세요|하십시오|해\s*주세요|바랍니다|필요|요망)|"
    r"본인\s*인증.{0,12}(?:링크|접속)|"
    r"\bphishing|\bimpersonat|verify\s+your\s+(?:password|account|identity|card)|"
    r"(?:re-?enter|confirm|update)\s+your\s+(?:password|card|bank|payment)\s*(?:details|information|info)?|"
    r"log\s?in\s+(?:at|here)\b.{0,40}(?:password|username)",
    re.I,
)


def encoding_broken(text: str) -> str | None:
    """사전 안전 필터(Gate 0): 빈 본문·인코딩 깨짐이면 이유를, 아니면 None. AI를 부르지 않고 사람 검토(P2.1)로 보냅니다.

    박재현 님의 policy_engine 사전 필터와 같은 기준입니다: 대체 문자(U+FFFD) 2개 이상,
    또는 10자 이상인데 물음표가 30%를 넘음.
    """
    body = (text or "").strip()
    if not body:
        return "본문이 비어 있음"
    if body.count("\ufffd") >= 2:
        return "인코딩 깨짐(대체 문자)"
    if len(body) >= 10 and body.count("?") / len(body) > 0.3:
        return "인코딩 깨짐 의심(물음표 비율)"
    return None


def billing_rule(text: str) -> bool:
    return bool(BILLING_PATTERN.search(text))


def security_rule(text: str) -> bool:
    return bool(SECURITY_PATTERN.search(text))


SECURITY_CLAUSES = frozenset({"P3.1"})


@dataclass(frozen=True)
class SingleRoute:
    """개별 처리 경로. route가 None이면 묶음 후보 검색으로 갑니다."""
    route: str | None          # "security_review" | "single_review" | None
    billing: bool              # 결제 표시 (보안 경로로 가도 남김)
    reasons: tuple[str, ...]


def single_route(text: str, ai_category: str | None, ai_clause: str | None) -> SingleRoute:
    """규칙과 AI 분류를 합쳐 개별 처리 경로를 정합니다. AI 출력으로 규칙을 끌 수 없습니다."""
    reasons = []
    sec_rule = security_rule(text)
    sec_ai = ai_category == "security" or ai_clause in SECURITY_CLAUSES
    bill_rule = billing_rule(text)
    bill_ai = ai_category == "billing"
    if sec_rule:
        reasons.append("보안 키워드 규칙")
    if sec_ai:
        reasons.append("AI 분류: 보안" + (f" ({ai_clause})" if ai_clause else ""))
    if bill_rule:
        reasons.append("결제 키워드 규칙")
    if bill_ai:
        reasons.append("AI 분류: 결제·계정")
    billing = bill_rule or bill_ai
    if sec_rule or sec_ai:
        return SingleRoute("security_review", billing, tuple(reasons))
    if billing:
        return SingleRoute("single_review", True, tuple(reasons))
    return SingleRoute(None, False, tuple(reasons))
