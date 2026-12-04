"""Grade candidate generation and verified links separately using frozen article joins."""

import argparse
from collections import Counter

from clue.citation import result_preview
from clue.core import canonical, digest, read_json, rows

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--articles", required=True)
p.add_argument("--trials", required=True)
p.add_argument("--references", nargs="*", default=[])
p.add_argument(
    "--expected-links", help="Per-claim reference sentence IDs for constructed probes."
)
args = p.parse_args()
expected = read_json(args.expected_links) if args.expected_links else {}
articles = {a["case_id"]: a for a in rows(args.articles)}
refs = {r["case_id"]: r for path in args.references for r in rows(path)}
trials = list(rows(args.trials))
if (
    (expected and set(expected) != set(articles))
    or set(articles) != {t["case_id"] for t in trials}
    or len(trials) != len(articles)
    or (refs and set(refs) != set(articles))
):
    raise ValueError("unmatched_trials_or_references")
summary = {}
for arm in (
    "base",
    "claims",
    "single_claim",
    "repaired",
    "focused",
    "pointer",
    "number",
    "free_number",
    "alias",
    "bound",
):
    if not all(arm in trial for trial in trials):
        continue
    for release_guard in (False, True):
        counts = Counter()
        failures = Counter()
        for trial in trials:
            case = trial["case_id"]
            a, r = articles[case], trial[arm]
            if digest(a) != trial["article_hash"] or (
                refs and refs[case]["version"] != a["version"]
            ):
                raise ValueError("article_version_mismatch")
            original = r.get("original") or {}
            ids = set((original.get("support") or []) + (original.get("counter") or []))
            counts["total"] += 1
            counts["nonempty_nomination"] += bool(ids)
            ref = set(refs[case]["c5_evidence_sent_ids"]) if refs else set()
            if ref:
                counts["reference_with_sentences"] += 1
                counts["nominated_overlap"] += bool(ref & ids)
                counts["nominated_every_reference"] += ref <= ids
            if not r.get("record"):
                failures[r.get("reason") or "missing_record"] += 1
                continue
            try:
                v = result_preview(
                    a,
                    dict(
                        candidate=r["candidate"],
                        citation_record=r["record"],
                        fingerprint=r["record"]["version"]
                        + (":docp1-v1:" if release_guard else ":legacy"),
                    ),
                )
            except ValueError as exc:
                failures[str(exc)] += 1
                continue
            counts["verified"] += 1
            final = {
                n
                for part in v["coverage"]
                for role in ("support", "counter")
                for n in part[role]
            }
            counts["verified_claims"] += len(v["coverage"])
            counts["joint_mappings"] += sum(
                bool(part.get("witnesses")) for part in v["coverage"]
            )
            if expected:
                roles = list(expected[case])
                correct = len(roles) == len(v["coverage"]) and all(
                    all(
                        set(part[role]) <= set(allowed)
                        for role, allowed in zip(("support", "counter"), allowed_roles)
                    )
                    for part, allowed_roles in zip(v["coverage"], roles)
                )
                counts["verified_with_expected_roles"] += correct
                counts["verified_with_unexpected_roles"] += not correct
            if ref:
                counts["verified_with_c5_reference"] += 1
                counts["verified_overlap"] += bool(ref & final)
                counts["verified_exact"] += ref == final
            elif refs:
                counts["verified_on_c5_none"] += 1
        summary[arm + (".roles" if release_guard else ".old")] = dict(
            counts=counts, failures=failures
        )
print(canonical(summary))
