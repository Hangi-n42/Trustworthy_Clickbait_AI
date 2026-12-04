import concurrent.futures
import copy
import threading

import pytest

from clue.core import checked_preview, digest, read_json, strict_json, validate_article
from clue.demo import demo, fixture
from clue.evaluation import (
    cp,
    freeze,
    metrics,
    prior,
    sealed,
    seal_inputs,
    seal_reference,
)
from clue.experiments import compare_suite, environment_replay
from clue.operations import Runtime
from clue.policy import (
    calibrated,
    fit_crt,
    grid,
    initial_crt,
    route,
    signals,
    platt,
    validate_thresholds,
)


@pytest.fixture
def ops(tmp_path):
    now = [100.0]
    d = tmp_path / "ops"
    r = Runtime.create(d, True, lambda: now[0])
    keys = [(d / (s + ".key")).read_text() for s in ("tech", "primary", "lead")]
    c = initial_crt()
    c.update(
        id="control",
        fingerprint="synthetic-fixture",
        calibration={"ax": [1.0, 0.0], "alt": [1.0, 0.0]},
    )
    r.configure(keys[2], c, 1)
    yield r, *keys, c, now
    r.close()


def auth(r, l, c, now, cap=8):
    r.configure(l, c, 2)
    r.authorize(
        l,
        [1, 2, 3],
        now[0] + 100,
        cap,
        now[0] + 90,
        {"mode": "injected", "crt": digest(c), "scopes": [1, 2, 3]},
    )


def approve(r, k, case, choice="preview"):
    h = r.blind(k, case)["hash"]
    r.review(k, case, h, "lock", choice, "source")
    r.review(k, case, h, "reveal")
    return r.review(k, case, h, "decide", choice, "verified")


@pytest.mark.parametrize("detected_at", ["intake", "pending", "preview"])
def test_source_conflict_survives_late_work_and_requires_new_version(ops, detected_at):
    ledger, technical, reviewer, _, _, _ = ops
    article, scores = fixture("revision", 0.98, 2)
    stamp = ledger.receive(technical, article)
    if detected_at != "intake":
        ledger.submit(technical, article, scores, stamp)
        stamp = ledger.case("revision")["hash"]
    if detected_at == "pending":
        ledger.review(reviewer, "revision", stamp, "lock", "preview", "검토 시작")
        ledger.review(reviewer, "revision", stamp, "reveal")
    if detected_at == "preview":
        assert approve(ledger, reviewer, "revision") == "preview"
    conflict = dict(article, body=article["body"] + " 정정된 내용.")
    worker = Runtime(ledger.path)
    try:
        assert ledger.receive(technical, conflict) is None
        assert worker.receive(technical, article, stamp) is None
        assert worker.reader("revision")["state"] == "withdrawn"
        assert "original" not in worker.original("revision")
        with pytest.raises(ValueError, match="source_version_quarantined"):
            worker.submit(technical, article, scores, stamp)
        with pytest.raises(ValueError, match="source_version_quarantined"):
            worker.live(
                technical, article, lambda: pytest.fail("quarantined model ran")
            )
        with pytest.raises(ValueError, match="not_in_review"):
            worker.review(reviewer, "revision", stamp, "decide", "preview", "이전 결정")
        revised = dict(conflict, version="2")
        updated = dict(scores, article_hash=digest(revised))
        assert worker.ingest_cached(technical, revised, updated, stamp) == "pending"
        assert "preview" not in worker.reader("revision")
        with pytest.raises(ValueError, match="stale_or_shadow"):
            worker.review(reviewer, "revision", stamp, "decide", "preview", "이전 결정")
        assert approve(worker, reviewer, "revision") == "preview"
        assert worker.reader("revision")["version"] == "2"
        assert worker.original("revision")["original"] == revised["body"]
    finally:
        worker.close()


def test_existing_ledger_quarantines_legacy_conflicts_only(ops):
    ledger, technical, reviewer, _, _, _ = ops
    for case in ("affected", "other"):
        article, scores = fixture(case, 0.98, 2)
        ledger.ingest_cached(technical, article, scores)
        approve(ledger, reviewer, case)
    stamp = ledger.case("affected")["hash"]
    # Historical releases could republish after recording this withdrawal.
    ledger.log(
        "tech",
        "affected",
        "withdrawn",
        reason="TRG-01 same version carries different content",
        hash=stamp,
    )
    ledger.db.execute("ALTER TABLE versions DROP COLUMN quarantined")
    ledger.db.execute("PRAGMA user_version=0")
    migrated = Runtime(ledger.path)
    try:
        assert migrated.reader("affected")["state"] == "withdrawn"
        assert migrated.receive(technical, ledger.case("affected")["article"]) is None
        assert migrated.reader("other")["state"] == "preview"
        assert migrated.original("other")["original"] == article["body"]
    finally:
        migrated.close()


def test_current_source_conflict_after_another_worker_finishes(ops):
    ledger, technical, reviewer, _, _, _ = ops
    article, scores = fixture("race", 0.98, 2)
    intake = ledger.receive(technical, article)
    worker = Runtime(ledger.path)
    try:
        worker.submit(technical, article, scores, intake)
        assert approve(worker, reviewer, "race") == "preview"
        with pytest.raises(ValueError, match="stale_source_update"):
            ledger.receive(technical, dict(article, version="2"), intake)
        assert worker.reader("race")["state"] == "preview"
        assert (
            ledger.receive(
                technical, dict(article, body=article["body"] + " 변경."), intake
            )
            is None
        )
    finally:
        worker.close()
    reopened = Runtime(ledger.path)
    try:
        assert reopened.reader("race")["state"] == "withdrawn"
        assert "original" not in reopened.original("race")
        assert reopened.receive(technical, article, intake) is None
        with pytest.raises(ValueError, match="source_version_quarantined"):
            reopened.submit(technical, article, scores, intake)
    finally:
        reopened.close()


