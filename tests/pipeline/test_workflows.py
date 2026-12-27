"""The other workflows: what the security scan needs to compare a pull request with its base, that
every download the pipeline depends on is tried again, and that the server rehearsal starts for
what it uses."""

from __future__ import annotations

import re
import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
GITHUB = REPO / ".github"


def workflow(name: str) -> dict:
    return yaml.safe_load((GITHUB / "workflows" / name).read_text(encoding="utf-8"))


SCAN = workflow("security-scan.yml")
TRIGGERS = SCAN[True]  # YAML 1.1 reads the key `on` as true.


def test_the_scan_of_main_runs_every_day():
    [schedule] = TRIGGERS["schedule"]
    assert schedule["cron"].split()[2:] == ["*", "*", "*"]


# `home-assistant` is no scan and compares nothing with a base.
@pytest.mark.parametrize("job", [job for job in SCAN["jobs"] if job != "home-assistant"])
def test_every_job_of_the_scan_checks_out_the_merge_with_its_base(job):
    [checkout] = [s for s in SCAN["jobs"][job]["steps"] if "actions/checkout" in s.get("uses", "")]
    assert checkout["with"]["fetch-depth"] == 2
    assert "ref" not in checkout["with"]


def test_the_images_are_scanned_and_codeql_s_verdict_can_read_main_s_alerts():
    runs = [s.get("run", "") for s in SCAN["jobs"]["images"]["steps"]]
    assert "uv run --locked python -m security.scan images" in runs
    [verdict] = [s for s in SCAN["jobs"]["codeql"]["steps"] if s.get("name") == "Verdict"]
    # The token is given to a pull request's run only, which compares with main's alerts.
    assert verdict["env"]["GH_TOKEN"] == (
        "${{ github.event_name == 'pull_request' && github.token || '' }}"
    )
    assert SCAN["jobs"]["codeql"]["permissions"]["security-events"] == "write"


def commands(path: Path) -> list[str]:
    """The lines of a file, continued lines joined, comments left out."""
    joined = re.sub(r"\\\n\s*", " ", path.read_text(encoding="utf-8"))
    return [line for line in joined.splitlines() if not line.lstrip().startswith("#")]


DOWNLOAD = re.compile(r"docker pull|docker compose\b.*(?<![-\w])pull\b|playwright install")


@pytest.mark.parametrize(
    ("files", "wrapper"),
    [
        (sorted(GITHUB.glob("*/*.yml")) + sorted(GITHUB.glob("actions/*/*.yml")), "retry.sh"),
        (sorted((REPO / "tests" / "server").glob("*.sh")), "retried "),
    ],
    ids=["workflows", "rehearsal"],
)
def test_every_pull_and_browser_installation_is_tried_again(files, wrapper):
    found = [
        (path.name, line) for path in files for line in commands(path) if DOWNLOAD.search(line)
    ]
    assert found
    assert [(name, line) for name, line in found if wrapper not in line] == []


def test_the_debian_image_is_pulled_before_it_is_run():
    text = "\n".join(commands(GITHUB / "workflows" / "arm64.yml"))
    pull = text.index('retry.sh docker pull --quiet "${DEBIAN_IMAGE}"')
    assert pull < text.index('"${DEBIAN_IMAGE}" bash')


def test_the_rehearsal_starts_for_every_compose_file_it_uses():
    paths = workflow("server-rehearsal.yml")[True]["pull_request"]["paths"]
    used = {
        name
        for path in (REPO / "tests" / "server").glob("*.sh")
        for line in commands(path)
        for name in re.findall(r"-f (compose[\w.]*\.yaml)", line)
    }
    assert "compose.bluetooth.yaml" in used
    assert used <= set(paths)


def test_the_python_3_11_run_takes_its_tools_from_the_lock():
    locked = {
        p["name"]: p.get("version")
        for p in tomllib.loads((REPO / "uv.lock").read_text(encoding="utf-8"))["package"]
    }
    printed = subprocess.run(
        ["make", "--no-print-directory", "-n", "test-py311"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    for name in ("pytest", "pytest-xdist", "pyyaml"):
        assert f"--with {name}=={locked[name]} " in printed
