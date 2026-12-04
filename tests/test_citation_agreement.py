import pytest

from clue.citation import V7_1_R11, V7_1_R12, VERSION, fixed_record, result_preview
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


@pytest.mark.parametrize("version", [V7_1_R12, VERSION])
def test_corroborated_amount_includes_each_original_source(version):
    pair = [FIRST, "가상누리는 금년 8,000,000,000원의 매출을 기록했다."]
    q = trial(TITLE, pair, version=version)["coverage"][-1]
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


@pytest.mark.parametrize("version", [V7_1_R12, VERSION])
def test_period_position_and_report_of_own_denial(version):
    result = trial("가상누리는 올해 증자안을 승인했다", ["금년 가상누리가 증자안을 승인하지 않았다고 밝혔다."],
                   version=version, role="counter", strongest="contradiction")
    assert result["coverage"][0]["counter"] == [1]


@pytest.mark.parametrize("quote", [
    "올해 가상누리는 증자안을 검토하지 않았다.",
    "올해 가상누리는 감자안을 승인하지 않았다.",
    "지난해 가상누리는 증자안을 승인하지 않았다.",
    "올해 가상다온은 증자안을 승인하지 않았다.",
    "가상누리는 올해 증자안을 승인할 계획이다.",
    "가상누리는 올해 증자안을 승인하지 않는다는 보도를 부인했다.",
    "가상누리는 올해 증자안을 승인하지 않는다.",
])
def test_different_or_uncertain_event_cannot_be_promoted(quote):
    from clue.citation_agreement import direct_counter
    p = dict(entailment=.01, neutral=.01, contradiction=.98)
    assert not direct_counter("가상누리는 올해 증자안을 승인했다", quote, dict.fromkeys(("ko","cross","baseline"),p))


@pytest.mark.parametrize("version", [V7_1_R12, VERSION])
def test_present_denial_does_not_disprove_past_approval(version):
    with pytest.raises(ValueError):
        trial("가상누리는 올해 증자안을 승인했다", ["가상누리는 올해 증자안을 승인하지 않는다."],
              version=version, role="counter", strongest="contradiction")


@pytest.mark.parametrize("end", [".", "。", "．", "!", "！", "?", "？", "?!"])
def test_tense_mismatch_is_independent_of_punctuation(end):
    with pytest.raises(ValueError):
        trial("가상누리는 올해 증자안을 승인했다", ["가상누리는 올해 증자안을 승인하지 않는다"+end],
              role="counter", strongest="contradiction")


@pytest.mark.parametrize("end", [".", "。", "．", "！", "?", "？"])
def test_declarative_denial_and_interrogative(end):
    args = ("가상누리는 올해 증자안을 승인했다", ["금년 가상누리가 증자안을 승인하지 않았다고 밝혔다"+end])
    if end in ("?", "？"):
        with pytest.raises(ValueError):
            trial(*args, role="counter", strongest="contradiction")
    else:
        assert trial(*args, role="counter", strongest="contradiction")["coverage"][0]["counter"] == [1]
