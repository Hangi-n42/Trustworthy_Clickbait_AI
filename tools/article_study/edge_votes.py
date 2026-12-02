"""Collect semantic recovery votes without giving the judge the reference or earlier scores."""

import argparse
from functools import lru_cache
from clue.article_judge import ArticleJudge
from claim_probe import verify_edge
from clue.core import canonical, rows, sentences

p = argparse.ArgumentParser(description=__doc__)
for flag in ("weights", "model", "input", "out"):
    p.add_argument("--" + flag, required=True)
p.add_argument("--generic-question", action="store_true")
args = p.parse_args()
judge = ArticleJudge(args.weights, args.model, "cuda")
check = lru_cache(1024)(
    lambda c, q, k: verify_edge(judge, c, q, k, args.generic_question)
)
with open(args.out, "x") as f:
    for item in rows(args.input):
        a, c = item["article"], item["candidate"]
        out = {"id": item["id"], "model": args.model, "votes": []}
        if not a["local_inference"]:
            out["reason"] = "local_rights_or_body_missing"
        else:
            pool = sentences(a["body"])
            for role in ("support", "counter"):
                for n in c[role]:
                    try:
                        out["votes"].append(
                            check(c["claim"], pool[n - 1]["text"], role)
                        )
                    except (ValueError, RuntimeError) as e:
                        out["votes"].append({"reason": str(e)[:150]})
        f.write(canonical(out) + "\n")
        f.flush()
