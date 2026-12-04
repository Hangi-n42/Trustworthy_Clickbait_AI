"""Compare the fixed B format trials. Input and claim references stay local; output is aggregate only."""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
from pathlib import Path

from clue import evidence_format
from clue.citation import parts_of
from clue.core import canonical, digest, read_json, rows, sentences
from clue.models import extraction_prompts
from clue.selection import MAX_NOMINATIONS

if __package__:
    from . import grade_evidence_prompts as grader, grade_sentence_audit as source_grader
else:
    import grade_evidence_prompts as grader
    import grade_sentence_audit as source_grader

TRIALS = ("roles", "reason_first", "schema_roles")
HISTORY = {
    "baseline": "fba8b931cacb1aab867efa6ffc445e2f11ac352cea6bd3d0603b33930896c6b7",
    "roles": "290bde863d5715f14fb8f7378353e41c0c06e805412fc1c65b70b554f462edae",
}
CORE_PACKAGES = ("torch", "transformers", "kiwipiepy")


@dataclass
class Observation:
    counts: dict
    state: str
    wrong_edges: set
    source: dict | None


def token_counts(trace, *, required, constrained):
    """A raw response at the token cap and a pre-generation input rejection are distinct outcomes."""
    if "raw" not in trace:
        return {}
    fields = ("generated_tokens", "max_new_tokens", "ended_with_eos")
    if not required and not any(k in trace for k in fields):
        return {}
    used, cap, eos = (trace.get(k) for k in fields)
    if (type(used) is not int or type(cap) is not int or not 0 <= used <= cap or cap < 1
            or type(eos) is not bool):
        raise ValueError("invalid_generation_telemetry")
    if constrained and type(trace.get("format_complete")) is not bool:
        raise ValueError("missing_format_completion")
    return {"measured": 1, "generated_tokens": used, "output_cap_without_eos": used == cap and not eos,
            "format_unfinished": constrained and not trace["format_complete"]}


def assess(result, article, ref, claims=None, *, measured=True, constrained=False):
    metrics = grader.score(result, article, ref)
    trace = result.get("generation") or {}
    parts = len(parts_of(article["title"]))
    first, complete, _, _ = grader.first_links(trace, parts, len(sentences(article["body"])))
    tokens = token_counts(trace, required=measured, constrained=constrained)
    if metrics["first_json_failure"]:
        # Diagnostic only; concatenated objects remain an invalid first response.
        try:
            text = trace["raw"].strip()
            parsed, end = json.JSONDecoder().raw_decode(text)
            metrics["first_multiple_json_objects"] = isinstance(parsed, dict) and isinstance(
                json.loads(text[end:].strip()), dict
            )
        except (AttributeError, TypeError, ValueError):
            metrics["first_multiple_json_objects"] = False
    stopped = tokens.get("output_cap_without_eos") or tokens.get("format_unfinished")
    per_part = Counter((part, role) for part, role, _ in first or ())
    if metrics["first_no_response"]:
        state = "no_response"
    elif stopped:
        state = "unfinished_generation"
    elif first is None:
        state = "invalid_format"
    elif not complete:
        state = "missing_part"
    elif metrics["role_conflict"] or max(per_part.values(), default=0) > MAX_NOMINATIONS:
        state = "unusable_nomination"
    elif not first:
        state = "empty"
    elif metrics["over_article"]:
        state = "over_two"
    else:
        state = "bounded_nonempty"
    usable = state in ("empty", "over_two", "bounded_nonempty")
    metrics.update({f"first_{k}": v for k, v in tokens.items()})
    followups = trace.get("requests", [])
    metrics["followup_requests"] = len(followups)
    for follow in followups:
        for k, v in token_counts(follow, required=measured, constrained=constrained).items():
            metrics["followup_" + k] = metrics.get("followup_" + k, 0) + v

    metrics.update(first_unusable=not usable, usable_empty=state == "empty",
                   usable_nonempty=usable and bool(first), bounded_nonempty=state == "bounded_nonempty")
    # A real retained technical preview is counted even if its first response was held.
    # The old parser's syntactic counts remain visible alongside the stricter first-response outcomes.
    metrics["stage5_selection_ran"] = "selection" in result
    for key in ("generate", "selection", "total"):
        if key in result.get("seconds", {}):
            metrics[f"{key}_milliseconds"] = round(result["seconds"][key] * 1000)
            metrics[f"{key}_timed_cases"] = 1
    wrong = set()
    if ref["alternatives"] is not None:
        alternatives = [grader.edges(alt) for alt in ref["alternatives"]]
        allowed = set.union(*alternatives)
        wrong = (first or set()) - allowed
        metrics.update(usable_exact=usable and metrics["exact"],
                       usable_justified_empty=state == "empty" and not allowed,
                       complete_positive_witness=usable and any(alt and alt <= first for alt in alternatives),
                       wrong_support=any(role == "support" for _, role, _ in wrong))
    source = None
    if claims is not None:
        preview = result.get("preview")
        shown = None if preview is None else grader.edges(preview["coverage"])
        # The frozen source audit can still examine partial, otherwise parseable first nominations.
        # A length-stopped response cannot be used for a deletion audit, even when its text parses.
        source = source_grader.grade_selection(None if stopped else first, complete,
                                               metrics["over_article"] and not stopped, shown, claims)
        if not usable and source["status"] in ("exact", "justified_empty"):
            raise ValueError("unusable_response_scored_as_source_match")
    return Observation(metrics, state, wrong, source)


