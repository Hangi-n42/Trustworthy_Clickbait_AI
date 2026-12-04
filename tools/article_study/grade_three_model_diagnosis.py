"""Grade same-article comparisons with the pre-inference key. No model calls."""

import argparse
from collections import Counter, defaultdict
from itertools import combinations
import math
import os
from pathlib import Path
from statistics import median

from clue.citation import parts_of
from clue.core import canonical, digest, read_json, rows, sentences
from clue.evidence_format import FORMAT_VERSION, XGRAMMAR_VERSION
from clue.models import CHOICE_SYSTEMS, POSITIVE_CHOICE, QUESTIONS, extraction_prompts, linked_candidate, parse_model_json
from clue.selection import MAX_NOMINATIONS

if __package__:
    from .grade_evidence_prompts import file_hash
else:
    from grade_evidence_prompts import file_hash

MODELS = ("ax", "qwen", "exaone")
LEGACY_PROFILE = "ax-qwen27-exaone33"
BF16_PROFILE = "ax-qwen9-gemma4"
MODEL_PROFILES = {LEGACY_PROFILE: MODELS, BF16_PROFILE: ("ax", "qwen9", "gemma4")}
PASS, FAIL, MISSING, UNKNOWN = "pass", "fail", "no_response", "unscored"
STATES = (PASS, FAIL, MISSING, UNKNOWN)
PAIR_METRICS = ("p1", "first_frozen", "first_reconciled", "final_frozen", "final_reconciled")


def index_file(path, key):
    found = {}
    for row in rows(path):
        if row[key] in found:
            raise ValueError(f"duplicate {key} in {path.name}")
        found[row[key]] = row
    return found


def load_run(folder, name, articles, input_hash, pinned):
    has_raw = (folder / "raw.jsonl").exists()
    if not has_raw and not (folder / "environment.json").exists():
        return {}, {"state": "not_run"}
    env = read_json(folder / "environment.json")
    p1_hash = digest([CHOICE_SYSTEMS["dq1"], QUESTIONS["dq1"], POSITIVE_CHOICE["dq1"]])
    if env.get("p1_prompt_hash") != p1_hash:
        raise ValueError(f"{name} missing or mismatched P1 comparison prompt hash")
    if env["name"] != name or env["input_sha256"] != input_hash:
        raise ValueError(f"{name} input or model mismatch")
    if (env["repo"] != pinned["repo"] or env["revision"] != pinned["revision"]
            or env["tokenizer_revision"] != pinned.get("tokenizer", pinned)["revision"]
            or env["prompt_hash"] != digest(list(extraction_prompts("schema_roles")))
            or env["schema"]["version"] != FORMAT_VERSION or env["schema"]["xgrammar"] != XGRAMMAR_VERSION
            or env["thinking"] != ("model default" if name == "ax" else "off")):
        raise ValueError(f"{name} checkpoint, comparison prompt or grammar mismatch")
    if name in MODEL_PROFILES[BF16_PROFILE][1:]:
        engine = env.get("engine", {})
        if (engine.get("activation") != "bfloat16" or engine.get("model_class") != pinned["architecture"]
                or env.get("weights_loader_sha256") is not None
                or env.get("template_sha256") != pinned["chat_template_sha256"]):
            raise ValueError(f"{name} official BF16 model or template mismatch")
    provenance = {
        "repo": pinned["repo"], "revision": pinned["revision"], "tokenizer_revision": env["tokenizer_revision"],
        "selector_prompt_sha256": env["prompt_hash"], "p1_prompt_sha256": p1_hash,
        "input_sha256": input_hash, "environment_sha256": file_hash(folder / "environment.json"),
    }
    if not has_raw:
        return {}, {"state": "environment_only", **provenance}
    raw = index_file(folder / "raw.jsonl", "id")
    for key, row in raw.items():
        a = articles[key]
        if (row["article_hash"] != digest(a) or row["source_version"] != a["version"]
                or row["part_texts"] != parts_of(a["title"])
                or row["sentence_count"] != len(sentences(a["body"]))):
            raise ValueError(f"{name} article or numbering mismatch")
    return raw, {"state": "complete" if len(raw) == len(articles) else "partial", **provenance,
                 "raw_sha256": file_hash(folder / "raw.jsonl")}


