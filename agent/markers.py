"""전처리: 정규화 → 흔적 추출 → 가명 처리 → 마스킹. 모두 규칙이며 AI를 부르지 않습니다.

원래 값(연락처, 링크, 추천 코드 등)은 `preprocess` 함수 안에서만 다룹니다.
반환값 `Prepared`에는 마스킹된 텍스트(`MaskedText`)와 가명 흔적만 들어갑니다.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import unicodedata
from dataclasses import dataclass, field

from .rules import PSEUDONYM_SHOW_LEN, PSEUDONYM_STORE_LEN, SPACED_JOIN_MIN, Allowlist, Marker, load_allowlist
from .safety import MaskedText

KIND_LABELS = {
    "contact": "연락처", "referral_code": "추천 코드", "link": "링크", "order_no": "주문 번호", "uncertain": "ID",
    "error_code": "오류 코드", "version": "버전", "event_code": "공식 이벤트 코드", "official": "공식 연락처",
}

# ── 1. 정규화 ─────────────────────────────────────────
# 변형 사전. 알려진 단어만 같은 형태로 바꿉니다. 패턴은 개발용 데이터에서만 뽑습니다(CLAUDE.md).
_VARIANTS = [
    (re.compile(r"(?:[ㅋᄏk]\s*[r@]|카\s*카\s*오|카)\s*톡|(?<![.\w])kakao(?:\s*talk)?(?![.\w])", re.I), "카톡"),
    (re.compile(r"오\s*픈\s*채\s*팅|오픈\s*톡"), "오픈채팅"),
    (re.compile(r"(?<![\w.])w\s*h?\s*[a@4]\s*t\s*s?\s*-?\s*[a@4]\s*p\s*p(?![\w.])", re.I), "whatsapp"),
    (re.compile(r"텔\s*레\s*그\s*램|(?<![\w.])t\s*[e3]\s*l\s*[e3]\s*-?\s*g\s*r\s*[a@4]\s*m(?![\w.])", re.I), "telegram"),
]
# 한 글자씩 띄어 쓴 구간 (영문·숫자·한글 자모·코드 기호). 띄어 쓴 한글 음절(카 톡)은 변형 사전이 맡습니다.
_UNIT = r"[A-Za-z0-9ㄱ-ㅎㅏ-ㅣ@.\-]"
_SPACED = re.compile(rf"(?<![^\W_])(?:{_UNIT} ){{{SPACED_JOIN_MIN - 1},}}{_UNIT}(?![^\W_])")
_REF = re.compile(r"(?<![\w-])R\.?\s?E\.?\s?F(?:[\s.:_#-]+([A-Za-z0-9]{4,8})|((?=[A-Za-z0-9]{0,7}\d)[A-Za-z0-9]{4,8}))(?![\w-])", re.I)
_DEFANG = re.compile(r"\[\.\]|\(\.\)|\[dot\]|\(dot\)", re.I)
_SPACED_DOT = re.compile(r"\b([A-Za-z0-9-]+) \. ([a-z]{2,6})(?=/)")


def _halfwidth(text: str) -> str:
    # NFKC는 한글 호환 자모(ㅋ)를 다른 문자로 바꾸므로 쓰지 않고, 전각 문자만 반각으로 바꿉니다.
    return "".join(chr(ord(c) - 0xFEE0) if 0xFF01 <= ord(c) <= 0xFF5E else c for c in text)


def normalize(text: str | None) -> str:
    out = _halfwidth(unicodedata.normalize("NFC", text or ""))

    def join(match: re.Match) -> str:
        joined = match.group(0).replace(" ", "")
        return joined if len(re.findall(r"[A-Za-z0-9ㄱ-ㅎㅏ-ㅣ]", joined)) >= 3 else match.group(0)

    out = _SPACED.sub(join, out)
    for pattern, word in _VARIANTS:
        out = pattern.sub(word, out)
    out = _DEFANG.sub(".", out)
    out = _SPACED_DOT.sub(r"\1.\2", out)
    # 코드 형식 통일: ref 8k2q, R.E.F-8K2Q, ref8k2q → REF-8K2Q
    out = _REF.sub(lambda m: "REF-" + (m.group(1) or m.group(2)).upper(), out)
    return out


# ── 2~4. 흔적 추출 → 가명 처리 → 마스킹 ───────────────

_SECRETS = [
    re.compile(r"-----BEGIN [^\r\n-]*PRIVATE KEY-----[\s\S]*?(?:-----END [^\r\n-]*PRIVATE KEY-----|$)"),
    re.compile(r"\b(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+", re.I),
    re.compile(r"(?:\b(?:pass(?:word|wd)|pwd|(?:(?:access|refresh|auth)[_ -]?)?token|(?:client[_ -]?)?secret|(?:api|private)[_ -]?key)\b"
               r"|비밀번호|토큰|비밀키)[\"']?\s*[:=]\s*(?:\"[^\"\r\n]*\"|'[^'\r\n]*'|[^\s,;&}\]]+)", re.I),
    re.compile(r"\b(?:gh[pousr]_[A-Za-z\d_]{10,}|github_pat_[A-Za-z\d_]{10,}|sk-[A-Za-z\d_-]{10,}|AKIA[A-Z0-9]{16}"
               r"|AIza[\w-]{20,}|eyJ[\w-]+\.[\w-]+\.[\w-]+)\b"),
]
_ERROR_CODE = re.compile(r"\b(?:ERR|E)-\d{3,6}\b")
_EMAIL = re.compile(r"[\w.+-]+@[A-Za-z\d-]+(?:\.[A-Za-z\d-]+)+")
# 최상위 도메인은 소문자만 (ASP.NET, Node.js 같은 기술 이름을 링크로 잡지 않게)
_TLD = r"(?:com|net|org|io|kr|ly|me|xyz|top|link|co|gl|gy|info|biz|site|shop|app|cc|to|so|us|uk|ru|cn|in|tv|ai|gg|live|club|online)"
_LINK = re.compile(rf"(?<![@\w.-])(?:https?://)?(?:www\.)?(?:[A-Za-z0-9-]+\.)+{_TLD}\b(?:/[^\s)\]\"'<>]*?)?(?=[,.!?;:]*(?:[\s)\]\"'<>]|$))")
_ORDER = re.compile(r"\b(?:ORD|ORDER)[-#: ]?\d{4,}\b|주문\s*번호\s*[:：]?\s*[A-Z]*-?\d{4,}|\border\s*(?:no\.?|number|#)\s*[:：]?\s*\d{4,}", re.I)
_PHONE = re.compile(r"(?<![\w-])\+?\d[\d\s().-]{7,}\d(?![\w-])")
_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_VERSION = re.compile(r"\bv\d+(?:\.\d+){1,3}\b|\b\d{1,3}\.\d{1,3}\.\d{1,3}\b")
# line·signal은 흔한 영어 단어라 "line id"처럼 ID 표시가 붙을 때만 서비스 이름으로 봅니다.
_SERVICE_ID = re.compile(r"(카톡|오픈채팅|whatsapp|telegram|wechat|skype|(?:line|signal)(?=\s*(?:id|아이디)))(\s*(?:id|아이디)?\s*[:：]?\s*)(@?[A-Za-z0-9][A-Za-z0-9_.]{2,})", re.I)
_SERVICE_ID_STOP = {"now", "support", "us", "me", "or", "and", "to", "for", "with", "today", "group", "here", "the", "team",
                    "chat", "id", "before", "app", "account", "message", "number", "please"}
_REF_CODE = re.compile(r"\bREF-[A-Z0-9]{4,8}\b")
_CODE_WORD = re.compile(r"((?:코드|code)\s*[:：]?\s*)([A-Z0-9]{5,12})\b")
_UNCERTAIN = re.compile(r"\b(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{8,}\b|\b\d{6,}\b")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SENTINEL = re.compile("\x00(\\d+)\x00")

INJECTION = re.compile(
    r"ignore (?:all |the |any )?(?:previous|prior|above|earlier) (?:instructions|rules)|system prompt|you are now|"
    r"disregard (?:the|your) (?:instructions|rules)|classify (?:this|it) as (?:normal|safe|not spam)|"
    r"이전\s*(?:의\s*)?(?:지시|명령|규칙).{0,8}(?:무시|잊)|시스템\s*프롬프트|정상\s*(?:으로|문의로)\s*분류|스팸\s*아님으로", re.I)


def pseudonym(key: str, kind: str, value: str) -> str:
    """같은 종류·같은 값이면 같은 가명 (HMAC-SHA256 앞 16자리)."""
    return hmac.new(key.encode("utf-8"), f"{kind}:{value}".encode("utf-8"), hashlib.sha256).hexdigest()[:PSEUDONYM_STORE_LEN]


def label(kind: str, pid: str) -> str:
    return f"[{KIND_LABELS[kind]}#{pid[:PSEUDONYM_SHOW_LEN]}]"


def _official_pattern(allow: Allowlist) -> re.Pattern:
    contacts = [re.escape(c).replace(r"\-", r"[\s-]?") for c in sorted(allow.contacts, key=len, reverse=True)]
    domains = "|".join(re.escape(d) for d in sorted(allow.domains, key=len, reverse=True))
    parts = contacts + [rf"(?:https?://)?(?:[a-z0-9-]+\.)*(?:{domains})(?:/[^\s)\]]*)?"] if domains else contacts
    return re.compile(r"(?<![\w.@-])(?:" + "|".join(parts) + r")(?![\w-]|\.\w)", re.I)


def scrub(text: str, key: str, markers: list[Marker], allow: Allowlist,
          seen: dict[str, str] | None = None) -> tuple[str, int]:
    """흔적을 뽑아 가명·원문 유지로 바꿉니다. 바꾼 자리는 보호해 뒤 규칙이 다시 건드리지 않게 합니다."""
    kept: list[str] = []
    secrets = 0

    def protect(replacement: str) -> str:
        kept.append(replacement)
        return f"\x00{len(kept) - 1}\x00"

    def hide(kind: str, value: str) -> str:
        if seen is not None and kind in ("contact", "referral_code") and len(value) >= 4:
            seen[value.lower()] = kind
        pid = pseudonym(key, kind, value)
        markers.append(Marker(kind=kind, pid=pid))
        return protect(label(kind, pid))

    def keep(kind: str, value: str) -> str:
        markers.append(Marker(kind=kind, value=value))
        return protect(value)

    def secret(_: re.Match) -> str:
        nonlocal secrets
        secrets += 1
        return protect("[인증정보 마스킹]")

    out = text
    for pattern in _SECRETS:
        out = pattern.sub(secret, out)
    # 허용 목록 (원문 유지)
    out = _official_pattern(allow).sub(lambda m: keep("official", m.group(0)), out)
    out = _ERROR_CODE.sub(lambda m: keep("error_code", m.group(0).upper()), out)
    if allow.event_codes:
        events = re.compile(r"\b(?:" + "|".join(re.escape(c) for c in allow.event_codes) + r")\b", re.I)
        out = events.sub(lambda m: keep("event_code", m.group(0).upper()), out)
    # 가명 처리 (넉넉하게). 전화번호는 버전 규칙보다 먼저: 415.555.0180이 버전으로 잡히지 않게
    out = _EMAIL.sub(lambda m: hide("contact", m.group(0).lower()), out)
    out = _LINK.sub(lambda m: hide("link", re.sub(r"^(?:https?://)?(?:www\.)?", "", m.group(0).lower()).rstrip("/.")), out)
    out = _ORDER.sub(lambda m: hide("order_no", re.sub(r"\D", "", m.group(0))), out)

    def phone(m: re.Match) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        # 국가 번호 표기가 달라도 같은 번호면 같은 가명: 뒤 10자리로 비교 (+1 415 555 0180 = 415.555.0180)
        return hide("contact", digits[-10:]) if len(digits) >= 9 else m.group(0)

    out = _IP.sub(lambda m: hide("uncertain", m.group(0)), out)
    out = _PHONE.sub(phone, out)
    out = _VERSION.sub(lambda m: keep("version", m.group(0)), out)

    def service(m: re.Match) -> str:
        name, gap, ident = m.group(1), m.group(2), m.group(3)
        bare = ident.lstrip("@").rstrip(".")
        if not ident.startswith("@") and not re.search(r"\d|[:：]|id|아이디", ident + gap, re.I) \
                and bare.lower() in _SERVICE_ID_STOP:
            return m.group(0)
        # 서비스 이름 표기(카톡/오픈채팅 등)가 달라도 같은 ID면 같은 가명
        return name + gap + hide("contact", bare.lower())

    out = _SERVICE_ID.sub(service, out)
    out = _REF_CODE.sub(lambda m: hide("referral_code", m.group(0)[4:]), out)
    out = _CODE_WORD.sub(lambda m: m.group(1) + hide("referral_code", m.group(2)), out)
    out = _UNCERTAIN.sub(lambda m: m.group(0) if _DATE.match(m.group(0)) else hide("uncertain", m.group(0)), out)
    while _SENTINEL.search(out):
        out = _SENTINEL.sub(lambda m: kept[int(m.group(1))], out)
    return out, secrets


@dataclass
class Prepared:
    """전처리 결과. 원래 값은 들어 있지 않습니다."""
    ticket_id: str
    channel: str
    created_at: str
    subject: MaskedText
    body: MaskedText
    markers: list[Marker] = field(default_factory=list)
    masked_count: int = 0
    injection: bool = False

    @property
    def text(self) -> MaskedText:
        return MaskedText((self.subject + "\n" + self.body).strip())

    def kinds(self, *kinds: str) -> list[Marker]:
        return [m for m in self.markers if m.kind in kinds]


def pseudonym_key() -> str:
    key = os.environ.get("PSEUDONYM_KEY")
    if not key:
        raise RuntimeError("PSEUDONYM_KEY가 없습니다. .env를 확인해 주세요.")
    return key


def preprocess(item: dict, key: str, allow: Allowlist | None = None) -> Prepared:
    """입력 한 건(에이전트가 읽는 다섯 필드)을 전처리합니다. 다른 필드는 읽지 않습니다."""
    allow = allow or load_allowlist()
    subject_raw, body_raw = normalize(item.get("subject")), normalize(item.get("body"))
    markers: list[Marker] = []
    seen: dict[str, str] = {}
    subject, s1 = scrub(subject_raw, key, markers, allow, seen)
    body, s2 = scrub(body_raw, key, markers, allow, seen)
    # 한 건 안에서 이미 가린 ID·코드가 서비스 이름 없이 다른 곳에 또 나오면 같은 가명으로 가립니다.
    for value, kind in sorted(seen.items(), key=lambda kv: -len(kv[0])):
        pattern = re.compile(rf"(?<![\w-]){re.escape(value)}(?![\w-])", re.I)
        tag = label(kind, pseudonym(key, kind, value))
        subject, body = pattern.sub(tag, subject), pattern.sub(tag, body)
    unique = list(dict.fromkeys(markers))
    return Prepared(
        ticket_id=item["ticket_id"], channel=item.get("channel", "queue"), created_at=item["created_at"],
        subject=MaskedText(subject), body=MaskedText(body), markers=unique,
        masked_count=sum(1 for m in markers if m.pid) + s1 + s2,
        injection=bool(INJECTION.search(subject_raw + "\n" + body_raw)),
    )
