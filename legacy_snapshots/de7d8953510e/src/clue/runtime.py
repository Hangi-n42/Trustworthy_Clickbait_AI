"""Bound an owned subprocess and its children without touching other jobs."""

import os
import signal
import subprocess
import time
from pathlib import Path


def run_bounded(command, log_path, timeout):
    if not isinstance(timeout, (int, float)) or timeout <= 0:
        raise ValueError("positive timeout required")
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    with log_path.open("wb") as output:
        options = (
            {"creationflags": subprocess.CREATE_NO_WINDOW}
            if os.name == "nt"
            else {"start_new_session": True}
        )
        process = subprocess.Popen(
            command, stdout=output, stderr=subprocess.STDOUT, **options
        )
        timed_out = False
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            if process.poll() is None:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                        capture_output=True,
                        check=False,
                        timeout=10,
                    )
                else:
                    os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=10)
    return {
        "returncode": process.returncode,
        "timed_out": timed_out,
        "wall_seconds": time.perf_counter() - start,
    }
