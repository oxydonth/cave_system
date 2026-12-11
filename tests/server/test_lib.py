"""The server rehearsal's own bookkeeping (tests/server/lib.sh): known findings, results and the
machine's time zone.

The rehearsal itself runs only on GitHub (docs/operations.md, "The server rehearsal"); these
tests run its helpers here, without a machine.
"""

from __future__ import annotations

import datetime
import os
import re
import subprocess
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

LIB = Path(__file__).resolve().parent / "lib.sh"


def run_part(tmp_path: Path, findings: str, *checks: tuple[str, bool]) -> tuple[int, list[str]]:
    """Run a part named "provision" with the given checks (name, passes) and a known-findings
    file; return the exit status and the result lines."""
    known = tmp_path / "known-findings.tsv"
    known.write_text(findings)
    lines = [f". '{LIB}'", "part provision"]
    lines += [f"check '{name}' {'true' if passes else 'false'}" for name, passes in checks]
    done = subprocess.run(
        ["bash", "-c", "\n".join(lines)],
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "REHEARSAL_DIR": str(tmp_path / "run"),
            "REHEARSAL_PARTS": "all",
            "KNOWN_FINDINGS": str(known),
        },
        check=False,
    )
    results = (tmp_path / "run" / "results.tsv").read_text().splitlines()
    return done.returncode, results


def outcome(results: list[str], name: str) -> str:
    [line] = [line for line in results if line.split("\t")[2] == name]
    return line.split("\t")[3]


@pytest.fixture(autouse=True)
def _bash_available() -> None:
    if subprocess.run(["bash", "-c", "true"], check=False).returncode != 0:
        pytest.skip("no bash")


def test_a_listed_finding_that_fails_is_reported_and_does_not_fail_the_part(tmp_path):
    status, results = run_part(
        tmp_path, "provision\tbroken thing\t#7\n", ("broken thing", False), ("fine", True)
    )

    assert status == 0
    assert outcome(results, "broken thing") == "FINDING"
    assert outcome(results, "(whole part)") == "PASS"


def test_a_listed_finding_that_passes_fails_the_part(tmp_path):
    status, results = run_part(tmp_path, "provision\tbroken thing\t#7\n", ("broken thing", True))

    assert status == 1
    assert outcome(results, "broken thing") == "FAIL"


def test_any_other_failure_fails_the_part(tmp_path):
    status, results = run_part(tmp_path, "provision\tbroken thing\t#7\n", ("another thing", False))

    assert status == 1
    assert outcome(results, "another thing") == "FAIL"


@pytest.mark.parametrize(
    "line",
    [
        "provision\tbroken thing\n",
        "provision\tbroken thing\tissue 7\n",
        "provision broken thing #7\n",
    ],
)
def test_a_malformed_line_of_known_findings_fails_the_part(tmp_path, line):
    status, results = run_part(tmp_path, f"# a comment\n\n{line}", ("broken thing", False))

    assert status == 1
    assert outcome(results, "(known-findings.tsv)") == "FAIL"


def test_comments_and_blank_lines_are_no_findings(tmp_path):
    status, results = run_part(tmp_path, "# provision\tfine\t#7\n\n", ("fine", True))

    assert status == 0
    assert outcome(results, "fine") == "PASS"


SUMMARY = Path(__file__).resolve().parent / "summary.sh"


def run_parts(tmp_path: Path, skip: str, *parts: str) -> tuple[list[int], str, int]:
    """Run parts that each pass one check, with REHEARSAL_SKIP set, then the summary. Return each
    part's exit status, the summary and the summary's exit status."""
    known = tmp_path / "known-findings.tsv"
    known.write_text("")
    env = {
        **os.environ,
        "REHEARSAL_DIR": str(tmp_path / "run"),
        "REHEARSAL_PARTS": "all",
        "REHEARSAL_SKIP": skip,
        "REHEARSAL_SKIP_REASON": "no path it tests changed",
        "KNOWN_FINDINGS": str(known),
    }
    statuses = [
        subprocess.run(
            ["bash", "-c", f". '{LIB}'\npart {name}\ncheck 'it works' true"], env=env, check=False
        ).returncode
        for name in parts
    ]
    summary = tmp_path / "summary.md"
    done = subprocess.run(
        ["bash", str(SUMMARY)], env={**env, "GITHUB_STEP_SUMMARY": str(summary)}, check=False
    )
    return statuses, summary.read_text(), done.returncode


