"""Local CLI: internal review output is distinct from public output."""

import argparse
import getpass
import importlib.metadata
import json
import os
import platform
import subprocess
import time
from pathlib import Path

from .checks import check_evidence
from .context import run_context_check
from .contracts import validate_input
from .dq7 import run_dq7
from .evaluation import evaluate_context
from .inference import run_inference
from .jax import run_dq1
from .provenance import revise_candidate
from .publication import decide_publication
from .records import append, decode_json, digest, read, write
from .review import CONTEXT_KEYS, make_review
from .sentences import resolve_sentence


def emit(value):
    print(json.dumps(value, ensure_ascii=False, allow_nan=False))


def load_article(path, case_id=None):
    path = Path(path)
    if path.suffix.lower() == ".jsonl":
        if not case_id:
            raise ValueError("JSONL input requires --case-id")
        matches = []
        with path.open(encoding="utf-8-sig") as stream:
            for line in stream:
                if line.strip():
                    row = decode_json(line)
                    if not isinstance(row, dict):
                        raise ValueError("input row must be an object")
                    if row.get("case_id") == case_id:
                        matches.append(row)
        if len(matches) != 1:
            raise ValueError("case_id must match exactly one row")
        return matches[0]
    value = read(path)
    if not isinstance(value, dict):
        raise ValueError("input must be an object")
    if case_id and value.get("case_id") != case_id:
        raise ValueError("case_id mismatch")
    return value


def environment():
    versions = {}
    for name in ("torch", "transformers", "accelerate", "bitsandbytes"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    try:
        gpu = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,driver_version",
                "--format=csv,noheader",
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        hardware = gpu.stdout.strip() if gpu.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        hardware = None
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "gpu": hardware,
        "packages": versions,
        "model_tested": False,
    }


def publish_record(article, candidate, review, policy, out, secret, *, context_check=None):
    out = Path(out)
    outcome = decide_publication(
        article, candidate, review, policy, secret=secret, context_check=context_check
    )
    try:
        out.mkdir(parents=True, exist_ok=True)
        append(
            out / "publication_log.jsonl",
            {
                "timestamp": time.time(),
                "case_id": article.get("case_id"),
                "analysis_id": candidate.get("analysis_id"),
                "article_hash": digest(article),
                "candidate_hash": digest(candidate),
                "policy_hash": digest(policy),
                "review_hash": digest(review),
                "context_check_hash": digest(context_check),
                "outcome": outcome,
            },
        )
    except OSError:
        return {"status": "held", "reasons": ["publication_log_unavailable"]}
    return outcome


