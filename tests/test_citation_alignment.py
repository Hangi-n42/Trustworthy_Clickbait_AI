import copy
import sys
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from clue import cli, models
from clue.citation import VERSION, fixed_record, inspect_record, preview, result_preview
from clue.core import canonical, digest, strict_json
from clue.demo import fixture
from clue.operations import Runtime
from clue.policy import initial_crt
from clue.selection import choose_evidence

S = dict(entailment=0.98, neutral=0.01, contradiction=0.01)
N = dict(entailment=0.01, neutral=0.98, contradiction=0.01)
C = dict(entailment=0.01, neutral=0.01, contradiction=0.98)

S, N, C = ({"ko": s, "cross": s, "baseline": s} for s in (S, N, C))


def civic():
    a, _ = fixture("civic")
    a.update(
        title="도서관은 열람실을 열었다 그리고 미술관은 야간 관람을 중단했다",
        body="도서관은 열람실을 열었다.\n미술관은 야간 관람을 중단했다.\n사진은 자료 화면이다.",
    )
    return a, dict(claim=a["title"], support=[1, 2], counter=[], reason="context")


def score(text, claim):
    if claim in text or (
        "그리고" in claim and all(x in text for x in claim.split(" 그리고 "))
    ):
        return S
    return N


def test_part_links_are_verbatim_and_uncovered_part_is_named():
    a, c = civic()
    output = preview(a, c, fixed_record(a, c, score))
    assert [p["support"] for p in output["coverage"]] == [[1], [2]]
    assert all(
        a["title"][p["start"] : p["end"]] == p["claim"] for p in output["coverage"]
    )
    c["support"] = [1]
    rejected = inspect_record(a, c, fixed_record(a, c, score))
    assert rejected["uncovered"] == ["미술관은 야간 관람을 중단했다"]


def test_joint_and_each_citation_are_required():
    a, c = civic()
    record = fixed_record(a, c, score)
    record["joint"] = N
    assert inspect_record(a, c, record)["reason"] == "joint_scope_unconfirmed"
    c["claim"] = a["title"] = "도서관은 열람실을 열었다"
    assert (
        inspect_record(a, c, fixed_record(a, c, score))["reason"] == "unjustified_quote"
    )


@pytest.mark.parametrize(
    "title,source",
    [
        ("노조가 파업했다", "노조가 파업했다는 소문은 사실무근이었다."),
        ("공사가 확정됐다", "공사 제안을 검토한다고 밝혔다."),
        ("이익이 40% 늘었다", "이익이 40% 가까이 늘었다."),
        ("전국 도서관이 휴관했다", "도서관이 휴관했다."),
        ("증시가 하락 마감했다", "증시가 하락했다."),
    ],
)
def test_model_confidence_cannot_override_missing_qualifications(title, source):
    a, c = civic()
    a.update(title=title, body=source)
    c.update(claim=title, support=[1])
    result = inspect_record(a, c, fixed_record(a, c, lambda *_: S))
    assert result["uncovered"] and result["rejected"][0]["gaps"]


def test_counter_requires_contradiction_and_preserves_role():
    a, c = civic()
    a["title"] = c["claim"] = "도서관은 열람실을 폐쇄했다"
    c.update(support=[], counter=[1])
    assert preview(a, c, fixed_record(a, c, lambda *_: C))["coverage"][0][
        "counter"
    ] == [1]
    assert choose_evidence(a, c, lambda *_: N)[2]["status"] == "held"


def test_empty_overlong_and_irrelevant_inputs_can_recover_using_verified_source():
    a, c = civic()
    for original in ([], [3], [3, 2, 1]):
        candidate = dict(c, support=original)
        chosen, rec, log = choose_evidence(a, candidate, score)
        assert log["status"] == "recovered" and log["original"]["support"] == original
        assert chosen["support"] == [1, 2] and preview(a, chosen, rec)["coverage"][1][
            "support"
        ] == [2]


@pytest.mark.parametrize("invalid", [[True], [0], [9], [1, 1], "1", None])
def test_invalid_references_and_bad_shapes_never_recover(invalid):
    a, c = civic()
    assert choose_evidence(a, dict(c, support=invalid), score)[2]["status"] == "held"


def test_conflicting_source_and_missing_rights_hold():
    a, c = civic()
    a["body"] += "\n미술관은 야간 관람을 중단하지 않았다."

    def conflict(text, claim):
        return C if "중단하지" in text and "미술관" in claim else score(text, claim)

    assert choose_evidence(a, dict(c, support=[]), conflict)[2]["conflicting_id"] == 4
    a["local_inference"] = False

    def forbidden(*_):
        pytest.fail("scored input without rights")

    assert choose_evidence(a, c, forbidden)[2]["status"] == "held"


