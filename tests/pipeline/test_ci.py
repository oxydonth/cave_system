"""The pipeline (``.github/workflows/ci.yml``): its parts of the suite are ``shard.py``'s, and
``ci-ok`` stands for every job."""

from __future__ import annotations

import fnmatch
import itertools
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from tests.pipeline import shard

REPO = Path(__file__).resolve().parents[2]
JOBS = yaml.safe_load((REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))[
    "jobs"
]
PARTS = JOBS["test-part"]
TOGETHER = JOBS["test"]


def step(job: dict, words: str) -> dict:
    """The one step of a job whose commands contain ``words``."""
    [found] = [step for step in job["steps"] if words in step.get("run", "")]
    return found


def test_the_parts_are_numbered_and_each_runs_its_own_of_all_of_them():
    include = PARTS["strategy"]["matrix"]["include"]
    suite = step(PARTS, "make test ")

    assert [entry["part"] for entry in include] == list(range(1, len(include) + 1))
    assert set(PARTS["strategy"]["matrix"]) == {"include"}
    assert suite["env"]["TEST_PART"] == "${{ matrix.part }}/${{ strategy.job-total }}"
    assert "if" not in suite
    # The head start is that of what runs besides the suite, in the last part only.
    assert [entry["extras"] for entry in include] == [
        entry["part"] == len(include) for entry in include
    ]
    assert shard.LAST_PART_HEAD_START > 0


def test_every_part_has_what_any_test_needs():
    """Only the Python 3.11 tests and hassfest are one part's: the image and the tools are not,
    since a test that needs them may fall into any part."""
    of_one_part = [step for step in PARTS["steps"] if "matrix.extras" in str(step.get("if", ""))]

    assert of_one_part == [step(PARTS, "make test-py311"), step(PARTS, "HASSFEST_IMAGE")]
    assert "if" not in step(PARTS, "for service in wmbusmeters zigbee2mqtt")
    assert "if" not in step(PARTS, "age rclone")
    for words in ("make test ", "make test-py311"):
        assert step(PARTS, words)["env"]["CAVE_REQUIRE_OFFSITE_TOOLS"] == "1"


def test_the_results_of_every_part_reach_the_job_that_checks_them():
    suite = step(PARTS, "make test ")["env"]
    [kept] = [step for step in PARTS["steps"] if "upload-artifact" in step.get("uses", "")]
    [read] = [step for step in TOGETHER["steps"] if "download-artifact" in step.get("uses", "")]
    names = [
        kept["with"]["name"].replace("${{ matrix.part }}", str(entry["part"]))
        for entry in PARTS["strategy"]["matrix"]["include"]
    ]

    assert len(set(names)) == len(names)
    assert fnmatch.filter(names, read["with"]["pattern"]) == names
    # Merged into one directory, so the files are named by the part.
    assert read["with"]["merge-multiple"] is True
    assert "--junitxml=test-parts/part-${{ matrix.part }}.xml" in suite["PYTEST_ADDOPTS"]
    assert suite["COVERAGE_FILE"] == "test-parts/coverage-${{ matrix.part }}"
    assert kept["with"]["path"] == read["with"]["path"] == "test-parts"
    assert kept["if"] == "${{ !cancelled() }}"

    check = step(TOGETHER, "tests.pipeline.results")
    assert 'results test-parts "${PARTS}" test-results.xml' in check["run"]
    assert check["env"]["PARTS"] == "${{ needs.test-part.outputs.parts }}"
    assert PARTS["outputs"]["parts"] == "${{ strategy.job-total }}"
    # With pipefail, or `tee` would hide its exit status.
    assert check["shell"] == "bash"
    assert "tests.devices.matrix test-results.xml" in step(TOGETHER, "devices.matrix")["run"]
    assert "if" not in check
    assert "continue-on-error" not in json.dumps([check, kept, read])


def test_no_failure_of_a_check_is_tolerated():
    """A tolerated failure leaves a job green, and `ci-ok` with it. Only the login to ghcr.io may
    fail: what is pulled then is pulled without it."""
    for name, job in JOBS.items():
        assert "continue-on-error" not in job, name
        tolerated = [step for step in job.get("steps", []) if "continue-on-error" in step]
        assert all("docker/login-action" in step["uses"] for step in tolerated), name
    for job in (PARTS, TOGETHER):
        runs = "\n".join(step.get("run", "") for step in job["steps"])
        assert "||" not in runs
        assert "set +e" not in runs
        # Without `shell: bash` a pipe has the result of its last command alone.
        piped = [step for step in job["steps"] if "|" in step.get("run", "")]
        assert all(step.get("shell") == "bash" for step in piped)