def test_states_and_incident(tmp_path):
    result = demo(tmp_path / "one")
    doc = read_json(result["report"])
    assert len(doc["steps"]) == 13
    assert set(s["reader"] for s in doc["steps"]) == {
        "preview",
        "none",
        "unavailable",
        "withdrawn",
    }
    assert doc["incident"]["new_grant"] is None
    steps = {s["step"]: s for s in doc["steps"] if s["case_id"] == "A"}
    correction = steps["source correction received"]
    assert correction["correction"]["reason"] in correction["list_screen"]
    assert correction["correction"]["reason"] in correction["detail_screen"]
    assert "뒷받침하는 본문" not in correction["detail_screen"]
    assert "다르게 서술한 본문" in steps["corrected source reapproved"]["detail_screen"]


def citation_calibration():
    raw, refs = [], []
    for case_id, group, split, changed in [
        ("low", "first", "calibration", False),
        ("copy", "first", "calibration", False),
        ("high", "second", "calibration", True),
        ("other", "third", "selection", True),
    ]:
        _, result = fixture(case_id, 0.99 if changed else 0.01)
        result["errors"]["evidence"] = "no_evidence"
        raw.append(result)
        refs.append(dict(case_id=case_id, group=group, split=split, part=1, changed=changed))
    return raw, refs


def test_citation_failure_counts_distinct_calibration_groups_without_forcing_routes():
    raw, refs = citation_calibration()
    same_group, _ = fit_crt(raw[:2], refs[:2])
    assert not same_group.get("repeated_citation_groups") and not same_group["exclude"]
    crt, _ = fit_crt(raw, refs)
    assert crt["repeated_citation_groups"] == {"no_evidence": 2}
    assert crt["exclude"] == []
    for p, impact, expected in [(0.01, 1, "none"), (0.50, 2, "review"), (0.99, 2, "preview"), (0.99, 3, "review")]:
        _, result = fixture("new", p, impact)
        s = signals(result, crt)
        assert s["flags"] == [] and route(s, crt["thresholds"]) == expected


def test_verified_migration_preserves_other_controls_and_checks_active_policy(ops):
    db, technical, _, lead, active, now = ops
    raw, refs = citation_calibration()
    fitted, _ = fit_crt(raw, refs)
    legacy_template = dict(initial_crt(), fingerprint=fitted["fingerprint"], calibration=fitted["calibration"],
                           exclude=["all"], provenance="engineering restriction pending fresh-group retest: no_evidence")
    old = dict(legacy_template, id="dev-" + digest([legacy_template, ["first", "second"]])[:16])
    new, _ = fit_crt(raw, refs, replace_repeat_crt=old)
    assert old["exclude"] == ["all"] and new["exclude"] == []
    assert {k for k in old.keys() | new.keys() if old.get(k) != new.get(k)} == {
        "id", "provenance", "exclude", "repeated_citation_groups",
    }
    with pytest.raises(ValueError, match="verified_calibration_repeat_exclusion"):
        fit_crt(raw, refs, replace_repeat_crt=dict(old, provenance="manual incident stop"))
    with pytest.raises(ValueError, match="verified_calibration_repeat_exclusion"):
        fit_crt(raw, refs, replace_repeat_crt=dict(old, exclude=["all", "3"]))
    changed_scores = copy.deepcopy(raw)
    changed_scores[0]["alt"]["raw"] = 0.75
    with pytest.raises(ValueError, match="does_not_match_source"):
        fit_crt(changed_scores, refs, replace_repeat_crt=old)
    auth(db, lead, old, now)
    before = db.get("epoch")
    with pytest.raises(ValueError, match="active_crt_changed"):
        db.configure(lead, new, 1, expected_crt=digest(active))
    assert db.get("crt") == old and db.get("grant") and db.get("epoch") == before
    challenger = {k: v for k, v in new.items() if k != "repeated_citation_groups"}
    challenger["id"] = "shadow-no-audit-metadata"
    db.configure(lead, new, 1, [challenger], expected_crt=digest(old))
    assert db.get("epoch") == before + 1 and db.get("grant") is None
    a, r = fixture("post-migration", 0.99, 2)
    assert db.ingest_cached(technical, a, r) == "pending"
    assert db.case(a["case_id"])["target"] == "preview" and "preview" not in db.reader(a["case_id"])


def test_rejected_citations_stay_local_through_monitor_and_release_gates(ops):
    db, tech, _, lead, _, now = ops
    raw, refs = citation_calibration()
    crt, _ = fit_crt(raw, refs)
    auth(db, lead, crt, now)
    for case_id in ("rejected-first", "rejected-second"):
        a, r = fixture(case_id, 0.99, 2)
        r.update(candidate=None, errors={"evidence": "no_evidence"})
        assert db.ingest_cached(tech, a, r) == "pending"
        assert db.case(case_id)["preview"] is None and "preview" not in db.reader(case_id)
        event = next(x for x in db.event_rows(tech, case_id) if x["kind"] == "route")
        assert event["data"]["evidence_error"] == "no_evidence"
    epoch = db.get("epoch")
    alert = {"repeat_error": True, "repeat_error_kind": "citation_rejected"}
    assert db.monitor(tech, alert) is None
    assert not db.get("stopped") and db.get("epoch") == epoch and db.get("grant")
    assert db.ingest_cached(tech, *fixture("clean-low", 0.01)) == "none"
    assert db.ingest_cached(tech, *fixture("clean-high", 0.99, 2)) == "preview"
    assert "preview" in db.reader("clean-high")
    a, r = fixture("rights", 0.99, 2)
    a["quotation"] = False
    r["article_hash"] = digest(a)
    assert db.ingest_cached(tech, a, r) == "pending" and "preview" not in db.reader("rights")
    for name, expected in [("p2","suspected_P2"), ("disagreement","TRG-11"), ("missing","unknown_impact")]:
        a, r = fixture(name, 0.01)
        if name == "p2":
            r["scores"]["dq1b"]["score"] = 0.95
        elif name == "disagreement":
            r["alt"]["raw"] = 0.99
        else:
            del r["scores"]["dq5"]
        db.ingest_cached(tech, a, r)
        case = db.case(name)
        assert case["target"] == "review" and expected in case["sig"]["flags"]
    assert db.monitor(tech, dict(alert, global_model_down=True))
    assert db.get("stopped") and db.reader("clean-high")["state"] == "withdrawn"


