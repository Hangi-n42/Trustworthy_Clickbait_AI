from types import SimpleNamespace
from hashlib import sha256

import pytest

from clue.citation import parts_of
from clue.core import canonical, digest, read_json, rows
from clue.models import hash_file, linked_candidate
from tools.article_study.three_model_fixed_gate import FixedGate, first_run, interpretation, run

TITLE = "업체가 채권 발행을 결정했다"
ARTICLE = dict(title=TITLE, body=TITLE + ".\n총회 예산안도 공개했다.", case_id="test", version="v1",
               local_inference=True, quotation=False)
CANDIDATE = dict(claim=TITLE, reason="context", support=[1], counter=[])
REF = {"edges": [{"role":"support", "sufficient":[[1]]}]}


def vote(*_):
    return {k: {"entailment":0.98, "neutral":0.01, "contradiction":0.01} for k in ("cross","ko","baseline")}


def record(first, *, final=CANDIDATE, complete=True, saved=None):
    return dict(id="test", article_hash=digest(ARTICLE), source_version="v1", part_texts=parts_of(TITLE),
                trace={"raw": canonical(first), "format_complete": complete},
                proposal=first, first_candidate=saved, final_candidate=final)


def test_only_first_response_can_reach_verifier():
    gate = FixedGate(lambda *_: pytest.fail("repaired candidate was substituted"))
    empty = dict(reason="context", links=[dict(part=1, support=[], counter=[])])
    first = linked_candidate(ARTICLE, parts_of(TITLE), empty)
    rec = first_run(ARTICLE, record(empty, saved=first), REF, gate)
    assert rec["gate"]["stage"] == "05_candidate_contract" and rec["gate"]["reason"] == "no_evidence"
    assert rec["source_alignment"] == ["required_role_missing"]
    assert rec["first_candidate_sha256"] != rec["eventual_candidate_sha256"]
    incomplete = dict(reason="context", links=[dict(part=1, support=[1], counter=[])])
    raw = record(incomplete, complete=False, saved=CANDIDATE)
    raw["trace"].update(request_error="constrained_response_incomplete", ended_with_eos=False, generated_tokens=12)
    rec = first_run(ARTICLE, raw, REF, gate)
    assert rec["gate"]["status"] == "not_run" and rec["gate"]["reason"] == "first_grammar_incomplete"
    assert rec["first_generation"]["request_error"] == "constrained_response_incomplete"
    assert rec["first_generation"]["ended_with_eos"] is False
    assert rec["source_alignment"] == ["exact_documented_witness"]
    assert first_run(ARTICLE,None,REF,gate)["gate"]["reason"] == "model_row_missing"


def test_shape_failure_retains_interpretable_first_links_without_fabricating_a_bundle():
    repeated_last = {"reason":"context","links":[
        {"part":1,"support":[],"counter":[1]}, {"part":9,"support":[2],"counter":[]},
    ]}
    result = first_run(ARTICLE, record(repeated_last), REF, FixedGate(vote))
    assert result["gate"]["status"] == "not_run" and result["gate"]["reason"] == "claim_links_missing_part"
    assert result["source_alignment"] == ["documented_witness_wrong_role"]
    assert list(result["first_valid_links"]) == [1]
    with pytest.raises(ValueError,match="differs"):
        first_run(ARTICLE, record(repeated_last,saved=CANDIDATE), REF, FixedGate(vote))


def test_candidate_pass_reuses_matrix_and_is_not_publication():
    calls = []
    def score(premise, claim):
        calls.append((premise,claim))
        return vote()
    gate = FixedGate(score)
    first = gate.check(ARTICLE,CANDIDATE)
    assert first["status"] == "pass" and first["record"]["recovery"] is False
    assert first["preview"]["quotes"][0]["text"] == ARTICLE["body"].splitlines()[0]
    assert gate.check(ARTICLE,CANDIDATE)["cached"] and len(calls)==1
    assert not ARTICLE["quotation"]
    bad = gate.check(ARTICLE,dict(CANDIDATE,support=[1,2,3]))
    assert bad["stage"] == "05_candidate_contract" and bad["reason"] == "invalid_sentence_list"
    assert bad["semantic_requests"] == 0
    unknown = {"gate": bad,"source_alignment":["alternate_witness_unassessed"]}
    assert interpretation(unknown,REF,False) == "candidate_contract_no_semantic_verdict"
    remapped = {"gate": first, "source_alignment": ["required_role_missing"]}
    assert interpretation(remapped,REF,True) == "missing_first_role_but_gate_formed_preview_check_displayed_links"


