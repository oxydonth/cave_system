"""Whether the server follows the releases: ``cave watch`` alerts through ``CAVE_ALERT_URL`` when a
newer one has waited for three days, or nobody could look for one for three days; and an update
that finds a thermostat held at every look goes on after three days.

The server is the fake one of ``conftest.py`` with real Git: ``server.release`` publishes on the
fake GitHub, and only a fetch (``cave update``, ``cave update --check``) brings it to the server.
Each ``watch(hour)`` is a run of the watch that many hours after the first, at 08:00 UTC on 15
January 2027 (``test_watch.START``)."""

from __future__ import annotations

import json
import shutil

import pytest

from .conftest import git
from .test_watch import START, headlines

OLD = "v2026.11.14.1"
NEW = "v2027.01.14.1"
"""A release of the day before the watch's first run."""
LONG_AGO = "v2026.12.20.1"
NEWER = "v2027.01.19.1"
DAY = 24
PROBLEM = "binary_sensor.cave_bad_problem"
WAITS = "a newer release has waited for 3 days"
NONE_WAITS = "no newer release waits any more"
NO_LOOK = "no look for a new release for 3 days"
LOOKED = "new releases are looked for again"


@pytest.fixture
def receiver(ctx, alert_endpoint, clock):
    ctx.env["CAVE_ALERT_URL"] = alert_endpoint.url
    ctx.wall = lambda: START + clock.now
    return alert_endpoint


@pytest.fixture
def at(run_cave, clock):
    """``at(hour, *command)``: run ``cave`` that many hours after the first call."""
    origin = []

    def run(hour, *command):
        if not origin:
            origin.append(clock.now)
        clock.now = max(clock.now, origin[0] + hour * 3600.0)
        return run_cave(*command)

    return run


@pytest.fixture
def days(at):
    """``days(start, end)``: the watch every four hours from hour ``start`` to ``end`` (without a
    break that starts its measures afresh), after a release check at ``start`` and once a day unless
    ``checks`` is off."""

    def run(start, end, checks=True):
        result = None
        for hour in range(start, end + 1, 4):
            if checks and (hour - start) % DAY == 0:
                assert at(hour, "update", "--check").code == 0
            result = at(hour, "watch")
            assert result.code == 0, result.err
        return result

    return run


def told(receiver):
    """The headlines about the releases (the fake server has no backup, which is alerted too)."""
    ours = {WAITS, NONE_WAITS, NO_LOOK, LOOKED}
    return [one for one in headlines(receiver) if one in ours]


def hold(fake_ha, *held):
    fake_ha.states[PROBLEM] = {
        "state": "off",
        "attributes": {"thermostats": {"climate.bad": "ok", **dict.fromkeys(held, "held")}},
    }


# ----------------------------------------------------------------------- a newer release waits
def test_a_release_nobody_installs_is_alerted_after_three_days_once_and_its_end_once(
    server, receiver, days, at
):
    server.release(NEW)

    result = days(0, 3 * DAY)
    assert told(receiver) == [], "alerted before three days"
    assert f"Releases: {NEW} is newer than the installed {OLD}." in result.out
    days(3 * DAY + 4, 5 * DAY)

    assert told(receiver) == [WAITS]
    [alert] = [one for one in receiver.received if WAITS in one.headers["Title"]]
    assert "more than three days" in alert.body
    assert "Stack: running and healthy" in alert.body
    assert NEW not in alert.body, "fixed words only"

    assert at(5 * DAY + 1, "update").code == 0
    result = days(5 * DAY + 4, 9 * DAY)

    assert told(receiver) == [WAITS, NONE_WAITS]
    assert "Releases: no newer one is known here." in result.out


@pytest.mark.parametrize("why", ["refused by a check", "failed and rolled back"])
def test_a_release_the_update_does_not_take_is_alerted(server, receiver, days, at, why):
    server.release(NEW)
    if why == "refused by a check":
        server.stack.fail["validate"] = 1
    else:
        server.stack.unhealthy.add(NEW)
    assert at(0, "update", "--auto").code != 0

    days(4, 4 * DAY)

    assert told(receiver) == [WAITS]


@pytest.mark.parametrize("tag", [NEWER, LONG_AGO], ids=["made that day", "made weeks before"])
def test_a_release_is_measured_from_when_it_is_known_here(server, receiver, days, at, tag):
    """The watch has looked for days when the release comes, as after days without the internet:
    it has its three days before it, whatever date is in its tag."""
    days(0, 4 * DAY)
    server.release(tag)

    days(4 * DAY + 4, 7 * DAY + 4)
    assert told(receiver) == []
    days(7 * DAY + 8, 7 * DAY + 12)

    assert told(receiver) == [WAITS]


def test_a_release_every_day_does_not_hide_that_none_is_installed(server, receiver, days):
    """The newest is never a day old; the one that has waited longest counts, and each has its
    own time."""
    for day in range(4):
        assert told(receiver) == []
        server.release(f"v2027.01.{15 + day}.1")
        days(day * DAY, day * DAY + 20)

    assert told(receiver) == [WAITS]


