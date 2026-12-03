"""Score raw first links separately from verified previews. Gold is used only here."""

import argparse
from collections import Counter
import hashlib
from pathlib import Path

from clue.citation import parts_of
from clue.core import REASONS, digest, read_json, rows, sentences, strict_json, write_json
from clue.models import extraction_prompts

PROFILES = ("baseline", "support_only", "roles", "minimal")
ROLES = ("support", "counter")
FROZEN_HASHES = {
    False: ("28b1883dd58703a4c2ada8a4ebc32de2efc93ec73f18fef25bc569f1aad70f34",
            "678db8a302acc66dd34103cf1221574a8b185ebb22fba9955d58374006425dd9"),
    True: ("fe504365d44b021f7a7396129692c0511b0260457759bb91f0ce6f0b2f7825b4",
           "391811c6888e299f85f90fddc0de797963f57bf65cb3a4eec94f39253aa2a992"),
}


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_frozen_inputs(refs, follow_up, input_hash, reference_hash):
    expected = {"real": 100, "control": 100, "challenge": 32}
    if follow_up:
        expected["confirmation"] = 16
    if Counter(r["cohort"] for r in refs.values()) != expected:
        raise ValueError("frozen_cohort_mismatch")
    if (input_hash, reference_hash) != FROZEN_HASHES[follow_up]:
        raise ValueError("frozen_input_or_reference_hash_mismatch")


def response(trace):
    text = trace["raw"]
    if text.startswith("```json\n") and text.endswith("\n```"):
        text = text[8:-4]
    return strict_json(text)


def valid_ids(ids, sentence_count):
    return (isinstance(ids, list)
            and all(type(n) is int and 1 <= n <= sentence_count for n in ids)
            and len(set(ids)) == len(ids))


def valid_followup(trace, sentence_count):
    try:
        data = response(trace)
        return (isinstance(data, dict) and set(data) == {"reason", *ROLES}
                and data["reason"] in REASONS
                and all(valid_ids(data[role], sentence_count) for role in ROLES))
    except (ValueError, KeyError, TypeError):
        return False


def first_links(trace, parts, sentence_count):
    if "raw" not in trace:
        return None, False, False, None
    try:
        answer = response(trace)
    except (ValueError, AttributeError, TypeError):
        return None, False, False, "json"
    if isinstance(answer, dict):
        if "reason" not in answer:
            return None, False, False, "missing_reason"
        if not isinstance(answer["reason"], str) or answer["reason"] not in REASONS:
            return None, False, False, "invalid_reason"
    try:
        if (not isinstance(answer, dict) or set(answer) != {"reason", "links"}
                or not isinstance(answer["links"], list)):
            raise ValueError("schema")
        links, edge_ids, over_part = {}, set(), False
        for row in answer["links"]:
            if not isinstance(row, dict) or set(row) != {"part", *ROLES}:
                raise ValueError("link")
            part = row["part"]
            if type(part) is not int or not 1 <= part <= parts or part in links:
                raise ValueError("part")
            links[part] = row
            for role in ROLES:
                ids = row[role]
                if not valid_ids(ids, sentence_count):
                    raise ValueError("id")
                over_part |= len(ids) > 2
                edge_ids.update((part, role, n) for n in ids)
        return edge_ids, len(links) == parts, over_part, None
    except (ValueError, KeyError, TypeError):
        return None, False, False, "other_schema"


def edges(links):
    return {(i, role, n) for i, row in enumerate(links, 1) for role in ROLES for n in row[role]}


