import importlib.util
from pathlib import Path

from clue.contracts import validate_input


def test_authored_smoke_inputs_are_marked_and_cover_full_body():
    path = Path(__file__).parents[1] / "tools" / "run_model_smoke.py"
    spec = importlib.util.spec_from_file_location("model_smoke", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for article in module.synthetic_articles():
        assert validate_input(article)["ok"]
        assert article["data_origin"] == "synthetic"
        assert article["source_url"] is None
        assert article["segments"][-1]["end"] == len(article["body"])


def test_smoke_pass_requires_checked_output_and_no_approval_hold():
    path = Path(__file__).parents[1] / "tools" / "run_model_smoke.py"
    spec = importlib.util.spec_from_file_location("smoke_status", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.smoke_passed(
        [{"status": "completed", "checks_ok": True, "no_approval_status": "held"}]
    )
    assert not module.smoke_passed(
        [{"status": "completed", "checks_ok": False, "no_approval_status": "held"}]
    )
    assert not module.smoke_passed([])
