"""통계 검증(Gate 2) 기준선 만들기: 개발용 실행 결과의 spam_score + 개발용 정답 → data/calibration/<정책 버전>_<모드>.json

    python -m scripts.eval.build_calibration --runs logs/runs/dev-gemini.json logs/runs/handmade-dev-gemini.json

- 정답 필드(category)를 읽는 건 이 스크립트뿐입니다. 에이전트는 만들어진 점수 기준선만 읽습니다.
- 시험지(golden)는 쓰지 않습니다. 박재현 님의 calibration.json도 쓰지 않습니다(우리 시험지와 겹칠 수 있음).
- 실행 결과의 정책 버전이 모두 같아야 합니다. 정책이 바뀌면 그 정책으로 다시 돌린 결과로 다시 만듭니다.
- 표준 분할 컨포멀대로, 통계 검증 단계까지 오는 건(AI가 스팸·일반 문의·장애로 분류, 사전 필터 통과) 전부를
  정답 분류로 씁니다. 박재현 님 코드는 정책 판정이 정답과 맞은 건만 쓰는데, 그러면 어려운 건이 빠져
  기준선이 실제보다 낙관적이 되어 이쪽을 택했습니다(DECISION_LOG.md).
- 출력은 건수만 보여 줍니다.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from agent.conformal import CALIBRATION_DIR, ConformalVerifier, calibration_path, label_of
from agent.rules import CONFORMAL_MIN

ROOT = Path(__file__).resolve().parents[2]


def truth_labels(batch_path: Path) -> dict[str, str]:
    """개발용 정답: 스팸 → spam, 일반 문의·장애 → legitimate. 보안·결제는 통계 검증 대상이 아니라 뺍니다."""
    out = {}
    for line in Path(batch_path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            label = label_of(row.get("category"))
            if label:
                out[row["ticket_id"]] = label
    return out


def pairs_from_run(run: dict, truth: dict[str, str]) -> list[tuple[float, str]]:
    pairs = []
    for t in run["tickets"]:
        if t["ticket_id"] not in truth or label_of(t.get("category")) is None:
            continue
        if t.get("gate0") or t.get("spam_score") is None:
            continue
        pairs.append((float(t["spam_score"]), truth[t["ticket_id"]]))
    return pairs


def build(run_paths: list[Path], out_dir: Path = CALIBRATION_DIR, min_count: int = CONFORMAL_MIN) -> tuple[Path, dict]:
    runs = [json.loads(Path(p).read_text(encoding="utf-8")) for p in run_paths]
    versions = {r["meta"].get("policy_version") for r in runs}
    modes = {r["meta"].get("mode") for r in runs}
    if len(versions) != 1 or None in versions:
        raise SystemExit(f"실행 결과의 정책 버전이 다르거나 없습니다: {sorted(map(str, versions))}")
    if len(modes) != 1:
        raise SystemExit(f"실행 모드가 섞였습니다: {sorted(modes)}")
    pairs, sources = [], []
    for path, run in zip(run_paths, runs):
        batch = ROOT / run["meta"]["batch"].replace("\\", "/")
        if "golden" in batch.parts:
            raise SystemExit("시험지(golden) 실행 결과로는 기준선을 만들지 않습니다.")
        got = pairs_from_run(run, truth_labels(batch))
        pairs += got
        sources.append({"run": Path(path).name, "count": len(got)})
    version, mode = versions.pop(), modes.pop()
    verifier = ConformalVerifier(meta={"policy_version": version, "mode": mode, "built_from": sources}).fit(pairs, min_count)
    path = verifier.save(calibration_path(version, mode, out_dir))
    return path, {k: len(v) for k, v in verifier.scores.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description="통계 검증 기준선 만들기 (개발용만)")
    parser.add_argument("--runs", type=Path, nargs="+", required=True)
    args = parser.parse_args()
    path, counts = build(args.runs)
    print(json.dumps({"saved": str(path.relative_to(ROOT)), "counts": counts}, ensure_ascii=False))


if __name__ == "__main__":
    main()
