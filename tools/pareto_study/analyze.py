"""Replay fixed outputs with the registered routing thresholds. No model or reader writes."""
from collections import Counter, defaultdict
import hashlib
from pathlib import Path
import random
import re

from clue.core import digest, strict_json
from clue.evaluation import choose, validate_rows
from clue.policy import probability, route
from tools.pareto_study.policies import BUDGETS, CONTROLS, HUMAN_ALL, SEED, policy_grid

RISK_KEYS = ("normal_preparation", "high_no_display", "low_no_display")
TERMINALS = ("no_display", "review", "unavailable", "explanation_candidate")
METRICS = (*RISK_KEYS, "final_review_requests")
FIXED_FLAGS = {"TRG-16", "unknown_impact", "suspected_P2", "TRG-11", "repeated_failure"}


def _indexed(rows):
    result = {}
    for row in rows:
        if not all(isinstance(row.get(k), str) and row[k] for k in ("case_id", "group", "version")):
            raise ValueError("missing_article_identity")
        if row["case_id"] in result:
            raise ValueError("duplicate_article_id")
        result[row["case_id"]] = row
    return result


def read_hashed_rows(path):
    """Hash the exact bytes being parsed, including original line endings."""
    h = hashlib.sha256()
    records = []
    with Path(path).open("rb") as stream:
        for line in stream:
            h.update(line)
            if line.strip():
                records.append(strict_json(line))
    return records, h.hexdigest()


def read_hashed_json(path):
    data = Path(path).read_bytes()
    return strict_json(data), hashlib.sha256(data).hexdigest()


def sealed_files(rows_path, observation_receipt, run_receipt, completion, second_freeze,
                 frozen_policies, selection_public):
    """Bind the aggregation to the completed single-use inference before admitting any rows."""
    obs, _ = read_hashed_json(observation_receipt)
    run, run_sha = read_hashed_json(run_receipt)
    done, _ = read_hashed_json(completion)
    freeze, freeze_sha = read_hashed_json(second_freeze)
    policies, policies_sha = read_hashed_json(frozen_policies)
    selection, selection_sha = read_hashed_json(selection_public)
    if (obs.get("stage") != "sealed" or run.get("stage") != "sealed"
            or run.get("status") != "completed" or run.get("complete") is not True
            or run.get("article_count") != 300 or done.get("article_count") != 300
            or freeze.get("schema") != "CLUE-frozen-new-300-route-only-v1"
            or obs.get("original_groups_sha256") is not None):
        raise ValueError("incomplete_or_wrong_sealed_stage")

    def bind(field, *values):
        if not re.fullmatch(r"[0-9a-f]{64}", str(values[0])) or any(v != values[0] for v in values[1:]):
            raise ValueError("sealed_receipt_mismatch:" + field)

    bind("second_freeze", freeze_sha, run.get("freeze_sha256"))
    bind("source", freeze.get("input_sha256"), obs.get("input_sha256"), run.get("input_sha256"))
    bind("crt", freeze.get("crt_sha256"), obs.get("crt_sha256"), run.get("crt_sha256"))
    bind("policies", policies_sha, freeze.get("policies_sha256"), run.get("policies_sha256"))
    bind("selection", selection_sha, freeze.get("selection_output_sha256"))
    bind("protocol", freeze.get("first_protocol_sha256"), obs.get("protocol_sha256"))
    bind("completed_run", run_sha, done.get("run_sha256"), obs.get("runtime_receipt_sha256"))
    bind("scores", run.get("scores_sha256"), done.get("scores_sha256"), obs.get("scores_sha256"))
    for field in ("runtime_sha256", "service_source_sha256", "runner_sha256", "prompt_sha256"):
        bind(field, freeze.get(field), run.get(field))
    if (not freeze.get("model_fingerprint") or freeze["model_fingerprint"] != run.get("fingerprint")
            or not re.fullmatch(r"[0-9a-f]{40}", str(freeze.get("code_sha")))
            or freeze["code_sha"] != run.get("code_sha")
            or freeze.get("policy_ids") != [p["id"] for p in policies]
            or freeze["input_sha256"] in (freeze.get("selection_input_sha256"), freeze.get("calibration_input_sha256"))):
        raise ValueError("sealed_run_differs_from_freeze")
    data, obs_sha = read_hashed_rows(rows_path)
    bind("observations", obs_sha, obs.get("observations_sha256"))
    if obs_sha == freeze.get("observations_sha256"):
        raise ValueError("selection_observations_supplied_to_sealed")
    public, private = verify_sealed(data, policies, selection)
    return public, private, obs_sha


