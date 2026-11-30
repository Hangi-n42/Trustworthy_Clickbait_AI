"""Join only after inference. Never count a different retrieved sentence as verified gold."""

import argparse
from collections import Counter
from pathlib import Path

from clue.core import read_json, write_json


def keyed(data):
    index = {r["id"]: r for r in data}
    if len(index) != len(data):
        raise ValueError("duplicate_case_id")
    return index


def grade(gold, fixed, selection):
    gold, fixed, selection = map(keyed, (gold, fixed, selection))
    if set(gold) != set(fixed) or set(gold) != set(selection):
        raise ValueError("unpaired_reference")
    groups = {}
    for subset in ("all", "no_digit", "with_digit"):
        counts = Counter()
        for i, g in gold.items():
            row = fixed[i]
            if subset != "all" and row["numeric"] != (subset == "with_digit"):
                continue
            y = "support" if g["label"] == "entailment" else "unsupported"
            counts[y] += 1
            old, new = row["legacy"] is None, row["aligned"] is None
            if old:
                counts["legacy_" + y] += 1
            if new:
                counts["new_" + y] += 1
            if old != new:
                counts[("gained_" if new else "lost_") + y] += 1
            s = selection[i]
            if s["selection"] == "recovered":
                if s["chosen"]["support"] != [g["source_sentence"]]:
                    counts["selected_distractor"] += 1
                else:
                    counts["recovered_" + y] += 1
        groups[subset] = dict(counts)
    return groups


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("gold", "fixed", "selection", "out"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    write_json(
        args.out,
        grade(read_json(args.gold), read_json(args.fixed), read_json(args.selection)),
    )
