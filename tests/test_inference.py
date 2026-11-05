import pytest

from clue.inference import (
    build_model_payload,
    ensure_token_budget,
    run_inference,
    validate_runtime_config,
)


def test_pinned_config_rejects_branch_and_invalid_precision():
    config = {
        "revision": "a" * 40,
        "code_revision": "b" * 40,
        "precision": "4bit",
        "max_new_tokens": 1024,
    }
    validate_runtime_config(config)
    with pytest.raises(ValueError):
        validate_runtime_config({**config, "revision": "main"})
    with pytest.raises(ValueError):
        validate_runtime_config({**config, "precision": "8bit"})
    with pytest.raises(ValueError):
        validate_runtime_config({**config, "max_new_tokens": True})
    with pytest.raises(ValueError):
        validate_runtime_config({**config, "double_quant": "yes"})
    with pytest.raises(ValueError):
        validate_runtime_config({**config, "max_generation_seconds": 0})
    with pytest.raises(ValueError):
        validate_runtime_config({**config, "placement": "invalid"})


def test_full_input_and_generation_budget_never_silently_truncate():
    ensure_token_budget(15360, 1024)
    with pytest.raises(ValueError):
        ensure_token_budget(15361, 1024)


def test_prompt_segments_preserve_entire_body_and_exact_locations(article):
    article["body"] = "\n첫 문단.\r\n\n끝 조건.\n"
    article["segments"] = [
        {"id": "p1", "start": 1, "end": 6},
        {"id": "p2", "start": 9, "end": 14},
    ]
    payload = build_model_payload(article)
    spans = payload["full_body_segments"]
    restored = (
        "".join(s["separator_before"] + s["text"] for s in spans)
        + payload["body_suffix"]
    )
    assert restored == article["body"]
    for span in spans:
        assert article["body"][span["start"] : span["end"]] == span["text"]
    assert payload["title"] == article["title"]
    assert "body" not in payload


def test_invalid_input_does_not_load_model(tmp_path):
    result = run_inference({}, {}, tmp_path)
    assert result["status"] == "failed"
    assert result["stage"] == "input"
    assert (tmp_path / "run_manifest.json").exists()
