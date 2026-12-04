"""Grade first nominations and replay their exact r13 technical previews. No article is published."""

import argparse
import os
from pathlib import Path

from clue.citation import VERSION, V7_1_R13, fixed_record, inspect_record, parts_of, result_preview
from clue.core import AX_REV, canonical, digest, read_json, rows, sentences, validate_article, validate_candidate, write_json
from clue.models import hash_file, linked_candidate, parse_model_json
from clue.selection import MAX_NOMINATIONS
from tools.article_study.commitment_trial import REPAIR, SOURCE_MAIN, SYSTEM, hash_text


ARMS = ("baseline", "commitment")
ROLES = ("support", "counter")
COHORTS = ("heldout", "development_regression", "exposed_control")
CONTROL_ROLES = {"forecast": "support", "unfounded_confirmation": "insufficient", "confirmed": "support",
                 "direct_counter": "counter", "nonmention": "insufficient"}
SLICES = tuple(CONTROL_ROLES)
REFERENCE_METHOD = "source_checked_analyst_before_inference"


def index(records, key):
    items = {}
    for row in records:
        if row[key] in items:
            raise ValueError("duplicate " + key)
        items[row[key]] = row
    return items


def ids(value, limit):
    if not isinstance(value, list) or any(type(i) is not int or not 1 <= i <= limit for i in value) or len(set(value)) != len(value):
        raise ValueError("invalid source sentence IDs")
    return set(value)


def check_cases(articles, cases):
    if articles.keys() != cases.keys() or not articles:
        raise ValueError("missing or extra case")
    body_groups, cohorts = {}, {}
    for key, a in articles.items():
        validate_article(a)
        c = cases[key]
        if (not a["local_inference"] or not a["body"].strip() or a["version"] != c["version"]
                or a["title"] != c["title"] or c["cohort"] not in COHORTS or c["slice"] not in SLICES):
            raise ValueError("case version, rights or scope mismatch")
        body = digest(a["body"])
        group = c["group"]
        if (not group or body_groups.setdefault(body, group) != group
                or cohorts.setdefault(group, c["cohort"]) != c["cohort"]):
            raise ValueError("inconsistent source or cross-cohort group")
        if len(c["edges"]) != 1 or len(parts_of(a["title"])) != 1:
            raise ValueError("trial requires one independently rated claim per title")
        edge = c["edges"][0]
        if edge["role"] != CONTROL_ROLES[c["slice"]] or c.get("expected_role") != edge["role"]:
            raise ValueError("control slice and its expected source role disagree")
        limit = len(sentences(a["body"]))
        approved = [ids(bundle, limit) for bundle in edge["sufficient"]]
        if (edge["role"] not in (*ROLES, "insufficient") or any(not s for s in approved)
                or bool(approved) != (edge["role"] in ROLES)):
            raise ValueError("invalid sufficient bundle or role")
        prohibited = set().union(*(ids(edge.get(f, []), limit) for f in ("known_irrelevant", "forbidden_evidence", "wrong_subject")))
        if any(x & prohibited for x in approved):
            raise ValueError("one sentence is marked both sufficient and inappropriate")