def test_missing_results_fail_and_a_part_run_again_replaces_its_own():
    [kept] = [step for step in PARTS["steps"] if "upload-artifact" in step.get("uses", "")]
    assert kept["with"]["if-no-files-found"] == "error"
    assert kept["with"]["overwrite"] is True


def test_the_job_that_checks_the_parts_also_runs_when_one_failed():
    assert set(TOGETHER["needs"]) == {"lint", "test-part"}
    assert TOGETHER["if"] == PARTS["if"]
    assert "!cancelled()" in TOGETHER["if"]


def make(*arguments: str, **variables: str) -> str:
    """The commands of a target, without running them."""
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("TEST_PART", "COV_REPORT", "MAKEFLAGS", "PYTEST_ADDOPTS")
    }
    done = subprocess.run(
        ["make", "--dry-run", "--no-print-directory", *arguments],
        cwd=REPO,
        env={**env, **variables},
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout


@pytest.mark.skipif(shutil.which("make") is None, reason="no make")
def test_make_test_runs_the_whole_suite_unless_a_part_is_asked_for():
    whole, part = make("test"), make("test", "COV_REPORT=", TEST_PART="2/3")
    suite, partly = whole.splitlines()[0], part.splitlines()[0]

    assert "--part" not in whole
    assert "--cov-report=term-missing" in whole
    assert "--part=2/3" in part
    assert partly.endswith("--cov-report=")
    assert partly.replace("--part=2/3", "").split() == suite.replace("term-missing", "").split()


@pytest.mark.skipif(shutil.which("make") is None, reason="no make")
def test_make_test_checks_the_floors_of_coverage_for_the_whole_suite_only():
    check = "python -m tests.pipeline.floors"

    assert make("test").rstrip().endswith(check)
    assert check not in make("test", TEST_PART="2/3")
    assert check not in make("test", PYTEST_ADDOPTS="-k one")


def test_the_job_that_puts_the_parts_together_checks_the_floors():
    names = [step.get("name") for step in TOGETHER["steps"]]
    floors = step(TOGETHER, "tests.pipeline.floors")

    assert names.index(floors["name"]) > names.index("Coverage of the whole suite")
    assert floors["if"] == "${{ !cancelled() }}"
    assert "continue-on-error" not in floors


# ------------------------------------------------------------------------------------------ ci-ok
def test_ci_ok_needs_every_job_but_the_ones_only_main_runs():
    """The server rehearsal of a push to main and the release are the only jobs it does not stand
    for; the release needs the rehearsal itself."""
    only_main = {
        name for name, job in JOBS.items() if "github.ref == 'refs/heads/main'" in job.get("if", "")
    }

    assert only_main == {"rehearsal", "release"}
    assert set(JOBS["ci-ok"]["needs"]) == set(JOBS) - only_main - {"ci-ok"}
    assert set(JOBS["release"]["needs"]) == (only_main - {"release"}) | {"ci-ok"}
    assert JOBS["ci-ok"]["name"] == "ci-ok"
    assert JOBS["ci-ok"]["if"] == "always()"


def ci_ok(event: str, code: str, **results: str) -> bool:
    needs = {
        job: {"result": results.get(job.replace("-", "_"), "success"), "outputs": {}}
        for job in JOBS["ci-ok"]["needs"]
    }
    needs["lint"]["outputs"] = {"code": code}
    [only] = JOBS["ci-ok"]["steps"]
    done = subprocess.run(
        ["bash", "-e", "-c", only["run"]],
        env={**os.environ, "NEEDS": json.dumps(needs), "EVENT": event},
        capture_output=True,
        check=False,
    )
    return done.returncode == 0


needs_jq = pytest.mark.skipif(shutil.which("jq") is None, reason="no jq")
AFTER_LINT = [job.replace("-", "_") for job in JOBS["ci-ok"]["needs"] if job != "lint"]


@needs_jq
def test_ci_ok_passes_when_every_job_did_and_for_documents_only():
    assert ci_ok("push", "true")
    assert ci_ok("pull_request", "true")
    assert ci_ok("pull_request", "false", **dict.fromkeys(AFTER_LINT, "skipped"))


@needs_jq
@pytest.mark.parametrize(
    ("job", "result"),
    list(itertools.product(["lint", *AFTER_LINT], ["failure", "cancelled", "skipped"])),
)
def test_ci_ok_fails_when_a_job_did_not_succeed(job, result):
    assert not ci_ok("pull_request", "true", **{job: result})
    assert not ci_ok("push", "false", **{job: result})
    if result != "skipped" or job == "lint":
        assert not ci_ok("pull_request", "false", **{job: result})
