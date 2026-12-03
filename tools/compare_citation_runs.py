"""Compare two verifier versions on identical inputs, before joining optional labels."""

import argparse
from collections import Counter
import json
from pathlib import Path


def index(rows):
    result = {row["id"]: row for row in rows}
    if len(result) != len(rows):
        raise ValueError("duplicate_case_id")
    return result


def compare(before, after, mode, reference=None):
    old, new = index(before), index(after)
    if old.keys() != new.keys() or (
        reference is not None and old.keys() != reference.keys()
    ):
        raise ValueError("unpaired_cases")
    counts, changes = {}, {}
    for key, a in old.items():
        b = new[key]
        if any(a[k] != b[k] for k in ("article_hash", "candidate_hash", "numeric")):
            raise ValueError("input_changed:" + key)
        ref = reference[key] if reference is not None else None
        if isinstance(ref, dict):
            label = ref["label"]
        else:
            label = ref
        if label not in (None, True, False, "entailment", "neutral", "contradiction"):
            raise ValueError("unknown_reference_label")
        if label is None:
            group = "unknown"
        else:
            group = "support" if label in (True, "entailment") else "unsupported"

        def outcome(row):
            if mode == "fixed":
                return row["aligned"] is None
            if row["selection"] == "held":
                return False
            if isinstance(ref, dict) and row["chosen"]["support"] != [
                ref["source_sentence"]
            ]:
                return "different_sentence"
            return True

        x, y = outcome(a), outcome(b)
        for subset in ("all", "digits" if a["numeric"] else "no_digits"):
            c = counts.setdefault(subset, {}).setdefault(group, Counter())
            c["total"] += 1
            c["before"] += x is True
            c["after"] += y is True
            c["gained"] += x is not True and y is True
            c["lost"] += x is True and y is not True
            if x == "different_sentence" or y == "different_sentence":
                c["different_before"] += x == "different_sentence"
                c["different_after"] += y == "different_sentence"
        if x != y:
            changes[key] = [x, y]
    return {"counts": counts, "changes": changes}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("before", type=Path)
    p.add_argument("after", type=Path)
    p.add_argument("--mode", choices=["fixed", "selection"], required=True)
    p.add_argument("--reference", type=Path)
    args = p.parse_args()
    ref = json.loads(args.reference.read_text()) if args.reference else None
    if isinstance(ref, list):
        ref = index(ref)
    print(
        json.dumps(
            compare(
                json.loads(args.before.read_text()),
                json.loads(args.after.read_text()),
                args.mode,
                ref,
            ),
            ensure_ascii=False,
            indent=2,
        )
    )
