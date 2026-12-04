"""Selection-only comparison after #115. All article-level inputs and outputs are private."""
import argparse
from collections import Counter
from copy import copy
from datetime import datetime, timezone
from pathlib import Path
import re
from types import SimpleNamespace
import time

from clue import models
from clue.core import canonical, digest, read_json, rows, validate_article, write_json
from clue.policy import route, signals
from tools.pareto_study.analyze import read_hashed_rows, select
from tools.pareto_study.observations import file_sha, new_file
from tools.pareto_study.policies import policy_grid, required_evidence

EVIDENCE = Path(__file__).resolve().parents[2] / "docs/final_round/evidence"
CRT = EVIDENCE / "article_scoped_crt.json"
PREVIOUS = EVIDENCE / "article_scoped_routing.json"


def checked_index(path, expected_sha):
    items, sha = read_hashed_rows(path)
    if sha != expected_sha or len({r["case_id"] for r in items}) != len(items):
        raise ValueError("file hash or unique IDs differ: " + Path(path).name)
    return {r["case_id"]: r for r in items}


def service_source_sha():
    source = Path(models.__file__).parent
    return digest({p.name: file_sha(p) for p in sorted(source.iterdir())
                   if not p.name.startswith(".") and p.suffix in {".py", ".json"}})


def source_data(study, reuse):
    receipt = read_json(PREVIOUS)
    crt = read_json(CRT)
    old = receipt["a100"]
    expected = receipt["selection"]["inputs"]
    protocol = read_json(EVIDENCE / "pareto_294/protocol.json")
    inputs = checked_index(study / "inputs/selection_300.articles.jsonl", expected["articles_sha256"])
    scores = checked_index(study / "gpu/selection.run/scores.jsonl", expected["scores_sha256"])
    locked = read_json(EVIDENCE / "pareto_294/second.json")
    observed = checked_index(study / "selection_obs/observations.jsonl", locked["observations_sha256"])
    references = checked_index(study / "references/selection_human30.jsonl", locked["selection_reference_sha256"])
    old_raw = checked_index(reuse / "raw.jsonl", old["raw_sha256"])
    old_decisions = checked_index(reuse / "decisions.jsonl", old["case_log_sha256"])
    old_inputs = checked_index(reuse / "preview_inputs.jsonl", old["input_sha256"])
    grid = policy_grid()
    if (len(inputs) != 300 or inputs.keys() != scores.keys() or inputs.keys() != observed.keys()
            or len({x["group"] for x in observed.values()}) != 300 or len(references) != 30
            or len(old_raw) != old["count"] or old_raw.keys() != old_decisions.keys()
            or old_raw.keys() != old_inputs.keys() or file_sha(reuse / "live_summary.json") != old["receipt_sha256"]
            or service_source_sha() != old["source_files_digest"] or file_sha(CRT) != receipt["current_crt_file_sha256"]
            or digest(grid) != protocol["grid"]["canonical_sha256"]):
        raise ValueError("selection, service, grid or reuse receipt mismatch")
    union, delta, current_preview, records = set(), [], set(), {}
    for k, a in inputs.items():
        validate_article(a)
        r, o = scores[k], observed[k]
        if (r["fingerprint"] != crt["fingerprint"] or r["article_hash"] != digest(a)
                or r["version"] != a["version"] or o["version"] != a["version"]
                or o["rights"] is not a["quotation"] or o["output_sha256"] != digest(r)):
            raise ValueError("article version, rights or original output mismatch")
        s = signals(r, crt)
        former = o["signals"]
        prior = dict(former, flags=[f for f in former["flags"] if f != "repeated_failure"])
        # The recorded A100 odds can differ by one ULP on a new CPU. Check all 294 actual decisions.
        if prior["impact"] != s["impact"] or prior["flags"] != s["flags"] or any(
            route(s, p["thresholds"]) != route(prior, p["thresholds"]) for p in grid
        ):
            raise ValueError("routing changed beyond the article-scoped rule")
        records[k] = dict(o, signals=s)
        if route(s, crt["thresholds"]) == "preview":
            current_preview.add(k)
        if required_evidence(s, grid):
            if not a["local_inference"]:
                raise ValueError("local inference not permitted")
            union.add(k)
            if k not in old_raw:
                delta.append({"article": a, "scores": r["scores"], "alt": r["alt"],
                              "fingerprint": r["fingerprint"], "article_hash": r["article_hash"]})
    if current_preview != old_raw.keys() or not current_preview <= union:
        raise ValueError("old results do not match the current policy's preview cohort")
    for k, r in old_raw.items():
        d, a = old_decisions[k], inputs[k]
        if (a != old_inputs[k] or r["article_hash"] != digest(a) or d["version"] != a["version"]
                or d["quotation"] is not a["quotation"] or d["target"] != "preview" or d["reader_preview"]
                or d["verified"] is not bool(r["preview"]) or d["signals"] != records[k]["signals"]):
            raise ValueError("previous decision mismatch")
    for k, ref in references.items():
        if k not in observed or any(ref[f] != observed[k][f] for f in ("version", "group")):
            raise ValueError("reference version or group mismatch")
    delta_bytes = "".join(canonical(row) + "\n" for row in delta)
    import hashlib
    plan = {
        "issue": 116, "schema": "clue-selection-final-routes-v1",
        "service_commit": "c0a2179ee6bc44ee9ca9037e7e68470332cb48b5",
        "service_source_sha256": service_source_sha(), "crt_sha256": file_sha(CRT),
        "fingerprint": crt["fingerprint"], "grid_sha256": digest(grid),
        "input_sha256": expected["articles_sha256"], "selection_scores_sha256": expected["scores_sha256"],
        "selection_observations_sha256": locked["observations_sha256"],
        "reference_sha256": locked["selection_reference_sha256"],
        "reuse_raw_sha256": old["raw_sha256"], "reuse_decisions_sha256": old["case_log_sha256"],
        "delta_input_sha256": hashlib.sha256(delta_bytes.encode()).hexdigest(),
        "selection_n": len(inputs), "policies": len(grid), "union_n": len(union),
        "reuse_n": len(old_raw), "additional_n": len(delta), "union_quote_rights": sum(inputs[k]["quotation"] for k in union),
        "rank": "existing select(); no current C5 decisions; 300 group resamples; no new seal or grant",
    }
    return plan, delta_bytes, records, inputs, scores, list(references.values()), union, old_raw


