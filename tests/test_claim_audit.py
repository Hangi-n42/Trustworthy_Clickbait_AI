import pytest

from clue import claim_audit as audit
from clue.core import digest

POS = {"entailment": 0.98, "neutral": 0.01, "contradiction": 0.01}
NEG = {"entailment": 0.01, "neutral": 0.01, "contradiction": 0.98}


def scores(v):
    return dict.fromkeys(("ko", "cross", "baseline"), v)


def test_per_part_locations_and_question_units_are_preserved():
    a = dict(
        case_id="test",
        version="1",
        title="은행은 배당을 지급했다…배당액은?",
        body="은행은 배당을 지급했다. 주당 20원을 지급했다. 총액은 200원이다.",
        local_inference=True,
        quotation=False,
    )
    links = dict(
        reason="context",
        links=[
            dict(part=1, support=[1], counter=[]),
            dict(part=2, support=[2, 3], counter=[]),
        ],
    )
    result = audit.claim_audit(a, links, lambda *_: scores(POS))
    assert result["article_hash"] == digest(a)
    assert not result["complete"]
    question = result["parts"][1]["edges"]
    assert [e["unit_markers"] for e in question] == [["주당"], ["총액"]]
    assert [a["body"][e["start"] : e["end"]] for e in question] == [
        "주당 20원을 지급했다.",
        "총액은 200원이다.",
    ]
    a["local_inference"] = False
    with pytest.raises(ValueError, match="local_rights_missing"):
        audit.claim_audit(a, links, lambda *_: pytest.fail())


def test_existence_witness_keeps_condition_and_tense():
    assert audit.positive_witness("수수료를 환급한 은행은 하나도 없었다.") == (
        "수수료를 환급한 은행이 있었다",
        "은행",
    )
    assert audit.positive_witness("아무도 그럴 계획이 없다.") == (None, None)
    assert audit.positive_witness("해당 기업은 지급하지 않았다.") == (
        "해당 기업은 지급했다",
        None,
    )


def test_reverse_test_requires_strong_positive_witness_and_matching_scope():
    claim = "교육비를 지원하는 기업은 없다."
    quote = "일부 기업들은 교육비를 지원한다."
    assert (
        audit.contrast_checker(lambda *_: scores(POS))(
            claim, quote, "counter", scores(NEG)
        )
        is None
    )
    assert audit.contrast_checker(lambda *_: scores(NEG))(
        claim, quote, "counter", scores(NEG)
    )
    for wrong in [
        "기업에 교육비를 지급한다.",
        "일부 기업들은 교육비를 지원할 예정이다.",
        "지난해 일부 기업들은 교육비를 지원했다.",
    ]:
        assert audit.contrast_checker(lambda *_: scores(POS))(
            claim, wrong, "counter", scores(NEG)
        )


def test_cross_role_and_invalid_sentence_fail_closed():
    a = dict(
        case_id="x",
        title="은행은 발표했다",
        body="은행은 발표했다.",
        version="1",
        quotation=False,
        local_inference=True,
    )
    for ids, other in [([1], [1]), ([2], []), ([True], [])]:
        with pytest.raises(ValueError):
            audit.claim_audit(
                a,
                dict(
                    reason="context", links=[dict(part=1, support=ids, counter=other)]
                ),
                lambda *_: pytest.fail(),
            )


def test_negative_matrix_never_erases_negated_or_hypothetical_reason():
    claim = "수수료를 환급하는 은행은 없다."

    def ambiguous_or_strong(q, witness):
        assert "은행이 있다" in witness
        full = scores(POS)
        return (
            dict(full, ko={"entailment": 0.01, "neutral": 0.98, "contradiction": 0.01})
            if "," in q
            else full
        )

    check = audit.contrast_checker(ambiguous_or_strong)
    for q in (
        "동의하지 않았다, 일부 은행들은 수수료를 환급하기 때문이다.",
        "동의했다, 일부 은행들은 수수료를 환급하기 때문이다.",
    ):
        assert check(claim, q, "counter", scores(NEG)) is None
    for q in (
        "동의하지 않았다, 일부 은행들은 수수료를 환급하지 않기 때문이다.",
        "그 말은 허위였다, 일부 은행들은 수수료를 환급하기 때문이다.",
        "동의하지 않았다, 일부 은행들은 수수료를 환급한다고 가정했다.",
    ):
        assert check(claim, q, "counter", scores(NEG))


def test_reader_cannot_receive_unapproved_reviewer_edges():
    from clue.citation import result_preview, VERSION

    a = dict(
        case_id="review",
        title="주가",
        body="주가.",
        version="1",
        local_inference=True,
        quotation=False,
    )
    with pytest.raises(ValueError, match="citation_record_mismatch"):
        result_preview(
            a,
            {
                "fingerprint": VERSION + ":docp1-v1:a",
                "reviewer_claim_audit": {"complete": True},
            },
        )


