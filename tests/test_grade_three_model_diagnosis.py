from pathlib import Path

import pytest

from clue.citation import parts_of
from clue.core import canonical, digest
from clue.models import CHOICE_SYSTEMS, POSITIVE_CHOICE, QUESTIONS
from tools.article_study import grade_three_model_diagnosis as grade


def test_preservation_requires_correct_anchors_and_changes_require_correct_endpoints():
    assert grade.p1_pair(.75, .75, "retain_correct") == grade.FAIL
    assert grade.p1_pair(.15, .49, "normal_to_distorted_and_score_up") == grade.FAIL
    assert grade.p1_pair(.3, None, "normal_to_distorted_and_score_up") == grade.MISSING


def test_p1_low_mass_is_an_abstention_and_not_a_wrong_prediction():
    dq = dict(positive_choice="B", ab=[.1, .3], mass=.4, score=None, reason="format_mass")
    assert grade.dq_result({"dq1": dq}) is None
    assert grade.dq_result({"dq1": dict(dq, ab=[.25, .25], mass=.5, score=.5, reason=None)}) == .5
    for invalid in (dict(dq, score=.75), dict(dq, ab=[.25,.25], mass=.5), dict(dq, ab=[.8,.8], mass=1.6)):
        with pytest.raises(ValueError, match="mass"):
            grade.dq_result({"dq1": invalid})


def test_incomplete_duplicates_and_repaired_claims_are_counted_at_their_own_stage():
    a = {"title": "기사 제목", "body": "기업은 이익을 발표했다."}
    source = {"role": "support", "sufficient": [[1]]}
    missing = {"role": "insufficient", "sufficient": []}
    complete = [dict(part=1, support=[1], counter=[]), dict(part=2, support=[], counter=[])]
    p = [dict(claim="주장 하나"), dict(claim="주장 둘")]
    first = dict(reason="context", links=complete[:1])
    final = dict(reason="context", links=complete)
    record = dict(article_hash="hash", part_texts=p, sentence_count=1, proposal=first, first_candidate=None,
                  first_error="claim_links_missing_part", final_candidate=grade.linked_candidate(a, p, final),
                  trace=dict(raw=canonical(first), links=complete, format_complete=True))
    def check(r, phase="first"):
        return grade.assess_links(a, r, phase, {"edges": [source, missing]}, {}, set())
    assert check(record)["frozen"] == grade.MISSING
    assert check(record, "final")["frozen"] == grade.PASS
    duplicate = dict(record, first_error="claim_links_sentence_ids", proposal={"links": [
        dict(part=1, support=[1, 1], counter=[]), complete[1]]})
    assert check(duplicate)["frozen"] == grade.MISSING
    assert grade.first_format_status(duplicate, check(duplicate)) == "duplicate_sentence_id"
    interrupted = dict(record, first_candidate=record["final_candidate"], first_error=None,
                       trace=dict(raw=canonical(final), format_complete=False, request_error="constrained_response_incomplete"))
    assert check(interrupted)["frozen"] == grade.MISSING
    assert grade.first_format_status(interrupted, check(interrupted)) == "constrained_response_incomplete"
    assert grade.first_format_status(None, {"links": None}) == "not_run"


def test_alternative_and_extra_nominations_remain_distinguishable():
    ref = {"role": "support", "sufficient": [[1, 2], [3]]}
    def check(support, counter):
        return grade.role_assessment(dict(support=support, counter=counter), ref)
    assert check([3], [])["reconciled"] == grade.PASS
    assert check([1], [])["reconciled"] == grade.UNKNOWN
    assert check([3, 4], [])["frozen"] == grade.PASS
    assert check([3, 4], [])["reconciled"] == grade.UNKNOWN
    assert check([], [1, 2])["reconciled"] == grade.FAIL
    assert check([], [4])["reconciled"] == grade.UNKNOWN
    assert grade.role_assessment(dict(support=[], counter=[]), {"role": "insufficient"})["frozen"] == grade.PASS


def test_pairs_count_missing_and_distinct_groups():
    left = dict(a=grade.FAIL, b=grade.FAIL, c=grade.UNKNOWN, d=grade.MISSING)
    right = dict(a=grade.PASS, b=grade.PASS, c=grade.FAIL, d=grade.MISSING)
    res = grade.paired((left, right), list(left), dict(a="one", b="one", c="two", d="two"))
    assert res["n"] == 4 and res["independent_groups"] == 2
    assert res["other_only"] == 2 and res["unique_groups_per_cell"]["other_only"] == 1
    assert res["jointly_scored"] == 2 and sum(res["not_jointly_scored"].values()) == 2
    assert grade.combine([grade.FAIL, grade.UNKNOWN]) == grade.FAIL
    assert grade.combine([grade.MISSING, grade.FAIL]) == grade.MISSING