def test_reader_revision_notice_follows_the_last_visible_version(ops):
    ledger, tech, reviewer, _, _, now = ops
    article, scores = fixture("published", 0.98, 2)
    ledger.ingest_cached(tech, article, scores)
    assert approve(ledger, reviewer, "published") == "preview"
    before = ledger.case("published")["hash"]
    now[0] += 10
    second = dict(article, version="2", body=article["body"] + " 원문 수정.")
    marker = ledger.receive(tech, second, before)
    note = ledger.reader("published")["correction"]
    assert note["previous_version"] == "1" and note["time"] == now[0]
    assert note["reason"] in ledger.reader_screen() and note[
        "reason"
    ] in ledger.reader_screen("published")
    assert "UTC" in ledger.reader_screen("published")
    assert "preview" not in ledger.reader("published")
    third = dict(second, version="3", body=second["body"] + " 추가 수정.")
    ledger.ingest_cached(tech, third, dict(scores, article_hash=digest(third)), marker)
    assert ledger.reader("published")["correction"] == note
    current = ledger.case("published")["hash"]
    assert ledger.receive(tech, third) == current
    with pytest.raises(ValueError, match="stale_or_shadow"):
        ledger.review(reviewer, "published", before, "decide", "preview", "이전 승인")
    reopened = Runtime(ledger.path, ledger.clock)
    try:
        assert reopened.reader("published")["correction"] == note
        assert approve(reopened, reviewer, "published") == "preview"
        assert "correction" not in reopened.reader("published")
        assert reopened.reader("published")["version"] == "3"
    finally:
        reopened.close()


def test_no_public_correction_for_an_article_never_shown(ops):
    ledger, tech, _, _, _, _ = ops
    a, r = fixture("hidden", 0.98, 2)
    ledger.ingest_cached(tech, a, r)
    assert "correction" not in ledger.reader("hidden")
    ledger.receive(tech, dict(a, version="2"), ledger.case("hidden")["hash"])
    assert "correction" not in ledger.reader("hidden")
    assert "이전 설명" not in ledger.reader_screen("hidden")


@pytest.mark.parametrize("body", [None, "", "   ", 17])
def test_incomplete_revision_withdraws_until_same_version_is_filled(ops, body):
    db, tech, primary, _, _, _ = ops
    a, r = fixture("arrival", 0.98, 2)
    db.ingest_cached(tech, a, r)
    assert approve(db, primary, "arrival") == "preview"
    before = db.case("arrival")["hash"]
    notice = dict(a, version="2", body=body)
    with pytest.raises(ValueError, match="stale_source_update"):
        db.receive(tech, notice, "older-analysis")
    with pytest.raises(PermissionError):
        db.receive(primary, notice, before)
    assert db.reader("arrival")["state"] == "preview"
    receipt = db.live(
        tech, notice, lambda: pytest.fail("incomplete source ran"), before
    )
    marker = receipt["hash"]
    assert receipt["state"] == "unavailable"
    assert db.reader("arrival")["correction"]["previous_version"] == "1"
    assert "본문 근거 펼치기" not in db.reader_screen()
    assert "원문 1번째 문장" not in db.reader_screen("arrival")
    assert "original" not in db.original("arrival")
    assert db.receive(tech, notice, before) == marker
    with pytest.raises(ValueError):
        db.review(primary, "arrival", before, "decide", "preview", "outdated")
    revised = dict(a, version="2", body=a["body"] + "\n추가 설명.")
    with pytest.raises(ValueError, match="stale_source_update"):
        db.receive(tech, revised, before)
    assert (
        db.ingest_cached(tech, revised, dict(r, article_hash=digest(revised)), marker)
        == "pending"
    )
    assert "preview" not in db.reader("arrival")
    assert approve(db, primary, "arrival") == "preview"
    with pytest.raises(ValueError):
        db.receive(tech, notice, before)
    assert db.original("arrival")["original"] == revised["body"]


def test_identity_only_revision_retires_old_work_and_cannot_roll_back(ops):
    db, tech, primary, _, _, _ = ops
    a, r = fixture("notice", 0.98, 2)
    db.ingest_cached(tech, a, r)
    assert approve(db, primary, "notice") == "preview"
    before = db.case("notice")["hash"]
    notice = {"case_id": "notice", "version": "2"}
    assert db.ingest_cached(tech, notice, r, before) == "unavailable"
    marker = db.case("notice")["hash"]
    assert db.reader("notice")["version"] == "2"
    with pytest.raises(ValueError):
        db.submit(tech, a, r, marker)
    third = dict(a, version="3")
    db.ingest_cached(tech, third, dict(r, article_hash=digest(third)), marker)
    current = db.case("notice")["hash"]
    with pytest.raises(ValueError):
        db.receive(tech, dict(a, version="2"), current)
    assert db.reader("notice")["version"] == "3"


