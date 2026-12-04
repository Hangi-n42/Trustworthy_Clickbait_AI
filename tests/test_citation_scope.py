import pytest

from clue.citation_scope import condition_review
from clue.core import sentences


TITLE = "한빛시는 올해 모든 시민에게 햇살교통 이용료를 면제했다"
ANCHOR = "한빛시는 올해 햇살교통 이용료를 면제했다."


def check_body(body, proposal, *, direct=False):
    pool = sentences(body)
    calls = []

    def propose(_, payload, __, ___):
        calls.append(payload)
        return proposal if direct else {"sentences": proposal}

    out = condition_review(
        body,
        pool,
        [{"claim": TITLE, "question": False}],
        [{"part": 1, "support": [1], "counter": []}],
        set(),
        propose,
    )
    assert len(calls) == 1
    assert calls[0]["본문"] == [[None, pool[0]["text"]]] + [
        [s["id"], s["text"]] for s in pool[1:]
    ]
    for quote in out["sentences"]:
        assert quote["text"] == body[quote["start"] : quote["end"]]
    return out


def test_distant_condition_needs_no_keyword_or_neighbor():
    body = (
        f"{ANCHOR} 신청 장소는 공개됐다. "
        "지역 행사는 봄에 열렸다. 햇살교통 이용료 면제를 받는 사람은 65세 이상이다."
    )
    result = check_body(body, [4], direct=True)
    assert result["status"] == "held"
    assert result["checks"][0]["event_link"] == "shared_event_terms"
    assert [s["id"] for s in result["sentences"]] == [4]


@pytest.mark.parametrize(
    "extra, expected",
    [
        ("한빛시는 지난해 햇살교통 이용료를 노인에게 면제했다.", "event_conflict"),
        ("누리시는 올해 햇살교통 이용료를 노인에게 면제했다.", "event_conflict"),
        ("한빛시는 올해 별빛체육 이용료를 노인에게 면제했다.", "event_unconfirmed"),
        (ANCHOR, "duplicate_of_anchor"),
    ],
)
def test_other_subject_period_and_program_do_not_confirm_link(extra, expected):
    result = check_body(f"{ANCHOR} {extra}", [[2]])
    assert result["checks"][0]["event_link"] == expected
    assert result["status"] == (
        "held" if expected == "event_unconfirmed" else "no_linked_candidate"
    )


@pytest.mark.parametrize(
    "separator, status",
    [(" ", "explicit_local_reference"), ("\n\n", "event_unconfirmed")],
)
def test_referent_stays_within_its_paragraph(separator, status):
    body = (
        f"{ANCHOR} 관련 소식은 따로 전해졌다. 햇살교통 시행안이 공개됐다."
        f"{separator}이 정책은 65세 이상 시민에게 적용된다."
    )
    result = check_body(body, [[4]])
    assert result["checks"][0]["event_link"] == status
    assert [s["id"] for s in result["sentences"]] == (
        [3, 4] if status == "explicit_local_reference" else [4]
    )


@pytest.mark.parametrize(
    "proposal, reason",
    [
        ([[99]], "condition_reply_fields"),
        ([[2], []], "condition_reply_schema"),
        ([[1]], "condition_reply_fields"),
        ([[2, 3, 4]], "condition_reply_too_many"),
    ],
)
def test_bad_reply_holds_without_retry_or_partial_selection(proposal, reason):
    result = check_body(
        f"{ANCHOR} 날씨는 맑았다. 안내가 시작됐다. 주민이 모였다.", proposal
    )
    assert result == {"status": "held", "reason": reason, "checks": [], "sentences": []}


def test_claim_numbers_are_bound_by_the_server():
    titles = [TITLE, "푸른시는 바다철도 운영을 확정했다"]
    body = (
        f"{ANCHOR} 푸른시는 바다철도 운영안을 발표했다. "
        "햇살교통 이용료 면제를 받는 사람은 만 65세 이상이다. 바다철도 운영을 정하는 표결은 가을에 열린다."
    )

    def propose(_, payload, __, ___):
        pool = sentences(body)
        assert payload["주장과기존근거"] == [
            [title, [pool[i]["text"]]] for i, title in enumerate(titles)
        ]
        assert payload["선택가능번호"] == [1, 2, 3, 4]
        assert payload["주장별제외번호"] == [[1], [2]]
        return {"sentences": [[3], [4]]}

    result = condition_review(
        body,
        sentences(body),
        [{"claim": t, "question": False} for t in titles],
        [{"part": n, "support": [n], "counter": []} for n in (1, 2)],
        set(),
        propose,
    )
    assert [(c["part"], c["anchor"], c["sentence"]) for c in result["checks"]] == [
        (1, 1, 3),
        (2, 2, 4),
    ]
