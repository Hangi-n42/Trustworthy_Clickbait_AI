import pytest

from clue.contracts import combine_scores, normalize_candidate, validate_input


@pytest.mark.parametrize(
    "scores,label",
    [
        ([0, 0, 0], "non_clickbait"),
        ([0, 1, 0], "borderline"),
        ([2, 0, 0], "clickbait"),
        ([2, None, 0], "undetermined"),
    ],
)
def test_combination(scores, label):
    assert combine_scores(dict(zip(("IG", "SE", "HCI"), scores))) == label


@pytest.mark.parametrize(
    "field", ["body", "body_version", "context_version", "segments"]
)
def test_missing_input_is_rejected(article, field):
    del article[field]
    assert not validate_input(article)["ok"]


def test_no_labels_in_input(article):
    article["truth"] = 1
    assert not validate_input(article)["ok"]


def test_normalize_parse_failure_not_normal(article):
    assert normalize_candidate("not json", article)["value"] is None


def test_only_complete_json_fence_can_be_normalized(article, candidate):
    import json

    text = json.dumps(candidate)
    wrapped = normalize_candidate("```json\n" + text + "\n```", article)
    assert wrapped["ok"]
    assert wrapped["transforms"] == ["unwrap_json_fence"]
    assert not normalize_candidate("explanation\n" + text, article)["ok"]
    assert not normalize_candidate(text + "\nextra text", article)["ok"]


def test_unknown_context_rejected(article):
    article["display_context"]["status"] = "unknown"
    assert not validate_input(article)["ok"]


def test_synthetic_input_origin_is_explicit(article):
    article["segments"][0]["end"] = len(article["body"])
    article["data_origin"] = "synthetic"
    assert validate_input(article)["ok"]
    article["data_origin"] = "unknown-fake"
    assert not validate_input(article)["ok"]


def test_invalid_segment(article):
    article["segments"][0]["end"] = 999
    assert not validate_input(article)["ok"]
