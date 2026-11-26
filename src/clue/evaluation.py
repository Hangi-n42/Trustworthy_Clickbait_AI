"""Offline comparison on the same cases, budget and deadline; no live authority."""

import math
import random
from collections import Counter, defaultdict
from pathlib import Path
from .core import canonical, digest
from .policy import probability, route, validate_thresholds


def metrics(points, bins=10):
    if not points:
        return {"n": 0, "auroc": None, "brier": None, "ece": None, "bins": []}
    buckets = defaultdict(list)
    for p, y in points:
        if not probability(p) or y not in (0, 1):
            raise ValueError("invalid_metric_row")
        buckets[min(bins - 1, int(p * bins))].append((p, y))
    table = [
        {
            "bin": b,
            "n": len(a),
            "p": sum(p for p, y in a) / len(a),
            "y": sum(y for p, y in a) / len(a),
        }
        for b, a in sorted(buckets.items())
    ]
    positives = [p for p, y in points if y]
    negatives = [p for p, y in points if not y]
    auc = (
        sum((a > b) + 0.5 * (a == b) for a in positives for b in negatives)
        / (len(positives) * len(negatives))
        if positives and negatives
        else None
    )
    return {
        "n": len(points),
        "auroc": auc,
        "brier": sum((p - y) ** 2 for p, y in points) / len(points),
        "ece": sum(b["n"] * abs(b["p"] - b["y"]) for b in table) / len(points),
        "bins": table,
    }


def cp(k, n, alpha, upper):
    if not n:
        return None
    if not 0 <= k <= n or not 0 < alpha < 1:
        raise ValueError("invalid_binomial")
    if upper and k == n:
        return 1.0
    if not upper:
        return 1.0 - cp(n - k, n, alpha, True)

    def cdf(p):
        terms = [
            math.lgamma(n + 1)
            - math.lgamma(j + 1)
            - math.lgamma(n - j + 1)
            + j * math.log(p)
            + (n - j) * math.log1p(-p)
            for j in range(k + 1)
        ]
        m = max(terms)
        return math.exp(m) * sum(math.exp(x - m) for x in terms)

    lo, hi = 0.0, 1.0
    for _ in range(55):
        p = (lo + hi) / 2
        if p <= 0 or p >= 1:
            break
        if cdf(p) > alpha:
            lo = p
        else:
            hi = p
    return (lo + hi) / 2


def prior(p, pi, base=0.5):
    if not probability(p) or not 0 < pi < 1 or not 0 < base < 1:
        raise ValueError("invalid_prior")
    a = p * pi / base
    b = (1 - p) * (1 - pi) / (1 - base)
    return a / (a + b)


def validate_rows(rows):
    if not rows or len(set(r["case_id"] for r in rows)) != len(rows):
        raise ValueError("missing_or_duplicate_rows")
    for r in rows:
        if (
            not isinstance(r["group"], str)
            or not r["group"]
            or type(r["y"]) != int
            or r["y"] not in (0, 1)
            or r["istar"] not in (1, 2, 3)
        ):
            raise ValueError("missing_independent_reference")
        if (
            not r["window"]
            or not isinstance(r["human"], dict)
            or not isinstance(r["c5"], dict)
        ):
            raise ValueError("human_reference_unavailable")
        provenance = r["provenance"]
        if (
            not all(
                isinstance(provenance.get(x), str) and provenance[x].strip()
                for x in ("y_source", "h_actor", "c5_actor")
            )
            or not all(
                provenance.get(x) is True
                for x in ("h_blind", "c5_locked_before_ai", "source_independent")
            )
            or provenance["h_actor"] == provenance["c5_actor"]
        ):
            raise ValueError("independent_h_c5_required")
        for field in ("human", "c5"):
            if (
                r[field]["action"] not in ("preview", "none", "held", "unavailable")
                or type(r[field]["minutes"]) not in (int, float)
                or not math.isfinite(r[field]["minutes"])
                or r[field]["minutes"] < 0
            ):
                raise ValueError("invalid_human_record")
        if any(type(r.get(x)) != bool for x in ("evidence_ok", "rights", "p2_only")):
            raise ValueError("missing_evidence_conditions")
        if (
            any(
                type(r.get(x)) not in (float, int)
                or not math.isfinite(r[x])
                or r[x] < 0
                for x in ("arrival", "deadline", "audit_minutes")
            )
            or r["deadline"] < r["arrival"]
        ):
            raise ValueError("missing_timing")
        for field in ("human", "c5"):
            if (
                not isinstance(r[field]["history"], list)
                or type(r[field]["valid"]) != bool
                or not math.isfinite(r[field]["finished"])
            ):
                raise ValueError("invalid_outcome_history")


