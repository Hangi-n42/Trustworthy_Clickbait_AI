import json

import pytest

from clue.citation import V7_1_R13, parts_of
from clue.core import canonical, digest
from clue.models import hash_file
from tools.article_study.attribute_three_model_diagnosis import attribute, classify, displayed_states
from tools.article_study.grade_three_model_diagnosis import FAIL, MODEL_PROFILES, PASS, UNKNOWN as UNSCORED, assess_links, write_grades


SUPPORT = {"role":"support","sufficient":[[1]]}
UNKNOWN = {"role":"insufficient","sufficient":[]}
ROW = {"support":[1],"counter":[]}
EMPTY = {"support":[],"counter":[]}


def selection(state, link):
    return {"reconciled":state, "parts":[{"reconciled":state}], "links":[link]}


def test_wrong_technical_preview_requires_an_incorrect_displayed_edge_on_the_same_claim():
    gate = {"gate":{"status":"pass","stage":"05_complete"}}
    wrong = selection(FAIL, ROW)
    assert classify(gate,wrong,[UNKNOWN],[(FAIL,ROW)],False) == "04_05_same_wrong_displayed_role"
    assert classify(gate,wrong,[UNKNOWN],[(FAIL,{"support":[2],"counter":[]})],False) == "unresolved"
    assert classify(gate,wrong,[UNKNOWN],[(PASS,EMPTY)],True) == "unresolved"
    assert classify(gate,selection(PASS,EMPTY),[UNKNOWN],[(FAIL,ROW)],False) == "05_wrong_display_after_correct_first"


def test_technical_holds_and_incomplete_titles_do_not_become_overholds():
    first = selection(PASS, ROW)
    hold = {"status":"held","stage":"05_claim_coverage","reason":"unsupported_title_part",
            "inspection":{"reason":"unsupported_title_part"}}
    assert classify({"gate":hold},first,[SUPPORT],[],False) == "05_holds_sufficient_first"
    for stage, reason, category in (("05_candidate_contract","invalid_sentence_list","05_candidate_contract"),
                                    ("05_claim_coverage","citation_matrix_shape","05_technical_error")):
        g = dict(hold, stage=stage,reason=reason,inspection=None)
        assert classify({"gate":g},first,[SUPPORT],[],True) == category
    mixture = {"reconciled":PASS, "links":[ROW,EMPTY]}
    assert classify({"gate":hold},mixture,[SUPPORT,UNKNOWN],[],True) == "correct_empty_hold"
    no_evidence = dict(hold,stage="05_candidate_contract",reason="no_evidence",inspection=None)
    assert classify({"gate":no_evidence},selection(FAIL,EMPTY),[SUPPORT],[],True) == "04_error_alternative_05_pass"
    assert classify({"gate":no_evidence},selection(FAIL,EMPTY),[SUPPORT],[],False) == "unresolved"


def test_rechecked_unlisted_witness_only_applies_to_its_version_and_displayed_ids():
    article = {"title":"회사채 발행","version":"v1"}
    other = {"support":[2],"counter":[]}
    preview = {"claim":article["title"],"coverage":[dict(claim=article["title"],**other)],"quotes":[{"id":2}]}
    review = {digest([digest(article),1,other]):PASS}
    assert displayed_states(preview,article,[SUPPORT],review) == [(PASS,other)]
    assert displayed_states(preview,dict(article,version="v2"),[SUPPORT],review)[0][0] == "unscored"
    with pytest.raises(ValueError,match="missing from the preview"):
        displayed_states(dict(preview,quotes=[]),article,[SUPPORT],review)


@pytest.mark.parametrize(("arm","profile"), [
    ("ax",None), ("qwen","ax-qwen27-exaone33"), ("exaone","ax-qwen27-exaone33"),
    ("qwen9","ax-qwen9-gemma4"), ("gemma4","ax-qwen9-gemma4")])
