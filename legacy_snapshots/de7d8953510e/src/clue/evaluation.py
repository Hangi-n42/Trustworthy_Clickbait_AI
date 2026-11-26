"""Compare checker decisions on frozen outputs against separately recorded references."""

import re
from collections import Counter
from pathlib import Path

from .checks import check_evidence
from .context import CHECKS, CONTEXT_VERSION, context_check_errors
from .contracts import validate_input
from .provenance import signature, verify_provenance
from .records import digest, read


def index_samples(rows):
    indexed = {}
    if not isinstance(rows, list) or not rows:
        raise ValueError("nonempty sample list required")
    for row in rows:
        sample = row.get("sample_id") if isinstance(row, dict) else None
        if not isinstance(sample, str) or not sample.strip() or sample in indexed:
            raise ValueError("sample IDs must be unique and nonempty")
        indexed[sample] = row
    return indexed


def reference_status(reference, article):
    axes = reference["judgments"]
    if not isinstance(axes, dict) or set(axes) != set(CHECKS):
        raise ValueError("reference judgments must cover every check")
    locations = {"title", *(part["id"] for part in article["segments"])}
    if article["display_context"]["status"] == "present":
        locations.add("intro")
    statuses = {}
    for axis, judgment in axes.items():
        status = judgment["status"]
        refs = judgment["locations"]
        reason = judgment["reason"]
        if (
            status not in ("match", "mismatch", "unknown")
            or not isinstance(refs, list)
            or not all(isinstance(ref, str) and ref in locations for ref in refs)
            or (not refs and status != "unknown")
            or not isinstance(reason, str)
            or not reason.strip()
        ):
            raise ValueError("reference judgment lacks a valid status, reason or location")
        statuses[axis] = status
    return statuses


def fraction(count, total):
    return {"count": count, "total": total, "rate": count / total if total else None}


def cohort_summary(cases):
    normal = [case for case in cases if case["reference_status"] == "normal"]
    errors = [case for case in cases if case["reference_status"] == "error"]
    return {
        "cases": len(cases),
        "source_groups": len({case["source_group_id"] for case in cases}),
        "input_origins": dict(Counter(case["input_origin"] for case in cases)),
        "reference_counts": dict(Counter(case["reference_status"] for case in cases)),
        "checker_counts": dict(Counter(case["checker_status"] for case in cases)),
        "checker_uncertain": sum(case["checker_uncertain"] for case in cases),
        "quotation_not_permitted": sum(case["quotation_not_permitted"] for case in cases),
        **{
            strategy: {
                "error_pass": fraction(sum(case[strategy] for case in errors), len(errors)),
                "normal_hold": fraction(sum(not case[strategy] for case in normal), len(normal)),
            }
            for strategy in ("rules_only", "rules_and_context")
        },
    }


