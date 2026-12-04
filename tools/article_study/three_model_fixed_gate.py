"""Replay first nominations and frozen reference bundles through the production r13 verifier.

Only aggregate.json may be shared. Detailed coverage, rejected edges, reproduction
hashes and the technical preview are retained in the private directory. No step in
this program approves an article for publication or chooses replacement quotes.
"""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from inspect import getsource
import os
from pathlib import Path
import time

from clue.citation import VERSION, V7_1_R13, fixed_record, inspect_record, parts_of, result_preview
from clue.core import canonical, digest, read_json, rows, sentences, strict_json, validate_article, validate_candidate
from clue.models import hash_file, linked_candidate, parse_model_json
from clue.selection import MAX_NOMINATIONS

if __package__:
    from .grade_three_model_diagnosis import MODEL_PROFILES
else:
    from grade_three_model_diagnosis import MODEL_PROFILES


# The original reference-only A100 run predates separate verifier/runner fingerprints.
INITIAL_REFERENCE_AGGREGATE = "a7d22492f5fc189dc486862fb315b918efc72a0298496f099f3d255ec80dadaf"
INITIAL_SCORER = "dd4893ac69cc42e7dc2e3f7436dad9968216b3beaa70895cc3f76db5613c98f9"
INITIAL_GATE_CHECK = "bc568a544405cd20a11c80629e98dc3aff1c2719afa1fad1c5b925bc0137531a"


def reference_cache(path, frozen_hashes, runtime):
    aggregate_bytes = (path / "aggregate.json").read_bytes()
    summary = strict_json(aggregate_bytes)
    private_bytes = (path / "private.jsonl").read_bytes()
    if (summary["version"] != V7_1_R13 or summary["recovery"] is not False or summary["reselection"] is not False
            or summary["inputs"] != frozen_hashes or sha256(private_bytes).hexdigest() != summary["private_details_sha256"]):
        raise ValueError("incompatible reference snapshot")
    old = summary["runtime"]
    scorer = old.get("scoring_implementation")
    check = old.get("fixed_check_sha256")
    if scorer is None and sha256(aggregate_bytes).hexdigest() == INITIAL_REFERENCE_AGGREGATE:
        scorer, check = INITIAL_SCORER, INITIAL_GATE_CHECK
    fields = ("device", "torch", "transformers", "nli_snapshot_sha256", "ko_snapshot_sha256", "cross_snapshot_sha256")
    if not scorer or runtime.get("scoring_implementation") != scorer or not check or runtime.get("fixed_check_sha256") != check or any(
        not old.get(field) or old[field] != runtime.get(field) for field in fields
    ):
        raise ValueError("reference verifier implementation, weights or runtime mismatch")
    cache = {}
    for line in private_bytes.splitlines():
        entry = strict_json(line)
        if entry["id"] in cache or entry["arm"] not in ("preinference_source_checked_analyst", "historical_frozen_probe"):
            raise ValueError("unexpected or duplicate cached reference")
        cache[entry["id"]] = entry
    return cache, summary["private_details_sha256"]


class FixedGate:
    """Cache identical article/version/candidate evaluations. Keep order and roles in the key."""

    def __init__(self, score):
        self.score = score
        self.seen = {}

    def check(self, article, candidate):
        key = digest([V7_1_R13, article, candidate, False])
        if key in self.seen:
            return dict(self.seen[key], cached=True)
        result = dict(binding=key, cached=False, status="held", stage="05_candidate_contract",
                      reason=None, semantic_requests=0, record=None, inspection=None, preview=None)
        started = time.monotonic()

        def counted(premise, claim):
            result["semantic_requests"] += 1
            return self.score(premise, claim)

        try:
            validate_candidate(article, candidate)
            result["stage"] = "05_fixed_record"
            record = fixed_record(article, candidate, counted, version=V7_1_R13, recovery=False)
            result["record"] = record
            if record["binding"] != key:
                raise RuntimeError("wrong fixed bundle binding")
            result["stage"] = "05_claim_coverage" if record["matrix"] else "05_financial_rules"
            result["inspection"] = inspect_record(article, candidate, record)
            result["reason"] = result["inspection"]["reason"]
            if result["reason"] is None:
                result["stage"] = "05_final_role"
                result["preview"] = result_preview(article, {
                    "fingerprint": V7_1_R13 + ":docp1-v1:three-model-fixed",
                    "candidate": candidate, "citation_record": record,
                })
                result.update(status="pass", stage="05_complete")
        except ValueError as exc:
            result["reason"] = str(exc)
            if result["stage"] == "05_fixed_record":
                # A length/numeric failure is no verdict about the meaning of a quote.
                result["status"] = "unassessed"
        result["uncached_seconds"] = time.monotonic() - started
        self.seen[key] = result
        return result


