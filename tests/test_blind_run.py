import hashlib
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

from clue.records import write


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
    }
    r.verify_execution_lock(observed, dict(observed))
    for locked in (
        {"config_hash": "aaa"},
        dict(observed, runner_sha256="ccc"),
        dict(observed, environment={"python": "3.11.8"}),
    ):
        with pytest.raises(ValueError, match="execution lock"):
            r.verify_execution_lock(observed, locked)
