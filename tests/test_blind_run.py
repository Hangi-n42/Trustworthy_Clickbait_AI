import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from clue.provenance import seal_candidate
from clue.records import digest, read, write


def runner():
    script = Path(__file__).parents[1] / "tools" / "run_blind_evaluation.py"
    assert script.is_file(), "blind evaluation runner is missing"
    spec = importlib.util.spec_from_file_location("blind_runner", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_denominator_keeps_failures_missing_checks_and_pending():
    r = runner()
    rows = [
        {
            "generation": "completed",
            "scores": {"IG": 0, "SE": 1, "HCI": 2},
            "context": "passed",
            "checks_passed": True,
        },
        {
            "generation": "held",
            "scores": {"IG": None, "SE": 2, "HCI": 1},
            "context": "missing",
            "checks_passed": False,
        },
        {
            "generation": "failed",
            "scores": None,
            "context": "not_run",
            "checks_passed": False,
        },
        {
            "generation": "pending",
            "scores": None,
            "context": "not_run",
            "checks_passed": False,
        },
    ]
    for row in rows:
        row["private_rules_and_context_passed"] = row["checks_passed"]
    report = r.summarize(rows)
    assert report["total"] == 4
    assert report["generation"] == {
        "completed": 1,
        "held": 1,
        "failed": 1,
        "pending": 1,
    }
    assert report["predictions"]["IG"] == {"0": 1, "1": 0, "2": 0, "null": 1}
    assert report["no_prediction"] == 2
    assert report["context"] == {"passed": 1, "missing": 1, "not_run": 2}
    assert report["checks_passed"] == 1
    assert report["private_rules_and_context_passed"] == 1
    assert report["publication"] == {"attempted": 0, "provided": 0}


def test_blind_preflight_blocks_wrong_packet_and_cohort(tmp_path, article, candidate):
    r = runner()
    article["exposure"] = {"purpose": "evaluation", "reserved": True}
    r.validate_cohort([article], synthetic=True, exposed=set())
    with pytest.raises(ValueError):
        r.validate_cohort([article, article], synthetic=True, exposed=set())
    with pytest.raises(ValueError):
        r.validate_cohort(
            [article], synthetic=True, exposed={article["source_group_id"]}
        )
    with pytest.raises(ValueError):
        r.validate_cohort(
            [dict(article, reference_scores={})], synthetic=True, exposed=set()
        )
    with pytest.raises(ValueError):
        r.validate_cohort(
            [dict(article, data_origin="permitted_dataset")],
            synthetic=True,
            exposed=set(),
        )
    with pytest.raises(ValueError):
        r.validate_cohort([article], synthetic=False, exposed=set())
    packet = tmp_path / "data.jsonl"
    write(packet, article)
    with pytest.raises(ValueError, match="hash"):
        r.load_packet(packet, "0" * 64)


def test_blind_input_does_not_pass_reference_metadata_to_model(article, candidate):
    r = runner()
    article["exposure"] = {"purpose": "evaluation", "reserved": True}
    article["segments"][0]["human_scores"] = {"IG": 2}
    with pytest.raises(ValueError, match="metadata"):
        r.validate_cohort([article], synthetic=True, exposed=set())


def test_unconfirmed_quotation_rights_allow_private_check_only(article, candidate):
    r = runner()
    article["exposure"] = {"purpose": "evaluation", "reserved": True}
    article["rights"]["quotation"] = None
    r.validate_cohort([article], synthetic=True, exposed=set())
    assert (
        "quotation_not_permitted"
        in r.check_evidence(article, candidate, evaluation=True)["errors"]
    )


def test_forty_blind_rows_preserve_unicode_paragraph_breaks(
    tmp_path, article, candidate
):
    r = runner()
    text = "문장\u2028다음 문장"
    rows = [
        dict(
            article,
            body=text,
            segments=[dict(id="p1", start=0, end=len(text))],
            case_id=f"EVAL-{i:02}",
            source_group_id=f"fixture-{i}",
            data_origin="permitted_dataset",
            exposure={"purpose": "evaluation", "reserved": True},
        )
        for i in range(1, 41)
    ]
    raw = (
        b"\xef\xbb\xbf"
        + "\r\n".join(json.dumps(row, ensure_ascii=False) for row in rows).encode()
    )
    path = tmp_path / "input.jsonl"
    path.write_bytes(raw)
    assert r.load_packet(path, hashlib.sha256(raw).hexdigest()) == rows
    r.validate_cohort(rows, synthetic=False, exposed={"development"})
    with pytest.raises(ValueError):
        r.validate_cohort(rows[:-1], synthetic=False, exposed={"development"})


def test_freeze_accepts_manifest_commit_but_refuses_drift(tmp_path):
    module = runner()

    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(tmp_path), *args], text=True
        ).strip()

    git("init", "-q")
    files = [
        "src/clue/example.py",
        "tools/run_blind_evaluation.py",
        "docs/model/requirements-windows-lock.txt",
    ]
    for name in files:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("original\n")
    git("add", ".")

    def commit(message):
        git(
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            message,
        )

    commit("freeze code")
    frozen = git("rev-parse", "HEAD")
    (tmp_path / "freeze.json").write_text("{}\n")
    git("add", "freeze.json")
    commit("publish frozen settings")
    assert module.verify_checkout(tmp_path, frozen) == git("rev-parse", "HEAD")
    for name in files:
        path = tmp_path / name
        path.write_text("edited\n")
        with pytest.raises(ValueError, match="frozen"):
            module.verify_checkout(tmp_path, frozen)
        git("restore", name)
    (tmp_path / "src/clue/new.py").write_text("extra\n")
    with pytest.raises(ValueError, match="frozen"):
        module.verify_checkout(tmp_path, frozen)