def source_alignment(links, reference):
    """Compare to precommitted sufficient sets only. An unlisted witness is unresolved."""
    result = []
    if not reference:
        return result
    for i, key in enumerate(reference["edges"], 1):
        row = links.get(i)
        if row is None:
            result.append("unavailable")
            continue
        role = key["role"]
        if role == "insufficient":
            result.append("unsupported_claim_nominated" if row["support"] or row["counter"] else "expected_empty")
            continue
        target = set(row[role])
        opposite = set(row["support" if role == "counter" else "counter"])
        sets = [set(ids) for ids in key["sufficient"]]
        if any(ids <= opposite for ids in sets):
            result.append("documented_witness_wrong_role")
        elif not target:
            result.append("required_role_missing")
        elif any(target == ids for ids in sets) and not opposite:
            result.append("exact_documented_witness")
        elif any(ids <= target for ids in sets):
            result.append("documented_witness_plus_unassessed_nominations")
        else:
            result.append("alternate_witness_unassessed")
    return result


def usable_rows(article, proposal):
    """Inspect individually interpretable *first* links even when the entire schema failed."""
    if not isinstance(proposal, dict) or not isinstance(proposal.get("links"), list):
        return {}
    parts = parts_of(article["title"])
    count = len(sentences(article["body"]))
    first = proposal["links"]
    ns = Counter(v["part"] for v in first if isinstance(v, dict) and type(v.get("part")) is int)
    valid = {}
    for row in first:
        if not isinstance(row, dict) or set(row) != {"part", "support", "counter"}:
            continue
        n = row["part"]
        if type(n) is not int or not 1 <= n <= len(parts) or ns[n] != 1:
            continue
        lists = [row[r] for r in ("support", "counter")]
        if any(not isinstance(ids, list) or any(type(i) is not int or not 1 <= i <= count for i in ids)
               or len(set(ids)) != len(ids) for ids in lists):
            continue
        if not set(row["support"]) & set(row["counter"]):
            valid[n] = row
    return valid


def first_run(article, raw_row, reference, gate):
    reject = {"status": "not_run", "stage": "04_first_response", "semantic_requests": 0,
              "reason": "model_row_missing", "preview": None}
    if raw_row is None:
        return dict(gate=reject, source_alignment=[], first_valid_links={})
    if (raw_row["id"] != article["case_id"] or raw_row["article_hash"] != digest(article)
            or raw_row["source_version"] != article["version"] or raw_row["part_texts"] != parts_of(article["title"])):
        raise ValueError("raw response source or claim split mismatch")
    trace, candidate, proposal, error = raw_row["trace"], None, None, None
    raw = trace.get("raw")
    if raw is None:
        error = "no_first_response"
    else:
        try:
            proposal = parse_model_json(raw)
        except ValueError:
            error = "invalid_first_json"
        if error is None:
            try:
                candidate = linked_candidate(article, raw_row["part_texts"], proposal,
                                             nomination_limit=MAX_NOMINATIONS)
            except (ValueError, TypeError, KeyError) as exc:
                error = str(exc) if isinstance(exc, ValueError) else "claim_links_schema"
    if proposal != raw_row["proposal"] or candidate != raw_row["first_candidate"]:
        raise ValueError("saved nomination differs from first raw response")
    links = usable_rows(article, proposal)
    main = gate.check(article, candidate) if candidate is not None and trace.get("format_complete") is True else (
        dict(reject, reason=error or "first_grammar_incomplete")
    )
    return {
        "first_raw_sha256": sha256(raw.encode()).hexdigest() if raw is not None else None,
        "first_generation": {
            "reported_error": raw_row.get("first_error"), "request_error": trace.get("request_error"),
            "format_complete": trace.get("format_complete"), "ended_with_eos": trace.get("ended_with_eos"),
            "generated_tokens": trace.get("generated_tokens"), "max_new_tokens": trace.get("max_new_tokens"),
        },
        "source_record_digest": digest(raw_row), "candidate": candidate,
        "first_valid_links": links, "source_alignment": source_alignment(links, reference),
        "first_candidate_sha256": digest(candidate) if candidate is not None else None,
        "eventual_candidate_sha256": digest(raw_row["final_candidate"]) if raw_row["final_candidate"] is not None else None,
        "gate": main,
    }


