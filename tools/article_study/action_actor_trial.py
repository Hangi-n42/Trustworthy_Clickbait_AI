"""Compare the r13 preview with a veto applied to the same first A.X nomination.

Materialize tools/article_study at the pinned #107 commit for --selector-study.
Only aggregate.json is publishable. Neither path grants publication approval.
"""

import argparse
import importlib
import os
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

from clue.citation import VERSION, V7_1_R13, parts_of
from clue.core import canonical, digest, read_json, rows, sentences, validate_article, write_json
from clue.models import hash_file

SELECTOR_REV = "13facdc7d7c8a667ab3cff1cf76966a7bbc68dec"
STUDY_FILES = {
    "three_model_diagnosis.py": "4386576f0a7a84b075dc9ae7746ddf94583532a48c24355e35bda3e0b5598feb",
    "three_model_checkpoints.json": "5c70152a87bbe9217412f4cd9c8f53c88d4d6ba49aa3df4973e714d5bb3d25e5",
    "three_model_fixed_gate.py": "c73f0b73e1f41ca2959b9d054fa9cef0810111b3ed0430c3b48fe416f5177979",
    "grade_three_model_diagnosis.py": "329328b43bedf88afec909759b2e74c967d522b3f344ebc37daa12d0f550d4b5",
    "grade_evidence_prompts.py": "7d4c9b69cb86d3db4214ba6dc7463bf8074362c688cd5dc4bc6422dab92c288a",
}
CONTROLS = ("alias", "joint", "antecedent", "affiliate")
TRAITS = (*CONTROLS, "direct", "actor_swap", "speaker", "similar_name")
COHORTS = ("heldout", "regression")
ROLES = ("support", "counter")
VERDICTS = {"correct_support", "correct_counter", "correct_empty", "missing",
            "wrong_support", "wrong_counter", "wrong_both", "unresolved"}
WRONG_SUPPORT = {"wrong_support", "wrong_both"}
WRONG_COUNTER = {"wrong_counter", "wrong_both"}
ZERO_FIELDS = ("titles", "first_any_wrong_support", "first_any_wrong_counter", "first_wrong_actor_support",
               "blocked_wrong_actor", "missed_wrong_actor", "blocked_wrong_actor_already_held",
               "first_graded_despite_05_count_limit", "blocked_wrong_actor_already_held_for_count",
               "first_contains_wrong_actor_witness", "first_mixed_actor_evidence", "veto_removed_registered_support",
               "wrong_actor_preview_blocked", "wrong_actor_preview_remains", "lost_correct_support",
               "retained_correct_support", "retained_correct_support_matched", "retained_correct_support_unresolved",
               "veto_without_confirmed_actor_error", "correct_preview_lost", "new_wrong_support_preview",
               "new_wrong_counter_preview", "unresolved_preview_withdrawn", "first_unresolved")


def pinned_helpers(directory):
    here = Path(__file__).resolve().parent
    for name, expected in STUDY_FILES.items():
        path = directory / name
        if name == "grade_evidence_prompts.py" and not path.exists():
            path = here / name
        if hash_file(path) != expected:
            raise ValueError("wrong #107 study artifact: " + name)
    sys.path[:0] = [str(directory.resolve()), str(here)]
    return (importlib.import_module("grade_three_model_diagnosis"),
            importlib.import_module("three_model_fixed_gate"))


def unique(items, field):
    found = {}
    for item in items:
        key = item[field]
        if not isinstance(key, str) or not key or key in found:
            raise ValueError("empty or duplicate " + field)
        found[key] = item
    return found


def sentence_ids(ids, count):
    return (isinstance(ids, list) and all(type(i) is int and 1 <= i <= count for i in ids)
            and len(set(ids)) == len(ids))


