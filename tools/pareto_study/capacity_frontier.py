"""Apply the team's provisional review budget to the frozen #116 selection aggregates."""
import argparse
from collections import Counter
from pathlib import Path

from clue.core import read_json, write_json
from tools.pareto_study.analyze import _shadow_select
from tools.pareto_study.figures import MUTED, NAVY, TEAL, setup_font
from tools.pareto_study.observations import file_sha

LIMIT = 184
SELECTION_SHA = "06653ee61f6915f97048d13fb011b9c25aa8d0faad9c92fde61c8b44c3e26b2e"


def evaluate(report):
    if (report["articles"] != 300 or len(report["policies"]) != 294
            or report["reference_strata"] != {"normal": 16, "high": 10, "low": 4}):
        raise ValueError("expected the registered selection cohort")
    vectors = {}
    for key, row in report["policies"].items():
        reviews = row["initial"]["review"] + row["preview_rerouted_to_review"]
        if reviews != row["final_review_requests"] or reviews != row["after_gate"]["review"]:
            raise ValueError("final review count does not reconcile")
        if reviews <= LIMIT:
            r = row["risk"]
            vectors[key] = (r["normal_preparation"], r["high_no_display"], r["low_no_display"],
                            reviews, row["after_gate"]["unavailable"], row["savings_excluding_unavailable"])
    useful = {k: v[5] for k, v in vectors.items()}
    # Distinct totals prove that at least two useful article paths differ, as required by select().
    if len(set(useful.values())) < 2:
        raise ValueError("need article-level paths to distinguish useful savings")
    front, winners, reason, _ = _shadow_select(vectors, useful)
    if reason:
        raise ValueError(reason)
    return {"selection_sha256": SELECTION_SHA, "articles": 300, "final_review_limit": LIMIT,
            "eligible_ids": sorted(vectors), "excluded_ids": sorted(report["policies"].keys() - vectors.keys()),
            "frontier_ids": front, "priority_ids": winners, "external_release_approved": False}


def draw(report, result, out):
    import matplotlib.pyplot as plt

    if any(r["risk"]["normal_preparation"] for r in report["policies"].values()):
        raise ValueError("the figure assumes zero normal preparations")
    def xy(k):
        row = report["policies"][k]
        risk = row["risk"]
        return row["final_review_requests"], risk["high_no_display"] + risk["low_no_display"]

    eligible = Counter(xy(k) for k in result["eligible_ids"])
    excluded = Counter(xy(k) for k in result["excluded_ids"])
    projected = sorted(p for p in eligible if not any(
        q != p and q[0] <= p[0] and q[1] <= p[1] for q in eligible))
    full = {xy(k) for k in result["frontier_ids"]}
    fig, ax = plt.subplots(figsize=(14, 6.9))
    fig.subplots_adjust(left=.095, right=.96, top=.74, bottom=.24)
    fig.text(.05, .91, f'검토 한도 {LIMIT}건 이내의 정책은 {sum(eligible.values())}개', fontsize=26, color=NAVY)
    fig.text(.05, .83, f'선택 기사 300건   |   색칠된 점 위 숫자 = 해당 위치의 정책 수   |   한도 초과 {sum(excluded.values())}개는 회색',
             fontsize=14, color=MUTED)
    ax.set(xlim=(155, 212), ylim=(-.44, 2.65), yticks=[0, 1, 2], xticks=range(155, 211, 5))
    ax.axvspan(155, LIMIT, color="#eff8f4")
    ax.axvline(LIMIT, color="#a15d19", linewidth=1.6)
    ax.annotate(f'{LIMIT}건 한도', (LIMIT, 2.45), xytext=(6, 0), textcoords="offset points", color="#97551d")
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#d7e2e2")
    ax.spines[["top", "right"]].set_visible(False)
    for p, count in excluded.items():
        ax.scatter(*p, s=20 + 3 * count, color="#b7c0c5", zorder=3)
    ax.plot(*zip(*projected), color=TEAL, ls="--", lw=1.6, zorder=2)
    for p, count in sorted(eligible.items()):
        marker = "D" if p in full and p not in projected else "o"
        color = "#794b97" if marker == "D" else TEAL if p in projected else "#5a8e9a"
        ax.scatter(*p, s=85 if p in full else 36, color=color, marker=marker, zorder=4)
        ax.annotate(str(count), p, xytext=(0, 9), ha="center", textcoords="offset points", fontsize=9, color=NAVY)
    for key in ("P05", "G052", "G259", result["priority_ids"][0], "P08"):
        x, y = xy(key)
        if key == "P08":
            ax.scatter(x, y, marker="s", s=85, facecolor="none", edgecolor="#80551e", zorder=4)
        ax.annotate(f'{key} · {x}건', (x, y), xytext=(0, -20), ha="center", textcoords="offset points",
                    fontsize=11, color=NAVY, bbox=dict(facecolor="white", alpha=.83, edgecolor="none", pad=1))
    ax.set_xlabel("최종 사람 검토 요청 수  (최초 검토와 ④·⑤ 후 재유입의 합)", fontsize=13, labelpad=12)
    ax.set_ylabel("왜곡 기사 최초 미표시 수\n(사람 판정 14건 중)", fontsize=13, labelpad=10)
    fig.text(.05, .115, "초록 점선   고파급·저파급 미표시를 합산한 전선", fontsize=13, color=TEAL)
    fig.text(.52, .115, "보라 마름모   두 위험을 구분할 때 전선에 추가되는 점", fontsize=13, color="#70458b")
    fig.text(.05, .056, "정상 기사 16건의 설명 준비는 전 정책에서 0건. 검토 요청 한도는 선택 자료용 잠정 기준이며 실제 소요 시간은 미측정.", fontsize=11, color=MUTED)
    fig.savefig(out, dpi=175)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("selection", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--font", type=Path)
    args = parser.parse_args()
    if file_sha(args.selection) != SELECTION_SHA:
        parser.error("selection file differs from the frozen comparison")
    report = read_json(args.selection)
    result = evaluate(report)
    setup_font(args.font)
    draw(report, result, args.output / "capacity_frontier.png")
    write_json(args.output / "capacity.json", result)
