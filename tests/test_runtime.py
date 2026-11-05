import sys

from clue.runtime import run_bounded


def test_bounded_process_returns_success(tmp_path):
    result = run_bounded(
        [sys.executable, "-c", "print('done')"], tmp_path / "ok.log", 5
    )
    assert result["returncode"] == 0
    assert not result["timed_out"]
    assert "done" in (tmp_path / "ok.log").read_text()


def test_bounded_process_stops_own_slow_process(tmp_path):
    result = run_bounded(
        [sys.executable, "-c", "import time;time.sleep(30)"], tmp_path / "slow.log", 0.2
    )
    assert result["timed_out"]
    assert result["wall_seconds"] < 10
