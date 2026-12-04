"""Check proposal-marker retention and paired three-way verdicts on the eight frozen articles."""

import argparse
from collections import Counter
from functools import partial
import json
import os
from pathlib import Path
import re

from clue.citation import STANCE, V7_1_R9, V7_1_R10, has_proposal, support_gaps
from clue.citation_roles import checked_role
from clue.core import canonical
from clue.models import hash_file
from tools.article_study.initial_condition_replay import frozen_selections
from tools.article_study.paired_claim_trial import classify


def prepare(root):
    from kiwipiepy import Kiwi

    kiwi = Kiwi(num_workers=1)
    rows = []
    audit = Counter()
    for old, choices, pool, claim in frozen_selections(root).values():
        bundles = {
            arm: [pool[n - 1]["text"] for n in sorted(old | additional)]
            for arm, additional in choices.items()
        }
        selected = old | set.union(*choices.values())
        direct = []
        for line in pool:
            text = line["text"]
            audit["body_sentences"] += 1
            if line["id"] in selected:
                audit["selected_sentences"] += 1
            hits = list(re.finditer(STANCE["proposal"], text))
            if not hits:
                continue
            audit["body_sentences_with_old_marker"] += 1
            tokens = kiwi.tokenize(text)
            for hit in hits:
                span = [
                    i
                    for i, t in enumerate(tokens)
                    if t.start < hit.end() and t.start + t.len > hit.start()
                ]
                if not span:
                    raise ValueError("unmapped_marker")
                i = span[0]
                morphs = [(tokens[n].form, tokens[n].tag) for n in span]
                if morphs == [("건", "NNB"), ("의", "JKG")]:
                    kind = "count_particle"
                elif (
                    morphs == [(hit.group(), "NNG")]
                    and i + 1 < len(tokens)
                    and (tokens[i + 1].form, tokens[i + 1].tag) == ("하", "XSV")
                ):
                    kind = "inflected_" + hit.group()
                    direct.append(text)
                else:
                    kind = "unclassified"
                audit["body_" + kind] += 1
                if line["id"] in selected:
                    audit["selected_" + kind] += 1
            audit["body_marker_sentences_retained"] += int(has_proposal(text))
        audit["articles_with_inflected_marker"] += int(bool(direct))
        rows.append(
            dict(
                claim=claim,
                bundles=bundles,
                inflected_sentences=list(dict.fromkeys(direct)),
            )
        )
    return {"rows": rows, "lexical_audit": dict(audit)}


def evaluate(data, score):
    new_gaps = partial(support_gaps, version=V7_1_R10)
    old_gaps = partial(support_gaps, version=V7_1_R9)
    transitions = {}
    direct = Counter()
    for row in data["rows"]:
        claim = row["claim"]
        for arm, quotes in row["bundles"].items():
            old, new = (
                classify(claim, quotes, score, checked_role, gap_check=check)
                for check in (old_gaps, new_gaps)
            )
            if "not_run" in (old["prediction"], new["prediction"]):
                raise ValueError("incomplete_replay")
            transitions.setdefault(arm, Counter())[
                old["prediction"] + "->" + new["prediction"]
            ] += 1
        for text in row["inflected_sentences"]:
            for name, check in (("old", old_gaps), ("new", new_gaps)):
                direct[name + "_literal_marker"] += int(
                    bool(re.search(STANCE["proposal"], text))
                    if name == "old"
                    else has_proposal(text)
                )
                direct[name + "_proposal_gap_with_original_title"] += int(
                    "proposal" in check(claim, text)
                )
                observation = classify(
                    claim, [text], score, checked_role, gap_check=check
                )
                direct[
                    name
                    + "_first_support_stop_"
                    + str(
                        observation.get("reasons", {}).get(
                            "support", observation.get("reason")
                        )
                    )
                ] += 1
    return dict(
        articles=len(data["rows"]),
        lexical_audit=data["lexical_audit"],
        original_to_corrected=transitions,
        direct_inflected_sentence_checks=direct,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest="command", required=True)
    prep = subs.add_parser("prepare")
    prep.add_argument("--outputs", type=Path, required=True)
    prep.add_argument("--private-out", type=Path, required=True)
    run = subs.add_parser("run")
    for name in ("input", "nli", "citation", "out"):
        run.add_argument("--" + name, type=Path, required=True)
    run.add_argument("--input-sha256", required=True)
    a = p.parse_args()
    if a.command == "prepare":
        payload = prepare(a.outputs)
        with open(
            a.private_out,
            "x",
            encoding="utf-8",
            opener=lambda p, f: os.open(p, f, 0o600),
        ) as f:
            f.write(canonical(payload))
    else:
        import torch
        from tools.article_study.claim_ablation import load_score

        if hash_file(
            a.input
        ) != a.input_sha256 or "RTX 4070" not in torch.cuda.get_device_name(0):
            raise ValueError("unexpected_input_or_device")
        result = evaluate(
            json.loads(a.input.read_bytes()), load_score(a.nli, a.citation)
        )
        result["gpu"] = torch.cuda.get_device_name(0)
        with a.out.open("x", encoding="utf-8") as f:
            f.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