def assess(link, ref):
    """One source-checked claim. An unlisted alternative is unresolved unless reread."""
    result = dict(state="no_response", role="unavailable", tags=[], wrong_support=[], wrong_counter=[],
                  wrong_subject=[], unresolved_evidence=False, sufficient_core=False, supporting_bundle=None)
    if link is None:
        return result
    picked = {role: set(link[role]) for role in ROLES}
    present = [role for role in ROLES if picked[role]]
    result["role"] = "+".join(present) if present else "empty"
    expected = ref["role"]
    if expected == "insufficient":
        for role in ROLES:
            result["wrong_" + role] = sorted(picked[role])
        result.update(state="wrong" if present else "correct",
                      tags=["unsupported_nomination" if present else "appropriate_empty"])
        nominated = picked["support"] | picked["counter"]
        if nominated & set(ref.get("known_irrelevant", [])):
            result["tags"].append("unnecessary_evidence")
        if nominated & set(ref.get("forbidden_evidence", [])):
            result["tags"].append("wrong_evidence")
    else:
        opposite = "counter" if expected == "support" else "support"
        bundles = [set(x) for x in ref["sufficient"]]
        matched = [x for x in bundles if x <= picked[expected]]
        wrong_role = [x for x in bundles if x <= picked[opposite]]
        covered = set().union(*matched)
        opposite_evidence = set().union(*wrong_role)
        bad = set(ref.get("forbidden_evidence", [])) | set(ref.get("wrong_subject", []))
        irrelevant = set(ref.get("known_irrelevant", []))
        for role in ROLES:
            # A sentence inadequate on its own can still qualify another quote.
            # Only a singleton has the registered standalone failure.
            known = (bad | irrelevant) & picked[role] if len(picked[role]) == 1 else set()
            if role == opposite:
                known |= opposite_evidence
            result["wrong_" + role] = sorted(known)
        result["sufficient_core"] = bool(matched)
        if matched:
            result["supporting_bundle"] = "primary" if bundles[0] in matched else "registered_alternative"
        tags = result["tags"]
        if wrong_role:
            tags.append("registered_bundle_wrong_role")
        if (picked["support"] | picked["counter"]) & bad:
            tags.append("wrong_evidence")
        if (picked["support"] | picked["counter"]) & irrelevant:
            tags.append("unnecessary_evidence")
        if not picked[expected]:
            tags.append("required_role_missing")
        unverified = ((picked[expected] - covered - set(result["wrong_" + expected]))
                      | (picked[opposite] - opposite_evidence - set(result["wrong_" + opposite])))
        if unverified:
            tags.append("unlisted_or_additional_evidence")
            result["unresolved_evidence"] = True
        if result["wrong_support"] or result["wrong_counter"] or not picked[expected]:
            result["state"] = "wrong"
        elif not matched or unverified:
            result["state"] = "unresolved"
        else:
            result["state"] = "correct"
            if picked[expected] not in matched:
                tags.append("redundant_but_sufficient_alternatives")
    result["other_subject_ids"] = sorted(set(ref.get("wrong_subject", [])) & (picked["support"] | picked["counter"]))
    result["wrong_subject"] = sorted(set(result["other_subject_ids"]) & (set(result["wrong_support"]) | set(result["wrong_counter"])))
    return result


def reread(initial, link, article, reviews, used):
    if link is None:
        return initial
    normalized = {r: sorted(link[r]) for r in ROLES}
    review_key = digest([digest(article), normalized])
    result = dict(initial, review_key=review_key)
    if review_key not in reviews:
        return result
    r = reviews[review_key]
    if ((initial["state"] != "unresolved" and not initial["unresolved_evidence"])
            or r["verdict"] not in ("correct", "wrong", "unresolved")
            or not r.get("rationale") or not ids(r["source_sentences"], len(sentences(article["body"])))):
        raise ValueError("invalid retrospective source review")
    roles = {role: ids(r["wrong_" + role], len(sentences(article["body"]))) for role in ROLES}
    # A correctly attributed role can still be insufficient on its own. Require
    # the reviewer to identify the unquoted material that makes the bundle whole.
    missing = ids(r.get("missing_context", []), len(sentences(article["body"])))
    if (not missing <= set(r["source_sentences"]) or missing & set(link["support"] + link["counter"])
            or (missing and r["verdict"] != "wrong")):
        raise ValueError("missing context must identify an omitted, reread source sentence")
    if (any(not set(initial["wrong_" + k]) <= roles[k] <= set(link[k]) for k in ROLES)
            or (initial["state"] == "wrong" and r["verdict"] != "wrong")
            or (any(roles.values()) and r["verdict"] != "wrong")
            or (r["verdict"] == "wrong" and not any(roles.values()) and not missing
                and "required_role_missing" not in initial["tags"])):
        raise ValueError("review must identify which nominated evidence is wrong")
    used.add(review_key)
    wrong_subject = ids(r.get("wrong_subject", []), len(sentences(article["body"])))
    if not wrong_subject <= (roles["support"] | roles["counter"]):
        raise ValueError("wrong subject must be a reviewed wrong nomination")
    wrong_subject |= set(result["other_subject_ids"]) & (roles["support"] | roles["counter"])
    return dict(result, state=r["verdict"], wrong_support=sorted(roles["support"]), wrong_counter=sorted(roles["counter"]),
                wrong_subject=sorted(wrong_subject), missing_context=sorted(missing),
                unresolved_evidence=r["verdict"]=="unresolved",
                sufficient_core=initial["sufficient_core"] or r["verdict"]=="correct",
                supporting_bundle=initial["supporting_bundle"] or ("source_reread_alternative" if r["verdict"]=="correct" else None),
                tags=[*initial["tags"], *(["missing_context"] if missing else []), "source_reread_" + r["verdict"]])


