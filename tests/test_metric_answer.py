"""A reader-facing amount must answer the title's metric in the cited sentence."""
import pytest

from clue.citation import V7_1_R11, fixed_record, result_preview
from clue.demo import fixture
from clue.metric_answer import reported_answer

CLAIM = "가상누리 올해 역대 최대 매출액 달성"
QUOTE = "가상누리(대표 홍길동)는 올해 사상 최대 매출액 3,200억원을 달성하고 8억원의 영업이익을 기록했다."


def test_answer_is_the_span_in_the_original_quote():
    answer = reported_answer(CLAIM, QUOTE)
    assert answer["value"] == QUOTE[answer["start"]:answer["end"]] == "3,200억원"
    assert answer["metric"] == "매출액"
    assert reported_answer("가상누리는 금년 매출 3200억원을 기록했다", QUOTE)
    assert reported_answer("가상누리 영업이익 기록", QUOTE)["value"] == "8억원"


@pytest.mark.parametrize("claim,quote", [
    (CLAIM.replace("가상누리", "가상다온"), QUOTE),
    (CLAIM.replace("올해", "지난해"), QUOTE),
    (CLAIM.replace("매출액", "영업이익"), QUOTE),
    (CLAIM.replace("달성", "8억원 달성"), QUOTE),
    (CLAIM, QUOTE.replace("대표 홍길동", "자회사")),
    (CLAIM, QUOTE.replace("올해", "내년")),
    (CLAIM, QUOTE.replace("기록했다", "기록할 계획이다")),
    (CLAIM, QUOTE.replace("기록했다", "기록하지 않았다")),
    (CLAIM, QUOTE.replace("영업이익", "매출액")),
    (CLAIM, QUOTE.replace("대표 홍길동)", "대표 홍길동）")),
    (CLAIM, QUOTE.replace("기록했다", "기록했다고")),
    (CLAIM.replace("역대 최대", "국내 최대"), QUOTE),
])
def test_wrong_or_unresolved_relation_is_held(claim, quote):
    assert reported_answer(claim, quote) is None


def simulate(title, source):
    article, _ = fixture("metric")
    article.update(title=title, body=source)
    candidate = dict(claim=title, support=[1], counter=[], reason="context")
    # Even an overconfident verifier may not supply a missing amount relation.
    positive = dict(entailment=.98, neutral=.01, contradiction=.01)
    record = fixed_record(article, candidate, lambda *_: dict.fromkeys(
        ("ko", "cross", "baseline"), positive), version=V7_1_R11)
    return result_preview(article, dict(fingerprint=V7_1_R11 + ":docp1-v1:test",
                          citation_record=record, candidate=candidate))


def test_question_replays_with_verbatim_quote_and_answer():
    result = simulate(CLAIM + "…얼마나?", QUOTE)
    q = result["coverage"][1]["answers"][0]
    assert q["sentence"] == 1
    assert result["quotes"][0]["text"] == QUOTE
    assert QUOTE[q["start"]:q["end"]] == q["value"] == "3,200억원"


@pytest.mark.parametrize("title", ["얼마나?", CLAIM.replace("달성", "8억원 달성") + "…얼마나?"])
def test_unbound_question_stays_held_even_when_models_favor_support(title):
    with pytest.raises(ValueError, match="unsupported_title_part"):
        simulate(title, QUOTE)
