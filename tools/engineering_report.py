"""Summarise private engineering runs. No article text or source ID in the export."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from clue.core import (
    EVIDENCE_VERSION,
    checked_preview,
    digest,
    read_json,
    rows,
    write_json,
)
from clue.evaluation import metrics
from clue.policy import calibrated, fit_crt, signals


def build(samples, run, controls):
    articles = list(rows(samples / "articles.jsonl"))
    ref = {x["case_id"]: x for x in rows(samples / "references.jsonl")}
    outputs = list(rows(run / "scores.jsonl"))
    by_id = {r["case_id"]: r for r in outputs}
    if (
        len(outputs) != len(articles)
        or set(by_id) != set(ref)
        or any(by_id[x["case_id"]]["article_hash"] != digest(x) for x in articles)
    ):
        raise ValueError("incomplete_or_mismatched_run")
    crt, counts = fit_crt(outputs, list(ref.values()))
    table = defaultdict(list)
    raw_choices = defaultdict(Counter)
    evidence = Counter()
    impacts = Counter()
    routes = Counter()
    p2 = []
    time = [z["seconds"]["total"] for z in outputs]
    for x in articles:
        k = x["case_id"]
        r = by_id[k]
        y = ref[k]
        s = signals(r, crt)
        impacts[str(s["impact"])] += 1
        try:
            checked_preview(x, r["candidate"], r["relations"], r.get("part_relations"))
            status = "passed"
        except (TypeError, ValueError) as exc:
            status = str(exc)
        evidence[status] += 1
        for name, v in r["scores"].items():
            raw_choices[name][
                (v or {}).get("reason") or ("scored" if v else "failed")
            ] += 1
        for flag in s["flags"]:
            routes[flag] += 1
        if y["part"] == 2 and s["p2"] is not None:
            p2.append((s["p2"], int(y["changed"])))
        if y["part"] != 1:
            continue
        for name, raw in [("ax", s["raw"]), ("alt", (r.get("alt") or {}).get("raw"))]:
            if raw is None:
                continue
            table[(name, y["split"], "raw")].append((raw, int(y["changed"])))
            score = calibrated(raw, crt["calibration"].get(name))
            if score is not None:
                table[(name, y["split"], "calibrated")].append(
                    (score, int(y["changed"]))
                )
    pairs = Counter()
    for z in rows(run / "pairs.jsonl"):
        p = by_id[z["case_id"]]["scores"]["dq1"]["score"]
        q = z["normal"]["score"]
        outcome = (
            "unscored"
            if p is None or q is None
            else "increase"
            if p > q
            else "tie"
            if p == q
            else "reverse"
        )
        pairs[outcome] += 1
    ns = read_json(controls / "nli.json")
    confusion = Counter((d["expected"], d["actual"]) for d in ns)
    synthetic = list(rows(controls / "scores.jsonl"))
    marks = sum(bool(r["preview"]) for r in synthetic)
    m = read_json(run / "run.json")
    manifest = read_json(samples / "manifest.json")
    return {
        "population": "engineering development only",
        "articles": len(articles),
        "manifest": manifest,
        "model_device": m["device"],
        "runtime": {
            "torch": m["torch"],
            "transformers": m["transformers"],
            "os": m["os"],
        },
        "model_fingerprint": m["fingerprint"],
        "question_config": m["spec"],
        "evidence_version": EVIDENCE_VERSION,
        "outputs_digest": digest(outputs),
        "p1_p2": {
            "part1": sum(r["part"] == 1 for r in ref.values()),
            "part2": sum(r["part"] == 2 for r in ref.values()),
        },
        "calibration_rows": counts,
        "development_crt": crt,
        "choice_outcomes": dict(raw_choices),
        "impact": dict(impacts),
        "flags_overlapping": dict(routes),
        "preview_check": dict(evidence),
        "public_quote_authorized": sum(x["quotation"] for x in articles),
        "duration_seconds": {
            "min": min(time),
            "median": median(time),
            "max": max(time),
            "sum": round(sum(time), 3),
        },
        "p1_metrics": {"/".join(k): metrics(v) for k, v in sorted(table.items())},
        "p2_separate_metrics": metrics(p2),
        "paired_p1_source_titles": dict(pairs),
        "dq7_synthetic_confusion": {" / ".join(k): v for k, v in confusion.items()},
        "synthetic": {
            "base_plus_embedded_notes": len(synthetic),
            "passed_extractive_check": marks,
        },
        "human_h_c5_common": 0,
        "formal_sealed_runs": 0,
        "automatic_external_releases": 0,
    }


def main():
    p = argparse.ArgumentParser()
    for k in ("samples", "run", "controls", "out"):
        p.add_argument("--" + k, type=Path, required=True)
    a = p.parse_args()
    write_json(a.out, build(a.samples, a.run, a.controls))
    from clue.core import text_hash

    refs = {r["case_id"]: r for r in rows(a.samples / "references.jsonl")}
    excluded = sorted(
        {
            (refs[x["case_id"]]["group"], text_hash(x["body"]))
            for x in rows(a.samples / "articles.jsonl")
        }
    )
    write_json(
        a.out.with_name("development_groups.json"),
        {
            "usage": "exclude these original/effective bodies from all independent tests; also check near duplicates locally",
            "groups": [{"original": g, "effective": e} for g, e in excluded],
        },
    )


if __name__ == "__main__":
    main()
