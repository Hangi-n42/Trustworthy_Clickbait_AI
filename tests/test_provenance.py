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
    article, candidate, policy
):
    policy["execution_mode"] = "natural"
    candidate["origin"] = "natural_ax_output"
    sealed = seal_candidate(article, candidate, KEY, raw_hash="r" * 64)
    context = {
        k: True for k in ["subject", "scope", "negation", "conditions", "certainty"]
    }
    review = make_review(
        article,
        sealed,
        policy,
        account="tester",
        secret=KEY,
        decision="approve",
        reason="checked",
        context=context,
    )
    assert (
        decide_publication(article, sealed, review, policy, secret=KEY)["status"]
        == "provided"
    )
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
    assert (
        decide_publication(article, revised, review, policy, secret=KEY)["status"]
        == "held"
    )
