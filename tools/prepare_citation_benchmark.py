"""Prepare fixed public policy-news NLI pairs and a separate controlled retrieval task."""

import argparse
import csv
import io
from collections import Counter
import hashlib
import json
from pathlib import Path
from random import Random
import re

from clue.core import digest, sentences, write_json

SOURCE_SHA = "0699db82be17766b26e199864e6260443e17ec6e91d1870e876419e388f245b1"
SEED = "clue-grounded-citation-policy-v1"
FILLER = "편집부는 독자에게 사진의 출처를 별도로 안내했다."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--confirmation", choices=["news", "xnli", "general"])
    parser.add_argument("--xnli", type=Path)
    parser.add_argument("--round", type=int, choices=(2, 3, 4, 5, 6), default=2)
    args = parser.parse_args()
    if args.confirmation == "xnli" and not args.xnli:
        parser.error("--confirmation xnli requires --xnli")
    if not args.confirmation and args.round != 2:
        parser.error("--round requires a confirmation corpus")
    if (args.round == 6) != (args.confirmation == "general"):
        parser.error("round 6 uses --confirmation general")
    raw = args.source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA:
        raise ValueError("wrong_klue_revision")
    pool = [
        r
        for r in json.loads(raw)
        if r["source"] == "policy" and len(sentences(r["premise"])) == 1
    ]
    rng = Random(SEED)
    rng.shuffle(pool)
    if args.confirmation:
        manifest_path = (
            Path(__file__).resolve().parents[1]
            / "docs/final_round/evidence/citation_benchmark_ids.json"
        )
        manifest = json.loads(manifest_path.read_text())[str(args.round)]
        if args.confirmation in ("news", "general"):
            index = {r["guid"]: r for r in json.loads(raw)}
            pool = [index[i] for i in manifest[args.confirmation]]
        else:
            payload = args.xnli.read_bytes()
            if (
                hashlib.sha256(payload).hexdigest()
                != "0db53cf8e182283a0d0404ec3fe1b15d1e29236d23d22082dc20d43067254b3e"
            ):
                raise ValueError("wrong_xnli_revision")
            items = list(
                csv.DictReader(
                    io.StringIO(payload.decode()),
                    delimiter="\t",
                    quoting=csv.QUOTE_NONE,
                )
            )
            pool = [
                dict(
                    guid=f"xnli-{i}",
                    premise=items[i]["sentence1"],
                    hypothesis=items[i]["sentence2"],
                    gold_label=items[i]["gold_label"],
                )
                for i in manifest["xnli_zero_based_rows"]
            ]
        rng = Random("clue-citation-confirmation-v2")

    seen, seen_titles, counts = set(), set(), Counter()
    source_by_id = {r["guid"]: r["premise"] for r in pool}
    fixed, selection, gold = [], [], []
    for r in pool:
        y = r["gold_label"]
        key = re.sub(r"\W", "", r["premise"])
        title = re.sub(r"\W", "", r["hypothesis"])
        if (
            (key in seen and args.round != 5)
            or title in seen_titles
            or (not args.confirmation and counts[y] >= 40)
        ):
            continue
        seen.add(key)
        seen_titles.add(title)
        counts[y] += 1
        a = dict(
            case_id=r["guid"],
            version="xnli-test-ko" if args.confirmation == "xnli" else "klue-dev-1.1",
            title=r["hypothesis"],
            body=r["premise"],
            local_inference=True,
            quotation=False,
        )
        c = dict(claim=a["title"], support=[1], counter=[], reason="context")
        fixed.append(dict(id=r["guid"], article=a, candidate=c))
        distractor = (
            source_by_id[manifest["distractor"][r["guid"]]]
            if args.confirmation and args.round >= 5
            else FILLER
        )
        order = [r["premise"], distractor]
        rng.shuffle(order)
        sel_a = dict(a, body="\n".join(order), version="controlled-retrieval")
        selection.append(
            dict(id=r["guid"], article=sel_a, candidate=dict(c, support=[]))
        )
        gold.append(
            dict(id=r["guid"], label=y, source_sentence=order.index(r["premise"]) + 1)
        )
    expected = (
        {2: 24, 3: 27, 4: 19, 5: 78}[args.round]
        if args.confirmation == "news"
        else ({4: 60, 5: 50}.get(args.round, 40) if args.confirmation else 40)
    )
    if args.confirmation == "general":
        expected = 50
    if sorted(counts.values()) != [expected] * 3:
        raise ValueError("insufficient_groups")
    args.out.mkdir(exist_ok=False, mode=0o700)
    for name, data in [("fixed", fixed), ("selection", selection), ("gold", gold)]:
        write_json(args.out / (name + ".json"), data)
        print(name, len(data), digest(data))


if __name__ == "__main__":
    main()
