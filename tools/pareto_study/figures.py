"""Render the public selection and fresh-seal aggregates. No article input is accepted."""
import argparse
from collections import Counter
from pathlib import Path

from clue.core import digest, read_json


NAVY = "#152b3a"
TEAL = "#007662"
MUTED = "#48606d"
LINE = "#cbd7da"
PALE = "#edf4f4"
ORANGE = "#a14c15"
STATUSES = {"human_review_all": "전건 사람 검토 유지",
            "shadow_candidate": "그림자 운영 후보 선정", "policy_candidate": "정책 후보 선정"}
KEYS = ("normal_preparation", "high_no_display", "low_no_display")


def check_reports(selection, sealed, grid):
    if (selection.get("schema") != "pareto-294-selection-v1"
            or sealed.get("schema") != "pareto-294-sealed-route-validation-v1"):
        raise ValueError("expected public selection and sealed aggregates")
    if (len(grid) != 294 or selection["grid_sha256"] != digest(grid)
            or {p["id"] for p in grid} != set(selection["policies"])
            or selection["frozen_policies"] != sealed["frozen_policies"]
            or {p["id"] for p in selection["frozen_policies"]} != set(sealed["policies"])):
        raise ValueError("policy grid or freshly sealed decision does not match")
    if (selection["articles"], sealed["n"], selection["reference_strata"], sealed["human_reference_n"]) != (
            300, 300, {"normal": 16, "high": 10, "low": 4}, 0):
        raise ValueError("reference and cohort denominators do not match the protocol")
    if selection["external_automatic_release_approved"] or sealed["external_automatic_release_approved"]:
        raise ValueError("these figures describe an offline routing decision only")
    return {p["id"]: p["thresholds"] for p in grid}


def decision_rows(selection, sealed, settings):
    decision = selection["decision"]
    source = (selection["official_priority_ids"] if decision == "policy_candidate" else
              selection["shadow_priority_ids"] if decision == "shadow_candidate" else [])
    roles = {"P01": ["기준 정책"]}
    for policy, label in zip(source, ("오탐 우선", "고파급 미탐 우선")):
        roles.setdefault(policy, []).append(label)
    roles.setdefault("HUMAN_ALL", []).append("최종 유지" if decision == "human_review_all" else "전건 검토 기준")
    rows = []
    for policy, why in roles.items():
        report = selection["baseline"] if policy == "HUMAN_ALL" else selection["policies"][policy]
        sealed_report = sealed["policies"].get(policy)
        rows.append((policy, why, settings.get(policy), report, sealed_report))
    return rows


def setup_font(explicit):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import font_manager, rcParams
    if explicit:
        path = Path(explicit)
    else:
        candidates = [Path.home() / "Library/Fonts/Pretendard-SemiBold.ttf",
                      Path.home() / "Library/Fonts/PretendardVariable.ttf"]
        candidates += sorted(Path(p) for p in font_manager.findSystemFonts() if "pretendard" in p.lower())
        path = next((p for p in candidates if p.is_file()), None)
    if not path or not path.is_file():
        raise ValueError("supply a Korean TrueType font with --font")
    font_manager.fontManager.addfont(str(path))
    rcParams.update({"font.family": font_manager.FontProperties(fname=path).get_name(),
                     "font.weight": 600, "axes.labelweight": 600,
                     "pdf.fonttype": 42, "ps.fonttype": 42, "axes.unicode_minus": False,
                     "text.color": NAVY, "axes.labelcolor": MUTED, "xtick.color": MUTED,
                     "ytick.color": MUTED, "axes.edgecolor": LINE, "figure.facecolor": "white"})


def text(fig, x, y, s, size=12, color=NAVY, **opts):
    return fig.text(x, y, s, fontsize=size, color=color, ha=opts.pop("ha", "left"),
                    va=opts.pop("va", "center"), **opts)


def rule(fig, y, left=.05, right=.95, color=LINE, width=.8):
    from matplotlib.lines import Line2D
    fig.add_artist(Line2D([left, right], [y, y], transform=fig.transFigure,
                          color=color, linewidth=width, zorder=0))


