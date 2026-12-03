from types import SimpleNamespace
import pytest
from clue.core import digest
from clue.topic_review import topic_review


@pytest.fixture
def sample(monkeypatch):
    import clue.topic_review as t

    a = dict(
        case_id="item",
        version="v1",
        title="제목 사건",
        body="본문 사건이다. 두 번째 설명이다.",
        local_inference=True,
        quotation=False,
    )
    result = dict(
        case_id="item",
        article_hash=digest(a),
        fingerprint="model",
        errors={},
        preview=None,
    )
    monkeypatch.setattr(t, "signals", lambda r, c: {})
    monkeypatch.setattr(t, "route", lambda s, th: "review")
    votes = []

    def generate(prompt, user, trace, limit):
        assert a["title"] not in str(user)
        return dict(event="본문 사건", ids=[1])

    def vote(prompt, content, reverse):
        votes.append((content, reverse))
        return dict(mass=0.99, distortion_log_odds=4)

    m = SimpleNamespace(
        tokenizer=SimpleNamespace(all_special_tokens=[]),
        fingerprint="model",
        generate_json=generate,
        article_judge=SimpleNamespace(vote_fields=vote),
    )
    return a, result, dict(fingerprint="model", thresholds={}), m, votes


def test_shadow_only_and_reverse_votes(sample):
    a, r, c, m, v = sample
    row = topic_review(a, r, c, m)
    assert row["status"] == "needs_human_review" and row["public"] is False
    assert "body_event" not in row["card"]
    assert all("요약" not in material for material, _ in v)
    assert row["card"]["representative_ids"] == [1] and r["preview"] is None
    assert [reverse for _, reverse in v] == [False, True, False, True]
    assert all(a["body"] in material for material, _ in v)


def test_stale_or_unpermitted(sample):
    a, r, c, m, _ = sample
    with pytest.raises(ValueError, match="article_version_mismatch"):
        topic_review(dict(a, body="달라짐"), r, c, m)
    a = dict(a, local_inference=False)
    assert (
        topic_review(a, dict(r, article_hash=digest(a)), c, m)["reason"]
        == "input_unavailable"
    )


def test_holds_and_existing_route(sample):
    a, r, c, m, _ = sample
    assert (
        topic_review(a, dict(r, preview={"valid": True}), c, m)["reason"]
        == "existing_preview"
    )
    assert (
        topic_review(a, dict(r, evidence_skipped=True), c, m)["reason"]
        == "policy_no_preview"
    )
    m.article_judge.vote_fields = lambda *args: dict(mass=0.99, distortion_log_odds=-5)
    assert topic_review(a, r, c, m)["reason"] == "connection_possible_or_uncertain"
    m.generate_json = lambda *args: dict(event="사건", ids=[3])
    assert topic_review(a, r, c, m)["reason"] == "body_quote_position"


@pytest.mark.parametrize(
    "first,relation,quote,source,expected",
    [
        ("별개", "별개", "적합", "확인", "수용"),
        ("연결", "연결", "적합", "확인", "보류"),
        ("별개", "불명", "적합", "확인", "보류"),
        ("연결", "별개", "부적합", "확인", "보류"),
        ("별개", "별개", "적합", "미확인", "보류"),
    ],
)
def test_review_opens_explanation_after_lock_and_never_releases(
    sample, tmp_path, first, relation, quote, source, expected
):
    import importlib.util
    from pathlib import Path
    from clue.core import read_json

    module = (
        Path(__file__).resolve().parents[1] / "tools/article_study/topic_review_card.py"
    )
    spec = importlib.util.spec_from_file_location("topic_review_card", module)
    card = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(card)
    a, r, c, m, _ = sample
    result = topic_review(a, r, c, m)
    with pytest.raises(ValueError, match="generated_summary_not_adopted"):
        card.review(a, topic_review(a, r, c, m, extractive=False), tmp_path)
    responses = iter(
        [first, source, relation, quote]
        + (["변경 근거"] if first != relation else [])
        + ["두 사건과 문장 위치 확인"]
    )

    def show(text):
        if text == result["card"]["notice"]:
            assert len(list(tmp_path.glob("*/blind.json"))) == 1

    out = card.review(a, result, tmp_path, lambda _: next(responses), show)
    decision = read_json(out / "decision.json")
    assert decision["public"] is False and decision["decision"] == expected
    assert (
        decision["final_relation"] == relation
        and decision["representative_quote"] == quote
    )
    assert read_json(out / "blind.json")["decision"] == first
    assert bool(decision["changed_reason"]) == (first != relation)
    with pytest.raises(FileExistsError):
        card.review(a, result, tmp_path, lambda _: next(responses), show)


