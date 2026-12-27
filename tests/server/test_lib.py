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
import yaml

from tests.server import verdict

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


def run_parts(tmp_path: Path, wanted: str, *parts: str) -> tuple[list[int], str, int, str]:
    """Run parts that each pass one check (one named with a "!" fails a step), with the input
    ``parts`` set to ``wanted``, then the summary. Return each part's exit status, the summary, its
    exit status and what it wrote to its step's output."""
    known = tmp_path / "known-findings.tsv"
    known.write_text("")
    env = {
        **os.environ,
        "REHEARSAL_DIR": str(tmp_path / "run"),
        "REHEARSAL_PARTS": wanted,
        "REHEARSAL_MACHINE": "the watch",
        "KNOWN_FINDINGS": str(known),
    }
    statuses = [
        subprocess.run(
            [
                "bash",
                "-c",
                f". '{LIB}'\npart {name.strip('!')}\n"
                + ("step 'it breaks' false" if "!" in name else "check 'it works' true"),
            ],
            env=env,
            check=False,
        ).returncode
        for name in parts
    ]
    summary, output = tmp_path / "summary.md", tmp_path / "output"
    done = subprocess.run(
        ["bash", str(SUMMARY)],
        env={**env, "GITHUB_STEP_SUMMARY": str(summary), "GITHUB_OUTPUT": str(output)},
        check=False,
    )
    return statuses, summary.read_text(), done.returncode, output.read_text()


def test_the_summary_names_the_machine_and_hands_on_each_parts_outcome(tmp_path):
    statuses, summary, status, output = run_parts(tmp_path, "all", "install", "watch")

    assert statuses == [0, 0]
    assert status == 0
    assert re.search(r"^## Server rehearsal, the watch: passed in 0m\d\ds$", summary, re.M)
    assert "| watch | PASS | 1 |" in summary
    assert output == "parts=install=PASS watch=PASS\n"


def test_a_part_the_input_leaves_out_runs_nothing_and_is_handed_on_as_left_out(tmp_path):
    statuses, summary, status, output = run_parts(tmp_path, "install", "install", "backup")

    assert (statuses, status) == ([0, 0], 0)
    assert "| backup | left out | 0 |" in summary
    assert output == "parts=install=PASS backup=LEFT-OUT\n"


def test_a_failed_step_and_the_parts_after_it_are_handed_on(tmp_path):
    statuses, _, status, output = run_parts(tmp_path, "all", "machine!", "provision")

    assert (statuses, status) == ([1, 0], 1)
    assert output == "parts=machine=FAIL provision=NOT-RUN\n"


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


def test_the_longest_rehearsal_is_the_timeout_of_every_machines_job(tmp_path):
    longest = int(lib(tmp_path, 'echo "${REHEARSAL_LONGEST}"'))
    jobs = yaml.safe_load(WORKFLOW.read_text())["jobs"]

    assert {name: jobs[name]["timeout-minutes"] * 60 for name in verdict.MACHINES} == dict.fromkeys(
        verdict.MACHINES, longest
    )


SYSTEMD = Path(__file__).resolve().parents[2] / "scripts" / "systemd"
NIGHTLY_TIMERS = ("cave-backup.timer", "cave-update.timer")
# systemd's time spans as the timers write them (systemd.time(7)); a bare number is seconds.
SPAN_SECONDS = {"": 1, "s": 1, "sec": 1, "m": 60, "min": 60, "h": 3600, "hr": 3600}


def only_setting(unit: Path, name: str) -> str | None:
    """The value of a setting the unit has at most once."""
    found = re.findall(rf"^{name}=(.*)$", unit.read_text(), re.M)
    if len(found) > 1:
        pytest.fail(f"{unit.name} has {name} {len(found)} times; read them here anew")
    return found[0].strip() if found else None


def timer_window(unit: Path) -> tuple[datetime.timedelta, datetime.timedelta]:
    """When a nightly timer's run starts, as the time after local midnight: from its OnCalendar
    (one time a day, ``*-*-* HH:MM``) to that time plus its RandomizedDelaySec."""
    calendar = only_setting(unit, "OnCalendar") or ""
    daily = re.fullmatch(r"\*-\*-\* (\d\d):(\d\d)", calendar)
    if daily is None:
        pytest.fail(f"{unit.name}: OnCalendar={calendar} is not one time a day, *-*-* HH:MM")
    begin = datetime.timedelta(hours=int(daily[1]), minutes=int(daily[2]))
    delay = only_setting(unit, "RandomizedDelaySec") or "0"
    span = re.fullmatch(r"(\d+) ?([a-z]*)", delay)
    if span is None or span[2] not in SPAN_SECONDS:
        pytest.fail(f"{unit.name}: RandomizedDelaySec={delay} is no span this test reads")
    return begin, begin + datetime.timedelta(seconds=int(span[1]) * SPAN_SECONDS[span[2]])


