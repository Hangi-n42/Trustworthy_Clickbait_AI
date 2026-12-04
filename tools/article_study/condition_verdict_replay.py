"""Compare both directions of stage ⑤ on the same first nomination with and without context."""

import argparse
from collections import Counter, defaultdict
from functools import lru_cache, partial
import json
import os
import re
from pathlib import Path
from statistics import fmean

from clue.citation import (
    V7_1_R9,
    V7_1_R10,
    checked_scores,
    model_claim,
    support_gaps as current_gaps,
    supported,
)
from clue.citation_roles import (
    DIRECT_QUOTE,
    DIRECT_SPEECH,
    SPEAKER,
    attributed_to,
    checked_role,
    INDIRECT_SOURCE,
    SUBJECT,
)
from clue.claim_audit import contrast_checker
from clue.core import canonical
from clue.models import hash_file
from tools.article_study.initial_condition_replay import (
    common_mentions,
    frozen_reviews,
    frozen_selections,
)
from tools.article_study.paired_claim_trial import classify as classify_current

# These saved trials and their counterfactuals predate the count-unit fix.
support_gaps = partial(current_gaps, version=V7_1_R9)
classify = partial(classify_current, gap_check=support_gaps)

ARMS = ("original", "neighbors", "ranked", "mixed")
LABELS = {"지지": "support", "반박": "counter", "불충분": "insufficient"}


def utterance_words(text):
    words = text.strip().rstrip(".!").split()
    if words:
        words[-1] = re.sub(r"(?<=[가-힣])(?:하다|입니다|이다)$", "", words[-1])
    return tuple(re.sub(r"(?<=[가-힣])(?:은|는|이|가)$", "", w) for w in words)


def quote_speaker_matches(speaker, quote, direct):
    before = quote[: direct.start()].strip()
    if not DIRECT_SPEECH.match(quote[direct.end() :]) or INDIRECT_SOURCE.search(before):
        return False
    lead = SUBJECT.match(before)
    if lead:
        remainder = before[lead.end() :]
        return lead[1] == speaker and not re.search(
            r"(?:^|\s)[가-힣A-Za-z0-9]{2,}(?:은|는|이|가)(?=\s)", remainder
        )
    # A named speaker with an appositive professional title can immediately
    # introduce a direct quotation. An object mention cannot supply attribution.
    return bool(
        re.search(
            r"(?<![가-힣A-Za-z])"
            + re.escape(speaker)
            + r"(?:\s+(?:[가-힣A-Za-z]+\s+){0,3}(?:대표|회장|은행장|장관|의장|최고경영자)(?:\([A-Za-z]+\))?)?"
            r"(?:은|는|이|가|도|마저|조차)$",
            before,
        )
    )


def attribution_features(claim, sentences):
    speaker = SPEAKER.match(claim)
    headline = DIRECT_QUOTE.findall(claim)
    if not speaker or len(headline) != 1:
        return {}
    expected = utterance_words(next(text for text in headline[0] if text))
    mentions = [
        (sentence, match)
        for sentence in sentences
        for match in DIRECT_QUOTE.finditer(sentence)
    ]
    bundle = " ".join(sentences)
    direct = list(DIRECT_QUOTE.finditer(bundle))
    return dict(
        speaker_present=any(speaker[1] in s for s in sentences),
        multiple_quotations=len(mentions) > 1,
        reporting_verb=any(DIRECT_SPEECH.match(s[m.end() :]) for s, m in mentions),
        same_utterance=any(
            expected == utterance_words(next(t for t in m.groups() if t))
            for _, m in mentions
        ),
        joined_speaker_without_word_match=len(direct) == 1
        and quote_speaker_matches(speaker[1], bundle, direct[0]),
        any_speaker_without_word_match=any(
            quote_speaker_matches(speaker[1], s, m) for s, m in mentions
        ),
        sentence_confirms_speaker_and_utterance=any(
            attributed_to(speaker[1], claim, s) for s in sentences
        ),
    )


