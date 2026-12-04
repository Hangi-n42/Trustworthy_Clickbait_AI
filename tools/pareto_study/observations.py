"""Join frozen A100 records after inference, fit the CRT and preserve the signal used to route."""
import argparse
from collections import Counter, defaultdict
import hashlib
from pathlib import Path

from clue.core import canonical, digest, read_json, rows, text_hash, validate_article
from clue.policy import fit_crt, probability, signals, validate_crt


def file_sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def checked_run(article_file, run_dir, protocol, stage):
    run_dir = Path(run_dir)
    if file_sha(article_file) != protocol["input_sha256"][stage]:
        raise ValueError("source_does_not_match_first_freeze")
    articles = [validate_article(r) for r in rows(article_file)]
    raw = list(rows(run_dir / "scores.jsonl"))
    info = read_json(run_dir / "run.json")
    if not info.get("complete") or info.get("article_count") != 300:
        raise ValueError("incomplete_run")
    input_digest = info.get("input_digest", info.get("input"))
    if (input_digest != digest(articles) or len(raw) != len(articles) or len(raw) != 300
            or len({a["case_id"] for a in articles}) != 300):
        raise ValueError("article_count_or_digest")
    if (info.get("citation_version") != protocol["system"]["verifier"] or
            info.get("evidence_profile") != protocol["system"]["selector"] or
            "A100" not in (info.get("gpu") or info.get("runtime", {}).get("gpu", ""))):
        raise ValueError("wrong_model_profile_or_hardware")
    if info.get("scores_sha256") and info["scores_sha256"] != file_sha(run_dir / "scores.jsonl"):
        raise ValueError("raw_output_sha_mismatch")
    for a, r in zip(articles, raw):
        if (not a["local_inference"] or r["case_id"] != a["case_id"] or r["article_hash"] != digest(a)
                or r["fingerprint"] != info["fingerprint"] or r.get("version", a["version"]) != a["version"]
                or r["rights"] is not a["quotation"]):
            raise ValueError("source_id_version_rights_or_fingerprint_mismatch")
    return articles, raw, info


def calibration(article_file, run_dir, reference_file, protocol):
    articles, raw, info = checked_run(article_file, run_dir, protocol, "calibration")
    refs = list(rows(reference_file))
    refs_by_id = {r["case_id"]: r for r in refs}
    if len(refs) != 300 or len({r["group"] for r in refs}) != 300 or len(refs_by_id) != 300:
        raise ValueError("expected_300_unique_calibration_groups")
    for a in articles:
        ref = refs_by_id[a["case_id"]]
        if (ref["version"] != a["version"] or ref["split"] != "calibration" or
                ref["part"] != 1 or type(ref["changed"]) is not bool):
            raise ValueError("calibration_reference_not_bound_to_article")
    if sum(r["changed"] for r in refs) != 150 or any("evidence_skipped" in r for r in raw):
        raise ValueError("wrong_source_label_balance_or_skipped_calibration_check")
    crt, counts = fit_crt(raw, refs)
    crt["impact_cutoffs"] = protocol["calibration"]["impact_cutoffs"]
    crt["id"] = "pareto294-cal300-" + digest({k:v for k,v in crt.items() if k != "id"})[:16]
    validate_crt(crt)
    err_groups = defaultdict(set)
    error_stages = Counter()
    for row in raw:
        error_stages.update(row["errors"].keys())
        reason = row["errors"].get("evidence")
        if reason:
            err_groups[reason].add(refs_by_id[row["case_id"]]["group"])
    counts_by_reason = {k:len(v) for k,v in sorted(err_groups.items())}
    repeated = {k:n for k,n in counts_by_reason.items() if n >= 2}
    if bool(repeated) != ("all" in crt["exclude"]):
        raise ValueError("source_repeated_failure_exclusion_mismatch")
    valid_scores = {k:sum(probability((r["scores"].get(k) or {}).get("score")) for r in raw)
                    for k in ("dq1","dq1b","dq5","dq6")}
    out = {"n":len(raw), "source_normal":150, "source_constructed":150,
           "groups":len(refs), "regression_valid_points":counts, "valid_ax_questions":valid_scores,
           "unscored_points":{k:len(raw)-v for k,v in counts.items()},
           "valid_both_p1":sum(probability((r["scores"].get("dq1") or {}).get("score")) and
                               probability((r.get("alt") or {}).get("raw")) for r in raw),
           "eligible_for_local_inference":sum(a["local_inference"] for a in articles),
           "quote_rights":sum(a["quotation"] for a in articles),
           "calibration_coefficients":crt["calibration"],"impact_cutoffs":crt["impact_cutoffs"],
           "exclusions":crt["exclude"], "repeated_evidence_reasons_distinct_groups":repeated,
           "evidence_error_reasons_distinct_groups":counts_by_reason, "error_stages_nonexclusive":dict(error_stages),
           "technical_check_passed":sum(bool(r["preview"]) for r in raw),
           "gate_reached":sum("selection" in r["seconds"] for r in raw),
           "without_dq1_answer":len(raw)-valid_scores["dq1"],
           "model_fingerprint":info["fingerprint"], "fingerprint_mismatch_articles":0,
           "runtime_receipt_sha256":file_sha(Path(run_dir)/"run.json"),"raw_sha256":file_sha(Path(run_dir)/"scores.jsonl"),
           "input_sha256":file_sha(article_file),"reference_sha256":file_sha(reference_file),
           "seconds":info.get("elapsed_seconds",info.get("seconds")),
           "gpu_peak_alloc_bytes":info.get("peak_allocated_bytes",info.get("gpu_peak_alloc_bytes"))}
    return crt,out


