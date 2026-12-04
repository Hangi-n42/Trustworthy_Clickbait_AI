import json

import pytest

from clue import models


@pytest.mark.parametrize("profile", ("support_only", "roles", "minimal"))
def test_full_article_and_missing_part_use_the_same_fewshot_profile(profile):
    model = object.__new__(models.LocalModels)
    model.grouped_prompt, model.missing_prompt = models.extraction_prompts(profile)
    title = "은행은 창구를 열었다 그리고 증권사는 영업을 재개했다"
    article = {"title": title, "body": "은행은 창구를 열었다. 증권사는 영업을 재개하지 않았다."}
    first = {"part": 1, "support": [1], "counter": []}
    calls = []

    def answer(system, user, trace, limit, **shape):
        calls.append((system, user))
        if len(calls) == 1:
            return {"reason": "context", "links": [first]}
        return {"reason": "context", "support": [], "counter": [2]}

    model.generate_json = answer
    log = {}
    candidate = model.extract_repaired(article, log)
    assert [s for s, _ in calls] == [model.grouped_prompt, model.missing_prompt]
    assert calls[0][1]["원문"] == calls[1][1]["문장"]
    assert calls[1][1]["원제목"] == title and calls[1][1]["제목"] == "증권사는 영업을 재개했다"
    assert log["first_links"] == [first]
    assert (candidate["support"], candidate["counter"]) == ([1], [2])

    for system, grouped in ((model.grouped_prompt, True), (model.missing_prompt, False)):
        examples = [json.loads(line[3:]) for line in system.splitlines() if line.startswith("출력 ")]
        edges = [x["links"][0] if grouped else x for x in examples]
        assert bool(examples)
        assert any(e["counter"] for e in edges) == (profile != "support_only")
        assert any(not e["support"] and not e["counter"] for e in edges) == (profile != "support_only")
        assert any(len(e["support"]) == 2 for e in edges) == (profile == "minimal")


def test_reason_first_moves_only_the_top_level_example_key():
    source = models.extraction_prompts("roles")
    assert models.extraction_prompts("schema_roles") == source
    for before, after in zip(source, models.extraction_prompts("reason_first"), strict=True):
        examples = 0
        for a, b in zip(before.splitlines(), after.splitlines(), strict=True):
            if not a.startswith("출력 "):
                assert b == a
                continue
            fields = json.loads(a[3:])
            reason = fields.pop("reason")
            expected = {"reason": reason, **fields}
            assert b == "출력 " + json.dumps(expected, ensure_ascii=False, separators=(",", ":"))
            examples += 1
        assert examples == 4



@pytest.mark.parametrize("last_token,complete", [(27, True), (99, False)])
def test_schema_generation_holds_an_unterminated_object(last_token, complete):
    from contextlib import nullcontext
    from types import SimpleNamespace

    model = object.__new__(models.LocalModels)
    model.prompt = lambda *_: ("stored request", [11], SimpleNamespace(shape=(1, 1)))
    model.torch = SimpleNamespace(inference_mode=nullcontext, ones_like=lambda x: x)
    value = '{"links":[{"counter":[],"part":1,"support":[1]}],"reason":"context"}'
    model.tokenizer = SimpleNamespace(eos_token_id=27, decode=lambda *_args, **_kwargs: value)

    class Generated:
        def __getitem__(self, key):
            assert key == (0, slice(1, None))
            return [15, last_token]

    def generate(**kwargs):
        assert kwargs["max_new_tokens"] == 2
        assert kwargs.get("logits_processor") == expected_processor
        return Generated()

    def mask(parts, sentences, *, grouped):
        assert (parts, sentences, grouped) == (1, 1, True)
        return {"logits_processor": ["test"]}

    model.ax = SimpleNamespace(config=SimpleNamespace(max_position_embeddings=512),
                               generation_config=SimpleNamespace(eos_token_id=[27, 28]),
                               generate=generate)
    model.format_decoder = SimpleNamespace(generation_kwargs=mask)
    log = {}
    data = {"주장": [[1, "하나"]], "원문": [[1, "원문"]]}
    expected_processor = ["test"]
    if complete:
        assert model.generate_json("B", data, log, 2, grouped_parts=1, evidence_count=1)["reason"] == "context"
    else:
        with pytest.raises(ValueError, match="constrained_response_incomplete"):
            model.generate_json("B", data, log, 2, grouped_parts=1, evidence_count=1)
        assert log["raw"] == value
    assert log["format_complete"] is complete and log["ended_with_eos"] is complete
    assert log["generated_tokens"] == log["max_new_tokens"] == 2
    # The same model also answers private full-body condition and topic questions.
    expected_processor = None
    other = {}
    model.generate_json("independent task", [], other, 2)
    assert "format_complete" not in other


def test_baseline_and_unknown_selector_profiles():
    assert models.extraction_prompts("baseline") == (models.EXTRACT_PARTS, models.EXTRACT)
    with pytest.raises(ValueError, match="unknown_evidence_prompt_profile"):
        models.extraction_prompts("unrecognised")


def test_compact_prompt_shows_a_single_article_object_and_separate_flat_followup():
    grouped, flat = models.extraction_prompts("compact")
    examples = [[json.loads(line) for line in prompt.splitlines() if line.startswith("{")] for prompt in (grouped, flat)]
    assert [len(ex) for ex in examples] == [1, 1]
    article, missing = examples[0][0], examples[1][0]
    assert list(article) == ["reason", "links"]
    assert article["links"] == [
        {"part": 1, "support": [1, 3], "counter": []},
        {"part": 2, "support": [], "counter": [4]},
    ]
    assert missing == {"reason": "context", "support": [], "counter": [4]}


def test_confirmation_articles_keep_the_reference_outside_the_input():
    from tools.article_study.prepare_prompt_trial import confirmation_cases, contrasts

    fixtures = list(confirmation_cases())
    previous = {a["body"] for a, _ in contrasts()}
    assert len(fixtures) == len({a["body"] for a, _ in fixtures} - previous) == 16
    for article, ref in fixtures:
        assert set(article) == {"case_id", "title", "body", "version", "local_inference", "quotation"}
        assert ref["cohort"] == "confirmation" and ref["alternatives"]


def test_reason_definition_only_appends_the_same_guidance_on_both_requests():
    base = models.extraction_prompts("compact")
    variant = models.extraction_prompts("compact_reason")
    additions = [b.removeprefix(a) for a, b in zip(base, variant)]
    assert all(b.startswith(a) for a, b in zip(base, variant))
    assert additions[0] == additions[1] and "context=사건 경위" in additions[0]


def test_source_check_keeps_all_balanced_examples_and_adds_one_paired_example_only_in_g():
    baseline = models.extraction_prompts("roles")
    rules = models.extraction_prompts("source_check")
    example = models.extraction_prompts("source_example")
    for i in (0, 1):
        outputs = [[json.loads(line[3:]) for line in prompts[i].splitlines() if line.startswith("출력 ")]
                   for prompts in (baseline, rules, example)]
        assert outputs[0] == outputs[1] == outputs[2][:-1]
        last = outputs[2][-1]
        if i == 0:
            assert [e["support"] for e in last["links"]] == [[1, 3], []]
            assert last["links"][1]["counter"] == [4]
        else:
            assert last["support"] == [1, 3] and last["counter"] == []
