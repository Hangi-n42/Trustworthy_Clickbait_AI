"""Shared offline and live routing. All thresholds belong to an immutable CRT."""

import itertools
import math
from .core import digest


def number(x):
    return type(x) in (float, int) and math.isfinite(x)


def probability(x):
    return number(x) and 0 <= x <= 1


def sigmoid(x):
    if x < 0:
        e = math.exp(x)
        return e / (1 + e)
    return 1 / (1 + math.exp(-x))


def logit(x):
    if not probability(x):
        raise ValueError("invalid_probability")
    x = max(1e-6, min(1 - 1e-6, x))
    return math.log(x / (1 - x))


def platt(points):
    """Regularized two-parameter logistic regression on calibration log-odds only."""
    if {y for _, y in points} != {0, 1}:
        raise ValueError("calibration_requires_both_classes")
    a, b = 1.0, 0.0
    for _ in range(80):
        ga, gb = 0.1 * (a - 1), 0.1 * b
        aa, ab, bb = 0.1, 0.0, 0.1
        for p, y in points:
            x = logit(p)
            s = sigmoid(a * x + b)
            d = s - y
            w = s * (1 - s)
            ga += d * x
            gb += d
            aa += w * x * x
            ab += w * x
            bb += w
        det = aa * bb - ab * ab
        da = (bb * ga - ab * gb) / det
        db = (aa * gb - ab * ga) / det
        scale = max(1.0, abs(da) / 2, abs(db) / 2)
        a -= da / scale
        b -= db / scale
        if max(abs(da), abs(db)) < 1e-8:
            break
    return [a, b]


def calibrated(p, coef):
    if p is None or not coef:
        return None
    if len(coef) != 2 or not all(number(x) for x in coef):
        raise ValueError("invalid_calibration")
    return sigmoid(coef[0] * logit(p) + coef[1])


def validate_thresholds(t):
    if not isinstance(t, dict) or set(t) != {"low", "high"}:
        raise ValueError("threshold_schema")
    lo, hi = t["low"], t["high"]
    if (
        len(lo) != 3
        or len(hi) != 2
        or not all(x is None or probability(x) for x in [*lo, *hi])
    ):
        raise ValueError("threshold_values")
    # Disabled low/high are represented by -1/2 for monotonicity only.
    l = [-1 if x is None else x for x in lo]
    h = [2 if x is None else x for x in hi]
    if (
        l != sorted(l, reverse=True)
        or h != sorted(h)
        or l[2] >= 1
        or any(a >= b for a, b in zip(l, h))
    ):
        raise ValueError("unsafe_threshold_order")
    return t


def grid(values):
    values = sorted(set(values))
    if not values or not all(probability(x) for x in values):
        raise ValueError("grid_values")
    for lows in itertools.combinations_with_replacement([-1, *values], 3):
        for highs in itertools.combinations_with_replacement([*values, 2], 2):
            l = list(reversed(lows))
            h = list(highs)
            if l[2] >= 1 or any(a >= b for a, b in zip(l, h)):
                continue
            yield {
                "low": [None if x == -1 else x for x in l],
                "high": [None if x == 2 else x for x in h],
            }


def initial_crt():
    return {
        "id": "v33-shadow-initial",
        "thresholds": {"low": [0.30, 0.20, 0.10], "high": [0.85, 0.90]},
        "fingerprint": None,
        "calibration": {},
        "impact_cutoffs": [0.5, 0.5],
        "exclude": [],
        "queue_limit": 5,
        "wait_seconds": 1800,
        "priority": "FP,FNH,FNL,H,U,id",
        "provenance": "engineering defaults; scope unapproved",
    }


def validate_crt(c):
    if (
        not isinstance(c, dict)
        or set(c) - {"repeated_citation_groups"} != set(initial_crt())
        or not isinstance(c["id"], str)
        or not c["id"]
    ):
        raise ValueError("crt_schema")
    validate_thresholds(c["thresholds"])
    if len(c["impact_cutoffs"]) != 2 or not all(
        probability(x) for x in c["impact_cutoffs"]
    ):
        raise ValueError("invalid_impact_cutoffs")
    if not isinstance(c["exclude"], list) or any(
        not isinstance(x, str) for x in c["exclude"]
    ):
        raise ValueError("invalid_exclusions")
    repetitions = c.get("repeated_citation_groups", {})
    if not isinstance(repetitions, dict) or any(
        not isinstance(reason, str) or not reason or type(count) is not int or count < 2
        for reason, count in repetitions.items()
    ):
        raise ValueError("invalid_repeated_citation_groups")
    if (
        type(c["queue_limit"]) != int
        or c["queue_limit"] < 1
        or not number(c["wait_seconds"])
        or c["wait_seconds"] <= 0
    ):
        raise ValueError("invalid_review_capacity")
    if set(c["calibration"]) - {"ax", "alt"}:
        raise ValueError("unknown_calibration")
    for coef in c["calibration"].values():
        calibrated(0.5, coef)
    return c


