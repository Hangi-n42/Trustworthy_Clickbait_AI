"""Private A100 route trial over the unchanged CLUE submission models."""
import argparse
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import os
from pathlib import Path
import platform
import re
import time

from clue import models
from clue.core import canonical, digest, strict_json, validate_article, write_json
from clue.policy import signals, validate_crt
from tools.pareto_study.policies import HUMAN_ALL, policy_grid, required_evidence


def utc():
    return datetime.now(timezone.utc).isoformat()


def checked_bytes(path, expected):
    data = Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"SHA256 mismatch: {Path(path).name}")
    return data


def policy_rows(value, stage):
    policies = value["policies"] if isinstance(value, dict) else value
    if not isinstance(policies, list):
        raise ValueError("expected_policy_list")
    grid = {p["id"]: p for p in policy_grid()}
    if stage == "sealed" and not policies:
        raise ValueError("explicit_frozen_policy_or_all_human_baseline_required")
    ids = [p["id"] for p in policies]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate_policy")
    if stage == "selection" and set(ids) != set(grid):
        raise ValueError("selection_requires_the_294_frozen_policies")
    if stage == "sealed" and (len(ids) > 2 or ("HUMAN_ALL" in ids and len(ids) != 1)):
        raise ValueError("sealed_requires_at_most_two_frozen_policies_or_human_all")
    for p in policies:
        official = HUMAN_ALL if p["id"] == "HUMAN_ALL" else grid.get(p["id"])
        if official is None or p["thresholds"] != official["thresholds"] or (
            p.get("settings_sha256", official["settings_sha256"]) != official["settings_sha256"]
        ):
            raise ValueError("unknown_or_changed_policy")
    return policies


def get_config(args):
    if not re.fullmatch("[0-9a-f]{40}", args.code_sha):
        raise ValueError("full_execution_commit_required")
    if args.stage == "calibration":
        if any((args.crt, args.crt_sha256, args.policies, args.policies_sha256, args.freeze,
                args.freeze_sha256, args.sealed_ledger)):
            raise ValueError("calibration_precedes_policy_comparison")
        return None, [], None
    if not all((args.crt, args.crt_sha256, args.policies, args.policies_sha256)):
        raise ValueError("fixed_CRT_and_policies_required")
    crt = validate_crt(strict_json(checked_bytes(args.crt, args.crt_sha256)))
    pols = policy_rows(strict_json(checked_bytes(args.policies, args.policies_sha256)), args.stage)
    if args.stage == "selection":
        if args.freeze or args.freeze_sha256 or args.sealed_ledger:
            raise ValueError("seal_arguments_require_sealed_stage")
        return crt, pols, None
    if not all((args.freeze, args.freeze_sha256, args.sealed_ledger)):
        raise ValueError("sealed_requires_second_freeze_and_shared_single_use_ledger")
    freeze = strict_json(checked_bytes(args.freeze, args.freeze_sha256))
    for key, expected in {"input_sha256": args.input_sha256, "crt_sha256": args.crt_sha256,
                          "policies_sha256": args.policies_sha256, "model_fingerprint": crt["fingerprint"],
                          "code_sha": args.code_sha}.items():
        if freeze.get(key) != expected:
            raise ValueError(f"second_freeze_mismatch:{key}")
    if (freeze.get("schema") != "CLUE-frozen-new-300-route-only-v1" or
            freeze.get("policy_ids") != [p["id"] for p in pols]):
        raise ValueError("second_freeze_schema_or_policy_ids")
    for key in ("runtime_sha256","service_source_sha256","runner_sha256","prompt_sha256"):
        if not re.fullmatch("[0-9a-f]{64}", str(freeze.get(key, ""))):
            raise ValueError("missing_second_freeze_fingerprint:" + key)
    return crt, pols, freeze


