"""운영 정책 문서(docs/spam_policy.md)의 조항 번호와 결론.

번호는 README 4절 표처럼 절·항목 순서로 매깁니다 (P1.1 ~ P3.1).
`check_clause`는 AI가 댄 조항이 문서에 실제로 있는지, 결론이 분류와 맞는지 코드로 확인합니다.
`policy_version`은 정책 내용의 해시로, 실행 결과·로그·분류 캐시 키에 남깁니다 (정책 변경 재확인 절차, README 6절).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

POLICY_PATH = Path(__file__).resolve().parents[1] / "docs" / "spam_policy.md"
_SECTION = re.compile(r"^##\s+(\d+)\.\s.*\(`([A-Z_]+)`\)", re.M)
_ITEM = re.compile(r"^-\s+\*\*(.+?):\*\*[ \t]*(.*)$", re.M)
_COMMENT = re.compile(r"<!--.*?-->", re.S)

# 분류 → 허용되는 결론
CATEGORY_VERDICT = {"spam": "SPAM", "security": "SECURITY_ESCALATION"}


@dataclass(frozen=True)
class Clause:
    number: str
    name: str
    verdict: str
    text: str = ""          # 조항 본문 (분류 프롬프트에 그대로 들어감)


def _read(path: Path) -> str:
    """줄바꿈(CRLF/LF)과 줄 끝 공백 차이로 버전이 바뀌지 않게 정리하고, 출처 주석(<!-- -->)은 뺍니다."""
    text = Path(path).read_text(encoding="utf-8").replace("\r\n", "\n")
    text = _COMMENT.sub("", text)
    return "\n".join(line.rstrip() for line in text.split("\n")).strip() + "\n"


def policy_version(path: Path = POLICY_PATH) -> str:
    """정책 버전: 정리한 정책 내용의 SHA-256 앞 12자리."""
    return hashlib.sha256(_read(path).encode("utf-8")).hexdigest()[:12]


def load_clauses(path: Path = POLICY_PATH) -> dict[str, Clause]:
    return _load_clauses(str(Path(path).resolve()))


@lru_cache(maxsize=8)
def _load_clauses(path: str) -> dict[str, Clause]:
    text = _read(Path(path))
    sections = list(_SECTION.finditer(text))
    clauses = {}
    for index, section in enumerate(sections):
        end = sections[index + 1].start() if index + 1 < len(sections) else len(text)
        for order, item in enumerate(_ITEM.finditer(text, section.end(), end), 1):
            number = f"P{section.group(1)}.{order}"
            clauses[number] = Clause(number, item.group(1).strip(), section.group(2), item.group(2).strip())
    if not clauses:
        raise ValueError(f"정책 문서에서 조항을 찾지 못했습니다: {path}")
    return clauses


@dataclass(frozen=True)
class ClauseCheck:
    ok: bool
    verdict: str | None      # 조항의 결론 (SPAM / HUMAN_REVIEW / SECURITY_ESCALATION)
    reason: str


def check_clause(category: str, clause: str | None, path: Path = POLICY_PATH) -> ClauseCheck:
    """스팸·보안은 맞는 결론의 조항이 있어야 합니다. 다른 분류에 SPAM·보안 조항이 붙으면 실패입니다.
    HUMAN_REVIEW(P2.x) 조항은 분류와 상관없이 ok이며, 결론으로 검토 큐에 보내게 합니다."""
    clauses = load_clauses(path)
    clause = (clause or "").strip().upper() or None
    if clause in (None, "NONE"):
        if category in CATEGORY_VERDICT:
            return ClauseCheck(False, None, f"{category} 분류에 정책 조항 번호가 없습니다")
        return ClauseCheck(True, None, "조항 필요 없음")
    found = clauses.get(clause)
    if found is None:
        return ClauseCheck(False, None, f"정책 문서에 없는 조항 번호입니다: {clause}")
    if found.verdict == "HUMAN_REVIEW":
        return ClauseCheck(True, found.verdict, f"{clause} {found.name}: 사람 검토")
    expected = CATEGORY_VERDICT.get(category)
    if expected != found.verdict:
        return ClauseCheck(False, found.verdict, f"{clause}의 결론({found.verdict})이 분류({category})와 맞지 않습니다")
    return ClauseCheck(True, found.verdict, f"{clause} {found.name}")


def clause_table(path: Path = POLICY_PATH) -> str:
    """프롬프트에 넣을 조항 목록 (번호·이름·결론·본문). 정책 본문이 바뀌면 AI가 보는 기준도 바뀝니다."""
    return "\n".join(f"- {c.number} {c.name} → {c.verdict}: {c.text}" for c in load_clauses(path).values())


def clause_numbers(path: Path = POLICY_PATH) -> list[str]:
    return list(load_clauses(path))
