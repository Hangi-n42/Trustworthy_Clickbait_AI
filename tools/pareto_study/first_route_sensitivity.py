"""Post-hoc selection-only replay of initial routes with the global repeat flag separated."""
import argparse
import json
from collections import Counter
from pathlib import Path

from clue.core import read_json
from clue.policy import route
from tools.pareto_study.analyze import read_hashed_rows
from tools.pareto_study.observations import new_file
from tools.pareto_study.policies import CONTROLS, policy_grid


def first_routes(lock_path, observation_path, reference_path):
    lock = read_json(lock_path)
    articles, observations_sha = read_hashed_rows(observation_path)
    references, refs_sha = read_hashed_rows(reference_path)
    if (lock.get("decision") != "human_review_all" or lock.get("policy_ids") != ["HUMAN_ALL"]
            or observations_sha != lock.get("observations_sha256") or refs_sha != lock.get("selection_reference_sha256")
            or len(articles) != 300 or len(references) != 30):
        raise ValueError("requires_locked_selection_observations_and_references")

    refs = {r["case_id"]: r for r in references}
    reference_at = [(i, refs[r["case_id"]]) for i, r in enumerate(articles) if r["case_id"] in refs]
    if len(reference_at) != len(references) or any(articles[i]["version"] != ref["version"]
            or articles[i]["group"] != ref["group"] for i, ref in reference_at):
        raise ValueError("article_version_or_group_mismatch")
    strata = {k: [] for k in ("normal", "high", "low")}
    for i, ref in reference_at:
        risk = "normal" if not ref["y"] else "high" if ref["istar"] >= 2 else "low"
        strata[risk].append(i)
    signals = []
    for row in articles:
        s = row["signals"]
        if "repeated_failure" not in s["flags"]:
            raise ValueError("expected_observed_full_cohort_repeat_flag")
        signals.append({**s, "flags": [f for f in s["flags"] if f != "repeated_failure"]})
    reports, vectors, paths = {}, {}, {}
    for policy in policy_grid():
        key = policy["id"]
        path = tuple(route(s, policy["thresholds"]) for s in signals)
        counts = Counter(path)
        risks = {k: sum(path[i] == ("preview" if k == "normal" else "none") for i in indices)
                 for k, indices in strata.items()}
        vectors[key] = (risks["normal"], risks["high"], risks["low"], counts["review"])
        reports[key] = {"thresholds": policy["thresholds"], "initial": dict(counts), "initial_risks": risks}
        paths[key] = path
    winners = [min(vectors, key=lambda k: (*(vectors[k][i] for i in order), k))
               for order in ((0, 1, 2, 3), (1, 0, 2, 3))]
    return {"analysis": "post_hoc_initial_routes_only", "formal_selection_changed": False,
            "seal_tested": False, "fourth_fifth_stages_run": False, "final_review_load": None,
            "article_count": len(articles), "independent_reference_strata": {k: len(v) for k, v in strata.items()},
            "selection_observations_sha256": observations_sha, "selection_references_sha256": refs_sha,
            "other_forced_review_n": sum(bool(s["flags"]) for s in signals),
            "other_flags_nonexclusive": dict(Counter(f for s in signals for f in s["flags"])),
            "articles_changing_first_route_across_grid": sum(len(set(seq)) > 1 for seq in zip(*paths.values())),
            "first_path_patterns": len(set(paths.values())), "unique_thresholds": len(paths),
            "normal_first_prepare_range": [min(v[0] for v in vectors.values()), max(v[0] for v in vectors.values())],
            "priorities_using_initial_review_count": winners,
            "tie_count_at_priority_winner": [sum(v == vectors[k] for v in vectors.values()) for k in winners],
            "controls_and_top_policy": {k: reports[k] for k in dict.fromkeys([*CONTROLS, *winners])},
            "p01_transitions_to_top_policy": dict(Counter(f"{a}_to_{b}" for a,b in zip(paths["P01"], paths[winners[0]])))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("lock", "observations", "references", "out"):
        parser.add_argument("--"+key, type=Path, required=True)
    a = parser.parse_args()
    result = first_routes(a.lock, a.observations, a.references)
    new_file(a.out, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
