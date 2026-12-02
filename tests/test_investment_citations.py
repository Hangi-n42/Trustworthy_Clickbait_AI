import pytest

from clue.citation import (
    PREVIOUS_VERSION,
    VERSION,
    fixed_record,
    inspect_record,
    preview,
    result_preview,
    support_gaps,
)
from clue.citation_witness import joint_witnesses, rate_witness
from clue.core import digest
from clue.operations import Runtime
from clue.policy import initial_crt
from clue.selection import choose_evidence
from clue.demo import fixture


def article(title, lines, support):
    a, _ = fixture("synthetic")
    a.update(title=title, body="\n".join(lines))
    return a, dict(claim=title, support=support, counter=[], reason="context")


def distribution(label):
    d = {
        k: 0.98 if k == label else 0.01
        for k in ("entailment", "neutral", "contradiction")
    }
    return dict(ko=d, cross=d, baseline=d)


@pytest.mark.parametrize(
    "title, text, passes",
    [
        ("투자 75억", "투자 75억 원", True),
        ("매출 1.2조원", "매출 1조 2000억원", True),
        ("투자 75억", "투자 75억 달러", False),
        ("투자 75억원", "투자 $75억", False),
        ("투자 75억원", "투자 75억 건", False),
        ("투자 75억 원", "투자 약 75억원", False),
        ("매출 1조원", "매출 1조 2000억원", False),
        ("금리 2%p 상승", "금리 2% 상승", False),
        ("매출 50억, 순이익 20억", "매출 20억원, 순이익 50억원", False),
        ("수익률 3%", "수익률 -3%", False),
        ("수익률 −3%", "수익률 -3%", True),
        ("지원금 60억원", "지원금 최대 60억원", False),
        ("매출 감소", "수익성 악화", False),
        ("임대 허용", "공개하지 않는 한 임대 허용", False),
        ("두 달 만에 급등", "두 달 만에 최고 수준으로 급등", False),
    ],
)
def test_measures_and_qualifiers(title, text, passes):
    assert (not support_gaps(title, text)) is passes


@pytest.mark.parametrize(
    "claim, source, supported",
    [
        ("수출지수 2.5% ↑", "수출지수는 전월보다 2.5% 올랐다.", True),
        ("수입지수 2.5% ↓", "생산지수는 2.5% 내렸다.", False),
        ("수출지수 2.5% ↑", "수출지수는 전월보다 2.5% 내렸다.", False),
        ("수출지수 2.5% ↑", "수출지수는 전월보다 2.5% 올랐다는 전망이다.", False),
        ("생산지수 2.5% ↓", "생산지수는 2.5%p 하락했다.", False),
    ],
)
def test_percent_movement_requires_its_own_subject_and_direction(
    claim, source, supported
):
    assert rate_witness(claim, source) is supported
    assert ("rate_binding" not in support_gaps(claim, source)) is supported


def test_joint_action_must_survive_delivery_with_both_witnesses(tmp_path):
    a, c = article(
        "협회는 수출사업의 접수를 시작하고 기한을 연장했다",
        ["협회는 수출사업의 접수를 시작했다.", "협회는 수출사업의 기한을 연장했다."],
        [1, 2],
    )

    def score(s, h):
        return distribution(
            "entailment" if "시작했다." in s and "연장했다." in s else "neutral"
        )

    record = fixed_record(a, c, score)
    p = preview(a, c, record)
    assert p["coverage"][0]["jointly_required"] and p["coverage"][0]["support"] == [
        1,
        2,
    ]
    assert p == result_preview(
        a, dict(candidate=c, citation_record=record, fingerprint=VERSION + ":test")
    )
    mapped = result_preview(
        a,
        dict(
            candidate=c, citation_record=record, fingerprint=VERSION + ":docp1-v1:trial"
        ),
    )
    witnesses = mapped["coverage"][0]["witnesses"]
    assert [w["sentence"] for w in witnesses] == [1, 2]
    assert all(w["text"] == a["title"][w["start"] : w["end"]] for w in witnesses)
    assert "접수" in witnesses[0]["text"] and "연장" in witnesses[1]["text"]
    d = tmp_path / "review"
    runtime = Runtime.create(d, True, lambda: 1000.0)
    tech, primary, lead = [
        (d / (role + ".key")).read_text() for role in ("tech", "primary", "lead")
    ]
    _, result = fixture("synthetic")
    result.update(
        fingerprint=VERSION + ":test",
        article_hash=digest(a),
        candidate=c,
        citation_record=record,
    )
    crt = dict(
        initial_crt(),
        id="joint-witness-test",
        fingerprint=result["fingerprint"],
        calibration={"ax": [1, 0], "alt": [1, 0]},
    )
    runtime.configure(lead, crt, 1)
    runtime.submit(tech, a, result)
    assert runtime.reader("synthetic")["state"] != "preview"
    revision = runtime.blind(primary, "synthetic")["hash"]
    runtime.review(primary, "synthetic", revision, "lock", "preview", "원문 확인")
    runtime.review(primary, "synthetic", revision, "reveal")
    runtime.review(primary, "synthetic", revision, "decide", "preview", "두 근거 확인")
    assert "공동 지지 근거 문장 1, 2" in runtime.reader_screen("synthetic")
    runtime.close()

    for changed in [
        "조합은 수출사업의 기한을 연장했다.",
        "협회는 자금사업의 기한을 연장했다.",
        "협회는 지난해 수출사업의 기한을 연장했다.",
        "협회는 수출사업의 기한을 연장하지 않았다.",
    ]:
        a["body"] = a["body"].splitlines()[0] + "\n" + changed
        assert inspect_record(a, c, fixed_record(a, c, score))["reason"]


