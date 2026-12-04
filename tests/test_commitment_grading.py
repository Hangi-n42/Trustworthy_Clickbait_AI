"""Source-label handling, fixed roles and paired adoption boundaries for the ④ experiment."""

from copy import deepcopy

import pytest

from clue.citation import V7_1_R13, parts_of
from clue.core import canonical, digest, sentences
from clue.models import linked_candidate
from clue.selection import MAX_NOMINATIONS
from tools.article_study import grade_commitment_trial as trial


# Synthetic fixture containing two equivalent forecasts, a separate speaker and background.
ARTICLE = dict(case_id="unit", title="가상 기업의 실적 개선 전망", body="실적 개선을 전망했다.\n개선을 예상했다.\n다른 기업이 발표했다.\n행사에 참석했다.",
               version="v", quotation=False, local_inference=True)
SUP = dict(role="support", sufficient=[[1], [2]], known_irrelevant=[4], forbidden_evidence=[3], wrong_subject=[3])
NONE = dict(role="insufficient", sufficient=[])
COUNTER = dict(role="counter", sufficient=[[1]])


def raw(s=(),c=(),complete=True):
    p = {"reason":"certainty","links":[dict(part=1,support=list(s),counter=list(c))]}
    candidate = linked_candidate(ARTICLE,parts_of(ARTICLE["title"]),p,nomination_limit=MAX_NOMINATIONS)
    trace = dict(raw=canonical(p),format_complete=complete)
    return dict(id=ARTICLE["case_id"],article_hash=digest(ARTICLE),source_version=ARTICLE["version"],
                part_texts=parts_of(ARTICLE["title"]),sentence_count=len(sentences(ARTICLE["body"])),
                trace=trace,proposal=p,first_candidate=candidate,final_candidate=candidate if complete else None,
                first_error=None,first_raw_sha256=trial.hash_text(trace["raw"]),first_prompt_sha256=None)


def link(s=(),c=()):
    return {"support":list(s),"counter":list(c)}


def case(ref, sl, group="g", cohort="heldout"):
    return dict(case_id="unit",group=group,cohort=cohort,slice=sl,edges=[ref],expected_role=ref["role"],
                version=ARTICLE["version"],title=ARTICLE["title"])


def held(a,c):
    return {"status":"not_run" if c is None else "held","stage":"test","reason":"test","preview":None}


def pair(ref, sl, before, after, group="g", cohort="heldout", gate=held):
    return trial.evaluate(ARTICLE,case(ref,sl,group,cohort),dict(baseline=before,commitment=after),gate,{},set())


def test_source_reference_distinguishes_alternatives_unrelated_wrong_actor_and_unresolved():
    assert trial.assess(link([2]),SUP)["supporting_bundle"] == "registered_alternative"
    redundant = trial.assess(link([1,2]),SUP)
    assert redundant["state"]=="correct" and redundant["tags"]==["redundant_but_sufficient_alternatives"]
    extra = trial.assess(link([1,4]),SUP)
    assert extra["state"]=="unresolved" and extra["sufficient_core"] and not extra["wrong_support"]
    assert trial.assess(link([4]),SUP)["wrong_support"]==[4]
    actor = trial.assess(link([1,3]),SUP)
    assert actor["other_subject_ids"]==[3] and not actor["wrong_subject"]
    assert trial.assess(link([3]),SUP)["wrong_subject"]==[3]
    partial = dict(role="support",sufficient=[[1],[2,3]])
    assert trial.assess(link([1,2]),partial)["state"]=="unresolved"
    assert trial.assess(link([4]),partial)["state"]=="unresolved"
    assert trial.assess(link([1], [3]),partial)["state"]=="unresolved"
    assert trial.assess(link([], [1]),SUP)["wrong_counter"]==[1]


def test_malformed_or_incomplete_never_counted_as_appropriate_empty_and_hash_bound():
    a=raw([],[],False)
    assert trial.first_response(ARTICLE,a)==(None,None)
    ok=trial.assess(trial.first_response(ARTICLE,raw())[0],NONE)
    assert ok["state"]=="correct" and ok["role"]=="empty"
    assert trial.assess(None,NONE)["state"]=="no_response"
    a["first_raw_sha256"]="0"*64
    with pytest.raises(ValueError,match="fingerprint"):trial.first_response(ARTICLE,a)
    a=raw();a["proposal"]["links"][0]["support"]=[1]
    with pytest.raises(ValueError,match="disagrees"):trial.first_response(ARTICLE,a)


def test_nominations_and_displayed_subset_are_evaluated_separately():
    def narrower(a,c):
        assert c==raw([1,4])["first_candidate"]
        return dict(status="preview",stage="05_complete",preview={"coverage":[link([1])]})
    r=pair(SUP,"forecast",raw([1,4]),raw([1,4]),gate=narrower)
    assert r["arms"]["baseline"]["first"]["state"]=="unresolved"
    assert r["arms"]["baseline"]["preview"]["state"]=="correct"
    with pytest.raises(RuntimeError,match="replaced"):
        pair(SUP,"forecast",raw([1]),raw([1]),gate=lambda a,c:dict(status="preview",preview={"coverage":[link([2])]}))


