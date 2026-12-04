import json
from copy import deepcopy
from types import SimpleNamespace

import pytest

from clue.core import digest
from clue.models import hash_file
from tools.article_study.action_actor_trial import (
    CONTROLS, check_cases, compare_roles, events, locked_inputs, reviewed, summarize,
    trial_row, validate_generation,
)


def item(key="a", group="g", cohort="heldout", role="support", traits=(), other=()):
    a = dict(case_id=key, title=key + "의 거래", body="가가 발표했다. 나가 참여했다.", version="v",
             local_inference=True, quotation=False)
    c = dict(case_id=key, version="v", title=a["title"], cohort=cohort, group=group,
             slice="actor_roles", control_traits=list(traits), edges=[dict(
                 role=role, sufficient=[] if role == "insufficient" else [[1]], wrong_actor_evidence=list(other))])
    return a, c


def record(a, c, *, support=(1,), counter=(), status="pass", reason=None, actor="matched",
           formatted=True, preview=None, source_reviews=None):
    link = {"part": 1, "support": list(support), "counter": list(counter)}
    raw = {"proposal": {"links": [link]}, "trace": {"raw": "fixture"}}
    cand = {"support": list(support), "counter": list(counter)} if formatted else None
    if preview is None:
        preview = link
    coverage = [dict(preview, claim=a["title"])]
    stage = "05_candidate_contract" if reason in ("no_evidence", "invalid_sentence_list") else "05_claim_coverage"
    first = {"candidate": cand, "first_generation": {"format_complete": formatted},
             "first_raw_sha256": "fixture-hash", "source_record_digest": digest(raw),
             "gate": {"stage": "04_first_response" if status == "not_run" else stage,
                      "status": status, "reason": reason, "preview": {"coverage": coverage} if status == "pass" else None}}
    def actor_check(article, original_links):
        assert article == a and original_links == [link]
        assert actor is not None, "actor check must not run on failed input or empty evidence"
        return {"decision": "hold" if actor == "mismatch" else "retain", "claims": [{"part": 1, "status": actor}]}

    return trial_row(a, c, raw, first, actor_check, source_reviews or {}, set())


def test_check_frozen_single_claim_group_and_sources():
    a, c = item("a", other=(2,))
    b, d = item("b")
    articles, cases = {"a": a, "b": b}, {"a": c, "b": d}
    check_cases(articles, cases)
    for field, value in (("version", "old"), ("group", "pretend-independent"), ("cohort", "regression"),
                         ("title", "다른 제목"), ("edges", [{"role": "support", "sufficient": [[False]]}]),
                         ("expected_role", "counter"),
                         ("edges", [{"role": "support", "sufficient": [[1]], "wrong_actor_evidence": [1]}])):
        changed = deepcopy(cases)
        changed["b"][field] = value
        with pytest.raises(ValueError):
            check_cases(articles, changed)
    with pytest.raises(ValueError):
        check_cases(dict(articles, a=dict(a, local_inference=False)), cases)
    with pytest.raises(ValueError):
        check_cases(dict(articles, b=dict(b, title=a["title"])), dict(cases, b=dict(d, title=a["title"])))


@pytest.mark.parametrize("opposite", [[], [3]], ids=["counter_only", "mixed_roles"])
def test_unregistered_counter_reread_requires_no_opposing_support(opposite):
    article, case = item(role="counter")
    article["body"] += " 다가 언급했다."
    edge = case["edges"][0]
    link = {"support": opposite, "counter": [2]}
    assert compare_roles(link, edge)["verdict"] == "unresolved"
    article_hash = digest(article)
    key = digest([article_hash, 1, link])
    review = {"article_hash": article_hash, "part": 1, "links": link,
              "verdict": "correct_counter", "wrong_actor_support": False,
              "reason": "원문 재독에서 두 번째 문장의 반박을 확인", "source_ids": [2]}
    if opposite:
        with pytest.raises(ValueError, match="conflicting source-keyed reread"):
            reviewed(article, link, edge, {key: review}, set())
    else:
        used = set()
        result = reviewed(article, link, edge, {key: review}, used)
        assert result["verdict"] == "correct_counter" and used == {key}


