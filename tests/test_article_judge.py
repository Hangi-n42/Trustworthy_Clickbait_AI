from math import log
from types import SimpleNamespace

import pytest

from clue import models
from clue.article_judge import ArticleJudge, combine
from clue.citation import parts_of
from clue.policy import initial_crt, route, signals


def vote(log_odds, mass=0.99):
    return dict(distortion_log_odds=log_odds, mass=mass)


def test_balanced_score_preserves_agreement_and_cancels_position_bias():
    assert combine([vote(log(3)), vote(log(3))]) == pytest.approx(0.75)
    assert combine([vote(log(3)), vote(-log(3))]) == pytest.approx(0.5)
    for mass in (0.1, float("nan"), 2):
        with pytest.raises(ValueError, match="format_mass"):
            combine([vote(2), vote(-2, mass)])


def test_invalid_second_vote_keeps_trace_and_triggers_review():
    judge = object.__new__(ArticleJudge)
    judge.key = "test"
    judge.vote = lambda article, swapped=False: vote(2, 0.2 if swapped else 0.99)
    alt = judge.score({}, "balanced")
    assert alt["raw"] is None and len(alt["votes"]) == 2
    assert alt["reason"] == "article_judge_format_mass"
    crt = initial_crt()
    crt.update(fingerprint="test", calibration={"ax": [1, 0], "alt": [1, 0]})
    result = {
        "scores": {q: {"score": 0.01} for q in models.QUESTIONS},
        "alt": alt,
        "fingerprint": "test",
    }
    s = signals(result, crt)
    assert "TRG-11" in s["flags"] and route(s, crt["thresholds"]) == "review"


def test_complete_input_rejects_missing_rights_before_tokenization():
    judge = object.__new__(ArticleJudge)
    with pytest.raises(ValueError, match="local_rights"):
        judge.vote({"local_inference": False, "body": "원문"})


def test_submission_profile_resolves_complete_model_pair(monkeypatch, tmp_path):
    monkeypatch.setattr(
        models, "LocalModels", lambda *args, citation_version, evidence_profile=None: (args, citation_version)
    )
    args = SimpleNamespace(
        ax_dir=tmp_path / "ax",
        nli_dir=tmp_path / "nli",
        device="cuda",
        legacy_sentence_judge=False,
        citation_nli_dir=None,
        article_judge_dir=None,
    )
    result, version = models.configured_models(args)
    assert version == models.VERSION
    assert result[-2:] == (tmp_path / "citation", tmp_path / "article")
    args.legacy_sentence_judge = True
    args.citation_version = "r10"
    result, version = models.configured_models(args)
    assert len(result) == 4 and version == models.CITATION_PROFILES["r10"]


def test_claim_nominations_keep_both_roles_and_reject_invented_links():
    article = {
        "title": "거래소가 지침을 개정했다 그리고 은행이 수수료를 면제했다",
        "body": "거래소가 지침을 개정했다. 은행은 수수료를 면제하지 않았다.",
    }
    parts = parts_of(article["title"])
    links = [
        dict(part=1, support=[1], counter=[]),
        dict(part=2, support=[], counter=[2]),
    ]

    def check(ls):
        return models.linked_candidate(article, parts, dict(reason="scope", links=ls))

    assert check(links) == dict(
        claim=article["title"], reason="scope", support=[1], counter=[2]
    )
    for bad in (
        links[:1],
        links[::-1],
        [links[0], dict(links[1], counter=[True])],
        [links[0], dict(links[1], counter=[3])],
        [links[0], dict(links[1], counter=[1])],
    ):
        with pytest.raises(ValueError):
            check(bad)


@pytest.mark.parametrize(
    ("claim", "quote", "role", "allowed"),
    [
        (
            "발행사는 전환사채를 발행했다",
            "다른업체는 전환사채를 발행했다.",
            "counter",
            False,
        ),
        (
            "발행사는 전환사채를 발행했다",
            "발행사는 전환사채를 발행하지 않았다.",
            "counter",
            True,
        ),
        (
            "항공사는 매출 증가를 발표했다",
            "분석가는 매출이 증가할 것으로 전망했다.",
            "support",
            False,
        ),
        (
            "항공사는 매출 증가를 전망했다",
            "항공사는 매출 증가를 전망했다.",
            "support",
            True,
        ),
    ],
)
def test_publication_role_checks(claim, quote, role, allowed):
    from clue.citation_roles import role_gap

    assert (role_gap(claim, quote, role) is None) == allowed


def test_counter_must_refer_to_the_same_event_despite_shared_issuer_and_negation():
    from clue.citation_roles import role_gap

    assert (
        role_gap(
            "공단은 채권을 발행했다", "공단은 사무실을 이전하지 않았다.", "counter"
        )
        == "counter_object_unconfirmed"
    )
    assert (
        role_gap("분기 매출 증가 전망", "분기 매출 증가를 전망했다.", "support") is None
    )


