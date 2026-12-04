import pytest

from clue.core import digest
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
