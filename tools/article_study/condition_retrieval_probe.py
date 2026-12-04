"""Compare retrieval pools and ordering before stage ⑤ on a fixed first nomination."""

from collections import Counter, defaultdict
from statistics import fmean

from clue.citation import checked_scores, model_claim
from clue.citation_roles import checked_role
from clue.initial_conditions import MAX_CONDITIONS
from tools.article_study.paired_claim_trial import classify_r10 as classify


def evidence(sentences, numbers):
    return [sentences[n - 1] for n in sorted(numbers)]


def top_distinct(order, sentences, seed, budget):
    seen = set(evidence(sentences, seed))
    result = set()
    for n in order:
        if len(result) == budget:
            break
        text = sentences[n - 1]
        if text not in seen:
            seen.add(text)
            result.add(n)
    return result


def retrieval_choices(claim, sentences, seed, screened, budget, score):
    """The selector receives neither reference positions nor evidence labels."""
    near = (
        sorted(
            range(1, len(sentences) + 1),
            key=lambda n: (min(abs(n - s) for s in seed), n),
        )
        if seed
        else []
    )
    seed_text = set(evidence(sentences, seed))
    near = [n for n in near if sentences[n - 1] not in seed_text]
    diagnostics = Counter()
    impact = {}
    if budget:
        hypothesis = model_claim(claim)
        original = checked_scores(
            score, " ".join(evidence(sentences, seed)), hypothesis
        )
        for n in near:
            premise = " ".join(evidence(sentences, seed | {n}))
            try:
                added = checked_scores(score, premise, hypothesis)
            except ValueError as exc:
                if str(exc) not in (
                    "citation_pair_too_long",
                    "nli_full_pair_exceeds_budget",
                ):
                    raise
                diagnostics["over_length"] += 1
                continue
            # Total variation distance counts movement toward any of the three roles.
            impact[n] = fmean(
                sum(abs(p - added[model][label]) for label, p in prior.items()) / 2
                for model, prior in original.items()
            )
        diagnostics["scored_positions"] += len(impact)
    sensitivity = sorted(impact, key=lambda n: -impact[n])  # distance breaks exact ties
    results = {}
    for pool, allowed in (("screened", screened), ("full", set(near))):
        for ordering, order in (("near", near), ("change", sensitivity)):
            results[pool + "_" + ordering] = top_distinct(
                (n for n in order if n in allowed), sentences, seed, budget
            )
    return results, diagnostics


def evaluate_retrieval(items, score):
    arms = defaultdict(Counter)
    comparison = defaultdict(Counter)
    counts = Counter()
    for item in items:
        claim, sentences = item["claim"], item["sentences"]
        seed, screened = set(item["seed"]), set(item["screened"])
        budget = len(item["ranked"])
        choices, diagnostics = retrieval_choices(
            claim, sentences, seed, screened, budget, score
        )
        counts.update(diagnostics)
        if choices["full_near"] != set(item["neighbors"]):
            raise ValueError("neighbor_control_not_reproduced")
        if choices["screened_near"] != set(item["screened_neighbors"]):
            raise ValueError("screened_neighbor_selection_not_reproduced")
        choices["ranked"] = set(item["ranked"])
        target = set(item["targets"])
        gold = {tuple(record["ids"]): record["label"] for record in item["agreed"]}
        if target:
            counts.update(
                reviewed_articles=1,
                reviewed_positions=len(target),
                screened_positions=len(target & screened),
                screened_budget_upper_bound=min(budget, len(target & screened)),
                full_budget_upper_bound=min(budget, len(target)),
                positions_in_articles_without_slots=len(target) if not budget else 0,
                positions_beyond_two_per_article=max(0, len(target) - MAX_CONDITIONS),
                screened_upper_bound_with_two_slots=min(
                    MAX_CONDITIONS, len(target & screened)
                ),
                full_upper_bound_with_two_slots=min(MAX_CONDITIONS, len(target)),
            )
        for arm, additions in choices.items():
            cell = arms[arm]
            ids = sorted(seed | additions)
            prediction = classify(claim, evidence(sentences, ids), score, checked_role)[
                "prediction"
            ]
            reference = gold.get(tuple(ids))
            cell.update(
                articles=1, added=len(additions), unused_slots=budget - len(additions)
            )
            cell["prediction_" + prediction] += 1
            cell["exact_reference"] += int(reference is not None)
            cell["correct_on_referenced"] += int(
                reference is not None and reference == prediction
            )
            if target:
                hits = target & additions
                cell.update(
                    known_hits=len(hits),
                    articles_with_hits=bool(hits),
                    all_found=hits == target,
                )
                for baseline in ("ranked", "full_near"):
                    before = choices[baseline] & target
                    comparison[baseline + "_to_" + arm].update(
                        gained=len(hits - before), lost=len(before - hits)
                    )
    return dict(totals=counts, arms=dict(arms), paired_positions=dict(comparison))