def count_text(x, n):
    return f"{x} / {n}"


def plot_frontier(selection, out):
    import matplotlib.pyplot as plt
    fig = plt.figure(figsize=(14.5, 7.9))
    reports = selection["policies"]
    count = len(reports)
    patterns = selection["pattern_count"]
    n = selection["articles"]
    controls = selection["controls"]
    strata = selection["reference_strata"]
    text(fig, .05, .94, "CLUE    /    정책 비교", 12, TEAL)
    title = (f"{count}개 정책이 모두 같은 처리 경로로 이어졌다" if patterns == 1 else
             f"{count}개 정책의 실제 처리 경로는 {patterns}가지였다")
    text(fig, .05, .865, title, 29)
    text(fig, .05, .80, "선택 기사 300건에 같은 모델 출력과 안전 제한을 적용한 그림자 비교", 15, MUTED)
    rule(fig, .75)
    ax = fig.add_axes([.087, .212, .46, .452])
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_xlim(-n*.045, n*1.045)
    ax.set_ylim(-strata["high"]*.065, strata["high"]*1.06)
    ax.set_xticks([0, 50, 100, 150, 200, 250, 300])
    ax.set_yticks([0, 2, 4, 6, 8, 10])
    ax.tick_params(labelsize=10, length=0, pad=6)
    ax.grid(True, color="#e4ebed", linewidth=.8)
    ax.set_axisbelow(True)
    ax.set_xlabel("선택 기사 300건 중 최종 검토 요청 수", fontsize=12, labelpad=9)
    ax.set_ylabel("고파급 왜곡 기사 10건 중 최초 미표시 수", fontsize=12, labelpad=10)
    xy = {p: (r["final_review_requests"], r["risk"]["high_no_display"]) for p, r in reports.items()}
    unique = Counter(xy.values())
    front = {xy[p] for p in selection["shadow_frontier"]}
    chosen = {p["id"] for p in selection["frozen_policies"]}
    x0, y0 = n, 0
    for pt in sorted(unique):
        ax.scatter(*pt, s=55, color=TEAL if pt in front else "#9cadb2", zorder=3)
    ax.scatter(x0, y0, marker="s", s=180, facecolor="none", edgecolor=ORANGE, linewidth=1.5, zorder=4)
    for p in chosen:
        pt = (x0, y0) if p == "HUMAN_ALL" else xy[p]
        ax.scatter(*pt, s=290, facecolor="none", edgecolor=NAVY, linewidth=1.3, zorder=5)
    if len(unique) == 1:
        pt = next(iter(unique))
        ax.annotate(f"정책 {count}개가 이 위치에 겹침\n검토 {pt[0]}건   고파급 미표시 {pt[1]}건",
                    pt, xytext=(-17 if pt[0] > n/2 else 17, -27 if pt[1] > 6 else 27),
                    textcoords="offset points", ha="right" if pt[0] > n/2 else "left",
                    va="top" if pt[1] > 6 else "bottom", fontsize=12, color=NAVY,
                    arrowprops={"arrowstyle": "-", "color": MUTED}, linespacing=1.4)
    text(fig, .088, .70, "그림자 파레토 전선", 15, TEAL)
    # Same 2-D coordinate can represent several different four-dimensional outcomes.
    ax.scatter([], [], marker="o", color=TEAL, s=40, label="4개 지표 기준 전선")
    ax.scatter([], [], marker="s", edgecolor=ORANGE, facecolor="none", s=55, label="전건 검토 기준")
    ax.scatter([], [], marker="o", edgecolor=NAVY, facecolor="none", s=75, label="봉인한 경로")
    ax.legend(loc="upper left", bbox_to_anchor=(-.023, -.132), frameon=False, ncol=3,
              scatterpoints=1, fontsize=9.5, handletextpad=.35, columnspacing=1.1)

    text(fig, .60, .70, "발표 대조군 10개의 위치", 15, TEAL)
    coords = [.601, .708, .795, .868, .94]
    heads = ["정책", "검토\n/ 300", "정상 준비\n/ 16", "고파급 미표시\n/ 10", "저파급 미표시\n/ 4"]
    for i, h in enumerate(heads):
        text(fig, coords[i], .634, h, 10.5, MUTED, ha="left" if i == 0 else "center", linespacing=1.3)
    rule(fig, .596, .598, .961)
    for j, p in enumerate(controls):
        r = reports[p]
        y = .563 - j*.039
        cells = [p, r["final_review_requests"], *(r["risk"][key] for key in KEYS)]
        for i, cell in enumerate(cells):
            text(fig, coords[i], y, str(cell), 11.1, TEAL if p in chosen else NAVY,
                 ha="left" if i == 0 else "center")
        if j % 2 == 1:
            rule(fig, y-.019, .598, .961, "#e2e9eb", .45)
    rule(fig, .100)
    baseline = reports["P01"]
    extra = (f"반복 실패 제한 적용 {baseline['forced_reasons_nonexclusive'].get('repeated_failure', 0)}건"
             if baseline["forced_reasons_nonexclusive"].get("repeated_failure") else
             f"공통 안전 조건에 따른 검토 {baseline['forced_review']}건")
    text(fig, .05, .059, f"사전 지정한 294개 조합 내에서 선정    |    {extra}    |    외부 자동 표시 미승인", 11, MUTED)
    fig.savefig(out, dpi=180, facecolor="white")
    plt.close(fig)