def prepare(args):
    plan, batch, *_ = source_data(args.study, args.reuse)
    args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    new_file(args.out / "delta.jsonl", batch)
    write_json(args.out / "plan.json", plan)
    print(canonical(plan))


def run_delta(args):
    import torch
    from importlib.metadata import version
    plan = read_json(args.plan)
    device = torch.cuda.get_device_name()
    if (file_sha(args.plan) != args.plan_sha256 or file_sha(args.batch) != plan["delta_input_sha256"]
            or service_source_sha() != plan["service_source_sha256"] or "A100" not in device):
        raise ValueError("frozen delta, service or competition GPU mismatch")
    batch = list(rows(args.batch))
    if len(batch) != plan["additional_n"] or len({row["article"]["case_id"] for row in batch}) != len(batch):
        raise ValueError("additional batch count or ID mismatch")
    args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    started = time.monotonic()
    model = models.configured_models(args)
    if (model.fingerprint != plan["fingerprint"] or model.evidence_profile != "schema_roles"
            or model.citation_version != models.V7_1_R13):
        raise ValueError("different frozen model or evidence instructions")
    receipt = dict(plan_sha256=args.plan_sha256, input_sha256=file_sha(args.batch), gpu=device,
                   fingerprint=model.fingerprint, source_sha256=service_source_sha(),
                   selector=model.evidence_profile, verifier=model.citation_version,
                   runner_sha256=file_sha(__file__), started_utc=datetime.now(timezone.utc).isoformat(),
                   torch=torch.__version__, transformers=version("transformers"), xgrammar=version("xgrammar"),
                   prefix_source="unchanged cached stage 2", new_stage2_inferences=0,
                   model_load_seconds=round(time.monotonic() - started, 3))
    torch.cuda.reset_peak_memory_stats()
    with (args.out / "raw.jsonl").open("x", encoding="utf-8") as f:
        for frozen in batch:
            a = validate_article(frozen["article"])
            if (set(frozen) != {"article","scores","alt","fingerprint","article_hash"} or not a["local_inference"]
                    or frozen["article_hash"] != digest(a) or frozen["fingerprint"] != model.fingerprint
                    or frozen["scores"].keys() != models.QUESTIONS.keys()):
                raise ValueError("ineligible or misbound input")
            # Share the loaded weights. Only the two stage-2 lookups are served from the verified record.
            # LocalModels.process still runs the service's actual extraction, recovery and final verifier.
            continued = copy(model)
            continued.choice = lambda article, k: frozen["scores"][k]
            continued.article_judge = SimpleNamespace(score=lambda article: frozen["alt"])
            raw = continued.process(a)
            if raw["scores"] != frozen["scores"] or raw["alt"] != frozen["alt"] or "generation" not in raw:
                raise ValueError("cached score or evidence continuation mismatch")
            f.write(canonical(raw) + "\n")
            f.flush()
    receipt.update(completed=True, articles=len(batch), raw_sha256=file_sha(args.out / "raw.jsonl"),
                   seconds_including_load=round(time.monotonic() - started, 3),
                   peak_allocated_bytes=torch.cuda.max_memory_allocated(),
                   completed_utc=datetime.now(timezone.utc).isoformat())
    write_json(args.out / "receipt.json", receipt)
    print(canonical(receipt))


