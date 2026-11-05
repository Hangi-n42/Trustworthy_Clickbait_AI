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