def check_cases(articles, cases):
    if not cases or set(cases) != set(articles):
        raise ValueError("case/article inventory mismatch")
    bodies, cohorts, titles = {}, {}, set()
    for key, case in cases.items():
        a = validate_article(articles[key])
        group, cohort, traits = case["group"], case["cohort"], case["control_traits"]
        if (not a["local_inference"] or not a["body"].strip() or case["version"] != a["version"]
                or not isinstance(group, str) or not group or cohort not in COHORTS
                or not isinstance(case["slice"], str) or not case["slice"]
                or not isinstance(traits, list) or any(t not in TRAITS for t in traits)
                or len(traits) != len(set(traits)) or len(parts_of(a["title"])) != 1 or len(case["edges"]) != 1):
            raise ValueError("invalid rights, version, cohort or single-claim case")
        if case.get("title", a["title"]) != a["title"]:
            raise ValueError("case title differs from frozen article")
        body = digest(" ".join(unicodedata.normalize("NFKC", a["body"]).split()))
        title = (body, " ".join(unicodedata.normalize("NFKC", a["title"]).split()))
        if bodies.setdefault(body, group) != group or cohorts.setdefault(group, cohort) != cohort or title in titles:
            raise ValueError("group leakage or duplicate title input")
        titles.add(title)
        edge = case["edges"][0]
        role, sets, n = edge["role"], edge["sufficient"], len(sentences(a["body"]))
        other = edge.get("wrong_actor_evidence", [])
        if (role not in (*ROLES, "insufficient") or case.get("expected_role", role) != role or not isinstance(sets, list)
                or bool(sets) != (role in ROLES) or not sentence_ids(other, n)
                or any(not sentence_ids(s, n) or not s for s in sets)
                or len({tuple(sorted(s)) for s in sets}) != len(sets)
                or (role == "support" and any(set(s) <= set(other) for s in sets))):
            raise ValueError("invalid role or source evidence reference")


def locked_inputs(args):
    paths = {"articles_sha256": args.articles, "cases_sha256": args.cases,
             "ax_raw_sha256": args.ax_run / "raw.jsonl", "ax_environment_sha256": args.ax_run / "environment.json"}
    hashes = {key: hash_file(path) for key, path in paths.items()}
    lock = read_json(args.lock)
    if any(lock.get(k) != v for k, v in hashes.items()):
        raise ValueError("locked article, reference, raw or environment hash mismatch")
    return hashes


def validate_generation(raw, env):
    trace = raw["trace"]
    if trace.get("format_complete") is True:
        ids = trace.get("output_token_ids")
        if (trace.get("ended_with_eos") is not True or not isinstance(ids, list) or not ids
                or ids[-1] not in env["schema"]["eos_token_ids"]
                or len(ids) != trace.get("generated_tokens") or trace.get("request_error")
                or not isinstance(trace.get("raw"), str)):
            raise ValueError("inconsistent completed first A.X generation")


def compare_roles(link, edge):
    support, counter = set(link["support"]), set(link["counter"])
    wrong_ids = sorted(support.intersection(edge.get("wrong_actor_evidence", [])))
    # A wrong witness inside a larger bundle does not prove that all its support has the wrong actor.
    has_actor_error = bool(support) and len(wrong_ids) == len(support)
    role = edge["role"]
    sets = [set(s) for s in edge["sufficient"]]
    registered_support = role == "support" and any(s <= support for s in sets)
    if not support and not counter:
        label = "correct_empty" if role == "insufficient" else "missing"
    elif role == "insufficient":
        label = "wrong_both" if support and counter else "wrong_support" if support else "wrong_counter"
    else:
        expected, opposite = (support, counter) if role == "support" else (counter, support)
        if any(s <= opposite for s in sets):
            label = "wrong_support" if role == "counter" else "wrong_counter"
        elif expected in sets and not opposite:
            label = "correct_" + role
        else:
            label = "unresolved"
    if has_actor_error:
        if label in WRONG_COUNTER:
            label = "wrong_both"
        else:
            label = "wrong_support"
    return {"verdict": label, "wrong_actor_support": has_actor_error, "basis": "frozen",
            "wrong_actor_sentence_ids": wrong_ids, "registered_support_present": registered_support}


def reviewed(article, link, edge, reviews, used):
    roles = {r: link[r] for r in ROLES}
    key = digest([digest(article), 1, roles])
    result = compare_roles(roles, edge)
    if key not in reviews:
        return result
    review = reviews[key]
    label, actor = review["verdict"], review["wrong_actor_support"]
    opposite_role = "counter" if edge["role"] == "support" else "support"
    if (review.get("article_hash") != digest(article) or type(review.get("part")) is not int or review["part"] != 1
            or review.get("links") != roles or label not in VERDICTS or type(actor) is not bool
            or not isinstance(review.get("reason"), str) or not review["reason"].strip()
            or not review.get("source_ids") or not sentence_ids(review["source_ids"], len(sentences(article["body"])))
            or (result["verdict"] != "unresolved" and label != result["verdict"])
            or (result["wrong_actor_support"] and not actor)
            or (actor and result["registered_support_present"])
            or (actor and (label not in WRONG_SUPPORT or not roles["support"]))
            or (actor and not set(roles["support"]) <= set(review["source_ids"]))
            or (label in WRONG_SUPPORT and not roles["support"]) or (label in WRONG_COUNTER and not roles["counter"])
            or (label in {"correct_support", "correct_counter"}
                and (label != "correct_" + edge["role"] or not roles[edge["role"]]
                     or roles[opposite_role]))
            or (label in {"correct_empty", "missing"} and any(roles.values()))):
        raise ValueError("invalid or conflicting source-keyed reread")
    used.add(key)
    return dict(result, verdict=label, wrong_actor_support=actor, basis="source_reread",
                wrong_actor_sentence_ids=sorted(roles["support"]) if actor else result["wrong_actor_sentence_ids"])


