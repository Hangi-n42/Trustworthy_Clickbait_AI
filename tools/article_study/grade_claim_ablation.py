"""Pair audit outcomes and human references without reclassifying unknown targets."""

import argparse
from pathlib import Path

from clue.core import canonical, digest, read_json, rows

ARMS = ("flat_old", "flat_new", "linked_old", "linked_new")


def summarize(inputs, outputs, reference=None):
    if len(inputs) != len(outputs) or len({i["id"] for i in inputs}) != len(inputs):
        raise ValueError("incomplete_or_duplicate_trial")
    if reference is not None and (
        not isinstance(reference, dict)
        or any(
            not isinstance(k, str) or len(k) != 64 or type(v) is not bool
            for k, v in reference.items()
        )
    ):
        raise ValueError("reference_set_mismatch")
    totals = {
        arm: dict(
            eligible=0,
            system_hold=0,
            evaluated=0,
            four_arm_evaluated=0,
            four_arm_complete=0,
            complete=0,
            gained=0,
            lost=0,
            wrong_new_pass=0,
            restored_correct=0,
            extra_correct_hold=0,
            wrong_pass_stopped=0,
            scored_pairs=0,
            unscored_pairs=0,
            reselected=0,
            wrong_reselection_pass=0,
            scored_reselection=0,
            paired_reselection=0,
            valid_to_invalid_reselection=0,
            invalid_to_valid_reselection=0,
        )
        for arm in ARMS
    }
    for i, o in zip(inputs, outputs):
        if o["id"] != i["id"] or o["article_hash"] != digest(i["article"]):
            raise ValueError("article_version_mismatch")
        if o.get("input_hash") != digest(i):
            raise ValueError("trial_input_mismatch")
        comparisons = o.get("comparisons", {})
        fixed_only = bool(i.get("fixed")) and i.get("nominations") is None
        if "hold" in o and comparisons:
            raise ValueError("conflicting_hold_and_comparisons")
        for arm in ARMS:
            if arm.startswith("linked") and fixed_only:
                continue
            t = totals[arm]
            t["eligible"] += 1
            if "hold" in o:
                t["system_hold"] += 1
                continue
            if arm not in comparisons or "flat_old" not in comparisons:
                raise ValueError("missing_arm")
            a = comparisons[arm].get("complete")
            b = comparisons["flat_old"].get("complete")
            if type(a) is not bool or type(b) is not bool:
                raise ValueError("invalid_completion_flag")
            t["evaluated"] += 1
            if not fixed_only:
                t["four_arm_evaluated"] += 1
                t["four_arm_complete"] += a
            t["complete"] += a
            t["gained"] += a and not b
            t["lost"] += b and not a
            if reference is not None:
                current = comparisons.get(arm, {})
                target = current.get("target")
                gold = reference.get(target)
                previous = reference.get(comparisons.get("flat_old", {}).get("target"))
                if gold is None or previous is None:
                    t["unscored_pairs"] += 1
                else:
                    t["scored_pairs"] += 1
                    t["wrong_new_pass"] += a and not b and not gold
                    t["restored_correct"] += a and not b and gold
                    t["extra_correct_hold"] += b and not a and previous
                    t["wrong_pass_stopped"] += b and not a and not previous
            else:
                t["unscored_pairs"] += 1
            current = comparisons.get(arm, {})
            if (
                current.get("initial_target")
                and current["initial_target"] != current["target"]
            ):
                t["reselected"] += 1
                if reference is not None and current["target"] in reference:
                    t["scored_reselection"] += 1
                    final = reference[current["target"]]
                    t["wrong_reselection_pass"] += a and not final
                    initial = reference.get(current["initial_target"])
                    if initial is not None:
                        t["paired_reselection"] += 1
                        t["valid_to_invalid_reselection"] += initial and not final
                        t["invalid_to_valid_reselection"] += not initial and final
    for t in totals.values():
        if not t["scored_pairs"]:
            for key in (
                "wrong_new_pass",
                "restored_correct",
                "extra_correct_hold",
                "wrong_pass_stopped",
            ):
                t[key] = None
        if not t["scored_reselection"]:
            t["wrong_reselection_pass"] = None
        if not t["paired_reselection"]:
            t["valid_to_invalid_reselection"] = t["invalid_to_valid_reselection"] = None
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