def observation_rows(article_file, run_dir, group_file, crt, protocol, stage):
    articles, raw, info = checked_run(article_file, run_dir, protocol, stage)
    records = {}
    if group_file:
        groups = list(rows(group_file))
        records = {r["case_id"]:r for r in groups}
        if len(records) != 300 or len(groups) != 300:
            raise ValueError("missing_source_groups")
    if info["fingerprint"] != crt["fingerprint"]:
        raise ValueError("calibration_inference_fingerprint_mismatch")
    output = []
    for a,r in zip(articles,raw):
        if group_file:
            g=records[a["case_id"]]
            if g["version"]!=a["version"] or g["effective_hash"]!=text_hash(a["body"]):
                raise ValueError("source_group_not_bound")
            group=g["original_group"]
        else:
            # The independent sealed manifest already attests one original per row.
            # The effective-body hash below identifies the observed input without reading source labels.
            group=text_hash(a["body"])
        s=r["signals"]
        check=signals(r,crt)
        if s!=check:
            raise ValueError("pre_evidence_signal_changed")
        output.append({**{k:r[k] for k in ("case_id","version","rights","evidence_ok","evidence_evaluated",
                                        "evidence_reason","gate_reached","signals")},
                       "group":group,"rights":a["quotation"],"output_sha256":digest(r)})
    if len({r["group"] for r in output})!=300:
        raise ValueError("expected_distinct_original_groups")
    return output


def new_file(path, content):
    with Path(path).open("x",encoding="utf8") as f:
        f.write(content)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage",choices=("calibration","selection","sealed"))
    for k in ("articles","run","protocol","out"):
        p.add_argument("--"+k,required=True,type=Path)
    for k in ("reference","groups","crt"):
        p.add_argument("--"+k,type=Path)
    a=p.parse_args(); protocol=read_json(a.protocol)
    a.out.mkdir(exist_ok=False,parents=True,mode=0o700)
    if a.stage=="calibration":
        if not a.reference or a.groups or a.crt: p.error("calibration requires --reference")
        c,r=calibration(a.articles,a.run,a.reference,protocol)
        for name,value in (("crt.json",c),("calibration_summary.json",r)):
            new_file(a.out/name,canonical(value)+"\n")
    else:
        if not a.crt or (a.stage=="selection" and not a.groups): p.error("missing phase-specific inputs")
        records=observation_rows(a.articles,a.run,a.groups,read_json(a.crt),protocol,a.stage)
        observed = a.out/"observations.jsonl"
        new_file(observed,"".join(canonical(r)+"\n" for r in records))
        receipt = {"stage":a.stage, "observations_sha256":file_sha(observed),
                   "input_sha256":file_sha(a.articles), "scores_sha256":file_sha(a.run/"scores.jsonl"),
                   "runtime_receipt_sha256":file_sha(a.run/"run.json"),"crt_sha256":file_sha(a.crt),
                   "original_groups_sha256":file_sha(a.groups) if a.groups else None,
                   "protocol_sha256":file_sha(a.protocol)}
        new_file(a.out/"observation_receipt.json",canonical(receipt)+"\n")


if __name__=="__main__":
    main()
