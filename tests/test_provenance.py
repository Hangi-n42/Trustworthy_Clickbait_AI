import copy

import pytest

from clue.provenance import revise_candidate, seal_candidate, verify_provenance
from clue.publication import decide_publication
from clue.review import make_review

KEY = "s" * 40


def test_natural_requires_host_receipt(article, candidate):
    candidate["origin"] = "natural_ax_output"
    assert not verify_provenance(article, candidate, KEY)
    sealed = seal_candidate(article, candidate, KEY, raw_hash="r" * 64)
    assert verify_provenance(article, sealed, KEY)
    sealed["reason"] = "changed without revision"
    assert not verify_provenance(article, sealed, KEY)


def test_revision_increments_and_binds_parent(article, candidate):
    candidate["origin"] = "natural_ax_output"
    original = seal_candidate(article, candidate, KEY, raw_hash="r" * 64)
    revised = revise_candidate(article, original, {"reason": "new explanation"}, KEY)
    assert revised["analysis_version"] == 2
    assert verify_provenance(article, revised, KEY)
    assert original["analysis_version"] == 1


def test_natural_mode_rejects_synthetic(article, candidate, policy):
    policy["execution_mode"] = "natural"
    with pytest.raises(ValueError):
        make_review(
            article,
            candidate,
            policy,
            account="tester",
            secret=KEY,
            decision="approve",
            reason="checked",
            context={
                k: True
                for k in ["subject", "scope", "negation", "conditions", "certainty"]
            },
        )


def test_string_scope_cannot_match_substring(article, candidate, policy):
    policy["case_ids"] = "not-synthetic-1-not-allowed"
    assert (
        decide_publication(article, candidate, None, policy, secret=KEY)["status"]
        == "held"
    )


def test_bad_reviewers_cannot_crash_gate(article, candidate, policy):
    policy["reviewers"] = []
    assert (
        decide_publication(article, candidate, None, policy, secret=KEY)["status"]
        == "held"
    )


def test_natural_receipt_and_revised_candidate_need_fresh_approval(
    article, candidate, policy, monkeypatch, tmp_path
):
    policy["execution_mode"] = "natural"
    candidate["origin"] = "natural_ax_output"
    sealed = seal_candidate(article, candidate, KEY, raw_hash="r" * 64)
    context = {
        k: True for k in ["subject", "scope", "negation", "conditions", "certainty"]
    }
    import json

    from clue import context as checker

    config = {"revision": "a" * 40, "code_revision": "b" * 40}
    match = {"status": "match", "locations": ["p1"], "reason": "원문 대조"}
    def fake_generate(_article, messages, *_args, **_kwargs):
        if messages[0]["content"] == checker.PROBE_PROMPT:
            return json.dumps({"status": "conflict", "paragraph_id": article["segments"][0]["id"], "reason": "원문 대조"})
        if messages[0]["content"] == checker.FIELD_PROMPT:
            return json.dumps({
                "title_status": "supported",
                "added_title_details": [],
                "condition_roles": {"c1": "constraint"},
            })
        if messages[0]["content"] == checker.BACKGROUND_PROMPT:
            return json.dumps({"background_condition_ids": [], "added_title_details": [], "uncertain": False})
        if messages[0]["content"] == checker.CITATION_PROMPT:
            return json.dumps({"reason": "인용 대조", "status": "supported"})
        return json.dumps({
            **dict.fromkeys(checker.CHECKS, match),
            "title_claim": {**match, "locations": ["title"]},
        })

    monkeypatch.setattr(checker, "generate_response", fake_generate)
    receipt = checker.run_context_check(article, sealed, config, tmp_path / "original", secret=KEY)
    review = make_review(
        article, sealed, policy, account="tester", secret=KEY, decision="approve",
        reason="checked", context=context, context_check=receipt,
    )
    assert decide_publication(
        article, sealed, review, policy, secret=KEY, context_check=receipt
    )["status"] == "provided"
    edited = copy.deepcopy(sealed)
    edited["reason"] = "manual change same version"
    with pytest.raises(ValueError):
        make_review(
            article,
            edited,
            policy,
            account="tester",
            secret=KEY,
            decision="approve",
            reason="checked",
            context=context,
        )
    revised = revise_candidate(article, sealed, {"reason": "new version"}, KEY)
    result = decide_publication(
        article, revised, review, policy, secret=KEY, context_check=receipt
    )
    assert result["status"] == "held" and "context_check_stale" in result["reasons"]