def groups(ref, article):
    cohort = ref["cohort"]
    if cohort == "real":
        return ("real", f"real/{len(parts_of(article['title']))}_part")
    return ("constructed", cohort, f"{cohort}/{ref['kind']}")


def transitions(before, after):
    change = Counter({f"first_outcome/{before.state}/{after.state}": 1})
    for key in ("format_failure", "first_unusable", "empty", "over_article", "verified",
                "usable_exact", "complete_positive_witness", "unsupported_preview"):
        if key in before.counts and before.counts[key] != after.counts[key]:
            change[key + ("_gained" if after.counts[key] else "_lost")] += 1
    if before.counts["format_failure"]:
        change["past_format_failure_to/" + after.state] += 1
    if before.counts.get("usable_exact") and before.counts["usable_nonempty"] and after.state == "empty":
        change["exact_nonempty_to_empty"] += 1
    if before.source and before.source["status"] == "exact" and after.state == "empty":
        change["analyst_exact_nonempty_to_empty"] += 1
    added = after.wrong_edges - before.wrong_edges
    for role in grader.ROLES:
        new_edges = sum(r == role for _, r, _ in added)
        if new_edges:
            change["cases_with_new_wrong_" + role] += 1
            change["new_wrong_" + role + "_edges"] += new_edges
    return change


def load_run(directory, name, articles, input_hash, *, historic=False):
    receipt = read_json(directory / "receipt.json")
    raw = directory / "raw.jsonl"
    expected = [digest(prompt) for prompt in extraction_prompts(name)]
    if (receipt["completed"] is not True or receipt["profile"] != name or receipt["input_sha256"] != input_hash
            or receipt["expected"] != len(articles) or receipt["prompt_hashes"] != expected
            or receipt["raw_sha256"] != grader.file_hash(raw)
            or historic and receipt["raw_sha256"] != HISTORY[name]):
        raise ValueError("incomplete_or_unbound_run")
    decoder = receipt.get("format_decoder")
    if name == "schema_roles":
        if (not isinstance(decoder, dict) or decoder.get("version") != evidence_format.FORMAT_VERSION
                or decoder.get("xgrammar") != evidence_format.XGRAMMAR_VERSION
                or decoder.get("implementation_sha256") != grader.file_hash(Path(evidence_format.__file__))
                or type(decoder.get("vocab_size")) is not int or decoder["vocab_size"] < 1
                or not isinstance(decoder.get("eos_token_ids"), list) or not decoder["eos_token_ids"]
                or any(type(i) is not int or not 0 <= i < decoder["vocab_size"] for i in decoder["eos_token_ids"])):
            raise ValueError("unbound_format_decoder")
    elif decoder is not None:
        raise ValueError("unexpected_format_decoder")
    records = list(rows(raw))
    if len(records) != len(articles):
        raise ValueError("wrong_run_size")
    for article, result in zip(articles, records):
        if (result["case_id"] != article["case_id"] or result["article_hash"] != digest(article)
                or result["fingerprint"] != receipt["model"]):
            raise ValueError("article_model_mismatch")
    return receipt, records


