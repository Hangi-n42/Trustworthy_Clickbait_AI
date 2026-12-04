"""Estimate workload for only the labelled selection articles using old recorded durations."""
from decimal import Decimal
from pathlib import Path
import argparse
from clue.core import canonical, read_json, rows
from tools.pareto_study.observations import file_sha, new_file
from tools.pareto_study.policies import BUDGETS


def estimate(aggregate, private, references, historical):
    current = {r["case_id"]:r for r in references}
    past = {r["case_id"]:r for r in historical}
    if len(current) != 30 or set(current) != set(past):
        raise ValueError("need_all_thirty_matched_reference_records")
    for key, r in current.items():
        if any(past[key][k] != r[k] for k in ("version","group","y","istar")):
            raise ValueError("historical_estimate_article_mismatch")
    article_ids=private["sorted_article_ids"]
    c5={k:Decimal(str(r["c5_minutes"])) for k,r in past.items()}
    h={k:Decimal(str(r["h_minutes"])) for k,r in past.items()}
    if any(v<=0 or not v.is_finite() for v in (*c5.values(),*h.values())):
        raise ValueError("invalid_time_estimate")
    def workload(keys, costs):
        total=sum((costs[k] for k in keys),Decimal(0))
        return {"requested_reference_articles":len(keys),"estimated_minutes":float(total),
                "estimated_minus_budget_minutes":{str(b):float(total-Decimal(str(b))) for b in BUDGETS}}
    by_pattern={}
    for key, paths in private["path_by_pattern"].items():
        if len(article_ids)!=len(paths):raise ValueError("pattern_count")
        selected=[cid for cid,path in zip(article_ids,paths) if cid in current and path[2]=="review"]
        by_pattern[key]=workload(selected,c5)
    if aggregate["pattern_count"]!=len(by_pattern):raise ValueError("pattern_count")
    return {"n":30,"time_type":"historical explicit time estimates, not stopwatch or new-output actions",
            "scope":"what-if time for requested C5 reviews only; audit, extra queue and present staffing unmeasured",
            "budgets_minutes":[float(b) for b in BUDGETS], "applied_to_selection_300":False,
            "human_blind_all":workload(list(current),h),"human_c5_all":workload(list(current),c5),
            "per_path_pattern":by_pattern}


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("selection","private","references","historical","out"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    value=estimate(read_json(a.selection), read_json(a.private), list(rows(a.references)),list(rows(a.historical)))
    value["historical_ledger_sha256"]=file_sha(a.historical)
    new_file(a.out,canonical(value)+"\n")
