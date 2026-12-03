"""Pair audit outcomes and human references without reclassifying unknown targets."""

import argparse
from pathlib import Path

from clue.core import canonical, digest, read_json, rows

ARMS = ("flat_old", "flat_new", "linked_old", "linked_new")


def summarize(inputs, outputs, reference=None):
    if len(inputs) != len(outputs) or len({i["id"] for i in inputs}) != len(inputs):
        raise ValueError("incomplete_or_duplicate_trial")
    if reference is not None and (
        set(reference) != {i["id"] for i in inputs}
        or any(type(v) is not bool for v in reference.values())
    ):
        raise ValueError("reference_set_mismatch")
    totals = {
        arm: dict(
            eligible=0,
            complete=0,
            gained=0,
            lost=0,
            wrong_new_pass=0,
            restored_correct=0,
            extra_correct_hold=0,
            wrong_pass_stopped=0,
        )
        for arm in ARMS
    }
    for i, o in zip(inputs, outputs):
        if o["id"] != i["id"] or o["article_hash"] != digest(i["article"]):
            raise ValueError("article_version_mismatch")
        if o.get("input_hash") != digest(i):
            raise ValueError("trial_input_mismatch")
        comparisons = o.get("comparisons", {})
        for arm in ARMS:
            if (
                arm.startswith("linked")
                and i.get("fixed")
                and i.get("nominations") is None
            ):
                continue
            if "hold" not in o and (
                arm not in comparisons or "flat_old" not in comparisons
            ):
                raise ValueError("missing_arm")
            if "hold" in o:
                if comparisons:
                    raise ValueError("conflicting_hold_and_comparisons")
                a = b = False
            else:
                a = comparisons[arm].get("complete")
                b = comparisons["flat_old"].get("complete")
            if type(a) is not bool or type(b) is not bool:
                raise ValueError("invalid_completion_flag")
            t = totals[arm]
            t["eligible"] += 1
            t["complete"] += a
            t["gained"] += a and not b
            t["lost"] += b and not a
            if reference is not None:
                gold = reference[i["id"]]
                t["wrong_new_pass"] += a and not b and not gold
                t["restored_correct"] += a and not b and gold
                t["extra_correct_hold"] += b and not a and gold
                t["wrong_pass_stopped"] += b and not a and not gold
    if reference is None:
        for t in totals.values():
            for key in (
                "wrong_new_pass",
                "restored_correct",
                "extra_correct_hold",
                "wrong_pass_stopped",
            ):
                t[key] = None
    return totals


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "outputs"):
        p.add_argument("--" + name, required=True, type=Path)
    p.add_argument("--reference", type=Path)
    a = p.parse_args()
    print(
        canonical(
            summarize(
                list(rows(a.inputs)),
                list(rows(a.outputs)),
                read_json(a.reference) if a.reference else None,
            )
        )
    )