def replay_identity(r):
    def response(trace):
        return [trace.get(k) for k in ("part", "prompt", "raw", "request_error")]
    gen = r.get("generation") or {}
    return digest([r["fingerprint"], response(gen), [response(f) for f in gen.get("requests", [])],
                   r["candidate"], r["preview"], r["errors"], r["scores"], r["alt"]])


def config_identity(receipt):
    return digest([receipt["snapshots"], receipt["gpu"], receipt["python"],
                   [receipt["packages"][k] for k in CORE_PACKAGES]])


def summarize(articles, refs, input_hash, ref_hash, runs, history, source_audit):
    ids = [a["case_id"] for a in articles]
    if len(set(ids)) != len(ids) or set(ids) != set(refs) or any(refs[a["case_id"]]["article_hash"] != digest(a) for a in articles):
        raise ValueError("input_reference_mismatch")
    grader.validate_frozen_inputs(refs, True, input_hash, ref_hash)
    audit = source_grader.load_audit(source_audit, articles) if source_audit else {}
    profiles = ("baseline", *TRIALS)
    totals, scores, source_records = {}, {}, {cid: {} for cid in audit}
    observations, receipts, upstream = {}, {}, {}
    historical_b, past = load_run(history / "roles", "roles", articles, input_hash, historic=True)
    repeated = {r["case_id"]: replay_identity(r) for r in past}
    del past
    for name in profiles:
        historic = name == "baseline"
        directory = (history if historic else runs) / name
        receipt, results = load_run(directory, name, articles, input_hash, historic=historic)
        if config_identity(receipt) != config_identity(historical_b):
            raise ValueError("incompatible_runtime_or_snapshots")
        receipts[name] = receipt
        counts = defaultdict(Counter)
        observations[name], scores[name] = {}, {}
        for article, result in zip(articles, results):
            cid = article["case_id"]
            score_hash = digest([result["scores"], result["alt"]])
            if upstream.setdefault(cid, score_hash) != score_hash:
                raise ValueError("changed_upstream")
            if name == "roles" and replay_identity(result) != repeated[cid]:
                raise ValueError("historical_b_replay_mismatch")
            obs = assess(result, article, refs[cid], audit.get(cid, (None, None))[1],
                         measured=not historic, constrained=name == "schema_roles")
            observations[name][cid], scores[name][cid] = obs, obs.counts
            if cid in audit:
                source_records[cid][name] = obs.source
            for group in groups(refs[cid], article):
                counts[group].update(obs.counts)
                counts[group]["first_outcome/" + obs.state] += 1
        totals[name] = counts

    if (len({receipts[n]["code"] for n in TRIALS}) != 1 or len({r["model"] for r in receipts.values()}) != len(profiles)
            or receipts["roles"]["prompt_hashes"] != receipts["schema_roles"]["prompt_hashes"]
            or receipts["roles"]["prompt_hashes"] == receipts["reason_first"]["prompt_hashes"]):
        raise ValueError("paired_configuration_mismatch")
    changes = {}
    pairs = [(old, new) for new in TRIALS[1:] for old in ("roles", "baseline")]
    for old, new in pairs:
        counts = defaultdict(Counter)
        for a in articles:
            cid = a["case_id"]
            diff = transitions(observations[old][cid], observations[new][cid])
            for group in groups(refs[cid], a):
                counts[group].update(diff)
        changes[f"{old}/{new}"] = counts

    candidates = {}
    for name in TRIALS[1:]:
        m = totals[name]
        candidates[name] = {
            "real_first_format_zero": m["real"]["format_failure"] == 0,
            "real_first_usable_all": m["real"]["first_unusable"] == 0,
            "no_extra_empty_real_vs_b": m["real"]["usable_empty"] <= totals["roles"]["real"]["usable_empty"],
            "counter_60": m["control/counter"]["usable_exact"] == 60,
            "support_20": m["control/none"]["usable_exact"] == 20,
            "justified_empty_at_least_14": m["control/hold"]["usable_justified_empty"] >= 14,
            "no_lost_exact_constructed_vs_b": not changes[f"roles/{name}"]["constructed"]["usable_exact_lost"],
            "no_lost_exact_constructed_vs_a": not changes[f"baseline/{name}"]["constructed"]["usable_exact_lost"],
            "no_correct_nonempty_to_empty_vs_b": not changes[f"roles/{name}"]["constructed"]["exact_nonempty_to_empty"],
            "no_lost_constructed_combinations_vs_b": not changes[f"roles/{name}"]["constructed"]["complete_positive_witness_lost"],
            "no_new_wrong_counters_vs_b": not changes[f"roles/{name}"]["constructed"]["cases_with_new_wrong_counter"],
            "no_new_wrong_counters_vs_a": not changes[f"baseline/{name}"]["constructed"]["cases_with_new_wrong_counter"],
            "no_new_wrong_support_vs_b": not changes[f"roles/{name}"]["constructed"]["cases_with_new_wrong_support"],
            "no_new_wrong_support_vs_a": not changes[f"baseline/{name}"]["constructed"]["cases_with_new_wrong_support"],
            "no_unsupported_constructed_preview": not m["constructed"]["unsupported_preview"],
            "no_new_unsupported_preview_vs_b": not changes[f"roles/{name}"]["constructed"]["unsupported_preview_gained"],
            "no_new_unsupported_preview_vs_a": not changes[f"baseline/{name}"]["constructed"]["unsupported_preview_gained"],
        }
    output = {"input_sha256": input_hash, "reference_sha256": ref_hash, "identical_upstream_cases": len(upstream),
              "historical_b_replayed": len(repeated), "historical_b_raw_sha256": historical_b["raw_sha256"],
              "historical_profile": "baseline", "profile_counts": totals, "paired_changes": changes,
              "format_decoder": receipts["schema_roles"]["format_decoder"],
              "checks": candidates,
              "receipts": {n: {k: r[k] for k in ("model", "code", "packages", "seconds", "gpu", "prompt_hashes", "raw_sha256")}
                           for n, r in receipts.items()}}
    if audit:
        output["development_source_audit"] = source_grader.aggregate(audit, source_records, scores, profiles, pairs)
        for name in TRIALS[1:]:
            paired = output["development_source_audit"]["transitions"][f"roles/{name}"]
            candidates[name]["no_known_claim_witness_loss_vs_b"] = not any(
                per_split["claim_witness_losses"] for per_split in paired.values()
            )
            candidates[name]["no_analyst_exact_nonempty_to_empty_vs_b"] = not changes[f"roles/{name}"]["real"]["analyst_exact_nonempty_to_empty"]
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("input", "reference", "runs", "history", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--source-audit", type=Path)
    args = parser.parse_args()
    result = summarize(list(rows(args.input)), read_json(args.reference), grader.file_hash(args.input),
                       grader.file_hash(args.reference), args.runs, args.history, args.source_audit)
    # Never overwrite an input, existing result or any locally held source records.
    with args.out.open("x", encoding="utf-8") as handle:
        handle.write(canonical(result) + "\n")


if __name__ == "__main__":
    main()