def test_partial_status_is_only_a_review_hint():
    a, c = article(
        "시장은 발표를 앞두고 하락 마감",
        ["시장은 발표를 앞두고 하락했다.", "운송지수는 하락 마감했다."],
        [1, 2],
    )

    def score(s, h):
        return distribution("entailment" if "발표" in s else "neutral")

    rec = fixed_record(a, c, score)
    check = inspect_record(a, c, rec)
    assert check["review_hints"] == [
        dict(part_start=0, primary=1, possible_witness=2, details=["market_close"])
    ]
    with pytest.raises(ValueError, match="unsupported_title_part"):
        preview(a, c, rec)


def test_compaction_records_which_existing_witnesses_were_kept():
    a, c = article(
        "협회는 계약을 체결했다 그리고 조합은 지침을 발표했다",
        ["협회는 계약을 체결했다.", "조합은 지침을 발표했다.", "장소는 회의실이다."],
        [1, 2, 3],
    )

    def score(s, h):
        return distribution(
            "entailment" if all(x in s for x in h.split(" 그리고 ")) else "neutral"
        )

    cand, record, log = choose_evidence(a, c, score)
    assert log["method"] == "compact_original" and log["original"]["support"] == [
        1,
        2,
        3,
    ]
    assert cand["support"] == [1, 2] and preview(a, cand, record)
    assert choose_evidence(a, dict(c, counter=[3]), score)[2]["status"] == "held"

    def contrary(s, h):
        return distribution("contradiction") if "회의실" in s else score(s, h)

    assert choose_evidence(a, c, contrary)[2]["status"] == "held"


def test_old_record_keeps_old_unit_interpretation_and_cannot_be_retagged():
    a, c = article(
        "조합은 50억 투자 유치", ["조합은 50억원 투자 유치에 성공했다."], [1]
    )
    rec = fixed_record(a, c, lambda *_: distribution("entailment"))
    assert preview(a, c, rec)
    old = dict(rec, version=PREVIOUS_VERSION, binding=digest([a, c, False]))
    with pytest.raises(ValueError, match="unsupported_title_part"):
        result_preview(
            a,
            dict(
                fingerprint=PREVIOUS_VERSION + ":old", candidate=c, citation_record=old
            ),
        )
    with pytest.raises(ValueError, match="citation_record_mismatch"):
        result_preview(
            a, dict(fingerprint=VERSION + ":new", candidate=c, citation_record=old)
        )


def test_joint_witnesses_preserve_which_object_goes_with_each_action():
    title = "협회는 지원사업의 접수를 연장하고 공모를 시작했다"
    quotes = [
        dict(id=1, kind="support", text="협회는 지원사업의 공모를 연장했다."),
        dict(id=2, kind="support", text="협회는 지원사업의 접수를 시작했다."),
    ]
    assert not joint_witnesses(title, quotes)


def test_joint_counter_signal_cannot_be_overruled_by_two_single_sentence_scores():
    a, c = article(
        "협회는 수출사업의 접수를 시작하고 기한을 연장했다",
        ["협회는 수출사업의 접수를 시작했다.", "협회는 수출사업의 기한을 연장했다."],
        [1, 2],
    )

    def score(text, _):
        return distribution("contradiction" if ". " in text else "entailment")

    assert (
        inspect_record(a, c, fixed_record(a, c, score))["reason"]
        == "joint_scope_unconfirmed"
    )


@pytest.mark.parametrize(
    "title,quote,ok",
    [
        ("수출지수 2.5% ↑", "수출지수는 전월보다 2.5% 올랐다.", True),
        ("수출지수 2.5% ↑", "수출지수는 전월보다 2.5% 올랐다는 소문이 퍼졌다.", False),
        (
            "수출지수 2.5% ↑",
            "수출지수는 전월보다 2.5% 올랐다고 발표했지만 부인했다.",
            False,
        ),
        ("수출지수 2.5% ↑", "그는 “수출지수는 전월보다 2.5% 올랐다”고 말했다.", False),
        (
            "수출지수 2.5% ↑",
            "익명의 제보에 따르면 수출지수는 전월보다 2.5% 올랐다.",
            False,
        ),
        ("1인당 지원금 10만원", "1인당 지원금은 10만5000원이다.", False),
        ("1인당 지원금 105,000원", "1인당 지원금은 10만5000원이다.", True),
        ("투자금 75억원", "투자금 집계와 함께 누적 조회 수 75억 뷰를 발표했다.", False),
        ("투자금 75억원", "투자금 75억 뷰를 기록했다.", False),
        ("투자금 75억원", "투자금은 75억 원이다.", True),
    ],
)
def test_review_regressions_reach_final_preview(title, quote, ok):
    a, c = article(title, [quote], [1])
    scores = distribution("entailment")
    if title.endswith("↑"):
        scores.update(
            cross=distribution("neutral")["cross"],
            baseline=distribution("neutral")["baseline"],
        )
    chosen, record, log = choose_evidence(a, c, lambda *_: scores)
    if ok:
        assert preview(a, chosen, record)["quotes"][0]["id"] == 1
    else:
        assert log["status"] == "held"
        with pytest.raises(ValueError):
            preview(a, chosen, record)


