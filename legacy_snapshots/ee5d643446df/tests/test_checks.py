import pytest

from clue.checks import check_evidence


def test_exact_evidence(article, candidate):
    assert check_evidence(article, candidate)["ok"]


@pytest.mark.parametrize(
    "change", ["quote", "position", "version", "field", "boolean_score", "null"]
)
def test_bad_evidence(article, candidate, change):
    if change == "quote":
        candidate["citations"][0]["quote"] = "없는 인용"
    if change == "position":
        candidate["citations"][0]["segment_id"] = "p999"
    if change == "version":
        candidate["body_version"] = "b2"
    if change == "field":
        del candidate["conditions"]
    if change == "boolean_score":
        candidate["scores"]["IG"] = True
    if change == "null":
        candidate["scores"]["HCI"] = None
    assert not check_evidence(article, candidate)["ok"]