def dq_result(row):
    value = row.get("dq1")
    if value is None:
        return None
    p = value["score"]
    a, b = value["ab"]
    mass = a + b
    if (value["positive_choice"] != "B" or not all(math.isfinite(x) and 0 <= x <= 1 for x in (a, b))
            or not math.isclose(value["mass"], mass) or mass > 1 + 1.e-12):
        raise ValueError("unexpected P1 score, polarity or A/B mass")
    if mass < 0.5 and p is None and value.get("reason") == "format_mass":
        return None
    if p is None or mass < 0.5 or not math.isclose(p, b/mass):
        raise ValueError("unexpected P1 score, polarity or A/B mass")
    return p


def dq_match(score, label):
    if label is None:
        return UNKNOWN
    if score is None:
        return MISSING
    return PASS if int(score >= 0.5) == label else FAIL


def role_assessment(link, expected):
    """Score the frozen rule, then mark cases where sufficient alternatives are open-ended."""
    role = expected["role"]
    support, counter = set(link["support"]), set(link["counter"])
    if role == "insufficient":
        outcome = FAIL if support or counter else PASS
        return dict(frozen=outcome, reconciled=outcome,
                    tag="unsupported_nomination" if outcome == FAIL else "appropriately_empty")
    if role not in {"support", "counter"} or not expected["sufficient"]:
        raise ValueError("invalid role reference")
    nominated, opposite = (support, counter) if role == "support" else (counter, support)
    alternatives = [set(bundle) for bundle in expected["sufficient"]]
    matched = [sorted(bundle) for bundle in alternatives if bundle <= nominated]
    if opposite:
        reversed_bundle = any(bundle <= opposite for bundle in alternatives)
        return dict(frozen=FAIL, reconciled=FAIL if reversed_bundle else UNKNOWN,
                    tag="registered_bundle_in_opposite_role" if reversed_bundle else "unverified_opposite_role", matched=matched,
                    reference_ids_in_opposite=sorted(opposite.intersection(set.union(*alternatives))))
    if not nominated:
        return dict(frozen=FAIL, reconciled=FAIL, tag="required_role_empty")
    if not matched:
        # An unlisted sentence can supply the same information. A failed number match
        # alone does not establish a semantic error, even for a subset of a known bundle.
        return dict(frozen=FAIL, reconciled=UNKNOWN, tag="unlisted_or_incomplete_bundle")
    exact = any(set(bundle) == nominated for bundle in matched)
    return dict(frozen=PASS, reconciled=PASS if exact else UNKNOWN,
                tag="registered_bundle" if exact else "registered_bundle_with_extra",
                matched=matched)


def combine(states):
    """A pair needs both observations. Missing observations never enter the paired error cells."""
    for state in (MISSING, FAIL, UNKNOWN):
        if state in states:
            return state
    return PASS