def test_empty_revision_already_stored_before_upgrade_can_be_filled(ops):
    db, tech, primary, _, _, _ = ops
    a, r = fixture("previously-empty", 0.98, 2)
    empty = dict(a, body="")
    db.submit(tech, empty, dict(r, article_hash=digest(empty)))
    before = db.case(a["case_id"])["hash"]
    assert db.ingest_cached(tech, a, r, before) == "pending"
    assert approve(db, primary, a["case_id"]) == "preview"


def test_prior_manual_withdrawal_keeps_its_time_without_exposing_review_notes(ops):
    ledger, tech, reviewer, _, _, now = ops
    article, scores = fixture("separate-withdrawal", 0.98, 2)
    ledger.ingest_cached(tech, article, scores)
    assert approve(ledger, reviewer, article["case_id"]) == "preview"
    stamp = ledger.case(article["case_id"])["hash"]
    ledger.withdraw(tech, article["case_id"], "내부 재현 로그 참조")
    withdrawn_at = now[0]
    now[0] += 12
    ledger.receive(tech, dict(article, version="2"), stamp)
    notice = ledger.reader(article["case_id"])["correction"]
    assert notice["time"] == withdrawn_at
    assert notice["reason"] == "이전 설명을 철회했습니다."
    assert "내부 재현 로그" not in ledger.reader_screen(article["case_id"])


def test_policy_change_hides_the_display_before_a_later_source_update(ops):
    ledger, tech, reviewer, lead, crt, now = ops
    article, scores = fixture("policy-before-edit", 0.98, 2)
    ledger.ingest_cached(tech, article, scores)
    assert approve(ledger, reviewer, article["case_id"]) == "preview"
    stamp = ledger.case(article["case_id"])["hash"]
    now[0] += 10
    ledger.configure(lead, crt, 1)
    loss = ledger.reader(article["case_id"])
    assert loss["state"] == "withdrawn" and loss["time"] == now[0]
    assert "공개 권한" in loss["reason"]
    assert "correction" not in loss and "preview" not in loss
    now[0] += 25
    ledger.receive(tech, dict(article, version="2"), stamp)
    reopened = Runtime(ledger.path, ledger.clock)
    try:
        notice = reopened.reader(article["case_id"])["correction"]
        assert notice == {
            "previous_version": article["version"],
            "reason": loss["reason"],
            "time": loss["time"],
        }
        for view in (
            reopened.reader_screen(),
            reopened.reader_screen(article["case_id"]),
        ):
            assert notice["reason"] in view and "00:01:50 UTC" in view
            assert "내부" not in view and "기사가 수정되어" not in view
    finally:
        reopened.close()


@pytest.mark.parametrize(
    "malformed", ['{"score":0,"score":1}', '{"x":NaN}', '{"x":Infinity}']
)
def test_malformed_json(malformed):
    with pytest.raises(ValueError):
        strict_json(malformed)


def test_raw_label_is_rejected():
    a, _ = fixture("a")
    a["gold"] = 1
    with pytest.raises(ValueError):
        validate_article(a)


@pytest.mark.parametrize(
    "damage",
    [
        "quote_missing",
        "range",
        "duplicate",
        "altered_claim",
        "unrelated",
        "nonfinite",
        "number",
        "entity",
    ],
)
def test_evidence(damage):
    a, r = fixture("x")
    c = r["candidate"]
    rels = r["relations"]
    if damage == "quote_missing":
        c["support"] = []
    if damage == "range":
        c["support"] = [30]
    if damage == "duplicate":
        c["counter"] = [1]
    if damage == "altered_claim":
        c["claim"] = "other"
    if damage == "unrelated":
        rels[0] = {"entailment": 0.3, "neutral": 0.6, "contradiction": 0.1}
    if damage == "nonfinite":
        rels[0]["entailment"] = float("nan")
    if damage == "number":
        a["title"] = c["claim"] = "이익 99억원"
    if damage == "entity":
        a["title"] = c["claim"] = "삼성전자가 공지를 발표했다."
    with pytest.raises(ValueError):
        checked_preview(a, c, rels)


@pytest.mark.parametrize(
    "reason",
    ["p2", "no_score", "impact_unknown", "conflict", "other_revision", "excluded"],
)
def test_no_auto_none_on_mandatory_flags(ops, reason):
    db, k, _, l, c, now = ops
    if reason == "excluded":
        c = dict(c, id="excluded", exclude=["all"])
    auth(db, l, c, now)
    a, r = fixture("k", 0.01)
    if reason == "p2":
        r["scores"]["dq1b"]["score"] = 0.99
    if reason == "no_score":
        r["scores"]["dq1"]["reason"] = "format_mass"
    if reason == "impact_unknown":
        r["scores"]["dq5"]["score"] = None
    if reason == "conflict":
        r["alt"]["raw"] = 0.99
    if reason == "other_revision":
        r["fingerprint"] = "older"
    assert not db.should_skip(r)
    assert db.submit(k, a, r) == "pending" and db.reader("k")["state"] == "none"
    assert not [x for x in db.event_rows(k, "k") if x["kind"] == "commit"]


def test_none_may_skip_only_when_eligible(ops):
    db, k, _, l, c, now = ops
    a, r = fixture("n", 0.02)
    assert not db.should_skip(r)
    auth(db, l, c, now, 1)
    assert db.should_skip(r)
    r.update(candidate=None, relations=[])
    assert db.submit(k, a, r) == "none"
    assert not db.should_skip(r)
    assert db.get("grant")["remaining"] == 0