@pytest.mark.parametrize(
    ("settings", "window"),
    [
        ("OnCalendar=*-*-* 02:30\nRandomizedDelaySec=10min\n", ((2, 30), (2, 40))),
        ("OnCalendar=*-*-* 03:30\nRandomizedDelaySec=1h\nPersistent=false\n", ((3, 30), (4, 30))),
        ("OnCalendar=*-*-* 23:50\nRandomizedDelaySec=900\n", ((23, 50), (24, 5))),
        ("OnCalendar=*-*-* 04:00\n", ((4, 0), (4, 0))),
    ],
)
def test_a_timers_window_is_its_time_plus_its_random_delay(tmp_path, settings, window):
    unit = tmp_path / "nightly.timer"
    unit.write_text(f"[Timer]\n{settings}")

    assert timer_window(unit) == tuple(
        datetime.timedelta(hours=hours, minutes=minutes) for hours, minutes in window
    )


@pytest.mark.parametrize(
    "settings",
    [
        "OnCalendar=daily\n",
        "OnCalendar=*-*-* 02:30\nOnCalendar=*-*-* 14:30\n",
        "OnCalendar=*-*-* 02:30\nRandomizedDelaySec=2weeks\n",
        "RandomizedDelaySec=10min\n",
    ],
)
def test_a_timer_this_test_cannot_read_fails_it_and_says_why(tmp_path, settings):
    unit = tmp_path / "nightly.timer"
    unit.write_text(f"[Timer]\n{settings}")

    with pytest.raises(pytest.fail.Exception, match=r"^nightly\.timer"):
        timer_window(unit)


# The hour as `date -u +%H` prints it, with a leading zero: 08 and 09 are no octal numbers.
@pytest.mark.parametrize("hour", [f"{hour:02d}" for hour in range(24)])
@pytest.mark.parametrize("minute", [0, 59])
def test_a_rehearsal_at_any_hour_runs_at_midday_far_from_the_nightly_timers(tmp_path, hour, minute):
    zone = ZoneInfo(lib(tmp_path, f"noon_zone {hour}"))
    longest = datetime.timedelta(seconds=int(lib(tmp_path, 'echo "${REHEARSAL_LONGEST}"')))
    start = datetime.datetime(2026, 12, 11, int(hour), minute, tzinfo=datetime.UTC).astimezone(zone)
    end = start + longest
    one_day = datetime.timedelta(days=1)

    assert start.hour == 12
    # Every nightly run on the days around it, anywhere in its timer's window (from
    # scripts/systemd), ended more than eight hours before the start or begins more than ten hours
    # after the end of the longest rehearsal.
    for timer in NIGHTLY_TIMERS:
        begin, last = timer_window(SYSTEMD / timer)
        for day in (start.date() - one_day, start.date(), start.date() + one_day):
            midnight = datetime.datetime.combine(day, datetime.time(), tzinfo=zone)
            before = start - (midnight + last) > datetime.timedelta(hours=8)
            after = (midnight + begin) - end > datetime.timedelta(hours=10)
            assert before or after, f"{timer} on {day}: {midnight + begin} to {midnight + last}"


@pytest.mark.parametrize(
    ("hour", "zone"),
    [("00", "Etc/GMT-12"), ("08", "Etc/GMT-4"), ("12", "Etc/GMT"), ("23", "Etc/GMT+11")],
)
def test_etc_gmt_has_posixs_sign_ahead_of_utc_is_minus(tmp_path, hour, zone):
    assert lib(tmp_path, f"noon_zone {hour}") == zone


GNU_DATE = (
    subprocess.run(["date", "-d", "@0", "+%s"], capture_output=True, text=True, check=False).stdout
    == "0\n"
)


def guard(tmp_path: Path, next_runs: dict[str, datetime.timedelta | None]) -> tuple[int, str]:
    """Run the part provision's guard nightly_runs_out_of_the_way here: `vm` runs its command in
    bash, and a stand-in for systemctl answers each timer's next run, that far from now (nothing
    for None), as systemd prints it with TZ=UTC."""
    runs = tmp_path / "next-runs"
    runs.mkdir()
    now = datetime.datetime.now(datetime.UTC)
    for timer, away in next_runs.items():
        shown = "" if away is None else (now + away).strftime("%a %Y-%m-%d %H:%M:%S UTC")
        (runs / timer).write_text(shown)
    stand_ins = tmp_path / "bin"
    stand_ins.mkdir()
    systemctl = stand_ins / "systemctl"
    systemctl.write_text(
        "#!/usr/bin/env bash\n"
        '[ "$1 $2 $3 $4" = "show -p NextElapseUSecRealtime --value" ] || exit 2\n'
        'cat "${NEXT_RUNS}/$5"\n'
    )
    systemctl.chmod(0o755)
    done = subprocess.run(
        ["bash", "-c", f". '{LIB}'\nvm() {{ bash -c \"$1\"; }}\nnightly_runs_out_of_the_way"],
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "PATH": f"{stand_ins}{os.pathsep}{os.environ['PATH']}",
            "NEXT_RUNS": str(runs),
            "REHEARSAL_DIR": str(tmp_path / "run"),
        },
        check=False,
    )
    return done.returncode, done.stdout


needs_gnu_date = pytest.mark.skipif(
    not GNU_DATE, reason="the guard runs in the machine, with GNU date (date -d); this one has not"
)
HOURS_14 = datetime.timedelta(hours=14)


