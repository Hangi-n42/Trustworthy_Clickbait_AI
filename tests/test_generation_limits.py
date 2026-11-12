"""Limit flags must block even superficially valid model JSON."""

import json

import pytest

from clue import context, inference
from clue.publication import decide_publication
from clue.records import read

CONFIG = {"revision": "a" * 40, "code_revision": "b" * 40}
KEY = "local-test-key-never-used-for-real-approval"


@pytest.mark.parametrize("flag,error", [
    ("output_budget_reached", "output_limit_reached"),
    ("output_time_limit_reached", "output_time_limit_reached"),
])
def test_generation_limit_does_not_seal_even_valid_json(
    article, candidate, tmp_path, monkeypatch, flag, error,
):
    def generate(_article, _messages, _config, record, *_args, **_kwargs):
        record[flag] = True
        return json.dumps(candidate)

    monkeypatch.setenv("CLUE_REVIEW_KEY", KEY)
    monkeypatch.setattr(inference, "generate_response", generate)
    outcome = inference.run_inference(article, CONFIG, tmp_path)
    assert outcome["status"] == "failed"
    assert outcome["errors"] == [error]
    assert not (tmp_path / "candidate.json").exists()
    assert (tmp_path / "raw_responses.jsonl").exists()


@pytest.mark.parametrize("flag", ["output_budget_reached", "output_time_limit_reached"])
def test_context_limit_receipt_blocks_publication(
    article, candidate, policy, tmp_path, monkeypatch, flag,
):
    calls = []

    def generate(_article, _messages, _config, record, *_args, **_kwargs):
        calls.append(record["stage"])
        record[flag] = True
        return json.dumps({"paragraph_id": "p1", "reason": "원문 확인", "status": "conflict"})

    monkeypatch.setattr(context, "generate_response", generate)
    out = tmp_path / "check"
    receipt = context.run_context_check(article, candidate, CONFIG, out, secret=KEY)
    assert receipt["status"] == "failed"
    assert receipt["error"] == "context_output_limit_reached"
    assert len(calls) == 1
    assert read(out / "check.json") == receipt
    policy["execution_mode"] = "natural"
    outcome = decide_publication(article, candidate, None, policy, secret=KEY, context_check=receipt)
    assert outcome["status"] == "held"
    assert "context_check_failed" in outcome["reasons"]
    assert "bundle" not in outcome
