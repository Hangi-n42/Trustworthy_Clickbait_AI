"""Two deliberately conflicting synthetic policies, with one review minute each."""

import argparse
from pathlib import Path
from clue.core import digest, write_json
from clue.evaluation import choose, paired, stability
from clue.experiments import environment_replay


def exercise():
    policies = [
        {
            "id": "conservative_preview",
            "thresholds": {"low": [0.3, 0.2, 0.1], "high": [0.95, 0.95]},
        },
        {
            "id": "high_impact_first",
            "thresholds": {"low": [0.15, 0.1, 0.05], "high": [0.85, 0.90]},
        },
    ]
    cases = []
    for i, (p, grade, y, h, c5) in enumerate(
        [
            (0.90, 1, 0, "preview", "none"),
            (0.18, 2, 1, "none", "preview"),
            (0.99, 1, 1, "preview", "preview"),
            (0.02, 1, 0, "none", "none"),
        ]
    ):

        def result(action):
            return {
                "action": action,
                "minutes": 1,
                "valid": action == "preview" and bool(y),
                "finished": 5,
                "history": [],
            }

        cases.append(
            dict(
                case_id=f"FIX-{i}",
                version="1",
                group=f"G{i}",
                window="W",
                arrival=i,
                deadline=9,
                signals={"p": p, "alt": p, "flags": [], "impact": grade},
                y=y,
                istar=grade,
                evidence_ok=True,
                rights=True,
                p2_only=False,
                human=result(h),
                c5=result(c5),
                audit_minutes=0,
                provenance={
                    "y_source": "synthetic control specification",
                    "h_actor": "script-h",
                    "c5_actor": "script-c5",
                    "h_blind": True,
                    "c5_locked_before_ai": True,
                    "source_independent": True,
                },
            )
        )
    budget = {"W": 1}
    shared = choose(cases, policies, budget)
    if (
        shared["fp_first"] != policies[0]["id"]
        or shared["high_first"] != policies[1]["id"]
    ):
        raise AssertionError("lexicographic_priority_regression")
    blocks = {}
    for j, tag in enumerate("ABC"):
        offset = 20 * j
        blocks[tag] = [
            dict(
                r,
                case_id=tag + r["case_id"],
                group=tag + r["group"],
                arrival=r["arrival"] + offset,
                deadline=r["deadline"] + offset,
                label_available=r["arrival"] + offset + (20 if i == 3 else 0),
                c5=dict(r["c5"], finished=5 + offset),
                human=dict(r["human"], finished=5 + offset),
                injected_stop=(tag == "B" and i == 1),
            )
            for i, r in enumerate(cases)
        ]
    return {
        "mode": "injected synthetic outcomes, queue minutes and human roles",
        "input_hash": digest(cases),
        "budget_minutes": budget,
        "candidate": shared["fp_first"],
        "comparator": shared["high_first"],
        "different_cases": shared["different_cases"],
        "results": [{"policy": r["id"], **r["m"]} for r in shared["results"]],
        "bounds": paired(shared["results"][0], shared["human"], cases),
        "bootstrap": stability(cases, policies, budget, 100, 33),
        "chronological_simulation": environment_replay(blocks, *policies, budget),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, required=True)
    write_json(p.parse_args().out, exercise())
