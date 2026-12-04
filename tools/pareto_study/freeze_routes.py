"""Create the second, output-specific lock. This tool has no access to the sealed articles."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import re

from clue.core import canonical, digest, read_json
from clue.policy import validate_crt
from tools.pareto_study.infer import policy_rows
from tools.pareto_study.observations import file_sha, new_file


def expected_winners(selection):
    official = list(dict.fromkeys(selection["official_priority_ids"]))
    shadow = list(dict.fromkeys(selection["shadow_priority_ids"]))
    if official:
        if not selection["official"]["calculated"]:
            raise ValueError("official_selection_requires_observed_current_actions")
        status, winners = "policy_candidate", official
    elif shadow:
        status, winners = "shadow_candidate", shadow
    else:
        status, winners = "human_review_all", ["HUMAN_ALL"]
    if selection["decision"] != status:
        raise ValueError("selection_status_does_not_match_eligible_results")
    return winners


def freeze_routes(protocol_path, selection_path, selection_run, crt_path, calibration_path,
                  exposure_path, selection_ref, observations_path, eval_commit, out):
    protocol, selection, run, crt, cal, exposed = map(read_json, (
        protocol_path, selection_path, selection_run, crt_path, calibration_path, exposure_path))
    validate_crt(crt)
    if (not run["complete"] or run["stage"] != "selection" or run["article_count"] != 300
            or run["input_sha256"] != protocol["input_sha256"]["selection"]
            or run["fingerprint"] != crt["fingerprint"] or cal["model_fingerprint"] != run["fingerprint"]
            or run["crt_sha256"] != file_sha(crt_path)
            or run["policies_sha256"] != protocol["grid"]["file_sha256"]
            or selection["grid_sha256"] != protocol["grid"]["canonical_sha256"]
            or selection["policy_settings_count"] != 294 or selection["articles"] != 300
            or selection["reference_strata"] != {"normal":16,"high":10,"low":4}
            or not re.fullmatch("[0-9a-f]{40}",eval_commit)):
        raise ValueError("selection_or_runtime_does_not_match_preregistration")
    receipt_path = Path(observations_path).with_name("observation_receipt.json")
    receipt = read_json(receipt_path)
    observed_sha, reference_sha = file_sha(observations_path), file_sha(selection_ref)
    selection_raw = file_sha(Path(selection_run).with_name("scores.jsonl"))
    if (selection.get("lineage", {}).get("observations_sha256") != observed_sha or
            selection.get("lineage", {}).get("reference_sha256") != reference_sha or
            receipt.get("stage") != "selection" or receipt.get("observations_sha256") != observed_sha or
            receipt.get("scores_sha256") != selection_raw or run.get("scores_sha256") != selection_raw or
            receipt.get("runtime_receipt_sha256") != file_sha(selection_run) or
            receipt.get("input_sha256") != run["input_sha256"] or receipt.get("crt_sha256") != file_sha(crt_path) or
            receipt.get("protocol_sha256") != file_sha(protocol_path)):
        raise ValueError("selection_aggregate_not_bound_to_actual_scores_and_reference")
    expected_ids = expected_winners(selection)
    if [p["id"] for p in selection["frozen_policies"]] != expected_ids:
        raise ValueError("frozen_route_ids_differ_from_computed_winners")
    chosen = policy_rows(selection["frozen_policies"],"sealed")
    if not chosen or chosen != selection["frozen_policies"]:
        raise ValueError("missing_or_changed_frozen_routes")
    if selection["decision"] == "human_review_all" and [x["id"] for x in chosen] != ["HUMAN_ALL"]:
        raise ValueError("human_baseline_must_be_the_only_frozen_route")
    if selection["decision"] == "policy_candidate" and not selection["official"]["calculated"]:
        raise ValueError("official_choice_requires_current_actions")
    out.mkdir(parents=True,exist_ok=False,mode=0o700)
    selected=out/"selected.json"
    new_file(selected,canonical(chosen)+"\n")
    lock={"schema":"CLUE-frozen-new-300-route-only-v1","locked_utc":datetime.now(timezone.utc).isoformat(),
          "input_sha256":protocol["input_sha256"]["sealed"],"crt_sha256":file_sha(crt_path),
          "policies_sha256":file_sha(selected),"policy_ids":[p["id"] for p in chosen],
          "model_fingerprint":run["fingerprint"],"code_sha":run["code_sha"],"evaluation_commit":eval_commit,
          "observations_sha256":observed_sha,"observation_receipt_sha256":file_sha(receipt_path),
          "selection_scores_sha256":run["scores_sha256"],"selection_input_sha256":run["input_sha256"],
          "selection_output_sha256":file_sha(selection_path),"selection_reference_sha256":file_sha(selection_ref),
          "selection_run_sha256":file_sha(selection_run),"calibration_input_sha256":cal["input_sha256"],
          "calibration_reference_sha256":cal["reference_sha256"],"calibration_scores_sha256":cal["raw_sha256"],
          "first_protocol_sha256":file_sha(protocol_path),"grid_sha256":protocol["grid"]["file_sha256"],
          "source_exposure_sha256":file_sha(exposure_path),"source_signatures_sha256":exposed["source_signatures_sha256"],
          "calibration_coefficients":crt["calibration"],"impact_cutoffs":crt["impact_cutoffs"],"exclude":crt["exclude"],
          "decision":selection["decision"],"metrics":protocol["selection"]["source_risks"],
          "sealed_metrics":["initial routes","final review requests","technical checks","unavailable",
                            "candidate count before and after quotation rights","difference only if two frozen policies"],
          "independent_seal_human_reference":0,"current_c5_authority":False,"external_auto_approved":False}
    for field in ("runtime_sha256","service_source_sha256","runner_sha256","prompt_sha256"):
        lock[field]=run[field]
    new_file(out/"second.json",canonical(lock)+"\n")
    return lock


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for a in ("protocol","selection","selection-run","crt","calibration","exposure","reference","observations","out"):
        p.add_argument("--"+a,type=Path,required=True)
    p.add_argument("--eval-commit",required=True)
    a=p.parse_args()
    freeze_routes(a.protocol,a.selection,a.selection_run,a.crt,a.calibration,a.exposure,
                  a.reference,a.observations,a.eval_commit,a.out)