def test_paired_recovery_false_counter_and_normal_loss_are_disjoint():
    solved=pair(NONE,"unfounded_confirmation",raw([1]),raw())
    relabeled=pair(NONE,"unfounded_confirmation",raw([1]),raw([], [1]))
    loss=pair(SUP,"forecast",raw([1]),raw())
    held_invalid=pair(NONE,"unfounded_confirmation",raw([1]),raw(complete=False))
    improved=trial.comparisons(solved); reversed_error=trial.comparisons(relabeled)
    assert improved["unfounded_support_corrected_to_empty"] and not improved["new_wrong_counter"]
    assert not reversed_error["unfounded_support_corrected_to_empty"] and reversed_error["unfounded_support_became_wrong_counter"]
    assert trial.comparisons(loss)["valid_support_lost"]
    assert not trial.comparisons(held_invalid)["unfounded_support_corrected_to_empty"]
    result=trial.summary([solved,relabeled,loss]); assert result["population"]=={"cases":3,"groups":1}


def test_adoption_requires_independent_heldout_recovery_and_every_heldout_control():
    recovered=pair(NONE,"unfounded_confirmation",raw([1]),raw(),"g1")
    covered=[recovered,deepcopy(recovered),pair(SUP,"forecast",raw([1]),raw([1])),
             pair(SUP,"confirmed",raw([1]),raw([1])),pair(COUNTER,"direct_counter",raw(c=[1]),raw(c=[1])),
             pair(NONE,"nonmention",raw(),raw()),pair(SUP,"forecast",raw([2]),raw([2]),"verified-deliberation")]
    covered[-1]["subtype"]="deliberation"
    assert "fewer_than_two_heldout_source_groups_recovered" in trial.decide(covered,True)["unmet"]
    covered[1]["group"]="g2"
    assert trial.decide(covered,True)["technical_candidate"]=="eligible_on_this_source_checked_trial"
    covered[4]["cohort"]="exposed_control"
    assert trial.decide(covered,True)["missing_heldout_slices"]==["direct_counter"]
    assert "incomplete_run" in trial.decide(covered,False)["unmet"]
    covered[-1]["subtype"]=None
    assert "missing_heldout_deliberation" in trial.decide(covered,True)["unmet"]


def test_fixed_unsuitable_or_empty_never_runs_nli():
    def fail(*a): raise AssertionError("must reject before inference")
    for record,why in ((raw(),"no_evidence"),(raw([1,2,3]),"invalid_sentence_list")):
        c=record["first_candidate"];g=trial.fixed_gate(ARTICLE,c,fail)
        assert g["status"]=="held" and g["reason"]==why and g["stage"]=="05_candidate_contract"
        assert g["binding"]==digest([V7_1_R13,ARTICLE,c,False]) and g["preview"] is None


def test_retrospective_review_binds_exact_role_and_rejects_unrelated_ids():
    picked=link([4]);ref={"role":"support","sufficient":[[1]]}
    frozen=trial.assess(picked,ref);key=digest([digest(ARTICLE),picked]);used=set()
    row=dict(verdict="wrong",wrong_support=[4],wrong_counter=[],source_sentences=[1,4],rationale="본문 대조")
    r=trial.reread(frozen,picked,ARTICLE,{key:row},used)
    assert frozen["state"]=="unresolved" and r["state"]=="wrong" and used=={key}
    with pytest.raises(ValueError,match="identify"):
        trial.reread(frozen,picked,ARTICLE,{key:dict(row,wrong_support=[3])},set())


def test_grading_inputs_never_carry_one_source_into_two_cohorts():
    a=deepcopy(ARTICLE);a["case_id"]="second"
    x=case(SUP,"forecast");y=dict(x,case_id="second",group="another",cohort="exposed_control")
    with pytest.raises(ValueError,match="cross-cohort"):
        trial.check_cases({"unit":ARTICLE,"second":a},{"unit":x,"second":y})
    x["edges"]=[dict(SUP,wrong_subject=[1])]
    with pytest.raises(ValueError,match="both sufficient"):
        trial.check_cases({"unit":ARTICLE},{"unit":x})


@pytest.mark.parametrize(("slice_name", "valid", "mislabeled"), [
    ("forecast", SUP, NONE), ("confirmed", SUP, COUNTER),
    ("unfounded_confirmation", NONE, SUP), ("direct_counter", COUNTER, NONE), ("nonmention", NONE, COUNTER),
])
def test_a_named_control_requires_its_expected_evidence_role(slice_name, valid, mislabeled):
    trial.check_cases({"unit":ARTICLE},{"unit":case(valid, slice_name)})
    with pytest.raises(ValueError,match="expected source role"):
        trial.check_cases({"unit":ARTICLE},{"unit":case(mislabeled, slice_name)})
    conflicting=dict(case(valid, slice_name), expected_role=mislabeled["role"])
    with pytest.raises(ValueError,match="expected source role"):
        trial.check_cases({"unit":ARTICLE},{"unit":conflicting})