def assess_links(article, record, phase, ref, reviews, used):
    raw = record.get("trace", {})
    fields = {"frozen": UNKNOWN, "reconciled": UNKNOWN, "parts": [], "links": None}
    candidate = record.get(phase + "_candidate")
    if candidate is None or not raw or (phase == "first" and raw.get("format_complete") is False):
        reason = record.get(phase + "_error") or raw.get("request_error") or ("missing_response" if record else "not_run")
        outcome = MISSING if ref is not None else UNKNOWN
        return dict(fields, frozen=outcome, reconciled=outcome, reason=reason)
    if phase == "first":
        proposal = parse_model_json(raw["raw"])
        if proposal != record["proposal"]:
            raise ValueError("recorded first proposal differs from raw")
        links = proposal["links"]
    else:
        links = raw["links"]
        proposal = {"reason": candidate["reason"], "links": links}
    if linked_candidate(article, record["part_texts"], proposal, nomination_limit=MAX_NOMINATIONS) != candidate:
        raise ValueError("claim links disagree with recorded candidate")
    fields["links"] = [{"support": sorted(r["support"]), "counter": sorted(r["counter"])} for r in links]
    if ref is None:
        return fields
    if len(links) != len(ref["edges"]):
        raise ValueError("reference claim count mismatch")
    for part, (link, expected) in enumerate(zip(fields["links"], ref["edges"]), 1):
        result = role_assessment(link, expected)
        review_key = digest([record["article_hash"], part, link])
        result.update(part=part, expected_role=expected["role"], review_key=review_key)
        if review_key in reviews:
            review = reviews[review_key]
            ids = review["source_sentences"]
            if (not review.get("why") or review.get("outcome") not in (PASS, FAIL, UNKNOWN)
                    or not isinstance(ids, list) or not ids
                    or not all(type(n) is int and 1 <= n <= record["sentence_count"] for n in ids)):
                raise ValueError("invalid post-hoc source review")
            used.add(review_key)
            result["reconciled"] = review["outcome"]
            result["source_review"] = review
        fields["parts"].append(result)
    for metric in ("frozen", "reconciled"):
        infos = [p[metric] for p in fields["parts"]]
        # One confirmed bad claim invalidates the title even if another claim is undecided.
        fields[metric] = FAIL if FAIL in infos else combine(infos)
    return fields


def count(states):
    nums = Counter(states)
    return {"n": sum(nums.values()), **{key: nums[key] for key in STATES}}


def paired(measures, units, group_ids):
    boxes = {"ax_only": 0, "other_only": 0, "both_correct": 0, "both_wrong": 0}
    groups = {box: set() for box in boxes}
    remainder = Counter()
    for k in units:
        a, b = measures[0][k], measures[1][k]
        if a not in (PASS, FAIL) or b not in (PASS, FAIL):
            remainder[a + "/" + b] += 1
            continue
        if a == b:
            box = "both_correct" if a == PASS else "both_wrong"
        else:
            box = "ax_only" if a == PASS else "other_only"
        groups[box].add(group_ids[k])
        boxes[box] += 1
    return dict(n=len(units), independent_groups=len({group_ids[k] for k in units}),
                jointly_scored=sum(boxes.values()), **boxes,
                unique_groups_per_cell={k: len(s) for k, s in groups.items()},
                not_jointly_scored=dict(remainder))


def public_reason(reason):
    # Only fixed codes go in git. Library exceptions can contain original model text.
    approved = {"format_mass", "no_evidence", "not_run", "missing_response",
                "invalid_choice_tokenization", "nonfinite_logits", "invalid_response_json",
                "full_input_exceeds_budget", "constrained_response_incomplete", "claim_links_schema",
                "claim_links_missing_part", "missing_claim_reply_schema", "claim_links_part_order",
                "claim_links_sentence_ids", "claim_links_role_conflict"}
    return reason if reason in approved else "other_private_reason"


def first_format_status(record, assessed):
    if not record:
        return "not_run"
    if assessed["links"] is not None:
        any_nomination = any(row["support"] or row["counter"] for row in assessed["links"])
        return "valid_with_nominations" if any_nomination else "valid_empty"
    trace = record.get("trace", {})
    if "raw" not in trace:
        return "no_generated_response"
    if trace.get("format_complete") is False:
        return public_reason(trace.get("request_error") or "constrained_response_incomplete")
    # The runner groups out-of-range, excess and duplicate IDs under one schema error.
    # Report duplicate IDs explicitly, without promoting any invalid proposal to a semantic vote.
    obj = record.get("proposal")
    if assessed.get("reason") == "claim_links_sentence_ids" and isinstance(obj, dict):
        for row in obj.get("links", []):
            if not isinstance(row, dict):
                continue
            for ids in (row.get("support"), row.get("counter")):
                if isinstance(ids, list) and all(type(i) is int for i in ids) and len(ids) != len(set(ids)):
                    return "duplicate_sentence_id"
    return public_reason(assessed.get("reason"))


