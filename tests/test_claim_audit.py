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