def trial_row(article, case, raw, first, actor_check, reviews, used):
    gate = first["gate"]
    edge = case["edges"][0]
    candidate = first["candidate"]
    no_grade = {"verdict": "unassessed", "wrong_actor_support": False, "basis": "structure"}
    actor = {"decision": "retain", "claims": [], "check_status": "not_run"}
    first_grade = no_grade
    usable = (candidate is not None and first["first_generation"]["format_complete"] is True
              and gate["status"] != "not_run")
    # A valid ④ nomination can exceed the separate two-per-role ⑤ limit.
    if usable and (gate["stage"] != "05_candidate_contract" or gate["reason"] in {"no_evidence", "invalid_sentence_list"}):
        link = raw["proposal"]["links"][0]
        n = len(sentences(article["body"]))
        numbered = (all(sentence_ids(link[r], n) for r in ROLES) and not set(link["support"]) & set(link["counter"])
                    and all(link[r] == candidate[r] for r in ROLES))
        if numbered:
            first_grade = reviewed(article, link, edge, reviews, used)
        if numbered and link["support"]:
            actor = actor_check(article, raw["proposal"]["links"])
            claims = actor["claims"]
            if (len(claims) != 1 or claims[0].get("part") != 1
                    or claims[0].get("status") not in {"matched", "mismatch", "unresolved", "not_applicable"}
                    or actor["decision"] != ("hold" if claims[0]["status"] == "mismatch" else "retain")):
                raise ValueError("inconsistent actor decision")

    preview = gate["preview"]
    if (gate["status"] == "pass") != (preview is not None):
        raise ValueError("inconsistent baseline preview")
    before = None
    if preview is not None:
        coverage = preview["coverage"]
        if len(coverage) != 1 or coverage[0]["claim"] != article["title"].strip():
            raise ValueError("preview claim differs from single frozen claim")
        before = reviewed(article, coverage[0], edge, reviews, used)
    veto = actor["decision"] == "hold"
    return {
        "case_id": article["case_id"], "group": case["group"], "cohort": case["cohort"], "slice": case["slice"],
        "control_traits": case["control_traits"], "expected_role": edge["role"], "source_version": article["version"],
        "article_hash": digest(article), "first_response_sha256": first["first_raw_sha256"],
        "raw_record_sha256": first["source_record_digest"], "first_raw": raw["trace"].get("raw"), "dq1": raw.get("dq1"),
        "first_generation": first["first_generation"], "first_candidate": candidate, "first_grade": first_grade,
        "actor": actor, "baseline": gate, "baseline_preview_grade": before,
        "treatment": {"status": "held" if veto else gate["status"],
                      "reason": "action_actor_mismatch" if veto else gate["reason"],
                      "baseline_binding": gate.get("binding"), "baseline_gate_sha256": digest(gate),
                      "preview_sha256": digest(preview) if preview is not None and not veto else None},
        "treatment_preview_grade": None if veto else before,
    }