def summarize(rows, actions, requested):
    metric = dict(
        fp=0,
        fnh=0,
        fnl=0,
        h=sum(requested.values()),
        u=0,
        valid_p1=0,
        normal=0,
        high=0,
        low=0,
    )
    errors = {}
    kpi = Counter()
    for r, a in zip(rows, actions):
        ontime = a["finished"] <= r["deadline"]
        valid = ontime and a["action"] == "preview" and a["valid"]
        had = any(t <= r["deadline"] for t in a["history"]) or (
            ontime and a["action"] == "preview"
        )
        metric["u"] += int(not ontime or a["action"] in ("held", "unavailable"))
        if r["p2_only"]:
            continue
        group = "fp" if not r["y"] else "fnh" if r["istar"] >= 2 else "fnl"
        bad = had if group == "fp" else not valid
        metric[group] += int(bad)
        metric[{"fp": "normal", "fnh": "high", "fnl": "low"}[group]] += 1
        metric["valid_p1"] += int(r["y"] and valid)
        errors[r["case_id"]] = (group, int(bad))
        if a.get("auto"):
            act = a["action"]
            kpi["auto_" + act] += 1
            kpi["auto_preview_normal"] += int(act == "preview" and not r["y"])
            kpi["auto_none_p1"] += int(act == "none" and r["y"])
            kpi["auto_none_high_p1"] += int(
                act == "none" and group == "fnh" and not valid
            )
        if r["istar"] == 3 and (a.get("candidate") or had):
            kpi["i3_candidates"] += 1
            if had:
                if a.get("valid_preapproval") is None:
                    kpi["approval_unknown"] += 1
                elif not a["valid_preapproval"]:
                    kpi["missing_i3_approval"] += 1
    return {
        "m": metric,
        "errors": errors,
        "kpi": dict(kpi),
        "requested": dict(requested),
        "actions": {r["case_id"]: a["action"] for r, a in zip(rows, actions)},
    }


def replay(rows, t, budget):
    requested = Counter()
    used = Counter()
    actions = []
    for r in rows:
        w = r["window"]
        target = route(r["signals"], t)
        requested[w] += r["audit_minutes"]
        used[w] += r["audit_minutes"]
        if target == "preview" and (not r["evidence_ok"] or not r["rights"]):
            target = "review" if r["signals"]["impact"] != 1 else "unavailable"
        if target == "review":
            z = r["c5"]
            requested[w] += z["minutes"]
            used[w] += z["minutes"]
            if used[w] <= budget.get(w, 0) and (
                z["action"] != "preview" or (r["rights"] and z["valid"])
            ):
                actions.append(dict(z, auto=False, candidate=True))
                continue
            target = "held"
        auto = target in ("preview", "none")
        actions.append(
            {
                "action": target,
                "valid": target == "preview",
                "history": [],
                "finished": r["arrival"],
                "auto": auto,
                "candidate": target == "preview",
                "valid_preapproval": False,
            }
        )
    return summarize(rows, actions, requested)


OBJECTIVES = ("fp", "fnh", "fnl", "h")


def frontier(results):
    # Equal metric vectors are preserved until U and frozen ID break the tie.
    vectors = {tuple(x["m"][k] for k in OBJECTIVES) for x in results}
    ordered = sorted(vectors)
    kept = []
    for v in ordered:
        if not any(all(a <= b for a, b in zip(u, v)) for u in kept):
            kept.append(v)
    return [r for r in results if tuple(r["m"][k] for k in OBJECTIVES) in set(kept)]


