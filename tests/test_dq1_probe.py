"""Regression controls for raw choice mass and exact, numbered source citations."""

import math

import pytest


def test_mass_uses_the_entire_vocabulary():
    torch = pytest.importorskip("torch")
    from clue.jax import score_choices

    # The unselected token has seven times the weight of each individual choice.
    result = score_choices(
        torch.tensor([0.0, 0.0, 0.0, math.log(7.0)]), {"A": 1, "B": 0, "C": 2}
    )
    assert result["probabilities"] == pytest.approx({"A": 0.1, "B": 0.1, "C": 0.1})
    assert result["choice_mass"] == pytest.approx(0.3)
    assert result["status"] == "format_error"


def test_exact_minimum_mass_is_accepted():
    torch = pytest.importorskip("torch")
    from clue.jax import score_choices

    result = score_choices(torch.zeros(6), {"A": 2, "B": 1, "C": 0})
    assert result["choice_mass"] == pytest.approx(0.5)
    assert result["status"] == "ok"


def test_probability_follows_the_token_id_assigned_to_each_letter():
    torch = pytest.importorskip("torch")
    from clue.jax import score_choices

    logits = torch.tensor([1.0, 4.0, 2.0, 3.0], dtype=torch.float64).log()
    result = score_choices(logits, {"A": 1, "B": 2, "C": 0})
    assert result["probabilities"] == pytest.approx({"A": 0.4, "B": 0.2, "C": 0.1})
    assert result["choice_mass"] == pytest.approx(0.7)


def test_nonfinite_choice_logit_cannot_be_written_as_a_good_result():
    torch = pytest.importorskip("torch")
    from clue.jax import score_choices

    with pytest.raises(ValueError, match="nonfinite_choice"):
        score_choices(torch.tensor([0.0, -math.inf, 0.0]), {"A": 0, "B": 1, "C": 2})


def test_answers_must_extend_the_actual_prompt_by_distinct_single_tokens():
    from clue.jax import contextual_choice_ids

    prefix = [9, 10]
    answers = {"A": [9, 10, 1], "B": [9, 10, 2], "C": [9, 10, 3]}
    assert contextual_choice_ids(prefix, answers) == {"A": 1, "B": 2, "C": 3}
    for invalid in ([9, 5, 1], [9, 10, 1, 2], [9, 10, 2]):
        with pytest.raises(ValueError):
            contextual_choice_ids(prefix, {**answers, "A": invalid})


def test_quote_uses_article_wide_numbers_and_exact_offsets(article):
    from clue.sentences import resolve_sentence

    first = "예상은 3.5%다.  “미정이다!”"
    second = "계약은  아직 검토 중이다."
    article["body"] = first + "\r\n" + second
    article["segments"] = [
        {"id": "p1", "start": 0, "end": len(first)},
        {"id": "p2", "start": len(first) + 2, "end": len(article["body"])},
    ]
    for number, expected, segment in [
        (1, "예상은 3.5%다.", "p1"),
        (2, "“미정이다!”", "p1"),
        (3, second, "p2"),
    ]:
        ref = resolve_sentence(article, number)
        assert (ref["sentence_id"], ref["segment_id"], ref["quote"]) == (
            number,
            segment,
            expected,
        )
        assert article["body"][ref["start"] : ref["end"]] == expected
    for missing in (0, 4, -1, True):
        with pytest.raises(ValueError, match="unknown_sentence_id"):
            resolve_sentence(article, missing)


def test_quotation_permission_is_checked_before_returning_text(article):
    from clue.sentences import resolve_sentence

    article["segments"][0]["end"] = len(article["body"])
    article["rights"]["quotation"] = None
    with pytest.raises(ValueError, match="quotation_not_permitted"):
        resolve_sentence(article, 1)


def test_evaluation_input_is_rejected_before_model_access(article, tmp_path):
    from clue.jax import run_dq1

    article["segments"][0]["end"] = len(article["body"])
    article["exposure"] = {"purpose": "evaluation", "reserved": True}
    with pytest.raises(ValueError, match="not_unreserved_development"):
        run_dq1(article, tmp_path / "probe")
