"""Aggregate frozen #57 model scores and paired interventions on the RTX host."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from clue.citation import (
    V7_1_R9,
    ROLES,
    area_model_text,
    checked_scores,
    fixed_record,
    inspect_record,
    model_claim,
    rate_witness,
    support_gaps,
    supported,
)
from clue.citation_roles import checked_role
from clue.claim_audit import contrast_checker
from clue.core import digest, read_json, validate_candidate, write_json
from clue.models import hash_file
from tools.article_study.claim_ablation import load_score
from tools.article_study.fixed_gate_probe import EARLY, favorable_votes
from tools.article_study.rtx_fixed_recheck import collect_trials, decide

MODELS = ("ko", "cross", "baseline")
LABELS = ("entailment", "contradiction", "neutral")
REFERENCE_HASH = "a1106a9119a05de72a5ca9300414d3711720311c38f9341a7bf39ce7c4990616"


def rank_label(distribution):
    winners = [k for k, v in distribution.items() if v == max(distribution.values())]
    return winners[0] if len(winners) == 1 else "tied"


def edge_gates(claim, text, role, scores):
    # Same rate exception as inspect_record for this frozen, non-recovery run.
    rate_link = (
        role == "support"
        and rate_witness(claim, text)
        and any(rank_label(d) == "entailment" for d in scores.values())
        and all(d["contradiction"] < 0.95 for d in scores.values())
    )
    meaning = bool(supported(scores, ROLES[role]) or rate_link)
    gap = bool(role == "support" and support_gaps(claim, text, version=V7_1_R9))
    return meaning, gap


def failure_pattern(scores, role):
    label = ROLES[role]
    opposite = "entailment" if role == "counter" else "contradiction"
    ko, cross = scores["ko"], scores["cross"]
    # Reasons can coexist: preserve their intersection instead of choosing a veto by priority.
    flags = []
    if rank_label(scores["baseline"]) != label:
        flags.append("baseline_not_target")
    if min(ko["neutral"], cross["neutral"]) >= 0.90:
        flags.append("both_neutral")
    if (
        max(ko[opposite], cross[opposite]) >= 0.90
        and max(ko[label], cross[label]) <= 0.12
    ):
        flags.append("opposite_veto")
    if not flags or min(ko[label], cross[label]) >= 0.90:
        raise ValueError("inconsistent_failed_score_gate")
    return "+".join(flags)


def summarize_edges(edges):
    groups = defaultdict(list)
    for (_, _, role), (scores, meaning, gap) in edges.items():
        reason = (
            ("gap_only" if meaning else "score_and_gap")
            if gap
            else ("linked" if meaning else "score_only")
        )
        groups[role, reason].append(scores)
    report = {}
    for (role, reason), values in sorted(groups.items()):
        entry = {"n": len(values), "models": {}}
        if reason.startswith("score"):
            entry["gate_patterns"] = Counter(failure_pattern(v, role) for v in values)
            entry["top_label_agreement"] = Counter(
                "unanimous_" + tops[0] if len(set(tops)) == 1 else "disagree"
                for tops in ([rank_label(v[m]) for m in MODELS] for v in values)
            )
        for model in MODELS:
            entry["models"][model] = dict(
                top_label=Counter(rank_label(v[model]) for v in values),
                median_score={
                    label: round(median(v[model][label] for v in values), 4)
                    for label in LABELS
                }
                if len(values) >= 3
                else None,
            )
        report.setdefault(role, {})[reason] = entry
    return report


def single_model_control(article, candidate, record, quotes, model):
    # Change this one model in both sentence slots. All other forward scores
    # and all text checks are identical. No change is made to cached scores.
    row = [
        dict(v, **{model: favorable_votes(q["kind"])[model]})
        for q, v in zip(quotes, record["matrix"][0], strict=True)
    ]
    return inspect_record(article, candidate, dict(record, matrix=[row]))["reason"]


def joined_control(article, quotes, individual, score, stats):
    role = quotes[0]["kind"]
    claim = article["title"]
    joined = " ".join(q["text"] for q in sorted(quotes, key=lambda q: q["id"]))
    premise, hypothesis = joined, model_claim(claim)
    if area_model_text(claim) != claim:
        premise, hypothesis = area_model_text(premise), area_model_text(hypothesis)
    try:
        votes = checked_scores(score, premise, hypothesis)
    except ValueError as exc:
        if str(exc) not in ("citation_pair_too_long", "nli_full_pair_exceeds_budget"):
            raise
        stats["not_run_length"] += 1
        return
    before = sum(meaning and not gap for meaning, gap in individual)
    meaning, gap = edge_gates(claim, joined, role, votes)
    after = meaning and not gap
    stats[f"{before}_linked_to_" + ("linked" if after else "held")] += 1
    if after and not checked_role(claim, joined, role, votes):
        stats[f"{before}_linked_to_old_role_pass"] += 1


def analyze(paired, score):
    edges, baseline = {}, Counter()
    interventions = {m: Counter() for m in MODELS}
    mechanisms = {r: Counter() for r in EARLY}
    joined = {role: Counter() for role in ROLES}
    new_check = contrast_checker(score, version=V7_1_R9)
    for article, candidate, reference in paired:
        record = fixed_record(article, candidate, score, version=V7_1_R9)
        for v, check in (("old", checked_role), ("new", new_check)):
            if decide(article, candidate, record, check) != reference[v]:
                raise ValueError("a100_first_stop_changed")
        reason = reference["old"]
        baseline[reason] += 1
        quotes = validate_candidate(article, candidate)
        if (
            len(record["matrix"]) != 1
            or len(quotes) != 2
            or record["joint"] is not None
        ):
            raise ValueError("nonseparable_trial")
        individual = []
        for q, votes in zip(quotes, record["matrix"][0], strict=True):
            gates = edge_gates(article["title"], q["text"], q["kind"], votes)
            key = (digest(article), q["id"], q["kind"])
            observation = (votes, *gates)
            if edges.setdefault(key, observation) != observation:
                raise ValueError("inconsistent_repeated_score")
            individual.append(gates)
        linked = sum(meaning and not gap for meaning, gap in individual)
        if linked != EARLY.get(reason, 2):
            raise ValueError("unexplained_front_stop")
        if quotes[0]["kind"] == quotes[1]["kind"]:
            joined_control(
                article, quotes, individual, score, joined[quotes[0]["kind"]]
            )
        if reason not in EARLY:
            continue
        score_block = any(not meaning for meaning, _ in individual)
        gap_block = any(gap for _, gap in individual)
        cause = ("both" if score_block else "gap_only") if gap_block else "score_only"
        mechanisms[reason][cause] += 1
        for m in MODELS:
            stop = single_model_control(article, candidate, record, quotes, m)
            interventions[m][stop or "reaches_role_check"] += 1
    if (
        len(paired) != 120
        or sum(baseline[r] for r in EARLY) != 117
        or len(edges) != 120
    ):
        raise ValueError("unexpected_denominators")
    return dict(
        baseline=baseline,
        hypotheses_by_cause=mechanisms,
        sentence_roles=summarize_edges(edges),
        single_model_control=interventions,
        joined_same_role=joined,
    )


if __name__ == "__main__":
    import torch
    import transformers

    p = argparse.ArgumentParser(description=__doc__)
    for flag in ("inputs", "reference", "nli", "citation", "out"):
        p.add_argument("--" + flag, required=True)
    args = p.parse_args()
    gpu = torch.cuda.get_device_name(0)
    if "RTX 4070" not in gpu or hash_file(args.reference) != REFERENCE_HASH:
        raise ValueError("wrong_device_or_reference")
    trials, _ = collect_trials(args.inputs, read_json(args.reference))
    result = analyze(trials, load_score(args.nli, args.citation))
    result.update(
        gpu=gpu,
        cuda=torch.version.cuda,
        torch=torch.__version__,
        transformers=transformers.__version__,
        input_hash=hash_file(args.inputs),
        reference_hash=REFERENCE_HASH,
        runner_hash=hash_file(Path(__file__)),
    )
    write_json(args.out, result)
