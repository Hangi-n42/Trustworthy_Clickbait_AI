import json
from collections import Counter

import pytest

from clue.core import digest
from clue.evaluation import choose
from tools.pareto_study.analyze import select, verify_sealed
from tools.pareto_study.policies import CONTROLS, HUMAN_ALL, policy_grid, required_evidence


def article(key, score, impact=1, *, rights=True, evidence=True, reached=True, flags=()):
    return dict(case_id=key, group="secret-group-" + key, version="v1", rights=rights,
                signals={"p": score, "impact": impact, "flags": list(flags), "alt": score},
                evidence_ok=evidence, evidence_evaluated=evidence is not None, gate_reached=reached,
                output_sha256=digest(["new", key]))


def ref(row, y, impact):
    return {**{k: row[k] for k in ("case_id", "group", "version")}, "y": y, "istar": impact}


def test_registered_grid_controls_and_boundaries():
    grid = policy_grid()
    assert len(grid) == len({p["settings_sha256"] for p in grid}) == len({p["id"] for p in grid}) == 294
    assert digest(grid) == "cf6236f778a4e11438ac6a63f28d4bcad5b35307cf0c9b343a046577693af641"
    assert len({tuple(p["thresholds"]["low"]) for p in grid}) == 21
    assert len({tuple(p["thresholds"]["high"]) for p in grid}) == 14
    lookup = {p["id"]: p for p in grid}
    for key, values in CONTROLS.items():
        t = lookup[key]["thresholds"]
        assert (*t["low"], *t["high"]) == values
    assert required_evidence(article("x", .70)["signals"], grid)
    assert not required_evidence(article("x", .70)["signals"], [lookup["P01"]])
    assert not required_evidence(article("x", .99, impact=3)["signals"], grid)
    assert not required_evidence(article("x", .99, flags=["repeated_failure"])["signals"], grid)
    assert not required_evidence(article("x", .99)["signals"], [HUMAN_ALL])


def test_branch_and_human_reference_change_are_counted_on_their_own_denominators():
    rows = [article("normal", .81, rights=False), article("high", .15, 3, evidence=None, reached=False),
            article("low", .35, evidence=None, reached=False), article("failed", .92, 2, evidence=False),
            article("missing", .95, evidence=False, reached=False)]
    refs = [ref(rows[0], 0, 1), ref(rows[1], 1, 3), ref(rows[2], 1, 1)]
    public, private = select(rows, refs, strict=False, replicates=15)
    ps = public["policies"]
    assert ps["P09"]["risk"]["normal_preparation"] == 1 and ps["P01"]["risk"]["normal_preparation"] == 0
    assert ps["P09"]["normal_preparation_after_gate"] == {"unavailable": 1}
    assert ps["P09"]["normal_preparation_gate"] == {"passed": 1}
    assert ps["P09"]["passed_but_quote_restricted"] == 1
    assert ps["P09"]["evidence_passed_before_quote_rights"] == 1
    assert ps["P09"]["evidence_candidate_after_quote_rights"] == 0
    assert ps["P01"]["risk"]["high_no_display"] == 1 and ps["P08"]["risk"]["high_no_display"] == 0
    assert ps["P02"]["risk"]["low_no_display"] == 1 and ps["P01"]["risk"]["low_no_display"] == 0
    assert ps["P08"]["vs_p01"]["recovered"]["high_no_display"] == 1
    assert ps["P09"]["vs_p01"]["new"]["normal_preparation"] == 1
    assert ps["P01"]["gate"]["held"] == 1 and ps["P01"]["gate"]["not_reached"] == 1
    assert ps["P01"]["preview_rerouted_to_review"] == 1
    assert ps["P01"]["after_gate"]["unavailable"] == 1
    assert sum(len(g) for g in public["patterns"].values()) == 294
    assert len(set(private["policy_patterns"].values())) == public["pattern_count"]
    assert public["shadow_stability"]["bootstrap_status"]["missing_risk_denominator"] > 0
    assert sum(public["shadow_stability"]["bootstrap_status"].values()) == 15
    assert public["shadow_stability"]["leave_one_group_out"]["n"] == 3
    assert public["official"]["early_route_only_n"] == 3
    assert "secret-group-" not in json.dumps(public)
    assert "secret-group-" in json.dumps(private)


