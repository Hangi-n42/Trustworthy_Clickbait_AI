"""Score exact claim/bundle predictions inside the reference custodian's environment."""

import argparse
from collections import Counter
import re

from clue.citation import parts_of
from clue.core import canonical, digest, read_json, rows, sentences
from tools.article_study.paired_claim_trial import bundle_key

ROLES = ("support", "counter", "insufficient")


def validate_trial(item, trial, article_hash):
    spans = {(p["start"], p["end"]) for p in parts_of(item["article"]["title"])}
    expected = {(a, b, role) for a, b in spans for role in ROLES[:2]}
    slots = {(e["start"], e["end"], e["role"]): e for e in trial["comparisons"]}
    if (
        trial["claims"] != len(spans)
        or len(slots) != len(trial["comparisons"])
        or set(slots)
        != (set() if trial["before_verifier"] or trial["fixed_only"] else expected)
    ):
        raise ValueError("incomplete_claim_slots")
    pool_size = len(sentences(item["article"]["body"]))
    bundles = list(trial["fixed"])
    for (start, end, _), entry in slots.items():
        for selector in ("flat", "linked"):
            bundle = entry[selector]
            if bundle is not None:
                if (bundle["start"], bundle["end"]) != (start, end):
                    raise ValueError("claim_span_mismatch")
                bundles.append(bundle)
    for bundle in bundles:
        ids = bundle["sentences"]
        if (
            (bundle["start"], bundle["end"]) not in spans
            or not ids
            or any(type(n) is not int or not 1 <= n <= pool_size for n in ids)
            or ids != sorted(set(ids))
            or bundle["target"] != bundle_key(article_hash, bundle, ids)
            or any(
                bundle[v]["prediction"] not in (*ROLES, "not_run", "conflict")
                for v in ("old", "new")
            )
        ):
            raise ValueError("invalid_bound_prediction")
    return spans, slots, pool_size


def count_requirements(requirements, trial, spans, slots, pool_size, recall):
    for req in requirements:
        if trial["fixed_only"]:
            raise ValueError("retrieval_requires_selection_trial")
        span = (req["start"], req["end"])
        role, kind = req["role"], req["kind"]
        alternatives = req["alternatives"]
        if (
            span not in spans
            or role not in ROLES[:2]
            or kind not in ("support", "counter", "condition")
            or not alternatives
            or any(
                not ids
                or len(ids) != len(set(ids))
                or any(type(n) is not int or not 1 <= n <= pool_size for n in ids)
                for ids in alternatives
            )
        ):
            raise ValueError("invalid_evidence_requirement")
        slot = slots.get((*span, role), {})
        for selector, tally in recall.items():
            tally[kind + "_required"] += 1
            bundle = slot.get(selector)
            if trial["before_verifier"]:
                tally[kind + "_before_verifier"] += 1
            elif bundle and any(
                set(ids).issubset(bundle["sentences"]) for ids in alternatives
            ):
                tally[kind + "_retrieved"] += 1
            else:
                tally[kind + "_missed"] += 1


def count_designated(trial, reference, fixed):
    direct_keys = set()
    for direct in trial["fixed"]:
        key = direct["target"]
        if key in direct_keys:
            raise ValueError("duplicate_designated_bundle")
        direct_keys.add(key)
        for version, tally in fixed.items():
            tally["bundles"] += 1
            prediction = direct[version]["prediction"]
            tally["predicted_" + prediction] += 1
            gold = reference.get(key)
            if gold is None:
                tally["unreferenced"] += 1
            else:
                tally["referenced"] += 1
                tally[f"{gold}_as_{prediction}"] += 1


