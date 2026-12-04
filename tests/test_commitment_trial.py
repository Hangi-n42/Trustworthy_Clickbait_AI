from types import SimpleNamespace

import pytest

from clue.core import AX_REV, canonical, digest, read_json, rows, write_json
from clue.evidence_format import FORMAT_VERSION, XGRAMMAR_VERSION
from clue.models import LocalModels, extraction_prompts, hash_file
from tools.article_study.commitment_trial import (
    ARMS, BASELINE, REPAIR, STATE_CHECK, SYSTEM, FirstSelector, first_record, frozen_articles, hash_text,
    load_fixture, run_pairs,
)


def article(key, title):
    return dict(case_id=key, version="v1", title=title, body=title+".\n이전 입장은 공개하지 않았다.",
                local_inference=True, quotation=False)


ARTICLES = [article("A","시험 회사가 사업 개시를 검토한다"), article("B","시험 회사가 사업 개시를 확정했다")]
PROPOSAL = {"links":[{"part":1,"support":[1],"counter":[]}],"reason":"certainty"}


class Fixture(LocalModels):
    """Fixed CPU trace. Article grouping, prompt budget and candidate parsing are production code."""

    def __init__(self):
        self.torch = SimpleNamespace(cuda=SimpleNamespace(
            synchronize=lambda:None,reset_peak_memory_stats=lambda:None,max_memory_allocated=lambda:0,
            max_memory_reserved=lambda:0))
        self.calls = []
        self.after = None
        self.failure = None

    def generate_json(self, system, user, log, limit, **opts):
        self.calls.append((system,user,limit,opts))
        raw = canonical(PROPOSAL)
        log.update(system=system, user=user, raw=raw, prompt=system+"\n"+canonical(user), output_token_ids=[9,27],
                   format_complete=True,mask_backend="xgrammar-cpu-v1")
        if self.after:
            self.after()
        if self.failure:
            log["format_complete"] = False
            if isinstance(self.failure,ValueError):
                log["request_error"] = str(self.failure)
            raise self.failure
        return PROPOSAL


def inputs(tmp, articles):
    path = tmp/"inputs.jsonl"
    path.write_text("".join(canonical(a)+"\n" for a in articles))
    return path,hash_file(path)


def test_frozen_fingerprint_rights_and_no_fields_for_answers(tmp_path):
    path, checksum = inputs(tmp_path, ARTICLES)
    assert frozen_articles(path,checksum) == ARTICLES
    path.write_bytes(path.read_bytes()+b"\n")
    with pytest.raises(ValueError,match="SHA-256"):
        frozen_articles(path,checksum)
    for invalid,reason in (([dict(ARTICLES[0],local_inference=False)],"unauthorized"),
                           ([dict(ARTICLES[0],expected="support")],"unexpected_article_schema"),
                           ([ARTICLES[0],ARTICLES[0]],"duplicate")):
        with pytest.raises(ValueError,match=reason):
            frozen_articles(*inputs(tmp_path,invalid))


def test_one_rule_only_same_articles_and_both_orders_without_repair(tmp_path):
    p,checksum=inputs(tmp_path,ARTICLES)
    m=Fixture()
    assert extraction_prompts("schema_roles") == (BASELINE, REPAIR)
    assert SYSTEM["baseline"] == BASELINE
    assert SYSTEM["commitment"] == BASELINE+"\n"+STATE_CHECK
    env=dict(input_sha256=checksum)
    out=tmp_path/"paired"
    receipt=run_pairs(m,frozen_articles(p,checksum),env,out,0,2)
    assert (receipt["input_sha256"],receipt["completed_pairs"],receipt["next_start"]) == (checksum,2,2)
    assert [c[0] for c in m.calls] == [SYSTEM[a] for a in ("baseline","commitment","commitment","baseline")]
    for i,a in enumerate(ARTICLES):
        _,u,limit,opts=m.calls[2*i]
        assert (u,limit,opts)==m.calls[2*i+1][1:]
        assert u["제목"]==a["title"] and [s[0] for s in u["원문"]]==[1,2]
        assert limit==104 and opts==dict(evidence_count=2,grouped_parts=1)
    for name in ARMS:
        assert receipt["raw_sha256"][name] == hash_file(out/name/"raw.jsonl")
        assert receipt["environment_sha256"][name] == hash_file(out/name/"environment.json")
        assert read_json(out/name/"environment.json")["prompt_hash"]==digest([SYSTEM[name],REPAIR])
        records=list(rows(out/name/"raw.jsonl"))
        for index,(r,a) in enumerate(zip(records,ARTICLES,strict=True)):
            assert r["input_index"]==index and r["pair_order"][r["order_index"]]==name
            assert r["article_hash"]==digest(a) and r["source_version"]==a["version"]
            assert r["first_raw_sha256"]==hash_text(canonical(PROPOSAL)) and r["first_candidate"]==r["final_candidate"]
    with pytest.raises(FileExistsError):
        run_pairs(m,ARTICLES,env,out,0,1)


