"""Attribute fixed first-nomination outcomes. Only aggregate.json is shareable."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

from clue.citation import V7_1_R13, parts_of
from clue.core import canonical, digest, read_json, strict_json
from clue.models import hash_file

if __package__:
    from .grade_three_model_diagnosis import FAIL, MODEL_PROFILES, PASS, combine, index_file, role_assessment
else:
    from grade_three_model_diagnosis import FAIL, MODEL_PROFILES, PASS, combine, index_file, role_assessment


def links_only(row):
    return {role: sorted(row[role]) for role in ("support", "counter")}


def displayed_states(preview, article, edges, reviews):
    coverage = preview["coverage"]
    parts = parts_of(article["title"])
    if (preview["claim"] != article["title"] or len(parts) != len(coverage) or len(parts) != len(edges)
            or any(p["claim"] != row["claim"] for p, row in zip(parts, coverage))):
        raise ValueError("preview claim version or numbering mismatch")
    quotes = {q["id"] for q in preview["quotes"]}
    displayed = []
    for i, (edge, row) in enumerate(zip(edges, coverage), 1):
        link = links_only(row)
        if not set(link["support"] + link["counter"]) <= quotes:
            raise ValueError("coverage uses a sentence missing from the preview")
        key = digest([digest(article), i, link])
        state = reviews.get(key, role_assessment(link, edge)["reconciled"])
        displayed.append((state, link))
    return displayed


def same_wrong_role(first, display, edge):
    a, b = first, display
    if a == b and any(b.values()):
        return True
    if edge["role"] == "insufficient":
        return any(set(a[role]) & set(b[role]) for role in ("support", "counter"))
    opposite = "counter" if edge["role"] == "support" else "support"
    common = set(a[opposite]) & set(b[opposite])
    return any(set(bundle) <= common for bundle in edge["sufficient"])


def classify(item, first, edges, display, alternative_pass):
    gate = item["gate"]
    if gate["status"] == "not_run":
        return "04_first_unavailable"
    if gate["status"] == "unassessed":
        return "05_technical_error"
    if gate["stage"] == "05_candidate_contract" and gate["reason"] != "no_evidence":
        return "05_candidate_contract"
    if not edges:
        return "no_claim_reference"
    state = first["reconciled"]
    incomplete = any(e["role"] == "insufficient" for e in edges)
    if gate["status"] == "pass":
        if state == FAIL and any(
            part["reconciled"] == FAIL and grade == FAIL and same_wrong_role(link, actual, edge)
            for part, link, (grade, actual), edge in zip(first["parts"], first["links"], display, edges)
        ):
            return "04_05_same_wrong_displayed_role"
        if state == PASS and any(grade == FAIL for grade, _ in display):
            return "05_wrong_display_after_correct_first"
        if state == PASS and not incomplete and all(grade == PASS for grade, _ in display):
            return "correct_supported_preview"
        return "unresolved"
    # Missing evidence is a legitimate selection outcome. Other technical errors carry no semantic verdict.
    inspection = gate["inspection"]
    semantic_hold = inspection is not None and (
        inspection["reason"] == gate["reason"] or (gate["stage"] == "05_final_role" and
        (gate["reason"].startswith(("counter_", "support_", "independent_support_")) or
         gate["reason"] in {"same_assertion_not_counter", "explicit_counter_relation_missing", "forecast_or_plan_used_as_fact"})))
    if gate["reason"] != "no_evidence" and not semantic_hold:
        return "05_technical_error"
    if state == PASS and incomplete and all(
        not any(link.values()) for edge, link in zip(edges, first["links"]) if edge["role"] == "insufficient"
    ):
        return "correct_empty_hold"
    if state == PASS and not incomplete and semantic_hold:
        return "05_holds_sufficient_first"
    if state == FAIL and alternative_pass:
        return "04_error_alternative_05_pass"
    return "unresolved"


def attribute(freeze, gate_dir, grade_summary, grade_details):
    summary, result = read_json(grade_summary), read_json(gate_dir/"aggregate.json")
    private_grade_bytes = grade_details.read_bytes()
    grade_hash = sha256(private_grade_bytes).hexdigest()
    if summary.get("private_details_sha256") != grade_hash:
        raise ValueError("grading summary/detail digest mismatch")
    lock = freeze/"data.sha256"
    hashes = {name: h for h, name in (line.split(maxsplit=1) for line in lock.read_text().splitlines())}
    gate_bytes = (gate_dir/"private.jsonl").read_bytes()
    gate_hash = sha256(gate_bytes).hexdigest()
    if (summary["key_sha256"] != hash_file(lock) or gate_hash != result["private_details_sha256"]
            or result["version"] != V7_1_R13 or result["recovery"] is not False or result["reselection"] is not False):
        raise ValueError("incompatible gate, grading or input versions")
    for name in ("inputs.jsonl", "groups.json", "references.json", "fixed_inputs.jsonl"):
        if hash_file(freeze/name) != hashes[name] or (name != "groups.json" and result["inputs"][name] != hashes[name]):
            raise ValueError("frozen data changed: " + name)
    arts = index_file(freeze/"inputs.jsonl", "case_id")
    groups, refs = read_json(freeze/"groups.json"), read_json(freeze/"references.json")
    fixed = index_file(freeze/"fixed_inputs.jsonl", "id")
    graded = strict_json(private_grade_bytes)
    detail = graded["by_model"]
    models = tuple(summary.get("models", summary["runs"]))
    if (len(set(models)) != len(models) or set(models) != set(summary["runs"]) or set(models) != set(detail)
            or not any(set(models) <= set(profile) for profile in MODEL_PROFILES.values())):
        raise ValueError("grading model profile mismatch")
    if "models" in summary or "models" in graded:
        if (graded.get("models") != summary.get("models") or graded.get("profile") != summary.get("profile")
                or models not in MODEL_PROFILES.values()
                or ("profile" in summary and models != MODEL_PROFILES.get(summary["profile"]))):
            raise ValueError("grading model profile mismatch")
    raw_arms = {name.removesuffix("_raw") for name in result["inputs"] if name.endswith("_raw")}
    env_arms = {name.removesuffix("_environment") for name in result["inputs"] if name.endswith("_environment")}
    if raw_arms != env_arms or not raw_arms <= set(models):
        raise ValueError("gate and grading model profile mismatch")
    reviews = {}
    for entries in detail.values():
        for cid, entry in entries.items():
            first, edges = entry["first"], refs.get(cid, {}).get("edges", [])
            if first["links"] is None or not edges:
                continue
            if len(edges) != len(first["parts"]) or len(edges) != len(first["links"]):
                raise ValueError("graded claim count mismatch")
            states = []
            for i, (p, link, edge) in enumerate(zip(first["parts"], first["links"], edges), 1):
                key = digest([digest(arts[cid]), i, link])
                if p["part"] != i or p["review_key"] != key:
                    raise ValueError("grade refers to different article or first links")
                if "source_review" in p:
                    outcome = p["source_review"]["outcome"]
                    if reviews.setdefault(key, outcome) != outcome:
                        raise ValueError("conflicting source review")
                else:
                    outcome = role_assessment(link, edge)["reconciled"]
                if p["reconciled"] != outcome:
                    raise ValueError("reconciled claim grade mismatch")
                states.append(outcome)
            if first["reconciled"] != (FAIL if FAIL in states else combine(states)):
                raise ValueError("reconciled title grade mismatch")
    by_model = defaultdict(dict)
    alternatives = defaultdict(list)
    for line in gate_bytes.splitlines():
        if not line.strip():
            continue
        item = strict_json(line)
        arm, key, check = item["arm"], item["id"], item["gate"]
        if arm in raw_arms:
            if key in by_model[arm]:
                raise ValueError("duplicate model/input")
            by_model[arm][key] = item
            continue
        if key not in fixed:
            raise ValueError("unexpected reference or unbound model observations")
        row = fixed.pop(key)
        a = row["article"]
        if (arm != row["reference_type"] or item["article_hash"] != digest(a) or item["candidate"] != row["candidate"]
                or check["binding"] != digest([V7_1_R13, a, row["candidate"], False])):
            raise ValueError("fixed input or version mismatch")
        if arm == "preinference_source_checked_analyst":
            cid = a["case_id"]
            if digest(a) != digest(arts[cid]):
                raise ValueError("reference attached to different article version")
            if check["status"] != "pass":
                continue
            display = displayed_states(check["preview"], a, refs[cid]["edges"], reviews)
            if all(v == PASS for v, _ in display) and all(e["role"] != "insufficient" for e in refs[cid]["edges"]):
                alternatives[cid].append(key)
    if fixed:
        raise ValueError("missing fixed gate input")
    observations, bins = [], defaultdict(list)
    for arm in models:
        if arm not in raw_arms:
            continue
        if (result["inputs"][arm+"_raw"] != summary["runs"][arm]["raw_sha256"]
                or result["inputs"][arm+"_environment"] != summary["runs"][arm]["environment_sha256"]
                or set(by_model[arm]) != set(arts) or set(detail[arm]) != set(arts)):
            raise ValueError("model run hashes or coverage differ")
        for cid, item in by_model[arm].items():
            a, entry, gate = arts[cid], detail[arm][cid], item["gate"]
            gid = entry["group"]
            if (item["article_hash"] != digest(a) or item["source_version"] != a["version"]
                    or groups[gid]["source_version"] != arts[gid]["version"] or a["body"] != arts[gid]["body"]):
                raise ValueError("article or group/version mismatch")
            first = entry["first"]
            if first["links"] is not None:
                observed = item["first_valid_links"]
                if first["links"] != [links_only(observed[str(i)]) for i in range(1,len(observed)+1)]:
                    raise ValueError("grade and gate first nominations differ")
            elif gate["status"] != "not_run":
                raise ValueError("gate ran without a graded first nomination")
            if gate["status"] != "not_run" and (
                item["first_candidate_sha256"] != digest(item["candidate"]) or
                gate["binding"] != digest([V7_1_R13, a, item["candidate"], False])
            ):
                raise ValueError("fixed gate not bound to first candidate")
            edges = refs.get(cid, {}).get("edges", [])
            display = displayed_states(gate["preview"], a, edges, reviews) if edges and gate["status"] == "pass" else []
            category = classify(item, first, edges, display, bool(alternatives[cid]))
            group, cohort = groups[gid]["original_group"], groups[gid]["cohort"]
            bins[arm,cohort].append((category, group, bool(edges)))
            observations.append(dict(model=arm,id=cid,group=gid,cohort=cohort,category=category,
                                     article_hash=item["article_hash"],source_version=a["version"],
                                     registered=bool(edges),first_state=first["reconciled"],stage=gate["stage"],reason=gate["reason"],
                                     sufficient_alternatives=alternatives[cid],displayed=display))
    totals = defaultdict(dict)
    for (arm, cohort), records in bins.items():
        counts = Counter(k for k,_,_ in records)
        totals[arm][cohort] = dict(inputs=len(records),reference_inputs=sum(registered for _,_,registered in records),
            source_groups=len({g for _,g,_ in records}),
            categories={k:dict(inputs=n,source_groups=len({g for c,g,_ in records if c==k})) for k,n in counts.items()})
    return dict(models=totals, gate_sha256=gate_hash, graded_sha256=grade_hash,
                grading_summary_sha256=hash_file(grade_summary), registered_sha256=hash_file(lock)), observations


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("freeze", "gate", "grade-summary", "grade-details", "out"):
        p.add_argument("--"+k, type=Path, required=True)
    args = p.parse_args()
    summary, detail = attribute(args.freeze,args.gate,args.grade_summary,args.grade_details)
    args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    (args.out/"private.jsonl").write_text("".join(canonical(row)+"\n" for row in detail))
    (args.out/"aggregate.json").write_text(canonical(summary)+"\n")


if __name__ == "__main__":
    main()
