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
