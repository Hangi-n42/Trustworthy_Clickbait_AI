"""Grade bound, preregistered deletion references after inference; emit aggregates only."""
import argparse
import hashlib
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from clue.core import digest, read_json, rows, write_json
from clue.models import hash_file


def grade(queries, refs, outputs):
    def index(records):
        items = list(records)
        out = {v["id"]: v for v in items}
        if not items or len(items) != len(out):
            raise ValueError("empty_or_duplicate_record")
        return out

    inputs, reference, actual = map(index, (queries, refs, outputs))
    if inputs.keys() != reference.keys() or inputs.keys() != actual.keys():
        raise ValueError("trial_ids_differ")
    counts = {}
    for key, q in inputs.items():
        label, result = reference[key], actual[key]
        if (digest(q["article"]) != q["source_hash"] or label["source_hash"] != q["source_hash"]
                or result["row_hash"] != digest(q)):
            raise ValueError("trial_binding_mismatch")
        if label["judgment"] not in ("material", "dispensable", "review"):
            raise ValueError("unknown_reference")
        if q["cohort"] not in ("natural", "constructed") or q["scope"] not in ("single", "bundle"):
            raise ValueError("unknown_group")
        provenance = "analyst_source_reading" if q["cohort"] == "natural" else "constructed_pair"
        if label["provenance"] != provenance:
            raise ValueError("invalid_reference_source")
        if type(result["candidate"]) is not bool or type(result["baseline"]) is not bool:
            raise ValueError("invalid_decision")
        group = counts.setdefault(q["cohort"] + "/" + q["scope"], {})
        count = group.setdefault(label["judgment"], Counter())
        count["n"] += 1
        old, new = result["baseline"], result["candidate"]
        count["baseline_allow"] += old
        count["candidate_allow"] += new
        count["new_allow"] += new and not old
        count["new_hold"] += old and not new
        if not new:
            if result["hard_veto_ids"]:
                count["stopped_by_hard_veto"] += 1
            elif result["semantic_hold_ids"]:
                count["stopped_by_individual_model"] += 1
            else:
                count["stopped_by_joint_model"] += 1
    return counts


def grade_matched_titles(queries, refs, outputs):
    """Keep the body and cited sentence IDs fixed while the title's claim changes."""
    if not any("original_body_sha256" in r for r in refs):
        return None
    by_id = {q["id"]: q for q in queries}
    predictions = {r["id"]: r for r in outputs}
    pairs = {}
    for ref in refs:
        q = by_id[ref["id"]]
        body_hash = hashlib.sha256(q["article"]["body"].encode()).hexdigest()
        label = ref["judgment"]
        if (q["cohort"] != "constructed" or ref.get("original_body_sha256") != body_hash
                or label not in ("dispensable", "material")):
            raise ValueError("unbound_title_pair")
        group = pairs.setdefault((body_hash, tuple(q["keep"]), tuple(q["drop"])), {})
        if label in group:
            raise ValueError("duplicate_pair_label")
        group[label] = q["id"]
    scores = {name: Counter() for name in ("baseline", "candidate")}
    for group in pairs.values():
        if group.keys() != {"dispensable", "material"}:
            raise ValueError("incomplete_title_pair")
        safe, needed = group["dispensable"], group["material"]
        if by_id[safe]["article"]["title"] == by_id[needed]["article"]["title"]:
            raise ValueError("unchanged_pair_title")
        for name, count in scores.items():
            safe_allow = predictions[safe][name]
            needed_allow = predictions[needed][name]
            count["n"] += 1
            count["both_correct"] += safe_allow and not needed_allow
            count["both_held"] += not safe_allow and not needed_allow
            count["both_allowed"] += safe_allow and needed_allow
            count["reversed"] += not safe_allow and needed_allow
    return scores


def order_diagnostics(queries, outputs):
    """Describe the two recorded choices before the odds threshold or hard veto."""
    by_id = {r["id"]: r for r in outputs}
    groups = {}
    for q in queries:
        result = by_id[q["id"]]
        key = q["cohort"] + "/" + q["scope"]
        count = groups.setdefault(key, {"vote_reason": Counter(), "direction": Counter(),
                                        "first_prefers_loss": 0, "min_choice_mass": None})
        joint = result["joint"]
        count["vote_reason"][joint["reason"]] += 1
        votes = joint["votes"]
        if len(votes) != 2:
            count["direction"]["incomplete"] += 1
            continue
        a, b = (v["distortion_log_odds"] for v in votes)
        lower = min(v["mass"] for v in votes)
        mass = count["min_choice_mass"]
        count["min_choice_mass"] = min(lower, mass) if mass is not None else lower
        count["first_prefers_loss"] += a > 0
        if min(a, b) > 0:
            kind = "both_loss"
        elif max(a, b) < 0:
            kind = "both_preserved"
        elif not a or not b:
            kind = "tie"
        else:
            kind = "opposite"
        count["direction"][kind] += 1
    return groups


def write_aggregate(output, protected, aggregate):
    destination = Path(output).resolve()
    if destination.exists() and any(destination.samefile(path) for path in protected):
        raise ValueError("output_would_overwrite_frozen_evidence")
    # Replace only the destination directory entry after a complete write.
    # A link added concurrently can never cause an in-place overwrite of a source.
    with TemporaryDirectory(dir=destination.parent) as directory:
        new_file = Path(directory) / "aggregate.json"
        write_json(new_file, aggregate)
        new_file.replace(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("input", "reference", "reference-sha", "run", "out"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    run = Path(args.run)
    receipt_path, raw = run / "receipt.json", run / "raw.jsonl"
    receipt = read_json(receipt_path)
    if (receipt["complete"] is not True or hash_file(Path(args.input)) != receipt["input_sha256"]
            or hash_file(Path(args.reference)) != args.reference_sha
            or hash_file(raw) != receipt["raw_sha256"]):
        raise ValueError("run_or_frozen_file_mismatch")
    queries, refs, outputs = (list(rows(path)) for path in (args.input, args.reference, raw))
    counts = grade(queries, refs, outputs)
    if sum(c["n"] for g in counts.values() for c in g.values()) != receipt["expected"]:
        raise ValueError("count_mismatch")
    write_aggregate(args.out, (args.input, args.reference, raw, receipt_path), {"input_sha256": receipt["input_sha256"],
        "reference_sha256": args.reference_sha, "raw_sha256": receipt["raw_sha256"],
        "protocol_hash": receipt["protocol_hash"], "groups": counts,
        "matched_titles": grade_matched_titles(queries, refs, outputs),
        "order_diagnostics": order_diagnostics(queries, outputs)})


if __name__ == "__main__":
    main()
