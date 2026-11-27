import pytest


def test_scoped_incident_keeps_other_approved_scope_and_revokes_prior_review(tmp_path):
    import time

    folder = tmp_path / "scoped"
    db = Runtime.create(folder, True)
    t, l = [(folder / (x + ".key")).read_text() for x in ("tech", "lead")]
    c = initial_crt()
    c.update(
        id="scope-1",
        fingerprint="synthetic-fixture",
        calibration={"ax": [1, 0], "alt": [1, 0]},
    )
    db.configure(l, c, 2)
    now = time.time()
    db.authorize(
        l,
        [1, 2],
        now + 90,
        10,
        now + 80,
        {"mode": "injected", "crt": digest(c), "scopes": [1, 2]},
    )
    for key, grade in (("first", 1), ("second", 2)):
        assert db.ingest_cached(t, *fixture(key, 0.97, grade)) == "preview"
    assert db.ingest_cached(t, *fixture("previous-none", 0.03, 2)) == "none"
    incident = db.stop(t, "identified scope", [2])
    assert (
        db.reader("first")["state"] == "preview"
        and db.reader("second")["state"] == "withdrawn"
    )
    affected = db.dashboard(l)["incidents"][0]["affected"]
    assert "previous-none" in affected and "first" not in affected
    assert db.ingest_cached(t, *fixture("same-scope", 0.97, 2)) == "pending"
    assert db.ingest_cached(t, *fixture("other-scope", 0.97, 1)) == "preview"
    db.resume(
        l, incident, dict(cause="x", retest="x", reader_check="x", remaining="manual")
    )
    assert db.get("grant")["scope"] == [1]
    assert db.ingest_cached(t, *fixture("after-resume", 0.05, 2)) == "pending"
    db.close()


def test_new_article_invalidates_before_model_and_stale_completion(tmp_path):
    folder = tmp_path / "intake"
    db = Runtime.create(folder, True)
    tech, lead = [(folder / (x + ".key")).read_text() for x in ("tech", "lead")]
    c = initial_crt()
    c.update(
        id="model",
        fingerprint="synthetic-fixture",
        calibration={"ax": [1, 0], "alt": [1, 0]},
    )
    db.configure(lead, c, 2)
    import time

    now = time.time()
    db.authorize(
        lead,
        [1],
        now + 100,
        3,
        now + 80,
        {"mode": "injected", "crt": digest(c), "scopes": [1]},
    )
    a, r = fixture("one", 0.97)
    assert db.ingest_cached(tech, a, r) == "preview"
    new = dict(a, version="2", body=a["body"] + " 원문 정정.")
    marker = db.receive(tech, new, db.case("one")["hash"])
    assert db.reader("one")["state"] != "preview"
    assert not db.reader("one").get("preview")
    db.stop(tech, "during inference")
    with pytest.raises(ValueError, match="stale_epoch"):
        db.submit(tech, new, dict(r, article_hash=digest(new)), marker)
    assert db.reader("one")["state"] != "preview"
    db.close()


def test_invalid_replacement_and_mismatch_never_restore_old_preview(tmp_path):
    folder = tmp_path / "invalid"
    db = Runtime.create(folder)
    tech, lead = [(folder / (x + ".key")).read_text() for x in ("tech", "lead")]
    db.configure(lead, initial_crt(), 1)
    a, r = fixture("one")
    db.ingest_cached(tech, a, r)
    with pytest.raises(ValueError, match="mismatch"):
        db.ingest_cached(tech, dict(a, version="2"), r, db.case("one")["hash"])
    current = db.case("one")
    assert current["state"] == "intake"
    assert (
        db.receive(tech, dict(a, version="2", body="conflicting body"), current["hash"])
        is None
    )
    assert db.reader("one")["state"] == "withdrawn"
    db.close()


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


