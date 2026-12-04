from copy import deepcopy
from hashlib import sha256

import pytest

from clue.citation import parts_of
from clue.citation_scope import condition_review
from clue.claim_audit import _context_cues
from clue.core import canonical, digest, sentences
from tools.article_study.grade_paired_claim_trial import summarize
from tools.article_study.paired_claim_trial import classify, run_article


def trial():
    a = dict(
        case_id="fixture",
        version="1",
        title="가람이 사업을 발표했다…누리가 일정을 공개했다",
        body="가람이 사업을 발표했다. 다만 사업 대상은 제한된다.",
        local_inference=True,
        quotation=False,
    )
    parts = parts_of(a["title"])
    links = [dict(part=i, support=[i], counter=[]) for i in (1, 2)]
    nom = dict(reason="context", links=links)
    item = dict(id="fixture", article=a, source_article_hash=digest(a))
    raw = canonical(nom)
    original = dict(
        id=item["id"],
        article_hash=digest(a),
        input_hash=digest(item),
        trace=dict(raw=raw),
        nominations=nom,
        first_response_sha256=sha256(raw.encode()).hexdigest(),
    )
    fixed = dict(
        article_hash=digest(a),
        start=parts[0]["start"],
        end=parts[0]["end"],
        sentences=[1],
    )
    return item, original, fixed


def neutral(*_):
    return {
        m: dict(entailment=0.01, contradiction=0.01, neutral=0.98)
        for m in ("ko", "cross", "baseline")
    }


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("entailment", "support"),
        ("contradiction", "counter"),
        ("neutral", "insufficient"),
    ],
)
def test_two_direction_prediction_uses_the_supplied_bundle(label, expected):
    def score(premise, claim):
        assert premise == "계획 발표. 일정 공지."
        return {
            model: {
                k: 0.98 if k == label else 0.01
                for k in ("entailment", "contradiction", "neutral")
            }
            for model in ("ko", "cross", "baseline")
        }

    result = classify("계획 발표", ["계획 발표.", "일정 공지."], score, lambda *_: None)
    assert result["prediction"] == expected


def test_same_checker_and_exact_bundle_scoring():
    item, original, fixed = trial()
    result = run_article(item, original, neutral, [fixed])
    assert len(result["comparisons"]) == 4
    target = result["fixed"][0]
    assert result["comparisons"][0]["linked"] == target
    assert result["comparisons"][0]["flat"]["target"] != target["target"]
    # The fixture exercises the join only. The extra sentence has no reference.
    ref = {target["target"]: "insufficient"}
    requirement = dict(
        article_hash=result["article_hash"],
        start=fixed["start"],
        end=fixed["end"],
        alternatives=[[2]],
        role="support",
        kind="condition",
    )
    report = summarize([item], [result], ref, [requirement])
    assert report["fixed"]["new"]["insufficient_as_insufficient"] == 1
    assert report["routing"]["flat_old"]["unreferenced"] == 2
    assert report["routing"]["linked_old"]["referenced"] == 1
    assert report["retrieval"]["flat"]["condition_retrieved"] == 1
    assert report["retrieval"]["linked"]["condition_missed"] == 1
    changed = deepcopy(result)
    changed["comparisons"][0]["flat"]["sentences"] = [2]
    with pytest.raises(ValueError, match="invalid_bound_prediction"):
        summarize([item], [changed], ref)
    with pytest.raises(ValueError, match="first_response_mismatch"):
        run_article(item, dict(original, trace={"raw": ""}), neutral)


def test_designated_control_survives_generation_failure_and_preserves_system_holds():
    item, original, fixed = trial()
    direct = run_article(item, None, neutral, [fixed])
    assert summarize([item], [direct], {})["denominators"]["fixed_only_articles"] == 1
    broken = dict(original, trace={}, nominations=None, first_response_sha256=None)
    result = run_article(item, broken, neutral, [fixed])
    assert result["before_verifier"] and len(result["fixed"]) == 1
    report = summarize([item], [result], {})
    assert report["denominators"]["before_verifier_claims"] == 2
    assert report["fixed"]["old"]["unreferenced"] == 1
    assert classify("주장", ["문장"], lambda *_: {}, None)["prediction"] == "not_run"


def test_wrong_reselection_requires_reference_to_the_replacement():
    from tools.article_study.grade_claim_ablation import ARMS, summarize as grade

    item, _, _ = trial()
    first, last = digest("first fixture"), digest("replacement fixture")
    comparisons = {
        arm: dict(complete=True, target=last, initial_target=first) for arm in ARMS[:2]
    }
    comparisons.update({arm: dict(complete=False, target=first) for arm in ARMS[2:]})
    output = dict(
        id=item["id"],
        article_hash=digest(item["article"]),
        input_hash=digest(item),
        comparisons=comparisons,
    )
    unknown = grade([item], [output], {first: True})["flat_old"]
    assert unknown["reselected"] == 1
    assert unknown["valid_to_invalid_reselection"] is None
    known = grade([item], [output], {first: True, last: False})["flat_old"]
    assert known["wrong_reselection_pass"] == known["valid_to_invalid_reselection"] == 1


def test_other_claim_nomination_cannot_hide_a_condition():
    item, original, _ = trial()
    a = item["article"]
    pool = sentences(a["body"])
    links = original["nominations"]["links"]
    parts = [dict(p, question=False) for p in parts_of(a["title"])]
    _context_cues(a["body"], pool, parts, links, set())
    assert [c["sentence"] for c in parts[0]["context_cues"]] == [2]

    def propose(_, payload, *args):
        assert payload["주장별제외번호"] == [[1], [2]]
        return {"sentences": [[2], []]}

    check = condition_review(a["body"], pool, parts, links, set(), propose)
    assert [c["sentence"] for c in check["checks"]] == [2]
    bad = condition_review(
        a["body"], pool, parts, links, set(), lambda *_: {"sentences": [[1], []]}
    )
    assert bad["reason"] == "condition_reply_fields"


def test_ablation_separates_holds_fixed_only_and_four_arm_denominators():
    from tools.article_study.grade_claim_ablation import ARMS, summarize as grade

    article = {"version": "fixture"}
    inputs = [
        dict(id="held", article=article),
        dict(id="fixed", article=article, fixed={"support": [1]}),
        dict(id="all", article=article),
    ]
    outputs = [
        dict(id=row["id"], article_hash=digest(article), input_hash=digest(row))
        for row in inputs
    ]
    outputs[0]["hold"] = "missing_nominations"
    outputs[1]["comparisons"] = {arm: {"complete": True} for arm in ARMS[:2]}
    outputs[2]["comparisons"] = {arm: {"complete": False} for arm in ARMS}
    summary = grade(inputs, outputs)
    assert summary["flat_old"]["evaluated"] == 2
    assert summary["linked_old"]["evaluated"] == 1
    for arm in summary.values():
        assert arm["system_hold"] == 1
        assert arm["eligible"] == arm["system_hold"] + arm["evaluated"]
        assert arm["unscored_pairs"] == arm["evaluated"]
        assert (arm["four_arm_complete"], arm["four_arm_evaluated"]) == (0, 1)
