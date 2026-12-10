"""통계 검증(Gate 2): 분할 컨포멀 예측으로 스팸/정상 판정을 다시 확인합니다 (규칙, AI 안 부름).

박재현 님의 `report_data/code/conformal_verifier.py`(Dual-Gate)를 우리 구조에 맞게 옮긴 것입니다.
- 비순응 점수: 스팸이면 1 - spam_score, 정상이면 spam_score
- p-value = (보정 점수 중 새 점수 이상인 개수 + 1) / (보정 개수 + 1). p > alpha인 분류만 예측 집합에 넣습니다.
- 예측 집합이 AI 분류와 같은 분류 하나일 때만 확정. 둘 다 들어가거나(AMBIGUOUS) 비면(EMPTY_SET) 사람 검토.

우리 쪽에서 바꾼 점
- 기준선(보정 점수)은 `data/calibration/<정책 버전>.json`에 두고 에이전트는 이 파일만 읽습니다.
  정답을 읽는 건 기준선을 만드는 `scripts/eval/build_calibration.py`뿐입니다(CLAUDE.md: 에이전트는 정답 필드를 읽지 않음).
- 기준선은 정책 버전마다 따로 둡니다. 정책이 바뀌면 점수 분포가 흔들리므로 다시 보정해야 합니다(정책 변경 재확인 절차).
- 기준선이 없으면 통계 검증을 건너뛰고 화면에 경고만 남깁니다(전부 사람 검토로 보내지 않음).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .rules import CONFORMAL_ALPHA, CONFORMAL_MIN

CALIBRATION_DIR = Path(__file__).resolve().parents[1] / "data" / "calibration"
LABELS = ("spam", "legitimate")


class CalibrationError(ValueError):
    pass


def label_of(category: str) -> str | None:
    """에이전트 분류 → 통계 검증의 두 분류. 보안·결제는 통계 검증 대상이 아닙니다."""
    if category == "spam":
        return "spam"
    if category in ("request", "incident"):
        return "legitimate"
    return None


def nonconformity(spam_score: float, label: str) -> float:
    if not 0 <= spam_score <= 1:
        raise ValueError("spam_score는 0~1이어야 합니다.")
    if label == "spam":
        return 1.0 - spam_score
    if label == "legitimate":
        return spam_score
    raise CalibrationError(f"지원하지 않는 분류: {label}")


@dataclass
class ConformalVerifier:
    alpha: float = CONFORMAL_ALPHA
    scores: dict[str, list[float]] = field(default_factory=lambda: {label: [] for label in LABELS})
    meta: dict = field(default_factory=dict)

    def fit(self, pairs: list[tuple[float, str]], min_count: int = CONFORMAL_MIN) -> "ConformalVerifier":
        """(spam_score, 정답 분류) 쌍으로 기준선을 만듭니다. 분류마다 min_count건 이상 필요합니다."""
        self.scores = {label: [] for label in LABELS}
        for score, label in pairs:
            self.scores[label].append(round(nonconformity(score, label), 6))
        for label in LABELS:
            if len(self.scores[label]) < min_count:
                raise CalibrationError(f"{label} 보정 데이터 부족: {len(self.scores[label])}건 (최소 {min_count}건)")
        return self

    def predict(self, spam_score: float) -> dict:
        p_values, prediction = {}, []
        for label in LABELS:
            test = nonconformity(spam_score, label)
            scores = self.scores[label]
            p = (sum(s >= test for s in scores) + 1) / (len(scores) + 1)
            p_values[label] = round(p, 4)
            if p > self.alpha:
                prediction.append(label)
        status = {0: "EMPTY_SET", 1: "SINGLE_CLASS"}.get(len(prediction), "AMBIGUOUS")
        return {"prediction_set": prediction, "p_values": p_values, "alpha": self.alpha, "status": status}

    def check(self, category: str, spam_score: float) -> dict:
        """AI 분류와 통계 예측 집합이 맞는지. confirmed=False면 사람 검토로 보냅니다."""
        label = label_of(category)
        result = self.predict(spam_score)
        return {**result, "label": label, "spam_score": round(spam_score, 4),
                "confirmed": result["prediction_set"] == [label]}

    def save(self, path: Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {**self.meta, "alpha": self.alpha, "counts": {k: len(v) for k, v in self.scores.items()},
                "scores": self.scores}
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: Path) -> "ConformalVerifier":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        meta = {k: v for k, v in data.items() if k not in ("alpha", "counts", "scores")}
        return cls(alpha=data.get("alpha", CONFORMAL_ALPHA), scores={k: data["scores"][k] for k in LABELS}, meta=meta)


def calibration_path(policy_version: str, mode: str, directory: Path = CALIBRATION_DIR) -> Path:
    return Path(directory) / f"{policy_version}_{mode}.json"


def load_verifier(policy_version: str, mode: str, directory: Path = CALIBRATION_DIR) -> ConformalVerifier | None:
    """이 정책 버전·판단 방식의 기준선. 없으면 None (통계 검증 건너뜀, 경고만)."""
    path = calibration_path(policy_version, mode, directory)
    return ConformalVerifier.load(path) if path.exists() else None