@needs_gnu_date
def test_the_guard_lets_the_rehearsal_go_on_when_both_nightly_runs_are_far_away(tmp_path):
    status, output = guard(
        tmp_path,
        {"cave-backup.timer": HOURS_14, "cave-update.timer": datetime.timedelta(minutes=91)},
    )

    assert status == 0, output
    assert re.search(r"^cave-backup\.timer: next run .+, 8[34]\d minutes from now$", output, re.M)
    assert re.search(r"^cave-update\.timer: next run .+, (90|91) minutes from now$", output, re.M)


@needs_gnu_date
@pytest.mark.parametrize("timer", NIGHTLY_TIMERS)
def test_the_guard_stops_the_rehearsal_when_a_nightly_run_would_fall_into_it(tmp_path, timer):
    soon = datetime.timedelta(minutes=89)
    status, output = guard(
        tmp_path, {name: soon if name == timer else HOURS_14 for name in NIGHTLY_TIMERS}
    )

    assert status == 1
    assert re.search(rf"^{re.escape(timer)}: next run .+, (88|89) minutes from now$", output, re.M)
    assert output.endswith("that is within the longest rehearsal, 90 minutes\n")


@needs_gnu_date
def test_the_guard_stops_the_rehearsal_when_a_nightly_timer_has_no_next_run(tmp_path):
    status, output = guard(tmp_path, {"cave-backup.timer": None, "cave-update.timer": HOURS_14})

    assert status == 1
    assert output == "cave-backup.timer has no next run\n"


# Stand-ins for the machine: `vm` runs the command here, with a journal of "invocation line" lines
# and a unit whose n-th start is invocation n and writes the file run-n.
MACHINE = r"""
vm() { bash -c "$STUBS
$1"; }
export STUBS='
sudo() { "$@"; }
systemctl() {
  n=$(cat n 2>/dev/null || echo 0)
  if [ "$1" = show ]; then echo "$n"; return; fi
  n=$((n + 1)); echo $n > n
  while read -r line; do echo "$n $line"; done < run-$n >> journal
}
journalctl() {
  case "$1" in _SYSTEMD_INVOCATION_ID=*) ;; *) echo "no invocation asked for" >&2; return 2 ;; esac
  while read -r run line; do if [ "$run" = "${1#*=}" ]; then echo "$line"; fi; done < journal
}'
sleep() { command sleep 1.1; }
"""

SKIPPED = "release check (pid 7, since now) is at work: nothing to say until it has finished."


def watch(tmp_path: Path, deadline: int, *runs: str) -> subprocess.CompletedProcess[str]:
    (tmp_path / "journal").write_text("0 The stack is healthy.\n")
    for number, text in enumerate(runs, 1):
        (tmp_path / f"run-{number}").write_text(text + "\n")
    return subprocess.run(
        ["bash", "-c", f". '{LIB}'\n{MACHINE}\nWATCH_DEADLINE={deadline} run_the_watch"],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        check=False,
    )


def test_the_watch_s_line_is_found_however_many_lines_follow_it(tmp_path):
    done = watch(tmp_path, 30, "The stack is healthy." + "\nmore" * 20)

    assert done.returncode == 0
    assert done.stdout.splitlines()[0] == "The stack is healthy."


def test_a_line_of_an_earlier_run_of_the_watch_is_not_taken_for_this_one(tmp_path):
    done = watch(tmp_path, 30, "The stack is not healthy.")

    assert "The stack is healthy." not in done.stdout


def test_a_skipped_run_of_the_watch_is_started_again(tmp_path):
    done = watch(tmp_path, 30, SKIPPED, "The stack is healthy.")

    assert done.returncode == 0
    assert "The stack is healthy." in done.stdout
    assert (tmp_path / "n").read_text() == "2\n"


def test_a_watch_that_is_skipped_until_the_deadline_fails(tmp_path):
    done = watch(tmp_path, 1, SKIPPED, SKIPPED, SKIPPED)

    assert done.returncode == 1
    assert "every run was skipped" in done.stdout


# The part unplugged: what Home Assistant writes when it stops waiting.
@pytest.mark.parametrize(
    ("line", "status"),
    [
        ("INFO (MainThread) [homeassistant.setup] Setup of domain met took 0.00 seconds", 0),
        ("WARNING [homeassistant.bootstrap] Setup timed out for stage 2 waiting on {}", 1),
        ("ERROR [homeassistant.setup] Setup of 'met' is taking longer than 300 seconds.", 1),
        (
            "ERROR [homeassistant.components.weather] Setup of platform met is taking longer "
            "than 60 seconds.",
            1,
        ),
    ],
)
def test_a_start_that_ran_into_a_time_out_is_found_in_the_log(tmp_path, line, status):
    log = tmp_path / "home-assistant.log"
    log.write_text(f"{line}\nINFO Home Assistant initialized in 9s\n")
    done = subprocess.run(
        ["bash", "-c", f". '{LIB}'\nvm() {{ cat '{log}'; }}\nno_setup_timed_out"],
        env={**os.environ, "REHEARSAL_DIR": str(tmp_path)},
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == status, done.stdout
