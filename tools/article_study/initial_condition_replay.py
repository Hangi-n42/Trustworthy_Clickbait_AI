"""Replay first selections on the eight reviewed articles and print aggregates only."""

import argparse
from collections import Counter
from hashlib import sha256
from itertools import islice
import json
from pathlib import Path
import re

from clue.core import digest, sentences
from clue.initial_conditions import (
    MAX_CONDITIONS,
    closest_unused,
    condition_screen,
    initial_claim_evidence,
)


def verified_file(path):
    pins = dict(
        line.split(maxsplit=1)[::-1]
        for line in path.with_name("SHA256SUMS").read_text().splitlines()
    )
    data = path.read_bytes()
    if sha256(data).hexdigest() != pins[path.name]:
        raise ValueError("archive_content_changed")
    return data


def common_mentions(review, count):
    mentions = []
    for vote in review["votes"].values():
        numbers = set()
        for m in re.finditer(
            r"(?:원문(?:\s*문장)?|문장)\s*(\d+(?:\s*[,·~]\s*\d+)*)", vote["note"]
        ):
            for chunk in re.split(r"[,·]", m[1]):
                bounds = [int(x) for x in chunk.split("~")]
                if 1 <= bounds[0] <= bounds[-1] <= count:
                    numbers.update(range(bounds[0], bounds[-1] + 1))
        mentions.append(numbers)
    if len(mentions) != 2:
        raise ValueError("unexpected_review_count")
    return mentions[0] & mentions[1]


def frozen_selections(root, *, screens=None):
    blind = root / "issue57-four-way-initial-ax-v1/blind-input/input.private.jsonl"
    first = (
        root / "issue57-four-way-initial-ax-v1/local-preliminary/responses.private.json"
    )
    articles = [json.loads(s) for s in verified_file(blind).splitlines()]
    originals = json.loads(verified_file(first))
    by_version = {(r["case_id"], r["article_version"]): r for r in originals}
    trials = {}
    for article in articles:
        key = article["case_id"], article["version"]
        if (
            key in trials
            or not article["local_inference"]
            or key[1] != digest([article["title"], article["body"]])
        ):
            raise ValueError("unexpected_source")
        original = by_version[key]
        old = original["candidate"]
        pool = sentences(article["body"])
        if old["claim"] != article["title"] or len(pool) != original["sentence_count"]:
            raise ValueError("unexpected_original")
        baseline = set(old["support"] + old["counter"])
        if screens is not None:
            if not baseline:
                screens[key] = {q["id"]: "no_seed" for q in pool}
            else:
                screens[key] = {
                    n: reason
                    for n, reason, _, _ in condition_screen(
                        article, old["claim"], baseline, pool
                    )
                }
        choices = {"original": set()}
        strategies = ["ranked", "neighbors", "mixed"]
        if screens is not None:
            strategies.append("screened-neighbors")
        for arm in strategies:
            (row,) = initial_claim_evidence(article, old, {}, strategy=arm)
            choices[arm] = set(row["conditions"])
        if len({len(v) for arm, v in choices.items() if arm != "original"}) != 1:
            raise ValueError("unequal_selection_budget")
        trials[key] = baseline, choices, pool, article["title"]
    if (
        len(trials) != len(by_version)
        or len(trials) != len(originals)
        or len(trials) != 8
    ):
        raise ValueError("unexpected_cohort")
    return trials


def frozen_reviews(root, trials):
    report = (
        root / "issue57-four-way-human-review-report-v1/review-comparison.private.json"
    )
    reviewed = {}
    for row in json.loads(verified_file(report))["citation_reviews"]:
        key = row["case_id"], row["article_version"]
        for stage in (
            ("initial", "final") if row["stage"] == "both" else (row["stage"],)
        ):
            if (key, stage) in reviewed:
                raise ValueError("duplicate_review")
            reviewed[key, stage] = row
    if set(reviewed) != {
        (key, stage) for key in trials for stage in ("initial", "final")
    }:
        raise ValueError("unexpected_review_coverage")
    return reviewed


def replay(root):
    screens = {}
    trials = frozen_selections(root, screens=screens)
    reviewed = frozen_reviews(root, trials)
    changes = {
        group: Counter() for group in ("agreed_missing", "agreed_clear", "split")
    }
    scores = {
        arm: Counter()
        for arm in ("original", "ranked", "neighbors", "mixed", "screened-neighbors")
    }
    budget_control = {"agreed_missing": Counter(), "other": Counter()}
    position_gates = Counter()
    for key, (old, choices, pool, _) in trials.items():
        count = len(pool)
        start, end = (reviewed[key, stage] for stage in ("initial", "final"))
        if set(start["citation_ids"]) != old:
            raise ValueError("different_reviewed_nomination")
        flags = sorted(v["scope"] for v in start["votes"].values())
        if len(flags) != 2 or set(flags) - {"있음", "없음"}:
            raise ValueError("unexpected_scope_flags")
        group = (
            "agreed_missing"
            if flags == ["있음"] * 2
            else "agreed_clear"
            if flags == ["없음"] * 2
            else "split"
        )
        extra = choices["mixed"]
        changes[group].update(
            articles=1, changed_articles=int(bool(extra)), extra_sentences=len(extra)
        )
        unlimited_by_ranker = (
            set(islice(closest_unused(pool, old), MAX_CONDITIONS)) if old else set()
        )
        nearest = choices["neighbors"]
        if not nearest <= unlimited_by_ranker:
            raise ValueError("existing_neighbor_selection_not_nested")
        control = budget_control[
            "agreed_missing" if group == "agreed_missing" else "other"
        ]
        control.update(articles=1, before=len(nearest), after=len(unlimited_by_ranker))
        if group != "agreed_missing":
            continue
        target = (
            (common_mentions(start, count) & common_mentions(end, count))
            - old
            - set(end["citation_ids"])
        )
        if not target:
            raise ValueError("no_shared_position_for_known_omission")
        for n in target:
            gate = screens[key][n]
            if gate == "candidate":
                gate = (
                    "selected" if n in choices["ranked"] else "candidate_not_selected"
                )
            position_gates[gate] += 1
        control.update(
            positions=len(target),
            before_hits=len(target & nearest),
            after_hits=len(target & unlimited_by_ranker),
        )
        for arm, additions in choices.items():
            hits = len(target & (old | additions))
            scores[arm].update(
                positions=len(target),
                hits=hits,
                all_positions=hits == len(target),
                some_positions=bool(hits),
                none=not hits,
            )
    return {
        "first_selection_changes": changes,
        "known_omission_position_recall": scores,
        "always_allow_two_neighbors": budget_control,
        "ranked_position_gates": position_gates,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outputs", type=Path, required=True)
    print(json.dumps(replay(parser.parse_args().outputs), indent=2))
