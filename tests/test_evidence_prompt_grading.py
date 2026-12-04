import sys

import pytest

from clue.core import canonical, digest, read_json, write_json
from clue.models import LocalModels
from tools.article_study import grade_evidence_prompts as grader
from tools.article_study.grade_evidence_prompts import FROZEN_HASHES, score, validate_frozen_inputs


ARTICLE = {"title": "계약을 체결했다", "body": "계약을 체결하지 않았다. 설명회가 열렸다. 안내문을 배포했다."}


def test_initial_wrong_role_remains_visible_after_verified_counter():
    ref = {"kind": "counter", "alternatives": [[{"support": [], "counter": [1]}]]}
    result = {
        "generation": {"raw": '{"reason":"context","links":[{"part":1,"support":[1,2,3],"counter":[]}]}'},
        "preview": {"coverage": [{"support": [], "counter": [1]}]},
    }
    measured = score(result, ARTICLE, ref)
    assert measured["counter_as_support"] and measured["over_article"] and measured["over_part"]
    assert not measured["correct_counter"] and measured["verified_correct"]
    assert not measured["verified_incorrect_counter"]


def test_malformed_or_missing_first_links_do_not_score_as_correct_abstention():
    ref = {"kind": "hold", "alternatives": [[{"support": [], "counter": []}]]}
    for text in ("broken", '{"reason":"context","links":[]}'):
        measured = score({"generation": {"raw": text}}, ARTICLE, ref)
        assert measured["format_failure"] or measured["missing_part"]
        assert not measured["empty"] and not measured["exact"]


def test_exchanged_false_citations_remain_visible_on_the_same_article():
    ref = {"kind": "hold", "alternatives": [[{"support": [], "counter": []}]]}
    before, after = set(), set()
    for sid, wrong in ((1, before), (2, after)):
        text = '{"reason":"context","links":[{"part":1,"support":[],"counter":[%d]}]}' % sid
        assert score({"generation": {"raw": text}}, ARTICLE, ref, wrong_counter_edges=wrong)["incorrect_counter"]
    assert after - before == {(1, "counter", 2)}


@pytest.mark.parametrize("follow_up", [False, True])
def test_grader_requires_the_registered_cohorts_and_exact_input_and_reference_hashes(follow_up):
    refs = {f"{group}-{i}": {"cohort": group}
            for group, n in (("real", 100), ("control", 100), ("challenge", 32)) for i in range(n)}
    if follow_up:
        with pytest.raises(ValueError, match="frozen_cohort_mismatch"):
            validate_frozen_inputs(refs, True, *FROZEN_HASHES[True])
        refs.update({f"FC-{i:02d}": {"cohort": "confirmation"} for i in range(1, 17)})
    validate_frozen_inputs(refs, follow_up, *FROZEN_HASHES[follow_up])
    for hashes in (("changed", FROZEN_HASHES[follow_up][1]), (FROZEN_HASHES[follow_up][0], "changed")):
        with pytest.raises(ValueError, match="frozen_input_or_reference_hash_mismatch"):
            validate_frozen_inputs(refs, follow_up, *hashes)


@pytest.mark.parametrize(("trace", "other_errors", "expected"), [
    ({"request_error": "full_input_exceeds_budget"}, {}, {"first_no_response", "first_length_hold"}),
    ({"raw": '{"reason":"context","links":[]}', "requests": [{"part": 1, "request_error": "full_input_exceeds_budget"}]},
     {}, {"missing_followup", "missing_part", "followup_length_hold"}),
    ({"raw": '{"reason":"context","links":[{"part":1,"support":[],"counter":[]}]}'},
     {"dq1": "full_input_exceeds_budget"}, {"empty"}),
    ({"raw": "{bad", "request_error": "invalid_response_json"}, {}, {"format_failure", "first_json_failure"}),
    ({"raw": '{"reason":"context","links":[]}', "requests": [{"part": 1, "raw": "{}"}]},
     {}, {"missing_followup", "missing_part", "followup_format_failure"}),
])
def test_length_and_format_belong_to_the_request_that_failed(trace, other_errors, expected):
    metrics = score({"generation": trace, "errors": other_errors}, ARTICLE, {"alternatives": None})
    assert {k for k, value in metrics.items() if value and k != "cases"} == expected


def test_token_budget_rejection_is_recorded_on_the_active_request():
    model = object.__new__(LocalModels)
    def too_long(system, user):
        raise ValueError("full_input_exceeds_budget")
    model.prompt = too_long
    request = {"part": 2}
    with pytest.raises(ValueError, match="full_input_exceeds_budget"):
        model.generate_json("system", {}, request, 96)
    assert request == {"part": 2, "request_error": "full_input_exceeds_budget"}


