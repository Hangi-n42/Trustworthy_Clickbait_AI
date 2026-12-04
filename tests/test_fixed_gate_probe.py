import pytest

from tools.article_study import fixed_gate_probe as probe


def test_reconstruction_keeps_only_assignments_that_fit_all_four_stops():
    reasons = dict(
        SS="unjustified_quote",
        SC="counter_period_unconfirmed",
        CS="unsupported_title_part",
        CC="unjustified_quote",
    )
    edges = probe.recover_links(reasons, [[], ["gap"]])
    assert edges == {(0, "S"): True, (0, "C"): False, (1, "S"): False, (1, "C"): True}
    with pytest.raises(ValueError, match="not_uniquely"):
        probe.recover_links(reasons, [["gap"], []])
    with pytest.raises(ValueError, match="not_uniquely"):
        probe.recover_links(dict.fromkeys(probe.TAGS, "unjustified_quote"), [[], []])


def test_late_first_stop_can_identify_an_earlier_singleton_pass(monkeypatch):
    reasons = dict(
        SS="unjustified_quote",
        SC="counter_period_unconfirmed",
        CS="unsupported_title_part",
        CC="unjustified_quote",
    )
    edges = probe.recover_links(reasons, [[], []])
    monkeypatch.setattr(
        probe,
        "role_gap",
        lambda c, q, r: "counter_period_unconfirmed" if r == "counter" else None,
    )
    options = probe.old_role_scenarios(
        "시험", [{"text": "가"}, {"text": "나"}], edges, reasons
    )
    assert options == [{(0, "S"): None, (1, "C"): "counter_period_unconfirmed"}]


def test_favorable_votes_do_not_override_numeric_support_gaps():
    article = dict(
        case_id="fixture",
        title="매출 30억원",
        body="매출 10억원. 매출 20억원.",
        version="1",
        local_inference=True,
        quotation=False,
    )
    candidate = dict(
        claim=article["title"], reason="context", support=[1, 2], counter=[]
    )
    assert probe.score_intervention(article, candidate) == (
        "unsupported_title_part",
        None,
    )
