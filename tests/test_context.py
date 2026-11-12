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
              source_status=None, field_detail=None, condition_roles=None, field_status=None,
              earlier_condition_status=None, crosscheck_ids=(), crosscheck_uncertain=False,
              crosscheck_details=(), citation_status="supported", out="context", evaluation=False):
        def fake_generate(_article, messages, _config, _record, _request_path, _session, **_kwargs):
            payload = json.loads(messages[1]["content"])
            if messages[0]["content"] == getattr(checker, "CITATION_PROMPT", None):
                assert payload == {
                    "headline_to_evaluate": article["title"],
                    "explanation_to_verify": candidate["reason"],
                    "quoted_evidence": candidate["citations"],
                }
                return json.dumps({"reason": "인용 내용 대조", "status": citation_status})
            if messages[0]["content"] in (checker.FIELD_PROMPT, checker.BACKGROUND_PROMPT):
                assert payload == {
                    "headline": article["title"],
                    "draft_title_claim": candidate["title_claim"],
                    "draft_conditions": {
                        f"c{index}": text for index, text in enumerate(candidate["conditions"], 1)
                    },
                }
                if messages[0]["content"] == checker.BACKGROUND_PROMPT:
                    return json.dumps({"background_condition_ids": list(crosscheck_ids),
                                       "added_title_details": list(crosscheck_details),
                                       "uncertain": crosscheck_uncertain})
                roles = (
                    condition_roles if condition_roles is not None
                    else dict.fromkeys(payload["draft_conditions"], "constraint")
                )
                return json.dumps({
                    "title_status": field_status or ("added" if field_detail else "supported"),
                    "added_title_details": [field_detail] if field_detail else [],
                    "condition_roles": roles,
                })
            assert payload["sources"]["title"] == article["title"]
            assert "".join(payload["sources"]["paragraphs"].values()) == article["body"]
            if messages[0]["content"] == checker.PROBE_PROMPT:
                assert "draft" not in payload
                relation = source_status or {0: "supported", 1: "borderline", 2: "conflict"}[
                    candidate["scores"]["HCI"]
                ]
                return json.dumps({"status": relation, "paragraph_id": article["segments"][0]["id"], "reason": "원문 대조"})
            assert payload["draft"]["판단 이유"] == candidate["reason"]
            assert "scores" not in payload["draft"]
            values = {
                name: {
                    "status": "match",
                    "locations": ["title"] if name == "title_claim" else ["p1"],
                    "reason": "원문 확인",
                }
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
        result = checker.run_context_check(
            article, candidate, CONFIG, tmp_path / out, secret=KEY, evaluation=evaluation
        )
        assert read(tmp_path / out / "check.json") == result
        return result
    return check


@pytest.mark.parametrize("status,error", [
    ("unsupported", "context_unsupported_citation"),
    ("unknown", "context_unknown_citation"),
    ("invalid", "invalid_citation_check"),
])
def test_citation_only_check_blocks_unjustified_pass(article, candidate, context_receipt, status, error):
    result = context_receipt(article, candidate, citation_status=status)
    assert result["status"] in ("held", "failed")
    assert error in result["errors"]


@pytest.mark.parametrize(
    "options, status, error",
    [
        ({"status": "mismatch"}, "held", "context_mismatch_conditions"),
        ({"status": "unknown"}, "held", "context_unknown_conditions"),
        ({"missing": True}, "failed", "context_check_failed"),
        ({"bad_location": True}, "failed", "invalid_context_response"),
        ({"field_status": "added"}, "failed", "invalid_field_probe"),
        ({"field_status": "unknown"}, "held", "context_unknown_title_detail"),
        ({"condition_roles": {}}, "failed", "invalid_field_probe"),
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


@pytest.mark.parametrize("version", ["ax-context-v9", "ax-context-v10", "ax-context-v11"])
def test_receipt_from_previous_parser_version_is_stale(
    article, candidate, context_receipt, version
):
    receipt = context_receipt(article, candidate)
    receipt.pop("signature")
    receipt["checker_version"] = version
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


def test_added_relative_time_is_held_even_when_model_says_supported(article, candidate, context_receipt):
    candidate['title_claim'] = '기업이 어제 파산했다'
    receipt = context_receipt(article, candidate)
    assert receipt['status'] == 'held'
    assert 'context_unknown_title_time' in receipt['errors']
    assert receipt['unmatched_title_times'] == ['어제']


@pytest.mark.parametrize('title,claim', [
    ('기업 오늘 발표', '기업은 금일 발표했다'),
    ('기업 다음 달 발표', '기업은 내달 발표한다'),
    ('내일신문 발표', '내일신문이 발표했다'),
    ('어제오늘의 일이 아니다', '어제오늘의 일이 아니다'),
])
def test_relative_time_equivalence_and_names(title, claim):
    assert checker.unmatched_title_times(title, claim) == []


def test_relative_time_only_uses_title():
    assert checker.unmatched_title_times('기업 발표', '기업은 내일 발표한다') == ['내일']


def test_uncertain_crosscheck_cannot_pass(article, candidate, context_receipt):
    candidate['conditions'] = ['신청을 검토 중이다']
    receipt = context_receipt(article, candidate, crosscheck_uncertain=True)
    assert receipt['status'] == 'held'
    assert 'context_unknown_condition_crosscheck' in receipt['errors']


def test_added_detail_in_crosscheck_cannot_pass(article, candidate, context_receipt):
    candidate['conditions'] = ['신청을 검토 중이다']
    candidate['title_claim'] = '기업이 긴급 파산했다'
    receipt = context_receipt(article, candidate, crosscheck_details=['긴급'])
    assert receipt['status'] == 'held'
    assert 'context_added_title_details' in receipt['errors']



def test_probe_copies_text_from_the_selected_source_paragraph():
    probe = {"status": "supported", "paragraph_id": "p2", "reason": "원문 확인"}
    assert checker.locate_probe(probe, {"p1": "다른 문단"}) is None
    result = checker.locate_probe(probe, {"p2": "정확한 원문 문단"})
    assert result["locations"] == ["title", "p2"]
    assert result["quote"] == "정확한 원문 문단"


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


def test_literal_addition_is_not_overridden_by_model_supported_label(
    article, candidate, context_receipt
):
    candidate["title_claim"] += " 신규 법안"
    receipt = context_receipt(
        article, candidate, field_status="supported", field_detail="신규 법안"
    )
    assert receipt["status"] == "held"
    assert receipt["title_findings"]["added"] == ["신규 법안"]
    assert receipt["errors"] == ["context_added_title_details"]


def test_detected_semantic_addition_is_held_when_its_words_are_in_the_title(
    article, candidate, policy, context_receipt
):
    policy["execution_mode"] = "natural"
    article["title"] = "Alpha plans to acquire Beta"
    article["body"] = article["title"] + "."
    article["segments"][0]["end"] = len(article["body"])
    candidate.update(
        title_claim="Beta plans to acquire Alpha",
        scores={"IG": 0, "SE": 0, "HCI": 0},
        clickbait_label="non_clickbait",
        citations=[{"segment_id": "p1", "quote": article["body"]}],
        conditions=[],
        origin="natural_ax_output",
    )
    candidate = seal_candidate(article, candidate, KEY, raw_hash="a" * 64)
    receipt = context_receipt(article, candidate, field_status="added", field_detail="Beta")
    assert receipt["status"] == "held"
    assert receipt["errors"] == ["context_unknown_title_detail"]
    with pytest.raises(ValueError, match="unresolved evidence/context"):
        make_review(
            article, candidate, policy, account="tester", secret=KEY,
            decision="approve", reason="fixture",
            context=dict.fromkeys(CONTEXT_KEYS, True), context_check=receipt,
        )



def test_missing_location_is_only_valid_for_no_negation_or_unknown():
    item = {"status": "match", "locations": [], "reason": "부정 표현 없음"}
    assert checker.normalize_judgment("negation", item, {"title", "p1"})["locations"] == []
    assert checker.normalize_judgment("conditions", item, {"title", "p1"}) is None
    assert checker.normalize_judgment(
        "negation", {**item, "status": "mismatch"}, {"p1"}
    ) is None


def test_title_checks_equivalent_relative_month_and_rejects_unlocalized_claim(
    article, candidate, context_receipt
):
    article["title"] = "내달 중순에 발표"
    candidate["title_claim"] = "다음 달 중순 발표 예정이다"
    good = context_receipt(
        article, candidate, field_status="supported", field_detail="다음 달 중순"
    )
    assert good["status"] == "passed"
    assert good["title_findings"]["same_as_title"] == ["다음 달 중순"]

    supported = context_receipt(article, candidate, out="supported")
    assert supported["status"] == "passed"
    assert supported["field_probe"]["title_quote"] == article["title"]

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


def test_judgment_uses_only_source_locations_and_host_reason():
    item = {"status": "mismatch", "locations": ["판단 이유", "p1"], "reason": "없는 사건"}
    assert checker.normalize_judgment("reason_scores", item, {"title", "p1"}) == {
        "status": "mismatch", "locations": ["p1"], "draft_locations": ["판단 이유"],
        "reason": checker.JUDGMENT_REASONS["mismatch"],
    }
    assert checker.normalize_judgment("title_claim", item, {"title", "p1"}) is None
    assert checker.normalize_judgment(
        "reason_scores", {**item, "locations": ["판단 이유"]}, {"p1"}
    ) is None
    assert checker.normalize_judgment(
        "reason_scores", {**item, "locations": ["p999"]}, {"p1"}
    ) is None


def test_audit_quotes_are_copied_by_host(article, candidate, context_receipt):
    receipt = context_receipt(article, candidate)
    assert receipt["audit_source_quotes"] == {"title": article["title"], "p1": article["body"]}
    assert receipt["judgments"]["reason_scores"]["reason"] == checker.JUDGMENT_REASONS["match"]


def test_audit_blocks_source_location_collision(article, candidate, context_receipt):
    article["segments"][0]["id"] = "title"
    candidate["citations"][0]["segment_id"] = "title"
    receipt = context_receipt(article, candidate)
    assert receipt["status"] == "failed"
    assert receipt["error"] == "ambiguous_source_locations"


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
    assert record["field_probe"]["added_title_details"] == []
    assert record["field_probe"]["unlocalized_detail_count"] == 1
    assert record["errors"] == [
        "context_unknown_title_detail", "context_background_as_condition",
        "context_check_incomplete", "invalid_field_probe",
    ]


def test_source_audit_blocks_condition_even_if_title_field_passes(
    article, candidate, context_receipt, tmp_path
):
    record = context_receipt(
        article, candidate, condition_roles={"c1": "constraint"}, status="mismatch"
    )
    assert record["status"] == "held"
    assert record["checks_complete"] is True
    assert record["condition_roles"] == {"c1": "constraint"}
    assert record["errors"] == ["context_mismatch_conditions"]
    assert len(list((tmp_path / "context").glob("*raw_responses.jsonl"))) == 3


@pytest.mark.parametrize(
    "ids, verdict, reason",
    [
        ((), "passed", None),
        (("c1",), "held", "context_unknown_condition_role"),
        (("c9",), "failed", "invalid_condition_crosscheck"),
    ],
)
def test_possible_pass_with_conditions_keeps_separate_crosscheck(
    article, candidate, context_receipt, tmp_path, ids, verdict, reason
):
    receipt = context_receipt(article, candidate, crosscheck_ids=ids)
    assert receipt["status"] == verdict
    assert len(list((tmp_path / "context").glob("*raw_responses.jsonl"))) == 5
    if reason:
        assert reason in receipt["errors"]
    if ids == ("c1",):
        assert receipt["condition_roles"] == {"c1": "unknown"}


def test_reserved_evaluation_input_can_be_checked_but_cannot_be_provided(
    article, candidate, policy, context_receipt
):
    article["exposure"] = {"purpose": "evaluation", "reserved": True}
    denied = context_receipt(article, candidate, out="development")
    assert denied["status"] == "held"
    assert denied["errors"] == ["not_unreserved_development"]
    checked = context_receipt(article, candidate, evaluation=True)
    assert checked["status"] == "passed" and checked["evaluation"] is True
    outcome = decide_publication(article, candidate, None, policy, secret=KEY)
    assert outcome["status"] == "held"
    assert "not_unreserved_development" in outcome["reasons"]
    assert "bundle" not in outcome
