import json

import pytest

from clue import context as checker
from clue.checks import check_evidence
from clue.provenance import seal_candidate, signature
from clue.publication import decide_publication
from clue.records import digest, read
from clue.review import CONTEXT_KEYS, make_review, sign

KEY = "test-only-context-key-at-least-32-characters"
CONFIG = {"revision": "a" * 40, "code_revision": "b" * 40}


@pytest.fixture
def context_receipt(monkeypatch, tmp_path):
    def check(article, candidate, *, status="match", missing=False, bad_location=False,
              source_status=None, field_detail=None, condition_roles=None, background_ids=None,
              earlier_condition_status=None, out="context"):
        def fake_generate(_article, messages, _config, _record, _request_path, _session):
            payload = json.loads(messages[1]["content"])
            if messages[0]["content"] in (checker.FIELD_PROMPT, checker.ROLE_PROMPT):
                assert payload == {
                    "headline": article["title"],
                    "draft_title_claim": candidate["title_claim"],
                    "draft_conditions": {
                        f"c{index}": text for index, text in enumerate(candidate["conditions"], 1)
                    },
                }
                if messages[0]["content"] == checker.ROLE_PROMPT:
                    roles = (
                        condition_roles if condition_roles is not None
                        else dict.fromkeys(payload["draft_conditions"], "constraint")
                    )
                    return json.dumps({"condition_roles": roles})
                return json.dumps({
                    "added_title_details": [field_detail] if field_detail else [],
                    "background_condition_ids": background_ids or [],
                    "uncertain": False,
                })
            assert payload["sources"]["title"] == article["title"]
            assert "".join(payload["sources"]["paragraphs"].values()) == article["body"]
            if messages[0]["content"] == checker.PROBE_PROMPT:
                assert "draft" not in payload
                relation = source_status or {0: "supported", 1: "borderline", 2: "conflict"}[
                    candidate["scores"]["HCI"]
                ]
                return json.dumps({"status": relation, "quote": article["body"], "reason": "원문 대조"})
            assert payload["draft"]["판단 이유"] == candidate["reason"]
            assert "scores" not in payload["draft"]
            values = {
                name: {"status": "match", "locations": ["p1"], "reason": "원문 대조"}
                for name in checker.CHECKS
            }
            values["conditions"]["status"] = status
            if missing:
                del values["negation"]
            if bad_location:
                values["conditions"]["locations"] = ["p99"]
            if earlier_condition_status is not None:
                earlier = {"conditions": {**values["conditions"], "status": earlier_condition_status}}
                return json.dumps(earlier)[:-1] + "," + json.dumps(values)[1:]
            return json.dumps(values)

        monkeypatch.setattr(checker, "generate_response", fake_generate)
        result = checker.run_context_check(article, candidate, CONFIG, tmp_path / out, secret=KEY)
        assert read(tmp_path / out / "check.json") == result
        return result
    return check


@pytest.mark.parametrize(
    "options, status, error",
    [
        ({"status": "mismatch"}, "held", "context_mismatch_conditions"),
        ({"status": "unknown"}, "held", "context_unknown_conditions"),
        ({"missing": True}, "failed", "context_check_failed"),
        ({"bad_location": True}, "failed", "context_check_failed"),
        ({"condition_roles": {}}, "failed", "invalid_condition_roles"),
        ({"condition_roles": {"c1": "unknown"}}, "held", "context_unknown_condition_role"),
    ],
)
def test_context_receipt_distinguishes_failures(
    article, candidate, context_receipt, options, status, error
):
    result = context_receipt(article, candidate, **options)
    assert result["status"] == status and error in result["errors"]
    assert checker.context_check_errors(article, candidate, result, KEY) == [
        f"context_check_{status}"
    ]


def test_natural_publication_requires_fresh_context_and_human_approval(
    article, candidate, policy, context_receipt
):
    policy["execution_mode"] = "natural"
    candidate["origin"] = "natural_ax_output"
    candidate = seal_candidate(article, candidate, KEY, raw_hash="a" * 64)
    arguments = {
        "account": "tester", "secret": KEY, "decision": "approve",
        "reason": "확인", "context": dict.fromkeys(CONTEXT_KEYS, True),
    }
    with pytest.raises(ValueError):
        make_review(article, candidate, policy, **arguments)
    failed = context_receipt(article, candidate, status="mismatch", out="failed")
    with pytest.raises(ValueError):
        make_review(article, candidate, policy, context_check=failed, **arguments)
    receipt = context_receipt(article, candidate)
    approved = make_review(article, candidate, policy, context_check=receipt, **arguments)
    assert decide_publication(
        article, candidate, None, policy, secret=KEY, context_check=receipt
    )["status"] == "held"
    assert decide_publication(
        article, candidate, approved, policy, secret=KEY, context_check=receipt
    )["status"] == "provided"
    fresh = context_receipt(article, candidate, out="fresh")
    changed = decide_publication(
        article, candidate, approved, policy, secret=KEY, context_check=fresh
    )
    assert changed["status"] == "held" and "stale_context_check" in changed["reasons"]
    receipt["judgments"]["conditions"]["reason"] = "기록 변경"
    assert checker.context_check_errors(article, candidate, receipt, KEY) == [
        "context_check_invalid"
    ]