def test_gate_report_separates_private_reference_and_missing_model_rows(tmp_path):
    articles, fixed, refs = (tmp_path/n for n in ("a.jsonl","f.jsonl","r.json"))
    articles.write_text(canonical(ARTICLE)+"\n")
    fixed.write_text(canonical(dict(id="ref/test/0",article=ARTICLE,candidate=CANDIDATE,
                                     reference_type="preinference_source_checked_analyst"))+"\n")
    refs.write_text(canonical({"test":REF}))
    from clue.models import hash_file
    (tmp_path/"data.sha256").write_text("".join(hash_file(f)+"  "+f.name+"\n" for f in (articles,fixed,refs)))
    arm = tmp_path/"dummy"
    arm.mkdir()
    (arm/"environment.json").write_text(canonical(dict(name="ax",input_sha256=hash_file(articles))))
    (arm/"raw.jsonl").touch()
    args=SimpleNamespace(articles=articles,fixed=fixed,references=refs,lock=None,
                         arms=["ax="+str(arm)],out=tmp_path/"gate")
    run(args,vote,{"test":True})
    agg=(args.out/"aggregate.json").read_text()
    assert ARTICLE["title"] not in agg and "model_row_missing" in agg
    details=list(rows(args.out/"private.jsonl"))
    assert details[0]["gate"]["status"] == "pass" and details[1]["gate"]["status"] == "not_run"
    assert details[1]["fixed_reference_passes"]==1
    with pytest.raises(FileExistsError):
        run(args,vote,{})
    refs.write_text(canonical({}))
    with pytest.raises(ValueError, match="preregistered inputs changed"):
        run(args,vote,{})


def test_new_model_profiles_bind_first_raw_and_reuse_only_verified_reference_results(tmp_path):
    articles, fixed, refs = (tmp_path/name for name in ("inputs.jsonl", "fixed.jsonl", "refs.json"))
    articles.write_text(canonical(ARTICLE)+"\n")
    fixed.write_text(canonical(dict(id="ref/test/0", article=ARTICLE, candidate=CANDIDATE,
                                    reference_type="preinference_source_checked_analyst"))+"\n")
    refs.write_text(canonical({"test": REF}))
    (tmp_path/"data.sha256").write_text("".join(hash_file(f)+"  "+f.name+"\n" for f in (articles,fixed,refs)))
    args = SimpleNamespace(articles=articles, fixed=fixed, references=refs, lock=None, arms=[], out=tmp_path/"initial")
    runtime = {k:k for k in ("scoring_implementation","fixed_check_sha256","device","torch","transformers",
                             "nli_snapshot_sha256","ko_snapshot_sha256","cross_snapshot_sha256")}
    run(args, vote, runtime)
    args.reuse_references, args.out = args.out, tmp_path/"new-run"
    proposal = {"reason":"context","links":[{"part":1,"support":[1],"counter":[]}]}
    first_rows = {}
    for name in ("ax", "qwen9", "gemma4"):
        folder = tmp_path / name
        folder.mkdir()
        raw = record(proposal, saved=CANDIDATE)
        raw["trace"]["raw"] += " " * len(first_rows)
        first_rows[name] = raw
        (folder/"environment.json").write_text(canonical(dict(name=name,input_sha256=hash_file(articles))))
        (folder/"raw.jsonl").write_text(canonical(raw)+"\n")
        args.arms.append(name+"="+str(folder))
    def no_inference(*_):
        pytest.fail("stored reference or identical model nomination was rescored")
    run(args, no_inference, runtime)
    meta = read_json(args.out/"aggregate.json")
    assert meta["reused_reference_rows"] == 1 and meta["reused_reference_details_sha256"] == hash_file(args.reuse_references/"private.jsonl")
    result = list(rows(args.out/"private.jsonl"))
    assert len(result) == 4 and all(item["gate"]["status"]=="pass" and item["gate"]["cached"] for item in result)
    for item in result[1:]:
        name = item["arm"]
        raw = first_rows[name]
        assert item["source_record_digest"] == digest(raw)
        assert item["first_raw_sha256"] == sha256(raw["trace"]["raw"].encode()).hexdigest()
        assert meta["inputs"][name+"_raw"] == hash_file(tmp_path/name/"raw.jsonl")
        assert meta["inputs"][name+"_environment"] == hash_file(tmp_path/name/"environment.json")
    with pytest.raises(ValueError,match="verifier implementation"):
        run(args, no_inference, dict(runtime, fixed_check_sha256="different"))
    args.arms = ["qwen9="+str(tmp_path/"gemma4")]
    with pytest.raises(ValueError,match="input fingerprint"):
        run(args, no_inference, runtime)
    args.arms = ["gemma4="+str(tmp_path/"gemma4"), "qwen="+str(tmp_path/"ax")]
    with pytest.raises(ValueError,match="mixed-profile"):
        run(args, no_inference, runtime)
    private = args.reuse_references/"private.jsonl"
    private.write_bytes(private.read_bytes()+b" ")
    with pytest.raises(ValueError,match="reference snapshot"):
        run(args, no_inference, runtime)
