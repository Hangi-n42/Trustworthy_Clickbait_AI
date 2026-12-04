"""Public decision material must distinguish an unexecuted policy from a measured zero."""
from tools.pareto_study.figures import decision_rows


def test_unexecuted_baseline_is_distinct_from_human_only_seal():
    test_grid = {"P01": {"low": [.3, .2, .2], "high": [.85, .9]}}
    public = {"decision": "human_review_all", "policies": {"P01": {"n": 300}}, "baseline": {"n": 300}}
    seal = {"policies": {"HUMAN_ALL": {"n": 300, "final_review_requests": 300}}}
    result = decision_rows(public, seal, test_grid)
    assert [r[0] for r in result] == ["P01", "HUMAN_ALL"]
    assert result[0][4] is None and result[1][4]["final_review_requests"] == 300


def test_same_selected_id_is_one_row_for_both_priorities():
    grid = {"P01": {}}
    public = {"decision": "shadow_candidate", "shadow_priority_ids": ["P01", "P01"],
              "policies": {"P01": {}}, "baseline": {}}
    seal = {"policies": {"P01": {"final_review_requests": 0}}}
    result = decision_rows(public, seal, grid)
    assert len(result) == 2
    assert result[0][1] == ["기준 정책", "오탐 우선", "고파급 미탐 우선"]
    assert result[0][4]["final_review_requests"] == 0 and result[1][4] is None