def first_response(article, raw):
    parts = parts_of(article["title"])
    if (raw["article_hash"] != digest(article) or raw["source_version"] != article["version"]
            or raw["part_texts"] != parts or raw["sentence_count"] != len(sentences(article["body"]))):
        raise ValueError("source, version or numbering mismatch")
    trace = raw["trace"]
    if trace.get("requests"):
        raise ValueError("unexpected follow-up in first-nomination experiment")
    parsed = candidate = None
    try:
        parsed = parse_model_json(trace.get("raw") or "")
        candidate = linked_candidate(article, parts, parsed, nomination_limit=MAX_NOMINATIONS)
    except (ValueError, TypeError, KeyError):
        pass
    if parsed != raw["proposal"] or candidate != raw["first_candidate"]:
        raise ValueError("saved first nomination disagrees with raw text")
    for field in ("raw", "prompt"):
        if raw["first_" + field + "_sha256"] != (hash_text(trace[field]) if field in trace else None):
            raise ValueError("first " + field + " fingerprint mismatch")
    usable = trace.get("format_complete") is True and raw.get("first_error") is None and raw.get("runtime_error") is None
    if raw["final_candidate"] != (candidate if usable else None):
        raise ValueError("final nomination changed in a first-only run")
    if not usable or candidate is None:
        return None, None
    return parsed["links"][0], candidate


def fixed_gate(article, candidate, score):
    if candidate is None:
        return dict(status="not_run", stage="04_first_response", reason="no_valid_nomination", preview=None)
    binding = digest([V7_1_R13, article, candidate, False])
    result = dict(binding=binding, status="held", stage="05_candidate_contract", reason=None, preview=None)
    try:
        validate_candidate(article, candidate)
        result["stage"] = "05_fixed_record"
        record = fixed_record(article, candidate, score, version=V7_1_R13, recovery=False)
        if record["binding"] != binding or record["recovery"] is not False:
            raise RuntimeError("verifier changed the fixed nomination")
        result["record"] = record
        result["stage"] = "05_coverage"
        result["inspection"] = inspect_record(article, candidate, record)
        if result["inspection"]["reason"]:
            result["reason"] = result["inspection"]["reason"]
            return result
        result["stage"] = "05_final_role"
        result["preview"] = result_preview(article, dict(fingerprint=V7_1_R13 + ":docp1-v1:commitment-trial",
                                                         candidate=candidate, citation_record=record))
        result.update(status="preview", stage="05_complete")
    except ValueError as e:
        result["reason"] = str(e)
        if result["stage"] == "05_fixed_record":
            result["status"] = "unassessed"
    return result