@pytest.mark.parametrize(
    "earlier, later", [("mismatch", "match"), ("match", "mismatch")]
)
def test_duplicate_conditions_hold_even_with_signed_approval(
    article, candidate, policy, context_receipt, earlier, later
):
    policy["execution_mode"] = "natural"
    candidate["origin"] = "natural_ax_output"
    candidate = seal_candidate(article, candidate, KEY, raw_hash="a" * 64)
    arguments = {
        "account": "tester", "secret": KEY, "decision": "approve",
        "reason": "확인", "context": dict.fromkeys(CONTEXT_KEYS, True),
    }
    clean = context_receipt(article, candidate, out="clean")
    approval = make_review(article, candidate, policy, context_check=clean, **arguments)
    receipt = context_receipt(
        article, candidate, status=later, earlier_condition_status=earlier
    )
    # Bind the signed approval to this receipt to test the context gate on its own.
    approval.pop("signature")
    approval["context_check_hash"] = digest(receipt)
    approval["signature"] = sign(approval, KEY)
    outcome = decide_publication(
        article, candidate, approval, policy, secret=KEY, context_check=receipt
    )
    assert outcome["status"] == "held"
    assert outcome["reasons"] == ["context_check_failed"]
    assert "bundle" not in outcome
    with pytest.raises(ValueError, match="unresolved evidence/context"):
        make_review(article, candidate, policy, context_check=receipt, **arguments)


def test_receipt_from_previous_parser_version_is_stale(article, candidate, context_receipt):
    receipt = context_receipt(article, candidate)
    receipt.pop("signature")
    receipt["checker_version"] = "ax-context-v9"
    receipt["signature"] = signature(receipt, KEY)
    assert checker.context_check_errors(article, candidate, receipt, KEY) == [
        "context_check_stale"
    ]


def test_borderline_requires_a_reason_code(article, candidate):
    candidate.update(
        scores={"IG": 0, "SE": 0, "HCI": 1},
        clickbait_label="borderline",
        reason_codes=[],
    )
    assert check_evidence(article, candidate)["errors"] == ["missing_reason_codes"]



def test_hci_probe_can_reject_boundary_despite_matching_draft(
    article, candidate, context_receipt
):
    candidate.update(scores={"IG": 0, "SE": 0, "HCI": 1}, clickbait_label="borderline")
    record = context_receipt(article, candidate, source_status="supported")
    assert record["status"] == "held"
    assert record["errors"] == ["context_mismatch_hci_score"]


def test_unmatched_numbers_in_headline_and_conditions(article, candidate):
    article["title"] += " 1,000"
    candidate["title_claim"] += " 1000과 62"
    candidate["conditions"] = ["2023년"]
    assert checker.unmatched_numbers(article, candidate) == {
        "title_claim": ["62"],
        "conditions": ["2023"],
    }



def test_probe_must_quote_the_actual_article():
    probe = {"status": "supported", "quote": "정확한 인용", "reason": "원문 확인"}
    assert checker.locate_probe(probe, {"p1": "다른 문단"}) is None
    assert checker.locate_probe(probe, {"p2": "정확한 인용이 있음"})["locations"] == [
        "title", "p2",
    ]


def test_cli_reads_check_record_for_natural_review_and_publication(
    tmp_path, monkeypatch, capsys, article, candidate, policy, context_receipt
):
    import getpass
    import sys

    from clue.cli import main
    from clue.records import write

    policy.update(execution_mode="natural", reviewers={getpass.getuser(): "local-tester"})
    candidate["origin"] = "natural_ax_output"
    candidate = seal_candidate(article, candidate, KEY, raw_hash="a" * 64)
    context_receipt(article, candidate)
    monkeypatch.setenv("CLUE_REVIEW_KEY", KEY)
    for name, value in (("article", article), ("candidate", candidate), ("policy", policy)):
        write(tmp_path / (name + ".json"), value)
    common = [
        "--input", str(tmp_path / "article.json"),
        "--candidate", str(tmp_path / "candidate.json"),
        "--policy", str(tmp_path / "policy.json"),
        "--out", str(tmp_path),
    ]
    answers = iter(["READ", *["y"] * len(CONTEXT_KEYS), "approve", "test review"])
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))
    monkeypatch.setattr(sys, "argv", ["clue", "review", *common])
    assert main() == 0
    assert json.loads(capsys.readouterr().out)["decision"] == "approve"

    monkeypatch.setattr(sys, "argv", [
        "clue", "publish", *common, "--review", str(tmp_path / "review.json"),
    ])
    assert main() == 0
    assert json.loads(capsys.readouterr().out)["status"] == "provided"

    (tmp_path / "context" / "check.json").unlink()
    assert main() == 2
    outcome = json.loads(capsys.readouterr().out)
    assert outcome["status"] == "held" and "context_check_missing" in outcome["reasons"]
    assert "bundle" not in outcome



