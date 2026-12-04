import pytest

from clue.citation import (
    VERSION,
    V7,
    fixed_record,
    inspect_record,
    result_preview,
    support_gaps,
)
from clue.citation_witness import area_model_text
from clue.core import digest
from clue.demo import fixture


@pytest.mark.parametrize(
    "title,source,valid",
    [
        (
            "155천㎡ 규모",
            "공급 규모는 총 22필지 15만5000㎡다. 연구용지는 7만㎡다.",
            True,
        ),
        ("면적은 23천㎡", "면적은 2만3000㎡", True),
        ("면적 1만 3천500㎡", "면적 13,500제곱미터", True),
        ("면적 2.5천㎡", "면적 2,500m²", True),
        ("총면적 23천㎡", "총면적은 5만㎡, 일부 면적은 2만3000㎡", False),
        ("23천㎡ 규모", "총 5만㎡ 중 산업용지는 2만3000㎡", False),
        ("산업용지 23천㎡", "연구용지 2만3000㎡", False),
        ("동부 면적 23천㎡", "서부 면적은 2만3000㎡", False),
        ("전용면적 23천㎡", "공용면적은 2만3000㎡", False),
        ("4차 공급 23천㎡", "3차 공급, 4필지 2만3000㎡", False),
        ("4차 공급", "공급 면적은 4㎡", False),
        ("면적 23천㎡", "면적은 2만3001㎡", False),
        ("면적 23천㎡", "면적은 2만3000평", False),
        ("면적 23천㎡", "총액은 2만3000원", False),
        ("면적 23천㎡", "면적은 약 2만3000㎡", False),
        ("면적 23천㎡", "면적은 2만3000㎡ 이상", False),
        ("면적 23천㎡", "2만3000㎡당 적용한다", False),
        ("면적 23천㎡", "면적은 1조 2만3000㎡", False),
        ("면적 23천㎡", "면적은 1만㎡~2만3000㎡", False),
        ("면적 약 23천㎡", "면적 약 2만3000㎡", True),
        ("면적 23평", "면적 23㎡", False),
        ("면적 23천㎡ 공급", "접수한 경우에만 2만3000㎡ 공급", False),
        ("매각 확정", "매각을 검토한다", False),
        ("가격 동향", "가격 동향", True),
    ],
)
def test_comparable_area_requires_same_field_dimension_quantity_and_bound(
    title, source, valid
):
    assert (not support_gaps(title, source)) is valid


def test_only_model_spelling_changes_and_previous_record_replays():
    a, _ = fixture("area")
    a.update(title="면적은 23천㎡", body="면적은 2만3000㎡다.")
    c = dict(claim=a["title"], support=[1], counter=[], reason="context")

    def positive(p, h):
        assert "23000제곱미터" in p and "23000제곱미터" in h
        return {
            k: dict(entailment=0.98, neutral=0.01, contradiction=0.01)
            for k in ("ko", "cross", "baseline")
        }

    r = fixed_record(a, c, positive)
    assert inspect_record(a, c, r)["reason"] is None
    assert (
        result_preview(
            a, dict(candidate=c, citation_record=r, fingerprint=VERSION + ":docp1-v1:new")
        )["quotes"][0]["text"]
        == a["body"]
    )
    old = dict(r, version=V7, binding=digest([V7, a, c, False]))
    assert inspect_record(a, c, old)["reason"] == "unsupported_title_part"
    with pytest.raises(ValueError, match="citation_record_mismatch"):
        result_preview(
            a, dict(candidate=c, citation_record=old, fingerprint=VERSION + ":docp1-v1:current")
        )
    assert (
        area_model_text("접수하면 약 2만3000㎡ 이상")
        == "접수하면 약 23000제곱미터 이상"
    )


@pytest.mark.parametrize("title", ["4차 공급 총면적 23천㎡", "4차 공급…총면적 23천㎡"])
@pytest.mark.parametrize(
    "third,fourth,valid", [("2만3000㎡", "1만㎡", False), ("1만㎡", "2만3000㎡", True)]
)
def test_rounds_and_areas_cannot_be_paired_across_clauses(title, third, fourth, valid):
    source = f"3차 공급 총면적은 {third}이고 4차 공급 총면적은 {fourth}다."
    assert (not support_gaps(title, source)) is valid
    a, _ = fixture("allocation")
    a.update(title=title, body=source)
    c = dict(claim=title, counter=[], support=[1], reason="context")

    def votes(p, h):
        return {
            k: dict(entailment=0.98, contradiction=0.01, neutral=0.01)
            for k in ("ko", "cross", "baseline")
        }

    r = fixed_record(a, c, votes)
    assert (inspect_record(a, c, r)["reason"] is None) is valid
    stale = dict(
        r,
        version="citation-alignment-v7.1",
        binding=digest(["citation-alignment-v7.1", a, c, False]),
    )
    with pytest.raises(ValueError, match="citation_record_mismatch"):
        inspect_record(a, c, stale)


