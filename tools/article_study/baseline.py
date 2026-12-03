import argparse
import time

from clue.core import canonical, digest, rows, sentences
from clue.models import LocalModels

p = argparse.ArgumentParser(
    description="Measure the unchanged A.X and sentence NLI baseline on CUDA."
)
for k in ("input", "out", "ax-dir", "nli-dir"):
    p.add_argument("--" + k, required=True)
args = p.parse_args()
m = LocalModels(args.ax_dir, args.nli_dir, "cuda")
with open(args.out, "x") as f:
    for a in rows(args.input):
        out = dict(
            case_id=a["case_id"],
            article_hash=digest(a),
            scores={},
            fingerprint=m.fingerprint,
        )
        for q in ("dq1", "dq1b", "dq5", "dq6"):
            start = time.perf_counter()
            try:
                v = m.choice(a, q)
                out["scores"][q] = {k: v[k] for k in ("score", "reason", "mass")}
            except (TypeError, RuntimeError, ValueError) as e:
                out["scores"][q] = {"score": None, "reason": str(e)[:150]}
            if q == "dq1":
                out["ax_seconds"] = time.perf_counter() - start
        start = time.perf_counter()
        try:
            out["alt"] = 1 - max(
                m.relation(x["text"], a["title"])["entailment"]
                for x in sentences(a["body"])
            )
        except (ValueError, RuntimeError) as e:
            out["alt"] = None
            out["alt_error"] = str(e)[:140]
        out["alt_seconds"] = time.perf_counter() - start
        f.write(canonical(out) + "\n")
        f.flush()