def test_safety_block_is_preserved_without_running_gate_or_hypothetical_policy():
    rows = [article(str(i), .99, flags=["repeated_failure"], evidence=None, reached=False) for i in range(3)]
    refs = [ref(rows[0],0,1), ref(rows[1],1,2), ref(rows[2],1,1)]
    selected, _ = select(rows, refs, strict=False, replicates=4)
    assert selected["pattern_count"] == 1 and selected["decision"] == "human_review_all"
    assert selected["frozen_policies"] == [HUMAN_ALL]
    assert selected["policies"]["P01"]["forced_reasons_nonexclusive"] == {"repeated_failure": 3}
    sealed, _ = verify_sealed(rows, [HUMAN_ALL], selected, strict=False)
    assert list(sealed["policies"]) == ["HUMAN_ALL"]
    assert sealed["vs_selection"]["HUMAN_ALL"]["sealed_review_n"] == 3
    assert sealed["difference_between_frozen_paths"] is None and sealed["human_risk_rates"] is None
    assert not sealed["p01_executed"]


def test_unavailable_only_savings_do_not_select_a_shadow_policy():
    rows = [article(str(i), .82, 1, rights=False) for i in range(3)]
    refs = [ref(rows[0],0,1), ref(rows[1],1,2), ref(rows[2],1,1)]
    pub, _ = select(rows, refs, strict=False, replicates=2)
    assert pub["pattern_count"] > 1 and pub["decision"] == "human_review_all"
    assert pub["policies"]["P09"]["requests_saved_vs_human_all"] == 3
    assert pub["policies"]["P09"]["savings_excluding_unavailable"] == 0


def test_unchecked_required_evidence_and_changed_versions_fail_closed():
    rows = [article("absent", .71, evidence=None, reached=False)]
    with pytest.raises(ValueError, match="missing_required_evidence"):
        select(rows, [], strict=False, replicates=1)
    with pytest.raises(ValueError, match="reference_article_mismatch"):
        select(rows, [dict(ref(rows[0],0,1),version="old")], strict=False, replicates=1)
    with pytest.raises(ValueError, match="not_as_registered"):
        verify_sealed(rows, [dict(policy_grid()[0], settings_sha256="other")], strict=False)
    with pytest.raises(ValueError, match="expected_one_or_two"):
        verify_sealed(rows, [], strict=False)
    with pytest.raises(ValueError, match="differs_from_selection"):
        verify_sealed(rows, [HUMAN_ALL], {"frozen_policies": []}, strict=False)


def human_record(a, refrow):
    outcome = dict(action="preview" if refrow["y"] else "none", valid=bool(refrow["y"]),
                   minutes=1., finished=1, history=[])
    return dict(**refrow, signals=a["signals"], rights=a["rights"], evidence_ok=a["evidence_ok"],
                c5_output_sha256=a["output_sha256"], human=outcome, c5=outcome, window="selection",
                p2_only=False, arrival=0, deadline=20, audit_minutes=0,
                provenance=dict(y_source="independent",h_actor="first",c5_actor="second",
                                h_blind=True,c5_locked_before_ai=True,source_independent=True))


