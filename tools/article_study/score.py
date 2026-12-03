"""Score label-free, group-frozen articles on the competition GPU."""

import argparse
import time
from pathlib import Path

import torch

from clue.article_judge import MODELS, ArticleJudge, combine
from clue.core import canonical, digest, read_json, rows

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--model", required=True, choices=sorted(read_json(MODELS)))
p.add_argument("--weights", required=True)
p.add_argument("--input", required=True)
p.add_argument("--out", required=True, type=Path)
args = p.parse_args()
key = args.model
m = ArticleJudge(args.weights, key, "cuda")
out = args.out
with out.open("x") as f:
    for a in rows(args.input):
        d = {
            "case_id": a["case_id"],
            "article_hash": digest(a),
            "fingerprint": m.fingerprint,
            "model": key,
        }
        try:
            t = time.perf_counter()
            first = m.vote(a)
            d["t1"] = time.perf_counter() - t
            t = time.perf_counter()
            second = m.vote(a, True)
            d["t2"] = time.perf_counter() - t
            d["votes"] = [first, second]
            for name, votes in [("single", [first]), ("balanced", [first, second])]:
                try:
                    d[name] = combine(votes)
                except ValueError as e:
                    d[name] = None
                    d[name + "_error"] = str(e)
        except (RuntimeError, ValueError) as e:
            d["error"] = str(e)[:160]
        f.write(canonical(d) + "\n")
        f.flush()
print("ok", out, torch.cuda.max_memory_allocated(), flush=True)
