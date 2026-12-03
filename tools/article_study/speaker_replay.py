"""Replay the final source-attribution check on fixed citations; writes private records."""

import argparse
import hashlib
import os
from pathlib import Path

from clue.article_judge import ArticleJudge
from clue.attribution import display_excerpt, select_excerpts
from clue.core import canonical, digest, read_json, rows, sentences
from clue.topic_review import EXTRACTIVE_CHOICES, EXTRACTIVE_WITNESS, confirmed


def release_inputs(labels, manifest):
    if labels.parent.name != "Training":
        raise ValueError("training_release_required")
    for row in manifest["locations"]:
        member = row["member"]
        if row["category"] not in {"EC", "IS", "GB"} or Path(member).name != member:
            raise ValueError("invalid_release_member")
        path = labels / ("TL_Part1_Clickbait_Auto_" + row["category"]) / member
        body = read_json(path)["sourceDataInfo"]["newsContent"]
        if hashlib.sha256(body.encode()).hexdigest() != row["body_sha256"]:
            raise ValueError("source_changed")
        yield member + ":" + str(row["sentence"]), body, [row["sentence"]]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--labels", type=Path)
    source.add_argument("--frozen", type=Path, help="private fixed bundles from #69")
    p.add_argument(
        "--manifest",
        type=Path,
        default=Path("docs/final_round/evidence/speaker_check.json"),
    )
    p.add_argument("--model-dir", required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.labels:
        cases = release_inputs(args.labels, read_json(args.manifest))
    else:
        cases = (
            (r["id"], r["material"]["전체 본문"], r["ids"]) for r in rows(args.frozen)
        )
    judge = ArticleJudge(args.model_dir, "mid", "cuda")
    with os.fdopen(
        os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
    ) as out:
        for key, body, ids in cases:
            pool = sentences(body)
            if not ids or any(
                type(i) is not int or not 1 <= i <= len(pool) for i in ids
            ):
                raise ValueError("invalid_replay_position")
            items = select_excerpts(body, pool, ids)
            material = {
                "전체 본문": body,
                "인용": [display_excerpt(body, x) for x in items],
            }
            votes = []
            ok = bool(items) and confirmed(
                judge, EXTRACTIVE_WITNESS, material, EXTRACTIVE_CHOICES, votes
            )
            out.write(
                canonical(
                    {
                        "id": key,
                        "input_hash": digest(material),
                        "selected": items,
                        "passed": ok,
                        "trace": votes,
                    }
                )
                + "\n"
            )
            out.flush()


if __name__ == "__main__":
    main()