def test_record_binding_and_invalid_probabilities():
    a, c = civic()
    record = fixed_record(a, c, score)
    for bad in (None, dict(record, binding="other"), dict(record, matrix=[[S]])):
        with pytest.raises(ValueError):
            preview(a, c, bad)
    a["version"] = "changed"
    with pytest.raises(ValueError):
        preview(a, c, record)


def test_delivery_rechecks_new_record_and_requires_human_review(tmp_path):
    d = tmp_path / "ops"
    runtime = Runtime.create(d, True, lambda: 1000.0)
    t, p, l = [
        (d / (name + ".key")).read_text() for name in ("tech", "primary", "lead")
    ]
    a, r = fixture("civic")
    a, c = civic()
    r.update(
        fingerprint=VERSION + ":docp1-v1:fixture",
        article_hash=digest(a),
        candidate=c,
        citation_record=fixed_record(a, c, score),
    )
    crt = initial_crt()
    crt.update(
        id="citation-test",
        fingerprint=r["fingerprint"],
        calibration={"ax": [1, 0], "alt": [1, 0]},
    )
    runtime.configure(l, crt, 1)
    runtime.submit(t, a, r)
    assert runtime.reader("civic")["state"] != "preview"
    h = runtime.blind(p, "civic")["hash"]
    runtime.review(p, "civic", h, "lock", "preview", "source")
    runtime.review(p, "civic", h, "reveal")
    runtime.review(p, "civic", h, "decide", "preview", "verified")
    assert runtime.reader("civic")["state"] == "preview"
    assert "지지 근거 문장 2" in runtime.reader_screen("civic")
    broken = copy.deepcopy(r)
    broken.pop("citation_record")
    with pytest.raises(ValueError):
        result_preview(a, broken)
    runtime.close()


def test_general_coordinated_events_keep_original_offsets():
    from clue.citation import parts_of

    title = "도서관은 열람실을 열었다, 미술관은 야간 관람을 중단했다"
    assert [part["claim"] for part in parts_of(title)] == title.split(", ")
    assert len(parts_of("한빛은행, 소상공인 대출 지원 검토")) == 1


def test_both_model_outputs_must_be_valid_and_recovery_is_stricter():
    from clue.citation import supported, valid_scores

    split = {
        "baseline": S["ko"],
        "ko": S["ko"],
        "cross": dict(entailment=0.60, neutral=0.39, contradiction=0.01),
    }
    assert supported(split, "entailment")
    assert not supported(split, "entailment", recovery=True)
    assert not supported(
        {"ko": S["ko"], "cross": C["cross"], "baseline": N["baseline"]}, "entailment"
    )
    assert not valid_scores({"ko": S["ko"]})
    assert not valid_scores(
        {
            "baseline": S["ko"],
            "ko": S["ko"],
            "cross": dict(entailment=float("nan"), neutral=0.1, contradiction=0.2),
        }
    )


def test_unknown_new_version_cannot_fall_back_to_legacy_gate():
    a, r = fixture("future")
    r["fingerprint"] = "citation-alignment-unknown:fixture"
    with pytest.raises(ValueError, match="unexpected_citation_version"):
        result_preview(a, r)


@pytest.mark.parametrize(
    "claim,quote,expected",
    [
        (
            "대표가 손실을 초래했다",
            "대표 부임 이후 손실이 발생했다.",
            "causal_attribution_unconfirmed",
        ),
        ("대표가 손실을 초래했다", "대표의 결정 때문에 손실이 발생했다.", None),
        (
            "복구에 몇 시간이 걸린다",
            "복구에 걸리는 기간은 약 21개월입니다.",
            "duration_unit_unconfirmed",
        ),
        ("복구에 몇 시간이 걸린다", "복구에는 여러 시간이 걸린다.", None),
    ],
)
def test_causation_and_duration_require_a_witness(claim, quote, expected):
    from clue.citation import support_gaps

    gaps = support_gaps(claim, quote)
    assert (expected in gaps) if expected else (not gaps)