def count_routing(trial, reference, routing):
    # Each slot is one claim and proposed role. Several slots can share an article.
    for entry in trial["comparisons"]:
        role = entry["role"]
        baseline = entry["flat"]
        for selector in ("flat", "linked"):
            current = entry[selector]
            for version in ("old", "new"):
                tally = routing[f"{selector}_{version}"]
                tally["slots"] += 1
                if current is None:
                    tally["no_nomination"] += 1
                else:
                    tally["nominated"] += 1
                    tally["predicted_" + current[version]["prediction"]] += 1
                    gold = reference.get(current["target"])
                    if gold is None:
                        tally["unreferenced"] += 1
                    else:
                        tally["referenced"] += 1
                        tally["nomination_role_matches"] += gold == role
                        if current[version]["prediction"] == role:
                            tally[f"{gold}_passed_as_{role}"] += 1
                old_pass = (
                    baseline is not None and baseline["old"]["prediction"] == role
                )
                new_pass = (
                    current is not None and current[version]["prediction"] == role
                )
                if old_pass != new_pass:
                    transition = "gained" if new_pass else "lost"
                    tally[transition] += 1
                    passed = current if new_pass else baseline
                    target_gold = reference.get(passed["target"])
                    if target_gold is None:
                        tally[transition + "_unscored"] += 1
                    else:
                        tally[
                            transition
                            + ("_valid" if target_gold == role else "_invalid")
                        ] += 1


def summarize(inputs, trials, reference, requirements=(), *, slice_by=None):
    if not isinstance(reference, dict) or any(
        re.fullmatch(r"[0-9a-f]{64}", key) is None or value not in ROLES
        for key, value in reference.items()
    ):
        raise ValueError("invalid_reference_relation")
    counts = Counter()
    fixed = {v: Counter() for v in ("old", "new")}
    routing = {f"{s}_{v}": Counter() for s in ("flat", "linked") for v in fixed}
    recall = {"flat": Counter(), "linked": Counter()}
    by_article = {}
    for req in requirements:
        by_article.setdefault(req["article_hash"], []).append(req)
    seen = set()
    run_hash = None
    for item, trial in zip(inputs, trials, strict=True):
        article_hash = digest(item["article"])
        if article_hash in seen or article_hash != trial["article_hash"]:
            raise ValueError("duplicate_or_unpaired_article")
        seen.add(article_hash)
        if len(seen) == 1:
            run_hash = trial.get("run_hash")
        elif run_hash != trial.get("run_hash"):
            raise ValueError("mixed_run_fingerprints")
        spans, slots, pool_size = validate_trial(item, trial, article_hash)
        required = by_article.pop(article_hash, [])
        strata = {
            "digits" if trial["title_has_digit"] else "no_digits",
            "single" if len(spans) == 1 else "compound",
        }
        if slice_by and slice_by not in strata:
            continue
        count_requirements(required, trial, spans, slots, pool_size, recall)
        counts["articles"] += 1
        counts["fixed_only_articles"] += trial["fixed_only"]
        counts["claims"] += trial["claims"]
        counts["articles_without_title_digits"] += not trial["title_has_digit"]
        counts["before_verifier_articles"] += trial["before_verifier"]
        counts["before_verifier_claims"] += (
            trial["claims"] if trial["before_verifier"] else 0
        )
        count_designated(trial, reference, fixed)
        count_routing(trial, reference, routing)
    if by_article:
        raise ValueError("unmatched_evidence_requirements")
    return dict(denominators=counts, fixed=fixed, routing=routing, retrieval=recall)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for opt in ("inputs", "trials"):
        p.add_argument("--" + opt, required=True)
    p.add_argument(
        "--reference", help="Optional exact bundle key to three-way human relation."
    )
    p.add_argument(
        "--requirements",
        help="Optional pre-existing evidence requirements and alternatives.",
    )
    p.add_argument("--slice", choices=("digits", "no_digits", "single", "compound"))
    args = p.parse_args()
    print(
        canonical(
            summarize(
                rows(args.inputs),
                rows(args.trials),
                read_json(args.reference) if args.reference else {},
                rows(args.requirements) if args.requirements else [],
                slice_by=args.slice,
            )
        )
    )
