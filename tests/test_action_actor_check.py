from copy import deepcopy

import pytest

from clue.core import digest
from tools.article_study.action_actor_check import VERSION, check_actors


def inspect(title, body, support=(1,), counter=()):
    article = {"title": title, "body": body, "version": "synthetic-v1"}
    links = [{"part": 1, "support": list(support), "counter": list(counter)}]
    original = deepcopy(links)
    result = check_actors(article, links)
    assert links == original
    assert result["version"] == VERSION and result["article_hash"] == digest(article)
    return result


def status(result, n=0):
    return result["claims"][n]["status"]


@pytest.mark.parametrize(
    ("title", "body", "expected"),
    [
        (
            "누리은행, 친환경 상생채권 발행",
            "미래은행은 친환경 상생채권을 발행했다.",
            "mismatch",
        ),
        (
            "누리은행은 친환경 상생채권을 발행한다",
            "미래은행은 누리은행에 친환경 상생채권을 발행했다.",
            "mismatch",
        ),
        (
            "누리은행과 산들은행은 청년 전세대출을 출시한다",
            "누리은행과 새솔은행은 청년 전세대출을 출시했다.",
            "mismatch",
        ),
        (
            "누리은행·산들은행, 청년 전세대출 출시",
            "산들은행과 누리은행은 청년 전세대출을 공동 출시했다.",
            "matched",
        ),
        (
            "누리은행은 청년 전세대출을 출시했다",
            "산들은행과 누리은행이 청년 전세대출을 공동 출시했다.",
            "matched",
        ),
        (
            "누리은행과 산들은행은 청년 전세대출을 출시했다",
            "누리은행은 청년 전세대출을 출시했다.",
            "unresolved",
        ),
        (
            "누리은행은 상생채권을 발행한다",
            "미래은행은 신규 채권을 발행했다.",
            "unresolved",
        ),
        (
            "누리은행은 친환경 채권을 발행한다",
            "미래은행은 친환경 모듈을 발행했다.",
            "unresolved",
        ),
        (
            "누리은행, 친환경 채권 발행",
            "미래은행은 친환경 채권을 매각하고 주택 채권을 발행했다.",
            "unresolved",
        ),
        (
            "누리은행은 청년 대출을 출시했다",
            "누리은행은 청년 대출을 폐지했다.",
            "unresolved",
        ),
        (
            "누리은행은 청년 대출을 출시했다",
            "누리은행의 청년 대출 출시를 산들은행이 축하했다.",
            "unresolved",
        ),
        (
            "누리은행은 청년 대출을 출시했다",
            "산들은행은 청년 대출을 출시하면 수혜를 볼 수 있다.",
            "unresolved",
        ),
        (
            "누리은행은 청년 대출을 출시했다",
            "누리은행 관계자는 “청년 대출을 출시했다”고 전했다.",
            "unresolved",
        ),
        (
            "누리은행은 청년 대출을 출시했다",
            "누리은행 관계자는 “산들은행이 청년 대출을 출시했다”고 말했다.",
            "mismatch",
        ),
        (
            "누리은행은 청년 대출을 출시했다",
            "산들은행은 누리은행이 설계한 청년 대출을 출시했다.",
            "unresolved",
        ),
        (
            "누리은행은 청년 대출을 출시했다",
            "김민수는 청년 대출을 출시했다.",
            "unresolved",
        ),
        (
            "누리전자 이사회는 다온제약 인수를 의결했다",
            "미래전자 이사회는 다온제약 인수를 의결했다.",
            "mismatch",
        ),
        (
            "누리전자 이사회는 다온제약 인수를 의결했다",
            "다온제약 이사회는 미래전자 인수를 의결했다.",
            "unresolved",
        ),
        (
            "누리전자 이사회는 다온제약 인수를 의결했다",
            "누리전자는 다온제약 인수를 의결했다.",
            "unresolved",
        ),
        (
            "누리전자는 다온제약을 인수한다",
            "다온제약은 누리전자를 인수했다.",
            "mismatch",
        ),
        (
            "누리전자는 다온제약을 인수한다",
            "다온제약은 산들물류를 인수했다.",
            "unresolved",
        ),
        (
            "누리전자는 다온제약 지분 70%를 인수한다",
            "미래전자는 다온제약 지분 30%를 인수한다.",
            "unresolved",
        ),
        (
            "누리전자는 올해 다온제약 지분을 인수한다",
            "미래전자는 내년 다온제약 지분을 인수한다.",
            "unresolved",
        ),
        (
            "주식회사 누리전자, 태양광 패널 출시",
            "㈜누리전자는 태양광 패널을 출시했다.",
            "matched",
        ),
        (
            "누리전자, 태양광 패널 출시",
            "미래은행 계열사 누리전자는 태양광 패널을 출시했다.",
            "matched",
        ),
        (
            "누리전자, 태양광 패널 출시",
            "계열사가 태양광 패널을 출시했다.",
            "unresolved",
        ),
        ("누리, 태양광 패널 출시", "누리전자는 태양광 패널을 출시했다.", "unresolved"),
        (
            "㈜AB가 햇살물류 지분 70%를 인수한다",
            "AB전자는 햇살물류 지분 70%를 인수했다.",
            "mismatch",
        ),
        (
            "누리은행은 청년 대출을 출시했다",
            "누리은행 고객에게 청년 대출이 출시됐다.",
            "unresolved",
        ),
        (
            "누리은행은 청년 대출을 출시했다",
            "미래은행은 누리은행이 청년 대출을 출시하도록 요청했다.",
            "unresolved",
        ),
    ],
)
def test_named_performer_same_action_and_object(title, body, expected):
    result = inspect(title, body)
    if expected == "unresolved":
        assert status(result) in {"unresolved", "not_applicable"}
    else:
        assert status(result) == expected
    assert result["decision"] == ("hold" if expected == "mismatch" else "retain")