def choose(rows, policies, budget):
    validate_rows(rows)
    if not budget or any(
        type(v) not in (int, float) or not math.isfinite(v) or v < 0
        for v in budget.values()
    ):
        raise ValueError("invalid_budget")
    if not policies or len({x["id"] for x in policies}) != len(policies):
        raise ValueError("duplicate_or_empty_policy_ids")
    ordered = sorted(rows, key=lambda r: (r["arrival"], r["case_id"]))
    human_work = Counter()
    for r in ordered:
        human_work[r["window"]] += r["human"]["minutes"]
    human = summarize(ordered, [r["human"] for r in ordered], human_work)
    results = []
    for p in policies:
        validate_thresholds(p["thresholds"])
        r = replay(ordered, p["thresholds"], budget)
        r.update(id=p["id"], thresholds=p["thresholds"])
        m = r["m"]
        reasons = []
        if any(v > budget.get(k, 0) for k, v in r["requested"].items()):
            reasons.append("capacity")
        if any(m[k] > human["m"][k] for k in ("fp", "fnh", "fnl", "u")):
            reasons.append("human_deterioration")
        if min(m["normal"], m["high"], m["low"]) == 0:
            reasons.append("missing_risk_denominator")
        if not m["valid_p1"]:
            reasons.append("zero_valid_p1")
        r["excluded"] = reasons
        results.append(r)
    viable = frontier([r for r in results if not r["excluded"]])
    winners = []
    for keys in (OBJECTIVES, ("fnh", "fp", "fnl", "h")):
        winners.append(
            min(
                viable, key=lambda r: (*(r["m"][k] for k in keys), r["m"]["u"], r["id"])
            )
            if viable
            else None
        )
    discordant = (
        []
        if not all(winners)
        else [
            k for k, v in winners[0]["actions"].items() if winners[1]["actions"][k] != v
        ]
    )
    return {
        "human": human,
        "results": results,
        "frontier": [r["id"] for r in viable],
        "unconstrained_frontier": [r["id"] for r in frontier(results)],
        "fp_first": winners[0]["id"] if winners[0] else None,
        "high_first": winners[1]["id"] if winners[1] else None,
        "different_cases": discordant,
    }


def stability(rows, policies, budget, n, seed):
    validate_rows(rows)
    rng = random.Random(seed)
    groups = defaultdict(list)
    for r in rows:
        groups[r["group"]].append(r)
    keys = sorted(groups)
    counts = Counter()
    for _ in range(n):
        sample = []
        for j, g in enumerate(rng.choices(keys, k=len(keys))):
            sample.extend(dict(r, case_id=f"{j}/{r['case_id']}") for r in groups[g])
        result = choose(sample, policies, budget)
        counts[str((result["fp_first"], result["high_first"]))] += 1
    return {"replicates": n, "seed": seed, "selection_counts": dict(counts)}


def paired(policy, human, groups, scope_count=1):
    groups = list(groups)
    if len({r["group"] for r in groups}) != len(groups):
        raise ValueError("one_frozen_representative_per_group")
    out = {}
    for category in ("fp", "fnh", "fnl"):
        a = b = n = 0
        for r in groups:
            k = r["case_id"]
            pc, pe = policy["errors"][k]
            hc, he = human["errors"][k]
            if pc != hc:
                raise ValueError("reference_mismatch")
            if pc != category:
                continue
            n += 1
            a += pe > he
            b += he > pe
        alpha = 0.05 / (6 * scope_count)
        out[category] = {
            "n": n,
            "policy_only": a,
            "human_only": b,
            "upper": cp(a, n, alpha, True) - cp(b, n, alpha, False) if n else None,
        }
    return out


def freeze(path, record):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as f:
        f.write(canonical({"sha256": digest(record), "record": record}) + "\n")


def seal_inputs(rows):
    """Only pre-outcome identity and timing, so the team can freeze before inference."""
    return digest(
        sorted(
            (
                [
                    r["case_id"],
                    r["version"],
                    r["group"],
                    r["window"],
                    r["arrival"],
                    r["deadline"],
                ]
                for r in rows
            ),
            key=lambda x: x[0],
        )
    )


def seal_reference(rows):
    """Keeper computes separately; the inference worker only gets the digest."""
    return digest(
        sorted(
            (
                [r["case_id"], r["version"], r["y"], r["istar"], r["p2_only"]]
                for r in rows
            ),
            key=lambda x: x[0],
        )
    )