def signals(r, c):
    validate_crt(c)

    def score(k):
        s = (r.get("scores") or {}).get(k)
        if not s or s.get("reason") or not probability(s.get("score")):
            return None
        return s["score"]

    p_raw, p2, named, trade = [score(k) for k in ("dq1", "dq1b", "dq5", "dq6")]
    impact = None
    if named is not None:
        if named < c["impact_cutoffs"][0]:
            impact = 1
        elif trade is not None:
            impact = 2 + int(trade >= c["impact_cutoffs"][1])
    matched = bool(c["fingerprint"]) and c["fingerprint"] == r.get("fingerprint")
    cal = c["calibration"] if matched else {}
    p = calibrated(p_raw, cal.get("ax"))
    alt_raw = (r.get("alt") or {}).get("raw")
    alt = calibrated(alt_raw, cal.get("alt")) if probability(alt_raw) else None
    flags = []
    if None in (p_raw, p2, named, trade):
        flags.append("TRG-16")
    if impact is None:
        flags.append("unknown_impact")
    if p2 is not None and p2 >= 0.5:
        flags.append("suspected_P2")
    if p is None or alt is None or abs(p - alt) >= 0.4:
        flags.append("TRG-11")
    if c["exclude"] and (
        "all" in c["exclude"]
        or any(
            x in c["exclude"]
            for x in [
                str(impact),
                (r.get("candidate") or {}).get("reason"),
                *r.get("errors", {}),
            ]
        )
    ):
        flags.append("repeated_failure")
    return {
        "p": p,
        "alt": alt,
        "impact": impact,
        "flags": flags,
        "raw": p_raw,
        "p2": p2,
    }


def route(s, t):
    validate_thresholds(t)
    i, p = s["impact"], s["p"]
    if s["flags"] or i not in (1, 2, 3) or not probability(p):
        return "review"
    low = t["low"][i - 1]
    if low is not None and p <= low:
        return "none"
    if i < 3:
        high = t["high"][i - 1]
        if high is not None and p >= high:
            return "preview"
    return "review"


def fit_crt(public, reference, *, replace_repeat_crt=None):
    index = {x["case_id"]: x for x in reference}
    if len(index) != len(reference) or len({r["case_id"] for r in public}) != len(
        public
    ):
        raise ValueError("duplicate_ids")
    if set(index) != {r["case_id"] for r in public}:
        raise ValueError("mismatched_calibration_rows")
    groups = {}
    for ref in reference:
        g = ref["group"]
        if g in groups and groups[g] != ref["split"]:
            raise ValueError("group_leakage")
        groups[g] = ref["split"]
    fp = {r["fingerprint"] for r in public}
    if len(fp) != 1:
        raise ValueError("mixed_models")
    crt = initial_crt()
    crt["fingerprint"] = fp.pop()
    counts = {}
    for model in ("ax", "alt"):
        points = []
        for r in public:
            ref = index[r["case_id"]]
            if ref["split"] != "calibration" or ref["part"] != 1:
                continue
            val = (
                (r["scores"].get("dq1") or {}).get("score")
                if model == "ax"
                else (r.get("alt") or {}).get("raw")
            )
            if probability(val):
                points.append((val, int(ref["changed"])))
        counts[model] = len(points)
        if {y for _, y in points} == {0, 1}:
            crt["calibration"][model] = platt(points)
    failures = {}
    for record in public:
        ref = index[record["case_id"]]
        if ref["split"] != "calibration":
            continue
        failed = record.get("errors", {}).get("evidence")
        if failed:
            failures.setdefault(failed, set()).add(ref["group"])
    group_names = sorted(g for g, v in groups.items() if v == "calibration")
    repeated = {k: len(v) for k, v in sorted(failures.items()) if len(v) >= 2}
    if replace_repeat_crt is not None:
        crt = _successor_for_verified_repeat_exclusion(
            replace_repeat_crt, crt, repeated, group_names
        )
    if repeated:
        # This audit count describes calibration groups, not the article being routed.
        crt["repeated_citation_groups"] = repeated
        crt["provenance"] = "calibration: repeated citation failures recorded per original group"
        if replace_repeat_crt is not None:
            crt["provenance"] += "; supersedes " + digest(replace_repeat_crt)
    crt["id"] = "dev-" + digest([crt, group_names])[:16]
    return crt, counts


def _successor_for_verified_repeat_exclusion(previous, fitted, repeated, group_names):
    """Retire only an identified, calibration-generated global restriction on request."""
    validate_crt(previous)
    legacy = dict(
        fitted, exclude=["all"], calibration=previous["calibration"],
        provenance="engineering restriction pending fresh-group retest: " + ", ".join(repeated),
    )
    # The historical calibrator bound the template and calibration group names.
    # The published #112 freeze separately bound its preregistered impact cutoffs.
    legacy_fit = dict(legacy, id="dev-" + digest([legacy, group_names])[:16])
    is_published_freeze = digest(previous) == "8796bb3f3aee6ed474335718cbdd87342c18789c577df0d3a1dd68aa4178c4ad"
    if (
        not repeated or previous["exclude"] != ["all"]
        or previous["provenance"] != legacy["provenance"]
        or previous["fingerprint"] != fitted["fingerprint"]
        or previous["calibration"].keys() != fitted["calibration"].keys()
        or not (previous == legacy_fit or is_published_freeze)
    ):
        raise ValueError("previous_crt_not_a_verified_calibration_repeat_exclusion")
    # Recomputing a fitted coefficient on another CPU can differ by a few ULPs.
    # Preserve the exact old coefficients, thresholds, capacity and all other settings.
    for model, values in fitted["calibration"].items():
        if any(not math.isclose(x, y, rel_tol=1e-12, abs_tol=1e-12)
               for x, y in zip(values, previous["calibration"][model])):
            raise ValueError("previous_citation_calibration_does_not_match_source")
    return dict(previous, exclude=[])
