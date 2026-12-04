"""Aggregate the frozen #57 A100 regression without reading human judgments."""

import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

from clue.citation import parts_of
from clue.core import canonical, digest, rows, sentences, strict_json
from clue.models import hash_file, linked_candidate, parse_model_json
from clue.selection import MAX_NOMINATIONS
from tools.article_study.grade_claim_ablation import ARMS


# The result archive fingerprint was published before this diagnostic.
ARCHIVE = "9455ff74a1dee8ae71e73175d0afcceeb4bfcad8c197051f0ed1a32cc0adc761"


def replay(inputs, result_zip):
    if hash_file(result_zip) != ARCHIVE:
        raise ValueError("not_the_frozen_regression")
    with ZipFile(result_zip) as archive:
        versions = strict_json(archive.read("versions.json"))
        if hash_file(inputs) != versions["input_hashes"]["full-title-ax-inputs.jsonl"]:
            raise ValueError("unexpected_inputs")

        def records(name):
            return [strict_json(line) for line in archive.read(name).splitlines()]

        originals = records("ax-original-8.jsonl")
        arms = {(r["id"], r["arm"]): r for r in records("four-arms-32.jsonl")}
        fixed = records("fixed-30.jsonl")

    counts = Counter()
    outcomes = {arm: Counter() for arm in ARMS}
    for trial, original in zip(rows(inputs), originals, strict=True):
        a = trial["article"]
        raw = original["trace"]["raw"]
        if (
            trial["id"] != original["id"]
            or digest(trial) != original["input_hash"]
            or digest(a) != original["article_hash"]
            or sha256(raw.encode()).hexdigest() != original["first_response_sha256"]
        ):
            raise ValueError("unpaired_original")
        counts["articles"] += 1
        parts = parts_of(a["title"])
        counts["claims"] += len(parts)
        without_digits = not any(c.isdigit() for c in a["title"])
        counts["articles_without_title_digits"] += without_digits
        nom = original["nominations"]
        if nom is None:
            counts["claims_before_verifier"] += len(parts)
        else:
            if parse_model_json(raw) != nom:
                raise ValueError("changed_first_nomination")
            flat = linked_candidate(a, parts, nom, nomination_limit=MAX_NOMINATIONS)
            selected = set(flat["support"] + flat["counter"])
            body_size = len(sentences(a["body"]))
            counts["body_sentences"] += body_size
            counts["outside_all_nominations"] += body_size - len(selected)
            for part, link in zip(parts, nom["links"], strict=True):
                counts["routable_claims"] += 1
                counts["flat_linked_role_bundles_differ"] += any(
                    set(link[k]) != set(flat[k]) for k in ("support", "counter")
                )
                if link["support"] and not part["claim"].endswith(("?", "？")):
                    counts["other_claim_sentences_newly_searchable"] += len(
                        selected.difference(link["support"], link["counter"])
                    )
        baseline = arms[trial["id"], ARMS[0]]
        for arm in ARMS:
            row = arms[trial["id"], arm]
            if (
                row["original_row_sha256"] != digest(original)
                or row["first_response_sha256"] != original["first_response_sha256"]
                or row["input_hash"] != digest(trial)
                or row["nominations_hash"] != digest(nom)
            ):
                raise ValueError("unpaired_arm")
            out = outcomes[arm]
            out["before_verifier"] += nom is None
            out["examined"] += row["final_examined_citations"] is not None
            out["pass"] += row["decision"] == "pass"
            if without_digits:
                out["pass_without_title_digits"] += row["decision"] == "pass"
            out["gained"] += (
                baseline["decision"] == "hold" and row["decision"] == "pass"
            )
            out["lost"] += baseline["decision"] == "pass" and row["decision"] == "hold"
            if "selection_trace" in row and row["selection_trace"]:
                out["reselected"] += row["selection_trace"]["status"] == "recovered"

    failures = {version: Counter() for version in ("old", "new")}
    changed = 0
    for row in fixed:
        for hypothesis in row["hypotheses"].values():
            pair = hypothesis["outcomes"]
            changed += pair["old"]["decision"] != pair["new"]["decision"]
            for version, result in pair.items():
                failures[version][result["failure_reason"] or "pass"] += 1
    return dict(
        selection=counts,
        arms=outcomes,
        fixed_bundles=len(fixed),
        fixed_first_stop=failures,
        fixed_changed_decisions=changed,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", required=True, type=Path)
    parser.add_argument("--result-zip", required=True, type=Path)
    args = parser.parse_args()
    print(canonical(replay(args.inputs, args.result_zip)))