def interpretation(result, reference, alternative_pass):
    if not reference:
        return "reference_unavailable"
    check = result["gate"]
    if check["status"] in ("not_run","unassessed"):
        return "first_contract_or_execution_unassessed"
    edges = result["source_alignment"]
    has_unverifiable_claim = any(e["role"] == "insufficient" for e in reference["edges"])
    documented = bool(edges) and all(s == "exact_documented_witness" for s in edges)
    if check["stage"] == "05_candidate_contract" and check["reason"] != "no_evidence":
        return ("documented_nomination_exceeds_bundle_contract" if documented and check["reason"] == "invalid_sentence_list"
                else "candidate_contract_no_semantic_verdict")
    if "unsupported_claim_nominated" in edges or "documented_witness_wrong_role" in edges:
        if check["status"] == "pass":
            display = {i: row for i, row in enumerate(check["preview"]["coverage"], 1)}
            if any(s in ("unsupported_claim_nominated", "documented_witness_wrong_role")
                   for s in source_alignment(display, reference)):
                return "incorrect_nomination_and_incorrect_gate_coverage_against_key"
            return "incorrect_nomination_check_displayed_links"
        return "incorrect_nomination_held"
    if has_unverifiable_claim:
        if check["status"] == "pass":
            return "check_preview_for_unverified_claim"
        return "hold_matches_incomplete_title"
    if documented:
        if check["status"] == "pass":
            return "documented_nomination_passed"
        return "documented_nomination_rejected_by_gate"
    if "required_role_missing" in edges and alternative_pass:
        if check["status"] == "pass":
            return "missing_first_role_but_gate_formed_preview_check_displayed_links"
        return "required_role_missing_reference_passed"
    return "alternate_or_additional_quotes_need_source_check"


def run(args, score, runtime):
    articles = {}
    for row in rows(args.articles):
        a = validate_article(row)
        if a["case_id"] in articles or not a["local_inference"]:
            raise ValueError("duplicate or unauthorized article")
        articles[a["case_id"]] = a
    references = read_json(args.references)
    if not set(references) <= articles.keys():
        raise ValueError("reference IDs absent from article manifest")
    lock_path = args.lock or args.articles.with_name("data.sha256")
    locked = {name: h for h, name in (line.split(maxsplit=1) for line in lock_path.read_text().splitlines())}
    hashes = {}
    for path in (args.articles, args.fixed, args.references):
        hashes[path.name] = hash_file(path)
        if locked.get(path.name) != hashes[path.name]:
            raise ValueError("preregistered inputs changed: " + path.name)
    old_refs, old_refs_hash = {}, None
    if getattr(args, "reuse_references", None) is not None:
        old_refs, old_refs_hash = reference_cache(args.reuse_references, hashes, runtime)
    arms = {}
    for arg in args.arms:
        name, sep, dirname = arg.partition("=")
        if not sep or name in arms or not any(arms.keys() | {name} <= set(profile) for profile in MODEL_PROFILES.values()):
            raise ValueError("invalid, mixed-profile or duplicate arm")
        path = Path(dirname)
        environment_bytes = (path/"environment.json").read_bytes()
        raw_bytes = (path/"raw.jsonl").read_bytes()
        meta = strict_json(environment_bytes)
        if meta["name"] != name or meta["input_sha256"] != hashes[args.articles.name]:
            raise ValueError("model run input fingerprint mismatch")
        arm = {}
        for line in raw_bytes.splitlines():
            if not line.strip():
                continue
            row = strict_json(line)
            if row["id"] not in articles or row["id"] in arm:
                raise ValueError("unexpected or duplicate generation row")
            arm[row["id"]] = row
        arms[name] = arm
        hashes[name + "_raw"] = sha256(raw_bytes).hexdigest()
        hashes[name + "_environment"] = sha256(environment_bytes).hexdigest()

    args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    gate = FixedGate(score)
    stages, reasons, interpretations = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    ref_passes = defaultdict(list)
    reused = 0
    target = args.out/"private.jsonl"
    with target.open("x") as dest:
        def save(arm, item):
            check = item["gate"]
            dest.write(canonical(dict(arm=arm, **item)) + "\n")
            dest.flush()
            stages[arm][check["stage"]] += 1
            reasons[arm][check["reason"] or "pass"] += 1
            if "interpretation" in item:
                interpretations[arm][item["interpretation"]] += 1

        seen = set()
        for row in rows(args.fixed):
            a, cid, kind = validate_article(row["article"]), row["id"], row["reference_type"]
            if cid in seen or not a["local_inference"] or kind not in (
                "preinference_source_checked_analyst", "historical_frozen_probe"
            ):
                raise ValueError("invalid fixed probe")
            seen.add(cid)
            key = a["case_id"]
            if old_refs_hash is not None:
                previous = old_refs.pop(cid, None)
                binding = digest([V7_1_R13, a, row["candidate"], False])
                if (previous is None or previous["arm"] != kind or previous["article_hash"] != digest(a)
                        or previous["candidate"] != row["candidate"] or previous["gate"]["binding"] != binding):
                    raise ValueError("cached reference source, nomination or version mismatch")
                old_check = previous["gate"]
                if old_check["status"] in ("pass", "held"):
                    gate.seen[binding] = old_check
                    reused += 1
            check = gate.check(a, row["candidate"])
            if kind == "preinference_source_checked_analyst":
                if key not in references or digest(a) != digest(articles[key]):
                    raise ValueError("reference attached to a different article")
                ref_passes[key].append(check["status"] == "pass")
            save(kind, dict(id=cid, article_hash=digest(a), candidate=row["candidate"], gate=check))
        if set(ref_passes) != set(references) or old_refs:
            raise ValueError("missing frozen reference probe")
        for name, raw in arms.items():
            for key,a in articles.items():
                ref = references.get(key)
                rec = first_run(a, raw.get(key), ref, gate)
                rec["fixed_reference_passes"] = sum(ref_passes.get(key, ()))
                rec["fixed_reference_bundles"] = len(ref_passes.get(key, ()))
                rec["interpretation"] = interpretation(rec, ref, bool(rec["fixed_reference_passes"]))
                save(name, dict(id=key, article_hash=digest(a), source_version=a["version"], **rec))
    summary = dict(version=V7_1_R13, recovery=False, reselection=False, runtime=runtime,
                   inputs=hashes, stages=stages, reasons=reasons, interpretation=interpretations,
                   unique_checked_bundles=len(gate.seen), private_details_sha256=hash_file(target))
    if old_refs_hash is not None:
        summary.update(reused_reference_details_sha256=old_refs_hash, reused_reference_rows=reused)
    (args.out/"aggregate.json").write_text(canonical(summary)+"\n")


