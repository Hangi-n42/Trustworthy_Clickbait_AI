import pytest

from clue.financial_citation import check_financial_citation


TITLE = "누리제약, 작년 영업익 1,250억…전년比 12.5% ↓"
AMOUNT = "누리제약은 지난해 연간 매출 2조원과 영업이익 1250억원을 기록했다."
CHANGE = "전년 대비 매출은 8%, 영업이익은 12.5% 감소했다."


def execute(title=TITLE, body=None, support=None, **extra):
    article = dict(
        case_id="example",
        title=title,
        version="v1",
        body=body or AMOUNT + "\n" + CHANGE,
        local_inference=True,
        quotation=False,
    )
    article.update(extra)
    candidate = dict(
        claim=title,
        reason="scope",
        support=[2, 1] if support is None else support,
        counter=[],
    )
    return check_financial_citation(article, candidate)


def test_decreasing_alternate_issuer_and_formatted_unit():
    result = execute()
    assert result["decision"] == "pass"
    assert result["fields"]["amount_won"]["evidence"] == "125000000000"
    assert result["fields"]["company"]["sentence_ids"] == [1]
    assert execute(TITLE.replace("1,250억", "0.125조원"))["decision"] == "pass"


@pytest.mark.parametrize(
    ("before", "after", "field"),
    [
        ("누리제약", "나래건설", "company"),
        ("작년", "작년 1분기", "period"),
        ("1,250억", "2조", "amount_won"),
        ("12.5%", "8%", "yoy_rate_pct"),
        ("↓", "↑", "direction"),
    ],
)
def test_each_mismatch_is_traced(before, after, field):
    result = execute(TITLE.replace(before, after))
    assert result["decision"] == "hold" and result["mismatches"] == [field]
    assert not result["fields"][field]["match"]


@pytest.mark.parametrize(
    "body",
    [
        AMOUNT.replace("누리제약은 ", "") + "\n" + CHANGE,
        AMOUNT.replace("기록했다", "기록하지 않았다") + "\n" + CHANGE,
        AMOUNT + "\n" + CHANGE.replace("감소했다", "감소할 전망이다"),
        AMOUNT + "\n" + CHANGE.replace("전년 대비", "전분기 대비"),
        AMOUNT + "\n" + CHANGE.replace("영업이익은 12.5%", "매출은 12.5%"),
        AMOUNT
        + "\n"
        + CHANGE.replace("영업이익은 12.5%", "나래건설의 영업이익은 12.5%"),
    ],
)
def test_ambiguous_scope_or_basis_holds(body):
    assert execute(body=body)["decision"] == "hold"


def test_context_can_identify_company_but_cannot_supply_a_missing_value():
    contextual = AMOUNT.replace("1250억원", "90억원")
    selected = AMOUNT.replace("누리제약은 ", "")
    result = execute(body="\n".join([contextual, selected, CHANGE]), support=[3, 2])
    assert result["decision"] == "pass" and result["fields"]["company"][
        "sentence_ids"
    ] == [1]
    assert execute(
        TITLE.replace("1,250억", "90억"),
        body="\n".join([contextual, selected, CHANGE]),
        support=[2, 3],
    )["mismatches"] == ["amount_won"]
    switched = "\n".join([contextual, "다음은 다른 회사의 실적이다.", selected, CHANGE])
    assert execute(body=switched, support=[4, 3])["reason"] == "issuer_scope_unclear"


def test_needs_citations_for_the_whole_syntax_and_rights():
    assert execute(support=[1])["decision"] == "hold"
    assert execute(TITLE + " 추가 계약 확정")["reason"] == "unsupported_title"
    assert execute(local_inference=False)["reason"] == "local_rights_missing"


def test_metric_must_have_its_own_amount_rate_and_direction():
    # The revenue amount and rate exist but the explicit decrease belongs to earnings.
    revenue = (
        TITLE.replace("영업익", "매출")
        .replace("1,250억", "2조원")
        .replace("12.5%", "8%")
    )
    assert execute(revenue)["reason"] == "metric_change_unconfirmed"
    assert (
        execute(revenue, body=AMOUNT + "\n전년 대비 매출은 8% 감소했다.")["decision"]
        == "pass"
    )
    assert (
        execute(TITLE.replace("영업익", "순이익"))["reason"]
        == "metric_missing_from_amount"
    )
    assert execute(support=[])["reason"] == "no_evidence"


def test_shadow_pass_does_not_grant_preview():
    from clue.models import LocalModels

    a = dict(
        case_id="test",
        title=TITLE,
        body=AMOUNT + "\n" + CHANGE,
        version="v1",
        local_inference=True,
        quotation=False,
    )
    model = LocalModels.__new__(LocalModels)
    model.fingerprint = "fixture"
    model.choice = lambda article, question: {"score": 0.5}
    model.extract = lambda article, trace: dict(
        claim=TITLE, reason="context", support=[1, 2], counter=[]
    )
    model.relation = lambda premise, title: dict(
        entailment=0.1, neutral=0.8, contradiction=0.1
    )
    result = model.process(a)
    assert result["preview"] is None
    assert result["errors"]["evidence"] == "citation_relation_unconfirmed"
