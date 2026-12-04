"""Offline paired citation experiment. Inputs, raw scores and text stay outside Git."""

import argparse
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path
import re

from clue.citation import V7_1_R9, load_citation_models, fixed_record, inspect_record
from clue.core import (
    checked_preview,
    digest,
    read_json,
    title_parts,
    validate_candidate,
)
from clue.models import LocalModels


def compare(inputs, baseline, verifier, recover=None):
    results = []
    for row in inputs:
        a, c = row["article"], row["candidate"]
        if not a["local_inference"]:
            raise ValueError("local_rights_missing")

        def legacy():
            quotes = validate_candidate(a, c)
            rel = [baseline(q["text"], a["title"]) for q in quotes]
            parts = title_parts(a["title"])
            matrix = (
                [[baseline(q["text"], p["claim"]) for q in quotes] for p in parts]
                if len(parts) > 1
                else []
            )
            return checked_preview(a, c, rel, matrix)

        try:
            legacy()
            old = None
        except ValueError as exc:
            old = str(exc)
        try:
            rec = fixed_record(a, c, verifier, version=V7_1_R9)
            new = inspect_record(a, c, rec)["reason"]
        except ValueError as exc:
            new = str(exc)
        result = {
            "id": row["id"],
            "article_hash": digest(a),
            "candidate_hash": digest(c),
            "numeric": bool(re.search(r"\d", a["title"])),
            "legacy": old,
            "aligned": new,
        }
        if recover:
            result.update(recover(a, c, verifier))
        results.append(result)
    return results


def main():
    from transformers import AutoTokenizer, AutoModelForSequenceClassification
    import torch

    p = argparse.ArgumentParser(description=__doc__)
    for field in ("input", "nli", "ko", "out"):
        p.add_argument("--" + field, required=True)
    p.add_argument("--device", choices=["mps", "cpu", "cuda"], required=True)
    p.add_argument("--recover", action="store_true")
    p.add_argument(
        "--counter-probe",
        action="store_true",
        help="Evaluate the same nominated sentence in the counter role.",
    )
    args = p.parse_args()
    torch.set_num_threads(min(4, torch.get_num_threads()))
    source = read_json(args.input)
    if args.counter_probe:
        for row in source:
            c = row["candidate"]
            if not c["support"] or c["counter"] or args.recover:
                raise ValueError("counter_probe_requires_fixed_support")
            row["candidate"] = dict(c, support=[], counter=c["support"])
    baseline = LocalModels.__new__(LocalModels)
    baseline.torch = torch
    baseline.nt = AutoTokenizer.from_pretrained(args.nli, local_files_only=True)
    baseline.nli = AutoModelForSequenceClassification.from_pretrained(
        args.nli, local_files_only=True
    ).eval()

    recover = None
    if args.recover:
        from clue.selection import choose_evidence

        def recover(a, c, score):
            chosen, record, log = choose_evidence(a, c, score, version=V7_1_R9)
            return {
                "selection": log["status"],
                "chosen": chosen,
                "attempts": log["attempts"],
                "method": log.get("method"),
                "compact_checks": log.get("compact_checks", []),
                "stop": log.get("stop"),
                "check": inspect_record(a, chosen, record)
                if record is not None
                else None,
            }

    base = lru_cache(2048)(baseline.relation)
    verifier = load_citation_models(args.ko, args.device, base)
    results = compare(source, base, lru_cache(2048)(verifier), recover)
    with Path(args.out).open("x") as f:
        json.dump(results, f, ensure_ascii=False)
    for key in ("legacy", "aligned"):
        print(key, Counter(r[key] for r in results))


if __name__ == "__main__":
    main()
