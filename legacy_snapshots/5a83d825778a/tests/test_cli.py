import json
import os
import subprocess
import sys
from pathlib import Path


def run(*args, env=None, input=None):
    settings = {
        **os.environ,
        "PYTHONPATH": str(Path(__file__).parents[1] / "src"),
        "PYTHONUTF8": "1",
    }
    if env:
        settings.update(env)
    return subprocess.run(
        [sys.executable, "-m", "clue", *map(str, args)],
        input=input,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=settings,
    )


def test_environment_command():
    proc = run("environment")
    assert proc.returncode == 0
    assert "python" in json.loads(proc.stdout)


def test_cli_missing_review_hides_analysis(tmp_path, article, candidate, policy):
    for name, value in [
        ("article", article),
        ("candidate", candidate),
        ("policy", policy),
    ]:
        (tmp_path / f"{name}.json").write_text(json.dumps(value), encoding="utf-8")
    proc = run(
        "publish",
        "--input",
        tmp_path / "article.json",
        "--candidate",
        tmp_path / "candidate.json",
        "--policy",
        tmp_path / "policy.json",
        "--out",
        tmp_path / "output",
        env={"CLUE_REVIEW_KEY": "x" * 40},
    )
    assert proc.returncode == 2
    assert json.loads(proc.stdout)["status"] == "held"
    assert candidate["reason"] not in proc.stdout
    assert (tmp_path / "output" / "publication_log.jsonl").exists()


def test_publication_log_failure_never_prints_bundle(
    tmp_path, article, candidate, policy
):
    from clue.cli import publish_record
    from clue.review import make_review

    key = "x" * 40
    review = make_review(
        article,
        candidate,
        policy,
        account="tester",
        secret=key,
        decision="approve",
        reason="checked",
        context={
            k: True for k in ["subject", "scope", "negation", "conditions", "certainty"]
        },
    )
    out = tmp_path / "out"
    out.mkdir()
    (out / "publication_log.jsonl").mkdir()
    result = publish_record(article, candidate, review, policy, out, key)
    assert result["status"] == "held"
    assert "bundle" not in result


def test_cli_review_and_publication_then_version_change(
    tmp_path, article, candidate, policy
):
    import getpass

    policy["reviewers"] = {getpass.getuser(): "local-test-reviewer"}
    for name, value in [
        ("article", article),
        ("candidate", candidate),
        ("policy", policy),
    ]:
        (tmp_path / f"{name}.json").write_text(json.dumps(value), encoding="utf-8")
    common = [
        "--input",
        tmp_path / "article.json",
        "--candidate",
        tmp_path / "candidate.json",
        "--policy",
        tmp_path / "policy.json",
        "--out",
        tmp_path / "out",
    ]
    env = {"CLUE_REVIEW_KEY": "t" * 40}
    reviewed = run(
        "review",
        *common,
        env=env,
        input="READ\ny\ny\ny\ny\ny\napprove\nsynthetic evidence checked\n",
    )
    assert reviewed.returncode == 0, reviewed.stdout
    published = run(
        "publish", *common, "--review", tmp_path / "out" / "review.json", env=env
    )
    assert json.loads(published.stdout)["status"] == "provided"
    article["context_version"] = "changed"
    (tmp_path / "article.json").write_text(json.dumps(article), encoding="utf-8")
    stale = run(
        "publish", *common, "--review", tmp_path / "out" / "review.json", env=env
    )
    assert stale.returncode == 2
    assert "bundle" not in json.loads(stale.stdout)


def test_wrong_json_shape_is_held(tmp_path):
    (tmp_path / "bad.json").write_text("[]", encoding="utf-8")
    proc = run("validate", "--input", tmp_path / "bad.json")
    assert proc.returncode == 2
    assert json.loads(proc.stdout)["status"] == "held"
