import json
from pathlib import Path

import pytest

from clue.core import canonical, digest
from tools.pareto_study.freeze_routes import expected_winners
from tools.pareto_study.observations import checked_run, file_sha


def test_checked_run_rejects_rights_escalation_even_when_all_source_hashes_match(tmp_path):
    articles=[{"case_id":str(i),"version":"v1","title":"t","body":"b",
               "local_inference":True,"quotation":False} for i in range(300)]
    path=tmp_path/"articles.jsonl"
    path.write_text("".join(canonical(a)+"\n" for a in articles))
    records=[{"case_id":a["case_id"],"article_hash":digest(a),"fingerprint":"fixed",
              "rights":a["quotation"],"version":a["version"]} for a in articles]
    report={"complete":True,"article_count":len(records),"input_digest":digest(articles),
            "gpu":"A100","citation_version":"r13","evidence_profile":"schema_roles","fingerprint":"fixed"}
    (tmp_path/"run.json").write_text(json.dumps(report))
    source={"input_sha256":{"selection":file_sha(path)},
            "system":{"verifier":"r13","selector":"schema_roles"}}
    def save():
        (tmp_path/"scores.jsonl").write_text("".join(canonical(a)+"\n" for a in records))
    save()
    checked_run(path,tmp_path,source,"selection")
    records[0]["rights"]=True
    save()
    with pytest.raises(ValueError,match="rights"):
        checked_run(path,tmp_path,source,"selection")


def test_winners_come_from_the_first_eligible_priority_and_no_difference_keeps_manual():
    result={"official_priority_ids":[],"shadow_priority_ids":[],"official":{"calculated":False},
            "decision":"human_review_all"}
    assert expected_winners(result)==["HUMAN_ALL"]
    result.update(shadow_priority_ids=["P08","P08"],decision="shadow_candidate")
    assert expected_winners(result)==["P08"]
    result.update(official_priority_ids=["P02","P05"],decision="policy_candidate")
    with pytest.raises(ValueError,match="current_actions"):
        expected_winners(result)
    result["official"]["calculated"]=True
    assert expected_winners(result)==["P02","P05"]
    result["decision"]="shadow_candidate"
    with pytest.raises(ValueError,match="status"):
        expected_winners(result)