def join_groups(rows, ledger):
    """Version-check externally kept original-group IDs without sending them to inference."""
    index = {}
    for e in ledger:
        key, version = e["case_id"], e["version"]
        group = e.get("group", e.get("original_group"))
        if key in index or not isinstance(group, str) or not group:
            raise ValueError("invalid_or_duplicate_group_ledger")
        index[key] = (version, group)
    joined = []
    for row in rows:
        key = row["case_id"]
        if key not in index:
            raise ValueError("inference_group_missing")
        version, group = index.pop(key)
        if version != row["version"] or ("group" in row and row["group"] != group):
            raise ValueError("inference_group_version_mismatch")
        joined.append(dict(row, group=group))
    if index:
        raise ValueError("extra_group_ledger_records")
    return joined


def _prepare(rows, references):
    articles = _indexed(rows)
    refs = _indexed(references)
    for key, ref in refs.items():
        if key not in articles or any(articles[key][f] != ref[f] for f in ("version", "group")):
            raise ValueError("independent_reference_article_mismatch")
        if (type(ref["y"]) is not int or ref["y"] not in (0, 1) or
                type(ref["istar"]) is not int or ref["istar"] not in (1, 2, 3) or ref.get("p2_only")):
            raise ValueError("invalid_independent_p1_reference")
    if not articles:
        raise ValueError("empty_article_set")
    for item in articles.values():
        s = item["signals"]
        if (type(item["rights"]) is not bool or
                (s["p"] is not None and not probability(s["p"])) or
                (s["impact"] is not None and (type(s["impact"]) is not int or s["impact"] not in (1, 2, 3))) or
                not isinstance(s["flags"], list) or not all(isinstance(f, str) for f in s["flags"])):
            raise ValueError("malformed_route_or_rights")
    return [articles[k] for k in sorted(articles)], refs


def _risk(ref):
    if ref is None:
        return None
    return 0 if not ref["y"] else 1 if ref["istar"] >= 2 else 2


def _path(row, policy):
    s = row["signals"]
    initial = "review" if policy["id"] == HUMAN_ALL["id"] else route(s, policy["thresholds"])
    if initial != "preview":
        return initial, "not_requested", "review" if initial == "review" else "no_display"
    ok = row["evidence_ok"]
    if type(ok) is not bool or row.get("evidence_evaluated") is False:
        raise ValueError("missing_required_evidence:" + row["case_id"])
    if ok and row.get("gate_reached") is False:
        raise ValueError("passed_without_checking_evidence:" + row["case_id"])
    if ok:
        gate = "passed"
    elif row.get("gate_reached") is False:
        gate = "not_reached"
    elif row.get("gate_reached") is True:
        gate = "held"
    else:
        gate = "verification_stage_unspecified"
    if ok and row["rights"]:
        return initial, gate, "explanation_candidate"
    # Matches the initial-route policy replay in clue.evaluation.replay.
    # The reader has no automatic release authority in this study.
    return initial, gate, "unavailable" if s["impact"] == 1 else "review"


def _summarize(articles, paths, refs):
    n = len(articles)
    initial = dict.fromkeys(("none", "review", "preview"), 0)
    final = dict.fromkeys(TERMINALS, 0)
    gate = dict.fromkeys(("passed", "held", "not_reached", "not_requested", "verification_stage_unspecified"), 0)
    forced = Counter()
    normal_end = Counter()
    normal_gate = Counter()
    risks = [0, 0, 0]
    denied = after_failure = 0
    for row, (first, checked, last) in zip(articles, paths):
        initial[first] += 1
        gate[checked] += 1
        final[last] += 1
        for f in set(row["signals"]["flags"]):
            forced[f if f in FIXED_FLAGS else "other_forced_control"] += 1
        if checked == "passed" and not row["rights"]:
            denied += 1
        if first == "preview" and last == "review":
            after_failure += 1
        risk = _risk(refs.get(row["case_id"]))
        if risk is not None and first == ("preview" if risk == 0 else "none"):
            risks[risk] += 1
            if risk == 0:
                normal_end[last] += 1
                normal_gate[checked] += 1
    return {
        "n": n, "initial": initial, "gate": gate, "after_gate": final,
        "forced_review": sum(bool(a["signals"]["flags"]) for a in articles),
        "forced_reasons_nonexclusive": dict(forced),
        "evidence_passed_before_quote_rights": gate["passed"],
        "evidence_candidate_after_quote_rights": final["explanation_candidate"],
        "passed_but_quote_restricted": denied, "preview_rerouted_to_review": after_failure,
        "final_review_requests": final["review"], "review_requests_per_100": round(100 * final["review"]/n, 4),
        "requests_saved_vs_human_all": n - final["review"],
        "savings_excluding_unavailable": final["no_display"] + final["explanation_candidate"],
        "normal_preparation_after_gate": dict(normal_end), "normal_preparation_gate": dict(normal_gate),
        "risk": dict(zip(RISK_KEYS, risks)),
        "shadow_vector": [*risks, final["review"]],
    }


