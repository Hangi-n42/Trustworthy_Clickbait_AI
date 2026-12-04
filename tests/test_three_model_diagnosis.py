from array import array
from contextlib import nullcontext
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from clue.core import canonical, rows
from clue.models import CHOICE_SYSTEMS, QUESTIONS
from tools.article_study.three_model_diagnosis import StudyModel, run_articles


@pytest.mark.parametrize(("overrides", "error"), [
    ({"local_inference": "false"}, "invalid_rights"),
    ({"quotation": 1}, "invalid_rights"),
    ({"local_inference": False}, "unauthorized model input"),
])
def test_rejects_entire_input_before_article_processing(tmp_path, overrides, error):
    model = Mock()
    allowed = dict(case_id="allowed", title="제목", body="본문", version="v1",
                   local_inference=True, quotation=False)
    restricted = dict(allowed, case_id="invalid", **overrides)
    path = tmp_path / "articles.jsonl"
    path.write_text("\n".join(map(canonical, (allowed, restricted))) + "\n")
    with pytest.raises(ValueError, match=error):
        run_articles(model, path, tmp_path)
    model.encode_prompt.assert_not_called()
    model.choice.assert_not_called()
    model.extract_repaired.assert_not_called()
    assert not (tmp_path / "raw.jsonl").exists()


@pytest.mark.parametrize("body_length, choice_fits", [(330, True), (900, False)])
def test_longest_article_records_each_stage_then_processes_short_article(tmp_path, body_length, choice_fits):
    # Exercise the real grouping, length checks, first response and batch writer without model weights.
    model = object.__new__(StudyModel)
    model.name, model.device, model.grouped_prompt = "ax", "cpu", "검사 " * 140
    model.format_decoder = SimpleNamespace(generation_kwargs=lambda *args, **kw: {})
    model.ax = Mock()
    model.ax.config.max_position_embeddings = 750
    model.ax.generation_config.eos_token_id = 0
    proposal = {"links":[{"part":1, "support":[1], "counter":[]}], "reason":"context"}
    generated = MagicMock()
    generated.__getitem__.return_value = array("i", [1,0])
    model.ax.generate.return_value = generated
    model.torch = SimpleNamespace(
        cuda=Mock(max_memory_allocated=lambda:0, max_memory_reserved=lambda:0),
        inference_mode=nullcontext, tensor=lambda seq,device: SimpleNamespace(shape=(1,len(seq[0]))),
        ones_like=lambda tensor: tensor,
    )
    model.tokenizer = SimpleNamespace(
        eos_token_id=0,
        apply_chat_template=lambda msgs, **kw: "\n".join(m["content"] for m in msgs),
        encode=lambda text, **kw: list(text), decode=lambda ids, **kw: canonical(proposal),
    )

    def choice(article, q):
        user = f"[제목]\n{article['title']}\n\n[본문]\n{article['body']}\n\n[질문]\n{QUESTIONS[q]}"
        model.prompt(CHOICE_SYSTEMS[q], user)
        return {"logits":[1,0], "score":0.25}

    model.choice = choice
    article = dict(case_id="short", title="기업이 채권을 발행했다", body="기업이 채권을 발행했다.",
                   local_inference=True, quotation=False, version="v1")
    long = dict(article, case_id="long", body="가" * body_length + ".")
    path = tmp_path/"articles.jsonl"
    path.write_text("\n".join(map(canonical,(article,long)))+"\n")
    run_articles(model, path, tmp_path)
    first, second = rows(tmp_path/"raw.jsonl")
    assert [first["id"],second["id"]] == ["long","short"]
    assert first["grouped_prompt_tokens"] > model.ax.config.max_position_embeddings - 110
    assert first["first_candidate"] is first["final_candidate"] is None
    assert first["first_error"] == first["final_error"] == first["trace"]["request_error"] == "full_input_exceeds_budget"
    assert (first["dq1"] is not None) == choice_fits
    if not choice_fits:
        assert first["dq1_error"] == "full_input_exceeds_budget"
    assert second["dq1"]["score"] == 0.25 and second["trace"]["format_complete"]
    assert second["proposal"] == proposal and second["first_candidate"] == second["final_candidate"]
    longest = json.loads((tmp_path/"longest.json").read_text())
    assert longest["id"] == "long" and not longest["complete_json"] and longest["p1_valid"] == choice_fits