def gate_outcome(raw, article, cached):
    if (raw["article_hash"] != digest(article) or raw["fingerprint"] != cached["fingerprint"]
            or raw["scores"] != cached["scores"] or raw["alt"] != cached["alt"]
            or raw["case_id"] != article["case_id"] or "evidence_skipped" in raw or "generation" not in raw):
        raise ValueError("unmatched or missing ④/⑤ execution")
    reached = "selection" in raw["seconds"]
    passed = bool(raw["preview"])
    errors = raw["errors"]
    if not reached and not errors.get("generate"):
        raise ValueError("missing selection with no generation failure")
    failed = next(((stage, errors[stage]) for stage in ("generate", "selection", "evidence") if stage in errors), None)
    if (passed and not reached) or passed == bool(failed):
        raise ValueError("contradictory evidence outcome")
    if failed and not re.fullmatch(r"[a-z0-9_]+", failed[1]):
        raise ValueError("unmapped private failure reason")
    return {"evidence_evaluated": True, "gate_reached": reached, "evidence_ok": passed,
            "evidence_reason": failed[1] if failed else None, "output_sha256": digest(raw)}, failed


def summarize(args):
    plan, _, observations, articles, scores, refs, union, old = source_data(args.study, args.reuse)
    run = read_json(args.run / "receipt.json")
    if (plan != read_json(args.plan) or file_sha(args.plan) != run["plan_sha256"] or not run["completed"]
            or run["input_sha256"] != plan["delta_input_sha256"] or run["fingerprint"] != plan["fingerprint"]
            or run["source_sha256"] != plan["service_source_sha256"] or "A100" not in run["gpu"]
            or run["runner_sha256"] != file_sha(__file__)
            or run["selector"] != "schema_roles" or run["verifier"] != models.V7_1_R13):
        raise ValueError("run receipt differs from prepared cohort or runner")
    added = checked_index(args.run / "raw.jsonl", run["raw_sha256"])
    if old.keys() & added.keys() or old.keys() | added.keys() != union or len(added) != run["articles"]:
        raise ValueError("missing, extra or repeated evidence execution")
    failures, success = {}, {}
    for cohort, raw in (("reused", old), ("additional", added)):
        failure_counts = Counter()
        success[cohort] = 0
        for k, record in raw.items():
            outcome, error = gate_outcome(record, articles[k], scores[k])
            observations[k].update(outcome)
            if error:
                failure_counts["/".join(error)] += 1
            else:
                success[cohort] += 1
        failures[cohort] = dict(failure_counts)
    report, private = select(list(observations.values()), refs)
    args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    report["followup"] = dict(plan, additional_run=run, failures=failures, technical_pass=success,
                              original_seal_used=False, reader_release_authorized=False)
    write_json(args.out / "public.json", report)
    write_json(args.out / "private.json", private)
    print(canonical({"decision":report["decision"], "priority":report["shadow_priority_ids"],
                     "patterns":report["pattern_count"], "failures":failures, "passed":success}))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    for name, fn in (("prepare", prepare), ("run", run_delta), ("summarize", summarize)):
        q = sub.add_parser(name)
        q.set_defaults(func=fn)
        q.add_argument("--out", type=Path, required=True)
        if name != "run":
            q.add_argument("--study", type=Path, required=True)
            q.add_argument("--reuse", type=Path, required=True)
        if name != "prepare":
            q.add_argument("--plan", type=Path, required=True)
        if name == "summarize":
            q.add_argument("--run", type=Path, required=True)
        if name == "run":
            q.add_argument("--batch", type=Path, required=True)
            q.add_argument("--plan-sha256", required=True)
            for field in ("ax-dir","nli-dir","citation-nli-dir","article-judge-dir"):
                q.add_argument("--" + field, required=True)
            q.set_defaults(device="cuda", legacy_sentence_judge=False)
    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
