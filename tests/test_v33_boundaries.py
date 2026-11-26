import pytest
from clue.core import checked_preview, digest, title_parts
from clue.demo import fixture
from clue.operations import Runtime
from clue.policy import initial_crt


def test_compound_title_requires_semantic_evidence_for_each_part():
    a, r = fixture("multi")
    a["title"] = "지원 대상은 법인…지원 기간은 한 달"
    a["body"] = "지원 대상은 법인이고 지원 기간은 한 달이다."
    c = dict(r["candidate"], claim=a["title"])
    ent = r["relations"]
    neutral = [dict(entailment=0.05, contradiction=0.05, neutral=0.9)]
    assert [a["title"][p["start"] : p["end"]] for p in title_parts(a["title"])] == [
        "지원 대상은 법인",
        "지원 기간은 한 달",
    ]
    with pytest.raises(ValueError, match="unchecked"):
        checked_preview(a, c, ent)
    with pytest.raises(ValueError, match="unsupported_title_clause"):
        checked_preview(a, c, ent, [ent, neutral])
    assert checked_preview(a, c, ent, [ent, ent])["claim"] == a["title"]


def test_under_capacity_auto_case_does_not_count_itself(tmp_path):
    folder = tmp_path / "ledger"
    db = Runtime.create(folder, True, lambda: 42.0)
    t, p, l = [(folder / (x + ".key")).read_text() for x in ("tech", "primary", "lead")]
    c = initial_crt()
    c.update(
        id="v",
        fingerprint="synthetic-fixture",
        calibration={"ax": [1, 0], "alt": [1, 0]},
    )
    db.configure(l, c, 2)
    db.authorize(
        l, [1], 80, 6, 75, {"mode": "injected", "crt": digest(c), "scopes": [1]}
    )
    for i in range(4):
        db.submit(t, *fixture("queue" + str(i), 0.5))
    assert db.submit(t, *fixture("auto", 0.03)) == "none"
    assert len(db.queue(p)) == 4
    db.close()


def test_technical_log_read_is_exposure_for_same_person_in_lead_role(tmp_path):
    folder = tmp_path / "ledger"
    db = Runtime.create(folder)
    t, l = [(folder / (x + ".key")).read_text() for x in ("tech", "lead")]
    db.configure(l, initial_crt(), 1)
    db.submit(t, *fixture("c"))
    h = db.blind(l, "c")["hash"]
    db.event_rows(t, "c")
    with pytest.raises(ValueError, match="prior_detail"):
        db.review(l, "c", h, "lock", "none", "after reading logs")
    db.close()