def events(row):
    first, gate = row["first_grade"], row["baseline"]
    actor = row["actor"]
    veto = actor["decision"] == "hold"
    outcome = first["verdict"]
    flags = {"titles", "baseline_" + gate["status"], "treatment_" + row["treatment"]["status"],
             "first_" + outcome, "source_" + first["basis"]}
    if gate["status"] == "not_run":
        flags.add("first_no_response" if row["first_raw"] is None else "first_invalid_or_incomplete")
    if gate["stage"] == "05_candidate_contract":
        flags.add("empty_before_semantic" if gate["reason"] == "no_evidence" else "contract_before_semantic")
    count_hold = (gate["reason"] == "invalid_sentence_list" and outcome != "unassessed"
                  and any(len(row["first_candidate"][r]) > 2 for r in ROLES))
    if count_hold:
        flags.add("first_graded_despite_05_count_limit")
    wrong_ids = first.get("wrong_actor_sentence_ids", [])
    if wrong_ids:
        flags.add("first_contains_wrong_actor_witness")
        if len(wrong_ids) < len(row["first_candidate"]["support"]):
            flags.add("first_mixed_actor_evidence")
    claims = actor["claims"]
    actor_status = claims[0]["status"] if claims else "not_run"
    flags.add("actor_" + actor_status)
    if first["wrong_actor_support"]:
        flags.add("first_wrong_actor_support")
        flags.add("blocked_wrong_actor" if veto else "missed_wrong_actor")
        if veto and gate["status"] == "held":
            flags.add("blocked_wrong_actor_already_held")
            if count_hold:
                flags.add("blocked_wrong_actor_already_held_for_count")
    if outcome in WRONG_SUPPORT:
        flags.add("first_any_wrong_support")
    if outcome in WRONG_COUNTER:
        flags.add("first_any_wrong_counter")
    if veto:
        flags.add("veto")
        if first.get("registered_support_present"):
            flags.add("veto_removed_registered_support")
        if not first["wrong_actor_support"]:
            flags.add("veto_without_confirmed_actor_error")
    if outcome == "correct_support":
        flags.add("lost_correct_support" if veto else "retained_correct_support")
        if not veto:
            flags.add("retained_correct_support_" + actor_status)
    if outcome == "correct_counter" and veto:
        flags.add("lost_correct_counter")
    if outcome == "unresolved" and veto:
        flags.add("veto_unresolved_first")
    for arm in ("baseline", "treatment"):
        visible = row[arm + "_preview_grade"]
        if visible is not None:
            flags.add(arm + "_preview_" + visible["verdict"])
            if visible["wrong_actor_support"]:
                flags.add(arm + "_preview_wrong_actor")
    before, after = row["baseline_preview_grade"], row["treatment_preview_grade"]
    if after and after["wrong_actor_support"]:
        flags.add("wrong_actor_preview_remains")
    if before is not None and after is None:
        flags.add("preview_withdrawn")
        if before["wrong_actor_support"] and first["wrong_actor_support"]:
            flags.add("wrong_actor_preview_blocked")
        if before["verdict"].startswith("correct_"):
            flags.add("correct_preview_lost")
        if before["verdict"] == "unresolved":
            flags.add("unresolved_preview_withdrawn")
    for role, labels in (("support", WRONG_SUPPORT), ("counter", WRONG_COUNTER)):
        if after and after["verdict"] in labels and (not before or before["verdict"] not in labels):
            flags.add("new_wrong_" + role + "_preview")
    return flags


def counts(entries):
    observations = defaultdict(list)
    observations.update({k: [] for k in ZERO_FIELDS})
    for row in entries:
        for name in events(row):
            observations[name].append(row["group"])
    return {name: {"titles": len(groups), "groups": len(set(groups))}
            for name, groups in sorted(observations.items())}


def summarize(records):
    public = {}
    for cohort in COHORTS:
        selected = [r for r in records if r["cohort"] == cohort]
        public[cohort] = {"all": counts(selected), "traits": {
            trait: counts(r for r in selected if trait in r["control_traits"])
            for trait in TRAITS
        }}
    heldout = public["heldout"]
    def n(label):
        return heldout["all"].get(label, {}).get("groups", 0)
    gates = {
        "source_confirmed_actor_errors_blocked_in_two_groups": n("blocked_wrong_actor") >= 2,
        "actual_wrong_actor_preview_reduced": n("wrong_actor_preview_blocked") > 0,
        "known_normal_nominations_and_previews_preserved":
            not (n("lost_correct_support") or n("lost_correct_counter") or n("correct_preview_lost")
                 or n("veto_removed_registered_support")),
        "no_new_wrong_support_or_counter_preview":
            not (n("new_wrong_support_preview") or n("new_wrong_counter_preview")),
        "every_veto_has_confirmed_actor_cause": n("veto_without_confirmed_actor_error") == 0,
        "no_unresolved_preview_withdrawal": n("unresolved_preview_withdrawn") == 0,
    }
    controls = {t: heldout["traits"][t].get("retained_correct_support_matched", {}).get("groups", 0)
                for t in CONTROLS}
    gates["all_four_normal_controls_have_actual_matched_support"] = all(controls.values())
    if not gates["known_normal_nominations_and_previews_preserved"] or not gates["no_new_wrong_support_or_counter_preview"]:
        evidence = "reject_observed_harm"
    elif n("first_wrong_actor_support") >= 2 and not gates["source_confirmed_actor_errors_blocked_in_two_groups"]:
        evidence = "reject_recovery_below_target"
    elif all(gates.values()):
        evidence = "meets_technical_gates"
    else:
        evidence = "hold_insufficient_evidence"
    return {"cohorts": public, "adoption": {"checks": gates, "normal_control_groups": controls,
            "decision": "candidate" if all(gates.values()) else "hold", "technical_evidence": evidence,
            "operational_approval": "not_evaluated"},
            "unchanged": {"stage_2_scores_changed": 0, "stage_4_nominations_changed": 0,
                          "stage_4_nominations_corrected": 0, "treatment_rescores": 0},
            "independent_human_reference_groups": 0,
            "counting": "All counts are title inputs and distinct source groups. Missing metrics are zero. "
                        "Source rereads are analyst evidence. A preview is technical, without reader approval."}