@pytest.mark.parametrize(
    "claim,quote,blocked",
    [
        (
            "동부에는 20가구, 서부에는 30가구가 입주한다",
            "동부 30가구, 서부 20가구가 입주한다.",
            True,
        ),
        (
            "동부에는 20가구, 서부에는 30가구가 입주한다",
            "서부 30가구, 동부 20가구가 입주한다.",
            False,
        ),
        ("모든 주민에게 적용한다", "모든 학생에게 적용한다.", True),
        ("모든 주민에게 적용한다", "모든 주민에게 적용한다.", False),
        ("40대 초반에 대표가 되었다", "40대 초반의 대표로 상을 받았다.", True),
        ("40대 초반에 대표가 되었다", "40대 초반에 대표가 되었다.", False),
    ],
)
def test_parallel_quantities_group_and_event_binding(claim, quote, blocked):
    from clue.citation import binding_gaps

    assert bool(binding_gaps(claim, quote)) == blocked


@pytest.fixture(params=["matrix", "joint"])
def invalid_citation_model(request):
    a, candidate = civic()
    _, scored = fixture("civic", impact=3)
    model = object.__new__(models.LocalModels)
    model.fingerprint = VERSION + ":docp1-v1:test"
    model.files = {}
    model.evidence_profile = "schema_roles"
    model.citation_version = VERSION
    model.choice = lambda article, key: scored["scores"][key]
    model.relation = lambda *_: N["baseline"]
    model.extract = lambda article, log: (
        candidate if article == a else fixture(article["case_id"])[1]["candidate"]
    )

    def citation_score(text, claim):
        joint = claim == a["title"]
        if "도서관" in text and joint == (request.param == "joint"):
            value = float("inf") if joint else float("nan")
            return dict(S, ko=dict(S["ko"], entailment=value))
        return score(text, claim)

    model.citation_model = citation_score
    return model


def assert_invalid_score_held(result):
    assert result["selection"]["status"] == "held"
    assert result["errors"]["evidence"] == "invalid_citation_scores"
    assert result["citation_record"] is None
    assert result["preview"] is None


def test_live_persists_invalid_citation_hold(tmp_path, invalid_citation_model):
    a, _ = civic()
    runtime = Runtime.create(tmp_path / "ops", True)
    try:
        key = (tmp_path / "ops" / "tech.key").read_text()
        lead = (tmp_path / "ops" / "lead.key").read_text()
        crt = initial_crt()
        crt.update(id="test", fingerprint=invalid_citation_model.fingerprint)
        runtime.configure(lead, crt, 1)
        assert runtime.live(key, a, invalid_citation_model)["state"] == "pending"
        assert_invalid_score_held(runtime.case("civic")["result"])
        assert runtime.reader("civic")["state"] == "none"
    finally:
        runtime.close()


def test_batch_infer_writes_hold_then_scores_next_article(
    tmp_path, monkeypatch, invalid_citation_model
):
    a, _ = civic()
    second, _ = fixture("next")
    source = tmp_path / "articles.jsonl"
    source.write_text(canonical(a) + "\n" + canonical(second) + "\n")
    # The CLI only needs these package versions when the model constructor is stubbed.
    for module in ("torch", "transformers"):
        monkeypatch.setitem(sys.modules, module, SimpleNamespace(__version__="test"))
    monkeypatch.setattr(
        models, "LocalModels", lambda *_, citation_version, evidence_profile=None: invalid_citation_model
    )
    out = tmp_path / "batch"
    cli.main(
        [
            "infer",
            "--input", str(source),
            "--out", str(out),
            "--ax-dir", "ax",
            "--nli-dir", "nli",
            "--citation-nli-dir", "citation",
        ]
    )
    first, following = map(strict_json, (out / "scores.jsonl").read_text().splitlines())
    assert [first["case_id"], following["case_id"]] == ["civic", "next"]
    assert_invalid_score_held(first)
    assert following["preview"] is not None


def test_recovery_input_with_bad_scores_preserves_original_hold():
    a, c = civic()
    empty = dict(c, support=[])
    chosen, record, log = choose_evidence(a, empty, lambda *_: dict(S, cross=None))
    assert chosen == empty and record is None
    assert log["status"] == "held" and log["original_reason"] == "no_evidence"
    assert log["stop"] == "invalid_citation_scores" and log["attempts"] == []


def test_shared_nli_rejects_invalid_scores_before_batch_or_citation_use():
    model = object.__new__(models.LocalModels)
    model.nt = Mock(model_max_length=512)

    class Tokens(dict):
        input_ids = SimpleNamespace(shape=(1, 2))

    model.nt.return_value = Tokens()
    model.torch = SimpleNamespace(inference_mode=nullcontext)
    model.nli = Mock()
    model.nli.config.id2label = dict(enumerate(S["baseline"]))
    logits = Mock()
    logits.softmax.return_value.tolist.return_value = [float("nan"), 0.0, 0.0]
    model.nli.return_value.logits = [logits]
    with pytest.raises(ValueError, match="invalid_nli_scores"):
        model.relation("source", "claim")
