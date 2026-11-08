import pytest

from clue.publication import decide_publication
from clue.records import digest
from clue.review import make_review, sign

SECRET = "test-only-secret-32-characters-long"
CONTEXT = {x: True for x in ("subject", "scope", "negation", "conditions", "certainty")}


def approve(article, candidate, policy):
    return make_review(
        article,
        candidate,
        policy,
        account="tester",
        secret=SECRET,
        decision="approve",
        reason="원문 대조 완료",
        context=CONTEXT,
        now=1000,
    )


def test_valid_bundle(article, candidate, policy):
    review = approve(article, candidate, policy)
    result = decide_publication(
        article, candidate, review, policy, secret=SECRET, now=1001
    )
    assert result["status"] == "provided"
    assert result["bundle"]["citations"] == candidate["citations"]


@pytest.mark.parametrize("data_origin", ["permitted_dataset", "unconfirmed", None])
def test_control_mode_holds_non_synthetic_input_even_with_signed_approval(
    article, candidate, policy, data_origin
):
    review = approve(article, candidate, policy)
    if data_origin is None:
        del article["data_origin"]
    else:
        article["data_origin"] = data_origin
    # Recreate an approval the previous gate could issue for this input.
    review.pop("signature")
    review["article_hash"] = digest(article)
    review["signature"] = sign(review, SECRET)
    result = decide_publication(
        article, candidate, review, policy, secret=SECRET, now=1001
    )
    assert result["status"] == "held"
    assert result["reasons"] == ["invalid_control_origin"]
    assert "bundle" not in result
    with pytest.raises(ValueError, match="synthetic controls"):
        approve(article, candidate, policy)


@pytest.mark.parametrize(
    "change",
    [
        "missing",
        "forged",
        "body",
        "context",
        "candidate",
        "policy",
        "expired",
        "disabled",
        "scope",
        "unknown_context",
    ],
)
def test_gate_rejects_stale_or_forged(article, candidate, policy, change):
    review = approve(article, candidate, policy)
    if change == "missing":
        review = None
        candidate["approved"] = True
    if change == "forged":
        review["reason"] = "改"
    if change == "body":
        article["body"] += "추가"
    if change == "context":
        article["context_version"] = "c2"
    if change == "candidate":
        candidate["reason"] = "수정"
    if change == "policy":
        policy["approval_ttl_seconds"] = 601
    if change == "expired":
        review = make_review(
            article,
            candidate,
            policy,
            account="tester",
            secret=SECRET,
            decision="approve",
            reason="확인",
            context=CONTEXT,
            now=0,
        )
    if change == "disabled":
        policy["enabled"] = False
    if change == "scope":
        policy["case_ids"] = []
    if change == "unknown_context":
        review["context"]["scope"] = False
    result = decide_publication(
        article, candidate, review, policy, secret=SECRET, now=1001
    )
    assert result["status"] == "held"
    assert "bundle" not in result


def test_unauthorized_reviewer(article, candidate, policy):
    with pytest.raises(ValueError):
        make_review(
            article,
            candidate,
            policy,
            account="attacker",
            secret=SECRET,
            decision="approve",
            reason="x",
            context=CONTEXT,
        )


def test_reapproval_does_not_override_bad_quote(article, candidate, policy):
    candidate["citations"][0]["quote"] = "환각"
    with pytest.raises(ValueError):
        approve(article, candidate, policy)


def test_modified_version_needs_new_review(article, candidate, policy):
    old = approve(article, candidate, policy)
    candidate["analysis_version"] = 2
    assert (
        decide_publication(article, candidate, old, policy, secret=SECRET, now=1001)[
            "status"
        ]
        == "held"
    )
    assert (
        decide_publication(
            article,
            candidate,
            approve(article, candidate, policy),
            policy,
            secret=SECRET,
            now=1001,
        )["status"]
        == "provided"
    )
