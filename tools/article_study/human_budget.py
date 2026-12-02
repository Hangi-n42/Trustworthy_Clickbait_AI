"""Replay a fixed review queue against prior C5 decisions and recorded case durations."""

import argparse
from decimal import Decimal

from clue.core import canonical, read_json, rows
from clue.evaluation import metrics
from clue.policy import calibrated

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--references", nargs="+", required=True)
for flag in ("articles", "baseline", "candidate", "selection", "model", "order"):
    p.add_argument("--" + flag, required=True)
p.add_argument("--minutes", type=Decimal, default=Decimal("10"))
args = p.parse_args()
from clue.core import digest

ref = {v["case_id"]: v for f in args.references for v in rows(f)}
articles = {a["case_id"]: a for a in rows(args.articles)}
base = {r["case_id"]: r for r in rows(args.baseline)}
alt = {r["case_id"]: r for r in rows(args.candidate)}
if not set(ref) == set(articles) == set(base) == set(alt):
    raise ValueError("unmatched_human_cases")
if any(
    r["version"] != articles[k]["version"]
    or base[k]["article_hash"] != digest(articles[k])
    or alt[k]["article_hash"] != base[k]["article_hash"]
    for k, r in ref.items()
):
    raise ValueError("article_version_mismatch")
sel = read_json(args.selection)
p1 = {k: int(v["pre_y_p1"] == "O") for k, v in ref.items()}
minutes = {k: Decimal(str(v["total_minutes"])) for k, v in ref.items()}
ax = {
    k: calibrated(v["scores"]["dq1"]["score"], sel["base.ax"]["coef"])
    for k, v in base.items()
}
arms = {
    "ax": ax,
    "old": {k: calibrated(v["alt"], sel["base.alt"]["coef"]) for k, v in base.items()},
    "article": {
        k: calibrated(v.get(args.order), sel[args.model + "." + args.order]["coef"])
        for k, v in alt.items()
    },
}
summary = {}
for arm, scores in arms.items():
    valid = [(p, p1[k]) for k, p in scores.items() if p is not None]
    stats = metrics(valid)
    stats.pop("bins")
    forced = {k for k in ref if ax[k] is None or scores[k] is None}
    errors = {k for k in ref if ax[k] is not None and (ax[k] >= 0.5) != p1[k]}

    def priority(k):
        if k in forced:
            return 0, 0, k
        rank = abs(ax[k] - 0.5) if arm == "ax" else -abs(ax[k] - scores[k])
        return 1, rank, k

    ranked = sorted(ref, key=priority)

    def replay(chosen):
        return {
            "selected": len(chosen),
            "captured_ax_errors": len(errors & set(chosen)),
            "historical_minutes": float(sum((minutes[k] for k in chosen), Decimal(0))),
            "unreviewed_ax_false_positive": sum(
                not p1[k] for k in errors - set(chosen)
            ),
            "unreviewed_i3_ax_false_negative": sum(
                p1[k] and ref[k]["pre_istar"] == "3" for k in errors - set(chosen)
            ),
        }

    chosen = []
    used = Decimal(0)
    for k in ranked:
        if used + minutes[k] > args.minutes:
            break
        chosen.append(k)
        used += minutes[k]
    stats.update(
        proxy_fp=sum(p >= 0.5 and not y for p, y in valid),
        proxy_fn=sum(p < 0.5 and y for p, y in valid),
        forced=len(forced),
        all_ax_errors=len(errors),
        slots=replay(ranked[: len(ref) // 4]),
        retrospective_budget=replay(chosen),
    )
    summary[arm] = stats
print(canonical(summary))
