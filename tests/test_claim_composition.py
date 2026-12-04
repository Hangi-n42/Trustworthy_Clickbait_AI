import pytest

from clue.citation import V6, VERSION, fixed_record, inspect_record, result_preview
from clue.core import digest
from clue.demo import fixture

TITLE = "지역산업 수출액 증가…효자는 공연"
FIRST = "지역산업 수출액이 증가했다."
SECOND = "공연 분야가 수출액 증가를 이끌었다."


def votes(label):
    return {
        k: {
            s: 0.98 if s == label else 0.01
            for s in ("entailment", "contradiction", "neutral")
        }
        for k in ("ko", "cross", "baseline")
    }


def example(title=TITLE, first=FIRST, second=SECOND, whole="neutral"):
    a, _ = fixture("composition")
    a.update(title=title, body=first + "\n" + second)
    c = dict(claim=title, support=[1, 2], counter=[], reason="context")

    def score(p, h):
        if h == title:
            return votes(whole)
        return votes(
            "entailment" if (p == first) == (h == title.split("…")[0]) else "neutral"
        )

    return a, c, fixed_record(a, c, score)


@pytest.mark.parametrize(
    "title,first,second,kind",
    [
        (TITLE, FIRST, SECOND, "explicit_contribution"),
        (
            "지역산업 수출액 30억원 돌파…효자는 출판",
            "지역산업 수출액이 30억원을 돌파했다.",
            "출판 부문이 수출액 증가를 견인했다.",
            "explicit_contribution",
        ),
        (
            "조합은 공동기금을 조성했다…조합은 공동기금을 배분했다",
            "조합은 공동기금을 조성했다.",
            "조합은 공동기금을 배분했다.",
            "parallel_statements",
        ),
    ],
)
def test_neutral_joint_needs_grounded_relation_and_replay(title, first, second, kind):
    a, c, rec = example(title, first, second)
    new = inspect_record(a, c, rec)
    assert new["reason"] is None and new["joint_witness"]["kind"] == kind
    old = dict(rec, version=V6, binding=digest([V6, a, c, False]))
    assert inspect_record(a, c, old)["reason"] == "joint_scope_unconfirmed"
    with pytest.raises(ValueError, match="citation_record_mismatch"):
        result_preview(
            a, dict(fingerprint=VERSION + ":docp1-v1:same", candidate=c, citation_record=old)
        )
    rec["joint"] = votes("contradiction")
    assert inspect_record(a, c, rec)["reason"] == "joint_scope_unconfirmed"


@pytest.mark.parametrize(
    "title,first,second",
    [
        (TITLE, FIRST, SECOND.replace("공연", "영화")),
        (TITLE, FIRST, SECOND.replace("수출액", "관람객")),
        (TITLE, FIRST, SECOND.replace("수출액", "순수출액")),
        (TITLE, FIRST, SECOND.replace("이끌었다", "이끌 계획이다")),
        (TITLE, FIRST, SECOND.replace("이끌었다", "이끌었다는 주장을 부인했다")),
        (TITLE, FIRST, "지원을 받을 때만 공연 분야가 수출액 증가를 이끌 수 있다."),
        (TITLE, "다른산업 수출액이 증가했다.", SECOND),
        (TITLE, FIRST, "공연 분야가 수출액 증가와 같은 시기에 성장했다."),
        (
            "올해 지역산업 수출액 증가…효자는 공연",
            "올해 지역산업 수출액이 증가했다.",
            "지난해 " + SECOND,
        ),
    ],
)
def test_superficial_joint_approval_does_not_substitute_for_relation(
    title, first, second
):
    a, c, r = example(title, first, second, whole="entailment")
    out = inspect_record(a, c, r)
    assert out["reason"] in ("unsupported_title_part", "joint_scope_unconfirmed")
    assert out["uncovered"] or out["joint_gaps"]


def test_expanding_decline_is_not_growth_and_recovery_rechecks_the_link():
    from clue.selection import choose_evidence

    a, c, r = example(
        "지역산업 수출액 감소폭 확대…효자는 공연",
        "지역산업 수출액의 감소폭이 확대됐다.",
        SECOND,
    )
    assert inspect_record(a, c, r)["joint_gaps"] == [
        "contribution_direction_unconfirmed"
    ]
    a, c, _ = example(TITLE, FIRST, "공연이 효자는 아니었다.")
    bad_second = "공연이 효자는 아니었다."

    def mistaken(p, h):
        return votes(
            "entailment"
            if (p == FIRST and h == TITLE.split("…")[0])
            or (p == bad_second and h == TITLE.split("…")[1])
            or h == TITLE
            else "neutral"
        )

    record = fixed_record(a, c, mistaken, recovery=True)
    assert inspect_record(a, c, record)["reason"] == "joint_scope_unconfirmed"
    chosen, rec, log = choose_evidence(a, dict(c, support=[1]), mistaken)
    assert log["status"] == "held"
    assert rec is None or inspect_record(a, chosen, rec)["reason"]
    old = dict(
        record,
        version="citation-alignment-v7",
        binding=digest(["citation-alignment-v7", a, c, True]),
    )
    with pytest.raises(ValueError, match="citation_record_mismatch"):
        inspect_record(a, c, old)


@pytest.mark.parametrize(
    "source",
    [
        "지역산업 수출액이 감소했다.",
        "지역산업 수출액의 감소폭이 확대됐다.",
        "지역산업 발표에 따르면 다른산업 수출액이 증가했다.",
    ],
)
def test_source_must_state_the_change_of_the_same_owner_even_when_models_agree(source):
    a, c, r = example(TITLE, source, SECOND)
    assert inspect_record(a, c, r)["reason"] == "joint_scope_unconfirmed"
    assert inspect_record(a, c, r)["joint_gaps"]
    valid = example(TITLE, FIRST, SECOND)
    assert inspect_record(*valid)["reason"] is None