def test_unknown_alternative_and_actor_cause_are_separate():
    _, c = item(role="counter", other=(2,))
    edge = c["edges"][0]
    grade = lambda s, k: compare_roles({"support": s, "counter": k}, edge)
    assert grade([1], [])["verdict"] == "wrong_support" and not grade([1], [])["wrong_actor_support"]
    assert grade([2], [])["wrong_actor_support"] is True
    assert grade([], [2])["verdict"] == "unresolved"
    assert grade([], [1])["verdict"] == "correct_counter"
    assert grade([], [])["verdict"] == "missing"
    assert compare_roles({"support": [1, 2], "counter": []}, {"role": "support", "sufficient": [[1]]})["verdict"] == "unresolved"


def test_unregistered_bundle_reread_binds_exact_source_and_role():
    a, c = item()
    link = {"support": [2], "counter": []}
    key = digest([digest(a), 1, link])
    row = {"key": key, "article_hash": digest(a), "part": 1, "links": link, "source_ids": [2],
           "reason": "시험 지정 원문 대조", "verdict": "correct_support", "wrong_actor_support": False}
    used = set()
    assert reviewed(a, link, c["edges"][0], {key: row}, used)["basis"] == "source_reread" and used == {key}
    for field, value in (("article_hash", "other"), ("part", True), ("source_ids", [3]),
                         ("links", {"support": [], "counter": [2]}), ("wrong_actor_support", True)):
        with pytest.raises(ValueError):
            reviewed(a, link, c["edges"][0], {key: dict(row, **{field: value})}, set())


def test_veto_separates_actual_bad_preview_from_already_held_input():
    a, c = item(role="insufficient", other=(1,))
    formerly_pass = record(a, c, actor="mismatch")
    already_held = record(a, c, status="held", reason="unsupported_title_part", actor="mismatch")
    assert {"first_wrong_actor_support", "blocked_wrong_actor", "wrong_actor_preview_blocked"} <= events(formerly_pass)
    assert {"blocked_wrong_actor", "blocked_wrong_actor_already_held"} <= events(already_held)
    assert "wrong_actor_preview_blocked" not in events(already_held)
    assert formerly_pass["treatment"]["preview_sha256"] is None
    assert formerly_pass["treatment"]["baseline_gate_sha256"] == digest(formerly_pass["baseline"])
    assert summarize([formerly_pass])["unchanged"]["stage_4_nominations_corrected"] == 0


def test_visible_roles_are_rescored_after_gate_prunes_an_initial_nomination():
    a, c = item(role="support", other=(2,))
    row = record(a, c, support=(1, 2), actor="mismatch", preview={"support": [1], "counter": []})
    assert row["first_grade"]["verdict"] == "unresolved" and row["first_grade"]["registered_support_present"]
    assert row["first_grade"]["wrong_actor_sentence_ids"] == [2] and not row["first_grade"]["wrong_actor_support"]
    assert {"first_mixed_actor_evidence", "correct_preview_lost", "veto_removed_registered_support"} <= events(row)
    assert not {"blocked_wrong_actor", "wrong_actor_preview_blocked"} & events(row)
    assert summarize([row])["adoption"]["technical_evidence"] == "reject_observed_harm"


def test_incomplete_empty_or_nonexistent_numbers_do_not_establish_a_subject_error():
    a, c = item(role="insufficient", other=(1,))
    for r, why in (
        (record(a, c, support=(1, 2, 3), actor=None, status="held", reason="invalid_sentence_list"), "contract_before_semantic"),
        (record(a, c, actor=None, status="not_run", reason="first_grammar_incomplete", formatted=False), "first_invalid_or_incomplete"),
        (record(a, c, support=(), actor=None, status="held", reason="no_evidence"), "empty_before_semantic"),
    ):
        flags = events(r)
        assert {"actor_not_run", why} <= flags and "first_any_wrong_support" not in flags
    assert "retained_correct_support_unresolved" in events(record(*item(), actor="unresolved"))


