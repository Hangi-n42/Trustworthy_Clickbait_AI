"""Run the pre-reference, private inference/check stage for issue 31."""

import argparse
import hashlib
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime
from importlib.metadata import version
from pathlib import Path

import clue
from clue.checks import check_evidence
from clue.cli import environment
from clue.context import CONTEXT_PROMPTS, CONTEXT_VERSION, context_check_errors
from clue.contracts import AXES, validate_input
from clue.inference import MODEL, SYSTEM, validate_runtime_config
from clue.provenance import signature, verify_provenance
from clue.records import decode_json, digest, read, write
from clue.runtime import run_bounded

STAGE_TIMEOUT_SECONDS = 600


def observed_execution(config, repo):
    host = environment()
    host.pop("model_tested")
    host["packages"].update(
        {name: version(name) for name in ("xgrammar", "tokenizers", "huggingface-hub")}
    )
    return {
        "config_hash": digest(config),
        "code_revision": config["code_revision"],
        "environment": host,
        "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "requirements_sha256": hashlib.sha256(
            (repo / "docs/model/requirements-windows-lock.txt").read_bytes()
        ).hexdigest(),
        "model": MODEL,
        "system_prompt_hash": digest(SYSTEM),
        "checker": CONTEXT_VERSION,
        "checker_prompt_hash": digest(CONTEXT_PROMPTS),
        "stage_timeout_seconds": STAGE_TIMEOUT_SECONDS,
    }


def verify_execution_lock(observed, locked):
    if not isinstance(locked, dict) or digest(locked) != digest(observed):
        changed = (
            sorted(
                k
                for k in observed.keys() | locked.keys()
                if observed.get(k) != locked.get(k)
            )
            if isinstance(locked, dict)
            else []
        )
        raise ValueError(
            "execution lock mismatch: " + (", ".join(changed) or "canonical JSON")
        )


def verify_checkout(repo, revision):
    paths = [
        "src",
        "tools/run_blind_evaluation.py",
        "docs/model/requirements-windows-lock.txt",
    ]
    git = ["git", "-C", str(repo)]
    # A later commit can deliver the config containing the earlier code SHA.
    # Compare the actual working files, including staged and untracked source.
    differs = subprocess.run(
        [*git, "diff", "--quiet", revision, "--", *paths]
    ).returncode
    extra = subprocess.check_output(
        [*git, "ls-files", "--others", "--exclude-standard", "--", *paths]
    )
    if differs or extra:
        raise ValueError(
            "runner, runtime or dependency lock differs from the frozen revision"
        )
    return subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()


def load_packet(path, expected_hash):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_hash:
        raise ValueError("input packet hash mismatch")
    return [
        decode_json(line)
        for line in raw.decode("utf-8-sig").split("\n")
        if line.strip()
    ]


def verify_team_freeze(path, expected_hash, expected_bindings):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_hash:
        raise ValueError("team freeze record hash mismatch")
    record = decode_json(raw.decode("utf-8-sig"))
    required = {"freeze_ref", "frozen_at", "human_reference_sha256"}
    if (
        not isinstance(record, dict)
        or record.keys() != required | expected_bindings.keys()
    ):
        raise ValueError("invalid team freeze record fields")
    reference = record["freeze_ref"]
    reference_hash = record["human_reference_sha256"]
    if (
        not isinstance(reference, str)
        or not reference.strip()
        or not isinstance(reference_hash, str)
        or re.fullmatch(r"[0-9a-f]{64}", reference_hash) is None
    ):
        raise ValueError("invalid team freeze reference or human reference hash")
    try:
        frozen_at = datetime.fromisoformat(record["frozen_at"])
    except (TypeError, ValueError) as error:
        raise ValueError("invalid team freeze time") from error
    if frozen_at.tzinfo is None:
        raise ValueError("team freeze time requires a timezone")
    changed = sorted(
        key for key, value in expected_bindings.items() if record[key] != value
    )
    if changed:
        raise ValueError("team freeze binding mismatch: " + ", ".join(changed))
    return record


def validate_cohort(articles, *, synthetic, exposed):
    if not articles or (not synthetic and (len(articles) != 40 or not exposed)):
        raise ValueError(
            "independent run requires 40 articles and recorded development groups"
        )
    ids, groups = set(), set()
    for article in articles:
        validation = validate_input(article, evaluation=True)
        if not validation["ok"]:
            raise ValueError("invalid blind input: " + ", ".join(validation["errors"]))
        # The model receives nested segment/context/rights fields. Validate those
        # too, before writing or sending any row of a packet.
        if (
            any(set(part) - {"id", "start", "end"} for part in article["segments"])
            or set(article["display_context"]) - {"status", "text"}
            or set(article["rights"]) - {"inference", "quotation"}
            or set(article["exposure"]) - {"purpose", "reserved"}
            or (
                article["rights"].get("quotation") is not None
                and type(article["rights"]["quotation"]) is not bool
            )
        ):
            raise ValueError("unexpected metadata in blind input")
        if article.get("data_origin") != (
            "synthetic" if synthetic else "permitted_dataset"
        ):
            raise ValueError("wrong data origin for this run")
        case = article["case_id"].strip()
        group = article["source_group_id"].strip()
        if case in ids or group in groups or group in exposed:
            raise ValueError("duplicate case or exposed/duplicate source group")
        ids.add(case)
        groups.add(group)