@pytest.mark.parametrize("extractive", [False, True])
def test_witness_question_and_material_match_mode_in_both_orders(sample, extractive):
    import json
    from clue.topic_review import QUOTE_CHOICES, EXTRACTIVE_CHOICES

    a, r, c, m, _ = sample
    calls = []

    def vote(prompt, content, reverse):
        calls.append((prompt, json.loads(content), reverse))
        return dict(mass=1.0, distortion_log_odds=5)

    m.article_judge.vote_fields = vote
    row = topic_review(a, r, c, m, extractive=extractive)
    assert row["status"] == "needs_human_review"
    choices = EXTRACTIVE_CHOICES if extractive else QUOTE_CHOICES
    for prompt, content, reverse in calls[-2:]:
        first, second = choices[::-1] if reverse else choices
        assert f"A: {first}\nB: {second}" in prompt
        assert ("요약" in prompt) == ("요약" in content) == (not extractive)


def test_unattributable_removed_and_remaining_set_actually_rechecked(sample):
    a, r, c, m, calls = sample
    a = dict(a, body="그는 “시행할 계획”이라고 말했다. 회사는 투자 계획을 공시했다.")
    m.generate_json = lambda *args: {"event": "계획", "ids": [1, 2]}
    row = topic_review(a, dict(r, article_hash=digest(a)), c, m)
    assert row["public"] is False and row["card"]["representative_ids"] == [2]
    import json

    for material, _ in calls[-2:]:
        assert json.loads(material)["인용"] == [
            {"본문 서술": "회사는 투자 계획을 공시했다."}
        ]
    m.generate_json = lambda *args: {"event": "계획", "ids": [1]}
    calls.clear()
    held = topic_review(a, dict(r, article_hash=digest(a)), c, m)
    assert (
        held["reason"] == "no_attributable_excerpt"
        and "card" not in held
        and len(calls) == 2
    )


def test_card_refuses_spliced_speaker_and_legacy_before_render(sample, tmp_path):
    import importlib.util
    from pathlib import Path

    a, r, c, m, _ = sample
    a = dict(a, body="은행 관계자는 “아직 검토 중”이라고 말했다.")
    row = topic_review(a, dict(r, article_hash=digest(a)), c, m)
    path = (
        Path(__file__).resolve().parents[1] / "tools/article_study/topic_review_card.py"
    )
    spec = importlib.util.spec_from_file_location("review_card", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    row["card"]["excerpts"][0]["speaker_end"] += 1
    with pytest.raises(ValueError, match="attribution"):
        mod.review(a, row, tmp_path)
    del row["card"]["excerpts"]
    with pytest.raises(ValueError, match="attribution"):
        mod.review(a, row, tmp_path)
    assert not list(tmp_path.iterdir())


def test_valid_but_unchecked_replacement_is_not_rendered(sample, tmp_path):
    import importlib.util
    from pathlib import Path
    from clue.attribution import select_excerpts
    from clue.core import sentences

    a, r, c, m, _ = sample
    row = topic_review(a, r, c, m)
    row["card"].update(
        representative_ids=[2],
        excerpts=select_excerpts(a["body"], sentences(a["body"]), [2]),
    )
    path = (
        Path(__file__).resolve().parents[1] / "tools/article_study/topic_review_card.py"
    )
    spec = importlib.util.spec_from_file_location("review_card", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with pytest.raises(ValueError, match="witness_input_changed"):
        mod.review(a, row, tmp_path)
    assert not list(tmp_path.iterdir())
