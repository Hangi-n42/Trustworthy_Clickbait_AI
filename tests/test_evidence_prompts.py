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

    def answer(system, user, trace, limit):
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
