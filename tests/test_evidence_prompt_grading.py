import pytest

from clue.models import LocalModels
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
    ({"raw": "{bad", "request_error": "invalid_response_json"}, {}, {"format_failure"}),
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