def sealed(vault, first, second, rows, policies, budget):
    for f in (first, second):
        if digest(f["record"]) != f["sha256"]:
            raise ValueError("freeze_hash_mismatch")
    one, two = first["record"], second["record"]
    if (
        not two.get("scopes")
        or len(set(two["scopes"])) != len(two["scopes"])
        or any(type(i) != int or i not in (1, 2, 3) for i in two["scopes"])
    ):
        raise ValueError("invalid_scope")
    if not first["record"].get("protocol") or not two.get("crt"):
        raise ValueError("missing_frozen_protocol")
    if (
        two["first"] != first["sha256"]
        or two["inputs"] != seal_inputs(rows)
        or one.get("reference_digest") != seal_reference(rows)
        or not two.get("run_fingerprint")
        or any(r.get("run_fingerprint") != two["run_fingerprint"] for r in rows)
        or two["policies"] != digest(policies)
        or one["budget"] != budget
    ):
        raise ValueError("frozen_inputs_mismatch")
    if set(r["group"] for r in rows) & set(one["exposed_groups"]):
        raise ValueError("sealed_group_exposure")
    ids = [two["candidate"], two["comparator"]]
    if set(ids) != {p["id"] for p in policies}:
        raise ValueError("candidate_comparator_mismatch")
    validate_rows(rows)
    if len({r["group"] for r in rows}) != len(rows):
        raise ValueError("frozen_group_representatives_required")
    fingerprint = digest(sorted(r["group"] for r in rows))
    vault = Path(vault)
    import sqlite3

    vault.mkdir(parents=True, exist_ok=True)
    guard = sqlite3.connect(vault / "group_use.sqlite")
    try:
        with guard:
            guard.execute(
                "CREATE TABLE IF NOT EXISTS used(g TEXT PRIMARY KEY,freeze TEXT)"
            )
            guard.executemany(
                "INSERT INTO used VALUES(?,?)",
                [(r["group"], second["sha256"]) for r in rows],
            )
    except sqlite3.IntegrityError as exc:
        raise ValueError("sealed_group_already_consumed") from exc
    finally:
        guard.close()
    freeze(
        vault / (fingerprint + ".consumed"),
        {"first": first["sha256"], "second": second["sha256"]},
    )
    data = choose(rows, policies, budget)
    winner = next(r for r in data["results"] if r["id"] == ids[0])
    representatives = [r for r in rows if not r["p2_only"]]
    bounds = paired(winner, data["human"], representatives, len(two["scopes"]))
    result = {
        "mode": "sealed",
        "candidate": ids[0],
        "crt": two["crt"],
        "scopes": two["scopes"],
        "bounds": bounds,
        "candidate_exclusions": winner["excluded"],
        "u": winner["m"]["u"],
        "human_u": data["human"]["m"]["u"],
        "second": second["sha256"],
        "comparison": data,
    }
    freeze(vault / (fingerprint + ".result.json"), result)
    return result


def verify_release(w, crt, simulated, scopes):
    if not w or not isinstance(w, dict):
        return False
    if simulated:
        return w == {
            "mode": "injected",
            "crt": digest(crt),
            "scopes": sorted(set(scopes)),
        }
    if set(w) != {"sealed", "oversight", "signed_record"} or not w["signed_record"]:
        return False
    seal = w["sealed"]
    z = w["oversight"]
    try:
        b = seal["bounds"]
        return (
            seal["mode"] == "sealed"
            and seal["crt"] == digest(crt)
            and seal["scopes"] == sorted(set(scopes))
            and not seal["candidate_exclusions"]
            and seal["u"] <= seal["human_u"]
            and all(
                b[k]["n"] > 0 and b[k]["upper"] is not None and b[k]["upper"] <= 0
                for k in ("fp", "fnh", "fnl")
            )
            and z["n"] >= 30
            and 0 <= z["ece"] <= 0.05
            and 0 <= z["conflicts"] / z["n"] <= 0.1
            and z["severe"] == 0
            and z["seed_total"] > 0
            and z["seed_found"] == z["seed_total"]
            and all(
                z.get(k)
                for k in (
                    "capacity_record",
                    "audit_record",
                    "recovery_record",
                    "scope_evidence",
                )
            )
        )
    except (KeyError, TypeError, ZeroDivisionError):
        return False
