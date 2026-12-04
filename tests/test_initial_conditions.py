import pytest

from clue.initial_conditions import initial_claim_evidence
from tools.article_study.initial_condition_replay import common_mentions


@pytest.fixture
def article():
    return {
        "title": "공동 연구센터 설치",
        "body": "공동 연구센터 설치를 발표했다. 공동 연구센터 위치를 설명했다. "
        "별도 행사를 소개했다. 공동 연구센터 설치는 승인된 경우에만 가능하다. "
        "공동 연구센터 설치 예산은 최대 3억원이다.",
        "local_inference": True,
    }


def test_same_budget_and_original_roles(article):
    candidate = dict(claim=article["title"], support=[1], counter=[])
    arms = {
        mode: initial_claim_evidence(article, candidate, {}, strategy=mode)[0]
        for mode in ("ranked", "mixed", "neighbors", "screened-neighbors")
    }
    assert arms["ranked"]["conditions"] == [4, 5]
    assert arms["neighbors"]["conditions"] == [2, 3]
    assert arms["screened-neighbors"]["conditions"] == [4, 5]
    assert set(arms["mixed"]["conditions"]) & {4, 5}
    for row in arms.values():
        assert row["support"] == [1] and row["counter"] == []
        assert len(set(row["conditions"])) == 2
    assert "conditions" not in candidate


def test_respects_first_call_links_and_abstains(article):
    candidate = dict(claim=article["title"], support=[1], counter=[])
    first = dict(part=1, support=[], counter=[])
    repaired = dict(part=1, support=[1], counter=[])
    rows = initial_claim_evidence(
        article, candidate, {"first_links": [first], "links": [repaired]}
    )
    assert rows[0]["conditions"] == rows[0]["support"] == []
    with pytest.raises(ValueError, match="invalid_sentence_reference"):
        initial_claim_evidence(article, dict(candidate, support=[0]), {})


def test_shared_explicit_positions_only():
    review = {
        "votes": {
            "A": {"note": "원문 문장 2~4, 문장 8"},
            "B": {"note": "원문 3·4, 문장 6"},
        }
    }
    assert common_mentions(review, 7) == {3, 4}


def test_sensitivity_ranks_both_support_and_counter_and_preserves_pool():
    from tools.article_study.condition_retrieval_probe import retrieval_choices

    def score(premise, hypothesis):
        assert hypothesis == "claim"
        if premise == "anchor distant":
            values = (0.05, 0.90, 0.05)
        elif premise == "near anchor":
            values = (0.60, 0.05, 0.35)
        else:
            values = (0.1, 0.1, 0.8)
        dist = dict(zip(("entailment", "contradiction", "neutral"), values))
        return {key: dist for key in ("ko", "cross", "baseline")}

    choices, diagnostics = retrieval_choices(
        "claim", ["near", "anchor", "distant"], {2}, {1}, 1, score
    )
    assert diagnostics["scored_positions"] == 2
    assert choices["screened_change"] == choices["full_near"] == {1}
    assert choices["full_change"] == {3}