def test_stale_human_approval_excluded_and_bound_records_match_official_choose():
    rows = [article("a", .01), article("b",.97,2), article("c",.98,1)]
    refs = [ref(rows[0],0,1),ref(rows[1],1,2),ref(rows[2],1,1)]
    h = [human_record(a,r) for a,r in zip(rows,refs)]
    incomplete, _ = select(rows, refs, official_rows=[dict(h[0], c5_output_sha256="0"*64),*h[1:]],
                           strict=False,replicates=1)
    assert incomplete["official"]["current_action_bound_n"] == 2
    assert incomplete["official"]["unbound_reasons"] == {"unbound_current_output": 1}
    assert not incomplete["official"]["calculated"]
    complete, _ = select(rows, refs, official_rows=h,strict=False,replicates=1)
    native = choose(h, policy_grid(), {"selection":72.54})
    assert complete["decision"] == "policy_candidate"
    assert complete["official_priority_ids"] == [native["fp_first"],native["high_first"]]
    assert len(complete["frozen_policies"]) == 1
    assert set(complete["official"]["by_budget"]) == {"72.54","58.03","50.78"}


def test_different_frozen_thresholds_apply_only_to_given_policies():
    rows = [article("a", .15, 3), article("b", .15, 2)]
    controls = {p["id"]:p for p in policy_grid()}
    sealed, priv = verify_sealed(rows,[controls["P01"],controls["P08"]],strict=False)
    assert sealed["difference_between_frozen_paths"] == 1 and priv["differing_cases"] == ["a"]
    assert set(sealed["policies"]) == {"P01","P08"}
    assert "risk" not in sealed["policies"]["P01"]


def test_formal_human_actions_cannot_select_thresholds_when_every_route_is_forced_review():
    rows = [article(x, .99, flags=["repeated_failure"]) for x in ("normal","high","low")]
    refs = [ref(rows[0],0,1),ref(rows[1],1,2),ref(rows[2],1,1)]
    observed = [human_record(a,r) for a,r in zip(rows,refs)]
    selected, _ = select(rows, refs, official_rows=observed, strict=False,replicates=3)
    assert selected["official"]["calculated"]
    assert selected["official_priority_ids"]
    assert selected["all_configurations_request_review_for_every_article"]
    assert selected["decision"] == "human_review_all" and selected["frozen_policies"] == [HUMAN_ALL]
    assert sum(selected["official"]["stability"]["bootstrap_status"].values()) == 3
    with pytest.raises(ValueError,match="joined_reference"):
        verify_sealed([dict(rows[0],y=0)],[HUMAN_ALL],strict=False)


def test_join_groups_preserves_version_and_excludes_raw_metadata():
    from tools.pareto_study.analyze import join_groups
    r = dict(case_id="a",version="v",signals={},rights=False)
    g = dict(case_id="a",version="v",original_group="grp",any_private_field="unused")
    assert join_groups([r], [g]) == [dict(r,group="grp")]
    with pytest.raises(ValueError,match="version_mismatch"):
        join_groups([r],[dict(g,version="v2")])
    with pytest.raises(ValueError,match="extra_group"):
        join_groups([r],[g,dict(g,case_id="b")])


def test_rights_rejections_cannot_dominate_eligible_policy_before_the_frontier():
    from tools.pareto_study.analyze import _shadow_select
    # Both policies have zero initial reference risks. The former removes both
    # review requests only by returning "unavailable", the latter legitimately
    # routes one article to no display and one to review.
    vectors = {"unavailable": (0, 0, 0, 0, 2, 0), "useful": (0, 0, 0, 1, 0, 1)}
    eligible, winners, reason, _ = _shadow_select(vectors, {"unavailable": b"00", "useful": b"10"})
    assert eligible == ["useful"] and winners == ["useful", "useful"] and reason is None


