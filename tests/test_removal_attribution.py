import hashlib
import json
import sys

import pytest

from clue.core import digest, read_json, write_json
from tools.article_study.grade_removal_attribution import grade, grade_matched_titles, main as grade_cli, order_diagnostics
from tools.article_study.removal_attribution import evaluate, open_query


def query():
    article = dict(case_id="test", title="시험용 회사가 공시했다",
                   body="회사가 공시했다.\n참고 문장이다.\n다른 정보다.", version="v1",
                   local_inference=True, quotation=False)
    return dict(id="t", article=article, source_hash=digest(article), keep=[1], drop=[2, 3],
                cohort="constructed", scope="bundle")


class Judge:
    def __init__(self, decide):
        self.decide = decide

    def vote_fields(self, instruction, content, swapped):
        ids = tuple(v[0] for v in json.loads(content)["빼려는 최초 인용"])
        mass, delta = self.decide(ids, swapped)
        return dict(mass=mass, distortion_log_odds=delta, swapped=swapped)


def nli(against=False):
    distribution = {"entailment": 0.001, "neutral": 0.001, "contradiction": 0.998}
    if not against:
        distribution = dict(distribution, contradiction=0.001, neutral=0.998)
    return lambda *_: {key: dict(distribution) for key in ("baseline", "ko", "cross")}


def test_joint_loss_blocks_even_if_each_single_can_be_removed():
    row = query()
    judge = Judge(lambda ids, _: (1.0, 4 if len(ids) > 1 else -4))
    result = evaluate(row, nli(), judge, {})
    assert result["baseline"] and not result["candidate"]
    assert result["joint"]["reason"] == "both_orders_material"
    assert result["semantic_hold_ids"] == []


@pytest.mark.parametrize("behavior,reason", [
    (lambda _, swapped: (0.9, 5 if swapped else -5), "uncertain_or_order_sensitive"),
    (lambda *_: (0.49, -5), "choice_mass"),
    (lambda *_: (1, float("nan")), "choice_mass"),
    (lambda *_: (0.9, -1.5), "uncertain_or_order_sensitive"),
])
def test_an_order_disagreement_low_mass_or_weak_preference_holds(behavior, reason):
    row = dict(query(), drop=[2], scope="single")
    result = evaluate(row, nli(), Judge(behavior), {})
    assert result["baseline"] and not result["candidate"]
    assert result["joint"]["reason"] == reason


def test_existing_opposition_cannot_be_overridden_by_language_model():
    result = evaluate(query(), nli(against=True), Judge(lambda *_: (0.99, -8)), {})
    assert not result["candidate"] and result["hard_veto_ids"] == [2, 3]


def test_invalid_version_rights_and_overlap_are_rejected_before_judging():
    row = query()
    with pytest.raises(ValueError, match="binding"):
        open_query(dict(row, source_hash="another"))
    with pytest.raises(ValueError, match="not_available"):
        open_query(dict(row, article=dict(row["article"], local_inference=False)))
    with pytest.raises(ValueError, match="overlapping"):
        open_query(dict(row, drop=[1]))
    with pytest.raises(ValueError, match="scope"):
        open_query(dict(row, scope="single"))


def test_unconfirmed_eligibility_stays_protected_after_both_orders_approve():
    row = query()
    article = dict(row["article"], title="신용 대출 대상",
                   body="신용 대출을 취급한다.\n개인은 소득 기준을 충족해야 신청할 수 있다.")
    row.update(article=article, source_hash=digest(article), drop=[2], scope="single")
    result = evaluate(row, nli(), Judge(lambda *_: (1, -6)), {})
    assert result["individual"][0]["reason"] == "eligibility_not_repeated"
    assert result["joint"]["decision"] == "allow"
    assert not result["candidate"] and result["hard_veto_ids"] == [2]


def test_grade_keeps_review_separate_and_requires_frozen_source():
    row = query()
    output = dict(id=row["id"], row_hash=digest(row),
                  **evaluate(row, nli(), Judge(lambda *_: (0.9, -4)), {}))
    reference = dict(id=row["id"], source_hash=row["source_hash"], provenance="constructed_pair", judgment="review")
    summary = grade([row], [reference], [output])
    assert summary["constructed/bundle"]["review"]["candidate_allow"] == 1
    with pytest.raises(ValueError, match="binding"):
        grade([row], [dict(reference, source_hash="changed")], [output])


