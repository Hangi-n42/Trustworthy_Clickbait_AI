import json
from copy import deepcopy
import sys

import pytest

from clue.cli import main
from clue.context import CHECKS, CONTEXT_PROMPTS, CONTEXT_VERSION
from clue.evaluation import evaluate_context
from clue.provenance import seal_candidate, signature
from clue.records import digest, read, write

KEY = "evaluation-test-key-at-least-32-characters"
CONFIG = {"revision": "a" * 40, "code_revision": "b" * 40}


@pytest.fixture
def frozen_samples(tmp_path, article, candidate):
    manifest = {
        "split": "independent",
        "approval_ref": "fixture-only",
        "development_groups": ["already-exposed"],
        "candidate_config_hash": digest(CONFIG),
        "checker_config_hash": digest(CONFIG),
        "samples": [],
    }
    references = []
    for index, (kind, reference, verdict) in enumerate((
        ("natural", "match", "passed"),
        ("natural", "mismatch", "held"),
        ("injected", "mismatch", "failed"),
        ("injected", "unknown", "missing"),
    )):
        sample = f"sample-{index}"
        item = {
            **article,
            "exposure": {"purpose": "evaluation", "reserved": True},
            "source_group_id": f"group-{index}",
        }
        output = {
            **candidate,
            "config_id": digest(CONFIG),
            "origin": "natural_ax_output" if kind == "natural" else "synthetic_control",
        }
        if kind == "natural":
            output = seal_candidate(item, output, KEY, raw_hash="a" * 64)
        hashes = {"article_hash": digest(item), "candidate_hash": digest(output)}
        paths = {key: f"{sample}-{key}.json" for key in ("article", "candidate", "context_check")}
        write(tmp_path / paths["article"], item)
        write(tmp_path / paths["candidate"], output)
        manifest["samples"].append({"sample_id": sample, "kind": kind, **paths, **hashes})
        axes = {key: {"status": "match", "locations": ["p1"], "reason": "fixture"} for key in CHECKS}
        axes["conditions"]["status"] = reference
        references.append({
            "sample_id": sample,
            **hashes,
            "kind": "independent_explanation",
            "reviewer_id": "fixture-reviewer",
            "checker_unseen": True,
            "other_reviews_unseen": True,
            "judgments": axes,
        })
        if verdict != "missing":
            receipt = {
                **hashes,
                "status": verdict,
                "evaluation": True,
                "config": CONFIG,
                "checker_version": CONTEXT_VERSION,
                "checker_prompt_hash": digest(CONTEXT_PROMPTS),
                "checks_complete": verdict != "failed",
                "errors": [] if verdict == "passed" else ["context_check_fixture"],
            }
            write(tmp_path / paths["context_check"], {**receipt, "signature": signature(receipt, KEY)})
    return manifest, references


def evaluate(tmp_path, manifest, references):
    frozen = tmp_path / "frozen.json"
    judged = tmp_path / "references.json"
    write(frozen, manifest)
    write(judged, references)
    return evaluate_context(frozen, judged, secret=KEY)


def test_frozen_comparison_separates_cohorts_and_denominators(tmp_path, frozen_samples):
    result = evaluate(tmp_path, *frozen_samples)
    natural, injected = (result["cohorts"][k] for k in ("natural", "injected"))
    assert natural["rules_only"]["error_pass"] == {"count": 1, "total": 1, "rate": 1.0}
    assert natural["rules_and_context"]["error_pass"] == {"count": 0, "total": 1, "rate": 0.0}
    assert natural["rules_and_context"]["normal_hold"] == {"count": 0, "total": 1, "rate": 0.0}
    assert injected["reference_counts"] == {"error": 1, "unresolved": 1}
    assert injected["checker_counts"] == {"failed": 1, "missing": 1}
    assert injected["rules_and_context"]["normal_hold"]["rate"] is None


def test_cli_writes_compared_report(tmp_path, frozen_samples, monkeypatch):
    manifest, references = frozen_samples
    frozen, judged = tmp_path / "frozen.json", tmp_path / "references.json"
    write(frozen, manifest)
    write(judged, references)
    monkeypatch.setenv("CLUE_REVIEW_KEY", KEY)
    out = tmp_path / "report"
    monkeypatch.setattr(sys, "argv", [
        "clue", "evaluate-context", "--manifest", str(frozen),
        "--references", str(judged), "--out", str(out),
    ])
    assert main() == 0
    assert read(out / "evaluation.json")["manifest_hash"] == digest(manifest)


@pytest.mark.parametrize("problem, reason", [
    ("leakage", "development group"),
    ("leakage_whitespace", "development group"),
    ("missing_reference", "do not match"),
    ("moved_output", "hash mismatch"),
    ("seen_checker", "attestation"),
    ("duplicate_output", "duplicate frozen output"),
    ("wrong_config", "candidate uses another run configuration"),
])
def test_comparison_rejects_unfrozen_or_exposed_inputs(
    tmp_path, frozen_samples, problem, reason
):
    manifest, references = frozen_samples
    if problem == "leakage":
        manifest["development_groups"].append("group-0")
    elif problem == "leakage_whitespace":
        manifest["development_groups"].append("group-0 ")
    elif problem == "missing_reference":
        references.pop()
    elif problem == "moved_output":
        references[0]["candidate_hash"] = "0" * 64
    elif problem == "seen_checker":
        references[0]["checker_unseen"] = False
    elif problem == "duplicate_output":
        manifest["samples"].append({**manifest["samples"][0], "sample_id": "duplicate"})
        reference = deepcopy(references[0])
        reference["sample_id"] = "duplicate"
        references.append(reference)
    elif problem == "wrong_config":
        manifest["candidate_config_hash"] = "0" * 64
    with pytest.raises(ValueError, match=reason):
        evaluate(tmp_path, manifest, references)


def test_comparison_rejects_conflicting_duplicate_reference_key(tmp_path, frozen_samples):
    manifest, references = frozen_samples
    frozen = tmp_path / "frozen.json"
    judged = tmp_path / "references.json"
    write(frozen, manifest)
    raw = json.dumps(references).replace(
        '"checker_unseen": true', '"checker_unseen": false, "checker_unseen": true', 1
    )
    judged.write_text(raw, encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate_json_key"):
        evaluate_context(frozen, judged, secret=KEY)
