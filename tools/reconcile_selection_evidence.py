"""Replay the v33.3 selection_300 evidence check from local, non-sealed artifacts."""

import argparse
from collections import Counter
from hashlib import file_digest
import json
from pathlib import Path

from clue import core, models


PUBLIC_EVIDENCE = (
    Path(__file__).resolve().parents[1]
    / "docs/final_round/evidence/v33_3_model_evaluation.json"
)
PARSE_FAILURE = "Expecting value: line 1 column 1 (char 0)"
CHECK_FAILURES = {
    "citation_relation_unconfirmed",
    "invalid_sentence_list",
    "no_evidence",
    "unsupported_title_value_or_entity",
}


class AuditError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise AuditError(message)


def sha256(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def replay_outcome(article, record):
    errors = record["errors"]
    timing = record["seconds"]
    raw = record["generation"]["raw"]
    if raw.startswith("```json\n") and raw.endswith("\n```"):
        raw = raw[8:-4]
    require("generate" in timing, "Missing generation stage record")
    try:
        parsed = core.strict_json(raw)
    except json.JSONDecodeError as exc:
        require(
            str(exc) == errors.get("generate") == PARSE_FAILURE
            and record["candidate"] is None
            and record["preview"] is None
            and not record["relations"]
            and {"dq7", "evidence"}.isdisjoint(timing.keys() | errors.keys()),
            "Parse failure disagrees with the saved evidence stage record",
        )
        return PARSE_FAILURE

    require(
        "generate" not in errors
        and record["candidate"] == {"claim": article["title"], **parsed}
        and {"dq7", "evidence"} <= timing.keys(),
        "Parsed candidate disagrees with the saved evidence stage record",
    )
    try:
        preview = core.checked_preview(
            article,
            record["candidate"],
            record["relations"],
            record.get("part_relations"),
        )
    except ValueError as exc:
        reason = str(exc)
        require(
            reason in CHECK_FAILURES
            and errors.get("evidence") == reason
            and record["preview"] is None,
            "Replayed check failure disagrees with the saved outcome",
        )
        return reason

    require(
        record["preview"] == preview and not {"dq7", "evidence"}.intersection(errors),
        "Replayed check pass disagrees with the saved outcome",
    )
    return "passed"


def audit(articles_path, run_dir, prestudy_dir):
    public = core.read_json(PUBLIC_EVIDENCE)
    split = public["non_sealed_splits"]["selection_300"]
    reconciliation = split["evidence_reconciliation"]
    source = reconciliation["historical_artifacts"]
    paths = {
        "core_source_sha256": Path(core.__file__),
        "models_source_sha256": Path(models.__file__),
        "articles_jsonl_sha256": articles_path,
        "run_metadata_sha256": run_dir / "run.json",
        "scores_jsonl_sha256": run_dir / "scores.jsonl",
        "analysis_summary_sha256": run_dir.parent / "analysis_summary_v33_3.json",
        "prestudy_report_sha256": prestudy_dir / "prestudy_report_v33_3.json",
        "prestudy_analysis_source_sha256": prestudy_dir / "run_issue38_prestudy.py",
    }
    for name, path in paths.items():
        require(sha256(path) == source[name], f"Fingerprint mismatch for {name}")

    report = core.read_json(paths["prestudy_report_sha256"])[
        "selection_300_diagnostics"
    ]
    legacy = split["diagnostics"]["legacy_evidence_diagnostic"]
    diagnostic = {
        k: v
        for k, v in split["diagnostics"].items()
        if k != "legacy_evidence_diagnostic"
    }
    diagnostic.update(
        evidence_ok_count=legacy["rows_without_evidence_stage_error"],
        evidence_error_counts=legacy["evidence_stage_error_counts"],
    )
    require(report == diagnostic, "Historical diagnostic differs from public record")

    summary = core.read_json(paths["analysis_summary_sha256"])
    require(
        summary["selection_300_aggregate_blind_safe"] == split["aggregate"],
        "Historical A100 aggregate differs from public record",
    )
    run = core.read_json(paths["run_metadata_sha256"])
    articles = list(core.rows(articles_path))
    outputs = list(core.rows(paths["scores_jsonl_sha256"]))
    n = split["aggregate"]["n"]
    ids = [article["case_id"] for article in articles]
    inventory = core.read_json(Path(models.__file__).with_name("model_files.json"))
    require(
        n == 300 == report["n"] == len(ids) == len(set(ids)) == len(outputs)
        and ids == [record["case_id"] for record in outputs]
        and core.digest(articles) == run["input"] == source["inference_input_digest"]
        and summary["version"] == public["version"]
        and models.SPEC
        == run["spec"]
        == public["question_spec_sha256"]
        == summary["spec"]
        and core.EVIDENCE_VERSION == source["citation_check_version"]
        and run["device"] == "cuda"
        and run["files"] == inventory
        and core.digest([models.SPEC, inventory, run["device"], "torch.float16"])
        == run["fingerprint"]
        == public["model_fingerprint"]
        == summary["fingerprint"],
        "Selection population, input, or historical version mismatch",
    )

    outcomes = Counter()
    stage_counts = Counter()
    legacy_errors = Counter()
    for article, record in zip(articles, outputs, strict=True):
        require(
            record["article_hash"] == core.digest(article)
            and record["fingerprint"] == run["fingerprint"],
            "Article version or model fingerprint mismatch in ledger",
        )
        status = replay_outcome(article, record)
        errors, timing = record["errors"], record["seconds"]
        outcomes[status] += 1
        stage_counts["dq7_stage_entered"] += "dq7" in timing
        stage_counts["dq7_candidate_validation_failed_before_nli"] += (
            errors.get("dq7") in {"invalid_sentence_list", "no_evidence"}
            and not record["relations"]
        )
        stage_counts["dq7_relations_recorded"] += bool(record["relations"])
        stage_counts["evidence_check_executed"] += "evidence" in timing
        # The historical pre-study used only errors.evidence to classify this split.
        if evidence_error := errors.get("evidence"):
            legacy_errors[evidence_error] += 1
        else:
            stage_counts["parse_failures_counted_by_legacy_diagnostic"] += (
                status == PARSE_FAILURE
            )

    legacy_count = n - sum(legacy_errors.values())
    require(
        sum(outcomes.values()) == n
        and dict(outcomes) == split["aggregate"]["evidence"]
        and dict(legacy_errors) == legacy["evidence_stage_error_counts"]
        and legacy_count == legacy["rows_without_evidence_stage_error"]
        and legacy_count - outcomes["passed"]
        == outcomes[PARSE_FAILURE]
        == stage_counts["parse_failures_counted_by_legacy_diagnostic"]
        and dict(stage_counts) == reconciliation["stage_counts"]
        and public["citation_bottleneck_summary"]["selection_300_passed"]
        == f"{outcomes['passed']}/{n} ({outcomes['passed'] / n:.1%})",
        "Replayed partition, stage counts, or legacy diagnostic do not match",
    )
    outcomes["json_parse_failure"] = outcomes.pop(PARSE_FAILURE)
    return {
        "n": n,
        "evidence_outcomes": dict(outcomes),
        "rows_without_evidence_stage_error": legacy_count,
        "stage_counts": dict(stage_counts),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "articles", type=Path, help="Private selection_300 article JSONL"
    )
    parser.add_argument(
        "run_dir", type=Path, help="Private v33.3 selection_300 run directory"
    )
    parser.add_argument(
        "prestudy_dir", type=Path, help="Private selection-only #38 pre-study directory"
    )
    args = parser.parse_args()
    try:
        result = audit(args.articles, args.run_dir, args.prestudy_dir)
    except AuditError as exc:
        parser.exit(1, f"Selection audit failed. {exc}\n")
    except (OSError, ValueError, KeyError, TypeError):
        parser.exit(
            1, "Selection audit failed to read or validate an input artifact.\n"
        )
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