@pytest.mark.parametrize(
    "why", ["exhaust", "expire", "audit_due", "absent", "stopped", "phase0"]
)
def test_final_gate_for_both_automatic_branches(ops, why):
    db, k, _, l, c, now = ops
    auth(db, l, c, now, 1)
    if why == "exhaust":
        db.submit(k, *fixture("old", 0.95))
    if why == "expire":
        now[0] += 100
    if why == "audit_due":
        now[0] += 90
    if why == "absent":
        db.availability(l, False)
    if why == "stopped":
        db.stop(k, "stop")
    if why == "phase0":
        db.configure(l, c, 0)
    for j, p in enumerate([0.01, 0.97]):
        key = "new" + str(j)
        a, r = fixture(key, p)
        assert db.submit(k, a, r) not in ("preview", "none")
        assert db.reader(key)["state"] == "none"
        assert not any(x["kind"] == "commit" for x in db.event_rows(k, key))


def test_held_and_approval_lifecycle(ops):
    db, k, pr, l, c, now = ops
    a, r = fixture("one", 0.97, 3)
    auth(db, l, c, now)
    db.submit(k, a, r)
    h = db.case("one")["hash"]
    assert db.reader("one")["state"] == "none"
    with pytest.raises(ValueError):
        db.review(pr, "one", h, "reveal")
    assert approve(db, pr, "one") == "preview"
    assert db.reader("one")["preview"]["quotes"][0]["text"] == a["title"]
    new = dict(a, version="2", body=a["body"] + "\n수정됐다.")
    r2 = dict(r, article_hash=digest(new))
    with pytest.raises(ValueError):
        db.submit(k, new, r2)
    assert db.submit(k, new, r2, h) == "pending"
    with pytest.raises(ValueError):
        db.review(pr, "one", h, "decide", "preview", "old")
    with pytest.raises(ValueError):
        db.submit(k, a, r, db.case("one")["hash"])
    assert db.reader("one")["state"] == "none"
    assert [e["kind"] for e in db.event_rows(k, "one")].count("withdrawn") == 1


def test_technical_role_and_conflicts(ops):
    db, k, pr, l, c, now = ops
    a, r = fixture("d", 0.05, 3)
    db.submit(k, a, r)
    h = db.case("d")["hash"]
    with pytest.raises(PermissionError):
        db.review(k, "d", h, "lock", "preview", "x")
    assert approve(db, l, "d", "preview") == "second"
    with pytest.raises(PermissionError):
        db.review(l, "d", h, "lock", "preview", "self")
    assert db.reader("d")["state"] == "none"
    a, r = fixture("e", 0.04, 3)
    db.submit(k, a, r)
    assert approve(db, pr, "e", "preview") == "second"
    assert approve(db, l, "e", "none") == "held" and db.reader("e")["state"] == "none"


def test_log_access_contaminates_blind_review(ops):
    db, k, pr, l, c, now = ops
    db.submit(k, *fixture("one"))
    db.event_rows(pr, "one")
    h = db.case("one")["hash"]
    with pytest.raises(ValueError, match="prior_detail_access"):
        db.review(pr, "one", h, "lock", "preview", "already seen")


def test_rights_and_missing_body(ops):
    db, k, pr, l, c, now = ops
    for v in ("body", "local_inference", "quotation"):
        a, r = fixture(v)
        a[v] = "" if v == "body" else False
        r["article_hash"] = digest(a)
        db.submit(k, a, r)
        if v == "quotation":
            with pytest.raises(ValueError):
                approve(db, pr, v, "preview")
        else:
            assert db.reader(v)["state"] == "unavailable"
        assert "preview" not in db.reader(v)


@pytest.mark.parametrize(
    "count,seconds,blocked", [(4, 1800, False), (5, 0, True), (1, 1801, True)]
)
def test_capacity_edges(ops, count, seconds, blocked):
    db, k, pr, l, c, now = ops
    for i in range(count):
        db.submit(k, *fixture(str(i)))
    now[0] += seconds
    assert bool(db.blocked()) == blocked
    if blocked and count == 5:
        assert approve(db, pr, "0") == "ready" and db.reader("0")["state"] == "none"
        # Explicit recheck after queue dropped, never a time-based release.
        assert db.release_ready(pr, "0", db.case("0")["hash"]) == "preview"


@pytest.mark.parametrize(
    "signal",
    [
        {"severe_confirmed": True},
        {"global_model_down": True},
        {"seed_approval_error": True, "reviewer": "mingeon"},
        {"audit_n": 30, "conflict_rate": 0.11},
        {"audit_n": 50, "ece": 0.101},
        {"paired_deterioration": True},
        {"repeat_error": True},
        {"audit_overdue": True},
    ],
)
def test_fast_stop_and_recovery(ops, signal):
    db, k, pr, l, c, now = ops
    auth(db, l, c, now)
    db.submit(k, *fixture("early", 0.02))
    db.submit(k, *fixture("shown", 0.98))
    inc = db.monitor(k, signal)
    assert inc and db.reader("shown")["state"] == "withdrawn"
    assert {"early", "shown"} <= set(db.dashboard(pr)["incidents"][0]["affected"])
    with pytest.raises(PermissionError):
        db.resume(k, inc, {})
    with pytest.raises(ValueError):
        db.resume(l, inc, {})
    db.resume(
        l,
        inc,
        dict(cause="test", retest="test", reader_check="yes", remaining="manual"),
    )
    assert db.get("phase") == 1 and db.get("grant") is None


