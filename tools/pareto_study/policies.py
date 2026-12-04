"""Preregistered finite grid for the investment-news routing study."""
from itertools import product

from clue.core import digest
from clue.policy import route, validate_thresholds


# Ordered as L1, L2, L3, H1, H2. None disables that high route.
CONTROLS = {
    "P01": (.30, .20, .20, .85, .90),
    "P02": (.40, .30, .20, .85, .90),
    "P03": (.50, .30, .20, .85, .90),
    "P04": (.50, .40, .30, None, None),
    "P05": (.50, .40, .30, .70, .80),
    "P06": (.40, .20, .20, .85, .90),
    "P07": (.30, .30, .20, .85, .90),
    "P08": (.30, .20, .10, .85, .90),
    "P09": (.30, .20, .20, .80, .90),
    "P10": (.30, .20, .20, .85, .95),
}
HUMAN_ALL = {"id": "HUMAN_ALL", "thresholds": None, "settings_sha256": digest({"force_review": True})}
BUDGETS = (72.54, 58.03, 50.78)
SEED = 20261204


def policy_grid():
    lows = [p for p in product((.30, .40, .50), (.20, .30, .40), (.10, .20, .30))
            if p[0] >= p[1] >= p[2]]
    highs = [p for p in product((.70, .80, .85, .90), (.80, .85, .90, .95))
             if p[0] <= p[1]] + [(None, None)]
    control_ids = {values: name for name, values in CONTROLS.items()}
    rows = []
    next_id = 1
    for low, high in product(lows, highs):
        thresholds = validate_thresholds({"low": list(low), "high": list(high)})
        name = control_ids.get(low + high)
        if name is None:
            name = f"G{next_id:03d}"
            next_id += 1
        rows.append({"id": name, "thresholds": thresholds, "settings_sha256": digest(thresholds)})
    if (len(lows), len(highs), len(rows), len({r["settings_sha256"] for r in rows})) != (21, 14, 294, 294):
        raise ValueError("incorrect_predefined_search_grid")
    if not set(CONTROLS) <= {r["id"] for r in rows}:
        raise ValueError("control_outside_grid")
    return sorted(rows, key=lambda row: row["id"])


def required_evidence(signals, policies):
    """True only if a tested policy sends this input to explanation preparation."""
    return any(p["id"] != "HUMAN_ALL" and route(signals, p["thresholds"]) == "preview"
               for p in policies)


if __name__ == "__main__":
    from clue.core import canonical
    print(canonical(policy_grid()))