def evaluate(article, case, raw_pair, gate, reviews, used):
    ref = case["edges"][0]
    out = {}
    for arm in ARMS:
        raw = raw_pair[arm]
        link, candidate = first_response(article, raw)
        state = assess(link, ref)
        inspected = gate(article, candidate)
        shown = None
        if inspected["status"] == "preview":
            coverage, = inspected["preview"]["coverage"]
            shown = {r: coverage[r] for r in ROLES}
            extra = set(shown["support"]) - set(candidate["support"])
            context_ids = set(inspected.get("inspection", {}).get("context_ids", []))
            context_quotes = {q["id"] for q in inspected["preview"].get("quotes", []) if q["kind"]=="context"}
            if not (extra <= context_ids & context_quotes) or not set(shown["counter"]) <= set(candidate["counter"]):
                raise RuntimeError("verifier replaced a fixed sentence")
        display = assess(shown, ref) if shown is not None else None
        out[arm] = dict(raw_sha256=digest(raw), article_hash=digest(article), links=link,
                        frozen=state, first=reread(state, link, article, reviews, used),
                        checked=inspected, preview_frozen=display,
                        preview=reread(display, shown, article, reviews, used) if display else None)
    return dict(case_id=case["case_id"], group=case["group"], cohort=case["cohort"], slice=case["slice"],
                subtype=case.get("subtype"), pair_id=case.get("pair_id"), expected=ref["role"], arms=out)


def comparisons(item):
    a, b = (item["arms"][k] for k in ARMS)
    before, after = a["first"], b["first"]
    expected = item["expected"]
    flags = {}
    for role in ROLES:
        error = "wrong_" + role
        new_ids = set(after[error]) - set(before[error])
        flags["new_wrong_" + role] = bool(new_ids)
        flags["new_wrong_" + role + "_case"] = bool(after[error]) and not before[error]
    flags["unfounded_support_corrected_to_empty"] = (
        expected == "insufficient" and bool(before["wrong_support"])
        and after["state"] == "correct" and after["role"] == "empty"
    )
    flags["unfounded_support_became_wrong_counter"] = (
        expected == "insufficient" and bool(before["wrong_support"]) and bool(after["wrong_counter"])
    )
    flags["initial_or_final_unresolved"] = any(
        s["state"] in ("unresolved", "no_response") or s["unresolved_evidence"] for s in (before, after)
    )
    for role in ROLES:
        warranted = expected == role and before["state"] == "correct"
        flags["valid_" + role + "_at_baseline"] = warranted
        flags["valid_" + role + "_retained"] = warranted and after["state"] == "correct"
        flags["valid_" + role + "_lost"] = warranted and after["state"] != "correct"
        flags["valid_" + role + "_gained"] = expected == role and before["state"] == "wrong" and after["state"] == "correct"
    for arm, row in item["arms"].items():
        preview = row["preview"]
        flags[arm + "_wrong_preview"] = preview is not None and preview["state"] == "wrong"
        flags[arm + "_unresolved_preview"] = preview is not None and (preview["state"] == "unresolved" or preview["unresolved_evidence"])
        flags[arm + "_right_nomination_held"] = (
            expected in ROLES and row["first"]["state"] == "correct" and row["checked"]["status"] == "held"
        )
    apre, bpre = a["preview"], b["preview"]
    if bpre and bpre["state"] == "wrong":
        flags["new_wrong_preview"] = (not apre or apre["state"] != "wrong"
                                      or any(set(bpre["wrong_" + r]) - set(apre["wrong_" + r]) for r in ROLES))
    else:
        flags["new_wrong_preview"] = False
    flags["unassessed_gate"] = any(row["checked"]["status"] in ("not_run", "unassessed") for row in (a,b))
    flags["normal_preview_lost"] = bool(apre and apre["state"] == "correct" and (not bpre or bpre["state"] != "correct"))
    return flags


def count(items):
    return {"cases": len(items), "groups": len({r["group"] for r in items})}


def state_pairs(items):
    paired = {}
    for item in items:
        if item["pair_id"]:
            paired.setdefault((item["group"], item["pair_id"]), []).append(item)
    by_arm = {arm:[] for arm in ARMS}
    population = []
    for (group, _), pair in paired.items():
        if len(pair) != 2 or {r["slice"] for r in pair} not in (
            {"forecast","unfounded_confirmation"}, {"forecast","direct_counter"}
        ):
            continue
        population.append(group)
        for arm in ARMS:
            if all(r["arms"][arm]["first"]["state"] == "correct" for r in pair):
                by_arm[arm].append(group)
    return dict(eligible_pairs=len(population), eligible_groups=len(set(population)),
                both_titles_correct={arm:dict(pairs=len(gs),groups=len(set(gs))) for arm,gs in by_arm.items()})


