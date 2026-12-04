from argparse import Namespace

import pytest

from clue.core import canonical, digest
from clue.models import hash_file
from clue.policy import initial_crt
from tools.pareto_study.infer import claim_once, get_config, policy_rows, run_article
from tools.pareto_study.policies import HUMAN_ALL, policy_grid


def crt(excluded=()):
    return dict(initial_crt(), fingerprint="fixed", calibration={"alt": [1, 0], "ax": [1, 0]},
                exclude=list(excluded))


class MockModel:
    fingerprint = "fixed"

    def __init__(self, score):
        self.score = score
        self.calls = 0

    def process(self, article, skip_evidence=None):
        self.calls += 1
        record = {"article_hash": digest(article), "fingerprint": self.fingerprint,
                  "scores": {k: {"score": v} for k, v in
                             dict(dq1=self.score, dq1b=.05, dq5=.01, dq6=.01).items()},
                  "alt": {"raw": self.score}, "errors": {}, "seconds": {}, "preview": None}
        if skip_evidence and skip_evidence(record):
            record["evidence_skipped"] = "eligible_automatic_none"
        else:
            record["seconds"]["selection"] = .1
            record["preview"] = {"candidate": "technical_only"}
        return record


def test_union_of_policies_runs_evidence_once_and_preserves_quotation_rights():
    model = MockModel(.82)
    article = {"case_id": "x", "version": "v1", "quotation": False}
    indexed = {p["id"]: p for p in policy_grid()}
    policies = [indexed["P01"], indexed["P09"]]
    assert not run_article(model, article, crt(), policies[:1])["evidence_evaluated"]
    result = run_article(model, article, crt(), policies)
    assert model.calls == 2 and result["evidence_ok"] and result["gate_reached"]
    assert result["rights"] is False and result["signals"]["flags"] == []


def test_safety_forces_review_and_unmeasured_citations_stay_null():
    model = MockModel(.95)
    article = {"case_id": "x", "version": "v1", "quotation": True}
    given = run_article(model, article, crt(["all"]), policy_grid())
    assert given["signals"]["flags"] == ["repeated_failure"]
    assert given["evidence_ok"] is None and not given["gate_reached"]
    assert given["evidence_skipped"] == "no_tested_policy_requested_explanation"
    normal = run_article(model, article, None, [])
    assert normal["evidence_ok"] and "evidence_skipped" not in normal


def test_all_human_sealed_without_fabricated_policy_or_approval(tmp_path):
    assert policy_rows([HUMAN_ALL], "sealed") == [HUMAN_ALL]
    study_crt = crt()
    policies = tmp_path / "frozen.json"
    policies.write_text(canonical([HUMAN_ALL]))
    cfg = tmp_path / "crt.json"
    cfg.write_text(canonical(study_crt))
    freeze = tmp_path / "lock.json"
    values = {"code_sha": "1" * 40, "input_sha256": "2" * 64,
              "policies_sha256": hash_file(policies), "crt_sha256": hash_file(cfg),
              "model_fingerprint": "fixed","schema":"CLUE-frozen-new-300-route-only-v1",
              "policy_ids":["HUMAN_ALL"],**{k:"0"*64 for k in ("runtime_sha256","service_source_sha256","runner_sha256","prompt_sha256")}}
    freeze.write_text(canonical(values))
    args = Namespace(stage="sealed", crt=cfg, policies=policies, freeze=freeze,
                     sealed_ledger=tmp_path / "vault", freeze_sha256=hash_file(freeze),
                     **{k: v for k, v in values.items() if k in ("code_sha","input_sha256","policies_sha256","crt_sha256")})
    assert get_config(args) == (study_crt, [HUMAN_ALL], values)
    claim_once(args.sealed_ledger, args.input_sha256, values)
    with pytest.raises(FileExistsError):
        claim_once(args.sealed_ledger, args.input_sha256, dict(values, code_sha="9"*40))

    args.input_sha256 = "3" * 64
    with pytest.raises(ValueError, match="second_freeze_mismatch:input_sha256"):
        get_config(args)


def test_reject_changed_grid_and_more_than_two_sealed_candidates():
    reg = policy_grid()
    assert policy_rows(reg, "selection") == reg
    with pytest.raises(ValueError, match="294"):
        policy_rows(reg[:-1], "selection")
    with pytest.raises(ValueError, match="unknown_or_changed"):
        policy_rows([dict(reg[0], settings_sha256="x")], "sealed")
    with pytest.raises(ValueError, match="at_most_two"):
        policy_rows(reg[:3], "sealed")

def test_empty_sealed_policy_set_cannot_imply_permission_for_any_route():
    with pytest.raises(ValueError,match="explicit_frozen_policy"):
        policy_rows([], "sealed")
