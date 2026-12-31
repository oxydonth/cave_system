""".github/actions/apt-install.sh: a mirror that crawls costs a bounded time, and the next attempt
asks another one. ``sudo`` and ``apt-get`` are stand-ins; ``timeout`` and ``sed`` are real."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / ".github" / "actions" / "apt-install.sh"
CLOUD = "http://cloud.example/ubuntu/\tpriority:1\n"
UBUNTU = "https://ubuntu.example/ubuntu/\tpriority:2\n"

pytestmark = pytest.mark.skipif(shutil.which("timeout") is None, reason="no timeout (coreutils)")


def install(tmp_path: Path, slow: str, mirrors: str = CLOUD + UBUNTU) -> tuple[int, str, list[str]]:
    """Run the script with an ``apt-get`` that runs ``slow`` first: its exit status, its output and
    the calls of ``apt-get``."""
    programs = tmp_path / "bin"
    programs.mkdir()
    for name, text in {
        "sudo": f'echo "$1" >> "{tmp_path}/as-root"\nexec "$@"',
        "apt-get": f'echo "$*" >> "{tmp_path}/calls"\n{slow}',
    }.items():
        (programs / name).write_text(f"#!/usr/bin/env bash\n{text}\n")
        (programs / name).chmod(0o755)
    (tmp_path / "mirrors").write_text(mirrors)
    done = subprocess.run(
        [str(SCRIPT), "age", "rclone"],
        env={
            **os.environ,
            "PATH": f"{programs}:{os.environ['PATH']}",
            "MIRRORS": str(tmp_path / "mirrors"),
            "APT_MIRRORS": str(tmp_path / "mirrors"),
            "APT_LIMIT": "1",
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    return done.returncode, done.stdout, (tmp_path / "calls").read_text().splitlines()


LOAD = "install -y --no-install-recommends --download-only age rclone"
INSTALL = "install -y --no-install-recommends --no-download age rclone"


def test_a_good_mirror_is_asked_once_and_stays(tmp_path):
    status, output, calls = install(tmp_path, "")
    assert (status, output, calls) == (0, "", ["update", LOAD, INSTALL])
    assert (tmp_path / "mirrors").read_text() == CLOUD + UBUNTU


@pytest.mark.parametrize(
    ("what", "before"), [("update", ["update"]), ("--download-only", ["update", LOAD])]
)
def test_a_mirror_that_crawls_is_left_for_the_next_one(tmp_path, what, before):
    slow = f'[[ "$*" == *{what}* ]] && grep -q priority:1 "$MIRRORS" && exec sleep 30\nexit 0'
    status, output, calls = install(tmp_path, slow)
    assert (status, calls) == (0, [*before, "update", LOAD, INSTALL])
    assert output.count("::warning::") == 1
    assert "left out the first mirror" in output
    # Everything that changes the runner runs as root, also what only a slow mirror brings about.
    as_root = (tmp_path / "as-root").read_text().split()
    assert as_root == ["timeout"] * len(before) + ["sed", "timeout", "timeout", "apt-get"]
    assert (tmp_path / "mirrors").read_text() == UBUNTU


def test_when_no_mirror_answers_it_fails_after_three_attempts(tmp_path):
    status, output, calls = install(tmp_path, "exit 100")
    assert (status, calls) == (1, ["update"] * 3)
    assert "::error::age rclone could not be loaded in 3 attempts" in output


def test_the_only_mirror_is_never_taken_out(tmp_path):
    _, output, _ = install(tmp_path, "exit 100", mirrors=CLOUD)
    assert output.count("no mirror to leave out") == 3
    assert (tmp_path / "mirrors").read_text() == CLOUD


def test_the_installation_has_no_limit_and_its_failure_is_the_script_s(tmp_path):
    slow = '[[ "$*" == *--no-download* ]] || exit 0\nsleep 2; exit 7'
    status, _, calls = install(tmp_path, slow)
    assert (status, calls) == (7, ["update", LOAD, INSTALL])


def test_on_a_runner_it_is_a_minute_and_the_runner_image_s_list_of_mirrors():
    text = SCRIPT.read_text(encoding="utf-8")
    assert "limit=${APT_LIMIT:-60}\n" in text
    assert "mirrors=${APT_MIRRORS:-/etc/apt/apt-mirrors.txt}\n" in text