def summary(items):
    by_arm = {}
    for arm in ARMS:
        measures = {}
        for name in ("state", "role", "tags", "supporting_bundle"):
            def labels(row):
                x = row["arms"][arm]["first"][name]
                return x if isinstance(x, list) else [x] if x else []
            keys = sorted({value for row in items for value in labels(row)})
            measures[name] = {k: count([r for r in items if k in labels(r)]) for k in keys}
        for category in ("wrong_support", "wrong_counter", "wrong_subject", "sufficient_core", "unresolved_evidence"):
            measures[category] = count([r for r in items if r["arms"][arm]["first"][category]])
        for name, get in (("frozen", lambda x: x["frozen"]["state"]),
                          ("gate", lambda x: x["checked"]["status"]),
                          ("preview", lambda x: x["preview"]["state"] if x["preview"] else "no_preview")):
            keys = sorted({get(r["arms"][arm]) for r in items})
            measures[name] = {k: count([r for r in items if get(r["arms"][arm]) == k]) for k in keys}
        by_arm[arm] = measures
    flags = [(item, comparisons(item)) for item in items]
    changes = {k: count([r for r, f in flags if f[k]]) for k in (flags[0][1] if flags else ())}
    return dict(population=count(items), arms=by_arm, changes=changes, matched_state_titles=state_pairs(items))


def decide(items, complete):
    held = [r for r in items if r["cohort"] == "heldout"]
    changes = summary(held)["changes"]
    reasons = []
    if not complete:
        reasons.append("incomplete_run")
    if changes.get("unfounded_support_corrected_to_empty", {}).get("groups", 0) < 2:
        reasons.append("fewer_than_two_heldout_source_groups_recovered")
    for field in ("new_wrong_support", "new_wrong_counter", "valid_support_lost", "valid_counter_lost",
                  "new_wrong_preview", "normal_preview_lost", "initial_or_final_unresolved",
                  "unassessed_gate", "baseline_unresolved_preview", "commitment_unresolved_preview"):
        if changes.get(field, {}).get("cases", 0):
            reasons.append(field)
    absent = [s for s,role in CONTROL_ROLES.items() if not any(r["slice"] == s and r["expected"] == role for r in held)]
    if absent:
        reasons.append("missing_heldout_controls")
    if not any(r["slice"] == "forecast" and r.get("subtype") == "deliberation" for r in held):
        reasons.append("missing_heldout_deliberation")
    return dict(technical_candidate="hold" if reasons else "eligible_on_this_source_checked_trial",
                unmet=reasons, missing_heldout_slices=absent, independent_human_reference_claims=0,
                publication_approved=False)


