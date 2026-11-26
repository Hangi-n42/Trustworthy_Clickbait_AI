"""Join real model outputs to the reader gate without releasing licensed text."""

import argparse
from collections import Counter
from pathlib import Path
from clue.core import digest, read_json, rows, write_json
from clue.operations import Runtime
from clue.policy import fit_crt


def main():
    p = argparse.ArgumentParser()
    for f in ("articles", "reference", "scores", "controls", "db-dir", "out"):
        p.add_argument("--" + f, type=Path, required=True)
    a = p.parse_args()
    sources = list(rows(a.articles))
    raw = list(rows(a.scores))
    ref = list(rows(a.reference))
    crt, _ = fit_crt(raw, ref)
    db = Runtime.create(a.db_dir)
    key = lambda alias: (a.db_dir / (alias + ".key")).read_text()
    db.configure(key("lead"), crt, 1)
    idx = {r["case_id"]: r for r in raw}
    states = Counter()
    readers = Counter()
    for x in sources:
        states[db.ingest_cached(key("tech"), x, idx[x["case_id"]])] += 1
        z = db.reader(x["case_id"])
        readers[z["state"]] += 1
        if "preview" in z:
            raise ValueError("unexpected_real_article_release")
    other = a.db_dir.with_name(a.db_dir.name + "-synthetic")
    controlled = Runtime.create(other, True)
    k = lambda alias: (other / (alias + ".key")).read_text()
    controlled.configure(k("lead"), crt, 1)
    x = next(rows(a.controls / "articles.jsonl"))
    result = read_json(a.controls / "live_raw.json")
    assert digest(x) == result["article_hash"]
    controlled.ingest_cached(k("tech"), x, result)
    case = x["case_id"]
    before = controlled.reader(case)["state"]
    h = controlled.blind(k("primary"), case)["hash"]
    controlled.review(
        k("primary"), case, h, "lock", "preview", "scripted integration control"
    )
    controlled.review(k("primary"), case, h, "reveal")
    state = controlled.review(
        k("primary"), case, h, "decide", "preview", "scripted relation check"
    )
    if state == "second":
        controlled.review(
            k("lead"), case, h, "lock", "preview", "scripted second control"
        )
        controlled.review(k("lead"), case, h, "reveal")
        controlled.review(
            k("lead"), case, h, "decide", "preview", "scripted second check"
        )
    after = controlled.reader(case)
    if (
        before != "none"
        or after["state"] != "preview"
        or not all(
            x["body"][q["start"] : q["end"]] == q["text"]
            for q in after["preview"]["quotes"]
        )
    ):
        raise ValueError("synthetic_reader_roundtrip_failed")
    controlled.withdraw(k("tech"), case, "시험 철회")
    final = controlled.reader(case)["state"]
    event = controlled.event_rows(k("tech"), case)
    write_json(
        a.out,
        {
            "actual_articles": len(sources),
            "states": dict(states),
            "reader": dict(readers),
            "external_release": 0,
            "synthetic_real_inference": {
                "case_id": case,
                "model": result["fingerprint"],
                "pre": before,
                "post": after["state"],
                "withdraw": final,
                "ordered_events": [e["kind"] for e in event],
                "actor_type": "scripted test roles",
            },
            "private_ledgers": ["ledger.sqlite", "companion synthetic ledger"],
            "exposure": "development only",
        },
    )
    controlled.close()
    db.close()


if __name__ == "__main__":
    main()