@pytest.mark.parametrize(
    "second,expected",
    [
        ("별도 사업의 총면적은 2만3000㎡다.", False),
        ("총면적은 2만3000㎡다.", False),
        ("4차 공급 총면적은 2만3000㎡다.", True),
        ("이곳은 한빛 거점 지구로 공급 규모는 총 2만3000㎡다.", False),
        ("이곳은 다른지구 거점 지구로 공급 규모는 총 2만3000㎡다.", False),
        (
            "이곳은 한빛 거점 지구로 공급 규모는 총 3만㎡다. 별도 사업의 총면적은 2만3000㎡다.",
            False,
        ),
    ],
)
def test_single_round_needs_either_local_quantity_or_explicit_same_site(
    second, expected
):
    title = "4차 공급…총면적 23천㎡"
    a, _ = fixture("site")
    a.update(title=title, body="한빛 지구의 4차 공급 일정을 공개했다.\n" + second)
    c = dict(claim=title, counter=[], support=[1, 2], reason="context")
    r = fixed_record(
        a,
        c,
        lambda *_: {
            k: dict(entailment=0.98, contradiction=0.01, neutral=0.01)
            for k in ("ko", "cross", "baseline")
        },
    )
    assert (inspect_record(a, c, r)["reason"] is None) is expected


@pytest.mark.parametrize(
    "first,valid",
    [
        ("한빛 지구를 제외하고 새빛 지구의 4차 공급 일정을 공개했다.", False),
        ("한빛 지구를 비교한 뒤 새빛 지구의 4차 공급 일정을 공개했다.", False),
        ("한빛 지구의 4차 공급 일정을 철회했다.", False),
        ("한빛 지구의 4차 공급 일정을 공개했다.", False),
        (
            "한빛 지구의 4차 공급 일정을 논의했으나 이번에는 새빛 지구만 공급한다.",
            False,
        ),
        (
            "생활개발지구(이하 한빛) 북구 새솔동 일반·공공용지 4차 분양을 실시한다.",
            False,
        ),
    ],
)
def test_referential_area_names_the_allocated_site_not_a_comparison(first, valid):
    a, _ = fixture("allocation-owner")
    a.update(
        title="4차 공급…총면적 23천㎡",
        body=first + "\n이곳은 한빛 거점 지구로 공급 규모는 총 2만3000㎡다.",
    )
    c = dict(claim=a["title"], counter=[], support=[1, 2], reason="context")
    r = fixed_record(
        a,
        c,
        lambda *_: {
            k: dict(entailment=0.98, contradiction=0.01, neutral=0.01)
            for k in ("ko", "cross", "baseline")
        },
    )
    assert (inspect_record(a, c, r)["reason"] is None) is valid


def test_unrelated_clause_in_one_sentence_also_ends_the_round_field():
    assert support_gaps(
        "4차 공급 총면적 23천㎡",
        "4차 공급 일정을 논의했고 별개 부지의 총면적은 2만3000㎡다.",
    )
    assert not support_gaps("4차 공급 총면적 23천㎡", "4차 공급 총면적은 2만3000㎡다.")


@pytest.mark.parametrize(
    "source,valid",
    [
        ("4차 공급 총면적은 2만3000㎡가 아닌 5만㎡다.", False),
        ("4차 공급 총면적은 2만3000㎡부터 5만㎡까지다.", False),
        ("4차 공급 총면적은 2만3000㎡와 5만㎡ 사이이다.", False),
        ("4차 공급 총면적은 2만3000㎡에서 5만㎡로 조정됐다.", False),
        ("4차 공급 총면적은 2만3000㎡인 것으로 추정된다.", False),
        ("4차 공급 총면적은 2만3000㎡로 오기했다.", False),
        ("취소된 공고: 4차 공급 총면적은 2만3000㎡다.", False),
        ("승인될 때 4차 공급 총면적은 2만3000㎡다.", False),
        ("4차 공급 총면적은 2만3000㎡, 또는 3만㎡다.", False),
        ("공고를 정정해 확정된 4차 공급 총면적은 2만3000㎡다.", True),
        ("공고를 정정한 뒤 최종 확정한 4차 공급 총면적은 2만3000㎡다.", True),
        ("4차 공급 총면적은 2만3000㎡이며, 공급은 다음 달 시작할 예정이다.", True),
        ("4차 공급 총면적은 2만3000㎡이며, 공급은 다음 달 시작할 예정이나 이 면적은 오기다.", False),
        ("공급이 무산된 4차 총면적은 2만3000㎡다.", False),
        ("취소가 확정된 4차 공급 총면적은 2만3000㎡다.", False),
        ("공고를 정정해 확정될 경우 4차 공급 총면적은 2만3000㎡다.", False),
        ("잘못 표기된 4차 공급 총면적은 2만3000㎡다.", False),
        ("취소된 4차 공급 총면적은 2만3000㎡다.", False),
        ("검토 중인 4차 공급 총면적은 2만3000㎡다.", False),
        ("사업이 승인되면 4차 공급 총면적은 2만3000㎡다.", False),
        ("4차 공급 총면적은 2만3000㎡다.", True),
    ],
)
def test_only_an_asserted_point_area_can_support_an_exact_headline(source, valid):
    title = "4차 공급 총면적 23천㎡"
    assert (not support_gaps(title, source)) is valid
    a, _ = fixture("area-point")
    a.update(title=title, body=source)
    c = dict(claim=title, counter=[], support=[1], reason="context")
    r = fixed_record(
        a,
        c,
        lambda *_: {
            k: dict(entailment=0.98, contradiction=0.01, neutral=0.01)
            for k in ("ko", "cross", "baseline")
        },
    )
    assert (inspect_record(a, c, r)["reason"] is None) is valid