def _replay(articles, policies):
    return {p["id"]: tuple(_path(a, p) for a in articles) for p in policies}


def _vectors(candidates):
    unique = sorted(set(candidates.values()))
    front = []
    for v in unique:
        if not any(all(a <= b for a, b in zip(other, v)) for other in front):
            front.append(v)
    frontier_vectors = set(front)
    return {k for k, v in candidates.items() if v in frontier_vectors}


def _useful(last):
    # Untested or unauthorized explanations cannot turn a lost review into a useful saving.
    return {"no_display": 1, "explanation_candidate": 2}.get(last, 0)


def _shadow_select(vectors, useful, eligible_sample=True, *, track_ranks=()):
    if not eligible_sample:
        return [], [], "missing_risk_denominator", []
    if len(set(useful.values())) == 1:
        return [], [], "no_distinguishable_non_unavailable_paths", []
    # Unavailability alone cannot qualify a policy or let it dominate an eligible alternative.
    candidates = _vectors({k: v[:4] for k, v in vectors.items() if v[5] > 0})
    if not candidates:
        return [], [], "no_review_saving_except_unavailable", []
    # Shadow U counts terminal technical unavailability only. Actual backlog is unknown.
    def rank(k, order):
        return (*(vectors[k][i] for i in order), vectors[k][4], k)
    orders = ((0, 1, 2, 3), (1, 0, 2, 3))
    winners = [min(candidates, key=lambda k: rank(k, order)) for order in orders]
    ranks = [
        1 + sum(rank(k, order) < rank(target, order) for k in candidates) if target in candidates else None
        for target, order in zip(track_ranks, orders)
    ]
    return sorted(candidates), winners, None, ranks


