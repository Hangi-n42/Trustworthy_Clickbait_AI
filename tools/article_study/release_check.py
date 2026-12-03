"""Verify that the paired evaluation really used the production infer records."""

import argparse
from collections import Counter
import math
import statistics
from pathlib import Path

from clue.citation import result_preview
from clue.core import canonical, digest, read_json, rows

p = argparse.ArgumentParser(description=__doc__)
for flag in (
    "articles",
    "baseline",
    "run",
    "model",
    "order",
    "scores-out",
    "summary-out",
):
    p.add_argument("--" + flag, required=True)
args = p.parse_args()
run = Path(args.run)


def by_case(path):
    records = list(rows(path))
    index = {r["case_id"]: r for r in records}
    if not index or len(index) != len(records):
        raise ValueError("empty_or_repeated_case")
    return index


articles = by_case(args.articles)
old = by_case(args.baseline)
actual = by_case(run / "scores.jsonl")
if actual.keys() != articles.keys() or old.keys() != actual.keys():
    raise ValueError("input_set_mismatch")

counts = Counter()
stops = Counter()
lengths = []
duration = []
normalized = []
metadata = read_json(run / "run.json")
if metadata.get("complete") is not True or metadata["input"] != digest(
    list(articles.values())
):
    raise ValueError("incomplete_run_or_reordered_input")
for case, r in actual.items():
    a = articles[case]
    if r["article_hash"] != digest(a) or old[case]["article_hash"] != r["article_hash"]:
        raise ValueError("input_version_mismatch")
    if r["fingerprint"] != metadata["fingerprint"]:
        raise ValueError("configuration_mismatch")
    for q, previous in old[case]["scores"].items():
        active = r["scores"].get(q) or {}
        if active.get("score") != previous["score"]:
            raise ValueError(f"primary_score_drift: {case} {q}")
    aux = r.get("alt") or {}
    if aux and (aux["model"], aux["order"]) != (args.model, args.order):
        raise ValueError("frozen_model_mismatch")
    normalized.append(
        dict(
            case_id=case,
            article_hash=r["article_hash"],
            **{args.order: aux.get("raw")},
            t1=r["seconds"].get("alt", 0),
            t2=0,
        )
    )
    counts["parsed_candidate"] += bool(r.get("candidate"))
    if r.get("preview"):
        preview = result_preview(a, r)
        if preview != r["preview"]:
            raise ValueError("replayed_preview_drift")
        counts["verified_articles"] += 1
        counts["verified_parts"] += len(preview["coverage"])
        for part in preview["coverage"]:
            if (not part["support"] and not part["counter"]) or part["claim"] != a[
                "title"
            ][part["start"] : part["end"]]:
                raise ValueError("unbound_title_span")
            counts["support_edges"] += len(part["support"])
            counts["counter_edges"] += len(part["counter"])
        if any(
            q["text"] != a["body"][q["start"] : q["end"]] for q in preview["quotes"]
        ):
            raise ValueError("unbound_quote")
    else:
        err = r["errors"]
        cause = (
            err.get("generate")
            or err.get("evidence")
            or err.get("selection")
            or "no_preview"
        )
        stops[(cause, (r.get("selection") or {}).get("stop") or "")] += 1
    duration.append(r["seconds"]["total"])
    lengths.extend(v["tokens"] for v in aux.get("votes", []))

counts["total"] = len(actual)
counts["article_rights_for_reader"] = sum(a["quotation"] for a in articles.values())
summary = dict(
    counts=counts,
    first_holds=[
        dict(reason=c, selection_detail=s, n=n) for (c, s), n in stops.most_common()
    ],
    total_median=statistics.median(duration),
    total_mean=statistics.mean(duration),
    p95=sorted(duration)[math.ceil(0.95 * len(duration)) - 1],
    max_input_tokens=max(lengths, default=None),
    run={k: v for k, v in metadata.items() if k != "files"},
)
Path(args.scores_out).write_text("".join(canonical(v) + "\n" for v in normalized))
Path(args.summary_out).write_text(canonical(summary) + "\n")
print(canonical(counts))
