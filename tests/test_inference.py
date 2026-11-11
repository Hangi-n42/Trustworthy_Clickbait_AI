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
    assert "exposure" not in payload


def test_invalid_input_does_not_load_model(tmp_path):
    result = run_inference({}, {}, tmp_path)
    assert result["status"] == "failed"
    assert result["stage"] == "input"
    assert (tmp_path / "run_manifest.json").exists()


@pytest.mark.parametrize("evaluation", [False, True])
@pytest.mark.parametrize(
    "label, scores, status, expected_errors",
    [
        ("undetermined", {"IG": None, "SE": 0, "HCI": 0}, "held", []),
        ("non_clickbait", {"IG": 0, "SE": 0, "HCI": 0}, "failed", ["missing_citations"]),
    ],
)
def test_infer_distinguishes_hold_from_missing_evidence_error(
    tmp_path, monkeypatch, capsys, article, candidate, label, scores, status,
    expected_errors, evaluation,
):
    import json
    import sys

    from clue import inference
    from clue.cli import main
    from clue.records import read, write

    candidate.update(
        scores=scores,
        clickbait_label=label,
        assessment_status="insufficient_information" if status == "held" else "assessable",
        citations=[],
    )
    monkeypatch.setattr(inference, "generate_response", lambda *args, **kwargs: json.dumps(candidate))
    monkeypatch.setenv("CLUE_REVIEW_KEY", "t" * 40)
    if evaluation:
        article["exposure"] = {"purpose": "evaluation", "reserved": True}
    write(tmp_path / "article.json", article)
    write(tmp_path / "config.json", {"revision": "a" * 40, "code_revision": "b" * 40})
    out = tmp_path / "run"
    monkeypatch.setattr(sys, "argv", [
        "clue", "infer", "--input", str(tmp_path / "article.json"),
        "--config", str(tmp_path / "config.json"), "--out", str(out),
        *(["--evaluation"] if evaluation else []),
    ])

    assert main() == (0 if status == "held" else 2)
    assert json.loads(capsys.readouterr().out)["status"] == status
    manifest = read(out / "run_manifest.json")
    assert manifest["evaluation"] is evaluation
    assert manifest["status"] == status and manifest["errors"] == expected_errors
    if status == "held":
        assert manifest["hold_reasons"] == ["undetermined"]
        assert read(out / "candidate.json")["citations"] == []
    else:
        assert not (out / "candidate.json").exists()


def test_generation_grammar_enforces_unique_keys_and_arrays():
    import json

    from clue.response_schemas import candidate_schema, field_probe_schema

    xgrammar = pytest.importorskip("xgrammar")
    compiler = xgrammar.GrammarCompiler(xgrammar.TokenizerInfo([b"a"]))

    def accepts(schema, response):
        grammar = compiler.compile_json_schema(json.dumps(schema))
        matcher = xgrammar.GrammarMatcher(grammar)
        return matcher.accept_string(response) and matcher.is_completed()

    candidate = (
        '{"scores":{"IG":0,"SE":null,"HCI":0},"assessment_status":"insufficient_information",'
        '"clickbait_label":"undetermined","title_claim":"확인 중","reason_codes":[],'
        '"reason":"본문의 근거가 부족하다","citations":[],"conditions":[],"limitations":["외부 미검증"]}'
    )
    schema = candidate_schema({"p1": "본문"})
    assert accepts(schema, candidate)
    assert not accepts(schema, candidate[:-1] + ',"reason_codes":[]}')
    assert not accepts(schema, candidate.replace('"HCI":0', '"CI":0'))
    assessable = candidate.replace('"SE":null', '"SE":0').replace(
        '"insufficient_information"', '"assessable"',
    ).replace('"undetermined"', '"non_clickbait"')
    assert not accepts(schema, assessable)
    with_evidence = assessable.replace('"citations":[]', '"citations":[{"segment_id":"p1","quote":"본문"}]')
    assert accepts(schema, with_evidence)

    field_schema = field_probe_schema(())
    field_response = '{"title_status":"supported","added_title_details":[],"condition_roles":{}}'
    assert accepts(field_schema, field_response)
    assert not accepts(field_schema, field_response.replace('"added_title_details":[]', '"added_title_details":"[]"'))


def test_candidate_grammar_binds_verbatim_quote_to_selected_paragraph():
    import json

    from clue.response_schemas import candidate_schema

    xgrammar = pytest.importorskip("xgrammar")
    paragraphs = {"p1": "가상기업은 안내문을 공개했다.", "p2": "연락 방법이 담겼다."}
    grammar = xgrammar.GrammarCompiler(xgrammar.TokenizerInfo([b"a"])).compile_json_schema(
        json.dumps(candidate_schema(paragraphs))
    )
    response = {
        "scores": {"IG": 0, "SE": 0, "HCI": 0},
        "assessment_status": "assessable", "clickbait_label": "non_clickbait",
        "title_claim": "가상기업은 안내문을 공개했다.", "reason_codes": [],
        "reason": "제목의 주장이 본문에 있다.",
        "citations": [{"segment_id": "p1", "quote": paragraphs["p1"]}],
        "conditions": [], "limitations": ["외부 사실성 미검증"],
    }

    def accepts():
        matcher = xgrammar.GrammarMatcher(grammar)
        return matcher.accept_string(json.dumps(response, ensure_ascii=False)) and matcher.is_completed()

    assert accepts()
    response["citations"][0]["quote"] = "가상 가상기업은 안내안내문을 공개했다."
    assert not accepts()
    response["citations"][0]["quote"] = paragraphs["p2"]
    assert not accepts()
    response["citations"][0]["segment_id"] = "p2"
    assert accepts()
