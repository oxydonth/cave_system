"""The offline checks of `make lint` find what they are for (work package 53): zizmor a job with a
permission it does not need and an unpinned action, Ruff a shell started with input, actionlint a
pull request's title put into a script. Each runs on a made-up file in a temporary directory."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

WIDE_PERMISSIONS = """\
on: push
jobs:
  build:
    runs-on: ubuntu-24.04
    permissions: write-all
    steps:
      - uses: actions/checkout@v4
      - run: echo build
"""
TITLE_IN_A_SCRIPT = """\
on: pull_request
permissions:
  contents: read
jobs:
  greet:
    runs-on: ubuntu-24.04
    steps:
      - run: echo "${{ github.event.pull_request.title }}"
"""
SHELL_WITH_INPUT = """\
import subprocess


def show(name: str) -> None:
    subprocess.run(f"ls {name}", shell=True, check=False)
"""


def tool(name: str) -> str:
    found = shutil.which(name)
    if found is None:
        pytest.skip(f"{name} is not installed here (the pipeline has it)")
    return found


def workflow(tmp_path: Path, text: str) -> Path:
    path = tmp_path / ".github" / "workflows" / "made-up.yml"
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_zizmor_finds_a_permission_no_job_needs_and_an_unpinned_action(tmp_path):
    path = workflow(tmp_path, WIDE_PERMISSIONS)
    done = subprocess.run(
        [tool("zizmor"), "--offline", "--format", "plain", "--no-config", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode != 0
    assert "excessive-permissions" in done.stdout
    assert "unpinned-uses" in done.stdout


def test_zizmor_passes_the_repository_s_workflows():
    done = subprocess.run(
        [tool("zizmor"), "--offline", "--quiet", str(ROOT / ".github")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout


def test_ruff_still_finds_a_shell_started_with_input(tmp_path):
    path = tmp_path / "made_up.py"
    path.write_text(SHELL_WITH_INPUT, encoding="utf-8")
    done = subprocess.run(
        [tool("ruff"), "check", "--isolated", "--select", "S", "--output-format", "concise", path],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 1
    assert "S602" in done.stdout


def test_actionlint_still_finds_a_pull_request_s_title_in_a_script(tmp_path):
    path = workflow(tmp_path, TITLE_IN_A_SCRIPT)
    actionlint = tool("actionlint")
    if subprocess.run([actionlint, "-version"], capture_output=True, check=False).returncode:
        pytest.skip("actionlint's binary is not available here (the pipeline has it)")
    done = subprocess.run(
        [actionlint, "-no-color", str(path)],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
    )
    assert done.returncode == 1
    assert '"github.event.pull_request.title" is potentially untrusted' in done.stdout
