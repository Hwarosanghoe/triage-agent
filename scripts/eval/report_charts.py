"""최종 보고서용 그래프 4종(PNG)과 산출 근거 요약(Markdown)을 만듭니다.

시험용 세트 잠금 규칙 때문에 **데이터 파일(tickets.jsonl)을 읽지 않고**, 평가가 이미 출력한 결과 JSON만 입력으로 받습니다.
- `scripts/eval/run_golden.py`가 쓴 실행 로그 (`{"metrics": {...}, ...}`), 또는
- `scripts/eval/eval_clusters.py`의 표준 출력을 저장한 파일 (지표 dict가 맨 앞에 오고 뒤에 실패 목록 줄이 붙어도 됨)

    python -m scripts.eval.report_charts \\
        --on logs/eval/golden-en-run.log --off logs/eval/golden-en-off-run.log --rule logs/eval/golden-en-rule-run.log \\
        --label "영어 시험용 150건" --minutes-per-decision 3 --out docs/report

만드는 것 (`--out` 폴더):
1. 1_spam_accuracy.png   스팸·정상 판정 성능과 정상 문의 오탐률 (Gemini, 통계 검증 켬)
2. 2_gate2_on_off.png    통계 검증(Gate 2) 켬·끔 비교
3. 3_vs_keyword.png      키워드 기준선(규칙 모드) 대비 AI
4. 4_decisions_time.png  건별 처리 vs 묶음 처리의 승인 결정 수와 (가정값으로 계산한) 시간
5. summary.md            그래프마다 숫자, 계산식, 입력 파일

시간 절감은 실측이 아닙니다. 결정 1번에 걸리는 시간(`--minutes-per-decision`)을 가정해 곱한 값이며, 그래프와 요약에 가정이라고 적습니다.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402,F401

# 색: 비교 대상 두 개는 파랑(주 대상)·주황(비교), 기준선은 회색. 주황·회색은 밝은 바탕 대비가 3:1 미만이라 막대마다 값을 적습니다.
BLUE, ORANGE, GRAY = "#257de0", "#f47230", "#8c959c"
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({
    "font.family": ["Malgun Gothic", "AppleGothic", "NanumGothic", "Noto Sans CJK KR", "DejaVu Sans"],
    "axes.unicode_minus": False, "font.size": 10, "text.color": INK, "axes.labelcolor": MUTED,
    "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": GRID,
})


def load_metrics(path: Path) -> dict:
    """결과 파일에서 지표 dict를 꺼냅니다. 맨 앞 JSON 객체만 읽습니다."""
    text = path.read_text(encoding="utf-8").lstrip()
    data, _ = json.JSONDecoder().raw_decode(text)
    metrics = data.get("metrics", data)
    if "spam_gate" not in metrics:
        raise SystemExit(f"{path}: 평가 지표(spam_gate 등)가 없는 파일입니다. run_golden 로그나 eval_clusters 출력을 넣어 주세요.")
    return metrics


def pct(x: float) -> float:
    return round(100 * x, 1)


def _style(ax, ylabel: str = "", ymax: float | None = None) -> None:
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(axis="both", length=0)
    if ylabel == "%":
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))
        ax.set_yticks(range(0, 101, 20))
    elif ylabel:  # 건·번·분: 막대 위에 값을 적으므로 눈금은 뺍니다
        ax.set_yticks([])
        ax.grid(False)
    if ymax is not None:
        ax.set_ylim(0, ymax)


def _bars(ax, labels, series, fmt="{:.1f}%", ymax=None):
    """series: [(이름, 색, 값 목록)]. 막대 위에 값을 적습니다."""
    n = len(series)
    width = 0.8 / n
    for i, (name, color, values) in enumerate(series):
        xs = [x + (i - (n - 1) / 2) * width for x in range(len(labels))]
        bars = ax.bar(xs, values, width * 0.92, color=color, label=name, zorder=2)
        for bar, value in zip(bars, values):
            ax.annotate(fmt.format(value), (bar.get_x() + bar.get_width() / 2, bar.get_height()),
                        xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=9, color=INK)
    ax.set_xticks(range(len(labels)), labels)
    if ymax is not None:
        ax.set_ylim(0, ymax)
    if n > 1:
        ax.legend(frameon=False, loc="upper left", bbox_to_anchor=(0, 1.0), ncol=n, fontsize=9)


def _save(fig, path: Path, title: str, note: str) -> None:
    fig.suptitle(title, x=0.02, y=0.98, ha="left", fontsize=13, fontweight="bold")
    fig.tight_layout(rect=(0, 0.1, 1, 0.94))
    fig.text(0.02, 0.01, note, ha="left", va="bottom", fontsize=8, color=MUTED, wrap=True)
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def chart_accuracy(m: dict, label: str, path: Path) -> dict:
    g = m["spam_gate"]
    legit_auto = g["TN"] + g["FP"]
    rows = {"스팸 정밀도": pct(g["precision"]), "스팸 재현율": pct(g["recall"]), "분류 정확도 (5종)": pct(m["category_accuracy"])}
    fig, (left, right) = plt.subplots(1, 2, figsize=(9, 4), gridspec_kw={"width_ratios": [3, 2]})
    _style(left, "%", 112)
    _bars(left, list(rows), [("Gemini", BLUE, list(rows.values()))])
    left.set_title("얼마나 정확히 잡나", loc="left", fontsize=10, color=MUTED)
    _style(right, "건", None)
    counts = [g["TN"], g["FP"]]
    bars = right.bar(["정상으로 판정", "스팸으로 오탐"], counts, 0.55, color=[BLUE, ORANGE], zorder=2)
    for bar, value in zip(bars, counts):
        right.annotate(f"{value}건", (bar.get_x() + bar.get_width() / 2, bar.get_height()), xytext=(0, 3),
                       textcoords="offset points", ha="center", fontsize=9)
    right.set_ylim(0, max(counts) * 1.2)
    right.set_title(f"정상 문의 {legit_auto}건 (자동 판정분) 중 오탐률 {pct(g['FPR'])}%", loc="left", fontsize=10, color=MUTED)
    _save(fig, path, f"스팸·정상 판정 성능 ({label}, Gemini, 통계 검증 켬)",
          "스팸 정밀도 = 스팸이라 한 것 중 실제 스팸, 재현율 = 실제 스팸 중 잡은 비율, 오탐률 = 정상 문의를 스팸으로 판정한 비율. "
          f"검토 큐로 넘긴 {g['review']}건과 보안 경로 {g['security']}건은 자동 판정에서 뺌.")
    return {"rows": rows, "gate": g}


def chart_gate(on: dict, off: dict, label: str, path: Path) -> dict:
    a, b = on["spam_gate"], off["spam_gate"]
    names = ["자동 판정 비율", "정상 문의 오탐률", "자동 판정 중 틀린 비율"]
    keys = ["coverage", "FPR", "selective_risk"]
    fig, (left, right) = plt.subplots(1, 2, figsize=(9, 4), gridspec_kw={"width_ratios": [3, 1.4]})
    _style(left, "%", 125)
    _bars(left, names, [("켬", BLUE, [pct(a[k]) for k in keys]), ("끔", ORANGE, [pct(b[k]) for k in keys])])
    _style(right, "건")
    _bars(right, ["사람 검토로 넘긴 건"], [("켬", BLUE, [a["review"]]), ("끔", ORANGE, [b["review"]])], fmt="{:.0f}건",
          ymax=max(a["review"], b["review"], 1) * 1.3)
    right.get_legend().remove()
    right.set_yticks([])
    _save(fig, path, f"통계 검증(Gate 2) 켬·끔 비교 ({label})",
          "통계 검증은 확신이 부족한 판정을 자동 처리하지 않고 사람 검토로 넘깁니다(기권). "
          "자동 판정 비율 = 자동 판정 건 / 전체, 자동 판정 중 틀린 비율 = 자동 판정 중 오답 비율.")
    return {"on": a, "off": b}


def chart_keyword(ai: dict, rule: dict, label: str, path: Path) -> dict:
    def row(m):
        t = m["cluster_pairs_by_type"]
        return [pct(m["cluster_pairs_planted"]["recall"]), pct(t["abuse_campaign"]["recall"]), pct(t["repeat"]["recall"]),
                pct(m["category_accuracy"]), pct(m["spam_gate"]["precision"]), pct(m["spam_gate"]["recall"])]
    names = ["묶음 재현율\n(전체)", "캠페인\n묶음", "반복 문의\n묶음", "분류\n정확도", "스팸\n정밀도", "스팸\n재현율"]
    a, b = row(ai), row(rule)
    fig, ax = plt.subplots(figsize=(9, 4))
    _style(ax, "%", 125)
    _bars(ax, names, [("키워드 규칙 (AI 없음)", GRAY, b), ("AI (Gemini)", BLUE, a)])
    _save(fig, path, f"키워드 기준선 대비 AI 판단 ({label})",
          "같은 파이프라인에서 AI 판단 자리(분류, 같은 묶음 판단)만 키워드·정확 일치 규칙으로 바꾼 것이 기준선입니다. "
          "묶음 재현율 = 정답 묶음의 같은 묶음 쌍 중 맞게 묶은 비율(정답이 불확실한 배경 문의 쌍 제외).")
    return {"names": [n.replace("\n", " ") for n in names], "ai": a, "rule": b}


def chart_decisions(m: dict, label: str, minutes: float, path: Path) -> dict:
    d = m["decisions"]
    per_ticket = d["tickets"]
    bundled = d["clusters"] + d["singles"]
    saved = per_ticket - bundled
    fig, (left, right) = plt.subplots(1, 2, figsize=(9, 4))
    _style(left, "번")
    _bars(left, ["건별 처리", "묶음 처리"], [("결정 수", BLUE, [per_ticket, bundled])], fmt="{:.0f}번", ymax=per_ticket * 1.2)
    left.patches[0].set_color(GRAY)
    left.set_title(f"승인 결정 수: {saved}번 ({pct(saved / per_ticket)}%) 줄어듦", loc="left", fontsize=10, color=MUTED)
    _style(right, "분")
    _bars(right, ["건별 처리", "묶음 처리"], [("시간", BLUE, [per_ticket * minutes, bundled * minutes])], fmt="{:.0f}분",
          ymax=per_ticket * minutes * 1.2)
    right.patches[0].set_color(GRAY)
    right.set_title(f"가정: 결정 1번에 {minutes:g}분 (실측 아님)", loc="left", fontsize=10, color=MUTED)
    _save(fig, path, f"사람이 내릴 결정 수와 시간 ({label})",
          f"건별 처리 = 접수 {per_ticket}건을 한 건씩 판단. 묶음 처리 = 묶음 {d['clusters']}개 + 묶이지 않은 건 {d['singles']}건. "
          "시간은 결정 수 × 가정값입니다. 묶음 하나를 검토하는 데 한 건보다 오래 걸릴 수 있어 실제 절감은 이보다 작을 수 있습니다.")
    return {"per_ticket": per_ticket, "bundled": bundled, "clusters": d["clusters"], "singles": d["singles"], "saved": saved}


def summary(label, files, minutes, acc, gate, kw, dec) -> str:
    g = acc["gate"]
    on, off = gate["on"], gate["off"]
    lines = [f"# 보고서 그래프 산출 근거 ({label})", "",
             "모든 숫자는 아래 평가 결과 파일에서 그대로 읽었습니다. 데이터 파일(시험용 세트)은 읽지 않았습니다.", ""]
    lines += [f"- {k}: `{v}`" for k, v in files.items()]
    lines += ["", "## 1. 스팸·정상 판정 성능 (`1_spam_accuracy.png`)", "",
              "| 지표 | 값 | 계산 |", "|---|---|---|",
              f"| 스팸 정밀도 | {acc['rows']['스팸 정밀도']}% | 스팸 판정 맞음 {g['TP']} / (맞음 {g['TP']} + 오탐 {g['FP']}) |",
              f"| 스팸 재현율 | {acc['rows']['스팸 재현율']}% | 잡은 스팸 {g['TP']} / (잡은 {g['TP']} + 놓친 {g['FN']}) |",
              f"| 정상 문의 오탐률 | {pct(g['FPR'])}% | 오탐 {g['FP']} / (오탐 {g['FP']} + 정상 판정 {g['TN']}) |",
              f"| 분류 정확도 (5종) | {acc['rows']['분류 정확도 (5종)']}% | 장애·요청·스팸·결제·보안 분류가 정답과 같은 비율 |",
              "", f"검토 큐로 넘긴 {g['review']}건, 보안 경로 {g['security']}건은 자동 판정이 아니라 위 계산에서 뺐습니다.",
              "", "## 2. 통계 검증(Gate 2) 켬·끔 (`2_gate2_on_off.png`)", "",
              "| 지표 | 켬 | 끔 |", "|---|---|---|",
              f"| 자동 판정 비율 | {pct(on['coverage'])}% | {pct(off['coverage'])}% |",
              f"| 정상 문의 오탐률 | {pct(on['FPR'])}% | {pct(off['FPR'])}% |",
              f"| 자동 판정 중 틀린 비율 | {pct(on['selective_risk'])}% | {pct(off['selective_risk'])}% |",
              f"| 사람 검토로 넘긴 건 | {on['review']} | {off['review']} |",
              f"| 오탐 / 놓친 스팸 | {on['FP']} / {on['FN']} | {off['FP']} / {off['FN']} |",
              "", "읽는 법: 켰을 때 오탐·놓친 스팸이 줄었다면 기권이 오류를 막은 것이고, 같다면 사람 검토만 늘어난 것입니다.",
              "", "## 3. 키워드 기준선 대비 (`3_vs_keyword.png`)", "",
              "| 지표 | 키워드 규칙 | AI | 차이 |", "|---|---|---|---|"]
    lines += [f"| {n} | {r}% | {a}% | {a - r:+.1f}%p |" for n, r, a in zip(kw["names"], kw["rule"], kw["ai"])]
    lines += ["", "## 4. 승인 결정 수와 시간 (`4_decisions_time.png`)", "",
              "| 항목 | 건별 처리 | 묶음 처리 |", "|---|---|---|",
              f"| 사람이 내릴 결정 수 | {dec['per_ticket']}번 | {dec['bundled']}번 (묶음 {dec['clusters']} + 개별 {dec['singles']}) |",
              f"| 시간 (가정: 결정 1번 {minutes:g}분) | {dec['per_ticket'] * minutes:g}분 | {dec['bundled'] * minutes:g}분 |",
              "", f"결정 수는 {dec['saved']}번({pct(dec['saved'] / dec['per_ticket'])}%) 줄어듭니다. "
              "시간은 실측이 아니라 결정 수에 가정값을 곱한 것입니다. 묶음 하나를 검토하는 시간이 한 건보다 길 수 있습니다.", ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="보고서용 평가 그래프 (평가 결과 파일만 읽음)")
    parser.add_argument("--on", type=Path, required=True, help="Gemini, 통계 검증 켬 결과")
    parser.add_argument("--off", type=Path, required=True, help="Gemini, 통계 검증 끔 결과")
    parser.add_argument("--rule", type=Path, required=True, help="규칙 모드(키워드 기준선) 결과")
    parser.add_argument("--label", default="시험용 세트")
    parser.add_argument("--minutes-per-decision", type=float, default=3.0, help="시간 계산 가정값 (분)")
    parser.add_argument("--out", type=Path, default=Path("docs/report"))
    args = parser.parse_args()
    on, off, rule = load_metrics(args.on), load_metrics(args.off), load_metrics(args.rule)
    args.out.mkdir(parents=True, exist_ok=True)
    acc = chart_accuracy(on, args.label, args.out / "1_spam_accuracy.png")
    gate = chart_gate(on, off, args.label, args.out / "2_gate2_on_off.png")
    kw = chart_keyword(on, rule, args.label, args.out / "3_vs_keyword.png")
    dec = chart_decisions(on, args.label, args.minutes_per_decision, args.out / "4_decisions_time.png")
    files = {"통계 검증 켬": args.on.as_posix(), "통계 검증 끔": args.off.as_posix(), "키워드 규칙": args.rule.as_posix()}
    (args.out / "summary.md").write_text(summary(args.label, files, args.minutes_per_decision, acc, gate, kw, dec),
                                         encoding="utf-8")
    print(f"그래프 4개와 summary.md를 {args.out}에 저장했습니다.")


if __name__ == "__main__":
    main()
