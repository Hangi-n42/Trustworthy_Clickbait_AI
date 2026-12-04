"""Measure whether known C5 sentence sets can support any legal assignment of roles."""

import argparse
from collections import Counter
from functools import lru_cache
from itertools import product

from clue.citation import V7_1_R9, fixed_record, result_preview
from clue.core import canonical, rows
from clue.models import LocalModels

p = argparse.ArgumentParser(description=__doc__)
for name in (
    "articles",
    "sentence-sets",
    "ax",
    "nli",
    "citation",
    "article-model",
    "out",
):
    p.add_argument("--" + name, required=True)
args = p.parse_args()
articles = {a["case_id"]: a for a in rows(args.articles)}
m = LocalModels(args.ax, args.nli, "cuda", args.citation, args.article_model, citation_version=V7_1_R9)
with open(args.out, "x") as f:
    for r in rows(args.sentence_sets):
        a = articles[r["case_id"]]
        if a["version"] != r["version"]:
            raise ValueError("article_version_mismatch")
        ids = r["ids"]
        if not ids or len(set(ids)) != len(ids):
            raise ValueError("invalid_sentence_set")
        score = lru_cache(maxsize=256)(m.citation_model)
        held, accepted = Counter(), []
        for assignment in product(("support", "counter"), repeat=len(ids)):
            roles = {
                k: [n for n, t in zip(ids, assignment) if t == k]
                for k in ("support", "counter")
            }
            if any(len(v) > 2 for v in roles.values()):
                continue
            c = dict(claim=a["title"], reason="context", **roles)
            try:
                record = fixed_record(a, c, score, version=V7_1_R9)
                v = result_preview(
                    a,
                    dict(
                        candidate=c, citation_record=record, fingerprint=m.fingerprint
                    ),
                )
            except ValueError as exc:
                held[str(exc)] += 1
                continue
            accepted.append(dict(assignment=roles, coverage=v["coverage"]))
        f.write(
            canonical(
                dict(
                    case_id=r["case_id"],
                    version=r["version"],
                    sentences=len(ids),
                    tested=sum(held.values()) + len(accepted),
                    accepted=accepted,
                    held=held,
                )
            )
            + "\n"
        )
        f.flush()
