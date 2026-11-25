import sys

import pytest

from clue import cli, dq7
from clue.records import read, write


def test_cli_scores_source_as_premise_and_title_as_hypothesis(article, tmp_path, monkeypatch):
    article["segments"][0]["end"] = len(article["body"])
    packet = tmp_path / "input.json"
    out = tmp_path / "private"
    write(packet, article)

    def score(premise, hypothesis):
        assert (premise, hypothesis) == (article["body"], article["title"])
        return {
            "relation": "neutral",
            "probabilities": {"neutral": 0.8, "contradiction": 0.1, "entailment": 0.1},
        }

    monkeypatch.setattr(dq7, "score_pair", score)
    monkeypatch.setattr(
        sys, "argv",
        ["clue", "dq7", "--input", str(packet), "--sentence-id", "1", "--out", str(out)],
    )
    assert cli.main() == 0
    result = read(out / "result.json")
    assert result["status"] == "scored" and result["relation"] == "neutral"
    assert result["citation"]["quote"] == article["body"]
    assert result["title"] == article["title"]
    assert result["model_revision"] == dq7.REVISION
    original = (out / "result.json").read_bytes()
    assert cli.main() == 2
    assert (out / "result.json").read_bytes() == original


@pytest.mark.parametrize("reason", ["unknown_sentence_id", "quotation_not_permitted", "not_unreserved_development"])
def test_invalid_input_never_calls_model(article, tmp_path, monkeypatch, reason):
    article["segments"][0]["end"] = len(article["body"])
    if reason == "quotation_not_permitted":
        article["rights"]["quotation"] = None
    if reason == "not_unreserved_development":
        article["exposure"] = {"purpose": "evaluation", "reserved": True}
    monkeypatch.setattr(dq7, "score_pair", lambda *_: pytest.fail("model reached"))
    out = tmp_path / "out"
    result = dq7.run_dq7(article, 99 if reason == "unknown_sentence_id" else 1, out)
    assert result["status"] == "held" and reason in result["reasons"]
    assert "probabilities" not in result and "citation" not in result


def test_model_failure_is_preserved_without_prediction(article, tmp_path, monkeypatch):
    article["segments"][0]["end"] = len(article["body"])

    def unavailable(*_):
        raise OSError("local weights missing")

    monkeypatch.setattr(dq7, "score_pair", unavailable)
    out = tmp_path / "out"
    result = dq7.run_dq7(article, 1, out)
    assert read(out / "result.json") == result
    assert result["status"] == "failed" and result["error_type"] == "OSError"
    assert "relation" not in result
