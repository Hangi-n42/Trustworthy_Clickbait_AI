import pytest

from clue.core import canonical, digest, write_json
from tools.article_study import grade_role_format as grade


ARTICLE = {"title": "기업이 신주를 발행한다", "body": "신주를 발행한다. 이사회가 열렸다. 일정을 발표했다."}
NO_EVIDENCE = {"kind": "hold", "alternatives": [[{"support": [], "counter": []}]]}


def row(support=(), counter=()):
    return {"part": 1, "support": list(support), "counter": list(counter)}


def raw(links):
    return canonical({"reason": "context", "links": links})


def record(text, **fields):
    return {"generation": {"raw": text, "generated_tokens": 15, "max_new_tokens": 80,
                           "ended_with_eos": True, "format_complete": True, **fields}}


@pytest.mark.parametrize(("result", "expected"), [
    ({"generation": {"request_error": "full_input_exceeds_budget"}}, "no_response"),
    (record(raw([row()]) + "\n" + raw([row()])), "invalid_format"),
    (record(raw([])), "missing_part"),
    (record(raw([row()]), format_complete=False), "unfinished_generation"),
    (record(raw([row()]), ended_with_eos=False, generated_tokens=80), "unfinished_generation"),
    (record(raw([row([1], [1])])), "unusable_nomination"),
    (record(raw([row()])), "empty"),
])
def test_strict_counts_do_not_reward_incomplete_output(result, expected):
    obs = grade.assess(result, ARTICLE, NO_EVIDENCE, constrained=True)
    assert obs.state == expected
    assert obs.counts["usable_justified_empty"] == (expected == "empty")
    assert obs.counts["usable_exact"] == (expected == "empty")
    if expected == "invalid_format":
        assert obs.counts["first_multiple_json_objects"]


def test_historical_missing_token_telemetry_is_unknown_but_required_on_new_traces():
    result = {"generation": {"raw": raw([row()])}}
    assert "first_measured" not in grade.assess(result, ARTICLE, NO_EVIDENCE, measured=False).counts
    with pytest.raises(ValueError, match="invalid_generation_telemetry"):
        grade.assess(result, ARTICLE, NO_EVIDENCE)
    with pytest.raises(ValueError, match="missing_format_completion"):
        grade.assess(record(raw([row()]), format_complete=None), ARTICLE, NO_EVIDENCE, constrained=True)


def test_raw_oversize_at_output_cap_has_no_eligible_deletion_or_source_witness():
    response = record(raw([row([1, 2, 3])]), ended_with_eos=False, generated_tokens=80)
    obs = grade.assess(response, ARTICLE, NO_EVIDENCE, [("support", [{1}])], constrained=True)
    assert obs.state == "unfinished_generation" and obs.counts["over_article"]
    assert obs.source["status"] == "invalid_or_no_response"
    assert obs.source["deletion"] is None and obs.source["parts"] is None


@pytest.mark.parametrize(("constrained", "truncated", "expected"), [
    (False, False, "bounded_nonempty"),
    (False, True, "invalid_format"),
    (True, False, "unfinished_generation"),
    (True, True, "unfinished_generation"),
])
def test_output_cap_records_length_but_uses_the_profile_acceptance_rule(constrained, truncated, expected):
    text = raw([row([1])])
    trace = record(text[:-1] if truncated else text, ended_with_eos=False, generated_tokens=80)
    if constrained:
        trace["generation"]["format_complete"] = False
    else:
        del trace["generation"]["format_complete"]
    ref = {"alternatives": [[{"support": [1], "counter": []}]], "kind": "direct"}
    obs = grade.assess(trace, ARTICLE, ref, [("support", [{1}])], constrained=constrained)
    assert obs.state == expected and obs.counts["first_output_cap_without_eos"]
    assert obs.counts["first_format_unfinished"] == constrained
    assert obs.counts["format_failure"] == truncated
    assert obs.counts["usable_exact"] == (expected == "bounded_nonempty")
    assert (obs.source["status"] == "exact") == (expected == "bounded_nonempty")


def test_same_id_in_opposite_roles_across_parts_is_not_a_complete_source_match():
    article = dict(ARTICLE, title="가온은 확대한다, 다온은 연기한다")
    first = [row([1]), dict(row(counter=[1]), part=2)]
    claims = [("support", [{1}]), ("counter", [{1}])]
    obs = grade.assess(record(raw(first)), article, {"alternatives": None}, claims)
    assert obs.state == "unusable_nomination" and obs.source["parts"] is None