def _stability(articles, refs, paths_by_id, replicates, seed):
    if type(replicates) is not int or replicates < 1:
        raise ValueError("invalid_bootstrap_count")
    refgroups = sorted({r["group"] for r in refs.values()})
    refset = set(refgroups)
    groups = defaultdict(list)
    for i, a in enumerate(articles):
        groups[a["group"]].append(i)
    fixed = [i for i, a in enumerate(articles) if a["group"] not in refset]
    risk = [_risk(refs.get(a["case_id"])) for a in articles]
    by_paths = {}
    aliases = {}
    for key, paths in paths_by_id.items():
        if paths in by_paths:
            aliases[key] = by_paths[paths]
        else:
            by_paths[paths] = aliases[key] = key
    # Only behaviorally unique policies need six per-case contributions.
    contrib = {}; useful = {}
    for paths, k in by_paths.items():
        rows = []
        for i, (first, _, last) in enumerate(paths):
            rows.append((int(risk[i] == 0 and first == "preview"), int(risk[i] == 1 and first == "none"),
                         int(risk[i] == 2 and first == "none"), int(last == "review"),
                         int(last == "unavailable"), int(bool(_useful(last)))))
        def summed(ix):
            return tuple(sum(rows[i][j] for i in ix) for j in range(6))
        contrib[k] = (summed(fixed), {g: summed(groups[g]) for g in refgroups})
        useful[k] = bytes(_useful(p[2]) for p in paths)
    group_risks = {g: {risk[i] for i in groups[g]} for g in refgroups}
    def select_draw(selected, *, track_ranks=()):
        counts = Counter(selected)
        present = set().union(*(group_risks[g] for g in counts))
        if not {0, 1, 2} <= present:
            return "missing_risk_denominator", [], []
        vectors = {}
        live_indices = fixed + [i for g in sorted(counts) for i in groups[g]]
        fingerprints = {}
        for k, (base, stats) in contrib.items():
            v = list(base)
            for g, mul in counts.items():
                for j, add in enumerate(stats[g]):
                    v[j] += mul * add
            vectors[k] = tuple(v)
            fingerprints[k] = bytes(useful[k][i] for i in live_indices)
        # IDs remain separate even when their paths coincide, for frozen tie-breaking.
        _, winners, why, ranks = _shadow_select({k: vectors[v] for k, v in aliases.items()},
                                                {k: fingerprints[v] for k, v in aliases.items()},
                                                track_ranks=track_ranks)
        return why or "selected", winners, ranks
    tally = Counter(); frequencies = [Counter(), Counter()]
    spill = Counter(); loo_reasons = Counter()
    rng = random.Random(seed)
    for _ in range(replicates):
        why, pair, _ = select_draw(rng.choices(refgroups, k=len(refgroups)))
        tally[why] += 1
        for i, k in enumerate(pair):
            frequencies[i][k] += 1
    base_why, base_pair, _ = select_draw(refgroups)
    private = []
    rank_counts = [Counter() for _ in base_pair]
    for g in refgroups:
        why, pair, ranks = select_draw([v for v in refgroups if v != g], track_ranks=base_pair)
        if base_pair and not ranks:
            ranks = [None] * len(base_pair)
        for i, rank in enumerate(ranks):
            rank_counts[i][str(rank) if rank is not None else "unranked"] += 1
        loo_reasons[why] += 1
        if (why, pair) != (base_why, base_pair):
            spill["different_decision_or_winners"] += 1
        private.append({"omitted_group": g, "status": why, "priorities": pair,
                        "rank_of_full_sample_choices": ranks})
    return {
        "replicates": replicates, "seed": seed, "reference_groups": len(refgroups),
        "nonreference_articles_held_fixed": len(fixed),
        "bootstrap_status": dict(tally), "missing_risk_draws": tally["missing_risk_denominator"],
        "risk_complete_draws": replicates - tally["missing_risk_denominator"],
        "priority_selection_counts": [dict(c) for c in frequencies],
        "leave_one_group_out": {"n": len(refgroups), "status": dict(loo_reasons),
                               "changes": spill["different_decision_or_winners"],
                               "full_sample_winner_rank_counts": [dict(v) for v in rank_counts]},
    }, private


def _paired(articles, refs, base, candidate):
    recovered = {k: [] for k in RISK_KEYS}; new = {k: [] for k in RISK_KEYS}
    for a, bp, cp in zip(articles, base, candidate):
        risk = _risk(refs.get(a["case_id"]))
        if risk is None:
            continue
        undesired = "preview" if risk == 0 else "none"
        if bp[0] == undesired and cp[0] != undesired:
            recovered[RISK_KEYS[risk]].append(a["case_id"])
        elif cp[0] == undesired and bp[0] != undesired:
            new[RISK_KEYS[risk]].append(a["case_id"])
    return {"recovered": recovered, "new": new}


