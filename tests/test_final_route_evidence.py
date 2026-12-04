from pathlib import Path

import pytest

from clue.core import digest, read_json
from tools.pareto_study.final_routes import gate_outcome


def evidence():
    article = {"case_id": "test", "version": "1", "quotation": False}
    source = {"fingerprint": "model", "scores": {"dq1": .4}, "alt": {"raw": .3}}
    raw = dict(source, case_id="test", article_hash=digest(article), preview=None,
               generation={}, seconds={"generate": .1}, errors={"generate": "claim_links_sentence_ids"})
    return article, source, raw


def test_replay_counts_empty_evidence_separately_from_a_selection_that_never_ran():
    article, source, raw = evidence()
    outcome, failure = gate_outcome(raw, article, source)
    assert not outcome["gate_reached"] and failure == ("generate", "claim_links_sentence_ids")
    raw["seconds"]["selection"] = .2
    raw["errors"] = {"evidence": "no_evidence"}
    outcome, failure = gate_outcome(raw, article, source)
    assert outcome["gate_reached"] and not outcome["evidence_ok"] and failure == ("evidence", "no_evidence")


def test_replay_binds_the_article_rights_and_rejects_conflicting_gate_outcomes():
    article, source, raw = evidence()
    with pytest.raises(ValueError, match="unmatched"):
        gate_outcome(raw, dict(article, quotation=True), source)
    raw.update(seconds={"selection": .1}, preview={"quotes": [1]})
    with pytest.raises(ValueError, match="contradictory"):
        gate_outcome(raw, article, source)
    raw["errors"] = {}
    actual, failure = gate_outcome(raw, article, source)
    assert actual["evidence_ok"] and failure is None


def test_published_tables_match_the_article_and_reference_denominators():
    root = Path(__file__).resolve().parents[1] / "docs/final_round/evidence"
    report = read_json(root / "pareto_article_scope/selection.json")
    lines = (root / "FINAL_ROUTING_PARETO.md").read_text().splitlines()
    keys = ["P08", "P01", "P07", "G039", "P05"]
    strata = report["reference_strata"]
    for heading, width in (("미표시 상한", 8), ("정상 기사 설명 준비", 4)):
        start = next(i for i, line in enumerate(lines) if line.startswith("| 정책 | " + heading + " |"))
        block = [[c.strip().replace("**", "") for c in line.strip("|").split("|")]
                 for line in lines[start:start + 2 + len(keys)]]
        assert all(len(cells) == width for cells in block)
        for key, cells in zip(keys, block[2:]):
            assert cells[0].split()[0] == key
            measured = report["policies"][key]
            if width == 8:
                margin = 184 - measured["final_review_requests"]
                assert cells[7] == f"{abs(margin)}건 {'여유' if margin >= 0 else '초과'}"
                assert cells[3] == " / ".join(str(measured["initial"][k]) for k in ("none", "review", "preview"))
                assert cells[4:7] == [str(measured["preview_rerouted_to_review"]),
                                     f'{measured["final_review_requests"]} / {report["articles"]}',
                                     f'{measured["after_gate"]["unavailable"]} / {report["articles"]}']
            else:
                risks = measured["risk"]
                assert cells[1:] == [f'{risks["normal_preparation"]} / {strata["normal"]}',
                                     f'{risks["high_no_display"]} / {strata["high"]}',
                                     f'{risks["low_no_display"]} / {strata["low"]}']


def test_capacity_report_uses_inclusive_final_review_limit_before_selection():
    from tools.pareto_study.capacity_frontier import evaluate

    root = Path(__file__).resolve().parents[1] / "docs/final_round/evidence/pareto_article_scope"
    source = read_json(root / "selection.json")
    result = evaluate(source)
    assert result == read_json(root / "capacity.json")
    policies = source["policies"]
    assert len(result["eligible_ids"]) == 179
    assert len(result["excluded_ids"]) == 115
    assert all(policies[k]["final_review_requests"] > 184 for k in result["excluded_ids"])
    assert max(policies[k]["final_review_requests"] for k in result["eligible_ids"]) == 184
    assert result["priority_ids"] == ["G039", "G039"]
    assert set(result["frontier_ids"]) <= set(result["eligible_ids"])
    assert len(result["frontier_ids"]) == 16