def test_swapping_wrong_evidence_is_a_new_error_even_when_totals_are_unchanged():
    before = grade.assess(record(raw([row([3], [1])])), ARTICLE, NO_EVIDENCE)
    after = grade.assess(record(raw([row([3], [2])])), ARTICLE, NO_EVIDENCE)
    diff = grade.transitions(before, after)
    assert diff["cases_with_new_wrong_counter"] == diff["new_wrong_counter_edges"] == 1
    assert not diff["cases_with_new_wrong_support"]
    malformed = grade.assess(record("{}"), ARTICLE, NO_EVIDENCE)
    now_empty = grade.assess(record(raw([row()])), ARTICLE, NO_EVIDENCE)
    assert grade.transitions(malformed, now_empty)["past_format_failure_to/empty"] == 1


def test_losing_half_a_required_pair_cannot_count_as_preserving_the_earlier_witness():
    pair = {"kind": "needed_pair", "alternatives": [[{"support": [1, 2], "counter": []}]]}
    before = grade.assess(record(raw([row([1, 2])])), ARTICLE, pair)
    partial = grade.assess(record(raw([row([1])])), ARTICLE, pair)
    empty = grade.assess(record(raw([row()])), ARTICLE, pair)
    assert not partial.wrong_edges
    assert grade.transitions(before, partial)["complete_positive_witness_lost"] == 1
    assert grade.transitions(before, empty)["exact_nonempty_to_empty"] == 1


def test_archived_control_cannot_be_substituted_by_a_relabelled_run(tmp_path, monkeypatch):
    prompts = lambda name: ("same", "same") if name in ("roles", "schema_roles") else (name, name)
    monkeypatch.setattr(grade, "extraction_prompts", prompts)
    monkeypatch.setattr(grade.grader, "validate_frozen_inputs", lambda *args: None)
    articles = [dict(ARTICLE, case_id="dev")]
    refs = {"dev": {"cohort": "real", "kind": "selection", "article_hash": digest(articles[0]), "alternatives": None}}
    def save(base, profile, first, *, code, hist):
        p = tmp_path / base / profile
        p.mkdir(exist_ok=True, parents=True)
        r = dict(record(first), case_id="dev", article_hash=digest(articles[0]), fingerprint=profile,
                 candidate=None, preview=None, errors={}, scores={}, alt={})
        if hist:
            r["generation"] = {"raw": first}
        path = p / "raw.jsonl"
        path.write_text(canonical(r) + "\n", encoding="utf-8")
        h = grade.grader.file_hash(path)
        receipt = dict(completed=True, profile=profile, input_sha256="frozen", expected=1,
                   raw_sha256=h, prompt_hashes=[digest(x) for x in prompts(profile)], model=profile,
                   snapshots={}, gpu="A100", python="3.12", packages=dict.fromkeys(grade.CORE_PACKAGES, "pinned"),
                   code=code, seconds=1)
        if profile == "schema_roles":
            module = grade.evidence_format
            receipt["format_decoder"] = {"version": module.FORMAT_VERSION, "xgrammar": module.XGRAMMAR_VERSION,
                "implementation_sha256": grade.grader.file_hash(grade.Path(module.__file__)),
                "vocab_size": 3, "eos_token_ids": [2]}
        write_json(p / "receipt.json", receipt)
        if hist:
            monkeypatch.setitem(grade.HISTORY, profile, h)

    for p in ("baseline", "roles"):
        save("history", p, raw([row([1])]), code="previous", hist=True)
    for p in grade.TRIALS:
        save("runs", p, raw([row([1])]), code="new", hist=False)
    def result():
        return grade.summarize(articles, refs, "frozen", "ref", tmp_path/"runs", tmp_path/"history", None)
    scored = result()
    assert scored["historical_b_replayed"] == scored["identical_upstream_cases"] == 1
    assert scored["profile_counts"]["schema_roles"]["real/1_part"]["bounded_nonempty"] == 1
    assert not scored["checks"]["schema_roles"]["counter_60"]
    save("runs", "roles", raw([row([2])]), code="new", hist=False)
    with pytest.raises(ValueError, match="historical_b_replay_mismatch"):
        result()