@pytest.fixture
def study_inputs_and_ax(tmp_path):
    article = dict(case_id="group", title="기업은 예산을 책정했다", body="기업은 예산을 책정했다.",
                   version="version1", local_inference=True, quotation=False)
    variant = dict(article, case_id="variant", title="기업은 예산을 책정하지 않았다", version="version2")
    special = dict(article, case_id="special", body="기업은 투자 계획을 부인했다.", version="version3")
    probe = dict(special, case_id="probe", title="투자가 연기됐다", version="version4")
    edges = [{"role": "support", "sufficient": [[1]]}]
    opposites = [{"role": "counter", "sufficient": [[1]]}]
    manifest = {"groups.json": {"group": {"original_group": "group_digest", "cohort": "main"},
                                "special": {"original_group": "other_digest", "cohort": "targeted"}},
                "references.json": {"group": {"edges": edges, "y": 0}, "variant": {"edges": opposites, "y": 1},
                                    "probe": {"edges": [{"role": "insufficient"}], "y": 1, "probe": "standalone"}},
                "pairs.json": [{"type": "denial", "base": "group", "variant": "variant", "group": "group",
                                "expected_p1": "normal_to_distorted_and_score_up", "cohort": "main"}],
                "human.json": {"group": {"h_p1": 0, "source_p1": 1, "version": "version1"}}}
    for f, v in manifest.items():
        (tmp_path/f).write_text(canonical(v))
    inputs = tmp_path/"inputs.jsonl"
    inputs.write_text("\n".join(canonical(a) for a in (article, variant, special, probe)) + "\n")
    def write_hashes():
        (tmp_path/"data.sha256").write_text("".join(
            f"{grade.file_hash(tmp_path/f)}  {f}\n" for f in [inputs.name, *manifest]))
    write_hashes()
    run = tmp_path/"ax"
    run.mkdir()
    ax = grade.read_json(Path(grade.__file__).with_name("three_model_checkpoints.json"))["ax"]
    p1_hash = digest([CHOICE_SYSTEMS["dq1"], QUESTIONS["dq1"], POSITIVE_CHOICE["dq1"]])
    env = dict(name="ax", input_sha256=grade.file_hash(inputs), repo=ax["repo"], revision=ax["revision"],
               p1_prompt_hash=p1_hash,
               tokenizer_revision=ax["revision"], prompt_hash=digest(list(grade.extraction_prompts("schema_roles"))),
               schema=dict(version=grade.FORMAT_VERSION, xgrammar=grade.XGRAMMAR_VERSION), thinking="model default")
    (run/"environment.json").write_text(canonical(env))
    out = []
    for a, s in ((article, .2), (variant, .8)):
        support = [1] if a is article else []
        counter = [1] if a is variant else []
        link = dict(part=1, support=support, counter=counter)
        obj = dict(reason="context", links=[link])
        cand = dict(claim=a["title"], reason="context", support=support, counter=counter)
        out.append(dict(id=a["case_id"], article_hash=digest(a), source_version=a["version"],
                        part_texts=parts_of(a["title"]), sentence_count=1, trace=dict(raw=canonical(obj), links=[link]),
                        first_candidate=cand, final_candidate=cand, proposal=obj,
                        dq1=dict(score=s, positive_choice="B", mass=1., ab=[1-s, s]), dq_seconds=.1,
                        selector_seconds=.1, peak_bytes=10, peak_reserved_bytes=10))
    (run/"raw.jsonl").write_text("\n".join(canonical(r) for r in out))
    return article, manifest, env, out, write_hashes


def test_aggregate_binds_first_response_to_source_and_exports_no_private_text(tmp_path, study_inputs_and_ax):
    article, manifest, env, out, write_hashes = study_inputs_and_ax
    run, p1_hash = tmp_path / "ax", env["p1_prompt_hash"]
    public, private = grade.grade(tmp_path, tmp_path, {})
    assert public["runs"]["ax"]["p1_prompt_sha256"] == p1_hash
    assert public["behavior"]["ax"]["denial"]["first_frozen"][grade.PASS] == 1
    assert public["behavior"]["qwen"]["denial"]["p1"][grade.MISSING] == 1
    assert public["original_p1"]["ax"]["h_p1"][grade.PASS] == 1
    assert public["original_p1"]["ax"]["source_p1"][grade.FAIL] == 1
    assert public["paired"]["qwen"]["h_p1"]["n"] == public["paired"]["qwen"]["source_p1"]["n"] == 1
    assert public["paired"]["qwen"]["input_reference_first_frozen"]["n"] == 3
    assert public["cohorts"]["targeted"]["paired"]["qwen"]["h_p1"]["n"] == 0
    assert public["formats"]["ax"]["first_output_status"] == {"valid_with_nominations": 2, "not_run": 2}
    assert public["original_p1"]["ax"]["h_p1"]["by_label"]["normal"][grade.PASS] == 1
    assert public["cohorts"]["main"]["n_inputs"] == public["cohorts"]["targeted"]["n_inputs"] == 2
    assert public["cohorts"]["targeted"]["n_pairs"] == 0
    assert public["cohorts"]["targeted"]["behavior"]["ax"]["all"]["p1"]["n"] == 0
    assert public["cohorts"]["targeted"]["standalone_probes"]["ax"]["standalone"]["input_reference_p1"]["n"] == 1
    assert all(x not in canonical(public) for x in (article["title"], article["body"], "version1"))
    assert private["by_model"]["ax"]["group"]["first"]["parts"][0]["tag"] == "registered_bundle"
    missing = env.copy()
    del missing["p1_prompt_hash"]
    wrong_order = digest([QUESTIONS["dq1"], CHOICE_SYSTEMS["dq1"], POSITIVE_CHOICE["dq1"]])
    reversed_choice = digest([CHOICE_SYSTEMS["dq1"], QUESTIONS["dq1"], "A"])
    for invalid in (missing, dict(env, p1_prompt_hash=wrong_order), dict(env, p1_prompt_hash=reversed_choice)):
        (run/"environment.json").write_text(canonical(invalid))
        with pytest.raises(ValueError, match="P1 comparison prompt hash"):
            grade.grade(tmp_path, tmp_path, {})
    (run/"environment.json").write_text(canonical(dict(env, prompt_hash="another-few-shot-prompt")))
    with pytest.raises(ValueError, match="prompt"):
        grade.grade(tmp_path, tmp_path, {})
    (run/"environment.json").write_text(canonical(env))
    out[0]["article_hash"] = "wrong version"
    (run/"raw.jsonl").write_text("\n".join(canonical(r) for r in out))
    with pytest.raises(ValueError, match="mismatch"):
        grade.grade(tmp_path, tmp_path, {})
    for invalid, error in ((manifest["pairs.json"] * 2, "duplicate"), ([dict(manifest["pairs.json"][0], cohort="targeted")], "cohort")):
        (tmp_path/"pairs.json").write_text(canonical(invalid))
        write_hashes()
        with pytest.raises(ValueError, match=error):
            grade.grade(tmp_path, tmp_path, {})


