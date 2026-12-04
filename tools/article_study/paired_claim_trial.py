"""Isolate nomination routing and role verification on a frozen first response.

Run on the inference server. Only the aggregate grader output may leave it.
"""

import argparse
from functools import lru_cache, partial
from hashlib import sha256
from os import link
from pathlib import Path
from tempfile import NamedTemporaryFile

from clue.citation import (
    V7_1_R9,
    V7_1_R10,
    checked_scores,
    model_claim,
    parts_of,
    support_gaps,
    supported,
)
from clue.citation_roles import checked_role
from clue.claim_audit import contrast_checker
from clue.core import canonical, digest, rows, sentences, validate_article
from clue.models import hash_file, linked_candidate, parse_model_json
from clue.selection import MAX_NOMINATIONS
from tools.article_study.claim_ablation import load_score


def bundle_key(article_hash, part, ids):
    return digest([article_hash, part["start"], part["end"], sorted(ids)])


def classify(claim, quotes, score, check, *, gap_check=partial(support_gaps, version=V7_1_R9)):
    """Check both directions on exactly the same source-ordered evidence."""
    if claim.endswith(("?", "？")):
        return {"prediction": "not_run", "reason": "question"}
    premise = " ".join(quotes)
    try:
        relation = checked_scores(score, premise, model_claim(claim))
        reasons = {}
        for role, label in (("support", "entailment"), ("counter", "contradiction")):
            if not supported(relation, label):
                reason = "meaning_unconfirmed"
            elif role == "support" and gap_check(claim, premise):
                reason = "claim_conditions_unconfirmed"
            else:
                reason = check(claim, premise, role, relation)
            reasons[role] = reason
    except (ValueError, RuntimeError) as exc:
        reason = str(exc)
        if reason not in {
            "nli_full_pair_exceeds_budget",
            "citation_pair_too_long",
            "invalid_nli_scores",
            "invalid_citation_scores",
        }:
            reason = "verification_failed"
        return {"prediction": "not_run", "reason": reason}
    passed = [role for role, reason in reasons.items() if reason is None]
    if len(passed) == 2:
        prediction = "conflict"
    else:
        prediction = passed[0] if passed else "insufficient"
    return {"prediction": prediction, "reasons": reasons}


# Frozen count-unit experiments used the opt-in r10 support check.
classify_r10 = partial(classify, gap_check=partial(support_gaps, version=V7_1_R10))


def run_article(item, original, score, designated=()):
    article = validate_article(item["article"])
    article_hash = digest(article)
    if not article["local_inference"] or article_hash != item["source_article_hash"]:
        raise ValueError("article_or_input_mismatch")
    parts = parts_of(article["title"])
    pool = sentences(article["body"])
    checks = {"old": checked_role, "new": contrast_checker(score, version=V7_1_R9)}

    @lru_cache(maxsize=None)
    def inspect(index, ids):
        if (
            not ids
            or any(type(n) is not int or not 1 <= n <= len(pool) for n in ids)
            or len(ids) != len(set(ids))
        ):
            raise ValueError("invalid_bundle")
        part = parts[index]
        quotes = [pool[n - 1]["text"] for n in ids]
        return dict(
            target=bundle_key(article_hash, part, ids),
            start=part["start"],
            end=part["end"],
            sentences=list(ids),
            **{
                v: classify(part["claim"], quotes, score, check)
                for v, check in checks.items()
            },
        )

    spans = {(p["start"], p["end"]): i for i, p in enumerate(parts)}
    direct = []
    for row in designated:
        span = (row["start"], row["end"])
        if row["article_hash"] != article_hash or span not in spans:
            raise ValueError("designated_claim_mismatch")
        direct.append(inspect(spans[span], tuple(sorted(row["sentences"]))))
    result = dict(
        article_hash=article_hash,
        fixed_only=original is None,
        title_has_digit=any(c.isdigit() for c in article["title"]),
        claims=len(parts),
        fixed=direct,
        comparisons=[],
    )
    if original is None:
        if not direct:
            raise ValueError("missing_designated_bundle")
        return dict(result, before_verifier=False)
    if (
        original["id"] != item["id"]
        or original["article_hash"] != article_hash
        or original["input_hash"] != digest(item)
    ):
        raise ValueError("article_or_input_mismatch")
    raw = original["trace"].get("raw")
    raw_hash = sha256(raw.encode()).hexdigest() if raw is not None else None
    if raw_hash != original["first_response_sha256"]:
        raise ValueError("first_response_mismatch")
    result["first_response_sha256"] = raw_hash
    try:
        if raw is None:
            raise ValueError("no_first_response")
        nomination = parse_model_json(raw)
        flat = linked_candidate(
            article, parts, nomination, nomination_limit=MAX_NOMINATIONS
        )
    except ValueError:
        if original.get("nominations") is not None:
            raise ValueError("unexpected_saved_nomination")
        return dict(result, before_verifier=True)
    if nomination != original["nominations"]:
        raise ValueError("unexpected_saved_nomination")
    for i, row in enumerate(nomination["links"]):
        part = parts[i]
        for role in ("support", "counter"):
            entry = dict(start=part["start"], end=part["end"], role=role)
            for name, source in (("flat", flat), ("linked", row)):
                ids = tuple(sorted(source[role]))
                entry[name] = inspect(i, ids) if ids else None
            result["comparisons"].append(entry)
    return dict(result, before_verifier=False)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "out", "nli-dir", "citation-dir"):
        p.add_argument("--" + name, required=True)
    p.add_argument(
        "--originals",
        help="Frozen first A.X responses. Omit for designated controls only.",
    )
    p.add_argument(
        "--designated", help="Label-free rows with article hash, span and sentence IDs."
    )
    args = p.parse_args()
    score = load_score(args.nli_dir, args.citation_dir)
    root = Path(__file__).resolve().parents[2]
    # Include transitive role/normalization code and pinned model inventories.
    code = sorted((root / "src/clue").glob("*.py")) + sorted(
        (root / "src/clue").glob("*.json")
    )
    code.extend(
        [Path(__file__).resolve(), Path(__file__).with_name("claim_ablation.py")]
    )
    run_hash = digest(
        {
            "code": {str(path.relative_to(root)): hash_file(path) for path in code},
            "inputs": hash_file(args.inputs),
            "originals": hash_file(args.originals) if args.originals else None,
            "designated": hash_file(args.designated) if args.designated else None,
        }
    )
    fixed = {}
    if args.designated:
        for row in rows(args.designated):
            fixed.setdefault(row["article_hash"], []).append(row)
    seen = set()
    originals = rows(args.originals) if args.originals else None
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=Path(args.out).parent
    ) as out:
        for item in rows(args.inputs):
            original = next(originals, None) if originals is not None else None
            if (originals is not None and original is None) or item[
                "source_article_hash"
            ] in seen:
                raise ValueError("duplicate_or_unpaired_trial")
            key = item["source_article_hash"]
            seen.add(key)
            result = run_article(item, original, score, fixed.pop(key, []))
            result["run_hash"] = run_hash
            out.write(canonical(result) + "\n")
        if fixed:
            raise ValueError("unmatched_designated_articles")
        if originals is not None and next(originals, None) is not None:
            raise ValueError("unpaired_original")
        out.flush()
        link(out.name, args.out)