def _official(articles, refs, policies, supplied, replicates, seed):
    index = {r["case_id"]: r for r in articles}
    supplied = _indexed(supplied or [])
    if set(supplied) - set(refs):
        raise ValueError("official_row_outside_reference")
    aligned = []; unbound = Counter()
    for key, ref in refs.items():
        if key not in supplied:
            unbound["no_current_action_record"] += 1
            continue
        row, obs = supplied[key], index[key]
        if any(row[k] != ref[k] for k in ("version", "group", "y", "istar")):
            raise ValueError("official_row_article_or_reference_mismatch")
        h = obs.get("output_sha256")
        if (not isinstance(h, str) or not re.fullmatch("[0-9a-f]{64}", h) or
                row.get("c5_output_sha256") != h):
            unbound["unbound_current_output"] += 1
            continue
        if (row["signals"] != obs["signals"] or row["rights"] != obs["rights"]):
            raise ValueError("official_row_signals_or_evidence_mismatch")
        expected = obs["evidence_ok"]
        if expected is None:
            # No candidate requests an evidence-dependent branch for this article.
            # The placeholder is never read by replay on any of the registered routes.
            if any(route(obs["signals"], p["thresholds"]) == "preview" for p in policies):
                raise ValueError("missing_required_evidence")
            expected = False
        if row["evidence_ok"] is not expected:
            raise ValueError("official_row_signals_or_evidence_mismatch")
        validate_rows([row])
        aligned.append(row)
    out = {"current_action_bound_n": len(aligned), "early_route_only_n": len(refs) - len(aligned),
           "unbound_reasons": dict(unbound), "budgets_minutes_estimated": list(BUDGETS),
           "calculated": False, "human_stopwatch_capacity_measured": False}
    if not refs or len(aligned) != len(refs):
        return out, []
    windows = {r["window"] for r in aligned}
    if len(windows) != 1:
        raise ValueError("cannot_allocate_one_budget_to_multiple_windows")
    reports = {}
    for budget in BUDGETS:
        r = choose(aligned, policies, {next(iter(windows)): budget})
        reports[f"{budget:.2f}"] = {
            "human": r["human"]["m"], "frontier": r["frontier"], "fp_first": r["fp_first"],
            "high_first": r["high_first"], "policies": [
                {"id": x["id"], "m": x["m"], "excluded": x["excluded"]} for x in r["results"]]}
    base = reports[f"{BUDGETS[0]:.2f}"]
    groups = defaultdict(list)
    for row in aligned:
        groups[row["group"]].append(row)
    group_ids = sorted(groups)
    budget = {next(iter(windows)): BUDGETS[0]}
    rng = random.Random(seed)
    def official_draw(ids):
        sample = [dict(r, case_id=f"{i}/{r['case_id']}") for i, g in enumerate(ids) for r in groups[g]]
        if {_risk(r) for r in sample} != {0, 1, 2}:
            return "missing_risk_denominator", []
        report = choose(sample, policies, budget)
        pair = [report["fp_first"], report["high_first"]]
        return ("selected", pair) if all(pair) else ("no_eligible_policy", [])
    draws = Counter(); frequency = [Counter(), Counter()]
    for _ in range(replicates):
        status, pair = official_draw(rng.choices(group_ids, k=len(group_ids)))
        draws[status] += 1
        for i, k in enumerate(pair):
            frequency[i][k] += 1
    original = official_draw(group_ids)
    loo = [official_draw([other for other in group_ids if other != g]) for g in group_ids]
    out.update(calculated=True, by_budget=reports, stability={
        "replicates": replicates, "seed": seed, "bootstrap_status": dict(draws),
        "missing_risk_draws": draws["missing_risk_denominator"],
        "risk_complete_draws": replicates - draws["missing_risk_denominator"],
        "priority_selection_counts": [dict(c) for c in frequency],
        "leave_one_group_out": {"n": len(loo), "changes": sum(x != original for x in loo),
                               "status": dict(Counter(x[0] for x in loo))}})
    return out, [p for p in (base["fp_first"], base["high_first"]) if p]