def test_model_load_failure_is_held_and_recorded(tmp_path):
    folder = tmp_path / "outage"
    db = Runtime.create(folder)
    k = (folder / "tech.key").read_text()
    a, r = fixture("offline")

    def offline():
        raise OSError("model unavailable")

    result = db.live(k, a, offline)
    assert "model" in result["result"]["errors"] and db.get("stopped")
    assert db.reader("offline")["state"] == "none"
    assert any(e["kind"] == "TRG-16" for e in db.event_rows(k, "offline"))
    db.close()


def test_binary_ab_choice_removes_c_and_enforces_format_mass():
    import contextlib
    import math
    from types import SimpleNamespace
    from clue.models import DECIDE, LocalModels

    assert "A(그렇다)" in DECIDE and "B(아니다)" in DECIDE
    assert "C(" not in DECIDE and "판단 불가" not in DECIDE

    class FakeLogits:
        def __init__(self, vals):
            self.vals = vals

        def float(self):
            return self

        def cpu(self):
            return self

        def double(self):
            return self

        def softmax(self, _dim):
            m = max(self.vals)
            exps = [math.exp(v - m) for v in self.vals]
            s = sum(exps)
            return [e / s for e in exps]

        def logsumexp(self, _dim):
            m = max(self.vals)
            return m + math.log(sum(math.exp(v - m) for v in self.vals))

        def __getitem__(self, idx):
            if isinstance(idx, tuple):
                return self
            return self.vals[idx]

    class FakeTokenizer:
        def apply_chat_template(self, messages, tokenize=False, add_generation_prompt=True):
            return "|".join(m["content"] for m in messages) + "->"

        def encode(self, text, add_special_tokens=False):
            if text.endswith("->A"):
                return [1, 2, 10]
            if text.endswith("->B"):
                return [1, 2, 11]
            return [1, 2]

    def make_stub(raw_logits):
        stub = LocalModels.__new__(LocalModels)
        stub.device = "cpu"
        stub.tokenizer = FakeTokenizer()
        stub.torch = SimpleNamespace(
            inference_mode=lambda: contextlib.nullcontext(),
            tensor=lambda data, device=None: data,
            ones_like=lambda x: x,
        )
        class FakeAX:
            config = SimpleNamespace(max_position_embeddings=8192)

            def __call__(self, **kwargs):
                return SimpleNamespace(logits=FakeLogits(raw_logits))

        stub.ax = FakeAX()
        return stub

    a, _ = fixture("binary")
    # Vocab size 13: index 10 = A, index 11 = B, others low -> high mass (>=0.5)
    high_mass = [-10.0] * 13
    high_mass[10] = 1.0  # A
    high_mass[11] = 0.0  # B
    # dq1 & dq1b use positive-aligned framing: A=normal, B=risk -> score = P(B)/(P(A)+P(B))
    res_dq1 = make_stub(high_mass).choice(a, "dq1")
    assert res_dq1["reason"] is None
    assert res_dq1["positive_choice"] == "B"
    assert len(res_dq1["ab"]) == 2
    assert "abc" not in res_dq1
    assert "[제목]" in res_dq1["prompt"] and "[본문]" in res_dq1["prompt"]
    assert res_dq1["mass"] > 0.99
    assert math.isclose(res_dq1["score"], 1.0 / (1.0 + math.exp(1.0)), rel_tol=1e-6)

    # dq5 & dq6 use direct framing: A=risk -> score = P(A)/(P(A)+P(B))
    res_dq5 = make_stub(high_mass).choice(a, "dq5")
    assert res_dq5["reason"] is None
    assert res_dq5["positive_choice"] == "A"
    assert math.isclose(res_dq5["score"], 1.0 / (1.0 + math.exp(-1.0)), rel_tol=1e-6)

    # Low mass (<0.5): index 12 dominates -> format_mass error, score is None
    low_mass = [-10.0] * 13
    low_mass[10] = 0.0
    low_mass[11] = 0.0
    low_mass[12] = 5.0
    res_low = make_stub(low_mass).choice(a, "dq1")
    assert res_low["reason"] == "format_mass"
    assert res_low["score"] is None
    assert res_low["mass"] < 0.5