def test_individual_claim_extraction_keeps_full_context_and_each_raw_response():
    m = object.__new__(models.LocalModels)
    article = {
        "title": "거래소가 지침을 개정했다 그리고 은행이 금리를 내렸다",
        "body": "거래소는 지침을 개정했다. 은행은 금리를 내리지 않았다.",
    }
    requests = []

    def generate(prompt, payload, trace, limit, **shape):
        requests.append(payload)
        trace["raw"] = "saved"
        n = len(requests)
        return {
            "reason": "scope",
            "support": [1] if n == 1 else [],
            "counter": [2] if n == 2 else [],
        }

    m.generate_json = generate
    trace = {}
    candidate = m.extract_each(article, trace)
    assert candidate["support"] == [1] and candidate["counter"] == [2]
    assert all(
        len(r["본문"]) == 2 and r["원제목"] == article["title"] for r in requests
    )
    assert [r["확인할 주장"] for r in requests] == [
        part["claim"] for part in parts_of(article["title"])
    ]
    assert [r["raw"] for r in trace["requests"]] == ["saved", "saved"]


def test_article_over_limit_is_held_with_the_full_tail_still_in_the_prompt():
    j = object.__new__(ArticleJudge)
    seen = []
    j.tok = SimpleNamespace(
        all_special_tokens=[],
        apply_chat_template=lambda messages, **kw: seen.append(messages) or "prompt",
        encode=lambda *args, **kw: [4] * 9,
    )
    j.model = SimpleNamespace(config=SimpleNamespace(max_position_embeddings=9))
    with pytest.raises(ValueError, match="full_input_exceeds_budget"):
        j.vote(
            {
                "title": "철도 계약",
                "body": "먼저 심의했다.\n마지막에 부결됐다.",
                "local_inference": True,
            }
        )
    assert "마지막에 부결됐다." in seen[0][1]["content"]


def test_implicit_counter_needs_a_source_event_even_with_three_high_scores():
    from clue.citation_roles import checked_role

    good = {
        k: {"contradiction": 0.93, "neutral": 0.04, "entailment": 0.03}
        for k in ("ko", "cross", "baseline")
    }
    assert (
        checked_role(
            "공단은 채권을 발행했다",
            "공단은 해당 거래를 무조건 보류했다.",
            "counter",
            good,
        )
        == "counter_event_unconfirmed"
    )
    assert (
        checked_role(
            "공단은 채권을 발행했다", "다른회사는 채권을 발행했다.", "counter", good
        )
        == "counter_actor_unconfirmed"
    )
    good["ko"] = {"contradiction": 0.89, "neutral": 0.06, "entailment": 0.05}
    assert checked_role(
        "공단은 채권을 발행했다", "공단은 해당 거래를 무조건 보류했다.", "counter", good
    )
    assert (
        checked_role(
            "공단은 채권을 발행했다", "공단은 채권을 발행했다.", "support", good
        )
        == "independent_support_unconfirmed"
    )


def test_missing_claim_asked_separately_preserves_first_nominations_and_counter():
    model = object.__new__(models.LocalModels)
    article = {
        "title": "두 사건",
        "body": "채권이 발행됐다. 후속 보도가 나왔다. 관련 공고가 붙었다. 배당은 미정이다.",
    }
    parts = [{"claim": "채권 발행"}, {"claim": "배당 확정"}]
    first = {
        "reason": "scope",
        "links": [{"part": 1, "support": [1, 2, 3], "counter": []}],
    }
    model.grouped_proposal = lambda a, l: (parts, first)
    calls = []

    def answer(prompt, payload, log, n, **shape):
        calls.append(payload)
        assert prompt == models.EXTRACT
        return {"reason": "certainty", "support": [], "counter": [4]}

    model.generate_json = answer
    trace = {}
    c = model.extract_repaired(article, trace)
    assert c["support"] == [1, 2, 3] and c["counter"] == [4]
    assert trace["first_links"] == first["links"] and len(trace["links"]) == 2
    assert [v["제목"] for v in calls] == ["배당 확정"]
    assert len(calls[0]["문장"]) == 4 and calls[0]["원제목"] == article["title"]
    first["links"].append({"part": 2, "support": [4], "counter": [1]})
    with pytest.raises(ValueError, match="claim_links_role_conflict"):
        model.extract_repaired(article, {})
    first["links"][1] = {"part": 1, "support": [], "counter": []}
    with pytest.raises(ValueError, match="claim_links_part_order"):
        model.extract_repaired(article, {})