def private_checks_passed(rule_errors, context, process):
    # The official check command returns 2 when quotation rights alone block
    # publication. Keep that restriction in the row and count technical checks separately.
    expected_exit = 2 if rule_errors else 0
    return (
        context == "passed"
        and not process["timed_out"]
        and process["returncode"] == expected_exit
        and all(error == "quotation_not_permitted" for error in rule_errors)
    )


def summarize(rows):
    scores = [r["scores"] for r in rows if r["scores"] is not None]
    predictions = {}
    for axis in AXES:
        predictions[axis] = {
            ("null" if value is None else str(value)): sum(
                s[axis] == value for s in scores
            )
            for value in (0, 1, 2, None)
        }
    return {
        "total": len(rows),
        "generation": dict(Counter(r["generation"] for r in rows)),
        "context": dict(Counter(r["context"] for r in rows)),
        "no_prediction": len(rows) - len(scores),
        "predictions": predictions,
        "checks_passed": sum(r["checks_passed"] for r in rows),
        "private_rules_and_context_passed": sum(
            r["private_rules_and_context_passed"] for r in rows
        ),
        # This runner invokes infer/check only. Published user trials have their own ledger.
        "publication": {"attempted": 0, "provided": 0},
    }


def execute_article(article, config, config_file, folder, row, secret):
    input_file = folder / "input.json"
    write(input_file, article)
    args = ["--evaluation", "--input", str(input_file), "--config", str(config_file)]
    clue = [sys.executable, "-P", "-X", "utf8", "-m", "clue"]
    infer = folder / "infer"
    proc = run_bounded(
        clue + ["infer", *args, "--out", str(infer)],
        folder / "infer.log",
        STAGE_TIMEOUT_SECONDS,
    )
    row["infer_process"] = proc
    manifest = (
        read(infer / "run_manifest.json")
        if (infer / "run_manifest.json").exists()
        else {}
    )
    row.update(
        generation="failed",
        analysis_id=manifest.get("run_id"),
        generation_stage=manifest.get("stage"),
        generation_errors=manifest.get("errors", []),
        generation_error=manifest.get("error"),
        error_type=manifest.get("error_type"),
    )
    candidate_file = infer / "candidate.json"
    if (
        proc["returncode"]
        or proc["timed_out"]
        or manifest.get("status") not in ("completed", "held")
        or not candidate_file.is_file()
    ):
        if proc["timed_out"]:
            row["generation_errors"] = [
                *row["generation_errors"],
                "infer_worker_timeout",
            ]
        elif not (row["generation_errors"] or row["generation_error"]):
            row["generation_errors"] = [
                "infer_worker_failed"
                if proc["returncode"]
                else "infer_record_incomplete"
            ]
        return
    candidate = read(candidate_file)
    if (
        manifest.get("evaluation") is not True
        or manifest.get("input_hash") != digest(article)
        or manifest.get("config_id") != digest(config)
        or candidate.get("config_id") != digest(config)
        or candidate.get("analysis_id") != manifest["run_id"]
        or not verify_provenance(article, candidate, secret)
    ):
        raise ValueError("unbound candidate")
    scores = candidate["scores"]
    row.update(
        generation=manifest["status"],
        scores=scores,
        label=candidate["clickbait_label"],
        axis_confirmed_2=2 in scores.values(),
        candidate_hash=digest(candidate),
        rule_errors=check_evidence(article, candidate, evaluation=True)["errors"],
    )
    check = folder / "check"
    proc = run_bounded(
        clue
        + ["check", *args, "--candidate", str(candidate_file), "--out", str(check)],
        folder / "check.log",
        STAGE_TIMEOUT_SECONDS,
    )
    row["check_process"] = proc
    receipt_file = check / "context" / "check.json"
    if not receipt_file.is_file():
        row.update(
            context="missing",
            context_errors=[
                "check_worker_timeout"
                if proc["timed_out"]
                else "context_receipt_missing"
            ],
        )
        return
    receipt = read(receipt_file)
    status = receipt.get("status")
    errors = context_check_errors(article, candidate, receipt, secret)
    expected = [] if status == "passed" else ["context_check_" + str(status)]
    if (
        status not in ("passed", "held", "failed")
        or errors != expected
        or receipt.get("evaluation") is not True
        or receipt.get("config") != config
    ):
        raise ValueError("unbound checker receipt")
    row.update(
        context=status,
        context_hash=digest(receipt),
        context_stage=receipt.get("stage"),
        context_errors=receipt["errors"],
        context_error=receipt.get("error"),
        context_error_type=receipt.get("error_type"),
    )
    row["checks_passed"] = (
        not proc["timed_out"]
        and proc["returncode"] == 0
        and status == "passed"
        and not row["rule_errors"]
    )
    row["private_rules_and_context_passed"] = private_checks_passed(
        row["rule_errors"], status, proc
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="answer-free JSONL")
    parser.add_argument(
        "--input-sha256", required=True, help="SHA-256 of the transferred JSONL bytes"
    )
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument(
        "--execution-lock",
        type=Path,
        help="published code, config, prompt and host lock",
    )
    parser.add_argument(
        "--config-hash", help="canonical clue.records.digest for a standalone smoke"
    )
    parser.add_argument(
        "--development-groups",
        type=Path,
        help="JSON list of previously exposed group IDs",
    )
    parser.add_argument(
        "--freeze-ref", help="path to the approved team second-freeze JSON record"
    )
    parser.add_argument(
        "--freeze-ref-sha256", help="SHA-256 of the approved team freeze record bytes"
    )
    parser.add_argument("--synthetic-smoke", action="store_true")
    parser.add_argument("--out", required=True, type=Path, help="new private directory")
    args = parser.parse_args()
    if not args.synthetic_smoke and not (
        args.freeze_ref
        and args.freeze_ref.strip()
        and args.freeze_ref_sha256
        and args.development_groups
        and args.execution_lock
    ):
        parser.error(
            "independent execution requires the execution lock, "
            "second-freeze record and hash, and exposure register"
        )
    if not args.execution_lock and not args.config_hash:
        parser.error("supply the execution lock or a smoke config hash")
    exposed = read(args.development_groups) if args.development_groups else []
    if not isinstance(exposed, list) or not all(
        isinstance(g, str) and g.strip() for g in exposed
    ):
        parser.error("expected development group IDs")
    config = read(args.config)
    validate_runtime_config(config)
    repo = Path(__file__).resolve().parents[1]
    if args.config_hash and digest(config) != args.config_hash:
        parser.error("config hash mismatch")
    head = verify_checkout(repo, config["code_revision"])
    source = repo / "src"
    if Path(clue.__file__).resolve().parent != source / "clue":
        parser.error("set PYTHONPATH to the frozen checkout's src directory")
    os.environ["PYTHONPATH"] = str(source)
    observed = observed_execution(config, repo)
    lock_hash = None
    if args.execution_lock:
        locked = read(args.execution_lock)
        verify_execution_lock(observed, locked)
        lock_hash = digest(locked)
    groups_hash = digest(exposed)
    team_freeze = {}
    if not args.synthetic_smoke:
        team_freeze = verify_team_freeze(
            Path(args.freeze_ref),
            args.freeze_ref_sha256,
            {
                "checkout_revision": head,
                "code_revision": config["code_revision"],
                "execution_lock_hash": lock_hash,
                "input_sha256": args.input_sha256,
                "development_groups_hash": groups_hash,
            },
        )
    secret = os.environ.get("CLUE_REVIEW_KEY", "")
    signature({"preflight": True}, secret)
    articles = load_packet(args.input, args.input_sha256)
    validate_cohort(
        articles, synthetic=args.synthetic_smoke, exposed={g.strip() for g in exposed}
    )
    args.out.mkdir(parents=True, exist_ok=False)
    config_file = args.out / "config.json"
    write(config_file, config)
    write(
        args.out / "setup.json",
        {
            "split": "synthetic_smoke" if args.synthetic_smoke else "independent",
            "freeze_ref": team_freeze.get("freeze_ref", args.freeze_ref),
            "freeze_ref_sha256": args.freeze_ref_sha256 if team_freeze else None,
            "frozen_at": team_freeze.get("frozen_at"),
            "human_reference_sha256": team_freeze.get("human_reference_sha256"),
            "input_sha256": args.input_sha256,
            "development_groups_hash": groups_hash,
            "checkout_revision": head,
            **observed,
            "execution_lock_hash": lock_hash,
        },
    )
    rows = [
        dict(
            case_id=a["case_id"],
            article_hash=digest(a),
            generation="pending",
            scores=None,
            context="not_run",
            checks_passed=False,
            private_rules_and_context_passed=False,
            publication="not_attempted",
        )
        for a in articles
    ]
    ledger = args.out / "ledger.json"
    write(ledger, rows)
    for index, (article, row) in enumerate(zip(articles, rows), 1):
        folder = args.out / f"case-{index:02}"
        try:
            execute_article(article, config, config_file, folder, row, secret)
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            subprocess.SubprocessError,
        ) as error:
            row["execution_error"] = {
                "type": type(error).__name__,
                "detail": str(error),
            }
            raise
        finally:
            write(ledger, rows)
        print(index, row["generation"], row["context"], flush=True)
    report = summarize(rows)
    report["ledger_hash"] = digest(rows)
    write(args.out / "summary.json", report)


if __name__ == "__main__":
    main()