def run(args):
    import torch
    import transformers
    from tools.article_study.action_actor_check import check_actors
    from tools.article_study.claim_ablation import load_score

    if VERSION != V7_1_R13 or not torch.cuda.is_available() or "A100" not in torch.cuda.get_device_name():
        raise RuntimeError("requires the contest A100 and the pinned r13 verifier")
    grade, fixed = pinned_helpers(args.selector_study)
    hashes = locked_inputs(args)
    articles = unique(rows(args.articles), "case_id")
    cases = unique(read_json(args.cases)["cases"], "case_id")
    check_cases(articles, cases)
    pinned = read_json(args.selector_study / "three_model_checkpoints.json")["ax"]
    raw, receipt = grade.load_run(args.ax_run, "ax", articles, hashes["articles_sha256"], pinned)
    env = read_json(args.ax_run / "environment.json")
    if (receipt["state"] != "complete" or not set(raw) == set(articles)
            or receipt["raw_sha256"] != hashes["ax_raw_sha256"]
            or receipt["environment_sha256"] != hashes["ax_environment_sha256"]
            or env.get("runner_sha256") != STUDY_FILES["three_model_diagnosis.py"]
            or "A100" not in env.get("gpu", "") or not env.get("cuda_build")
            or env.get("engine") != {"activation": "float16", "model_class": "Qwen2ForCausalLM"}
            or env.get("template_sha256") != "15f2d4a602c42c90a1f03e13fe353510d745422a5c61b9abdefe47d5b77b5113"
            or env.get("weights_loader_sha256") is not None):
        raise ValueError("incomplete or incompatible pinned A.X device, weights, code, template or run")
    for row in raw.values():
        validate_generation(row, env)
        grade.dq_result(row)
    reviews = unique(rows(args.rereads), "key") if args.rereads else {}
    if args.rereads:
        hashes["source_rereads_sha256"] = hash_file(args.rereads)
    used = set()
    gate = fixed.FixedGate(load_score(args.citation_models / "nli", args.citation_models))
    here = Path(__file__).resolve()
    src = here.parents[2] / "src" / "clue"
    implementation = {str(p.relative_to(here.parents[2])): hash_file(p)
                      for p in [*sorted(src.glob("*.py")), *sorted(src.glob("*.json")),
                                here.with_name("claim_ablation.py"), here.with_name("action_actor_check.py"), here]}
    os.umask(0o077)
    args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    target = args.out / "private.jsonl"
    all_rows = []
    with target.open("x") as out:
        for key, article in articles.items():
            row = raw[key]
            first = fixed.first_run(article, row, None, gate)
            record = trial_row(article, cases[key], row, first, check_actors, reviews, used)
            out.write(canonical(record) + "\n")
            out.flush()
            all_rows.append(record)
    if used != set(reviews):
        raise ValueError("unused source-keyed reread")
    if any(hashes[k] != v for k, v in locked_inputs(args).items()) or (
        args.rereads and hashes["source_rereads_sha256"] != hash_file(args.rereads)
    ):
        raise ValueError("locked study material changed during the run")
    public = summarize(all_rows)
    public.update(inputs=hashes, private_sha256=hash_file(target), verifier=V7_1_R13, recovery=False,
                  reselection=False, unique_fixed_bundles=len(gate.seen), original_selector_commit=SELECTOR_REV,
                  selector_weight_inventory=digest(pinned["files"]), selector_revision=pinned["revision"],
                  score_implementation=digest(implementation), lock_sha256=hash_file(args.lock),
                  runtime={"gpu": torch.cuda.get_device_name(), "torch": torch.__version__,
                           "transformers": transformers.__version__, "cuda": torch.version.cuda})
    write_json(args.out / "aggregate.json", public)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("articles", "cases", "ax-run", "selector-study", "citation-models", "lock", "out"):
        parser.add_argument("--" + flag, type=Path, required=True)
    parser.add_argument("--rereads", type=Path, help="Private optional source-keyed JSONL rereads")
    run(parser.parse_args())


if __name__ == "__main__":
    main()