def select(rows, references, *, official_rows=None, seed=SEED, replicates=300, strict=True):
    """Return (public report, restricted per-case records). Never use seal rows here."""
    articles, refs = _prepare(rows, references)
    denom = [sum(_risk(r) == i for r in refs.values()) for i in range(3)]
    if strict and (len(articles), len({a["group"] for a in articles}), len(refs), denom) != (300, 300, 30, [16, 10, 4]):
        raise ValueError("selection_denominators_do_not_match_registered_cohort")
    policies = policy_grid()
    by_id = {p["id"]: p for p in policies}
    paths = _replay(articles, policies)
    baseline = paths["P01"]
    reports = {}; private_patterns = {}; paired_cases = {}; pattern_ids = {}
    signatures = {}; vectors = {}
    for k, candidate in paths.items():
        tag = digest(candidate)
        if tag not in private_patterns:
            private_patterns[tag] = list(candidate)
            paired_cases[tag] = _paired(articles, refs, baseline, candidate)
        pattern_ids[k] = tag
        r = _summarize(articles, candidate, refs)
        same = sum(left == right for left, right in zip(baseline, candidate))
        r["changed_initial_vs_p01"] = sum(b[0] != c[0] for b, c in zip(baseline, candidate))
        r["changed_final_vs_p01"] = sum(b[2] != c[2] for b, c in zip(baseline, candidate))
        r["changed_full_path_vs_p01"] = len(articles) - same
        r["vs_p01"] = {way: {risk: len(ids) for risk, ids in parts.items()}
                       for way, parts in paired_cases[tag].items()}
        r["pattern_sha256"] = tag
        reports[k] = r
        vectors[k] = (*r["shadow_vector"], r["after_gate"]["unavailable"], r["savings_excluding_unavailable"])
        signatures[k] = bytes(_useful(p[2]) for p in candidate)
    frontier, priority, why, _ = _shadow_select(vectors, signatures, min(denom) > 0)
    formal, official_priority = _official(articles, refs, policies, official_rows, replicates, seed)
    all_review = len(set(paths.values())) == 1 and all(p[0] == "review" for p in baseline)
    if all_review:
        status = "human_review_all"
        frozen = [HUMAN_ALL["id"]]
    elif official_priority:
        status = "policy_candidate"
        frozen = list(dict.fromkeys(official_priority))
    elif priority:
        status = "shadow_candidate"
        frozen = list(dict.fromkeys(priority))
    else:
        status = "human_review_all"
        frozen = [HUMAN_ALL["id"]]
    stability, private_loo = _stability(articles, refs, paths, replicates, seed)
    groups = defaultdict(list)
    for k, tag in pattern_ids.items():
        groups[tag].append(k)
    full_review = _summarize(articles, tuple(_path(a, HUMAN_ALL) for a in articles), refs)
    public = {
        "schema": "pareto-294-selection-v1",
        "scope_statement": "사전 지정한 294개 조합 내에서 선정",
        "policy_settings_count": len(policies), "grid_sha256": digest(policies),
        "articles": len(articles), "article_groups": len({r["group"] for r in articles}),
        "independent_reference_n": len(refs), "reference_strata": dict(zip(("normal","high","low"), denom)),
        "pattern_count": len(groups), "patterns": dict(groups),
        "controls": list(CONTROLS), "baseline": full_review, "policies": reports,
        "official": formal, "shadow_frontier": sorted(_vectors({k: v[:4] for k, v in vectors.items()})),
        "shadow_eligible_frontier": frontier, "shadow_priority_ids": priority,
        "shadow_ineligible_reason": why, "shadow_stability": stability,
        "official_priority_ids": official_priority, "decision": status,
        "all_configurations_request_review_for_every_article": all_review,
        "frozen_policies": [HUMAN_ALL if k == HUMAN_ALL["id"] else by_id[k] for k in frozen],
        "actual_reader_outcomes_measured": False, "external_automatic_release_approved": False,
        "technical_unavailability_used_as_shadow_u": True,
        "human_unresolved_queue_measured": False,
    }
    private = {
        "sorted_article_ids": [a["case_id"] for a in articles],
        "articles": [{k: a.get(k) for k in ("case_id", "group", "version", "signals", "rights",
                                             "evidence_evaluated", "evidence_ok", "evidence_reason", "gate_reached")}
                     for a in articles],
        "path_columns": ["initial", "technical_check", "after_gate"],
        "path_by_pattern": private_patterns, "policy_patterns": pattern_ids,
        "reference_pairs_by_pattern": paired_cases, "leave_one_group_out": private_loo,
    }
    return public, private