@pytest.mark.parametrize(
    "rules,status,code,timeout,expected",
    [
        ([], "passed", 0, False, True),
        (["quotation_not_permitted"], "passed", 2, False, True),
        (
            ["quotation_not_permitted", "citation_not_at_location"],
            "passed",
            2,
            False,
            False,
        ),
        ([], "held", 2, False, False),
        ([], "passed", 1, False, False),
        ([], "passed", 0, True, False),
    ],
)
def test_private_check_counts_and_quotation_rights(
    rules, status, code, timeout, expected
):
    process = {"returncode": code, "timed_out": timeout}
    assert runner().private_checks_passed(rules, status, process) is expected


def test_execution_lock_detects_changed_values_and_missing_fields():
    r = runner()
    observed = {
        "config_hash": "aaa",
        "runner_sha256": "bbb",
        "environment": {"python": "3.11.9"},
        "stage_timeout_seconds": 600,
    }
    r.verify_execution_lock(observed, dict(observed))
    for locked in (
        {"config_hash": "aaa"},
        dict(observed, runner_sha256="ccc"),
        dict(observed, environment={"python": "3.11.8"}),
        dict(observed, stage_timeout_seconds=600.0),
    ):
        with pytest.raises(ValueError, match="execution lock"):
            r.verify_execution_lock(observed, locked)


def team_freeze_record(bindings):
    return {
        "freeze_ref": "https://example.invalid/issue-31#freeze",
        "frozen_at": "2026-11-24T09:30:00+09:00",
        "human_reference_sha256": "a" * 64,
        **bindings,
    }