def test_offsets_refer_to_actual_source_across_sentence_boundaries():
    title = "시장 전망…누리은행, 지역상생채권 발행"
    body = "오늘 발표가 있었다. 미래은행은 지역상생채권을 발행했다."
    links = [{"part": 2, "support": [2], "counter": []}]
    result = check_actors({"title": title, "body": body}, links)
    witness = result["claims"][1]["witnesses"][0]
    assert status(result, 1) == "mismatch"
    assert witness["source_actors"][0]["text"] == "미래은행"
    assert witness["title_actors"][0]["text"] == "누리은행"
    assert witness["source_action"]["text"] == witness["title_action"]["text"] == "발행"
    for v in [
        *witness["title_actors"],
        *witness["source_actors"],
        witness["title_action"],
        witness["source_action"],
        *witness["source_object_spans"],
        *witness["title_object_spans"],
        witness["title_actor_scope"],
        witness["source_actor_scope"],
    ]:
        source = title if v["source"] == "title" else body
        assert source[v["start"] : v["end"]] == v["text"]
        assert v["sentence_id"] == (0 if v["source"] == "title" else 2)


def test_separate_correct_support_retains_but_keeps_other_named_actor_witness():
    result = inspect(
        "누리은행은 햇살 대출을 출시했다",
        "미래은행은 햇살 대출을 출시했다. 누리은행은 햇살 대출을 출시했다.",
        [1, 2],
    )
    assert (result["decision"], status(result)) == ("retain", "matched")
    assert [w["status"] for w in result["claims"][0]["witnesses"]] == [
        "mismatch",
        "matched",
    ]


def test_unresolved_separate_support_and_unselected_correct_sentence():
    title = "누리은행은 햇살 대출을 출시했다"
    body = "미래은행은 햇살 대출을 출시했다. 신청은 가능하다. 누리은행은 햇살 대출을 출시했다."
    first = inspect(title, body, [1], counter=[3])
    mixed = inspect(title, body, [1, 2], counter=[3])
    assert first["decision"] == "hold" and status(first) == "mismatch"
    assert mixed["decision"] == "retain" and status(mixed) == "unresolved"
    assert [w["sentence_id"] for w in mixed["claims"][0]["witnesses"]] == [1, 2]


def test_no_selected_support_and_distinct_topic_without_action():
    assert (
        status(
            inspect(
                "누리은행, 햇살 대출 출시",
                "미래은행이 햇살 대출을 출시했다.",
                [],
                counter=[1],
            )
        )
        == "not_applicable"
    )
    assert (
        status(inspect("금리의 향방은 어디로", "금리는 낮은 수준이다."))
        == "not_applicable"
    )