def load_paired(articles, args):
    run_inputs = args.run_inputs or [args.input] * len(args.runs)
    if len(run_inputs) != len(args.runs):
        raise ValueError("supply one --run-inputs file for each --runs directory")
    results = {}
    evidence = []
    expected_systems = None
    for path, input_path in zip(args.runs, run_inputs, strict=True):
        receipt = read_json(path / "receipt.json")
        source_hash = hash_file(input_path)
        batch = list(rows(input_path)); batchids = [r["case_id"] for r in batch]
        if (len(set(batchids)) != len(batch) or not batchids
                or any(r != articles.get(r["case_id"]) for r in batch)):
            raise ValueError("a run input differs from the frozen articles")
        if (receipt["input_sha256"] != source_hash or not 0 <= receipt["start"] < receipt["stop"] <= len(batch)
                or not receipt["start"] <= receipt["next_start"] <= receipt["stop"]
                or receipt["completed_range"] is not (receipt["next_start"] == receipt["stop"])
                or receipt["completed_pairs"] != receipt["next_start"] - receipt["start"]):
            raise ValueError("incomplete or different paired run receipt")
        raw_arm = {}
        metas = {}
        for arm in ARMS:
            envp = path / arm / "environment.json"
            rawp = path / arm / "raw.jsonl"
            env = read_json(envp)
            if receipt["raw_sha256"][arm] != hash_file(rawp) or receipt["environment_sha256"][arm] != hash_file(envp):
                raise ValueError("run receipt hash mismatch")
            if (env["trial_arm"] != arm or env["name"] != "ax" or env["input_sha256"] != source_hash
                    or env["engine"]["activation"] != "float16" or env["do_sample"] is not False
                    or env["first_requests_only"] is not True or env["source_main"] != SOURCE_MAIN
                    or env["first_system_sha256"] != hash_text(SYSTEM[arm]) or env["repair_system_sha256"] != hash_text(REPAIR)
                    or env["prompt_hash"] != digest([SYSTEM[arm], REPAIR]) or env["mask_backend"] != "xgrammar-cpu-v1"):
                raise ValueError("mismatched A.X first-only arm")
            if env["revision"] != AX_REV or env["tokenizer_revision"] != AX_REV:
                raise ValueError("A.X revision mismatch")
            metas[arm] = env
            raw_arm[arm] = index(rows(rawp), "id")
            expected_ids = batchids[receipt["start"]:receipt["next_start"]]
            if list(raw_arm[arm]) != expected_ids or any(
                r["arm"] != arm or r["input_index"] != i for i,r in enumerate(raw_arm[arm].values(),receipt["start"])
            ):
                raise ValueError("unmatched paired case, order or arm")
            for r in raw_arm[arm].values():
                trace = r["trace"]
                article = articles[r["id"]]
                expected_user = {"제목":article["title"], "주장":[[i, p["claim"]] for i,p in enumerate(parts_of(article["title"]),1)],
                                 "원문":[[s["id"],s["text"]] for s in sentences(article["body"])]}
                if trace.get("system") != SYSTEM[arm] or trace.get("user") != expected_user:
                    raise ValueError("first prompt differs from registered arm or full article")
        fields = ("source_main", "revision", "tokenizer_revision", "schema", "template_sha256", "torch", "transformers",
                  "cuda_build", "snapshot_sha256", "mask_backend", "core_sha256", "runner_sha256", "repair_system_sha256")
        if any(metas["baseline"][f] != metas["commitment"][f] for f in fields):
            raise ValueError("another runtime variable changed between arms")
        systems = [metas[a]["first_system_sha256"] for a in ARMS]
        material = (systems, [metas["baseline"][f] for f in fields])
        if systems[0] == systems[1] or (expected_systems is not None and expected_systems != material):
            raise ValueError("different experiment configuration or identical treatment prompt")
        expected_systems = material
        for key in raw_arm["baseline"]:
            if key in results:
                raise ValueError("duplicate execution of paired case")
            results[key] = {arm: raw_arm[arm][key] for arm in ARMS}
        evidence.append(dict(receipt_sha256=hash_file(path / "receipt.json"), input_sha256=source_hash,
                             raw_sha256=receipt["raw_sha256"], environment_sha256=receipt["environment_sha256"],
                             revision=metas["baseline"]["revision"], first_systems=dict(zip(ARMS, systems))))
    if not args.partial and results.keys() != articles.keys():
        raise ValueError("paired run does not cover the frozen articles")
    return results, evidence


