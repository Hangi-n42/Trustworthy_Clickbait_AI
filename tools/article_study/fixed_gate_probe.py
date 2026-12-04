"""Diagnose the fixed two-sentence #57 regression. Print aggregate counts only."""

import argparse
from collections import Counter
from itertools import product
from zipfile import ZipFile

from clue.citation import (
    HEAD,
    ROLES,
    V7_1_R9,
    fixed_record,
    inspect_record,
    parts_of,
    support_gaps,
    _preview_with_roles,
)
from clue.citation_roles import checked_role, role_gap
from clue.citation_witness import joint_witnesses, rate_witness
from clue.core import (
    canonical,
    digest,
    rows,
    sentences,
    strict_json,
    validate_candidate,
)
from clue.models import hash_file
from tools.article_study.replay_citation_stages import ARCHIVE

EARLY = {"unsupported_title_part": 0, "unjustified_quote": 1}
LATE = {"counter_period_unconfirmed", "support_attribution_unconfirmed"}
KIND = {"S": "support", "C": "counter"}
TAGS = ("SS", "SC", "CS", "CC")


def recover_links(reasons, gaps):
    # Each saved stop constrains the sum of two binary front-gate decisions.
    # A nonempty deterministic support gap vetoes the edge for any NLI scores.
    if set(reasons) != set(TAGS) or set(reasons.values()) - (EARLY.keys() | LATE):
        raise ValueError("unknown_hypothesis_or_stop")
    solutions = []
    for bits in product((False, True), repeat=4):
        edges = dict(zip(product(range(2), "SC"), bits, strict=True))
        if any(gaps[i] and edges[i, "S"] for i in range(2)):
            continue
        if all(
            sum(edges[i, r] for i, r in enumerate(tag)) == EARLY.get(reason, 2)
            for tag, reason in reasons.items()
        ):
            solutions.append(edges)
    if len(solutions) != 1:
        raise ValueError("front_gate_not_uniquely_identified")
    return solutions[0]


def favorable_votes(role):
    return {
        model: {
            label: float(label == ROLES[role])
            for label in ("entailment", "contradiction", "neutral")
        }
        for model in ("ko", "cross", "baseline")
    }


def score_intervention(article, candidate):
    # Replace model votes, keep the actual front-gate implementation and text.
    # Assign by slot, even when the same text occurs at two different offsets.
    record = fixed_record(article, candidate, lambda *_: favorable_votes("support"), version=V7_1_R9)
    record["matrix"][0] = [
        favorable_votes(q["kind"]) for q in validate_candidate(article, candidate)
    ]
    first_stop = inspect_record(article, candidate, record)["reason"]
    if first_stop:
        return first_stop, None
    try:
        _preview_with_roles(
            article,
            dict(
                candidate=candidate,
                citation_record=record,
                fingerprint=V7_1_R9 + ":docp1-v1:fixed-gate-probe",
            ),
            checked_role,
        )
    except ValueError as exc:
        reason = str(exc)
        if not reason.startswith(
            (
                "counter_",
                "support_",
                "explicit_counter_",
                "same_assertion_",
                "forecast_or_",
            )
        ):
            raise
        return None, reason
    return None, "pass"


def old_role_scenarios(claim, quotes, edges, reasons):
    # Enumerate the old verifier's only score-dependent veto after coverage.
    # A later saved stop also constrains all roles checked before that stop.
    keys = [key for key, passed in edges.items() if passed]
    options = []
    for i, role in keys:
        text = quotes[i]["text"]
        gap = role_gap(claim, text, KIND[role])
        if gap is None and role == "S" and not rate_witness(claim, text):
            options.append((None, "independent_support_unconfirmed"))
        else:
            options.append((gap,))
    scenarios = []
    for values in product(*options):
        outcomes = dict(zip(keys, values, strict=True))
        for tag, reason in reasons.items():
            if reason in EARLY:
                continue
            order = [(i, r) for r in "SC" for i in range(2) if tag[i] == r]
            first_stop = next((outcomes[k] for k in order if outcomes[k]), None)
            if first_stop != reason:
                break
        else:
            scenarios.append(outcomes)
    if not scenarios:
        raise ValueError("inconsistent_old_role_stops")
    return scenarios


def gap_family(gap):
    # Raw gap strings can include verbatim quantities and names.
    for prefix in (
        "measure",
        "measure_owner",
        "metric",
        "approximate",
        "area",
        "quantity_binding",
    ):
        if gap.startswith(prefix + ":"):
            return prefix
    if gap in (
        "uncertainty",
        "proposal",
        "denial",
        "rate_binding",
        "conditional_scope",
        "interval_measures_extreme",
        "quantified_group_unconfirmed",
        "transition_at_age_unconfirmed",
        "market_close",
        "duration_unit_unconfirmed",
        "causal_attribution_unconfirmed",
    ):
        return gap
    if gap[:1].isdigit():
        return "literal_number"
    return "other_or_literal_anchor"