def test_paired_scoring_requires_shared_original_body_and_cited_positions():
    first = query()
    second = dict(first, id="u", article=dict(first["article"], title="다른 시험용 주장"))
    key = hashlib.sha256(first["article"]["body"].encode()).hexdigest()
    refs = [dict(id="t", judgment="dispensable", original_body_sha256=key),
            dict(id="u", judgment="material", original_body_sha256=key)]
    output = [dict(id="t", candidate=True, baseline=False), dict(id="u", candidate=False, baseline=False)]
    summary = grade_matched_titles([first, second], refs, output)
    assert summary["candidate"]["both_correct"] == 1
    assert summary["baseline"]["both_held"] == 1
    with pytest.raises(ValueError, match="incomplete"):
        grade_matched_titles([first, dict(second, keep=[2])], refs, output)
    with pytest.raises(ValueError, match="unbound"):
        grade_matched_titles([first, second], [dict(refs[0], original_body_sha256="stale"), refs[1]], output)


def test_order_preferences_are_distinct_from_the_two_order_threshold():
    row = query()
    result = dict(id=row["id"], **evaluate(row, nli(), Judge(lambda _, swapped: (0.95, -1 if swapped else 3)), {}))
    stats = order_diagnostics([row], [result])["constructed/bundle"]
    assert stats["direction"]["opposite"] == 1
    assert stats["first_prefers_loss"] == 1
    assert stats["vote_reason"]["uncertain_or_order_sensitive"] == 1


@pytest.fixture
def frozen_trial(tmp_path):
    q = query()
    ref = dict(id=q["id"], source_hash=q["source_hash"], judgment="dispensable", provenance="constructed_pair")
    raw = dict(id=q["id"], row_hash=digest(q), **evaluate(q, nli(), Judge(lambda *_: (0.9, -4)), {}))
    run = tmp_path / "run"
    run.mkdir()
    inputs, reference = tmp_path / "queries.jsonl", tmp_path / "references.jsonl"
    output, receipt = run / "raw.jsonl", run / "receipt.json"
    for path, record in ((inputs, q), (reference, ref), (output, raw)):
        write_json(path, record)
    sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    write_json(receipt, dict(complete=True, input_sha256=sha(inputs), raw_sha256=sha(output),
                             expected=1, protocol_hash="test"))
    return (inputs, reference, output, receipt), [
        "grade", "--input", str(inputs), "--reference", str(reference), "--reference-sha", sha(reference),
        "--run", str(run), "--out"
    ]


@pytest.mark.parametrize("source", range(4))
@pytest.mark.parametrize("link", ["direct", "symbolic", "hard"])
def test_grade_cli_preserves_frozen_bytes_on_output_collision(frozen_trial, tmp_path, monkeypatch, source, link):
    originals, argv = frozen_trial
    target = originals[source]
    destination = tmp_path / "output-alias"
    if link == "symbolic":
        destination.symlink_to(target)
    elif link == "hard":
        destination.hardlink_to(target)
    else:
        destination = target
    snapshots = [path.read_bytes() for path in originals]
    hashes = [hashlib.sha256(value).digest() for value in snapshots]
    monkeypatch.setattr(sys, "argv", argv + [str(destination)])
    with pytest.raises(ValueError, match="output_would_overwrite"):
        grade_cli()
    assert [path.read_bytes() for path in originals] == snapshots
    assert [hashlib.sha256(path.read_bytes()).digest() for path in originals] == hashes


def test_grade_cli_writes_and_refreshes_separate_aggregate(frozen_trial, tmp_path, monkeypatch):
    originals, argv = frozen_trial
    original_bytes = [path.read_bytes() for path in originals]
    destination = tmp_path / "graded.json"
    monkeypatch.setattr(sys, "argv", argv + [str(destination)])
    grade_cli()
    expected = destination.read_bytes()
    assert read_json(destination)["groups"]["constructed/bundle"]["dispensable"]["n"] == 1
    destination.write_text("stale")
    grade_cli()
    assert destination.read_bytes() == expected
    assert [path.read_bytes() for path in originals] == original_bytes