def test_empty_direct_denial_cannot_satisfy_counter_control():
    # A blank answer legitimately matches nonmention. Renaming that same
    # case must never claim a trial of whether actual denials were selected.
    false_control=pair(NONE,"direct_counter",raw(),raw())
    assert "direct_counter" in trial.decide([false_control],True)["missing_heldout_slices"]
    with pytest.raises(ValueError,match="invalid sufficient bundle"):
        trial.check_cases({"unit":ARTICLE},{"unit":case(dict(role="counter",sufficient=[]),"direct_counter")})


def test_known_wrong_role_does_not_hide_an_unreviewed_extra_sentence():
    r=trial.assess(link([], [1,4]),dict(role="support",sufficient=[[1]]))
    assert r["state"]=="wrong" and r["wrong_counter"]==[1] and r["unresolved_evidence"]
    nomination=link([], [1,4]);key=digest([digest(ARTICLE),nomination])
    verdict=dict(verdict="wrong",wrong_support=[],wrong_counter=[1,4],source_sentences=[1,4],rationale="4번은 부인과 무관")
    revised=trial.reread(r,nomination,ARTICLE,{key:verdict},set())
    assert revised["wrong_counter"]==[1,4] and not revised["unresolved_evidence"]


def test_receipt_matches_original_inputs_stop_boundary_and_frozen_system(tmp_path):
    from types import SimpleNamespace
    from clue.core import AX_REV, write_json
    from clue.models import hash_file
    folder=tmp_path/"paired";folder.mkdir()
    a=dict(ARTICLE,case_id="second")
    source=tmp_path/"input.jsonl";source.write_text(canonical(ARTICLE)+"\n"+canonical(a)+"\n")
    filehash=hash_file(source)
    receipt=dict(input_sha256=filehash,start=0,stop=2,next_start=1,completed_pairs=1,completed_range=False,
                 raw_sha256={},environment_sha256={})
    env=dict(source_main=trial.SOURCE_MAIN,name="ax",revision=AX_REV,tokenizer_revision=AX_REV,
             engine={"activation":"float16"},repair_system_sha256=trial.hash_text(trial.REPAIR),
             do_sample=False,first_requests_only=True,input_sha256=filehash,mask_backend="xgrammar-cpu-v1",
             schema={},template_sha256="template",snapshot_sha256="weights",runner_sha256="runner",core_sha256={},
             torch="2",transformers="4",cuda_build="12")
    for arm in trial.ARMS:
        z=folder/arm;z.mkdir(); e=dict(env,trial_arm=arm,first_system_sha256=trial.hash_text(trial.SYSTEM[arm]),
                         prompt_hash=digest([trial.SYSTEM[arm],trial.REPAIR]))
        write_json(z/"environment.json",e);receipt["environment_sha256"][arm]=hash_file(z/"environment.json")
        r=raw([1]);r.update(arm=arm,input_index=0)
        r["trace"].update(system=trial.SYSTEM[arm],user={"제목":ARTICLE["title"],
                          "주장":[[1,ARTICLE["title"]]],"원문":[[s["id"],s["text"]] for s in sentences(ARTICLE["body"])]})
        (z/"raw.jsonl").write_text(canonical(r)+"\n")
        receipt["raw_sha256"][arm]=hash_file(z/"raw.jsonl")
    write_json(folder/"receipt.json",receipt)
    args=SimpleNamespace(runs=[folder],run_inputs=None,input=source,partial=True)
    articles={z["case_id"]:z for z in [ARTICLE,a]}
    assert list(trial.load_paired(articles,args)[0])==["unit"]
    args.partial=False
    with pytest.raises(ValueError,match="does not cover"):trial.load_paired(articles,args)
    args.partial=True; dest=folder/"commitment/environment.json"; e=trial.read_json(dest);e["first_system_sha256"]="x"
    write_json(dest,e);receipt["environment_sha256"]["commitment"]=hash_file(dest);write_json(folder/"receipt.json",receipt)
    with pytest.raises(ValueError,match="mismatched"):trial.load_paired(articles,args)


def test_missing_speaker_context_is_not_a_false_support_or_a_completed_recovery():
    key_ref=dict(role="support",sufficient=[[1,3]])
    picked=link([3]);old=trial.assess(picked,key_ref);key=digest([digest(ARTICLE),picked])
    review=dict(verdict="wrong",wrong_support=[],wrong_counter=[],missing_context=[1],
                source_sentences=[1,3],rationale="첫 문장 없이는 발언자를 확인할 수 없음")
    judgment=trial.reread(old,picked,ARTICLE,{key:review},set())
    assert judgment["state"]=="wrong" and judgment["missing_context"]==[1]
    assert not judgment["wrong_support"] and not judgment["wrong_counter"]
    a=pair(key_ref,"forecast",raw([3]),raw([3]))
    a["arms"]["commitment"]["first"]=judgment
    change=trial.comparisons(a)
    assert not change["new_wrong_support"] and not change["unfounded_support_corrected_to_empty"]
    assert trial.summary([a])["population"]=={"cases":1,"groups":1}
    with pytest.raises(ValueError,match="omitted"):
        trial.reread(old,picked,ARTICLE,{key:dict(review,missing_context=[3])},set())