def test_team_freeze_binds_the_approved_record_and_all_run_inputs(tmp_path):
    r = runner()
    path = tmp_path / "freeze.json"
    bindings = {
        "checkout_revision": "a" * 40,
        "code_revision": "b" * 40,
        "execution_lock_hash": "c" * 64,
        "input_sha256": "d" * 64,
        "development_groups_hash": "e" * 64,
    }
    record = team_freeze_record(bindings)
    write(path, record)
    approved_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    assert r.verify_team_freeze(path, approved_hash, bindings) == record
    with pytest.raises(ValueError, match="record hash mismatch"):
        r.verify_team_freeze(path, "f" * 64, bindings)
    for key, value in bindings.items():
        changed = {**bindings, key: "f" * len(value)}
        with pytest.raises(ValueError, match=key):
            r.verify_team_freeze(path, approved_hash, changed)
    for change, message in (
        ({"frozen_at": "2026-11-24T09:30:00"}, "timezone"),
        ({"human_reference_sha256": None}, "human reference hash"),
        ({"reference_scores": {}}, "record fields"),
    ):
        write(path, {**record, **change})
        current_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        with pytest.raises(ValueError, match=message):
            r.verify_team_freeze(path, current_hash, bindings)


def test_freeze_precedes_input_and_abort_details_are_retained(
    tmp_path, article, monkeypatch
):
    r = runner()
    config = {"code_revision": "a" * 40, "revision": "b" * 40}
    checkout = "c" * 40
    groups = ["development-example"]
    lock = {"config_hash": digest(config), "code_revision": config["code_revision"]}
    input_sha = "d" * 64
    files = {
        "config": config,
        "lock": lock,
        "groups": groups,
        "freeze": team_freeze_record(
            {
                "checkout_revision": checkout,
                "code_revision": config["code_revision"],
                "execution_lock_hash": digest(lock),
                "input_sha256": "e" * 64,
                "development_groups_hash": digest(groups),
            }
        ),
    }
    for name, value in files.items():
        write(tmp_path / f"{name}.json", value)
    freeze_file = tmp_path / "freeze.json"
    monkeypatch.setattr(r, "verify_checkout", lambda *_: checkout)
    monkeypatch.setattr(r, "observed_execution", lambda *_: lock)
    monkeypatch.setenv("PYTHONPATH", "")
    monkeypatch.setenv("CLUE_REVIEW_KEY", "x" * 32)

    def cannot_read(*_):
        pytest.fail("unapproved article packet was read")

    load_packet = r.load_packet
    monkeypatch.setattr(r, "load_packet", cannot_read)
    output = tmp_path / "run"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            str(r.__file__),
            "--input",
            str(tmp_path / "unreadable.jsonl"),
            "--input-sha256",
            input_sha,
            "--config",
            str(tmp_path / "config.json"),
            "--execution-lock",
            str(tmp_path / "lock.json"),
            "--development-groups",
            str(tmp_path / "groups.json"),
            "--freeze-ref",
            str(freeze_file),
            "--freeze-ref-sha256",
            hashlib.sha256(freeze_file.read_bytes()).hexdigest(),
            "--out",
            str(output),
        ],
    )
    with pytest.raises(ValueError, match="binding mismatch: input_sha256"):
        r.main()
    assert not output.exists()

    rows = [
        {
            **article,
            "case_id": f"EVAL-{index:02d}",
            "source_group_id": f"fixture-{index}",
            "data_origin": "permitted_dataset",
            "segments": [{"id": "p1", "start": 0, "end": len(article["body"])}],
            "exposure": {"purpose": "evaluation", "reserved": True},
        }
        for index in range(1, 41)
    ]
    input_file = tmp_path / "fixture.jsonl"
    input_file.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows), encoding="utf-8"
    )
    input_sha = hashlib.sha256(input_file.read_bytes()).hexdigest()
    write(freeze_file, {**files["freeze"], "input_sha256": input_sha})
    freeze_sha = hashlib.sha256(freeze_file.read_bytes()).hexdigest()
    for option, value in (
        ("--input", str(input_file)),
        ("--input-sha256", input_sha),
        ("--freeze-ref-sha256", freeze_sha),
    ):
        sys.argv[sys.argv.index(option) + 1] = value
    monkeypatch.setattr(r, "load_packet", load_packet)

    def fail_first_stage(*_):
        raise ValueError("unbound checker receipt")

    monkeypatch.setattr(r, "execute_article", fail_first_stage)
    with pytest.raises(ValueError, match="unbound checker receipt"):
        r.main()
    setup = read(output / "setup.json")
    assert setup["freeze_ref_sha256"] == freeze_sha
    assert setup["human_reference_sha256"] == files["freeze"]["human_reference_sha256"]
    ledger = read(output / "ledger.json")
    assert len(ledger) == 40
    assert ledger[0]["execution_error"] == {
        "type": "ValueError",
        "detail": "unbound checker receipt",
    }
    assert all(row["generation"] == "pending" for row in ledger[1:])
    assert not (output / "summary.json").exists()


