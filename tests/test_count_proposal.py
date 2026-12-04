import pytest

from clue.citation import V7_1_R9, V7_1_R10, V7_1_R12, V7_1_R13, has_proposal, support_gaps


@pytest.mark.parametrize(
    "count", ["3건의", "12 건의", "1,000건의", "몇 건의", "두 건의", "수십 건의"]
)
def test_count_and_particle_do_not_mark_a_proposal(count):
    title = "위원회가 안건을 승인했다."
    quote = f"위원회가 {count} 안건을 승인했다."
    assert "proposal" in support_gaps(title, quote, V7_1_R9)
    assert "proposal" not in support_gaps(title, quote, V7_1_R10)


@pytest.mark.parametrize(
    "quote",
    [
        "안건을 건의했다.",
        "위원회에 제안했다.",
        "건의 사항을 제출했다.",
        "3건의 안건을 검토했다.",
        "몇 건의 안건을 논의했다.",
        "두 건의 안건을 고려했다.",
        "2건의 건의 사항을 전달했다.",
        "시민은 2월에 건의했다.",
        "승인에 대한 건의 자료를 받았다.",
    ],
)
def test_substantive_proposal_survives_count_filter(quote):
    assert has_proposal(quote)
    assert "proposal" in support_gaps("위원회가 안건을 승인했다.", quote, V7_1_R10)


def test_count_in_title_does_not_hide_a_real_proposal_in_quote():
    quote = "위원회에 승인을 건의했다."
    assert "proposal" in support_gaps(
        "위원회가 몇 건의 안건을 승인했다.", quote, V7_1_R10
    )
    assert "proposal" not in support_gaps(
        "위원회가 승인 요청을 건의했다.", quote, V7_1_R10
    )


def test_first_selection_uses_the_requested_version_for_both_check_and_record():
    from clue.citation import inspect_record
    from clue.selection import choose_evidence

    claim = "위원회가 안건을 승인했다."
    article = {
        "title": claim,
        "body": "위원회가 몇 건의 안건을 승인했다.",
        "case_id": "count-fixture",
        "version": "1",
        "quotation": False,
        "local_inference": True,
    }
    candidate = dict(claim=claim, reason="context", support=[1], counter=[])
    positive = dict(entailment=0.98, neutral=0.01, contradiction=0.01)

    def score(*_):
        return dict.fromkeys(("ko", "cross", "baseline"), positive)

    selected, default, _ = choose_evidence(article, candidate, score)
    assert default["version"] == V7_1_R13
    assert inspect_record(article, selected, default)["reason"] is None
    for version in (V7_1_R9, V7_1_R12):
        old, record, _ = choose_evidence(article, candidate, score, version=version)
        assert inspect_record(article, old, record)["reason"] is not None

    selected, opt_in, _ = choose_evidence(article, candidate, score, version=V7_1_R10)
    assert opt_in["version"] == V7_1_R10
    assert inspect_record(article, selected, opt_in)["reason"] is None
