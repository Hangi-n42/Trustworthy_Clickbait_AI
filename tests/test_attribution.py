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


def test_damaged_tail_does_not_remove_complete_earlier_excerpt():
    body = '회의가 끝났다. 은행 관계자는 “투자를 늘린다”고 말했다.\n그는 "추가한다“고 전했다. 남은 내용이다.'
    got = excerpts(body, [1, 2, 3, 4])
    assert [item["id"] for item in got] == [1, 2]
    assert display_excerpt(body, got[1])["화자"] == "은행 관계자"


def test_doubled_opener_does_not_reclassify_quoted_middle_as_narration():
    body = '정책을 발표했다.\n한 위원은 ""준비 중이다. 심의가 끝났다. 더 필요하다"고 말했다.'
    assert [i["id"] for i in excerpts(body, [1, 2, 3, 4])] == [1]


def test_preserve_anonymous_minutes_and_distinguish_reporter():
    body = "은행이 공개한 정책위 회의록에 따르면 한 위원은 “금리를 유지해야 한다”고 주장했다."
    (item,) = excerpts(body, [1])
    fields = display_excerpt(body, item)
    assert (fields["화자"], fields["보도 또는 기록 출처"]) == (
        "한 위원",
        "정책위 회의록",
    )
    body = "정부 대표가 법안이 발효될 것이라고 말했다고 한빛통신이 보도했다."
    (item,) = excerpts(body, [1])
    fields = display_excerpt(body, item)
    assert fields["화자"] == "정부 대표"
    assert fields["보도 또는 기록 출처"] == "한빛통신"
    assert fields["간접 보도 원문"] == body
    assert not excerpts(
        "정부 대표가 장관이 대신 발언할 것이라고 말했다고 한빛통신이 보도했다.", [1]
    )


def test_headline_and_attributed_outlook_in_same_sentence():
    body = "◇“상승 기대”=투자은행은 지수가 오를 것으로 전망했다."
    (item,) = excerpts(body, [1])
    assert display_excerpt(body, item) == {"본문 서술": body.split("=")[1]}


def test_unique_short_role_keeps_both_spans():
    body = "마이클 나 연구원(이사)은 “관망한다”고 말했다. 수요는 감소세다. 나 연구원은 이어 “결정은 미정”이라고 밝혔다."
    (item,) = excerpts(body, [3])
    fields = display_excerpt(body, item)
    assert fields["화자"] == "마이클 나 연구원"
    assert fields["발언 문장의 표기"] == "나 연구원"
    assert fields["연속 원문"] == body
    assert fields["발언"] == "“결정은 미정”"


@pytest.mark.parametrize(
    "extra",
    [
        "데이비드 나 연구원은 “기다린다”고 밝혔다.",
        "마이클 나 연구원은 “기다린다”고 밝혔다.",
        "다른 연구원이 회의에 참석했다.",
        "홍길동은 토론에 참석했다.",
        "그는 “반대한다”고 밝혔다.",
    ],
)
def test_competing_identity_or_intervening_speaker_is_held(extra):
    body = (
        "마이클 나 연구원은 “검토 중”이라고 밝혔다. "
        + extra
        + " 나 연구원은 “기다린다”고 말했다."
    )
    assert not excerpts(body, [3])


def test_unresolved_short_role_and_mismatched_multiline_quote_stay_held():
    assert not excerpts("김 대통령은 “검토한다”고 말했다.", [1])
    assert not excerpts("그는 ‘첫 줄이다.\n가결됐다.\n끝이다」라고 말했다.", [2])


def test_relative_clause_does_not_steal_another_speakers_indirect_report():
    assert not excerpts(
        "은행 대표가 참석한 회의에서 홍길동이 인상할 것이라고 말했다고 한빛통신이 보도했다.",
        [1],
    )


def test_private_card_displays_the_bound_source_and_alias(tmp_path):
    from tools.article_study.topic_review_card import render_card

    body = (
        "정부 대표가 금리를 유지한다고 말했다고 한빛통신이 보도했다. "
        "마이클 나 연구원은 “검토 중”이라고 밝혔다. 나 연구원은 “기다린다”고 말했다."
    )
    items = excerpts(body, [1, 3])
    assert len(items) == 2
    page = render_card(
        {"title": "금리 전망", "body": body},
        {"notice": "검토", "excerpts": items},
        tmp_path,
    )
    html = page.read_text()
    assert "정부 대표의 발언에 대한 간접 보도" in html and "출처 · 한빛통신" in html
    assert "마이클 나 연구원의 발언" in html and "발언 문장의 표기 · 나 연구원" in html


def test_nested_named_subject_in_indirect_report_is_held():
    body = (
        "정부 대표가 출국한 뒤 홍길동은 투자할 것이라고 말했다고 한빛통신이 보도했다."
    )
    assert not excerpts(body, [1])


@pytest.mark.parametrize("close", ["”", '"', "’", "」", "』"])
def test_missing_opener_cannot_turn_multiline_speech_into_narration(close):
    body = (
        "은행 대표는 “회의를 열었다”고 말했다.\n회의록에는 다음과 같이 적혀 있다.\n"
        f"아직 확정되지 않았다.\n추가 논의가\n필요하다.{close}라고 밝혔다."
    )
    (item,) = excerpts(body, [1, 2, 3, 4, 5])
    assert display_excerpt(body, item)["화자"] == "은행 대표"
    assert not excerpts(body.split("\n", 1)[1], [1, 2, 3, 4])


@pytest.mark.parametrize("verb", ["주장했다", "설명했다", "말했다", "반박했다"])
def test_unresolved_reported_speech_cannot_fall_back_to_narration(verb):
    body = f"그가 투자를 확대할 것이라고 {verb}고 한빛통신이 보도했다."
    assert not excerpts(body, [1])
    assert not excerpts(
        f"◇“사업 확대”=은행은 그가 곧 투자할 것이라고 {verb}고 전한 뒤 성장을 전망했다.",
        [1],
    )


def test_incomplete_indirect_claim_and_known_source_use_separate_paths():
    assert not excerpts("그가 증자를 보류해야 한다고 주장했다고\n통신사는 전했다.", [1])
    body = "정부 대표가 투자를 확대할 것이라고 주장했다고 한빛통신이 보도했다."
    (item,) = excerpts(body, [1])
    f = display_excerpt(body, item)
    assert (f["화자"], f["보도 또는 기록 출처"], f["간접 보도 원문"]) == (
        "정부 대표",
        "한빛통신",
        body,
    )
