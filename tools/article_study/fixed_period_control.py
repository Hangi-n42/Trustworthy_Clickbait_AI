"""Test one-sided period relaxation on the 30 frozen, two-sentence bundles."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path

from clue.citation_roles import checked_role
from clue.core import canonical, digest, rows, sentences
from clue.models import hash_file
from tools.article_study.paired_claim_trial import classify_r10 as classify
from tools.article_study.real_proposal_replay import allow_one_sided_period

# Published input digest in issue57_rtx_recheck.json.
INPUT_HASH = "1e625145608968b850508f98c852662322617e229e066c8f24dd12cc1b727870"

# Published reference totals for the same 18+12 bundles, #57 comment 7357371595.
REFERENCE_TOTALS = {"support": 10, "counter": 4, "insufficient": 16}
REVIEWED_BUNDLES_HASH = (
    "a39e4aac5320a5298a46be8c0fe529dee01fd1756587aa3d5bf95b32c85486df"
)


def reference_bounds(report, cohort_hash):
    """Sharp bounds from the published class totals without matching any row to a label."""
    size = sum(REFERENCE_TOTALS.values())
    if cohort_hash != REVIEWED_BUNDLES_HASH:
        raise ValueError("different_reviewed_bundles")
    predictions = Counter()
    for transition, count in report["verdict_transitions"].items():
        before, after = transition.split("->")
        if before not in REFERENCE_TOTALS or after not in REFERENCE_TOTALS:
            raise ValueError("unscored_fixed_verdict")
        predictions[before] += count
    if sum(predictions.values()) != size or report["bundles"] != size:
        raise ValueError("wrong_fixed_cohort_size")
    by_class = {
        label: {
            "references": actual,
            "predictions": predictions[label],
            "correct_min": max(0, actual + predictions[label] - size),
            "correct_max": min(actual, predictions[label]),
        }
        for label, actual in REFERENCE_TOTALS.items()
    }
    blocked = report["original_counter_stops"]["meaning_unconfirmed"]
    counters = REFERENCE_TOTALS["counter"]
    return dict(
        by_class=by_class,
        correct_min=sum(r["correct_min"] for r in by_class.values()),
        correct_max=sum(r["correct_max"] for r in by_class.values()),
        true_counters_stopped_at_score_min=max(0, counters + blocked - size),
        true_counters_stopped_at_score_max=min(counters, blocked),
    )


def prepare(path):
    if hash_file(path) != INPUT_HASH:
        raise ValueError("unexpected_fixed_quotes")
    result = []
    for row in rows(path):
        pool = sentences(row["body"])
        ids = sorted(row["fixed_citations"], key=lambda q: q["id"])
        if len({q["id"] for q in ids}) != 2:
            raise ValueError("unexpected_quote_count")
        quotes = []
        for loc in ids:
            entry = pool[loc["id"] - 1]
            if any(entry[k] != loc[k] for k in ("id", "start", "end")):
                raise ValueError("unexpected_quote_location")
            quotes.append(entry["text"])
        result.append({"claim": row["claim"]["text"], "quotes": quotes})
    if len(result) != 30:
        raise ValueError("unexpected_bundle_count")
    return result


def evaluate(items, score):
    transitions, stops, changes = Counter(), Counter(), Counter()
    for row in items:
        claim, quotes = row["claim"], row["quotes"]
        before = classify(claim, quotes, score, checked_role)
        after = classify(claim, quotes, score, allow_one_sided_period)
        transitions[(before["prediction"] + "->" + after["prediction"])] += 1
        reason = before.get("reasons", {}).get("counter", before.get("reason"))
        stops[reason or "pass"] += 1
        if before != after:
            if (
                reason != "counter_period_unconfirmed"
                or before["reasons"]["support"] != after["reasons"]["support"]
            ):
                raise ValueError("unrelated_control_change")
            changes[after["reasons"]["counter"] or "pass"] += 1
    return dict(
        bundles=len(items),
        verdict_transitions=transitions,
        original_counter_stops=stops,
        changed_counter_stops=changes,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("--fixed-input", type=Path, required=True)
    prep.add_argument("--out", type=Path, required=True)
    run = sub.add_parser("run")
    for field in ("input", "nli", "citation", "out"):
        run.add_argument("--" + field, type=Path, required=True)
    run.add_argument("--input-sha256", required=True)
    args = parser.parse_args()
    if args.mode == "prepare":
        data = prepare(args.fixed_input)
        with open(
            args.out,
            "x",
            encoding="utf-8",
            opener=lambda path, flags: os.open(path, flags, 0o600),
        ) as f:
            f.write(canonical(data))
    else:
        import torch
        from tools.article_study.claim_ablation import load_score

        gpu = torch.cuda.get_device_name(0)
        if "RTX 4070" not in gpu or hash_file(args.input) != args.input_sha256:
            raise ValueError("unexpected_device_or_input")
        items = json.loads(args.input.read_bytes())
        result = evaluate(items, load_score(args.nli, args.citation))
        result["reference_bounds"] = reference_bounds(result, digest(items))
        result["gpu"] = gpu
        with args.out.open("x", encoding="utf-8") as f:
            f.write(json.dumps(result, indent=2) + "\n")