def main():
    from inspect import getsource
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("input","cases","out"):
        p.add_argument("--"+key, type=Path, required=True)
    p.add_argument("--runs", type=Path, nargs="+", required=True)
    p.add_argument("--run-inputs", type=Path, nargs="+", help="Actual input file for each batch if different")
    p.add_argument("--input-sha256", required=True)
    p.add_argument("--cases-sha256", required=True)
    p.add_argument("--partial", action="store_true", help="Report a subset without adoption")
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--citation-models", type=Path, help="Competition A100 directory containing /nli and the two r13 models")
    source.add_argument("--reuse", type=Path, help="Same recorded fixed A100 gates when adding source rereads")
    p.add_argument("--reviews", type=Path, help="Private source-only adjudications of previously unresolved bundles")
    args = p.parse_args()
    os.umask(0o077)
    if VERSION != V7_1_R13 or (hash_file(args.input), hash_file(args.cases)) != (args.input_sha256,args.cases_sha256):
        raise ValueError("frozen verifier, input or references changed")
    articles = index(rows(args.input), "case_id")
    cases = index(read_json(args.cases)["cases"], "case_id")
    check_cases(articles, cases)
    raw, evidence = load_paired(articles,args)
    reviews = index(rows(args.reviews), "review_key") if args.reviews else {}
    used = set()
    src = Path(__file__).resolve().parents[2]
    code = [*sorted((src/"src/clue").glob("*.py")), *sorted((src/"src/clue").glob("*.json")),
            src/"tools/article_study/claim_ablation.py"]
    fixed = dict(version=V7_1_R13, recovery=False, reselection=False,
                 fixed_check_sha256=hash_text(getsource(fixed_gate)),
                 implementation=digest({str(f.relative_to(src)):hash_file(f) for f in code}))
    pins = dict(inputs=args.input_sha256, cases=args.cases_sha256, runs=evidence)
    gate_cache = {}
    if args.reuse:
        previous = read_json(args.reuse/"aggregate.json")
        files = args.reuse/"private.jsonl"
        if (previous["fixed"] != fixed or previous["pins"] != pins
                or hash_file(files) != previous["private_sha256"] or "A100" not in previous["runtime"]["device"]):
            raise ValueError("earlier gate outputs are not from the same trial")
        runtime = previous["runtime"]
        for row in rows(files):
            key = row["case_id"]
            for arm in ARMS:
                old = row["arms"][arm]
                if old["raw_sha256"] != digest(raw[key][arm]):
                    raise ValueError("cached gate detached from original first nomination")
                _,candidate = first_response(articles[key],raw[key][arm])
                binding = digest([V7_1_R13,articles[key],candidate,False])
                if candidate is not None and old["checked"]["binding"] != binding:
                    raise ValueError("cached verifier binding mismatch")
                gate_cache[binding] = old["checked"]
        def gate(article, candidate):
            return gate_cache[digest([V7_1_R13,article,candidate,False])]
    else:
        import torch
        import transformers
        from tools.article_study.claim_ablation import load_score
        if not torch.cuda.is_available() or "A100" not in torch.cuda.get_device_name():
            raise RuntimeError("fixed r13 inference requires the competition A100")
        score = load_score(args.citation_models/"nli", args.citation_models)
        runtime = dict(device=torch.cuda.get_device_name(), torch=torch.__version__, transformers=transformers.__version__)
        def gate(article, candidate):
            binding = digest([V7_1_R13,article,candidate,False])
            if binding not in gate_cache:
                gate_cache[binding] = fixed_gate(article,candidate,score)
            return gate_cache[binding]
    args.out.mkdir(exist_ok=False, parents=True, mode=0o700)
    private_path = args.out/"private.jsonl"
    with private_path.open("x") as f:
        results = []
        for key, pair in raw.items():
            r = evaluate(articles[key],cases[key],pair,gate,reviews,used)
            f.write(canonical(r)+"\n");f.flush();results.append(r)
    if set(reviews) != used:
        raise ValueError("adjudication not bound to an observed article and set of links")
    populations = {}
    for co in COHORTS:
        subset = [r for r in results if r["cohort"] == co]
        populations[co] = dict(overall=summary(subset), slices={
            s:summary([r for r in subset if r["slice"]==s]) for s in SLICES if any(r["slice"]==s for r in subset)},
            deliberation=summary([r for r in subset if r["subtype"] == "deliberation"]))
    aggregate = dict(planned=count(list(cases.values())), observed=count(results), fixed=fixed, pins=pins, runtime=runtime,
                     grader_sha256=hash_file(Path(__file__)),
                     private_sha256=hash_file(private_path), source_rereads=len(used), reference_method=REFERENCE_METHOD,
                     review_sha256=hash_file(args.reviews) if args.reviews else None,
                     cohorts=populations, decision=decide(results, complete=not args.partial and len(raw)==len(cases)))
    write_json(args.out/"aggregate.json", aggregate)


if __name__ == "__main__":
    main()