def probe(inputs, archive_path):
    if hash_file(archive_path) != ARCHIVE:
        raise ValueError("not_the_frozen_regression")
    with ZipFile(archive_path) as z:
        expected = strict_json(z.read("versions.json"))["input_hashes"][
            "fixed-quotes.jsonl"
        ]
        if (
            hash_file(inputs) != expected
            or strict_json(z.read("fixed-runtime.json"))["citation_version"] != V7_1_R9
        ):
            raise ValueError("fixed_input_or_version_mismatch")
        results = [strict_json(line) for line in z.read("fixed-30.jsonl").splitlines()]

    edges_total, families, bundles = Counter(), Counter(), Counter()
    causes = {reason: Counter() for reason in EARLY}
    intervention = {reason: Counter() for reason in EARLY}
    deletion = Counter()
    downstream = Counter()
    for item, saved in zip(rows(inputs), results, strict=True):
        if digest(item) != saved["input_hash"]:
            raise ValueError("fixed_pair_mismatch")
        claim = item["claim"]["text"]
        article = dict(
            case_id=item["id"],
            version=item["article_version"],
            title=claim,
            body=item["body"],
            local_inference=True,
            quotation=False,
        )
        pool = sentences(article["body"])
        ids = [q["id"] for q in item["fixed_citations"]]
        quotes = [dict(pool[n - 1], kind="support") for n in ids]
        if (
            len(ids) != 2
            or len(set(ids)) != 2
            or len(parts_of(claim)) != 1
            or HEAD.fullmatch(claim.strip())
            or joint_witnesses(claim, quotes)
        ):
            raise ValueError("requires_separable_two_sentence_gate")
        gaps = [support_gaps(claim, q["text"], version=V7_1_R9) for q in quotes]
        for gap_list in gaps:
            families.update({gap_family(g) for g in gap_list})
        hypotheses = saved["hypotheses"]
        reasons = {
            t: h["outcomes"]["old"]["failure_reason"] for t, h in hypotheses.items()
        }
        links = recover_links(reasons, gaps)
        scenarios = old_role_scenarios(claim, quotes, links, reasons)
        bundles[sum(links.values())] += 1
        for (i, r), passed in links.items():
            cause = (
                "linked"
                if passed
                else ("support_gap" if r == "S" and gaps[i] else "score_gate")
            )
            edges_total[KIND[r] + "_" + cause] += 1
        for tag, reason in reasons.items():
            h = hypotheses[tag]
            candidate = dict(
                claim=claim,
                reason="context",
                support=h["support"],
                counter=h["counter"],
            )
            if (
                any(
                    candidate[KIND[r]] != [n for n, k in zip(ids, tag) if k == r]
                    for r in "SC"
                )
                or h["outcomes"]["new"]["failure_reason"] != reason
            ):
                raise ValueError("unexpected_role_assignment_or_stop")
            if reason not in EARLY:
                continue
            slots = list(enumerate(tag))
            gap_count = sum(bool(r == "S" and gaps[i]) for i, r in slots)
            rejected = 2 - EARLY[reason]
            category = (
                "score_only"
                if not gap_count
                else "all_rejected_have_gaps"
                if gap_count == rejected
                else "mixed"
            )
            causes[reason][category] += 1
            after, later = score_intervention(article, candidate)
            intervention[reason][after or "reaches_role_check"] += 1
            if later:
                downstream[later] += 1
            # Delete each sentence in turn. For this verified separable gate the
            # kept sentence has exactly its original claim, role and front verdict.
            for key in slots:
                if not links[key]:
                    deletion["still_before_role"] += 1
                    continue
                deletion["reaches_role_check"] += 1
                possible = {s[key] for s in scenarios}
                if possible == {None}:
                    deletion["old_pass_identified"] += 1
                elif None in possible:
                    deletion["old_pass_unresolved"] += 1
                else:
                    deletion["old_hold_identified"] += 1
                    if len(possible) == 1:
                        deletion[next(iter(possible))] += 1
    return dict(
        bundles_by_linked_roles=bundles,
        sentence_roles=edges_total,
        overlapping_gap_families=families,
        early_causes=causes,
        favorable_score_intervention=intervention,
        favorable_old_role=downstream,
        delete_one=deletion,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixed-inputs", required=True)
    parser.add_argument("--result-zip", required=True)
    args = parser.parse_args()
    print(canonical(probe(args.fixed_inputs, args.result_zip)))
