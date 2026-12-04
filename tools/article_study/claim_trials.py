"""Compare both A.X evidence prompts using identical original articles and independent checks."""

import argparse
from functools import lru_cache

from clue.citation import V7_1_R9, inspect_record
from clue.core import canonical, digest, rows
from clue.models import LocalModels
from clue.selection import choose_evidence

parser = argparse.ArgumentParser(description=__doc__)
for field in ("input", "out", "ax-dir", "nli-dir", "citation-dir"):
    parser.add_argument("--" + field, required=True)
parser.add_argument(
    "--repair-only",
    action="store_true",
    help="Run the targeted missing-claim follow-up only.",
)
parser.add_argument(
    "--focused-only", action="store_true", help="Run the short per-claim nomination."
)
args = parser.parse_args()
model = LocalModels(args.ax_dir, args.nli_dir, "cuda", args.citation_dir)
with open(args.out, "x") as out:
    for article in rows(args.input):
        score = lru_cache(maxsize=512)(model.citation_model)
        result = dict(case_id=article["case_id"], article_hash=digest(article))
        methods = (
            ("base", model.extract),
            ("claims", model.extract_parts),
            ("single_claim", model.extract_each),
        )
        if args.repair_only:
            methods = (("repaired", model.extract_repaired),)
        if args.focused_only:
            methods = (("focused", model.extract_focused),)
        for arm, generate in methods:
            trace = {}
            row = {"generation": trace}
            result[arm] = row
            try:
                original = generate(article, trace)
                row["original"] = original
                candidate, record, log = choose_evidence(article, original, score, version=V7_1_R9)
                row.update(candidate=candidate, record=record, selection=log)
                if record is None:
                    row["reason"] = log.get("stop") or log.get("original_reason")
                else:
                    checked = inspect_record(article, candidate, record)
                    row["reason"] = checked["reason"]
                    row["check"] = checked
            except (ValueError, RuntimeError, TypeError, KeyError) as exc:
                row["reason"] = str(exc)[:160]
        out.write(canonical(result) + "\n")
        out.flush()