def test_race_stop_and_commits(ops):
    db, k, _, l, c, now = ops
    auth(db, l, c, now)
    barrier = threading.Barrier(3)

    def task(choice):
        local = Runtime(db.path, lambda: now[0])
        try:
            barrier.wait()
            if choice == "stop":
                return local.stop(k, "concurrent")
            return local.submit(k, *fixture(choice, 0.02 if choice == "n" else 0.97))
        finally:
            local.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        list(executor.map(task, ["stop", "n", "p"]))
    log = db.event_rows(k)
    seq = next(e["n"] for e in log if e["kind"] == "stop")
    assert not [e for e in log if e["kind"] == "commit" and e["n"] > seq]
    assert db.reader("p")["state"] != "preview"


def test_old_policy_backlog_is_reprocessable_without_blocking_current_approval(ops):
    db, tech, primary, lead, crt, now = ops
    old = [fixture("old-" + str(i), 0.98, 2) for i in range(5)]
    for a, r in old:
        db.ingest_cached(tech, a, r)
    a, r = old[0]
    key = a["case_id"]
    prior = db.case(key)["hash"]
    db.review(primary, key, prior, "lock", "preview", "기존 판단")
    db.review(primary, key, prior, "reveal")
    assert db.blocked() == "TRG-03"
    now[0] += crt["wait_seconds"] + 1
    old_epoch = db.get("epoch")
    db.configure(lead, dict(crt, id="successor"), 1)
    reopened = Runtime(db.path, db.clock)
    try:
        assert reopened.queue(primary) == []
        assert reopened.blocked() is None
        jobs = reopened.queue(tech, reprocess=True)
        assert [job["case_id"] for job in jobs] == [a["case_id"] for a, _ in old]
        assert (jobs[0]["epoch"], jobs[0]["hash"], jobs[0]["version"]) == (
            old_epoch,
            prior,
            a["version"],
        )
        fresh, scores = fixture("new", 0.98, 2)
        reopened.ingest_cached(tech, fresh, scores)
        assert approve(reopened, primary, "new") == "preview"
        with pytest.raises(ValueError):
            reopened.review(primary, key, prior, "decide", "preview", "옛 판단")
        assert reopened.ingest_cached(tech, a, r, prior) == "pending"
        current = reopened.case(key)["hash"]
        assert current != prior
        with pytest.raises(ValueError):
            reopened.review(
                primary, key, current, "decide", "preview", "옛 승인 재사용"
            )
        assert [x["case_id"] for x in reopened.queue(primary)] == [key]
        assert key not in [x["case_id"] for x in reopened.queue(tech, reprocess=True)]
        assert approve(reopened, primary, key) == "preview"
    finally:
        reopened.close()


def test_stale_ready_and_inflight_intake_require_new_policy_checks(ops):
    db, tech, primary, lead, crt, _ = ops
    a, r = fixture("in-flight", 0.98, 2)
    marker = db.receive(tech, a)
    waiting, scores = fixture("ready", 0.98, 2)
    db.ingest_cached(tech, waiting, scores)
    db.availability(lead, False)
    assert approve(db, primary, "ready") == "ready"
    ready = db.case("ready")["hash"]
    db.configure(lead, dict(crt, id="new-criteria"), 1)
    assert {x["case_id"] for x in db.queue(tech, reprocess=True)} == {
        "ready",
        "in-flight",
    }
    with pytest.raises(ValueError):
        db.release_ready(primary, "ready", ready)
    with pytest.raises(ValueError, match="stale_epoch_during_inference"):
        db.submit(tech, a, r, marker)
    assert db.blocked() == "TRG-03"
    db.availability(lead, True)
    assert db.ingest_cached(tech, a, r, marker) == "pending"
    assert db.ingest_cached(tech, waiting, scores, ready) == "pending"
    assert db.queue(tech, reprocess=True) == []
    db.stop(tech, "비상 중지")
    assert db.blocked() == "scope_stopped"


def test_scoped_stop_frees_unaffected_queue_and_rekeys_stale_work(ops):
    db, tech, primary, lead, crt, _ = ops
    cases = [fixture(f"regional-{i}", 0.98, 2) for i in range(crt["queue_limit"])]
    for a, r in cases:
        db.ingest_cached(tech, a, r)
    a, r = cases[0]
    stale = db.case(a["case_id"])["hash"]
    db.review(primary, a["case_id"], stale, "lock", "preview", "중지 전")
    db.review(primary, a["case_id"], stale, "reveal")
    flying, scores = fixture("regional-intake", 0.98, 2)
    old_marker = db.receive(tech, flying)
    old_epoch = db.get("epoch")
    assert db.blocked() == "TRG-03"
    incident = db.stop(tech, "파급력 2만 점검", [2])
    assert db.get("epoch") == old_epoch
    assert db.blocked() is None
    assert db.queue(primary) == []
    assert {x["case_id"] for x in db.queue(tech, reprocess=True)} == {
        *(a["case_id"] for a, _ in cases),
        flying["case_id"],
    }
    unaffected, u_scores = fixture("other-scope", 0.98, 1)
    db.ingest_cached(tech, unaffected, u_scores)
    assert approve(db, primary, "other-scope") == "preview"
    with pytest.raises(ValueError, match="stale_or_shadow"):
        db.review(primary, a["case_id"], stale, "decide", "preview", "옛 결정")
    with pytest.raises(ValueError, match="stale_epoch_during_inference"):
        db.submit(tech, flying, scores, old_marker)
    with pytest.raises(ValueError, match="stale_epoch_during_inference"):
        db.submit(tech, a, r, stale)
    in_scope, i_scores = fixture("during-stop", 0.98, 2)
    db.ingest_cached(tech, in_scope, i_scores)
    assert db.queue(primary) == []
    with pytest.raises(ValueError, match="stale_or_shadow"):
        approve(db, primary, "during-stop")
    db.resume(
        lead,
        incident,
        {
            "cause": "범위",
            "retest": "통과",
            "reader_check": "철회",
            "remaining": "사전검토",
        },
    )
    assert [x["case_id"] for x in db.queue(primary)] == ["during-stop"]
    assert db.blocked() is None
    assert db.reader("other-scope")["state"] == "preview"
    new_marker = db.receive(tech, flying, old_marker)
    assert new_marker != old_marker
    with pytest.raises(ValueError, match="stale_replacement"):
        db.submit(tech, flying, scores, old_marker)
    assert db.submit(tech, flying, scores, new_marker) == "pending"
    assert approve(db, primary, flying["case_id"]) == "preview"
    with pytest.raises(ValueError, match="stale_replacement"):
        db.submit(tech, flying, scores, old_marker)
    assert db.ingest_cached(tech, a, r, stale) == "pending"
    with pytest.raises(ValueError):
        db.review(primary, a["case_id"], stale, "decide", "preview", "재사용 시도")
    assert approve(db, primary, a["case_id"]) == "preview"
    assert len(db.queue(tech, reprocess=True)) == len(cases) - 1