def prepare(root, *, include_fixed_reviews=False, retrieval=False):
    screens = {} if retrieval or include_fixed_reviews else None
    trials = frozen_selections(root, screens=screens)
    reviews = frozen_reviews(root, trials)
    items = []
    for key, (old, choices, pool, claim) in trials.items():
        start, end = (reviews[key, s] for s in ("initial", "final"))
        if set(start["citation_ids"]) != old:
            raise ValueError("original_review_mismatch")
        known = all(v["scope"] == "있음" for v in start["votes"].values())
        target = (
            (
                (common_mentions(start, len(pool)) & common_mentions(end, len(pool)))
                - old
                - set(end["citation_ids"])
            )
            if known
            else set()
        )
        if known and not target:
            raise ValueError("missing_position_reference")
        exact = {
            frozenset(row["citation_ids"]): LABELS[row["agreed_label"]]
            for row in (start, end)
            if row["disposition"] == "agreement"
        }
        arms = {}
        for arm in (*ARMS, "screened-neighbors") if include_fixed_reviews else ARMS:
            selected = old | choices[arm]
            arms[arm] = dict(
                quotes=[pool[n - 1]["text"] for n in sorted(selected)],
                changed=bool(selected - old),
                recovered=bool(selected & target),
                gold=exact.get(frozenset(selected)),
            )
            if arm == "neighbors":
                arms[arm]["source_kind"] = [
                    "original"
                    if n in old
                    else "reviewed_position"
                    if n in target
                    else "other_addition"
                    for n in sorted(selected)
                ]
        item = dict(claim=claim, known_omission=known, arms=arms)
        if retrieval:
            items.append(
                dict(
                    claim=claim,
                    sentences=[p["text"] for p in pool],
                    seed=sorted(old),
                    screened=[
                        n for n, reason in screens[key].items() if reason == "candidate"
                    ],
                    ranked=sorted(choices["ranked"]),
                    neighbors=sorted(choices["neighbors"]),
                    screened_neighbors=sorted(choices["screened-neighbors"]),
                    targets=sorted(target),
                    agreed=[
                        {"ids": sorted(ids), "label": label}
                        for ids, label in exact.items()
                    ],
                )
            )
            continue
        if include_fixed_reviews:
            reviewed = {}
            item["article_attribution"] = attribution_features(
                claim, [p["text"] for p in pool]
            )
            bundles = {}
            for stage, row in (("initial", start), ("final", end)):
                ids = tuple(sorted(row["citation_ids"]))
                gold = (
                    LABELS[row["agreed_label"]]
                    if row["disposition"] == "agreement"
                    else None
                )
                record = dict(quotes=[pool[n - 1]["text"] for n in ids], gold=gold)
                if ids in reviewed and record != reviewed[ids]:
                    raise ValueError("different_reviews_for_same_bundle")
                reviewed[ids] = record
                bundles[stage] = record
            item["fixed_reviews"] = list(reviewed.values())
            final = set(end["citation_ids"])
            if final != old:
                if not final < old or len(final) != 1 or len(old - final) != 1:
                    raise ValueError("unexpected_reselection_control")
                removed = old - final
                bundles["removed"] = dict(
                    quotes=[pool[n - 1]["text"] for n in sorted(removed)],
                    gold=exact.get(frozenset(removed)),
                )
            item["reselection"] = bundles
        items.append(item)
    return items


def evaluate(items, score):
    checkers = {"existing": checked_role, "modified": contrast_checker(score, version=V7_1_R9)}

    @lru_cache(maxsize=None)
    def predict(version, claim, quotes):
        return classify(claim, quotes, score, checkers[version])

    result = {}
    for version in checkers:
        arms = {}
        for arm in ARMS[1:]:
            transitions = defaultdict(Counter)
            grade = Counter()
            stops = Counter()
            for item in items:
                before, after = (item["arms"][name] for name in ("original", arm))
                first, second = (
                    predict(version, item["claim"], tuple(b["quotes"]))
                    for b in (before, after)
                )
                a, b = first["prediction"], second["prediction"]
                change = f"{a}->{b}"
                transitions["all"][change] += 1
                transitions["expanded" if after["changed"] else "identical"][
                    change
                ] += 1
                transitions["known_omission" if item["known_omission"] else "other"][
                    change
                ] += 1
                if after["recovered"]:
                    transitions["recovered_position"][change] += 1
                for label, bundle, pred in (("before", before, a), ("after", after, b)):
                    if bundle["gold"] is not None:
                        grade[f"{label}_exact_reference"] += 1
                        grade[f"{label}_matches_reference"] += int(
                            bundle["gold"] == pred
                        )
                if after["changed"] and after["gold"] is not None:
                    grade["expanded_exact_reference"] += 1
                if a != b:
                    for label, decision in (("before", first), ("after", second)):
                        for role, why in decision.get("reasons", {}).items():
                            stops[f"{label}_{role}_{why or 'pass'}"] += 1
                if b == "not_run":
                    stops[second["reason"]] += 1
            arms[arm] = dict(
                transitions=dict(transitions),
                references=grade,
                changed_verdict_reasons=stops,
            )
        result[version] = arms
    return result