def test_adjacent_explicit_anaphor_has_audit_only_context():
    title = "누리은행, 햇살 청년 대출 출시"
    body = "누리은행은 설명회를 열었다. 이 은행은 햇살 청년 대출을 출시했다."
    result = inspect(title, body, [2])
    w = result["claims"][0]["witnesses"][0]
    assert status(result) == "matched" and w["context_only_sentence_ids"] == [1]
    assert w["sentence_id"] == 2 and w["source_actors"][0]["sentence_id"] == 1
    assert w["pronoun"]["text"] == "이 은행"
    assert w["source_action"]["sentence_id"] == 2


@pytest.mark.parametrize(
    "body",
    [
        "누리은행은 산들은행과 협의했다. 이 은행은 햇살 청년 대출을 출시했다.",
        "누리은행과 산들은행은 협의했다. 이 은행은 햇살 청년 대출을 출시했다.",
        "누리은행은 설명회를 열었다. 이어 햇살 청년 대출을 출시했다.",
        "누리은행은 설명회를 열었다.\n\n이 은행은 햇살 청년 대출을 출시했다.",
        "누리은행은 설명회를 열었다. 간담회가 끝났다. 이 은행은 햇살 청년 대출을 출시했다.",
    ],
)
def test_ambiguous_or_distant_antecedents_defer(body):
    sentence = 3 if "간담회가" in body else 2
    assert (
        status(inspect("누리은행, 햇살 청년 대출 출시", body, [sentence]))
        == "unresolved"
    )


def test_explicit_local_alias_and_ambiguous_alias():
    title = "누리전자, 태양광 패널 출시"
    actual = "누리전자㈜(이하 NE)는 실적을 발표했다. NE는 태양광 패널을 출시했다."
    result = inspect(title, actual, [2])
    assert status(result) == "matched"
    alias = result["article_alias_definitions"][0]
    assert (
        alias["sentence_id"] == 1
        and actual[alias["start"] : alias["end"]] == alias["text"]
    )
    assert alias["short"] == "ne" and alias["long"] == "누리전자"
    amb = "누리전자(이하 NE)는 회의에 참석했다. 미래전자(이하 NE)는 배석했다. NE는 태양광 패널을 출시했다."
    assert status(inspect(title, amb, [3])) == "unresolved"


@pytest.mark.parametrize(
    "links",
    [
        [{"part": 1, "support": [0]}],
        [{"part": 1, "support": [True]}],
        [{"part": 1, "support": [1, 1]}],
        [{"part": 2, "support": []}],
        [{"part": 1, "support": []}, {"part": 1, "support": []}],
        [{}],
    ],
)
def test_invalid_references_raise_without_replacing_incoming_evidence(links):
    with pytest.raises(ValueError):
        check_actors(
            {"title": "누리은행 대출 출시", "body": "누리은행은 새 상품을 출시했다."},
            links,
        )


def test_hash_binds_exact_article_and_offsets():
    a = {
        "title": "누리은행, 햇살 대출 출시",
        "body": "누리은행이 햇살 대출을 출시했다.",
    }
    b = dict(a, body="  " + a["body"])
    links = [{"part": 1, "support": [1]}]
    old, new = [check_actors(x, links) for x in [a, b]]
    assert old["article_hash"] != new["article_hash"]
    assert (
        new["claims"][0]["witnesses"][0]["source_action"]["start"]
        == old["claims"][0]["witnesses"][0]["source_action"]["start"] + 2
    )


def test_different_transfer_source_and_asset_cannot_be_treated_as_reversed_buyer():
    title = "누리전자는 다온제약에서 산들물류를 인수한다"
    body = "다온제약은 누리전자에서 미래건설을 인수한다."
    assert status(inspect(title, body)) == "unresolved"


def test_short_name_without_legal_marker_could_still_be_an_abbreviation():
    title = "㈜AB전자, 청년 상생채권 발행"
    body = "AB는 청년 상생채권을 발행했다."
    assert status(inspect(title, body)) == "unresolved"