def test_audit_uses_drawn_versions_when_labels_arrive_in_reverse_order(ops, tmp_path):
    from clue.cli import main
    from clue.core import write_json

    db, tech, primary, lead, _, _ = ops
    a, r = fixture("audited", 0.98, 2)
    db.ingest_cached(tech, a, r)
    first = db.case("audited")["hash"]
    old = db.sample_audit(lead, "first", 1, 200)[0]
    db.review(primary, "audited", first, "lock", "preview", "참여 기록")
    revised = dict(a, version="2")
    db.ingest_cached(tech, revised, dict(r, article_hash=digest(revised)), first)
    second = db.case("audited")["hash"]
    label = {
        "y": 1,
        "istar": 3,
        "exposed": False,
        "injected": False,
        "valid": True,
        "reason": "원문 대조",
    }
    with pytest.raises(ValueError):
        db.audit_label(primary, "audited", **label)
    new = db.sample_audit(lead, "second", 1, 201)[0]
    for case, audit_id in [("audited", "not-a-draw"), ("another", old["audit_id"])]:
        with pytest.raises(ValueError):
            db.audit_label(primary, case, **label, audit_id=audit_id)
    with pytest.raises(ValueError):
        db.audit_label(primary, "audited", **label)
    for entry, y in [(new, 1), (old, 0)]:
        target = tmp_path / "answer.json"
        write_json(target, dict(label, audit_id=entry["audit_id"], y=y))
        main(
            [
                "audit-label",
                "--db",
                str(db.path),
                "--key",
                str(db.path.parent / "primary.key"),
                "--case",
                "audited",
                "--record",
                str(target),
            ]
        )
    with pytest.raises(ValueError, match="immutable_audit_reference"):
        db.audit_label(primary, "audited", **label, audit_id=old["audit_id"])
    rows = [
        e["data"] for e in db.event_rows(tech, "audited") if e["kind"] == "audit_label"
    ]
    assert [(e["hash"], e["audit_id"], e["y"], e["eligible"]) for e in rows] == [
        (second, new["audit_id"], 1, True),
        (first, old["audit_id"], 0, False),
    ]
    totals = db.audit_metrics()
    assert (
        totals["draws"],
        totals["missing"],
        totals["eligible"],
        totals["excluded"],
    ) == (2, 0, 1, 1)


def test_historical_draw_and_later_detailed_log_access(ops):
    db, tech, primary, lead, _, _ = ops
    a, r = fixture("legacy-draw", 0.98, 2)
    db.ingest_cached(tech, a, r)
    first = db.case(a["case_id"])["hash"]
    with db.action(lead, {"lead"}, "audit_sample"):
        db.log(
            "lead",
            a["case_id"],
            "audit_draw",
            hash=first,
            stratum=["pending", 2],
            pi=1,
            due=200,
            seed=digest("old"),
        )
    revised = dict(a, version="2")
    db.ingest_cached(tech, revised, dict(r, article_hash=digest(revised)), first)
    db.event_rows(primary, a["case_id"])
    db.audit_label(
        primary,
        a["case_id"],
        0,
        2,
        False,
        False,
        True,
        "이전 표본",
        audit_id=digest(["audit", first]),
    )
    assert db.audit_metrics()["excluded"] == 1


def test_audit_does_not_guess_labels(ops):
    db, k, pr, l, c, now = ops
    auth(db, l, c, now)
    db.submit(k, *fixture("n", 0.02))
    db.submit(k, *fixture("s", 0.96))
    db.submit(k, *fixture("h", 0.5))
    packet = db.sample_audit(pr, "fixed", 0.1, 200)
    assert len(packet) == 3 and all(set(x) == {"article", "audit_id"} for x in packet)
    assert db.dashboard(pr)["delayed"]["kpi12"] is None
    db.audit_label(pr, "s", 0, 3, False, False, False, "source")
    db.audit_label(pr, "n", 1, 3, False, False, False, "source")
    db.audit_label(pr, "h", 0, 1, False, True, False, "injected")
    delayed = db.dashboard(pr)["delayed"]
    assert (
        delayed["eligible"] == 2
        and delayed["excluded"] == 1
        and delayed["kpi12"] == 1
        and delayed["kpi13"] == 1
        and delayed["i3_approval_missing"] == 1
    )
    with pytest.raises(ValueError):
        db.audit_label(pr, "n", 0, 1, False, False, False, "amend")