def test_cli_hashes_exact_selection_and_sealed_input_and_no_sealed_reference(tmp_path):
    import hashlib
    import os
    from pathlib import Path
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(root), str(root/"src"))))
    def write(name, records, ending):
        data = ending.join(json.dumps(r).encode() for r in records) + ending
        p = tmp_path/name
        p.write_bytes(data)
        return p, hashlib.sha256(data).hexdigest()

    obs = [article(f"synthetic-{i}", .8, flags=["repeated_failure"], evidence=None, reached=False)
           for i in range(300)]
    selection, hs = write("selection.jsonl", obs, b"\r\n")
    reference, hr = write("reference.jsonl", [ref(a, int(i >= 16), 2 if 16 <= i < 26 else 1)
                                              for i, a in enumerate(obs[:30])], b"\n")
    second, hz = write("sealed.jsonl", [dict(a, case_id="new-" + a["case_id"],
                                             group="new-" + a["group"]) for a in obs], b"\n")
    command = [sys.executable, "-m", "tools.pareto_study.analyze"]
    selected = tmp_path/"selection-output"
    sealed = tmp_path/"new-holdout-output"
    subprocess.run(command+["selection","--rows",str(selection),"--references",str(reference),
                            "--out",str(selected)],check=True,env=env,cwd=root)
    result = json.loads((selected/"public.json").read_text())
    assert result["lineage"] == {"observations_sha256":hs, "reference_sha256":hr}
    frozen = tmp_path/"frozen.json"
    frozen.write_text(json.dumps(result["frozen_policies"]))
    def sha(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()
    def save(name, value):
        path = tmp_path/name
        path.write_text(json.dumps(value))
        return path
    stage_hashes = dict(runtime_sha256="1"*64, service_source_sha256="2"*64,
                        runner_sha256="3"*64, prompt_sha256="4"*64)
    shared = dict(input_sha256="5"*64, crt_sha256="6"*64)
    freeze = save("second.json", dict(
        shared, **stage_hashes, schema="CLUE-frozen-new-300-route-only-v1", code_sha="e"*40,
        policy_ids=[p["id"] for p in result["frozen_policies"]], policies_sha256=sha(frozen),
        selection_output_sha256=sha(selected/"public.json"), observations_sha256=hs,
        first_protocol_sha256="7"*64, model_fingerprint="test-fingerprint"))
    run = save("run.json", dict(shared, **stage_hashes, stage="sealed", status="completed",
        complete=True, article_count=300, freeze_sha256=sha(freeze), policies_sha256=sha(frozen),
        code_sha="e"*40, fingerprint="test-fingerprint", scores_sha256="8"*64))
    complete_data = dict(article_count=300, run_sha256=sha(run), scores_sha256="8"*64)
    done = save("complete.json", complete_data)
    receipt_data = dict(shared, stage="sealed", observations_sha256=hz, runtime_receipt_sha256=sha(run),
                        scores_sha256="8"*64, protocol_sha256="7"*64, original_groups_sha256=None)
    receipt = save("observation.json", receipt_data)
    proofs = ["--observation-receipt",str(receipt),"--run-receipt",str(run),
              "--completion",str(done),"--second-freeze",str(freeze)]
    subprocess.run(command+["sealed","--rows",str(second),"--selection-public",str(selected/"public.json"),
                            "--frozen-policies",str(frozen),*proofs,"--out",str(sealed)],check=True,env=env,cwd=root)
    assert json.loads((sealed/"public.json").read_text())["lineage"] == {
        "observations_sha256":hz, "reference_sha256":None}
    from tools.pareto_study.analyze import sealed_files
    args = (receipt, run, done, freeze, frozen, selected/"public.json")
    with pytest.raises(ValueError, match="mismatch:observations"):
        sealed_files(selection, *args)
    for override, error in [
        (dict(stage="selection", observations_sha256=hs), "wrong_sealed_stage"),
        (dict(scores_sha256="9"*64), "mismatch:scores"),
        (dict(crt_sha256="9"*64), "mismatch:crt"),
        (dict(input_sha256="9"*64), "mismatch:source"),
        (dict(runtime_receipt_sha256="9"*64), "mismatch:completed_run"),
    ]:
        save("observation.json", dict(receipt_data, **override))
        with pytest.raises(ValueError, match=error):
            sealed_files(second, *args)
    save("observation.json", receipt_data)
    save("complete.json", dict(complete_data, run_sha256="0"*64))
    with pytest.raises(ValueError, match="mismatch:completed_run"):
        sealed_files(second, *args)