def test_the_time_of_a_release_that_was_withdrawn_does_not_pass_to_the_next(
    server, receiver, days, at
):
    server.release(NEW)
    days(0, 2 * DAY)
    server.release("v2027.01.16.1")
    git("tag", "-d", NEW, cwd=server.origin)

    days(2 * DAY + 4, 5 * DAY + 4)
    assert told(receiver) == []
    days(5 * DAY + 8, 5 * DAY + 8)

    assert told(receiver) == [WAITS]


@pytest.mark.parametrize("passed_over", [True, False])
def test_a_release_the_owner_passed_over_is_not_waited_for(server, receiver, days, at, passed_over):
    """A restore ended its interrupted update; any other failure is not the owner's decision."""
    server.release(NEW)
    assert at(0, "update", "--check").code == 0
    path = server.data / ".cave" / "ops" / "update.json"
    reason = "interrupted, then superseded by a restore" if passed_over else "it was not healthy"
    record = json.loads(path.read_text()) if path.exists() else {}
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({**record, "failed": {NEW: {"time": "then", "reason": reason}}}))

    result = days(4, 4 * DAY)

    assert told(receiver) == ([] if passed_over else [WAITS])
    said = f"Releases: {NEW} is newer than the installed {OLD}"
    assert said + (", and passed over." if passed_over else ".") in result.out
    server.release(NEWER)  # it is not passed over
    days(4 * DAY + 4, 8 * DAY)
    assert told(receiver) == [WAITS]


def test_a_server_that_was_off_has_three_days_to_follow(server, receiver, days, at):
    server.release(NEW)
    days(0, 2 * DAY)

    days(6 * DAY, 9 * DAY)  # off for four days
    assert told(receiver) == []
    days(9 * DAY + 4, 9 * DAY + 8)

    assert told(receiver) == [WAITS]


def test_with_automatic_updates_off_a_waiting_release_is_the_owner_s_choice(
    server, receiver, days, ctx
):
    ctx.env["CAVE_AUTO_UPDATE"] = "0"
    server.release(NEW)

    result = days(0, 5 * DAY)

    assert told(receiver) == []
    assert f"Releases: {NEW} is newer" in result.out


def test_switched_on_again_automatic_updates_have_three_days_for_what_is_there(
    server, receiver, days, ctx
):
    ctx.env["CAVE_AUTO_UPDATE"] = "0"
    server.release(LONG_AGO)
    days(0, 5 * DAY)

    ctx.env["CAVE_AUTO_UPDATE"] = "1"
    days(5 * DAY + 4, 8 * DAY + 4)
    assert told(receiver) == []
    days(8 * DAY + 8, 8 * DAY + 8)
    assert told(receiver) == [WAITS]

    ctx.env["CAVE_AUTO_UPDATE"] = "0"  # for a day: what was alerted and the days are forgotten
    days(8 * DAY + 12, 9 * DAY)
    ctx.env["CAVE_AUTO_UPDATE"] = "1"
    days(9 * DAY + 4, 12 * DAY + 4)
    assert told(receiver) == [WAITS]
    days(12 * DAY + 8, 12 * DAY + 12)
    assert told(receiver) == [WAITS, WAITS]


def test_a_release_dated_ahead_does_not_count_as_waiting(server, receiver, days):
    server.release("v2127.01.14.1")

    days(0, 5 * DAY)

    assert told(receiver) == []


# --------------------------------------------------------------------- nobody looks for one
def test_a_server_that_cannot_look_for_releases_is_alerted_and_its_end_once(
    server, receiver, days, at, tmp_path
):
    days(0, DAY)
    away = tmp_path / "away.git"
    shutil.move(server.origin, away)
    for hour in range(DAY + 4, 4 * DAY + 1, 4):
        assert at(hour, "update", "--check").code == 1  # no answer
        assert at(hour, "watch").code == 0
    assert told(receiver) == [], "alerted before three days"
    for hour in range(4 * DAY + 4, 5 * DAY, 4):
        assert at(hour, "update", "--check").code == 1
        assert at(hour, "watch").code == 0
    assert told(receiver) == [NO_LOOK]

    shutil.move(away, server.origin)
    days(5 * DAY, 9 * DAY)

    assert told(receiver) == [NO_LOOK, LOOKED]


def test_timers_that_never_ran_are_alerted_also_with_automatic_updates_off(
    server, receiver, days, ctx
):
    ctx.env["CAVE_AUTO_UPDATE"] = "0"

    days(0, 3 * DAY, checks=False)
    assert told(receiver) == []
    days(3 * DAY + 4, 4 * DAY, checks=False)

    assert told(receiver) == [NO_LOOK]


def test_a_look_dated_ahead_of_the_clock_is_none(server, receiver, days, at):
    assert at(0, "update", "--check").code == 0
    path = server.data / ".cave" / "update" / "status" / "release.json"
    document = json.loads(path.read_text())
    path.write_text(json.dumps({**document, "checked": "2036-01-01T00:00:00+00:00"}))

    days(4, 3 * DAY + 8, checks=False)

    assert told(receiver) == [NO_LOOK]