def test_a_skipped_part_runs_nothing_and_is_named_in_the_summary(tmp_path):
    statuses, summary, status = run_parts(tmp_path, "watch", "down-up", "watch")

    assert statuses == [0, 0]
    results = (tmp_path / "run" / "results.tsv").read_text().splitlines()
    watch = [line.split("\t") for line in results if line.startswith("watch\t")]
    assert watch == [["watch", "part", "(skipped)", "SKIPPED", "0", "no path it tests changed"]]
    assert status == 0
    assert re.search(r"^## Server rehearsal: passed in 0m\d\ds \(skipped: watch\)$", summary, re.M)
    assert "| watch | skipped |" in summary
    assert "| down-up | PASS |" in summary
    assert "### Skipped\n- watch: no path it tests changed" in summary


def test_without_a_skip_every_part_runs(tmp_path):
    _, summary, status = run_parts(tmp_path, "", "down-up", "watch")

    assert status == 0
    assert "| watch | PASS | 1 |" in summary
    assert "skipped" not in summary.lower()


WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "server-rehearsal.yml"


def lib(tmp_path: Path, command: str) -> str:
    """What a command prints with lib.sh sourced."""
    done = subprocess.run(
        ["bash", "-c", f". '{LIB}'\n{command}"],
        capture_output=True,
        text=True,
        env={**os.environ, "REHEARSAL_DIR": str(tmp_path / "run")},
        check=True,
    )
    return done.stdout.strip()


def test_the_longest_rehearsal_is_the_jobs_timeout(tmp_path):
    [minutes] = re.findall(r"^ +timeout-minutes: (\d+)$", WORKFLOW.read_text(), re.M)

    assert lib(tmp_path, 'echo "${REHEARSAL_LONGEST}"') == str(int(minutes) * 60)


# The nightly timers, local time: the backup from 02:30 (scripts/systemd/cave-backup.timer) and
# the update until 03:45 (cave-update.timer, 03:30 plus up to 15 minutes).
FIRST_NIGHTLY = datetime.time(2, 30)
LAST_NIGHTLY = datetime.time(3, 45)


def nightly(day: datetime.date, clock: datetime.time, zone: ZoneInfo) -> datetime.datetime:
    return datetime.datetime.combine(day, clock, tzinfo=zone)


# The hour as `date -u +%H` prints it, with a leading zero: 08 and 09 are no octal numbers.
@pytest.mark.parametrize("hour", [f"{hour:02d}" for hour in range(24)])
@pytest.mark.parametrize("minute", [0, 59])
def test_a_rehearsal_at_any_hour_runs_at_midday_far_from_the_nightly_timers(tmp_path, hour, minute):
    zone = ZoneInfo(lib(tmp_path, f"noon_zone {hour}"))
    longest = datetime.timedelta(seconds=int(lib(tmp_path, 'echo "${REHEARSAL_LONGEST}"')))
    start = datetime.datetime(2026, 12, 11, int(hour), minute, tzinfo=datetime.UTC).astimezone(zone)
    end = start + longest
    today = start.date()
    one_day = datetime.timedelta(days=1)

    assert start.hour == 12
    # The last nightly run ended more than eight hours before the start, and the next begins more
    # than ten hours after the end of the longest rehearsal.
    assert start - nightly(today, LAST_NIGHTLY, zone) > datetime.timedelta(hours=8)
    assert nightly(today + one_day, FIRST_NIGHTLY, zone) - end > datetime.timedelta(hours=10)


@pytest.mark.parametrize(
    ("hour", "zone"),
    [("00", "Etc/GMT-12"), ("08", "Etc/GMT-4"), ("12", "Etc/GMT"), ("23", "Etc/GMT+11")],
)
def test_etc_gmt_has_posixs_sign_ahead_of_utc_is_minus(tmp_path, hour, zone):
    assert lib(tmp_path, f"noon_zone {hour}") == zone
