import argparse
import itertools
import json
import random
import statistics
from functools import lru_cache
from pathlib import Path

from clue.core import rows
from clue.evaluation import metrics
from clue.policy import calibrated, platt


# Run in the private experiment directory; score files use <model>.<split>.jsonl.
# References are joined only after model output has been locked.
@lru_cache(maxsize=3)
def labels(s):
    return {r["case_id"]: r for r in rows("gold.jsonl") if r["split"] == s}


def read(name, s):
    r = list(rows(f"{name}.{s}.jsonl"))
    ref = labels(s)
    if (
        len(r) != len(ref)
        or len({d["case_id"] for d in r}) != len(r)
        or any(ref[d["case_id"]]["article_hash"] != d["article_hash"] for d in r)
    ):
        raise ValueError("unaligned " + name)
    return {d["case_id"]: d for d in r}


def raw(r, arm):
    if arm == "ax":
        return r["scores"]["dq1"]["score"]
    return r.get(arm)


def evaluate(name, arm, s):
    calibration = read(name, "cal")
    points = [
        (raw(v, arm), labels("cal")[i]["y"])
        for i, v in calibration.items()
        if raw(v, arm) is not None
    ]
    c = platt(points) if {y for _, y in points} == {0, 1} else None
    data = read(name, s)
    ref = labels(s)
    ps = {i: calibrated(raw(v, arm), c) for i, v in data.items()}
    valid = [(p, ref[k]["y"]) for k, p in ps.items() if p is not None]
    z = metrics(valid)
    z.pop("bins")
    uncalibrated = metrics(
        [(raw(v, arm), ref[k]["y"]) for k, v in data.items() if raw(v, arm) is not None]
    )
    z["raw_auroc"] = uncalibrated["auroc"]
    z["raw_brier"] = uncalibrated["brier"]
    z["coef"] = c
    z["cal_valid"] = len(points)
    if c is None:
        z["reason"] = "calibration_requires_two_observed_classes"
    z["missing"] = len(ref) - z["n"]
    z["proxy_fp"] = sum(p >= 0.5 and y == 0 for p, y in valid)
    z["proxy_fn"] = sum(p < 0.5 and y == 1 for p, y in valid)
    times = [
        v["t1"] + (v["t2"] if arm == "balanced" else 0)
        for v in data.values()
        if "t1" in v and "t2" in v
    ]
    if name == "base":
        times = [
            row[arm + "_seconds"] for row in data.values() if arm + "_seconds" in row
        ]
    if times:
        z["mean_sec"] = statistics.mean(times)
    z["strata"] = {
        kind: dict(
            n=len(part),
            errors=sum(p is not None and int(p >= 0.5) != y for p, y in part),
            missing=sum(p is None for p, y in part),
        )
        for kind in sorted({v["kind"] for v in ref.values()})
        for part in [[(ps[i], v["y"]) for i, v in ref.items() if v["kind"] == kind]]
    }
    return z, ps


def review(ax, alt, ref):
    ax_errors = {
        i for i, p in ax.items() if p is not None and int(p >= 0.5) != ref[i]["y"]
    }
    forced = {i for i in ax if ax[i] is None or alt is not None and alt[i] is None}
    if alt:
        rank = lambda i: -abs(ax[i] - alt[i])
        alert = forced | {i for i in ax.keys() - forced if abs(ax[i] - alt[i]) >= 0.4}
    else:
        rank = lambda i: abs(ax[i] - 0.5)
        alert = forced
    ranked = sorted(
        ax, key=lambda i: (i not in forced, rank(i) if i not in forced else 0, i)
    )
    chosen = set(ranked[: len(ax) // 4])
    return dict(
        forced=len(forced),
        alerts=len(alert),
        alert_ax_errors=len(alert & ax_errors),
        budget=len(chosen),
        ax_errors=len(ax_errors),
        captured_at_budget=len(chosen & ax_errors),
        residual_normal_errors=sum(ref[i]["y"] == 0 for i in ax_errors - chosen),
        residual_distorted_errors=sum(ref[i]["y"] == 1 for i in ax_errors - chosen),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Compare fixed model scores from the experiment directory."
    )
    parser.add_argument("split", choices=["select", "confirm"])
    parser.add_argument("models", nargs="*")
    parser.add_argument("--order", choices=["single", "balanced"])
    args = parser.parse_args()
    if args.split == "confirm" and (len(args.models) != 1 or not args.order):
        parser.error("Confirm requires exactly one previously fixed model and --order.")
    split = args.split
    arms = [("base", "ax"), ("base", "alt")] + list(
        itertools.product(
            args.models or ["small", "mid", "large", "kanana"],
            [args.order] if args.order else ["single", "balanced"],
        )
    )
    summary = {}
    probs = {}
    for name, arm in arms:
        if not Path(f"{name}.{split}.jsonl").is_file():
            continue
        z, p = evaluate(name, arm, split)
        summary[name + "." + arm] = z
        probs[name + "." + arm] = p
    if "base.ax" in probs:
        for k, v in summary.items():
            v["review_proxy"] = review(
                probs["base.ax"], None if k == "base.ax" else probs[k], labels(split)
            )
    if split == "confirm" and "base.alt" in probs:
        k = args.models[0] + "." + args.order
        ref = labels(split)
        diffs = [
            (probs[k][i] - row["y"]) ** 2 - (probs["base.alt"][i] - row["y"]) ** 2
            for i, row in ref.items()
            if probs[k][i] is not None and probs["base.alt"][i] is not None
        ]
        if diffs:
            rng = random.Random(65)
            sample = sorted(
                sum(rng.choices(diffs, k=len(diffs))) / len(diffs) for _ in range(2000)
            )
            summary[k]["paired_brier_delta_vs_legacy"] = {
                "n": len(diffs),
                "mean": statistics.mean(diffs),
                "bootstrap_95pct": [sample[49], sample[1949]],
                "replicates": 2000,
            }
    print(json.dumps(summary, indent=2))