def main():
    parser = argparse.ArgumentParser(description="CLUE local development pipeline")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("environment")
    dq1 = sub.add_parser("dq1", help="Score the DQ-1 choices on a development article")
    dq1.add_argument("--input", required=True, type=Path)
    dq1.add_argument("--case-id")
    dq1.add_argument("--out", required=True, type=Path, help="New private run directory")
    quote = sub.add_parser("sentence-quote", help="Resolve a one-based source sentence number")
    quote.add_argument("--input", required=True, type=Path)
    quote.add_argument("--case-id")
    quote.add_argument("--sentence-id", required=True, type=int)
    dq7 = sub.add_parser("dq7", help="Score a numbered source sentence against the title locally")
    dq7.add_argument("--input", required=True, type=Path)
    dq7.add_argument("--case-id")
    dq7.add_argument("--sentence-id", required=True, type=int)
    dq7.add_argument("--out", required=True, type=Path, help="New private run directory")
    evaluation = sub.add_parser("evaluate-context")
    evaluation.add_argument("--manifest", required=True, type=Path)
    evaluation.add_argument("--references", required=True, type=Path)
    evaluation.add_argument("--out", required=True, type=Path)
    for name in ("validate", "infer", "check", "review", "publish", "revise"):
        p = sub.add_parser(name)
        p.add_argument("--input", required=True, type=Path)
        p.add_argument("--case-id")
        if name in ("validate", "infer", "check"):
            p.add_argument("--evaluation", action="store_true")
        if name in ("check", "review", "publish", "revise"):
            p.add_argument("--candidate", required=True, type=Path)
        if name in ("infer", "check", "review", "publish", "revise"):
            p.add_argument("--out", required=True, type=Path)
        if name in ("review", "publish"):
            p.add_argument("--policy", required=True, type=Path)
            p.add_argument("--context-check", type=Path)
        if name in ("infer", "check"):
            p.add_argument("--config", required=name == "infer", type=Path)
        if name == "publish":
            p.add_argument("--review", type=Path)
        if name == "revise":
            p.add_argument("--edits", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == "environment":
            emit(environment())
            return 0
        if args.command == "evaluate-context":
            report_path = args.out / "evaluation.json"
            if report_path.exists():
                raise ValueError("use a new evaluation output directory")
            report = evaluate_context(
                args.manifest, args.references, secret=os.environ.get("CLUE_REVIEW_KEY", "")
            )
            write(report_path, report)
            emit({"status": "compared", "report": str(report_path)})
            return 0
        article = load_article(args.input, args.case_id)
        if args.command == "dq7":
            outcome = run_dq7(article, args.sentence_id, args.out)
            emit({"status": outcome["status"], "run_id": outcome["run_id"], "result": str(args.out / "result.json")})
            return 0 if outcome["status"] == "scored" else 2
        if args.command == "dq1":
            outcome = run_dq1(article, args.out)
            emit({"status": outcome["status"], "run_id": outcome["run_id"], "result": str(args.out / "result.json")})
            return 0 if outcome["status"] == "ok" else 2
        if args.command == "sentence-quote":
            try:
                citation = resolve_sentence(article, args.sentence_id)
            except ValueError as exc:
                emit({"status": "held", "reasons": str(exc).split(", ")})
                return 2
            emit({"status": "resolved", **citation})
            return 0
        if args.command == "validate":
            outcome = validate_input(article, evaluation=args.evaluation)
            emit(
                {
                    "ok": outcome["ok"],
                    "errors": outcome["errors"],
                    "case_id": article.get("case_id"),
                }
            )
            return 0 if outcome["ok"] else 2
        if args.command == "infer":
            outcome = run_inference(article, read(args.config), args.out, evaluation=args.evaluation)
            emit(
                {
                    "status": outcome["status"],
                    "stage": outcome["stage"],
                    "run_id": outcome["run_id"],
                    "manifest": str(args.out / "run_manifest.json"),
                    "hold_reasons": outcome.get("hold_reasons", []),
                }
            )
            return 0 if outcome["status"] in ("completed", "held") else 2
        if args.command == "review":
            # The reviewer must see the original first, before candidate output is read.
            print("내부 검토 전용 — 원문 선확인", file=__import__("sys").stderr)
            print(
                json.dumps(article, ensure_ascii=False, indent=2),
                file=__import__("sys").stderr,
            )
            if input("원문을 먼저 확인했다면 READ 입력: ").strip() != "READ":
                raise ValueError("original not confirmed")
        candidate = read(args.candidate)
        if not isinstance(candidate, dict):
            raise ValueError("candidate must be an object")
        if args.command == "revise":
            value = revise_candidate(
                article,
                candidate,
                read(args.edits),
                os.environ.get("CLUE_REVIEW_KEY", ""),
            )
            if args.out.exists():
                raise ValueError("new revision directory required")
            args.out.mkdir(parents=True)
            write(args.out / "parent_candidate.json", candidate)
            write(args.out / "candidate.json", value)
            emit({"status": "revised", "analysis_version": value["analysis_version"]})
            return 0
        secret = os.environ.get("CLUE_REVIEW_KEY", "")
        if args.command == "check":
            outcome = check_evidence(article, candidate, evaluation=args.evaluation)
            if args.config:
                context_dir = args.out / "context"
                receipt = run_context_check(
                    article, candidate, read(args.config), context_dir,
                    secret=secret, evaluation=args.evaluation,
                )
                outcome["rule_errors"] = outcome["errors"]
                outcome["errors"] = outcome["rule_errors"] + [
                    e for e in receipt["errors"] if e not in outcome["rule_errors"]
                ]
                outcome["ok"] = outcome["ok"] and receipt["status"] == "passed"
                outcome["context_check_status"] = receipt["status"]
                outcome["context_check"] = str(context_dir / "check.json")
            else:
                outcome["context_check_status"] = "not_run"
            args.out.mkdir(parents=True, exist_ok=True)
            append(
                args.out / "checks.jsonl",
                {
                    "timestamp": time.time(),
                    "case_id": article.get("case_id"),
                    "analysis_id": candidate.get("analysis_id"),
                    **outcome,
                },
            )
            emit(outcome)
            return 0 if outcome["ok"] else 2
        policy = read(args.policy)
        if not isinstance(policy, dict):
            raise ValueError("policy must be an object")
        check_path = args.context_check or args.out / "context" / "check.json"
        context_check = read(check_path) if check_path.is_file() else None
        if args.command == "review":
            if context_check is not None:
                print(
                    json.dumps(context_check, ensure_ascii=False, indent=2),
                    file=__import__("sys").stderr,
                )
            print(
                json.dumps(candidate, ensure_ascii=False, indent=2),
                file=__import__("sys").stderr,
            )
            context = {
                k: input(f"문맥 {k} 일치 확인(y/n): ").strip().lower() == "y"
                for k in sorted(CONTEXT_KEYS)
            }
            decision = input("결정(approve/hold): ").strip()
            reason = input("판단 근거: ").strip()
            record = make_review(
                article,
                candidate,
                policy,
                account=getpass.getuser(),
                secret=secret,
                decision=decision,
                reason=reason,
                context=context,
                context_check=context_check,
            )
            args.out.mkdir(parents=True, exist_ok=True)
            append(args.out / "review_decisions.jsonl", record)
            write(args.out / "review.json", record)
            emit({"decision": decision, "review": str(args.out / "review.json")})
            return 0
        outcome = publish_record(
            article,
            candidate,
            read(args.review) if args.review else None,
            policy,
            args.out,
            secret,
            context_check=context_check,
        )
        emit(outcome)
        return 0 if outcome["status"] == "provided" else 2
    except (ValueError, TypeError, KeyError, OSError, EOFError) as exc:
        # Never echo untrusted input or model text in public error output.
        emit(
            {
                "status": "held",
                "reasons": ["command_failed"],
                "error_type": type(exc).__name__,
            }
        )
        return 2
