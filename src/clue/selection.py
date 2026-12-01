"""Conservative, bounded support recovery after a failed extractive selection."""

from functools import lru_cache
import re

from .citation import (
    HEAD,
    fixed_record,
    inspect_record,
    support_gaps,
    parts_of,
    checked_scores,
    supported,
)
from .core import REASONS, sentences

MAX_PROPOSALS = 4
MAX_ORIGINAL_RECHECK = 8
RECOVERY_SCORE = 0.95


def overlap(a, b):
    def grams(text):
        s = "".join(re.findall(r"[가-힣A-Za-z0-9]+", text.casefold()))
        return {s[i : i + 2] for i in range(len(s) - 1)}

    left, right = grams(a), grams(b)
    return len(left & right) / max(len(left), 1)


def choose_evidence(article, candidate, score):
    score = lru_cache(maxsize=48)(score)
    log = {
        "original": candidate,
        "original_reason": None,
        "attempts": [],
        "status": "held",
    }
    record = None
    try:
        record = fixed_record(article, candidate, score)
        log["original_check"] = inspect_record(article, candidate, record)
        reason = log["original_check"]["reason"]
        if reason is None:
            log["status"] = "original"
            return candidate, record, log
    except ValueError as exc:
        reason = str(exc)
    log["original_reason"] = reason
    # A counter claim, bad ID or unparseable response cannot be erased by a new support search.
    if (
        not article["local_inference"]
        or not isinstance(candidate, dict)
        or set(candidate) != {"claim", "reason", "support", "counter"}
        or candidate["claim"] != article["title"]
        or candidate["reason"] not in tuple(REASONS)
        or candidate["counter"] != []
        or not isinstance(candidate["support"], list)
        or reason
        not in {
            "no_evidence",
            "invalid_sentence_list",
            "unsupported_title_part",
            "unjustified_quote",
            "needs_two_support_sentences",
        }
    ):
        return candidate, record, log
    pool = sentences(article["body"])
    ids = candidate["support"]
    if any(type(i) is not int or not 1 <= i <= len(pool) for i in ids) or len(
        ids
    ) != len(set(ids)):
        return candidate, record, log
    if HEAD.fullmatch(article["title"].strip()):
        # A different quarter or issuer in a neighbouring paragraph must not rescue a failed binding.
        return candidate, record, log
    if len(ids) > MAX_ORIGINAL_RECHECK:
        log["stop"] = "original_review_budget"
        return candidate, record, log
    selected = set()
    for part in parts_of(article["title"]):
        claim = part["claim"]
        ranked = sorted(
            ((overlap(claim, q["text"]), q) for q in pool),
            key=lambda item: (-item[0], item[1]["id"]),
        )
        choices = []
        shortlist = [(sim, q) for sim, q in ranked[:MAX_PROPOSALS] if sim >= 0.28]
        checked = {q["id"] for _, q in shortlist}
        shortlist.extend(
            (overlap(claim, pool[i - 1]["text"]), pool[i - 1])
            for i in ids
            if i not in checked
        )
        for similarity, q in shortlist:
            try:
                relation = checked_scores(score, q["text"], claim)
            except ValueError as exc:
                log["stop"] = str(exc)
                return candidate, record, log
            log["attempts"].append(
                {"id": q["id"], "part_start": part["start"], "scores": relation}
            )
            if max(v["contradiction"] for v in relation.values()) >= RECOVERY_SCORE:
                log["conflicting_id"] = q["id"]
                return candidate, record, log
            if (
                similarity >= 0.45
                and supported(relation, "entailment", recovery=True)
                and not support_gaps(claim, q["text"])
            ):
                choices.append((relation["ko"]["entailment"], similarity, -q["id"]))
        if not choices:
            return candidate, record, log
        selected.add(-max(choices)[2])
    if not selected or len(selected) > 2:
        return candidate, record, log
    proposed = dict(candidate, support=sorted(selected))
    try:
        upgraded = fixed_record(article, proposed, score, recovery=True)
        verification = inspect_record(article, proposed, upgraded)
    except ValueError as exc:
        log["stop"] = str(exc)
        return candidate, record, log
    if verification["reason"] is not None:
        return candidate, record, log
    log["status"] = "recovered"
    return proposed, upgraded, log