def diagnose_recovered(items, score):
    """Measure the two unchanged insufficient verdicts among three recovered articles."""
    transitions = Counter()
    stages = {"before": [], "after": []}
    gap_counts = {stage: Counter() for stage in stages}
    modified = contrast_checker(score, version=V7_1_R9)
    exact_after = 0
    for item in items:
        before, after = (item["arms"][arm] for arm in ("original", "neighbors"))
        if not (item["known_omission"] and after["changed"] and after["recovered"]):
            continue
        claim = item["claim"]
        pair = []
        for bundle in (before, after):
            quotes = bundle["quotes"]
            decision = classify(claim, quotes, score, checked_role)
            if classify(claim, quotes, score, modified) != decision:
                raise ValueError("role_checkers_diverged_on_recovered_cohort")
            pair.append(decision)
        transition = tuple(v["prediction"] for v in pair)
        transitions["->".join(transition)] += 1
        if transition != ("insufficient", "insufficient"):
            continue
        exact_after += int(after["gold"] is not None)
        for stage, bundle, decision in zip(stages, (before, after), pair, strict=True):
            premise = " ".join(bundle["quotes"])
            votes = checked_scores(score, premise, model_claim(claim))
            if decision["reasons"]["support"] == "claim_conditions_unconfirmed":
                # A gap may contain a source token or quantity. Export categories only.
                allowed = {
                    "measure",
                    "measure_owner",
                    "metric",
                    "quantity_binding",
                    "conditional_scope",
                    "rate_binding",
                    "proposal",
                    "uncertainty",
                    "denial",
                    "duration_unit_unconfirmed",
                    "area",
                    "approximate",
                    "interval_measures_extreme",
                    "market_close",
                    "quantified_group_unconfirmed",
                    "transition_at_age_unconfirmed",
                    "causal_attribution_unconfirmed",
                    "area_unit_unverified",
                    "supply_round",
                }
                types = {g.partition(":")[0] for g in support_gaps(claim, premise)}
                gap_counts[stage].update(
                    {t if t in allowed else "other_or_literal_anchor" for t in types}
                )
            stages[stage].append((votes, decision["reasons"]))
    if transitions != {"insufficient->support": 1, "insufficient->insufficient": 2}:
        raise ValueError("recovered_cohort_not_reproduced")
    output = {}
    for stage, entries in stages.items():
        means = {}
        tops = {}
        for model in ("ko", "cross", "baseline"):
            distributions = [votes[model] for votes, _ in entries]
            means[model] = {
                label: round(fmean(d[label] for d in distributions), 6)
                for label in ("entailment", "contradiction", "neutral")
            }
            tops[model] = Counter(
                max(d, key=d.get)
                if list(d.values()).count(max(d.values())) == 1
                else "tie"
                for d in distributions
            )
        checks = {}
        for role, label in (("support", "entailment"), ("counter", "contradiction")):
            checks[role] = dict(
                score_gate_pass=sum(supported(votes, label) for votes, _ in entries),
                both_korean_at_least_090=sum(
                    min(v["ko"][label], v["cross"][label]) >= 0.90 for v, _ in entries
                ),
                reasons=Counter(reasons[role] or "pass" for _, reasons in entries),
            )
        output[stage] = dict(
            mean_scores=means,
            highest_label_counts=tops,
            support_gap_categories=gap_counts[stage],
            gates=checks,
            both_korean_neutral_at_least_090=sum(
                min(v["ko"]["neutral"], v["cross"]["neutral"]) >= 0.90
                for v, _ in entries
            ),
        )
    return dict(
        recovered_transitions=transitions,
        diagnosed=len(stages["after"]),
        expanded_exact_references=exact_after,
        stages=output,
    )