def test_file_yields_after_a_complete_pair_and_new_range_preserves_frozen_order(tmp_path):
    m=Fixture()
    signal=tmp_path/"yield"
    m.after=signal.touch
    env=dict(input_sha256="test")
    first=run_pairs(m,ARTICLES,env,tmp_path/"first",0,2,signal)
    assert not first["completed_range"] and first["completed_pairs"]==1 and len(m.calls)==2
    second=run_pairs(Fixture(),ARTICLES,env,tmp_path/"next",first["next_start"],2)
    assert second["completed_range"] and list(rows(tmp_path/"next/commitment/raw.jsonl"))[0]["order_index"]==0


def test_truncated_first_and_cuda_failure_are_not_counted_as_completed_decisions(tmp_path):
    m=Fixture()
    m.failure=ValueError("constrained_response_incomplete")
    r=first_record(m,ARTICLES[0],"baseline")
    assert r["first_error"]==str(m.failure) and r["first_candidate"] is not None and r["final_candidate"] is None
    assert len(m.calls)==1
    m.failure=RuntimeError("fixture GPU failure")
    with pytest.raises(RuntimeError,match="saved first response"):
        run_pairs(m,ARTICLES,dict(input_sha256="test"),tmp_path/"aborted",0,2)
    assert list(rows(tmp_path/"aborted/baseline/raw.jsonl"))[0]["runtime_error"]=="fixture GPU failure"
    assert not (tmp_path/"aborted/receipt.json").exists()


def test_token_capture_retains_exact_ids_and_does_not_change_generation(monkeypatch):
    class TokenRow(list):
        def tolist(self):
            return list(self)
    class Batch(list):
        def __getitem__(self,key):
            if isinstance(key,tuple):
                return TokenRow(super().__getitem__(key[0])[key[1]])
            return super().__getitem__(key)
    ids=Batch([TokenRow([4,7])])
    original=lambda **_:Batch([TokenRow([4,7,9,27])])
    selector=object.__new__(FirstSelector)
    selector.ax=SimpleNamespace(generate=original)
    selector.tokenizer=SimpleNamespace(decode=lambda output,**kw:f"output{output}")
    def production(self,system,user,log,limit,**_):
        log["prompt"]="rendered"
        return self.ax.generate(input_ids=ids)
    monkeypatch.setattr(LocalModels,"generate_json",production)
    log={}
    result=selector.generate_json(BASELINE,{"제목":"시험"},log,104,evidence_count=2,grouped_parts=1)
    assert result==original() and selector.ax.generate is original
    assert log["input_token_ids"]==[4,7] and log["output_token_ids"]==[9,27] and log["untrimmed_decode"]=="output[9, 27]"


def test_archived_ax_raw_bound_to_same_input_and_redetected_if_mismatched(tmp_path):
    old=tmp_path/"archived"
    old.mkdir()
    row=first_record(Fixture(),ARTICLES[0],"baseline")
    rawp=old/"raw.jsonl"
    rawp.write_text(canonical(row)+"\n")
    write_json(old/"environment.json",dict(name="ax",revision=AX_REV,tokenizer_revision=AX_REV,
        input_sha256="previous-input",engine={"activation":"float16"},prompt_hash=digest([BASELINE,REPAIR]),
        schema=dict(version=FORMAT_VERSION,xgrammar=XGRAMMAR_VERSION)))
    def load(arts=ARTICLES):
        return load_fixture(old,hash_file(rawp),hash_file(old/"environment.json"),arts)
    prior,meta=load()
    assert meta["prior_input_sha256"]=="previous-input"
    run_pairs(Fixture(),ARTICLES,dict(input_sha256="new-input"),tmp_path/"live",0,2,prior=prior)
    first,new=list(rows(tmp_path/"live/baseline/raw.jsonl"))
    assert all(first["fixture"]["matched"].values()) and first["fixture"]["proposal_equal"] and new["fixture"] is None
    with pytest.raises(ValueError,match="hash mismatch"):
        load_fixture(old,"unrelated hash",hash_file(old/"environment.json"),ARTICLES)
    with pytest.raises(ValueError,match="version mismatch"):
        load([dict(ARTICLES[0],version="other")])
    rawp.write_text(canonical(dict(row,proposal={"links":[]}))+"\n")
    with pytest.raises(ValueError,match="differs from raw"):
        load()
