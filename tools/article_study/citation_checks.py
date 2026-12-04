"""Run independently supplied, label-free claim/citation probes; preserve both decisions."""

import argparse
from functools import lru_cache

import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from clue.citation import (
    V7_1_R9,
    fixed_record,
    inspect_record,
    load_citation_models,
    result_preview,
)
from clue.core import canonical, digest, rows
from clue.models import LocalModels

p = argparse.ArgumentParser(description=__doc__)
for key in ("input", "out", "nli-dir", "citation-dir"):
    p.add_argument("--" + key, required=True)
args = p.parse_args()
torch.set_num_threads(min(6, torch.get_num_threads()))
m = object.__new__(LocalModels)
m.torch = torch
m.nt = AutoTokenizer.from_pretrained(args.nli_dir, local_files_only=True)
m.nli = AutoModelForSequenceClassification.from_pretrained(
    args.nli_dir, local_files_only=True
).eval()
score = lru_cache(1024)(load_citation_models(args.citation_dir, "cuda", m.relation))
with open(args.out, "x") as f:
    for item in rows(args.input):
        article, candidate = item["article"], item["candidate"]
        row = dict(id=item["id"], article_hash=digest(article), candidate=candidate)
        try:
            record = fixed_record(article, candidate, score, version=V7_1_R9)
            row["record"] = record
            row["legacy_reason"] = inspect_record(article, candidate, record)["reason"]
            row["preview"] = result_preview(
                article,
                dict(
                    candidate=candidate,
                    citation_record=record,
                    fingerprint=V7_1_R9 + ":docp1-v1:probe",
                ),
            )
            row["reason"] = None
        except ValueError as exc:
            row["reason"] = str(exc)
        f.write(canonical(row) + "\n")
        f.flush()