def test_join_verifies_versions_first_nominations_and_signed_inputs_and_counts_source_groups(tmp_path, arm, profile):
    gate_dir = tmp_path/"gate"
    gate_dir.mkdir()
    def write(name, obj, *, lines=False):
        (tmp_path/name).write_text("".join(canonical(r)+"\n" for r in obj) if lines else canonical(obj))
    ids = ["original","variant","special"]
    arts = [dict(case_id=k,version=k,title="기업이 채권을 발행했다",body="기업이 채권을 발행했다." + ("\n다른 사례." if k=="special" else ""),
                 quotation=False,local_inference=True) for k in ids]
    sources = {k:dict(source_version=k,original_group=k,cohort="special" if k=="special" else "primary")
               for k in ("original","special")}
    fixed, gates, grades = [], [], {}
    for k,a in zip(ids,arts):
        ref = dict(claim=a["title"],reason="context",**ROW)
        passed = dict(status="pass",stage="05_complete",reason=None,binding=digest([V7_1_R13,a,ref,False]),
                      preview=dict(claim=a["title"],coverage=[dict(parts_of(a["title"])[0],**ROW)],quotes=[{"id":1}]))
        fixed.append(dict(id="ref/"+k,article=a,candidate=ref,reference_type="preinference_source_checked_analyst"))
        gates.append(dict(id="ref/"+k,arm=fixed[-1]["reference_type"],article_hash=digest(a),candidate=ref,gate=passed))
        cand = dict(ref, **EMPTY)
        held = dict(status="held",stage="05_candidate_contract",reason="no_evidence",inspection=None,
                    binding=digest([V7_1_R13,a,cand,False]))
        gates.append(dict(id=k,arm=arm,article_hash=digest(a),source_version=a["version"],candidate=cand,gate=held,
                          first_candidate_sha256=digest(cand),first_valid_links={"1":dict(part=1,**EMPTY)}))
        grades[k] = dict(group="special" if k=="special" else "original",first=selection(FAIL,EMPTY))
        grades[k]["first"]["parts"][0].update(part=1,review_key=digest([digest(a),1,EMPTY]))
    write("inputs.jsonl",arts,lines=True); write("groups.json",sources)
    write("references.json",{k:{"edges":[SUPPORT]} for k in ids}); write("fixed_inputs.jsonl",fixed,lines=True)
    h={name:hash_file(tmp_path/name) for name in ("inputs.jsonl","groups.json","references.json","fixed_inputs.jsonl")}
    (tmp_path/"data.sha256").write_text("".join(v+"  "+k+"\n" for k,v in h.items()))
    models = MODEL_PROFILES[profile] if profile else (arm,)
    summary = {"key_sha256":hash_file(tmp_path/"data.sha256"),"runs":{m:{} for m in models}}
    summary["runs"][arm] = {"raw_sha256":"r","environment_sha256":"e"}
    details = {"by_model":{m:(grades if m==arm else {}) for m in models}}
    if profile:
        summary.update(profile=profile, models=list(models))
        details.update(profile=profile, models=list(models))
    original = arts[0]
    proposal = {"reason":"context", "links":[dict(part=1, **EMPTY)]}
    raw = dict(article_hash=digest(original), sentence_count=1, part_texts=parts_of(original["title"]),
               first_candidate=dict(claim=original["title"], reason="context", **EMPTY), proposal=proposal,
               trace={"raw":canonical(proposal), "format_complete":True})
    def reread(outcome, why):
        key = digest([digest(original), 1, EMPTY])
        reviews = {key:dict(review_key=key, outcome=outcome, why=why, source_sentences=[1])}
        return assess_links(original, raw, "first", {"edges":[SUPPORT]}, reviews, set())
    grades["original"]["first"] = reread(FAIL,"필요한 근거 누락")
    write_grades(tmp_path/"grade.json",tmp_path/"details.json",summary,details)
    write("gate/private.jsonl",gates,lines=True)
    gate_summary = dict(version=V7_1_R13,recovery=False,reselection=False,
                        inputs={**h,arm+"_raw":"r",arm+"_environment":"e"},private_details_sha256=hash_file(gate_dir/"private.jsonl"))
    write("gate/aggregate.json",gate_summary)
    def run(summary_name="grade.json", detail_name="details.json"):
        return attribute(tmp_path,gate_dir,tmp_path/summary_name,tmp_path/detail_name)
    aggregate, private=run()
    assert len(private)==3
    assert aggregate["models"][arm]["primary"]["categories"]["04_error_alternative_05_pass"]==dict(inputs=2,source_groups=1)
    assert aggregate["models"][arm]["special"]["inputs"]==1
    wrong_inputs = {**gate_summary["inputs"], arm+"_raw":"different model outputs"}
    write("gate/aggregate.json",dict(gate_summary, inputs=wrong_inputs))
    with pytest.raises(ValueError,match="model run hashes"):
        run()
    write("gate/aggregate.json",dict(gate_summary, inputs={**wrong_inputs,"unknown_raw":"r","unknown_environment":"e"}))
    with pytest.raises(ValueError,match="model profile mismatch"):
        run()
    write("gate/aggregate.json",gate_summary)
    # Same articles, model output and gate. Only the later source reread changes.
    grades["original"]["first"] = reread(UNSCORED,"근거가 충분한지 재확인 필요")
    write_grades(tmp_path/"second-summary.json",tmp_path/"second-detail.json",summary,details)
    changed, _ = run("second-summary.json","second-detail.json")
    assert changed["models"][arm]["primary"]["categories"]["unresolved"]["inputs"] == 1
    for summary_name, detail_name in (("grade.json","details.json"),("second-summary.json","second-detail.json")):
        assert json.loads((tmp_path/summary_name).read_text())["private_details_sha256"] == hash_file(tmp_path/detail_name)
    for summary_name, detail_name in (("grade.json","second-detail.json"),("second-summary.json","details.json")):
        with pytest.raises(ValueError,match="grading summary/detail digest mismatch"):
            run(summary_name,detail_name)
    write("missing-digest.json",summary)
    with pytest.raises(ValueError,match="grading summary/detail digest mismatch"):
        run("missing-digest.json","details.json")
    (tmp_path/"reformatted.json").write_bytes((tmp_path/"details.json").read_bytes()+b" ")
    with pytest.raises(ValueError,match="grading summary/detail digest mismatch"):
        run("grade.json","reformatted.json")
    gates[-1]["source_version"]="different"
    write("gate/private.jsonl",gates,lines=True)
    with pytest.raises(ValueError,match="incompatible"):
        run()
    meta=json.loads((gate_dir/"aggregate.json").read_text())
    write("gate/aggregate.json",dict(meta,private_details_sha256=hash_file(gate_dir/"private.jsonl")))
    with pytest.raises(ValueError,match="version mismatch"):
        run()
