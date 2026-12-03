import pytest

from clue.attribution import display_excerpt, select_excerpts
from clue.core import sentences


def excerpts(body, ids):
    return select_excerpts(body, sentences(body), ids)


@pytest.mark.parametrize(
    "body,expected",
    [
        ("은행 관계자는 “검토 중이다”라고 밝혔다.", "은행 관계자"),
        (
            "“공개할 계획입니다. 아직 확정하지 않았습니다.” 은행 관계자는 이같이 말했다.",
            "은행 관계자",
        ),
        ("그는 “공개할 계획”이라고 말했다.", None),
        ("김 대표는 “공개할 계획”이라고 말했다.", None),
        ("“공개할 계획입니다.” 은행 관계자는 다른 계획을 발표했다.", None),
        ("“공개할 계획입니다.” 은행 관계자는 이같이 말하지 않았다.", None),
        ("은행 관계자는 “확정이다”라고 말하지 않았다.", None),
        ("은행 관계자는 “첫 발언이다. 은행 대표는 “다른 발언”이라고 말했다.", None),
        ("은행 관계자는 “동의했다”고 경영진이 밝혔다.", None),
    ],
)
def test_source_and_exact_contiguous_context(body, expected):
    got = excerpts(body, [1])
    if expected is None:
        assert got == []
    else:
        (item,) = got
        fields = display_excerpt(body, item)
        assert fields["화자"] == expected
        assert fields["연속 원문"] == body
        assert fields["발언"] in body and fields["전달 표현"] in body


def test_switch_of_speaker_and_quote_across_sentence_boundary():
    body = "은행 관계자는 “발표할 계획이다. 시행은 미정이다”라고 밝혔다. 투자사 대표는 “확정되지 않았다”고 말했다."
    items = excerpts(body, [2, 3])
    fields = [display_excerpt(body, item) for item in items]
    assert [x["화자"] for x in fields] == ["은행 관계자", "투자사 대표"]
    assert fields[0]["발언"] == "“발표할 계획이다. 시행은 미정이다”"
    assert "투자사 대표" not in fields[0]["연속 원문"]
    assert len(excerpts(body, [1, 2])) == 1


def test_quoted_proper_name_does_not_hide_reporting_or_change_narration():
    body = "배달앱 '요기요'의 서비스가 종료된다. 그는 ‘검토하겠다’고 말했다."
    assert [x["id"] for x in excerpts(body, [1, 2])] == [1]
    assert (
        display_excerpt(body, excerpts(body, [1])[0])["본문 서술"]
        == sentences(body)[0]["text"]
    )


@pytest.mark.parametrize("left,right", [("‘", "’"), ("'", "'"), ("「", "」")])
def test_unmarked_middle_sentence_is_not_narrator_text(left, right):
    body = f"정부는 {left}계획을 짜고 있다. 이미 마무리됐다. 더 필요하다{right}고 설명했다."
    assert not excerpts(body, [2])


def test_separate_paragraph_or_intervening_other_statement_cannot_own_quote():
    for tail in [
        "\n\n은행 관계자는 이같이 밝혔다.",
        " 은행 관계자는 다른 입장을 이같이 밝혔다.",
    ]:
        assert not excerpts("“투자를 축소합니다.”" + tail, [1])


@pytest.mark.parametrize("other", ["투자사 대표에게", "투자사 대표와 달리"])
@pytest.mark.parametrize("after", [True, False])
def test_addressee_and_contrast_stay_in_context_outside_speaker(other, after):
    speech = "“투자를 확대할 계획이다”"
    body = (
        f"{speech} {other} 은행 관계자는 이같이 밝혔다."
        if after
        else f"{other} 은행 관계자는 {speech}라고 밝혔다."
    )
    (item,) = excerpts(body, [1])
    card = display_excerpt(body, item)
    assert card["화자"] == "은행 관계자" and card["발언"] == speech
    assert card["연속 원문"] == body


@pytest.mark.parametrize(
    "phrase",
    ["투자사 대표를 만난", "그는 투자사 대표에게", "투자사 대표와", "투자사 대표 옆"],
)
def test_ambiguous_multiple_people_are_not_displayed_as_one_source(phrase):
    assert not excerpts(f"{phrase} 은행 관계자는 “투자할 계획이다”라고 밝혔다.", [1])


@pytest.mark.parametrize(
    "modifier",
    ["투자사 애널리스트에 따르면", "이날", "국회 기자회견장에서", "오늘 본사에서"],
)
@pytest.mark.parametrize("after", [False, True])
def test_reporting_source_place_and_time_are_context_only(modifier, after):
    text = "“기존 계획을 검토 중이다”"
    body = (
        f"{text} {modifier} 은행 관계자는 이같이 밝혔다."
        if after
        else f"{modifier} 은행 관계자는 {text}라고 말했다."
    )
    (item,) = excerpts(body, [1])
    fields = display_excerpt(body, item)
    assert fields["화자"] == "은행 관계자" and fields["연속 원문"] == body


@pytest.mark.parametrize(
    "prefix", ["행사 직후", "투자를 검토하던", "갑자기", "회의 이후"]
)
def test_unresolved_modifier_cannot_be_in_speaker_badge(prefix):
    assert not excerpts(f"{prefix} 은행 관계자는 “시행한다”라고 말했다.", [1])
