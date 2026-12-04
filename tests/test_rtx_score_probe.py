from collections import Counter
from copy import deepcopy

from clue.citation import fixed_record
from clue.core import validate_candidate
from tools.article_study.rtx_score_probe import (
    MODELS,
    failure_pattern,
    joined_control,
    single_model_control,
)


def neutral(*_):
    return {
        model: dict(entailment=0.04, contradiction=0.04, neutral=0.92)
        for model in MODELS
    }


def test_baseline_vote_and_korean_neutral_veto_can_coexist():
    scores = neutral()
    assert failure_pattern(scores, "counter") == "baseline_not_target+both_neutral"
    scores["baseline"] = dict(entailment=0.02, contradiction=0.96, neutral=0.02)
    assert failure_pattern(scores, "counter") == "both_neutral"


def test_intervention_does_not_modify_the_original_votes():
    article = dict(
        case_id="fixture",
        version="1",
        title="사업 계획",
        body="계획. 검토.",
        local_inference=True,
        quotation=False,
    )
    candidate = dict(
        claim=article["title"], reason="context", support=[], counter=[1, 2]
    )
    record = fixed_record(article, candidate, neutral)
    original = deepcopy(record)
    assert (
        single_model_control(
            article,
            candidate,
            record,
            validate_candidate(article, candidate),
            "baseline",
        )
        == "unsupported_title_part"
    )
    assert record == original


def test_joint_probe_preserves_source_order_and_counts_budget_failure_separately():
    quotes = [
        dict(id=2, text="둘.", kind="counter"),
        dict(id=1, text="하나.", kind="counter"),
    ]

    def score(premise, claim):
        assert premise == "하나. 둘."
        raise ValueError("citation_pair_too_long")

    stats = Counter()
    joined_control({"title": "시험"}, quotes, [(False, False)] * 2, score, stats)
    assert stats == {"not_run_length": 1}