def limits(values):
    return " / ".join("끔" if v is None else f"{v:.2f}" for v in values)


def decision_page(selection, sealed, settings, out):
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    fig = plt.figure(figsize=(12.4, 8.75))
    status = selection["decision"]
    rows = decision_rows(selection, sealed, settings)
    n = selection["articles"]
    ref = selection["reference_strata"]
    priorities = (selection["official_priority_ids"] if status == "policy_candidate"
                  else selection["shadow_priority_ids"])
    text(fig, .05, .942, "CLUE    /    정책 결정표", 12, TEAL)
    text(fig, .05, .87, STATUSES[status], 30)
    if status == "human_review_all":
        detail = (f"선택 {n}건에서 {selection['policy_settings_count']}개 설정의 처리 경로가 모두 일치"
                  if selection["pattern_count"] == 1 else
                  f"선택 {n}건에서 실제 처리 경로 {selection['pattern_count']}가지 확인")
        detail += "   |   오탐 우선안과 고파급 미탐 우선안 모두 미선정"
    else:
        detail = f"오탐 우선 {priorities[0]}   |   고파급 미탐 우선 {priorities[-1]}   |   봉인 검증 정책 {len(sealed['policies'])}개"
    text(fig, .05, .805, detail, 13, MUTED)
    rule(fig, .77)
    cols = [.051,.265,.406,.513,.603,.697,.797,.911]
    heads = ["정책 및 용도", "미표시 상한 L\n파급력 1 / 2 / 3", "설명 준비 하한 H\n파급력 1 / 2",
             "정상 기사\n설명 준비", "고파급 왜곡\n최초 미표시", "저파급 왜곡\n최초 미표시",
             "최종 검토 요청\n선택", "최종 검토 요청\n봉인"]
    for i, h in enumerate(heads):
        text(fig, cols[i], .713, h, 10.3, MUTED, ha="left" if i == 0 else "center", linespacing=1.4)
    rule(fig, .660)
    rowh = .065
    for j, (p, role, threshold, r, s) in enumerate(rows):
        y = .660 - (j+.5)*rowh
        if s is not None:
            fig.add_artist(Rectangle((.044,y-rowh/2+.0015), .915, rowh-.003,
                                     transform=fig.transFigure, color=PALE, zorder=-1))
        name = "전건 사람 검토" if p == "HUMAN_ALL" else p
        if p == "HUMAN_ALL":
            note = "격자 밖 기준선" if status=="human_review_all" else role[0]
        else:
            note = " · ".join(role)
        text(fig, cols[0], y+.012, name, 12.5, TEAL if s is not None else NAVY)
        text(fig, cols[0], y-.0145, note, 8.8, MUTED)
        risks = r["risk"]
        remaining = [limits(threshold["low"]) if threshold else "미적용",
                     limits(threshold["high"]) if threshold else "미적용",
                     *(count_text(risks[key], ref[den]) for key, den in zip(KEYS, ("normal", "high", "low"))),
                     count_text(r["final_review_requests"], n),
                     count_text(s["final_review_requests"], sealed["n"]) if s else "미실행"]
        for i, val in enumerate(remaining, 1):
            text(fig, cols[i], y, val, 11, ha="center")
        rule(fig, y-rowh/2)
    top = .605 - len(rows)*rowh
    text(fig, .05, top, "결정의 근거", 15, TEAL)
    baseline = selection["policies"]["P01"]
    frozen_ids = [p["id"] for p in selection["frozen_policies"]]
    all_review = status == "human_review_all"
    if all_review:
        reason = (f"봉인 기사 {sealed['n']}건 중 {sealed['policies']['HUMAN_ALL']['final_review_requests']}건을 "
                  "사람에게 보냄.")
    else:
        entries = [f"{p}   {selection['policies'][p]['savings_excluding_unavailable']}건 / "
                   f"{sealed['policies'][p]['savings_excluding_unavailable']}건" for p in frozen_ids]
        reason = "제공 불가를 제외한 검토 요청 감소 (선택 / 봉인)     " + "     ".join(entries)
    if all_review and baseline["forced_reasons_nonexclusive"].get("repeated_failure") == n:
        reason = f"반복 실패 제한이 선택 {n}건 전체에 적용. " + reason
    text(fig, .05, top-.04, reason, 12)
    y = top-.083
    if selection["official"]["calculated"]:
        formal = selection["official"]
        default_budget = formal["budgets_minutes_estimated"][0]
        base = formal["by_budget"][f"{default_budget:.2f}"]
        for row in base["policies"]:
            if row["id"] in set(frozen_ids)|{"P01"}:
                m = row["m"]
                text(fig, .05, y, f"정식 평가 {row['id']}   오탐 {m['fp']}/{m['normal']}   "
                     f"고파급 미탐 {m['fnh']}/{m['high']}   저파급 미탐 {m['fnl']}/{m['low']}   "
                     f"추정 검토 {m['h']:.2f}분", 10.7, MUTED)
                y -= .033
    else:
        o = selection["official"]
        text(fig, .05, y, f"새 출력에 연결된 사람 조치 {o['current_action_bound_n']} / {selection['independent_reference_n']}건. "
             "정식 최종 오탐과 미탐은 미측정.", 11.7, MUTED)
    if not selection["official"]["calculated"]:
        changed = selection["policies"]["P08"]["changed_initial_vs_p01"]
        text(fig, .05, y-.044, f"P01과 P08에서 파급력 3의 미표시 상한을 0.20에서 0.10으로 낮췄을 때 "
             f"최초 경로가 달라진 기사 {changed} / {n}건.", 11.5, MUTED)
    rule(fig, .160)
    text(fig, .05, .123, "지표 해석", 10.8, TEAL)
    text(fig, .153, .123, "표의 위험은 사람 참조가 있는 선택 30건의 최초 경로 집계. 검토 요청은 각 집합 300건의 경로 집계.", 10.5, MUTED)
    text(fig, .153, .087, "새 봉인 300건에는 독립 사람 판정이 없어 독자 오탐과 미탐은 미측정. 외부 자동 표시 미승인.", 10.5, MUTED)
    text(fig, .05, .039, selection["scope_statement"], 9.6, MUTED)
    fig.savefig(out, format="pdf", metadata={"Title": "CLUE 정책 결정표", "Author": "CLUE"})
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("selection", "sealed", "grid", "out"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--font", type=Path, help="Korean TrueType font, default Pretendard")
    args = parser.parse_args()
    selection, sealed, grid = [read_json(path) for path in (args.selection, args.sealed, args.grid)]
    settings = check_reports(selection, sealed, grid)
    setup_font(args.font)
    args.out.mkdir(parents=True, exist_ok=True)
    plot_frontier(selection, args.out / "pareto_frontier.png")
    decision_page(selection, sealed, settings, args.out / "policy_decision.pdf")


if __name__ == "__main__":
    main()
