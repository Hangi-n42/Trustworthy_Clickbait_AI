import pytest

from clue.citation import V7_1_R11, V7_1_R12, fixed_record, result_preview
from clue.demo import fixture


def trial(title, lines, role="support", version=V7_1_R12, strongest="entailment"):
    a, _ = fixture("r12")
    a.update(title=title, body="\n".join(lines))
    c = dict(claim=title, support=[], counter=[], reason="context")
    c[role] = list(range(1, len(lines) + 1))
    dist = {label: .98 if label == strongest else .01
            for label in ("entailment", "neutral", "contradiction")}
    rec = fixed_record(a, c, lambda *_: dict.fromkeys(("ko", "cross", "baseline"), dist), version=version)
    return result_preview(a, dict(candidate=c, citation_record=rec, fingerprint=version+":docp1-v1:test"))


TITLE = "가상누리 올해 매출액 기록…얼마나?"
FIRST = "가상누리는 올해 매출액 80억원을 기록했다."


def test_corroborated_amount_includes_each_original_source():
    pair = [FIRST, "가상누리는 금년 8,000,000,000원의 매출을 기록했다."]
    q = trial(TITLE, pair)["coverage"][-1]
    assert q["support"] == [1, 2] and len(q["answers"]) == 1
    primary, = q["answers"]
    for evidence in (primary, *primary["corroboration"]):
        assert pair[evidence["sentence"] - 1][evidence["start"]:evidence["end"]] == evidence["value"]
    with pytest.raises(ValueError):
        trial(TITLE, pair, version=V7_1_R11)


@pytest.mark.parametrize("quote", [
    "가상누리는 올해 90억원의 매출액을 기록했다.",
    "가상누리는 올해 80억달러의 매출액을 기록했다.",
    "가상누리는 내년 매출 목표로 80억원을 제시했다.",
    "가상누리는 지난해 매출액 80억원을 기록했다.",
])
def test_amount_agreement_preserves_value_period_and_currency(quote):
    with pytest.raises(ValueError):
        trial(TITLE, [FIRST, quote])