def score(result, article, ref, *, wrong_counter_edges=None):
    n = len(parts_of(article["title"]))
    sentence_count = len(sentences(article["body"]))
    initial = result.get("generation") or {}
    followups = initial.get("requests", [])
    first, complete, over_part, failure = first_links(initial, n, sentence_count)
    has_raw = "raw" in initial
    rejected_format = has_raw and first is None
    raw = first or set()
    by_role = {r: {sid for _, k, sid in raw if k == r} for r in ROLES}
    preview = result.get("preview")
    output = edges(preview["coverage"]) if preview is not None else set()
    measured = {
        "cases": True, "format_failure": rejected_format, "missing_part": first is not None and not complete,
        "first_json_failure": failure == "json", "first_missing_reason": failure == "missing_reason",
        "first_invalid_reason": failure == "invalid_reason", "first_other_schema": failure == "other_schema",
        "first_no_response": not has_raw,
        "first_length_hold": initial.get("request_error") == "full_input_exceeds_budget",
        "followup_length_hold": any(r.get("request_error") == "full_input_exceeds_budget" for r in followups),
        "followup_format_failure": any("raw" in r and not valid_followup(r, sentence_count) for r in followups),
        "empty": complete and not raw, "over_part": over_part,
        "over_article": any(len(s) > 2 for s in by_role.values()),
        "role_conflict": bool(by_role["support"] & by_role["counter"]),
        "verified": preview is not None,
        "missing_followup": bool(followups),
    }
    if ref["alternatives"] is None:
        return measured
    acceptable = [edges(v) for v in ref["alternatives"]]
    allowed = set.union(*acceptable)
    allowed_counter = {e for e in allowed if e[1] == "counter"}
    raw_counter = {e for e in raw if e[1] == "counter"}
    if wrong_counter_edges is not None:
        wrong_counter_edges.update(raw_counter - allowed_counter)
    verified_counter = {e for e in output if e[1] == "counter"}
    measured.update(
        exact=complete and raw in acceptable, correct_counter=bool(allowed_counter) and complete and raw in acceptable,
        correct_support=bool(allowed) and not allowed_counter and complete and raw in acceptable,
        counter_as_support=any((i, "support", sid) in raw for i, _, sid in allowed_counter),
        incorrect_counter=bool(raw_counter - allowed_counter),
        verified_incorrect_counter=bool(verified_counter - allowed_counter),
        verified_correct=bool(allowed) and any(a <= output <= allowed for a in acceptable),
        unsupported_preview=preview is not None and (not allowed or not any(a <= output <= allowed for a in acceptable)),
        required_pair=ref["kind"] == "needed_pair" and complete and raw in acceptable,
    )
    return measured


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("input", "reference", "runs", "out"):
        parser.add_argument("--" + key, required=True, type=Path)
    trial = parser.add_mutually_exclusive_group()
    trial.add_argument("--follow-up", action="store_true", help="Compare baseline to the compact follow-up.")
    trial.add_argument("--reason-check", action="store_true", help="Compare the reason variant to baseline and compact.")
    trial.add_argument("--source-audit", type=Path, metavar="PRIVATE_TSV",
                       help="Compare the source-audit variants using the locally held, frozen witness table.")
    parser.add_argument("--source-details", type=Path, metavar="PRIVATE_JSON",
                        help="Optional local-only per-article trace for --source-audit. The primary output is aggregate only.")
    args = parser.parse_args()
    if args.source_details and not args.source_audit:
        parser.error("--source-details requires --source-audit")
    if args.source_audit:
        inputs = {p.resolve() for p in (args.input, args.reference, args.source_audit)}
        outputs = [p.resolve() for p in (args.out, args.source_details) if p]
        if len(set(outputs)) != len(outputs) or inputs.intersection(outputs):
            parser.error("source-audit inputs and both outputs must use separate paths")
    profiles = PROFILES
    pairs = (("baseline", "roles"), ("support_only", "roles"), ("roles", "minimal"), ("baseline", "minimal"))
    if args.follow_up:
        profiles = ("baseline", "compact")
        pairs = (profiles,)
    elif args.reason_check:
        profiles = ("baseline", "compact", "compact_reason")
        pairs = (("baseline", "compact_reason"), ("compact", "compact_reason"))
    elif args.source_audit:
        profiles = ("baseline", "roles", "source_check", "source_example")
        pairs = (("baseline", "source_check"), ("roles", "source_check"),
                 ("baseline", "source_example"), ("roles", "source_example"), ("source_check", "source_example"))
    articles = list(rows(args.input))
    ids = [a["case_id"] for a in articles]
    refs = read_json(args.reference)
    if len(set(ids)) != len(ids) or set(ids) != set(refs):
        raise ValueError("input_reference_mismatch")
    input_hash, reference_hash = file_hash(args.input), file_hash(args.reference)
    validate_frozen_inputs(refs, args.follow_up or args.reason_check or args.source_audit is not None, input_hash, reference_hash)
    receipts, all_scores, wrong_counters = {}, {}, {}
    upstream = {}
    audit = {}
    if args.source_audit:
        if __package__:
            from . import grade_sentence_audit as source_grader
        else:
            import grade_sentence_audit as source_grader
        audit = source_grader.load_audit(args.source_audit, articles)
    records = {cid: {} for cid in audit}
    for name in profiles:
        folder = args.runs / name
        receipt = read_json(folder / "receipt.json")
        results = list(rows(folder / "raw.jsonl"))
        if (not receipt["completed"] or receipt["profile"] != name
                or receipt["prompt_hashes"] != [digest(p) for p in extraction_prompts(name)]
                or receipt["input_sha256"] != input_hash
                or receipt["raw_sha256"] != file_hash(folder / "raw.jsonl")
                or [r["case_id"] for r in results] != ids or receipt["expected"] != len(ids)):
            raise ValueError("incomplete_or_unbound_run")
        receipts[name] = receipt
        all_scores[name] = {}
        wrong_counters[name] = {}
        for a, r in zip(articles, results):
            cid = a["case_id"]
            if (refs[cid]["article_hash"] != digest(a) or r["article_hash"] != digest(a)
                    or r["fingerprint"] != receipt["model"]):
                raise ValueError("article_model_mismatch")
            upstream_hash = digest([r["scores"], r["alt"]])
            if upstream.setdefault(cid, upstream_hash) != upstream_hash:
                raise ValueError("upstream_score_mismatch")
            wrong_counters[name][cid] = set()
            all_scores[name][cid] = score(r, a, refs[cid], wrong_counter_edges=wrong_counters[name][cid])
            if cid in audit:
                trace = r.get("generation") or {}
                sentence_count = len(sentences(a["body"]))
                first, complete, _, _ = first_links(trace, len(audit[cid][1]), sentence_count)
                preview = None if r["preview"] is None else edges(r["preview"]["coverage"])
                records[cid][name] = source_grader.grade_selection(
                    first, complete, all_scores[name][cid]["over_article"], preview, audit[cid][1]
                )
                if first is None:
                    records[cid][name]["rejected_reply_still_over"] = source_grader.rejected_reply_still_over(
                        trace.get("raw"), sentence_count
                    )
    if (len({r["model"] for r in receipts.values()}) != len(profiles)
            or any(len({digest(r[k]) for r in receipts.values()}) != 1
                   for k in ("code", "snapshots", "gpu", "packages"))):
        raise ValueError("paired_configuration_mismatch")
    summary, changes = {}, {}
    for name, scores in all_scores.items():
        groups = {}
        for cid, metrics in scores.items():
            ref = refs[cid]
            for group in (ref["cohort"], f"{ref['cohort']}/{ref['kind']}"):
                groups.setdefault(group, Counter()).update({k: int(v) for k, v in metrics.items()})
        summary[name] = groups
    for old, new in pairs:
        grouped = {}
        for cid, before in all_scores[old].items():
            after = all_scores[new][cid]
            group = refs[cid]["cohort"]
            counts = grouped.setdefault(group, {"gained": Counter(), "lost": Counter(), "over_resolved_as": Counter()})
            if refs[cid]["alternatives"] is not None:
                added_edges = wrong_counters[new][cid] - wrong_counters[old][cid]
                counts["new_incorrect_counter_edges"] = counts.get("new_incorrect_counter_edges", 0) + len(added_edges)
                counts["cases_with_new_incorrect_counter_edge"] = (
                    counts.get("cases_with_new_incorrect_counter_edge", 0) + bool(added_edges)
                )
            if before["over_article"] and not after["over_article"]:
                if after["first_no_response"] or after["format_failure"] or after["missing_part"] or after["role_conflict"]:
                    disposition = "invalid_or_incomplete"
                elif after["empty"]:
                    disposition = "empty"
                else:
                    disposition = "complete_nonempty"
                counts["over_resolved_as"][disposition] += 1
            for k in before:
                if before[k] != after[k]:
                    counts["gained" if after[k] else "lost"][k] += 1
        changes[f"{old}/{new}"] = grouped
    extra = {"source_audit": source_grader.aggregate(audit, records, all_scores, profiles, pairs)} if args.source_audit else {}
    if args.source_details:
        write_json(args.source_details, records)
    write_json(args.out, {**extra, "profiles": summary, "transitions": changes, "identical_upstream_cases": len(upstream),
                          "input_sha256": input_hash, "reference_sha256": reference_hash,
                          "runs": {n: {k: r[k] for k in ("model", "prompt_hashes", "raw_sha256", "seconds", "code", "gpu", "packages")}
                                   for n, r in receipts.items()}})


if __name__ == "__main__":
    main()