def main():
    import torch
    import transformers
    from claim_ablation import load_score

    p = argparse.ArgumentParser(description=__doc__)
    for key in ("articles","fixed","references","citation-models","out"):
        p.add_argument("--"+key, type=Path, required=True)
    p.add_argument("--lock", type=Path, help="Original preregistered SHA-256 index (default beside articles)")
    p.add_argument("--arms", nargs="*", default=[], metavar="MODEL=RUN_DIRECTORY")
    p.add_argument("--reuse-references", type=Path, help="Verified reference-only r13 output from the same frozen run")
    args = p.parse_args()
    os.umask(0o077)
    if VERSION != V7_1_R13 or not torch.cuda.is_available() or "A100" not in torch.cuda.get_device_name():
        raise RuntimeError("requires frozen r13 and the competition A100")
    score = load_score(args.citation_models/"nli", args.citation_models)
    code = Path(__file__).resolve().parents[2]
    files = [*sorted((code/"src/clue").glob("*.py")), *sorted((code/"src/clue").glob("*.json")),
             Path(__file__).resolve().with_name("claim_ablation.py")]
    scorer_files = {str(f.relative_to(code)):hash_file(f) for f in files}
    runner = Path(__file__).resolve()
    runtime = dict(device=torch.cuda.get_device_name(), torch=torch.__version__, transformers=transformers.__version__,
                   scoring_implementation=digest(scorer_files),
                   fixed_check_sha256=sha256(getsource(FixedGate.check).encode()).hexdigest(),
                   implementation=digest({**scorer_files, str(runner.relative_to(code)):hash_file(runner)}),
                   nli_snapshot_sha256=hash_file(code/"src/clue/model_files.json"),
                   ko_snapshot_sha256=hash_file(code/"src/clue/citation_weights.json"),
                   cross_snapshot_sha256=hash_file(code/"src/clue/citation_cross_weights.json"))
    run(args, score, runtime)


if __name__ == "__main__":
    main()