def proposal_ablation(items, score):
    """Leave each added position out and bypass only the proposal gap on fixed text."""

    def skip_proposal(claim, premise):
        return [g for g in support_gaps(claim, premise) if g != "proposal"]

    counts = defaultdict(Counter)
    targets = 0
    for item in items:
        claim = item["claim"]
        first, extra = (item["arms"][name] for name in ("original", "neighbors"))
        if not (item["known_omission"] and extra["changed"] and extra["recovered"]):
            continue
        quotes = extra["quotes"]
        full = classify(claim, quotes, score, checked_role)
        if full.get("reasons", {}).get(
            "support"
        ) != "claim_conditions_unconfirmed" or "proposal" not in support_gaps(
            claim, " ".join(quotes)
        ):
            continue
        kinds = extra["source_kind"]
        original = tuple(i for i, kind in enumerate(kinds) if kind == "original")
        additions = sorted(set(range(len(quotes))) - set(original))
        if (
            len(kinds) != len(quotes)
            or [quotes[i] for i in original] != first["quotes"]
            or len(additions) != 2
        ):
            raise ValueError("different_source_positions")
        targets += 1
        for label, keep in [("original", original), ("all", range(len(quotes)))] + [
            ("only_added_" + kinds[i], sorted((*original, i))) for i in additions
        ]:
            kept = [quotes[i] for i in keep]
            observed = classify(claim, kept, score, checked_role)
            bypass = classify(claim, kept, score, checked_role, gap_check=skip_proposal)
            stats = counts[label]
            stats["comparisons"] += 1
            stats["proposal_present"] += int(
                "proposal" in support_gaps(claim, " ".join(kept))
            )
            for name, outcome in (("normal", observed), ("without_proposal", bypass)):
                stats[name + "_" + outcome["prediction"]] += 1
                stats[
                    name + "_support_" + (outcome["reasons"]["support"] or "passed")
                ] += 1
    if targets != 1:
        raise ValueError("proposal_case_not_reproduced")
    return dict(targets=targets, contrasts=dict(counts))


def correct_count_bounds(first, second, first_gold, second_gold, *, same_bundle):
    """Bounds for (second correct - first correct) under missing three-way references."""
    if same_bundle and first_gold != second_gold:
        raise ValueError("inconsistent_reference_on_identical_bundle")
    left = (first_gold,) if first_gold is not None else LABELS.values()
    right = (second_gold,) if second_gold is not None else LABELS.values()
    deltas = [
        int(second == b) - int(first == a)
        for a in left
        for b in right
        if not same_bundle or a == b
    ]
    return min(deltas), max(deltas)


def factorial(items, score):
    @lru_cache(maxsize=None)
    def inspect(version, claim, quotes):
        check = (
            partial(current_gaps, version=V7_1_R10)
            if version == "r10"
            else support_gaps
        )
        result = classify_current(claim, quotes, score, checked_role, gap_check=check)
        if result["prediction"] not in LABELS.values():
            raise ValueError("incomplete_three_way_verdict")
        return result

    cells, fixed, comparisons = (
        defaultdict(Counter),
        defaultdict(Counter),
        defaultdict(Counter),
    )
    pairs = (
        ("original_r9", "neighbors_r9"),
        ("original_r10", "neighbors_r10"),
        ("original_r9", "original_r10"),
        ("neighbors_r9", "neighbors_r10"),
        ("original_r9", "neighbors_r10"),
        ("original_r9", "screened-neighbors_r9"),
        ("original_r10", "screened-neighbors_r10"),
        ("screened-neighbors_r9", "screened-neighbors_r10"),
        ("original_r9", "screened-neighbors_r10"),
    )
    attribution = Counter()
    reselection = defaultdict(Counter)
    for item in items:
        attribution_stops = 0
        predictions = {}
        for version in ("r9", "r10"):
            measure_reselection(item, version, inspect, reselection)
            for reviewed in item["fixed_reviews"]:
                gold = reviewed["gold"]
                cell = fixed[version]
                if gold is None:
                    cell["no_consensus"] += 1
                    continue
                verdict = inspect(version, item["claim"], tuple(reviewed["quotes"]))
                cell[gold + "->" + verdict["prediction"]] += 1
                if gold == "support" and verdict["prediction"] != gold:
                    cell["missed_support_" + verdict["reasons"]["support"]] += 1
                    if (
                        version == "r10"
                        and verdict["reasons"]["support"]
                        == "support_attribution_unconfirmed"
                    ):
                        attribution_stops += 1
                        features = attribution_features(
                            item["claim"], reviewed["quotes"]
                        )
                        for name, found in features.items():
                            attribution["bundle_" + name] += int(found)
            for selector in ("original", "neighbors", "screened-neighbors"):
                bundle = item["arms"][selector]
                key = selector + "_" + version
                prediction = inspect(version, item["claim"], tuple(bundle["quotes"]))[
                    "prediction"
                ]
                predictions[key] = (selector, prediction, bundle["gold"])
                cells[key][prediction] += 1
                if bundle["gold"] is not None:
                    cells[key]["graded"] += 1
                    cells[key]["correct"] += int(prediction == bundle["gold"])
                if item["known_omission"]:
                    cells[key]["known_omission_" + prediction] += 1
        if attribution_stops:
            attribution["bundles"] += attribution_stops
            attribution["articles"] += 1
            for name, found in item["article_attribution"].items():
                attribution["article_" + name] += int(found)
        for before, after in pairs:
            s1, a, g1 = predictions[before]
            s2, b, g2 = predictions[after]
            # Every cross-selector pair starts with the original sentence IDs.
            same = s1 == s2 or not item["arms"][s2]["changed"]
            lo, hi = correct_count_bounds(a, b, g1, g2, same_bundle=same)
            cell = comparisons[before + "_vs_" + after]
            cell[a + "->" + b] += 1
            cell["both_graded"] += int(g1 is not None and g2 is not None)
            cell["changed_prediction_with_new_reference"] += int(
                a != b and g2 is not None
            )
            cell["correct_delta_min"] += lo
            cell["correct_delta_max"] += hi
    return dict(
        cells=dict(cells),
        paired=dict(comparisons),
        fixed_reviewed=dict(fixed),
        attribution=dict(attribution),
        reselection=dict(reselection),
    )