def claim_once(ledger, input_sha, receipt):
    ledger.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (ledger / (input_sha + ".claim.json")).open("x", encoding="utf-8") as stream:
        stream.write(canonical(receipt) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def run_article(model, article, crt, policies):
    before = None

    def skip(partial):
        nonlocal before
        before = signals(partial, crt)
        return not required_evidence(before, policies)

    result = model.process(article, skip_evidence=skip if crt is not None else None)
    if result["article_hash"] != digest(article) or result["fingerprint"] != model.fingerprint:
        raise ValueError("article_or_model_binding_mismatch")
    errors = result["errors"]
    if "evidence_skipped" in result:
        result["evidence_skipped"] = "no_tested_policy_requested_explanation"
    if crt is not None:
        if before is None and "input" not in errors:
            raise ValueError("missing_pre_evidence_routing_record")
        result["signals"] = before if before is not None else signals(result, crt)
    attempted = "evidence_skipped" not in result and "input" not in errors
    result["evidence_evaluated"] = attempted
    result["gate_reached"] = attempted and "selection" in result["seconds"]
    result["evidence_ok"] = bool(result.get("preview")) if attempted else None
    result["evidence_reason"] = next(
        (errors[k] for k in ("input", "generate", "selection", "evidence") if k in errors),
        result.get("evidence_skipped"),
    )
    result["version"] = article["version"]
    result["rights"] = article["quotation"]
    return result


def run(args):
    import torch

    crt, policies, freeze = get_config(args)
    if not torch.cuda.is_available() or "A100" not in torch.cuda.get_device_name():
        raise ValueError("competition_A100_required")
    args.out.mkdir(parents=True, exist_ok=False, mode=0o700)
    info = {"status": "initializing", "start_utc": utc(), "stage": args.stage,
            "code_sha": args.code_sha, "input_sha256": args.input_sha256,
            "crt_sha256": args.crt_sha256, "policies_sha256": args.policies_sha256,
            "freeze_sha256": args.freeze_sha256, "human_actions_generated": False}
    progress = args.out / "run.json"
    write_json(progress, info)
    started = time.perf_counter()
    n = 0
    try:
        # Use the service defaults. configured_models verifies every required model file.
        model = models.configured_models(args)
        if model.evidence_profile != "schema_roles" or model.citation_version != models.V7_1_R13:
            raise ValueError("service_default_moved")
        if crt and crt["fingerprint"] != model.fingerprint:
            raise ValueError("calibration_model_fingerprint_mismatch")
        runtime = {"gpu": torch.cuda.get_device_name(), "python": platform.python_version(),
                   "torch": torch.__version__, "cuda": torch.version.cuda,
                   "transformers": version("transformers"), "xgrammar": version("xgrammar"),
                   "kiwipiepy": version("kiwipiepy"), "ax_dtype": str(model.ax.dtype),
                   "article_dtype": str(model.article_judge.model.dtype),
                   "format": model.format_decoder.fingerprint}
        source_dir = Path(models.__file__).parent
        service_sha = digest({p.name: models.hash_file(p) for p in sorted(source_dir.iterdir())
                              if p.suffix in {".py", ".json"}})
        info.update(fingerprint=model.fingerprint, files=model.files, runtime=runtime,
                    runtime_sha256=digest(runtime), service_source_sha256=service_sha,
                    runner_sha256=models.hash_file(__file__),
                    prompt_sha256=digest([models.QUESTIONS, models.CHOICE_SYSTEMS,
                                         model.grouped_prompt, model.missing_prompt,
                                         model.article_judge.fingerprint]),
                    evidence_profile=model.evidence_profile, citation_version=model.citation_version,
                    model_load_seconds=round(time.perf_counter() - started, 3))
        if freeze:
            for key in ("runtime_sha256", "service_source_sha256", "runner_sha256", "prompt_sha256"):
                if freeze[key] != info[key]:
                    raise ValueError(f"sealed_runtime_changed:{key}")
        raw = checked_bytes(args.input, args.input_sha256)
        if freeze:
            claim_once(args.sealed_ledger, args.input_sha256, dict(info, claimed_utc=utc()))
        articles = [validate_article(strict_json(line)) for line in raw.splitlines() if line.strip()]
        if len(articles) != 300 or len({a["case_id"] for a in articles}) != 300:
            raise ValueError("expected_300_unique_article_ids")
        info.update(status="running", input_digest=digest(articles))
        write_json(progress, info)
        torch.cuda.reset_peak_memory_stats()
        with (args.out / "scores.jsonl").open("x", encoding="utf-8") as out:
            for article in articles:
                result = run_article(model, article, crt, policies)
                out.write(canonical(result) + "\n")
                out.flush()
                n += 1
                print(f"{args.stage} {n}/{len(articles)}", flush=True)
        info.update(status="completed", complete=True, scores_sha256=models.hash_file(out.name),
                    gpu_peak_alloc_bytes=torch.cuda.max_memory_allocated(),
                    gpu_peak_reserved_bytes=torch.cuda.max_memory_reserved())
    except BaseException as exc:
        info.update(status="failed", complete=False, error=f"{type(exc).__name__}: {exc}"[:500])
        raise
    finally:
        info.update(finish_utc=utc(), article_count=n, seconds=round(time.perf_counter()-started, 3))
        write_json(progress, info)
    if freeze:
        finished = args.sealed_ledger / (args.input_sha256 + ".complete.json")
        with finished.open("x", encoding="utf-8") as stream:
            stream.write(canonical({"run_sha256": models.hash_file(progress), "completed_utc": utc(),
                                    "article_count": n, "scores_sha256": info["scores_sha256"]}) + "\n")
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("calibration", "selection", "sealed"), required=True)
    for name in ("input", "out", "ax-dir", "nli-dir", "citation-nli-dir", "article-judge-dir"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("crt", "policies", "freeze", "sealed-ledger"):
        parser.add_argument("--" + name, type=Path)
    for name in ("input-sha256", "code-sha"):
        parser.add_argument("--" + name, required=True)
    for name in ("crt-sha256", "policies-sha256", "freeze-sha256"):
        parser.add_argument("--" + name)
    parser.set_defaults(device="cuda", legacy_sentence_judge=False)
    args = parser.parse_args()
    os.umask(0o077)
    run(args)


if __name__ == "__main__":
    main()