def test_audit_preserves_shared_quote_once_and_rejects_stale_versions():
    a = dict(
        case_id="r",
        version="1",
        title="거래소는 발표했다…다음은?",
        body="거래소는 발표했다.",
        local_inference=True,
        quotation=False,
    )
    links = [dict(part=i, support=[1], counter=[]) for i in (1, 2)]
    r = dict(
        article_hash=digest(a),
        generation={"links": links},
        candidate={"reason": "context"},
    )
    result = audit.reviewer_row(a, r, lambda *_: scores(POS))
    assert [s["id"] for s in result["source_sentences"]] == [1]
    assert [p["edges"][0]["sentence"] for p in result["parts"]] == [1, 1]
    assert not result["complete"]
    with pytest.raises(ValueError, match="article_version_mismatch"):
        audit.reviewer_row(dict(a, version="2"), r, lambda *_: pytest.fail())


def test_ablation_handles_missing_gold_and_rejects_bad_pairing():
    from tools.article_study.grade_claim_ablation import ARMS, summarize

    a = dict(
        case_id="x",
        title="a",
        body="b",
        version="1",
        quotation=False,
        local_inference=True,
    )
    inp = [dict(id="i", article=a)]
    comp = {arm: {"complete": arm == "linked_new"} for arm in ARMS}
    out = [
        dict(
            id="i", article_hash=digest(a), input_hash=digest(inp[0]), comparisons=comp
        )
    ]
    assert summarize(inp, out)["linked_new"]["wrong_new_pass"] is None
    assert summarize(inp, out, {"i": False})["linked_new"]["wrong_new_pass"] == 1
    with pytest.raises(ValueError, match="article_version_mismatch"):
        summarize(inp, [dict(out[0], article_hash="stale")])
    comp["flat_new"]["complete"] = "false"
    with pytest.raises(ValueError, match="invalid_completion_flag"):
        summarize(inp, out)


@pytest.mark.parametrize("field", ["fixed", "nominations"])
def test_ablation_binds_original_citations_and_roles(field):
    from tools.article_study.grade_claim_ablation import ARMS, summarize

    def trial(support, counter):
        roles = dict(support=support, counter=counter)
        evidence = roles if field == "fixed" else dict(links=[dict(part=1, **roles)])
        return {"id": "same", "article": {"version": "1"}, field: evidence}

    original = trial([1], [])
    out = dict(
        id="same",
        article_hash=digest(original["article"]),
        input_hash=digest(original),
        comparisons={a: {"complete": True} for a in ARMS},
    )
    assert summarize([original], [out])["flat_old"]["complete"] == 1
    for changed in (trial([2], []), trial([], [1])):
        with pytest.raises(ValueError, match="trial_input_mismatch"):
            summarize([changed], [out])
    with pytest.raises(ValueError, match="trial_input_mismatch"):
        summarize([original], [{k: v for k, v in out.items() if k != "input_hash"}])


def test_unscorable_edge_is_held_without_losing_other_article_sources():
    a = dict(
        case_id="source",
        version="1",
        title="은행이 발표했다…금액은?",
        body="긴 문장. 금액은 20원이다.",
        local_inference=True,
        quotation=False,
    )

    def constrained_score(quote, claim):
        assert "?" not in claim
        raise ValueError("citation_pair_too_long")

    r = audit.claim_audit(
        a,
        dict(
            reason="context",
            links=[
                dict(part=1, support=[1], counter=[]),
                dict(part=2, support=[2], counter=[]),
            ],
        ),
        constrained_score,
    )
    assert not r["complete"]
    assert [p["edges"][0]["reason"] for p in r["parts"]] == [
        "citation_pair_too_long",
        "answer_needs_review",
    ]


def test_infer_writes_separate_private_audit_with_unchanged_score_rows(
    tmp_path, monkeypatch
):
    import sys
    from types import SimpleNamespace
    from clue import models
    from clue.cli import main
    from clue.core import canonical, read_json

    a = dict(
        case_id="review",
        version="1",
        title="은행은 거래를 승인했다.",
        body="은행은 거래를 승인했다.",
        local_inference=True,
        quotation=False,
    )
    r = dict(
        article_hash=digest(a),
        candidate={"reason": "context"},
        generation={"links": [dict(part=1, support=[1], counter=[])]},
        preview=None,
        errors={},
        seconds={},
    )
    m = SimpleNamespace(
        article_judge=object(),
        files={},
        fingerprint="test",
        process=lambda article: r,
        citation_model=lambda *_: scores(POS),
    )
    for mod in ("torch", "transformers"):
        monkeypatch.setitem(sys.modules, mod, SimpleNamespace(__version__="test"))
    monkeypatch.setattr(models, "configured_models", lambda args: m)
    source = tmp_path / "input.jsonl"
    source.write_text(canonical(a) + "\n")
    for audit_flag, folder in [(False, "default"), (True, "private")]:
        dest = tmp_path / folder
        args = [
            "infer",
            "--input",
            str(source),
            "--out",
            str(dest),
            "--ax-dir",
            "ax",
            "--nli-dir",
            "nli",
        ]
        main(args + (["--audit-claim-links"] if audit_flag else []))
        assert (dest / "scores.jsonl").read_text() == canonical(r) + "\n"
        assert (dest / "claim_audit.jsonl").exists() == audit_flag
        assert read_json(dest / "run.json")["complete"]
        if audit_flag:
            assert (
                read_json(dest / "claim_audit.jsonl")["source_sentences"][0]["text"]
                == a["body"]
            )