def test_a_memory_that_cannot_be_written_any_more_decides_and_the_alerts_repeat(
    server, receiver, days, at, monkeypatch
):
    server.release(NEW)
    days(0, 0)  # the memory holds since when it waits

    def full(*args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("cave_ops.alert.save_memory", full)
    assert at(DAY, "watch").code == 1
    assert told(receiver) == []
    assert at(4 * DAY, "watch").code == 1
    assert at(4 * DAY, "watch").code == 1

    assert told(receiver) == [NO_LOOK, WAITS, NO_LOOK, WAITS]
    assert at(4 * DAY + 1, "update").code == 0
    assert at(4 * DAY + 1, "watch").code == 1
    assert told(receiver) == [NO_LOOK, WAITS, NO_LOOK, WAITS], "an all-clear without a memory"


def test_without_a_memory_nobody_knows_since_when_a_release_waits(
    server, receiver, at, monkeypatch
):
    server.release(LONG_AGO)
    assert at(0, "update", "--check").code == 0

    def full(*args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("cave_ops.alert.save_memory", full)
    for hour in (0, 2 * DAY, 4 * DAY):
        assert at(hour, "watch").code == 1

    assert told(receiver) == [NO_LOOK]


@pytest.mark.parametrize("written", [[1], {NEW: "x"}, {NEW: START + 9e9}, {NEW: None}])
def test_a_remembered_time_that_says_nothing_counts_from_now(server, receiver, days, at, written):
    server.release(NEW)
    days(0, 0)
    path = server.data / ".cave" / "watch.json"
    memory = json.loads(path.read_text())
    assert memory["releases_waiting"] == {NEW: pytest.approx(START, abs=60)}
    path.write_text(json.dumps({**memory, "releases_waiting": written}))

    days(4, 3 * DAY + 4)
    assert told(receiver) == []
    days(3 * DAY + 8, 3 * DAY + 8)

    assert told(receiver) == [WAITS]


def test_a_checkout_git_cannot_read_ends_nothing_else_of_the_watch(server, receiver, at):
    server.runner.git_before["tag"] = lambda argv: (_ for _ in ()).throw(OSError("no git"))

    result = at(0, "watch")

    assert result.code == 0
    assert "Whether a newer release waits could not be found out" in result.err
    assert "The stack is healthy." in result.out


# ------------------------------------------------------------------ a thermostat that is held
def nightly(at, first, last):
    """The nightly update of the days ``first`` to ``last``; the exit statuses and last result."""
    results = [at(day * DAY, "update", "--auto") for day in range(first, last + 1)]
    return [result.code for result in results], results[-1]


def test_a_thermostat_held_at_every_look_postpones_for_three_days_only(
    server, receiver, fake_ha, at, notifications
):
    server.release(NEW)
    hold(fake_ha, "climate.bad_heizung")

    codes, result = nightly(at, 0, 3)
    assert codes == [1, 1, 1, 1]
    assert "holds climate.bad_heizung" in result.err
    assert server.stack.running == OLD
    codes, result = nightly(at, 4, 4)

    assert codes == [0]
    assert server.stack.running == NEW
    assert "found a thermostat held, now climate.bad_heizung" in notifications()[-1]
    assert server.record()["postponed"] is None


def test_a_look_that_finds_none_held_starts_the_three_days_afresh(server, receiver, fake_ha, at):
    """Held on two nights, then another refusal at the switch's place on a night without a hold."""
    server.release(NEW)
    hold(fake_ha, "climate.bad_heizung")
    assert nightly(at, 0, 2)[0] == [1, 1, 1]
    server.release(NEWER)
    hold(fake_ha)
    server.stack.unhealthy.add(NEWER)
    assert nightly(at, 3, 3)[0] == [2]  # it went on, and was rolled back
    hold(fake_ha, "climate.bad_heizung")

    assert nightly(at, 4, 7)[0] == [1, 1, 1, 1]
    assert nightly(at, 8, 8)[0] == [0]


def test_nights_without_a_look_do_not_count_as_held(server, receiver, fake_ha, at):
    server.release(NEW)
    hold(fake_ha, "climate.bad_heizung")
    assert at(0, "update", "--auto").code == 1

    assert at(5 * DAY, "update", "--auto").code == 1, "one check on day 5 is waited for"
    assert server.stack.running == OLD


@pytest.mark.parametrize(
    "written",
    [
        {"since": "x", "last": 1.0},
        {"since": START + 9e9, "last": START + 9e9},
        {"since": START - 9e9},
        [1],
    ],
)
def test_a_record_that_says_nothing_postpones_from_now(server, receiver, fake_ha, at, written):
    server.release(NEW)
    hold(fake_ha, "climate.bad_heizung")
    assert at(0, "update", "--auto").code == 1
    path = server.data / ".cave" / "ops" / "update.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "postponed": written}))

    assert at(1, "update", "--auto").code == 1

    assert server.record()["postponed"]["since"] == pytest.approx(START + 3600, abs=600)
