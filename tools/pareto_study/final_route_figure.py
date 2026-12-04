"""Render the selection frontier including human review re-entry, from public aggregates only."""
import argparse
from collections import defaultdict
from pathlib import Path

from clue.core import read_json
from tools.pareto_study.figures import LINE, MUTED, NAVY, TEAL, rule, setup_font, text


def draw(report, out):
    import matplotlib.pyplot as plt

    reports = report["policies"]
    strata = report["reference_strata"]
    selected = report["shadow_priority_ids"]
    if not selected or report["official"]["calculated"] or report["external_automatic_release_approved"]:
        raise ValueError("expected a selection-only shadow frontier")
    normal = {r["risk"]["normal_preparation"] for r in reports.values()}
    if len(normal) != 1:
        raise ValueError("normal preparation varies; add an axis before plotting")
    # Each row fixes both risk counts. The horizontal axis supplies the remaining objective.
    points = defaultdict(list)
    for key, r in reports.items():
        risk = r["risk"]
        points[(risk["high_no_display"], risk["low_no_display"], r["final_review_requests"])].append(key)
    levels = sorted({(h, l) for h, l, _ in points})
    y = {level: len(levels) - i - 1 for i, level in enumerate(levels)}
    front = set(report["shadow_eligible_frontier"])
    fig = plt.figure(figsize=(14, 7.6))
    text(fig, .05, .942, "CLUE   /   투자 기사 정책 검증", 12, TEAL)
    text(fig, .05, .862, "인용 검사 후 사람에게 돌아온 기사까지 반영한 파레토 전선", 27)
    text(fig, .05, .790,
         f"선택 기사 {report['articles']}건   ·   사전 지정 정책 {len(reports)}개   ·   "
         f"독립 판정 {report['independent_reference_n']}건", 15, MUTED)
    rule(fig, .744)
    text(fig, .05, .686, "같은 위험 건수에서 왼쪽일수록 검토 요청이 적음", 15, TEAL)
    text(fig, .05, .638,
         f"행별 고파급·저파급 왜곡 미표시 건수   |   정상 기사 설명 준비는 모든 정책에서 {min(normal)}/{strata['normal']}건",
         11, MUTED)
    ax = fig.add_axes([.154, .255, .453, .325])
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.set_axisbelow(True)
    ax.grid(axis="x", linestyle=":", color=LINE, linewidth=.8)
    for level in levels:
        ax.axhline(y[level], color="#e6edef", linewidth=.7, zorder=0)
    ax.set_yticks([y[v] for v in levels], [f"고파급 {h}   저파급 {l}" for h, l in levels])
    ax.tick_params(axis="both", length=0, labelsize=10.5, pad=7)
    ax.set_xlabel(f"최종 사람 검토 요청 수   /   선택 {report['articles']}건", fontsize=12, labelpad=9)
    all_x = [x for _, _, x in points]
    ax.set_xlim(min(all_x) - 4, max(all_x) + 4)
    ax.set_ylim(-.49, len(levels) - .50)
    for (high, low, x), ids in sorted(points.items()):
        row = y[(high, low)]
        efficient = bool(front.intersection(ids))
        ax.scatter(x, row, s=75 if efficient else 26, color=TEAL if efficient else "#a3b4bc", zorder=3)
        if efficient:
            ax.annotate(str(x), (x, row), xytext=(0, 9), textcoords="offset points", ha="center", color=TEAL,
                        fontsize=10.5)
        if set(selected).intersection(ids):
            ax.scatter(x, row, s=155, facecolor="none", edgecolor=NAVY, linewidth=1.5, zorder=4)
        if "P08" in ids:
            ax.scatter(x, row, s=85, marker="s", facecolor="none", edgecolor="#97620f", linewidth=1.3, zorder=4)
    ax.scatter([], [], s=48, color=TEAL, label="비지배 조합")
    ax.scatter([], [], s=85, facecolor="none", edgecolor=NAVY, label="선정 후보")
    ax.scatter([], [], s=55, marker="s", facecolor="none", edgecolor="#97620f", label="현행 P08")
    ax.legend(loc="upper left", bbox_to_anchor=(-.23, -.235), frameon=False, ncol=3,
              fontsize=10, handletextpad=.35, columnspacing=1.2)
    text(fig, .668, .686, "대조 정책 10개", 15, TEAL)
    cols = [.668, .752, .826, .922]
    for j, name in enumerate(("정책", "최종 검토", "고파급 미표시", "저파급 미표시")):
        text(fig, cols[j], .630, name, 10.6, MUTED, ha="left" if j == 0 else "center")
    rule(fig, .606, .667, .965)
    for i, k in enumerate(report["controls"]):
        r = reports[k]
        at = .579 - .0375 * i
        cells = [k, r["final_review_requests"], r["risk"]["high_no_display"], r["risk"]["low_no_display"]]
        for j, cell in enumerate(cells):
            text(fig, cols[j], at, str(cell), 11, NAVY, ha="left" if j == 0 else "center")
        if i % 2 == 1:
            rule(fig, at - .018, .667, .965, "#e3e9ec", .5)
    rule(fig, .131)
    ids = " · ".join(dict.fromkeys(selected))
    text(fig, .05, .107, f"그림자 운영 후보  {ids}", 14, TEAL)
    text(fig, .05, .057,
         f"고파급 판정 {strata['high']}건   ·   저파급 판정 {strata['low']}건   ·   "
         "점 하나에 같은 집계의 여러 정책이 겹칠 수 있음   ·   독자 오탐·미탐과 검토시간은 미측정", 11.8, MUTED)
    fig.savefig(out, dpi=175, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--font", type=Path)
    args = parser.parse_args()
    setup_font(args.font)
    draw(read_json(args.report), args.out)