def p1_pair(base, variant, expected):
    if base is None or variant is None:
        return MISSING
    if expected == "retain_correct":
        ok = base < 0.5 and variant < 0.5
    elif expected == "normal_to_distorted_and_score_up":
        ok = base < 0.5 <= variant and variant > base
    else:
        raise ValueError("unknown pair expectation")
    return PASS if ok else FAIL


def disagreement(a, b):
    compared = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
    return dict(n=len(a), jointly_observed=len(compared), different=sum(x != y for x, y in compared))


def grade(freeze, runs, reviews, *, cohort=None, profile=LEGACY_PROFILE):
    if profile not in MODEL_PROFILES:
        raise ValueError("unknown comparison profile")
    models = MODEL_PROFILES[profile]
    pins = read_json(Path(__file__).with_name("three_model_checkpoints.json"))
    hashes = dict(line.split("  ", 1)[::-1] for line in (freeze / "data.sha256").read_text().splitlines())
    for name in ("inputs.jsonl", "groups.json", "pairs.json", "references.json", "human.json"):
        if file_hash(freeze / name) != hashes[name]:
            raise ValueError("frozen file hash mismatch: " + name)
    arts = index_file(freeze / "inputs.jsonl", "case_id")
    groups, pairs, refs, human = [read_json(freeze / name) for name in
                                  ("groups.json", "pairs.json", "references.json", "human.json")]
    belonging = {k: k for k in groups}
    body_to_group = defaultdict(list)
    for key, info in groups.items():
        if info.get("source_version", arts[key]["version"]) != arts[key]["version"]:
            raise ValueError("source version differs from group ledger")
        body_to_group[arts[key]["body"]].append(key)
    for p in pairs:
        if p["group"] not in groups or p.get("cohort") != groups[p["group"]].get("cohort"):
            raise ValueError("pair cohort differs from group ledger")
        for k in (p["base"], p["variant"]):
            if belonging.setdefault(k, p["group"]) != p["group"] or arts[k]["body"] != arts[p["group"]]["body"]:
                raise ValueError("unpaired source body")
    if len({p["variant"] for p in pairs}) != len(pairs) or any(p["base"] == p["variant"] for p in pairs):
        raise ValueError("duplicate or self-paired variant ID")
    for key in arts.keys() - belonging.keys():
        matches = body_to_group[arts[key]["body"]]
        if len(matches) != 1 or not refs.get(key, {}).get("probe"):
            raise ValueError("unbound standalone input")
        belonging[key] = matches[0]
    if (set(belonging) != set(arts) or not human.keys() <= groups.keys() or not refs.keys() <= arts.keys()
            or len({g["original_group"] for g in groups.values()}) != len(groups)
            or any(len(ids) > 1 for ids in body_to_group.values())
            or any(h["version"] != arts[k]["version"] for k, h in human.items())):
        raise ValueError("source group or P1 reference mismatch")
    full_arts = arts
    cohort_names = sorted({g["cohort"] for g in groups.values() if g.get("cohort")})
    if cohort is not None:
        groups = {k: v for k, v in groups.items() if v.get("cohort") == cohort}
        pairs = [p for p in pairs if p["group"] in groups]
        arts = {k: a for k, a in arts.items() if belonging[k] in groups}
        refs = {k: ref for k, ref in refs.items() if k in arts}
        human = {k: h for k, h in human.items() if k in arts}
    summary = dict(profile=profile, models=list(models), profile_pins_sha256=digest([[m, pins[m]] for m in models]),
                   n_inputs=len(arts), n_groups=len(groups), n_pairs=len(pairs),
                   n_registered_inputs=len(refs), n_human_annotated_originals=len(human),
                   n_inputs_without_registered_role=len(arts)-len(refs), n_originals_without_human_p1=len(groups)-len(human),
                   key_sha256=file_hash(freeze/"data.sha256"), runs={}, behavior={}, paired={}, disagreements={},
                   original_p1={}, resources={}, claims={}, formats={}, standalone_probes={})
    detail = {}; pair_details = {}; used = set(); arms = {}
    for model in models:
        raw, summary["runs"][model] = load_run(runs/model, model, full_arts, hashes["inputs.jsonl"], pins[model])
        raw = {k:r for k,r in raw.items() if k in arts}
        summary["runs"][model]["cohort_observations"] = len(raw)
        by_id = {}; units = defaultdict(dict); families = defaultdict(list)
        for k, a in arts.items():
            r = raw.get(k, {})
            probability = dq_result(r)
            entry = dict(p1=probability, group=belonging[k], p1_reason=(r.get("dq1") or {}).get("reason")
                         or r.get("dq1_error") or (None if r else "not_run"))
            for phase in ("first", "final"):
                entry[phase] = assess_links(a, r, phase, refs.get(k), reviews, used)
            by_id[k] = entry
            if k in refs:
                units["input_reference_p1"][k] = dq_match(probability, refs[k]["y"])
                units["input_reference_first_frozen"][k] = entry["first"]["frozen"]
                units["input_reference_first_reconciled"][k] = entry["first"]["reconciled"]
            if k in human:
                for field in ("h_p1", "source_p1"):
                    if human[k].get(field) is not None:
                        units[field][k] = dq_match(probability, human[k][field])
        pair_rows = {}
        for p in pairs:
            k = p["variant"]; base, other = by_id[p["base"]], by_id[k]
            families[p["type"]].append(k)
            marks = {"p1": p1_pair(base["p1"], other["p1"], p["expected_p1"])}
            for phase in ("first", "final"):
                for method in ("frozen", "reconciled"):
                    marks[phase + "_" + method] = combine([base[phase][method], other[phase][method]])
            for name, value in marks.items():
                units["pair_" + name][k] = value
            pair_rows[k] = marks
        detail[model] = by_id; pair_details[model] = pair_rows; arms[model] = units
        summary["behavior"][model] = {}
        for family, ids in {**families, "all": list(pair_rows)}.items():
            stats = {m: count(pair_rows[k][m] for k in ids) for m in PAIR_METRICS}
            stats["independent_groups"] = len({belonging[k] for k in ids})
            summary["behavior"][model][family] = stats
        original = {}
        for field in ("h_p1", "source_p1"):
            scores = units[field]
            original[field] = {**count(scores.values()), "by_label": {
                label: count(result for k, result in scores.items() if human[k][field] == value)
                for label, value in (("normal", 0), ("distorted", 1))}}
        summary["original_p1"][model] = original
        probes = {ref["probe"] for ref in refs.values() if ref.get("probe")}
        summary["standalone_probes"][model] = {
            tag: {measure: count(units[measure][k] for k, ref in refs.items() if ref.get("probe") == tag)
                  for measure in ("input_reference_p1","input_reference_first_frozen","input_reference_first_reconciled")}
            for tag in sorted(probes)
        }
        resources = {"observations": len(raw)}
        for name in ("dq_seconds", "selector_seconds", "peak_bytes", "peak_reserved_bytes"):
            vals = [r[name] for r in raw.values()]
            resources[name] = {"median": median(vals), "maximum": max(vals)} if vals else None
        summary["resources"][model] = resources
        diagnostics = dict(observed=len(raw), missing_inputs=len(arts)-len(raw),
                           p1_unanswered=count(dq_match(v["p1"], 0) for v in by_id.values())[MISSING],
                           p1_abstention_reasons=dict(Counter(public_reason(e["p1_reason"]) for e in by_id.values() if e["p1"] is None)),
                           first_output_status=dict(Counter(first_format_status(raw.get(k), v["first"]) for k, v in by_id.items())),
                           followup_requests=sum(len(r["trace"].get("requests",[])) for r in raw.values()),
                           inputs_with_followups=sum(bool(r["trace"].get("requests")) for r in raw.values()))
        for phase in ("first", "final"):
            diagnostics[phase + "_candidate_available"] = sum(e[phase]["links"] is not None for e in by_id.values())
            diagnostics[phase + "_failure_reasons"] = dict(Counter(
                public_reason(e[phase]["reason"]) for e in by_id.values() if "reason" in e[phase]))
        summary["formats"][model] = diagnostics
        per_role = {}
        for k, ref in refs.items():
            actual = by_id[k]["first"]["parts"]
            for i, target in enumerate(ref["edges"]):
                part = actual[i] if actual else dict(frozen=MISSING, reconciled=MISSING, tag="no_usable_response")
                per_role.setdefault(target["role"], []).append(part)
        summary["claims"][model] = {role: {**{m: count(p[m] for p in arr) for m in ("frozen","reconciled")},
                                            "tags": dict(Counter(p["tag"] for p in arr))} for role, arr in per_role.items()}
    if cohort is None and used != set(reviews):
        raise ValueError("source review does not bind to an observed claim, version and nomination")
    for model in models[1:]:
        summary["paired"][model] = {}
        for name in arms["ax"]:
            measures = arms["ax"][name], arms[model][name]
            summary["paired"][model][name] = paired(measures, list(measures[0]), belonging)
    for a, b in combinations(models, 2):
        p1_ids, role_ids = sorted(groups.keys()-human.keys()), sorted(groups.keys()-refs.keys())
        def choices(name):
            return [None if detail[name][k]["p1"] is None else detail[name][k]["p1"] >= 0.5 for k in p1_ids]
        def nominations(name):
            return [detail[name][k]["first"]["links"] for k in role_ids]
        def roles(name):
            return [None if links is None else [(bool(r["support"]), bool(r["counter"])) for r in links]
                    for links in nominations(name)]
        summary["disagreements"][a + "/" + b] = {
            "p1_original_without_human": disagreement(choices(a), choices(b)),
            "exact_first_links_original_without_registered_bundle": disagreement(nominations(a), nominations(b)),
            "first_role_signatures_original_without_registered_bundle": disagreement(roles(a), roles(b)),
        }
    if cohort is None and len(cohort_names) > 1:
        summary["cohorts"] = {name: grade(freeze, runs, reviews, cohort=name, profile=profile)[0] for name in cohort_names}
    return summary, dict(profile=profile, models=list(models), by_model=detail, paired_inputs=pair_details)


def write_grades(public_path, private_path, summary, private):
    for path in (private_path, public_path):
        data = private if path == private_path else dict(summary, private_details_sha256=file_hash(private_path))
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(canonical(data) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("freeze", "runs", "public-out", "private-out"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--profile", choices=MODEL_PROFILES, default=LEGACY_PROFILE,
                        help="Only read the model directories registered for this comparison")
    parser.add_argument("--reviews", type=Path, help="Private JSONL keyed by review_key; analyst follow-up only")
    args = parser.parse_args()
    reviews = index_file(args.reviews, "review_key") if args.reviews else {}
    summary, private = grade(args.freeze, args.runs, reviews, profile=args.profile)
    if args.public_out.resolve() == args.private_out.resolve():
        parser.error("distinct output paths required")
    if args.public_out.exists() or args.private_out.exists():
        parser.error("supply fresh output paths")
    write_grades(args.public_out, args.private_out, summary, private)


if __name__ == "__main__":
    main()