def test_generation_failure_keeps_manifest_stage_and_error(
    tmp_path, article, monkeypatch
):
    r = runner()
    folder = tmp_path / "case"
    error = "input_plus_output_exceeds_16384; no truncation performed"

    def failed_inference(*_):
        write(
            folder / "infer" / "run_manifest.json",
            {
                "status": "failed",
                "stage": "runtime",
                "error_type": "ValueError",
                "error": error,
                "errors": [],
            },
        )
        return {"returncode": 2, "timed_out": False}

    monkeypatch.setattr(r, "run_bounded", failed_inference)
    row = {"scores": None, "context": "not_run"}
    r.execute_article(article, {}, tmp_path / "config.json", folder, row, "x" * 32)
    assert row["generation"] == "failed"
    assert row["generation_stage"] == "runtime"
    assert row["generation_error"] == error
    assert row["error_type"] == "ValueError"
    assert row["scores"] is None


@pytest.mark.parametrize("receipt_exists", [True, False])
def test_checker_failure_keeps_detail_or_timeout(
    tmp_path, article, candidate, monkeypatch, receipt_exists
):
    r = runner()
    article["exposure"] = {"purpose": "evaluation", "reserved": True}
    folder = tmp_path / "case"
    key = "x" * 32
    cfg = {}
    candidate.update(config_id=digest(cfg), origin="natural_ax_output")
    candidate = seal_candidate(article, candidate, key, raw_hash="a" * 64)
    receipt = {
        "status": "failed",
        "stage": "headline_probe",
        "error_type": "RuntimeError",
        "error": "test checker failure",
        "errors": ["context_check_failed"],
        "config": cfg,
        "evaluation": True,
        "article_hash": digest(article),
        "candidate_hash": digest(candidate),
        "checker_version": r.CONTEXT_VERSION,
        "checker_prompt_hash": digest(r.CONTEXT_PROMPTS),
    }

    def run_stage(command, *_):
        if "infer" in command:
            write(
                folder / "infer" / "run_manifest.json",
                {
                    "status": "completed",
                    "evaluation": True,
                    "input_hash": digest(article),
                    "config_id": digest(cfg),
                    "run_id": candidate["analysis_id"],
                },
            )
            write(folder / "infer" / "candidate.json", candidate)
            return {"returncode": 0, "timed_out": False}
        if receipt_exists:
            write(
                folder / "check" / "context" / "check.json",
                {**receipt, "signature": r.signature(receipt, key)},
            )
        return {"returncode": 2, "timed_out": not receipt_exists}

    monkeypatch.setattr(r, "run_bounded", run_stage)
    row = {"checks_passed": False, "private_rules_and_context_passed": False}
    r.execute_article(article, cfg, tmp_path / "config.json", folder, row, key)
    assert row["generation"] == "completed"
    assert row["checks_passed"] is False
    if receipt_exists:
        assert row["context"] == "failed"
        assert row["context_stage"] == "headline_probe"
        assert row["context_error"] == "test checker failure"
        assert row["context_error_type"] == "RuntimeError"
    else:
        assert row["context"] == "missing"
        assert row["context_errors"] == ["check_worker_timeout"]
