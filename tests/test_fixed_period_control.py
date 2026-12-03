from clue.citation_roles import checked_role
from tools.article_study.real_proposal_replay import allow_one_sided_period


def test_period_control_skips_only_one_sided_period():
    claim = "가람은 올해 거래를 발표했다."
    quote = "가람은 거래를 발표할 예정이다."
    assert checked_role(claim, quote, "counter", None) == "counter_period_unconfirmed"
    assert (
        allow_one_sided_period(claim, quote, "counter", None)
        == "counter_certainty_unconfirmed"
    )

    dated_quote = "가람은 지난해 거래를 발표할 예정이다."
    assert (
        allow_one_sided_period(claim, dated_quote, "counter", None)
        == "counter_period_unconfirmed"
    )
    other_actor = "누리는 거래를 발표했다."
    assert (
        allow_one_sided_period(claim, other_actor, "counter", None)
        == "counter_actor_unconfirmed"
    )
    assert allow_one_sided_period(claim, quote, "support", None) == checked_role(
        claim, quote, "support", None
    )


def test_marginal_bounds_do_not_assign_labels_to_individual_predictions():
    import pytest
    from tools.article_study.fixed_period_control import (
        REVIEWED_BUNDLES_HASH,
        reference_bounds,
    )

    report = dict(
        bundles=30,
        verdict_transitions={"support->support": 3, "insufficient->insufficient": 27},
        original_counter_stops={"meaning_unconfirmed": 28},
    )
    with pytest.raises(ValueError, match="different_reviewed_bundles"):
        reference_bounds(report, "another group of 30")
    bounded = reference_bounds(report, REVIEWED_BUNDLES_HASH)
    # All allocations of the three predicted supports to actual S/C/I labels.
    possibilities = [s + 16 - i for s in range(4) for i in range(4 - s)]
    assert (bounded["correct_min"], bounded["correct_max"]) == (
        min(possibilities),
        max(possibilities),
    )
    assert bounded["by_class"]["counter"]["correct_max"] == 0
    assert bounded["true_counters_stopped_at_score_min"] == 2