def test_valid_three_item_04_is_scored_even_when_05_rejects_count_before_semantics():
    a, c = item(role="insufficient", other=(1, 2, 3))
    a["body"] += " 다가 공시했다."
    row = record(a, c, support=(1, 2, 3), actor="mismatch", status="held", reason="invalid_sentence_list")
    assert row["first_grade"]["verdict"] == "wrong_support" and row["first_grade"]["wrong_actor_support"]
    assert {"first_graded_despite_05_count_limit", "contract_before_semantic", "blocked_wrong_actor",
            "blocked_wrong_actor_already_held_for_count"} <= events(row)
    assert "wrong_actor_preview_blocked" not in events(row)
    # Only one of three has a verified different actor. The title is unsupported,
    # but the cause across all the nominated support is not established.
    c["edges"][0]["wrong_actor_evidence"] = [1]
    mixed = record(a, c, support=(1, 2, 3), actor="unresolved", status="held", reason="invalid_sentence_list")
    assert mixed["first_grade"]["verdict"] == "wrong_support" and not mixed["first_grade"]["wrong_actor_support"]
    assert {"first_any_wrong_support", "first_mixed_actor_evidence"} <= events(mixed)
    assert "missed_wrong_actor" not in events(mixed)
    link = {"support": [1, 2, 3], "counter": []}
    key = digest([digest(a), 1, link])
    reread = {"article_hash": digest(a), "part": 1, "links": link, "verdict": "wrong_support",
              "wrong_actor_support": True, "reason": "시험용 최초 지목 재독", "source_ids": [1]}
    with pytest.raises(ValueError):
        reviewed(a, link, c["edges"][0], {key: reread}, set())
    complete = reviewed(a, link, c["edges"][0], {key: dict(reread, source_ids=[1, 2, 3])}, set())
    assert complete["wrong_actor_support"] and complete["wrong_actor_sentence_ids"] == [1, 2, 3]


def test_adoption_requires_two_groups_real_preview_and_actual_coverage_for_each_trait():
    records = []
    for i in range(2):
        a, c = item(key="bad" + str(i), group="group" + str(i), role="insufficient", other=(1,))
        records.append(record(a, c, actor="mismatch"))
    for trait in CONTROLS:
        a, c = item(key=trait, group=trait, traits=[trait])
        records.append(record(a, c))
    assert summarize(records)["adoption"]["decision"] == "candidate"
    one_group = [dict(records[0]), dict(records[1], group=records[0]["group"]), *records[2:]]
    assert summarize(one_group)["adoption"]["decision"] == "hold"
    no_joint_coverage = [r for r in records if r["case_id"] != "joint"]
    a, c = item("joint", "joint", traits=["joint"])
    assert summarize([*no_joint_coverage, record(a, c, actor="unresolved")])["adoption"]["decision"] == "hold"
    assert summarize([*no_joint_coverage, record(a, dict(c, cohort="regression"))])["adoption"]["decision"] == "hold"
    no_visible = [record(*item("bad" + str(i), str(i), role="insufficient", other=(1,)),
                         actor="mismatch", status="held", reason="unsupported_title_part") for i in range(2)]
    assert not summarize([*no_visible, *records[2:]])["adoption"]["checks"]["actual_wrong_actor_preview_reduced"]
    no_reduction = [record(*item("bad" + str(i), str(i), role="insufficient", other=(1,)),
                           actor="unresolved") for i in range(2)]
    assert summarize([*no_reduction, *records[2:]])["adoption"]["technical_evidence"] == "reject_recovery_below_target"
    assert summarize(no_joint_coverage)["adoption"]["technical_evidence"] == "hold_insufficient_evidence"
    bad_veto = record(*item("incorrect-veto", "normal"), actor="mismatch")
    assert summarize([*records, bad_veto])["adoption"]["technical_evidence"] == "reject_observed_harm"


def test_generation_eos_and_raw_exact_hash_are_required(tmp_path):
    env = {"schema": {"eos_token_ids": [27]}}
    trace = {"format_complete": True, "ended_with_eos": True, "output_token_ids": [1, 27],
             "generated_tokens": 2, "raw": "{}"}
    validate_generation({"trace": trace}, env)
    for field, value in (("ended_with_eos", False), ("output_token_ids", [1, 28]), ("generated_tokens", 9),
                         ("request_error", "truncated"), ("raw", None)):
        with pytest.raises(ValueError):
            validate_generation({"trace": dict(trace, **{field: value})}, env)
    args = SimpleNamespace(articles=tmp_path/"articles.jsonl", cases=tmp_path/"cases.json",
                           ax_run=tmp_path, lock=tmp_path/"lock.json")
    paths = dict(articles_sha256=args.articles, cases_sha256=args.cases, ax_raw_sha256=tmp_path/"raw.jsonl",
                 ax_environment_sha256=tmp_path/"environment.json")
    for path in paths.values():
        path.write_text("{}\n")
    args.lock.write_text(json.dumps({k: hash_file(p) for k,p in paths.items()}))
    locked_inputs(args)
    for path in paths.values():
        path.write_text("[]\n")
        with pytest.raises(ValueError):
            locked_inputs(args)
        path.write_text("{}\n")