def measure_reselection(item, version, inspect, results):
    stages = item["reselection"]
    changed = "removed" in stages
    cell = results[version + ("_changed" if changed else "_unchanged")]
    cell["articles"] += 1
    predictions = {}
    for stage, record in stages.items():
        verdict = inspect(version, item["claim"], tuple(record["quotes"]))
        predictions[stage] = verdict["prediction"]
        pred, gold = verdict["prediction"], record["gold"]
        cell[stage + "_" + pred] += 1
        cell[stage + "_graded"] += int(gold is not None)
        cell[stage + "_correct"] += int(gold == pred)
        if changed and pred == "insufficient":
            cell[stage + "_support_stop_" + verdict["reasons"]["support"]] += 1
    before, after = predictions["initial"], predictions["final"]
    cell["prediction_" + before + "_to_" + after] += 1
    first, last = stages["initial"]["gold"], stages["final"]["gold"]
    if first is not None and last is not None:
        cell["paired_graded"] += 1
        cell["reference_" + first + "_to_" + last] += 1
        cell["gained_correct"] += int(before != first and after == last)
        cell["lost_correct"] += int(before == first and after != last)
        cell["false_role_pass_after"] += int(
            after in {"support", "counter"} and after != last
        )
    if changed:
        cell["retained_" + after + "_vs_removed_" + predictions["removed"]] += 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    prep = modes.add_parser("prepare")
    prep.add_argument("--outputs", type=Path, required=True)
    prep.add_argument("--private-out", type=Path, required=True)
    prep_modes = prep.add_mutually_exclusive_group()
    prep_modes.add_argument("--factorial", action="store_true")
    prep_modes.add_argument("--retrieval", action="store_true")
    run = modes.add_parser("run")
    for field in ("input", "nli", "citation", "out"):
        run.add_argument("--" + field, type=Path, required=True)
    run.add_argument("--input-sha256", required=True)
    diagnostics = run.add_mutually_exclusive_group()
    diagnostics.add_argument("--diagnose-recovered", action="store_true")
    diagnostics.add_argument("--proposal-ablation", action="store_true")
    diagnostics.add_argument("--factorial", action="store_true")
    diagnostics.add_argument("--retrieval", action="store_true")
    args = parser.parse_args()
    if args.mode == "prepare":
        payload = canonical(
            prepare(
                args.outputs,
                include_fixed_reviews=args.factorial,
                retrieval=args.retrieval,
            )
        )
        with open(
            args.private_out,
            "x",
            encoding="utf-8",
            opener=lambda path, flags: os.open(path, flags, 0o600),
        ) as stream:
            stream.write(payload)
    else:
        import torch
        import transformers
        from tools.article_study.claim_ablation import load_score

        if hash_file(args.input) != args.input_sha256:
            raise ValueError("different_private_input")
        gpu = torch.cuda.get_device_name(0)
        if "RTX 4070" not in gpu:
            raise ValueError("expected_rtx_4070")
        items = json.loads(args.input.read_bytes())
        score = load_score(args.nli, args.citation)
        report = dict(
            gpu=gpu,
            torch=torch.__version__,
            transformers=transformers.__version__,
            articles=len(items),
        )
        if args.retrieval:
            from tools.article_study.condition_retrieval_probe import evaluate_retrieval

            report["retrieval"] = evaluate_retrieval(items, score)
        elif args.factorial:
            report["factorial"] = factorial(items, score)
        elif args.proposal_ablation:
            report["proposal_ablation"] = proposal_ablation(items, score)
        elif args.diagnose_recovered:
            report["recovered_scores"] = diagnose_recovered(items, score)
        else:
            report["comparisons"] = evaluate(items, score)
        with args.out.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(report, indent=2) + "\n")
