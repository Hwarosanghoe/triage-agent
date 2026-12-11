"""AI가 맡는 판단 네 가지(분류, 같은 묶음 판단, 같은 조직 확인, 초안)의 두 가지 구현.

- GeminiJudge: agent/llm.py를 거쳐 Gemini에 묻습니다. 판단 하나당 호출 하나.
- RuleJudge: AI 없이 키워드·흔적 규칙으로 대신합니다. 테스트, 호출 한도 절약, 평가의 키워드 기준선에 씁니다.

두 구현 모두 마스킹된 `Prepared`만 받습니다. 판정(경로, 승인, 우선순위)은 여기서 하지 않습니다.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Protocol

from . import prompts
from .llm import LLM
from .markers import Prepared
from .policy import POLICY_PATH, policy_version
from .rules import RULE_BUNDLE_KINDS, billing_rule, security_rule
from .safety import MaskedText


class Judge(Protocol):
    name: str

    def classify(self, p: Prepared) -> dict: ...
    def same_cluster(self, new: Prepared, rep: Prepared, cluster_type: str) -> dict: ...
    def draft(self, cluster_type: str, members: list[Prepared]) -> str | None: ...


# ── 규칙 판단 (키워드 기준선) ──────────────────────────

_WORD = re.compile(r"[a-z0-9가-힣]{2,}")
_STOP = set("the and for you your with this that have are was not can our from please hello dear team support customer "
            "issue problem help thanks thank would could any regarding about will been has into them they their "
            "안녕하세요 감사합니다 문의 확인 부탁드립니다 부탁드려요".split())
_PROMO = re.compile(r"부업|고수익|수익|투자|무료|당첨|리딩방|대출|할인|earn|income|bonus|prize|winner|crypto|offer|claim|"
                    r"exclusive|profit|discount|cheap|deal|viagra|cialis|meds\b|pharmacy|pills?|prescription|mortgage|"
                    r"loan|stock|software|oem|casino|refinanc|viagra|vicodin|xanax", re.I)
_THEMES = [("P1.1", re.compile(r"viagra|cialis|pharm|meds\b|pills?|prescription|vicodin|xanax|약", re.I)),
           ("P1.3", re.compile(r"software|windows|office|adobe|photoshop|oem|license", re.I)),
           ("P1.2", re.compile(r"mortgage|stock|invest|loan|refinanc|profit|income|cash|부업|수익|투자|대출|리딩", re.I))]
_INCIDENT = re.compile(r"오류|에러|장애|안\s*[돼되]|실패|접속|튕|먹통|error|fail|down|outage|cannot|can't|unable|timeout|"
                       r"crash|broken|not (?:working|loading)|stuck|\b5\d\d\b", re.I)
_QUESTION = re.compile(r"\?|어떻게|어디|방법|가능한가|how (?:do|can)|where|is there|can i|could you", re.I)


def words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


class RuleJudge:
    policy_path = POLICY_PATH   # 규칙 판단은 정책 본문을 읽지 않지만, 조항 확인은 이 정책으로 합니다

    name = "rule"

    def classify(self, p: Prepared) -> dict:
        text = p.text
        if security_rule(text):
            return {"category": "security", "policy_clause": "P3.1", "confidence": 0.8, "spam_score": 0.5, "reason": "보안 키워드"}
        if billing_rule(text):
            return {"category": "billing", "policy_clause": "NONE", "confidence": 0.8, "spam_score": 0.1, "reason": "결제 키워드"}
        has_trace = any(m.kind in RULE_BUNDLE_KINDS for m in p.markers)
        if _PROMO.search(text) and (has_trace or len(_PROMO.findall(text)) >= 2):
            clause = next((c for c, pattern in _THEMES if pattern.search(text)), "P1.4")
            return {"category": "spam", "policy_clause": clause, "confidence": 0.7, "spam_score": 0.8, "reason": "광고 키워드와 흔적"}
        if _INCIDENT.search(text) or p.kinds("error_code"):
            return {"category": "incident", "policy_clause": "NONE", "confidence": 0.6, "spam_score": 0.2, "reason": "장애 키워드"}
        # 광고 단어가 하나라도 있으면 스팸 점수를 조금 올립니다(규칙 모드의 키워드 기준선)
        score = 0.4 if _PROMO.search(text) else 0.2
        return {"category": "request", "policy_clause": "NONE", "confidence": 0.6, "spam_score": score, "reason": "기본값: 일반 문의"}

    def same_cluster(self, new: Prepared, rep: Prepared, cluster_type: str) -> dict:
        shared_codes = {m.value for m in new.kinds("error_code")} & {m.value for m in rep.kinds("error_code")}
        score = jaccard(words(new.text), words(rep.text))
        if cluster_type == "incident" and shared_codes:
            code = sorted(shared_codes)[0]
            return {"same": True, "confidence": 0.9, "evidence_markers": [code], "evidence_quote": _quote(new, code),
                    "reason": "같은 오류 코드"}
        threshold = {"incident": 0.25, "repeat": 0.3, "abuse_campaign": 0.5}[cluster_type]
        same = score >= threshold
        common = sorted(words(new.text) & words(rep.text), key=len, reverse=True)
        return {"same": same, "confidence": 0.7 if same else 0.3, "evidence_markers": [],
                "evidence_quote": _quote(new, common[0]) if common else "", "reason": f"단어 겹침 {score:.2f}"}

    def draft(self, cluster_type: str, members: list[Prepared]) -> str | None:
        return None


def _quote(p: Prepared, needle: str) -> str:
    text = str(p.text)
    at = text.lower().find(needle.lower())
    if at < 0:
        return ""
    return text[max(0, at - 10): at + len(needle) + 10].strip()


# ── Gemini 판단 ──────────────────────────────────────

class GeminiJudge:
    name = "gemini"

    def __init__(self, llm: LLM | None = None, policy_path: Path = POLICY_PATH):
        self.llm = llm or LLM()
        self.policy_path = Path(policy_path)
        self.policy_version = policy_version(self.policy_path)

    def classify(self, p: Prepared) -> dict:
        # 정책 본문이 프롬프트에 들어가고, 캐시 키에도 정책 버전을 넣어 정책이 바뀌면 예전 답을 쓰지 않습니다
        out = self.llm.generate_json(prompts.classify_instruction(self.policy_path), [p.text],
                                     prompts.classify_schema(self.policy_path), purpose="classify",
                                     cache_tag=f"policy:{self.policy_version}")
        return _clean_classify(out, prompts.clauses(self.policy_path))

    def same_cluster(self, new: Prepared, rep: Prepared, cluster_type: str) -> dict:
        out = self.llm.generate_json(prompts.same_cluster_instruction(cluster_type), [new.text, rep.text],
                                     prompts.SAME_SCHEMA, purpose=f"same_cluster:{cluster_type}")
        return {"same": bool(out.get("same")), "confidence": _num(out.get("confidence")),
                "evidence_markers": [str(x) for x in out.get("evidence_markers") or []],
                "evidence_quote": str(out.get("evidence_quote") or ""), "reason": str(out.get("reason") or "")}

    def draft(self, cluster_type: str, members: list[Prepared]) -> str | None:
        if cluster_type not in ("incident", "repeat"):
            return None
        texts = [MaskedText(m.text[:600]) for m in members[:5]]
        out = self.llm.generate_json(prompts.draft_instruction(cluster_type), texts, prompts.DRAFT_SCHEMA,
                                     purpose=f"draft:{cluster_type}")
        return str(out.get("draft") or "") or None


def _num(value) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return 0.0


def _clean_classify(out: dict, allowed: list[str] | None = None) -> dict:
    category = out.get("category") if out.get("category") in prompts.CATEGORIES else "request"
    clause = out.get("policy_clause") if out.get("policy_clause") in (allowed or prompts.CLAUSES) else "NONE"
    confidence = _num(out.get("confidence"))
    # spam_score가 없으면(예전 캐시 등) 분류와 확신도로 대신 만듭니다
    fallback = confidence if category == "spam" else 1.0 - confidence
    spam_score = _num(out["spam_score"]) if out.get("spam_score") is not None else fallback
    return {"category": category, "policy_clause": clause, "confidence": confidence,
            "spam_score": round(spam_score, 4), "reason": str(out.get("reason") or "")}
