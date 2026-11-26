"""Policy comparison diagnostics. Every comparator keeps the same mandatory gates."""

from .core import digest
from .evaluation import choose, prior, replay, stability, validate_rows
from .policy import grid, route


def compare_suite(data, configuration):
    validate_rows(data)
    budget = configuration["budget"]
    policies = [
        {"id": "grid-" + digest(t)[:12], "thresholds": t}
        for t in grid(configuration["grid"])
    ]
    if configuration.get("fixed"):
        policies.append({"id": "fixed", "thresholds": configuration["fixed"]})
    result = choose(data, policies, budget)
    weights = configuration["cost_weights"]
    if set(weights) != {"fp", "fnh", "fnl", "h"} or any(
        v < 0 for v in weights.values()
    ):
        raise ValueError("invalid_comparison_costs")
    viable = [r for r in result["results"] if not r["excluded"] and r["id"] != "fixed"]
    cost = (
        min(
            viable,
            key=lambda r: (sum(r["m"][k] * v for k, v in weights.items()), r["id"]),
        )
        if viable
        else None
    )
    result["cost_comparator"] = cost["id"] if cost else None
    result["bootstrap"] = stability(
        data, policies, budget, configuration["replicates"], configuration["seed"]
    )
    result["sensitivity"] = {}
    for pi in (0.5, 0.2, 0.1):
        projected = []
        for r in data:
            s = r["signals"]
            p = prior(s["p"], pi) if s["p"] is not None else None
            alt = prior(s["alt"], pi) if s.get("alt") is not None else None
            flags = [f for f in s["flags"] if f != "TRG-11"]
            if p is None or alt is None or abs(p - alt) >= 0.4:
                flags.append("TRG-11")
            s = dict(s, p=p, alt=alt, flags=flags)
            projected.append(dict(r, signals=s))
        report = choose(projected, policies, budget)
        policy = next(
            (r for r in report["results"] if r["id"] == report["fp_first"]), None
        )
        # Conditional class rates, reweighted for an assumed prevalence; no claim of new independent data.
        weights_by_class = {}
        if policy:
            n = policy["m"]["normal"]
            p = policy["m"]["high"] + policy["m"]["low"]
            weights_by_class = {
                "weighted_fp": (1 - pi) * policy["m"]["fp"] / n if n else None,
                "weighted_fn": pi * (policy["m"]["fnh"] + policy["m"]["fnl"]) / p
                if p
                else None,
            }
        result["sensitivity"][str(pi)] = {
            "fp_first": report["fp_first"],
            "high_first": report["high_first"],
            **weights_by_class,
        }
    return result


def environment_replay(blocks, initial, alternative, budget):
    """Chronological scenario, not an approval. No labels enter routing or stop detection."""
    seen = set()
    prev = None
    for tag in ("A", "B", "C"):
        block = blocks[tag]
        validate_rows(block)
        times = [r["arrival"] for r in block]
        groups = {r["group"] for r in block}
        if groups & seen or (prev is not None and min(times) <= prev):
            raise ValueError("environment_group_or_time_leakage")
        if any(r["label_available"] < r["arrival"] for r in block):
            raise ValueError("invalid_label_time")
        seen |= groups
        prev = max(times)
    result = {}
    frozen = None
    stopped = {name: False for name in ("fixed", "monitor_stop", "reselect_shadow")}
    for tag in ("A", "B", "C"):
        sample = blocks[tag]
        cut = max(r["arrival"] for r in sample)
        eligible = [r for r in sample if r["label_available"] <= cut]
        # A and B use initial policy across arms. The stop affects all arms. A challenger
        # cannot replace the action policy in C without fresh independent approval.
        arms = {}
        for name in ("fixed", "monitor_stop", "reselect_shadow"):
            path = []
            for r in sorted(sample, key=lambda r: (r["arrival"], r["case_id"])):
                if r.get("injected_stop"):
                    stopped[name] = True
                gated = (
                    "held"
                    if stopped[name]
                    else route(r["signals"], initial["thresholds"])
                )
                path.append([r["case_id"], gated])
            arms[name] = {"actions": path, "served_by_challenger": 0}
        if tag == "B" and eligible:
            compare = choose(eligible, [initial, alternative], budget)
            frozen = compare["fp_first"]
            arms["reselect_shadow"]["candidate"] = frozen
            arms["reselect_shadow"]["frozen_before_C"] = digest(
                [frozen, sorted(r["group"] for r in eligible)]
            )
        if tag == "C" and frozen:
            chosen = initial if frozen == initial["id"] else alternative
            if eligible:
                arms["reselect_shadow"]["independent_shadow"] = replay(
                    eligible, chosen["thresholds"], budget
                )["m"]
        result[tag] = {
            "n": len(sample),
            "labeled_by_cutoff": len(eligible),
            "arms": arms,
        }
    return result
