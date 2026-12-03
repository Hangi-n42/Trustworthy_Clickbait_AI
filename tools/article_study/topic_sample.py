"""Reconstruct the fixed topic comparison locally from the permitted Training release."""

import argparse
from pathlib import Path

from clue.core import canonical, digest, read_json, sentences, text_hash


def reconstruct(labels, manifest, challenge=False):
    if labels.parent.name != "Training":
        raise ValueError("training_release_required")
    groups = []
    for group in manifest["groups"]:
        if (
            group["category"] not in {"EC", "IS", "GB"}
            or Path(group["member"]).name != group["member"]
        ):
            raise ValueError("invalid_release_member")
        path = (
            labels / ("TL_Part1_Clickbait_Auto_" + group["category"]) / group["member"]
        )
        data = read_json(path)
        source, gold = data["sourceDataInfo"], data["labeledDataInfo"]
        if (
            gold["clickbaitClass"] != 0
            or text_hash(source["newsContent"]) != group["group"]
        ):
            raise ValueError("source_changed")
        groups.append((source["newsTitle"], source["newsContent"], gold["newTitle"]))
    articles = []
    for i, (original, body, swap) in enumerate(groups):
        donor = groups[(i + 5) % len(groups)][1]
        extra = " ".join(s["text"] for s in sentences(donor)[:3])
        mixed = body + "\n" + extra if i % 2 else extra + "\n" + body
        group = manifest["groups"][i]
        arms = [
            ("original", original, body),
            ("swap", swap, body),
            ("tail" if i % 2 else "late", original, mixed),
        ]
        if challenge:
            old, new = group["within_event_edit"]
            if old not in original:
                raise ValueError("challenge_text_changed")
            arms = [("same_event", original.replace(old, new, 1), body)]
        for arm, title, text in arms:
            case = "TC-" + digest([manifest["seed"], group["member"], arm])[:12]
            if challenge:
                original_id = (
                    "TC-" + digest([manifest["seed"], group["member"], "original"])[:12]
                )
                case = "TC-" + digest([original_id, arm, title])[:12]
            articles.append(
                dict(
                    case_id=case,
                    title=title,
                    body=text,
                    version=digest([title, text]),
                    local_inference=True,
                    quotation=False,
                )
            )
    return sorted(articles, key=lambda a: a["case_id"])


if __name__ == "__main__":
    import hashlib
    import os

    p = argparse.ArgumentParser(description=__doc__)
    for name in ("labels", "manifest", "out"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--challenge", action="store_true")
    args = p.parse_args()
    manifest = read_json(args.manifest)
    records = reconstruct(args.labels, manifest, args.challenge)
    data = "".join(canonical(a) + "\n" for a in records).encode()
    if (
        hashlib.sha256(data).hexdigest()
        != manifest["challenge_sha256" if args.challenge else "input_sha256"]
    ):
        raise ValueError("frozen_input_mismatch")
    with os.fdopen(
        os.open(args.out, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb"
    ) as f:
        f.write(data)