def test_real_db_does_not_accept_injected_activation(tmp_path):
    p = tmp_path / "real"
    db = Runtime.create(p)
    lead = (p / "lead.key").read_text()
    c = initial_crt()
    db.configure(lead, c, 2)
    with pytest.raises(ValueError):
        db.authorize(
            lead,
            [1],
            1e13,
            2,
            1e12,
            {"mode": "injected", "crt": digest(c), "scopes": [1]},
        )
    with pytest.raises(ValueError):
        db.configure(lead, dict(c, queue_limit=999), 1)
    assert not db.get("grant")
    db.close()


def test_score_statistics():
    assert metrics([])["auroc"] is None and metrics([(0.2, 0), (0.8, 1)])["auroc"] == 1
    assert calibrated(0.8, platt([(0.2, 0), (0.8, 1)])) > 0.5
    assert prior(0.5, 0.2) == pytest.approx(0.2)
    assert cp(0, 20, 0.05, True) == pytest.approx(1 - 0.05 ** (1 / 20))
    assert cp(3, 20, 0.025, False) == pytest.approx(0.03207, abs=0.0001)
    with pytest.raises(ValueError):
        validate_thresholds({"low": [0.9, 0.8, 0.1], "high": [0.4, 0.9]})


def test_group_and_class_separation():
    a, r = fixture("a")
    b, s = fixture("b")
    ref = [
        dict(case_id="a", group="g", split="calibration", part=1, changed=False),
        dict(case_id="b", group="g", split="check", part=2, changed=True),
    ]
    with pytest.raises(ValueError):
        fit_crt([r, s], ref)
    ref[1]["group"] = "new"
    crt, n = fit_crt([r, s], ref)
    assert n == {"ax": 1, "alt": 1} and not crt["calibration"]


def eval_data():
    sample = []
    for i, (p, y, grade) in enumerate([(0.03, 0, 1), (0.98, 1, 2), (0.99, 1, 1)]):
        action = "preview" if y else "none"
        z = dict(action=action, minutes=1.0, valid=bool(y), finished=4, history=[])
        sample.append(
            dict(
                case_id=str(i),
                group="g" + str(i),
                window="one",
                version="1",
                run_fingerprint="model",
                y=y,
                istar=grade,
                signals={"p": p, "alt": p, "flags": [], "impact": grade},
                evidence_ok=True,
                rights=True,
                p2_only=False,
                arrival=i,
                deadline=10,
                audit_minutes=0,
                human=z,
                c5=z,
                label_available=3,
                provenance=dict(
                    y_source="synthetic external reference",
                    h_actor="h",
                    c5_actor="c",
                    h_blind=True,
                    c5_locked_before_ai=True,
                    source_independent=True,
                ),
            )
        )
    return sample


def test_selection_sealing_and_leak_protection(tmp_path):
    data = eval_data()
    budget = {"one": 5}
    t = {"low": [0.2, 0.1, 0.05], "high": [0.8, 0.9]}
    policies = [{"id": "P", "thresholds": t}]
    from clue.evaluation import choose

    result = choose(data, policies, budget)
    assert (
        result["fp_first"] == result["high_first"] == "P"
        and result["results"][0]["m"]["valid_p1"] == 2
    )
    x = copy.deepcopy(data)
    x[0]["provenance"]["h_actor"] = "c"
    with pytest.raises(ValueError):
        choose(x, policies, budget)
    one = {
        "budget": budget,
        "exposed_groups": [],
        "protocol": "frozen-protocol",
        "reference_digest": seal_reference(data),
    }
    first = {"record": one, "sha256": digest(one)}
    two = {
        "first": first["sha256"],
        "inputs": seal_inputs(data),
        "run_fingerprint": "model",
        "policies": digest(policies),
        "candidate": "P",
        "comparator": "P",
        "crt": "bound",
        "scopes": [1],
    }
    second = {"record": two, "sha256": digest(two)}
    assert (
        sealed(tmp_path, first, second, data, policies, budget)["bounds"]["fp"]["upper"]
        > 0
    )
    with pytest.raises(ValueError, match="consumed"):
        sealed(tmp_path, first, second, data, policies, budget)
    with pytest.raises(ValueError):
        sealed(tmp_path, first, second, [*data, data[0]], policies, budget)
    path = tmp_path / "first"
    freeze(path, one)
    with pytest.raises(FileExistsError):
        freeze(path, one)


def test_comparator_and_time_chronology():
    data = eval_data()
    c = dict(
        grid=[0.25, 0.75],
        budget={"one": 5},
        seed=4,
        replicates=2,
        cost_weights={"fp": 1, "fnh": 1, "fnl": 1, "h": 0.1},
    )
    v = compare_suite(data, c)
    assert (
        v["frontier"]
        and v["bootstrap"]["replicates"] == 2
        and len(v["sensitivity"]) == 3
    )
    p = {"id": "P", "thresholds": next(grid([0.1]))}
    alt = dict(p, id="Q")
    with pytest.raises(ValueError):
        environment_replay(dict.fromkeys("ABC", data), p, alt, {"one": 5})
    blocks = {
        b: [
            dict(
                r,
                group=b + r["group"],
                case_id=b + r["case_id"],
                arrival=r["arrival"] + 20 * j,
                deadline=20 * j + 10,
                label_available=20 * j,
                injected_stop=b == "B" and idx == 0,
            )
            for idx, r in enumerate(data)
        ]
        for j, b in enumerate("ABC")
    }
    for block in blocks.values():
        for r in block:
            r["label_available"] = r["arrival"]
    study = environment_replay(blocks, p, alt, {"one": 5})
    assert all(x[1] == "held" for x in study["C"]["arms"]["fixed"]["actions"])