def test_reason_trial_scores_the_same_article_against_both_controls(tmp_path, monkeypatch):
    refs, articles = {}, []
    groups = (("real", 100), ("control", 100), ("challenge", 32), ("confirmation", 16))
    for cohort, count in groups:
        for i in range(count):
            cid = f"{cohort}-{i}"
            article = dict(ARTICLE, case_id=cid)
            articles.append(article)
            refs[cid] = {"article_hash": digest(article), "cohort": cohort, "kind": "test", "alternatives": None}
    inputs, reference = tmp_path / "in", tmp_path / "ref"
    inputs.write_text("".join(canonical(a) + "\n" for a in articles))
    write_json(reference, refs)
    input_hash = grader.file_hash(inputs)
    monkeypatch.setitem(grader.FROZEN_HASHES, True, (input_hash, grader.file_hash(reference)))

    valid = '{"reason":"context","links":[{"part":1,"support":[],"counter":[1]}]}'
    for profile in ("baseline", "compact", "compact_reason"):
        directory = tmp_path / profile
        directory.mkdir()
        source = directory / "raw.jsonl"
        with source.open("w") as records:
            for article in articles:
                cid = article["case_id"]
                text = valid
                if profile == "compact" and cid in {"real-0", "real-1"}:
                    text = valid.replace('"context"', '"counter"') if cid == "real-0" else "{bad"
                records.write(canonical({"case_id": cid, "article_hash": digest(article), "scores": {}, "alt": {},
                                         "fingerprint": profile, "generation": {"raw": text}}) + "\n")
        write_json(directory / "receipt.json", {
            "completed": True, "profile": profile, "model": profile, "expected": len(articles), "seconds": 1,
            "code": "test", "snapshots": {}, "gpu": "test", "packages": {}, "input_sha256": input_hash,
            "raw_sha256": grader.file_hash(source), "prompt_hashes": [digest(p) for p in grader.extraction_prompts(profile)],
        })
    out = tmp_path / "out"
    monkeypatch.setattr(sys, "argv", ["grade", "--reason-check", "--input", str(inputs), "--reference", str(reference),
                                      "--runs", str(tmp_path), "--out", str(out)])
    grader.main()
    changes = read_json(out)["transitions"]
    assert set(changes) == {"baseline/compact_reason", "compact/compact_reason"}
    assert changes["baseline/compact_reason"]["real"]["lost"] == {}
    removed = changes["compact/compact_reason"]["real"]["lost"]
    assert removed["format_failure"] == 2 and removed["first_invalid_reason"] == removed["first_json_failure"] == 1


def test_source_audit_preserves_scope_and_alternatives_without_rewarding_an_empty_or_partial_result():
    from tools.article_study.grade_sentence_audit import grade_selection

    claims = [("support", [{1, 3}, {2, 3}]), ("n", [])]
    first = {(1, "support", 2), (1, "support", 3)}
    def grade(picks, *, complete=True, over=False):
        return grade_selection(picks, complete, over, None, claims)["status"]

    assert grade(first) == "exact"
    assert grade({(1, "support", 2)}) == "unconfirmed"
    assert grade(first | {(2, "counter", 1)}) == "unconfirmed"
    assert grade(set()) == "empty"
    assert grade(None, complete=False) == "invalid_or_no_response"
    assert grade(first, complete=False) == "missing_part"
    assert grade(first | {(1, "support", 1)}, over=True) == "over_budget"
    assert grade_selection(set(), True, False, None, [("n", [])])["status"] == "justified_empty"
    assert grade_selection(first, True, False, first, [("?", [])])["preview_parts"] == ["ambiguous"]


def test_original_nominations_can_require_relinking_or_more_than_two_even_after_deduplication():
    from tools.article_study.grade_sentence_audit import deletion_outcome

    claims = [("support", [{1}, {2}]), ("support", [{3}])]
    assert deletion_outcome({(1, "support", 1), (2, "support", 3)}, claims) == "trim_within_parts"
    assert deletion_outcome({(1, "support", 1), (1, "support", 3)}, claims) == "reassign_known_ids"
    assert deletion_outcome({(1, "support", 1), (2, "counter", 3)}, claims) == "known_ids_missing"
    claims[0] = ("support", [{1, 2}])
    assert deletion_outcome(set(), claims) == "known_options_need_three_or_more"


def test_frozen_source_table_must_be_supplied_privately_and_match_its_hash(tmp_path):
    from tools.article_study.grade_sentence_audit import load_audit

    changed = tmp_path / "changed.tsv"
    changed.write_text("case_id\n")
    with pytest.raises(ValueError, match="source_audit_hash_mismatch"):
        load_audit(changed, [])


def test_source_details_cannot_overwrite_the_frozen_source_or_aggregate(tmp_path, monkeypatch):
    options = ["grade", "--runs", "runs", "--reference", "ref", "--input", "input",
               "--source-audit", "private.tsv", "--out", str(tmp_path / "out")]
    for target in ("private.tsv", str(tmp_path / "out")):
        monkeypatch.setattr(sys, "argv", options + ["--source-details", target])
        with pytest.raises(SystemExit):
            grader.main()


def test_counting_numbers_inside_a_rejected_response_does_not_make_it_valid():
    from tools.article_study.grade_sentence_audit import rejected_reply_still_over

    text = '```json{"links":[{"part":1,"counter":[],"support":[3,1,2]}]}```'
    assert grader.first_links({"raw": text}, 1, 3)[0] is None
    assert rejected_reply_still_over(text, 3) is True
    assert rejected_reply_still_over(text, 2) is None
    assert rejected_reply_still_over(text + text, 3) is None