@pytest.mark.parametrize(
    "title, quote, error",
    [
        (
            "한빛은 회사채를 발행했다",
            "새빛은 한빛과 별도로 회사채를 발행하지 않았다.",
            "counter_actor_unconfirmed",
        ),
        (
            "한빛은 올해 회사채를 발행했다",
            "한빛은 지난해 회사채를 발행하지 않았다.",
            "counter_period_unconfirmed",
        ),
        (
            "올해 한빛은 회사채를 발행했다",
            "올해 새빛은 한빛 대신 회사채를 발행하지 않았다.",
            "counter_actor_unconfirmed",
        ),
        (
            "한빛은 1분기 회사채를 발행했다",
            "한빛은 2분기 회사채를 발행하지 않았다.",
            "counter_period_unconfirmed",
        ),
        (
            "한빛은 올해 회사채를 발행했다",
            "한빛은 올해 투자했지만 지난해 회사채를 발행하지 않았다.",
            "counter_period_unconfirmed",
        ),
        (
            "한빛은 올해 회사채를 발행했다",
            "한빛은 올해 투자했지만 새빛은 올해 회사채를 발행하지 않았다.",
            "counter_actor_unconfirmed",
        ),
        (
            "한빛은 올해 회사채를 발행했다",
            "한빛은 금년 회사채를 발행하지 않았다.",
            None,
        ),
        (
            "한빛은 올해 회사채를 발행했다",
            "한빛은 올해 주식을 매입하지 않았다.",
            "counter_object_unconfirmed",
        ),
        (
            "한빛은 올해 회사채를 발행했다",
            "한빛은 올해 회사채를 발행했지만 주식을 매입하지 않았다.",
            "counter_object_unconfirmed",
        ),
        (
            "한빛은 올해 회사채를 발행했다",
            "한빛은 올해 회사채를 발행했지만 회사채를 상환하지 않았다.",
            "counter_predicate_unconfirmed",
        ),
        (
            "운용사는 채권을 상환했다",
            "운용사는 채권을 매입하지 않았다.",
            "counter_predicate_unconfirmed",
        ),
        (
            "조합은 투자를 확정하지 않았다",
            "조합은 투자를 발표했다.",
            "counter_predicate_unconfirmed",
        ),
        ("조합은 투자를 확정하지 않았다", "조합은 투자를 확정했다.", None),
        (
            "철도공사는 운임 1.5%를 인하했다",
            "철도공사는 운임 15%를 인하하지 않았다.",
            "counter_predicate_unconfirmed",
        ),
        (
            "운용사는 채권 매입을 추진하기로 결정했다",
            "운용사는 채권 매각을 추진하기로 결정하지 않았다.",
            "counter_object_unconfirmed",
        ),
        (
            "운용사는 채권을 매입했다",
            "운용사는 채권을 매입했다.",
            "same_assertion_not_counter",
        ),
        ("운용사는 채권을 매입했다", "운용사는 채권을 안 매입했다.", None),
        (
            "은행은 가계 금리를 인하했다",
            "은행은 기업 금리를 인상했다.",
            "counter_predicate_unconfirmed",
        ),
        ("은행은 가계 금리를 인하했다", "은행은 가계 금리를 인상했다.", None),
        (
            "운용사는 채권을 매입했다",
            "운용사는 채권을 보관했다.",
            "explicit_counter_relation_missing",
        ),
        (
            "은행은 모든 고객에게 수수료를 면제한다",
            "은행은 신규 가입자에게만 수수료를 면제한다.",
            None,
        ),
        (
            "은행은 모든 고객에게 수수료를 면제한다",
            "은행은 신규 가입자에게만 장학금을 지급한다.",
            "counter_event_unconfirmed",
        ),
        ("한빛은 회사채를 발행했다", "한빛은 회사채를 발행하지 않았다.", None),
    ],
)
def test_explicit_rebuttal_uses_same_actor_and_period_in_reader_path(
    title, quote, error
):
    a, c = article(title, [quote], [])
    c["counter"] = [1]
    rec = fixed_record(a, c, lambda *args: distribution("contradiction"))
    r = dict(
        candidate=c, citation_record=rec, fingerprint=VERSION + ":docp1-v1:current"
    )
    if error:
        with pytest.raises(ValueError, match=error):
            result_preview(a, r)
    else:
        assert result_preview(a, r)["coverage"][0]["counter"] == [1]
