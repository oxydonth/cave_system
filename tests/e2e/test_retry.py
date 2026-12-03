""".github/actions/retry.sh, which the pipeline's image pulls go through: bounded, and honest about
the outcome."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

RETRY = Path(__file__).resolve().parents[2] / ".github" / "actions" / "retry.sh"


def retry(tmp_path: Path, script: str) -> subprocess.CompletedProcess[str]:
    """Run ``script`` through retry.sh without waiting between attempts; it may count its runs in
    the file ``runs``."""
    return subprocess.run(
        ["bash", str(RETRY), "bash", "-c", script],
        cwd=tmp_path,
        env={**os.environ, "RETRY_DELAY": "0"},
        capture_output=True,
        text=True,
        check=False,
    )


def runs(tmp_path: Path) -> int:
    return len((tmp_path / "runs").read_text())


def test_a_command_that_succeeds_runs_once(tmp_path):
    done = retry(tmp_path, "printf x >> runs")

    assert done.returncode == 0
    assert runs(tmp_path) == 1
    assert "::warning::" not in done.stdout


def test_a_passing_failure_is_tried_again(tmp_path):
    done = retry(tmp_path, 'printf x >> runs; [ "$(wc -c < runs)" -ge 2 ]')

    assert done.returncode == 0
    assert runs(tmp_path) == 2
    assert "::warning::attempt 1 of 3 failed with exit status 1" in done.stdout


def test_a_lasting_failure_stops_after_three_attempts_with_its_status(tmp_path):
    done = retry(tmp_path, "printf x >> runs; exit 7")

    assert done.returncode == 7
    assert runs(tmp_path) == 3
    assert done.stdout.count("::warning::") == 2
    assert "::error::failed 3 times, the last with exit status 7" in done.stdout