def evaluate_context(manifest_path, references_path, *, secret):
    signature({"preflight": True}, secret)
    manifest_path = Path(manifest_path)
    manifest = read(manifest_path)
    references = read(references_path)
    split = manifest["split"]
    if split not in ("development", "independent"):
        raise ValueError("invalid evaluation split")
    independent = split == "independent"
    exposed = manifest.get("development_groups", [])
    if not isinstance(exposed, list) or not all(
        isinstance(group, str) and group.strip() for group in exposed
    ):
        raise ValueError("invalid development group list")
    exposed_groups = {group.strip() for group in exposed}
    approval = manifest.get("approval_ref")
    if independent and (not exposed or not isinstance(approval, str) or not approval.strip()):
        raise ValueError("independent evaluation requires development groups and approval reference")
    config_hashes = ("checker_config_hash", "candidate_config_hash")
    if any(
        not isinstance(manifest.get(key), str) or not re.fullmatch("[0-9a-f]{64}", manifest[key])
        for key in config_hashes
    ):
        raise ValueError("candidate and checker configurations must be frozen")
    frozen = index_samples(manifest["samples"])
    indexed_references = index_samples(references)
    if frozen.keys() != indexed_references.keys():
        raise ValueError("reference samples do not match the manifest")
    cases = []
    frozen_pairs = set()
    for sample, row in frozen.items():
        reference = indexed_references[sample]
        article = read(manifest_path.parent / row["article"])
        candidate = read(manifest_path.parent / row["candidate"])
        hashes = {"article_hash": digest(article), "candidate_hash": digest(candidate)}
        if any(row[key] != value or reference[key] != value for key, value in hashes.items()):
            raise ValueError("frozen article or candidate hash mismatch")
        pair = (hashes["article_hash"], hashes["candidate_hash"])
        if pair in frozen_pairs:
            raise ValueError("duplicate frozen output")
        frozen_pairs.add(pair)
        if not validate_input(article, evaluation=independent)["ok"]:
            raise ValueError("input is outside the declared evaluation split")
        group = article["source_group_id"].strip()
        if independent and group in exposed_groups:
            raise ValueError("development group present in independent evaluation")
        if independent and (
            reference.get("kind") != "independent_explanation"
            or reference.get("checker_unseen") is not True
            or reference.get("other_reviews_unseen") is not True
            or not isinstance(reference.get("reviewer_id"), str)
            or not reference["reviewer_id"].strip()
        ):
            raise ValueError("independent reference attestation missing")
        kind = row["kind"]
        origin = candidate["origin"]
        if candidate.get("config_id") != manifest["candidate_config_hash"]:
            raise ValueError("candidate uses another run configuration")
        if kind == "natural":
            if origin != "natural_ax_output" or not verify_provenance(article, candidate, secret):
                raise ValueError("natural candidate lacks inference provenance")
        elif kind != "injected" or origin not in ("synthetic_control", "human_revision"):
            raise ValueError("candidate origin does not match its comparison cohort")
        axes = reference_status(reference, article)
        reference_verdict = "normal"
        if "mismatch" in axes.values():
            reference_verdict = "error"
        elif "unknown" in axes.values():
            reference_verdict = "unresolved"

        receipt_path = manifest_path.parent / row["context_check"]
        receipt = read(receipt_path) if receipt_path.is_file() else None
        checker_errors = context_check_errors(article, candidate, receipt, secret)
        if receipt is None:
            status = "missing"
        else:
            status = receipt["status"]
            expected = [] if status == "passed" else [f"context_check_{status}"]
            if (
                status not in ("passed", "held", "failed")
                or checker_errors != expected
                or receipt.get("evaluation") is not independent
                or digest(receipt["config"]) != manifest["checker_config_hash"]
            ):
                raise ValueError("context receipt is invalid or uses another run configuration")
        rules = check_evidence(article, candidate, evaluation=independent)["errors"]
        rules_passed = not any(error != "quotation_not_permitted" for error in rules)
        cases.append({
            "sample_id": sample,
            "source_group_id": group,
            "kind": kind,
            "input_origin": article.get("data_origin", "unconfirmed"),
            "reference_status": reference_verdict,
            "reference_axes": axes,
            "checker_status": status,
            "checker_uncertain": any(
                error.startswith("context_unknown_") for error in (receipt or {}).get("errors", [])
            ),
            "rules_only": rules_passed,
            "rules_and_context": rules_passed and status == "passed",
            "quotation_not_permitted": "quotation_not_permitted" in rules,
        })
    return {
        "declared_split": split,
        "checker_version": CONTEXT_VERSION,
        "manifest_hash": digest(manifest),
        "references_hash": digest(references),
        "checker_config_hash": manifest["checker_config_hash"],
        "candidate_config_hash": manifest["candidate_config_hash"],
        "cohorts": {
            kind: cohort_summary([case for case in cases if case["kind"] == kind])
            for kind in ("natural", "injected")
        },
        "cases": cases,
    }