def test_official_bf16_profile_reuses_ax_without_reading_legacy_qwen(tmp_path, study_inputs_and_ax):
    _, _, ax_env, out, _ = study_inputs_and_ax
    legacy, legacy_details = grade.grade(tmp_path, tmp_path, {})
    assert legacy["models"] == ["ax", "qwen", "exaone"]
    # An unfinished Qwen 27B run in the same directory must never enter the new comparison.
    (tmp_path / "qwen").mkdir()
    (tmp_path / "qwen" / "raw.jsonl").write_text("legacy partial output")
    pins = grade.read_json(Path(grade.__file__).with_name("three_model_checkpoints.json"))
    new_models = ["ax", "qwen9", "gemma4"]
    for name in new_models[1:]:
        folder, pin = tmp_path / name, pins[name]
        folder.mkdir()
        env = dict(ax_env, name=name, repo=pin["repo"], revision=pin["revision"], tokenizer_revision=pin["revision"],
                   thinking="off", template_sha256=pin["chat_template_sha256"], weights_loader_sha256=None,
                   engine=dict(model_class=pin["architecture"], activation="bfloat16"))
        (folder / "environment.json").write_text(canonical(env))
        examples = out if name == "qwen9" else out[:1]
        (folder / "raw.jsonl").write_text("\n".join(canonical(row) for row in examples))

    result, detail = grade.grade(tmp_path, tmp_path, {}, profile=grade.BF16_PROFILE)
    assert result["models"] == detail["models"] == new_models
    assert result["runs"]["ax"] == legacy["runs"]["ax"]
    assert detail["by_model"]["ax"] == legacy_details["by_model"]["ax"]
    for section in [result, *result["cohorts"].values()]:
        assert section["profile"] == grade.BF16_PROFILE
        assert set(section["models"]) == set(section["runs"]) == set(section["behavior"]) == set(new_models)
        assert set(section["paired"]) == {"qwen9", "gemma4"}
        assert set(section["disagreements"]) == {"ax/qwen9", "ax/gemma4", "qwen9/gemma4"}
    for name in new_models:
        evidence = result["runs"][name]
        assert evidence["raw_sha256"] == grade.file_hash(tmp_path / name / "raw.jsonl")
        assert evidence["environment_sha256"] == grade.file_hash(tmp_path / name / "environment.json")
        assert evidence["input_sha256"] == ax_env["input_sha256"]
    assert result["paired"]["qwen9"]["pair_p1"]["both_correct"] == 1
    assert result["paired"]["gemma4"]["pair_p1"]["jointly_scored"] == 0

    folder = tmp_path / "qwen9"
    env = grade.read_json(folder / "environment.json")
    for changes in (
        {"name": "qwen"}, {"revision": pins["qwen"]["revision"]}, {"input_sha256": "different data"},
        {"engine": dict(env["engine"], activation="float16")}, {"weights_loader_sha256": "packed"},
        {"template_sha256": "community template"},
    ):
        (folder / "environment.json").write_text(canonical(dict(env, **changes)))
        with pytest.raises(ValueError, match="mismatch"):
            grade.grade(tmp_path, tmp_path, {}, profile=grade.BF16_PROFILE)
    (folder / "environment.json").write_text(canonical(env))
    (folder / "raw.jsonl").write_text(canonical(dict(out[0], article_hash="different article")))
    with pytest.raises(ValueError, match="article or numbering mismatch"):
        grade.grade(tmp_path, tmp_path, {}, profile=grade.BF16_PROFILE)
