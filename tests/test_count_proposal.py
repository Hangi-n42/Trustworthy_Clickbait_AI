import pytest

from clue.citation import V7_1_R9, has_proposal, support_gaps


@pytest.mark.parametrize(
    "count", ["3건의", "12 건의", "1,000건의", "몇 건의", "두 건의", "수십 건의"]
)
def test_count_and_particle_do_not_mark_a_proposal(count):
    title = "위원회가 안건을 승인했다."
    quote = f"위원회가 {count} 안건을 승인했다."
    assert "proposal" in support_gaps(title, quote, V7_1_R9)
    assert "proposal" not in support_gaps(title, quote)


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
    assert "proposal" in support_gaps("위원회가 안건을 승인했다.", quote)


def test_count_in_title_does_not_hide_a_real_proposal_in_quote():
    quote = "위원회에 승인을 건의했다."
    assert "proposal" in support_gaps("위원회가 몇 건의 안건을 승인했다.", quote)
    assert "proposal" not in support_gaps("위원회가 승인 요청을 건의했다.", quote)