def test_field_check_blocks_added_claim_despite_broad_audit_match(
    article, candidate, context_receipt
):
    candidate["title_claim"] += " 2023년 발표"
    record = context_receipt(article, candidate, field_detail="발표", condition_roles={"c1": "background"})
    assert record["status"] == "held"
    assert "context_added_title_details" in record["errors"]
    assert "context_background_as_condition" in record["errors"]



def test_missing_location_is_only_valid_for_no_negation_found():
    item = {"status": "match", "locations": [], "reason": "부정 표현 없음"}
    assert checker.normalize_judgment("negation", item, {"title", "p1"}) == item
    assert checker.normalize_judgment("conditions", item, {"title", "p1"}) is None
    assert checker.normalize_judgment("negation", {**item, "status": "mismatch"}, {"p1"}) is None



def test_title_checks_equivalent_relative_month_and_rejects_unlocalized_claim(
    article, candidate, context_receipt
):
    article["title"] = "내달 중순에 발표"
    candidate["title_claim"] = "다음 달 중순 발표 예정이다"
    good = context_receipt(article, candidate, field_detail="다음 달 중순")
    assert good["status"] == "passed"
    assert good["title_findings"]["same_as_title"] == ["다음 달 중순"]

    vague = context_receipt(
        article, candidate, field_detail=candidate["title_claim"], out="unlocalized"
    )
    assert vague["status"] == "held"
    assert vague["errors"] == ["context_unknown_title_detail"]


def test_each_condition_role_is_recorded(article, candidate, context_receipt):
    candidate["conditions"] = ["배경 설명", "별도 사건의 경과"]
    roles = {"c1": "background", "c2": "background"}
    record = context_receipt(article, candidate, condition_roles=roles)
    assert record["condition_roles"] == roles
    assert record["status"] == "held"
    assert record["errors"] == ["context_background_as_condition"]

    omitted = context_receipt(
        article, candidate, condition_roles={"c1": "constraint"}, out="omitted"
    )
    assert omitted["checks_complete"] is False
    assert checker.context_check_errors(article, candidate, omitted, KEY) == [
        "context_check_failed"
    ]


def test_judgment_separates_draft_references_from_source_locations():
    item = {"status": "mismatch", "locations": ["판단 이유", "p1"], "reason": "원문과 다름"}
    assert checker.normalize_judgment("reason_scores", item, {"title", "p1"}) == {
        **item, "locations": ["p1"], "draft_locations": ["판단 이유"]
    }
    draft_only = {**item, "locations": ["제목 주장"]}
    assert checker.normalize_judgment("reason_scores", draft_only, {"p1"}) is None
    assert checker.normalize_judgment(
        "negation", {**draft_only, "status": "match"}, {"p1"}
    ) is None
    assert checker.normalize_judgment(
        "negation", {**draft_only, "status": "unknown"}, {"p1"}
    ) == {**draft_only, "status": "unknown", "locations": [], "draft_locations": ["제목 주장"]}
    assert checker.normalize_judgment(
        "reason_scores", {**item, "locations": ["p1", "p999"]}, {"p1"}
    ) is None


def test_signed_pass_still_requires_complete_checks(article, candidate, context_receipt):
    record = context_receipt(article, candidate)
    assert checker.context_check_errors(article, candidate, record, KEY) == []
    record.pop("signature")
    record["checks_complete"] = False
    record["signature"] = checker.signature(record, KEY)
    assert checker.context_check_errors(article, candidate, record, KEY) == [
        "context_check_invalid"
    ]


def test_invalid_title_detail_preserves_checked_conditions(article, candidate, context_receipt):
    record = context_receipt(
        article, candidate, field_detail="후보에 없는 오탈자",
        condition_roles={"c1": "background"},
    )
    assert record["status"] == "held" and record["checks_complete"] is False
    assert record["condition_roles"] == {"c1": "background"}
    assert "added_title_details" not in record["field_probe"]
    assert record["errors"] == [
        "context_background_as_condition", "context_check_incomplete", "invalid_field_probe"
    ]


def test_disagreeing_condition_checks_preserve_the_hold(article, candidate, context_receipt):
    record = context_receipt(
        article, candidate, condition_roles={"c1": "constraint"}, background_ids=["c1"]
    )
    assert record["status"] == "held"
    assert record["checks_complete"] is True
    assert record["field_probe"]["background_condition_ids"] == ["c1"]
    assert record["condition_roles"] == {"c1": "unknown"}
    assert record["condition_role_disagreements"] == ["c1"]
    assert record["errors"] == ["context_unknown_condition_role"]
