"""What ``cave watch``, ``cave status`` and ``cave restore`` say about ``cave offsite``."""

from __future__ import annotations

import json

import pytest

from cave_ops import offsite

START = 1_800_000_000.0
HOUR = 3600.0
DAY = 86400.0
NOT_RUN = "the backup outside the home does not run"
RUNS = "the backup outside the home runs again"
NOT_TESTED = "no test of the backup outside the home for 40 days"
TESTED = "the backup outside the home was tested again"


@pytest.fixture
def receiver(ctx, alert_endpoint, clock):
    ctx.env["CAVE_ALERT_URL"] = alert_endpoint.url
    ctx.env[offsite.TO] = "remote:box"
    ctx.wall = lambda: START + clock.now
    return alert_endpoint


@pytest.fixture
def watch(run_cave, clock):
    """``watch(seconds)``: the runs of the watch up to that long after the first one, five hours
    apart (a longer break starts its measure afresh). ``each`` is called before each run."""
    origin = []

    def run(after, each=None):
        if not origin:
            origin.append(clock.now)
            clock.now -= 1
        target = max(clock.now, origin[0] + after)
        while True:
            clock.now = min(target, max(origin[0], clock.now + 5 * HOUR))
            if each:
                each()
            result = run_cave("watch")
            assert result.code == 0, result.err
            if clock.now >= target:
                return result

    return run


def headlines(receiver):
    """Those of the offsite copy: an old watch also tells of backups."""
    found = [title.split(": ", 1)[1] for title in receiver.titles()]
    return [headline for headline in found if headline in (NOT_RUN, RUNS, NOT_TESTED, TESTED)]


def summary(ctx, **values):
    path = offsite.summary_path(ctx.paths)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(values))


def now(clock):
    return START + clock.now


def test_three_nights_without_a_run_are_told_once_and_cleared_once(
    server, receiver, watch, ctx, clock
):
    summary(ctx, last_run=now(clock), passed_at=now(clock))
    watch(0)
    watch(73 * HOUR)
    assert headlines(receiver) == []

    watch(75 * HOUR)
    watch(76 * HOUR)
    assert headlines(receiver) == [NOT_RUN]

    summary(ctx, last_run=now(clock), passed_at=now(clock))
    watch(77 * HOUR)
    watch(78 * HOUR)
    assert headlines(receiver) == [NOT_RUN, RUNS]


def test_forty_days_without_a_passed_test_are_told_and_cleared(server, receiver, watch, ctx, clock):
    passed = now(clock)

    def every_night():
        summary(ctx, last_run=now(clock), passed_at=passed)

    def ran(after):
        watch(after, every_night)

    ran(0)
    ran(39 * DAY)
    assert headlines(receiver) == []
    ran(41 * DAY)
    ran(42 * DAY)
    assert headlines(receiver) == [NOT_TESTED]

    summary(ctx, last_run=now(clock), passed_at=now(clock))
    watch(43 * DAY)
    assert headlines(receiver) == [NOT_TESTED, TESTED]


def test_a_command_that_never_ran_is_overdue_from_when_the_watch_first_looked(
    server, receiver, watch
):
    watch(0)
    watch(75 * HOUR)

    assert headlines(receiver) == [NOT_RUN]


def test_a_time_ahead_of_the_clock_is_not_believed(server, receiver, watch, ctx, clock):
    ahead = now(clock) + 3650 * DAY
    summary(ctx, last_run=ahead, passed_at=ahead)
    watch(0)
    watch(41 * DAY)

    assert headlines(receiver) == [NOT_RUN, NOT_TESTED]


def test_switched_off_it_looks_at_nothing_and_forgets(server, receiver, watch, ctx):
    watch(0)
    watch(75 * HOUR)
    del ctx.env[offsite.TO]
    watch(76 * HOUR)
    watch(200 * DAY)
    assert headlines(receiver) == [NOT_RUN]

    ctx.env[offsite.TO] = "remote:box"
    watch(200 * DAY + 70 * HOUR)
    assert headlines(receiver) == [NOT_RUN]
    watch(200 * DAY + 82 * HOUR)
    assert headlines(receiver) == [NOT_RUN, NOT_RUN]


@pytest.mark.parametrize("value", ["Infinity", "1e20", "1" + "0" * 400])
def test_a_summary_with_numbers_that_are_no_times_does_not_stop_the_watch(
    server, receiver, watch, ctx, value
):
    offsite.summary_path(ctx.paths).parent.mkdir(parents=True, exist_ok=True)
    offsite.summary_path(ctx.paths).write_text(f'{{"last_run": {value}, "passed_at": {value}}}')

    result = watch(0)

    assert "could not be looked at" not in result.err


def test_whatever_goes_wrong_in_looking_does_not_stop_the_watch(
    server, receiver, watch, monkeypatch
):
    def broken(paths):
        raise OverflowError("out of range")

    monkeypatch.setattr(offsite, "read_summary", broken)

    result = watch(0)

    assert "The backup outside the home could not be looked at" in result.err


def test_status_has_the_line_only_when_a_target_is_set(server, run_cave, ctx):
    assert "Offsite:" not in run_cave("status").out

    ctx.env[offsite.TO] = "remote:box"
    assert "configured, never run" in run_cave("status").out

    summary(
        ctx,
        files=1,
        uploaded="20260101T041500Z.age",
        uploaded_size=2**20,
        last_run=START,
        tested="failed",
        tested_at=START,
        reason=offsite.CHANGED,
    )
    result = run_cave("status")

    line = next(line for line in result.out.splitlines() if line.startswith("Offsite:"))
    assert "20260101T041500Z.age (1.0 MiB" in line
    assert "FAILED" in line
    assert offsite.CHANGED in line
    assert result.code == 0