def verify_sealed(rows, frozen_policies, selection=None, *, strict=True):
    """Numerical comparison of supplied rows. The sealed entry point verifies their receipts first."""
    articles, _ = _prepare(rows, [])
    if any(any(k in r for k in ("y", "istar", "c5", "human")) for r in articles):
        raise ValueError("sealed_route_input_contains_joined_reference")
    if strict and (len(articles) != 300 or len({a["group"] for a in articles}) != 300):
        raise ValueError("invalid_sealed_cohort")
    if not frozen_policies or len(frozen_policies) > 2:
        raise ValueError("expected_one_or_two_frozen_policies")
    registered = {p["id"]: p for p in [*policy_grid(), HUMAN_ALL]}
    if (len({p["id"] for p in frozen_policies}) != len(frozen_policies) or
            any(p != registered.get(p["id"]) for p in frozen_policies) or
            (len(frozen_policies) > 1 and HUMAN_ALL["id"] in {p["id"] for p in frozen_policies})):
        raise ValueError("frozen_policy_not_as_registered")
    if selection is not None and selection["frozen_policies"] != frozen_policies:
        raise ValueError("frozen_policy_differs_from_selection")
    paths = _replay(articles, frozen_policies)
    reports = {}; comparisons = {}
    for k, pa in paths.items():
        r = _summarize(articles, pa, {})
        for f in ("risk", "shadow_vector", "normal_preparation_after_gate", "normal_preparation_gate"):
            r.pop(f)
        reports[k] = r
        if selection is not None:
            prior = selection["baseline"] if k == HUMAN_ALL["id"] else selection["policies"][k]
            deltas = {stage: r["initial"][stage] - prior["initial"][stage] for stage in ("none", "review", "preview")}
            deltas["technical_hold"] = r["gate"]["held"] - prior["gate"]["held"]
            deltas["stopped_before_gate"] = r["gate"]["not_reached"] - prior["gate"]["not_reached"]
            comparisons[k] = {
                "selection_n": prior["n"], "sealed_n": r["n"],
                "initial_and_gate_count_changes": deltas,
                "selection_review_n": prior["final_review_requests"], "sealed_review_n": r["final_review_requests"],
                "selection_review_per_100": prior["review_requests_per_100"], "sealed_review_per_100": r["review_requests_per_100"],
                "selection_savings_excluding_unavailable": prior["savings_excluding_unavailable"],
                "sealed_savings_excluding_unavailable": r["savings_excluding_unavailable"],
                "gross_review_saving_observed_again": (r["requests_saved_vs_human_all"] > 0
                    if prior["requests_saved_vs_human_all"] > 0 else None),
            }
    keys = list(paths)
    different = ([i for i, (a, b) in enumerate(zip(paths[keys[0]], paths[keys[1]])) if a != b]
                 if len(keys) == 2 else None)
    return {
        "schema": "pareto-294-sealed-route-validation-v1", "n": len(articles),
        "frozen_policies": frozen_policies, "policies": reports, "vs_selection": comparisons,
        "difference_between_frozen_paths": None if different is None else len(different),
        "p01_executed": "P01" in reports,
        "human_reference_n": 0, "human_risk_rates": None,
        "actual_reader_outcomes_measured": False, "external_automatic_release_approved": False,
    }, {
        "sorted_article_ids": [r["case_id"] for r in articles], "paths": paths,
        "differing_cases": None if different is None else [articles[i]["case_id"] for i in different],
    }


if __name__ == "__main__":
    import argparse
    from clue.core import canonical, rows as read_rows

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("selection", "sealed"))
    parser.add_argument("--rows", type=Path, required=True)
    parser.add_argument("--groups", type=Path, help="private versioned original-group JSONL if absent from scores")
    parser.add_argument("--references", type=Path)
    parser.add_argument("--official-rows", type=Path)
    parser.add_argument("--selection-public", type=Path)
    parser.add_argument("--frozen-policies", type=Path)
    for field in ("observation-receipt", "run-receipt", "completion", "second-freeze"):
        parser.add_argument("--" + field, type=Path)
    parser.add_argument("--out", type=Path, required=True, help="new private directory")
    args = parser.parse_args()
    sealed_args = (args.observation_receipt, args.run_receipt, args.completion, args.second_freeze,
                   args.frozen_policies, args.selection_public)
    if args.phase == "selection" and (not args.references or any(sealed_args)):
        parser.error("selection requires --references and no frozen or sealed parameters")
    if args.phase == "sealed" and (not all(sealed_args) or args.groups or args.references or args.official_rows):
        parser.error("sealed requires observation, run, completion and freeze receipts, frozen policies and selection output; no external group or reference rows")
    reference_sha256 = None
    if args.phase == "selection":
        data, observations_sha256 = read_hashed_rows(args.rows)
        if args.groups:
            data = join_groups(data, read_rows(args.groups))
        references, reference_sha256 = read_hashed_rows(args.references)
        public, private = select(data, references,
                                 official_rows=list(read_rows(args.official_rows)) if args.official_rows else None)
    else:
        public, private, observations_sha256 = sealed_files(args.rows, *sealed_args)
    public["lineage"] = {"observations_sha256": observations_sha256, "reference_sha256": reference_sha256}
    args.out.mkdir(parents=True, exist_ok=False, mode=0o700)
    for filename, content in (("public.json", public), ("private.json", private)):
        path = args.out / filename
        with path.open("x", encoding="utf-8") as f:
            f.write(canonical(content) + "\n")
        path.chmod(0o600)
