"""What runs after every way an update can end without the new release (docs/operations.md, "What
runs after an update that did not go through"): never less than before it.

``ENDINGS`` has a row for each row of that table. A row makes one thing fail, over an installed
release that is healthy and over one that is not; the test compares the services that run after
the run with those that ran before. The fake stack is ``conftest.py``'s: an ``up`` that fails
because of one service starts none of them, and a broker that is not healthy keeps Home Assistant
from being started with it."""

from __future__ import annotations

import errno
from collections.abc import Callable
from typing import Any

import pytest

from cave_ops.commands import _update_state as state

from .conftest import SERVICES
from .test_update_button import put_request

OLD = "v2026.11.14.1"
NEW = "v2026.11.15.1"
NEWER = "v2026.11.16.1"
RADIO = "wmbusmeters"
ZIGBEE = "zigbee2mqtt"
STICK = "/dev/bus/usb/001/005"
COORDINATOR = "/dev/serial/by-id/coordinator"


def running(server):
    return sorted(name for name, box in server.stack.containers.items() if box.up)


def add(server, *services):
    """More services in the active profiles, started with the installed release."""
    server.stack.services = (*SERVICES, *services)
    server.stack.mounts.update(dict.fromkeys(services, ("RELEASE",)))
    server.stack.stateless.update(services)
    server.stack.start(OLD)


def device(server, service, path, *, there=True):
    server.stack.devices[service] = path
    where = server.stack.host / path.lstrip("/")
    where.parent.mkdir(parents=True, exist_ok=True)
    if there:
        where.touch()
    return where


def stop_one(server, service):
    server.stack.containers[service].up = False


def cut_off(server, run_cave, killed, moment):
    def die(release):
        raise killed

    server.stack.before[moment] = die
    with pytest.raises(killed):
        run_cave("update", "--auto")
    server.stack.before.clear()
    return run_cave("update", "--recover")


# ------------------------------------------------------------------------ the table, row by row
def refused(server, run_cave, *_):
    server.stack.fail["check_config"] = 1
    return run_cave("update", "--auto")


def not_stopped(server, run_cave, *_):
    server.stack.fail["down"] = 1
    return run_cave("update", "--auto")


def no_snapshot(server, run_cave, _killed, monkeypatch):
    def full(*args, **kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(state, "take_snapshot", full)
    return run_cave("update", "--auto")


def no_checkout(server, run_cave, *_):
    server.runner.git_fail["checkout"] = [(1, "error in the fake")]
    return run_cave("update", "--auto")


def new_does_not_start(server, run_cave, *_):
    server.stack.fail_up.add(NEW)
    return run_cave("update", "--auto")


def new_is_not_healthy(server, run_cave, *_):
    server.stack.unhealthy.add(NEW)
    return run_cave("update", "--auto")


def killed_before(server, run_cave, killed, _monkeypatch):
    return cut_off(server, run_cave, killed, "down")


def killed_after(server, run_cave, killed, _monkeypatch):
    return cut_off(server, run_cave, killed, "up")


def one_service_stays_down(server, run_cave, *_):
    """The coordinator goes while the stack is stopped: what does not need it runs again."""
    where = device(server, ZIGBEE, COORDINATOR)
    server.stack.unhealthy.add(NEW)
    server.stack.after["down"] = lambda release: where.unlink(missing_ok=True)
    return run_cave("update", "--auto")


def the_broker_is_sick(server, run_cave, *_):
    server.stack.after["down"] = lambda release: server.stack.sick_broker.update({OLD, NEW})
    return run_cave("update", "--auto")


def nothing_starts(server, run_cave, *_):
    server.stack.fail_up.update({OLD, NEW})
    return run_cave("update", "--auto")


ALL = [*sorted(SERVICES), ZIGBEE]
ENDINGS: dict[str, tuple[Callable[..., Any], int, int, list[str], bool]] = {
    # What fails: (how, exit status over a healthy release, and over one that is not, what runs,
    # whether the update stays in flight)
    "a check before the switch": (refused, 1, 1, ALL, False),
    "the stack does not stop": (not_stopped, 1, 1, ALL, False),
    "the snapshot": (no_snapshot, 1, 1, ALL, False),
    "the checkout": (no_checkout, 2, 2, ALL, False),
    "the new release does not start": (new_does_not_start, 2, 2, ALL, False),
    "the new release is not healthy": (new_is_not_healthy, 2, 2, ALL, False),
    "cut off before the snapshot": (killed_before, 1, 1, ALL, False),
    "cut off after it": (killed_after, 2, 2, ALL, False),
    "one service does not start again": (one_service_stays_down, 3, 3, ALL[:-1], True),
    "the broker is not healthy": (the_broker_is_sick, 3, 2, ALL, False),
    "Docker starts nothing": (nothing_starts, 3, 3, [], True),
}


@pytest.mark.parametrize("before", ["healthy", "not healthy"])
@pytest.mark.parametrize("ending", ENDINGS)
def test_what_runs_after_an_update_that_did_not_go_through(
    server, run_cave, killed, monkeypatch, ending, before
):
    how, over_healthy, over_unhealthy, runs, in_flight = ENDINGS[ending]
    add(server, ZIGBEE)
    server.release(NEW)
    if before == "not healthy":
        server.stack.ha.entries["cave_heating"] = ["setup_error"]
        server.stack.entry_states[OLD] = ["setup_error"]

    result = how(server, run_cave, killed, monkeypatch)

    assert result.code == (over_healthy if before == "healthy" else over_unhealthy), result.err
    assert running(server) == runs
    assert server.checked_out() == OLD
    assert server.schema() == OLD
    assert (server.record()["switch"] is not None) is in_flight


def test_a_service_that_was_down_before_may_stay_down(server, run_cave):
    """The Zigbee part is dead and the rooms of the FRITZ!Box are fine."""
    add(server, ZIGBEE)
    server.stack.failing[ZIGBEE] = {OLD, NEW}
    stop_one(server, ZIGBEE)
    server.release(NEW)

    result = run_cave("update", "--auto")

    assert result.code == 2, result.err
    assert running(server) == sorted(SERVICES)
    assert server.record()["switch"] is None
    assert "runs again as it did" in result.err


def test_what_does_not_start_again_is_tried_again_until_it_does(server, run_cave):
    where = device(server, ZIGBEE, COORDINATOR)
    add(server, ZIGBEE)
    server.release(NEW)
    server.stack.unhealthy.add(NEW)
    server.stack.after["down"] = lambda release: where.unlink(missing_ok=True)
    assert run_cave("update", "--auto").code == 3
    server.stack.after.clear()

    # Another night: no other release, the same way back, the same end.
    assert run_cave("update", "--auto").code == 3
    assert running(server) == sorted(SERVICES)

    where.touch()
    assert run_cave("update", "--recover").code == 2
    assert running(server) == ALL
    assert server.record()["switch"] is None


def test_a_step_back_that_fails_leaves_down_only_what_cannot_start(server, run_cave):
    where = device(server, ZIGBEE, COORDINATOR)
    add(server, ZIGBEE)
    server.release(NEW)
    assert run_cave("update", "--auto").code == 0
    server.stack.unhealthy.add(OLD)
    server.stack.after["down"] = lambda release: where.unlink(missing_ok=True)

    assert run_cave("update", "--back", "--state", "keep").code == 3

    assert running(server) == sorted(SERVICES)
    assert server.checked_out() == NEW
    assert server.record()["switch"]["ran"] == ALL


@pytest.mark.parametrize("before", ["healthy", "not healthy"])
def test_a_service_taken_out_of_the_stack_is_not_waited_for(server, run_cave, before):
    add(server, ZIGBEE)
    if before == "not healthy":
        server.stack.unhealthy.add(OLD)
    server.release(NEW)
    assert one_service_stays_down(server, run_cave).code == 3
    server.stack.after.clear()
    server.stack.services = SERVICES

    assert run_cave("update", "--recover").code == 2

    assert server.record()["switch"] is None


def test_what_an_earlier_update_could_not_start_is_not_forgotten_by_the_next(server, run_cave):
    add(server, ZIGBEE)
    server.release(NEW)
    server.stack.unhealthy.update({OLD, NEW, NEWER})
    server.stack.after["down"] = lambda release: server.stack.failing.update({ZIGBEE: {OLD, NEWER}})
    assert run_cave("update", "--auto").code == 3
    server.release(NEWER)

    assert run_cave("update", "--auto").code == 3

    switch = server.record()["switch"]
    assert switch["to_release"] == NEWER, "the newer release was tried"
    assert switch["ran"] == ALL
    assert running(server) == sorted(SERVICES)


def test_a_state_that_is_not_back_yet_is_not_left_for_a_newer_release(
    server, run_cave, monkeypatch
):
    server.release(NEW)
    server.stack.unhealthy.add(NEW)

    def full(*args, **kwargs):
        raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(state, "restore_snapshot", full)
    assert run_cave("update", "--auto").code == 3
    server.release(NEWER)

    assert run_cave("update", "--auto").code == 3

    assert server.record()["switch"]["to_release"] == NEW
    assert ("up", NEWER) not in server.stack.ops


def test_the_recovery_at_boot_installs_nothing_newer(server, run_cave):
    server.release(NEW)
    server.stack.unhealthy.update({OLD, NEW})
    server.stack.fail_up.add(OLD)
    assert run_cave("update").code == 3
    server.release(NEWER)

    assert run_cave("update", "--recover").code == 3

    assert server.record()["switch"]["to_release"] == NEW


def test_after_a_way_back_that_cannot_start_a_step_back_is_possible(server, run_cave):
    """Neither the installed release nor the newer one starts: the one before does."""
    server.release(NEW)
    assert run_cave("update").code == 0
    server.release(NEWER)
    server.stack.unhealthy.add(NEW)
    server.stack.fail_up.update({NEW, NEWER})
    assert run_cave("update", "--auto").code == 3

    asked = run_cave("update", "--back")
    assert asked.code == 0
    assert f"the update came from {OLD}" in asked.out
    assert server.record()["switch"] is not None

    assert run_cave("update", "--back", "--state", "keep").code == 0
    assert server.stack.running == OLD
    assert server.record()["switch"] is None


@pytest.mark.parametrize("off", [True, False])
def test_with_automatic_updates_off_the_night_only_repeats_the_way_back(server, run_cave, ctx, off):
    server.release(NEW)
    server.stack.unhealthy.update({OLD, NEW})
    server.stack.fail_up.add(OLD)
    assert run_cave("update").code == 3
    server.release(NEWER)
    if off:
        ctx.env["CAVE_AUTO_UPDATE"] = "0"

    assert run_cave("update", "--auto").code == (3 if off else 0)


def test_a_release_check_that_fails_leaves_the_way_back_in_flight(server, run_cave):
    server.release(NEW)
    server.stack.unhealthy.update({OLD, NEW})
    server.stack.fail_up.add(OLD)
    assert run_cave("update", "--auto").code == 3
    server.runner.git_fail["fetch"] = [(1, "no network in the fake")]

    assert run_cave("update", "--auto").code == 3

    record = server.record()
    assert record["switch"]["to_release"] == NEW
    assert record["last_result"]["outcome"] == "broken"


# --------------------------------------------------------- a part the heating does not need
@pytest.mark.parametrize("before", ["runs", "is down"])
def test_a_receiver_that_is_gone_holds_no_update(server, run_cave, notifications, before):
    device(server, RADIO, STICK)
    add(server, RADIO)
    (server.stack.host / STICK.lstrip("/")).unlink()
    if before == "is down":
        stop_one(server, RADIO)
    server.release(NEW)

    result = run_cave("update", "--auto")

    assert result.code == 0, result.err
    assert server.stack.names()[-3:] == ["down", "up", "up"]
    assert running(server) == sorted(SERVICES)
    assert server.checked_out() == NEW
    assert f"{RADIO} did not start" in notifications()[-1]


def test_a_receiver_that_is_gone_is_no_matter_on_the_way_back(server, run_cave, notifications):
    device(server, RADIO, STICK)
    add(server, RADIO)
    (server.stack.host / STICK.lstrip("/")).unlink()
    server.stack.unhealthy.add(NEW)
    server.release(NEW)

    result = run_cave("update", "--auto")

    assert result.code == 2, result.err
    assert running(server) == sorted(SERVICES)
    assert server.stack.names() == [
        *("pull", "check_config", "validate"),
        *("down", "up", "up", "down", "up", "up"),
    ], "each start is one of the heating's part and one of the receiver's"
    assert notifications()[-1].count(f"{RADIO} did not start") == 1


def test_only_the_service_the_heating_needs_is_waited_for(server, run_cave, clock):
    device(server, RADIO, STICK, there=False)
    add(server, RADIO)
    started = clock.now
    server.release(NEW)

    assert run_cave("update", "--auto").code == 0

    assert clock.now - started < 60


def test_a_device_the_heating_needs_is_looked_for_before_anything_stops(server, run_cave):
    device(server, ZIGBEE, COORDINATOR, there=False)
    server.stack.failing[ZIGBEE] = set()
    add(server, ZIGBEE)
    stop_one(server, ZIGBEE)
    server.release(NEW)

    result = run_cave("update", "--auto")

    assert result.code == 1
    assert f"{ZIGBEE} needs the device {COORDINATOR}" in result.err
    assert "down" not in server.stack.names()
    assert running(server) == sorted(SERVICES)
    assert NEW not in server.record()["failed"]


# ------------------------------------------------------------------------------ the rest
def test_an_optional_file_the_repair_refuses_is_told_and_does_not_hold_it(
    server, run_cave, notifications
):
    (server.data / "homeassistant/cave/.applied/garage.yaml").write_text("applied: true\n")
    server.stack.ha.entries["cave_garage"] = ["loaded"]
    server.stack.refusing[NEW] = {("cave_garage", "applied_file_invalid")}
    server.stack.unhealthy.add(OLD)
    server.release(NEW)

    result = run_cave("update", "--auto")

    assert result.code == 0, result.err
    assert ("validate_garage", NEW) in server.stack.ops
    assert server.stack.running == NEW
    assert "does not accept the applied garage.yaml" in notifications()[-1]


def test_an_optional_file_that_was_in_order_still_holds_a_release(server, run_cave):
    (server.data / "homeassistant/cave/.applied/garage.yaml").write_text("applied: true\n")
    server.stack.ha.entries["cave_garage"] = ["loaded"]
    server.stack.refusing[NEW] = {("cave_garage", "applied_file_invalid")}
    server.release(NEW)

    assert run_cave("update", "--auto").code == 1

    assert "down" not in server.stack.names()


def test_with_automatic_updates_off_the_button_gets_its_one_more_try(server, run_cave, ctx):
    """The installed release is repaired by hand; the button offers the failed one again and
    installs it, before any nightly run has come."""
    ctx.env["CAVE_AUTO_UPDATE"] = "0"
    server.release(NEW)
    server.stack.unhealthy.update({OLD, NEW})
    assert run_cave("update").code == 2
    assert run_cave("update", "--check").code == 0
    release_file = server.data / ".cave/update/status/release.json"
    assert f'"latest": "{OLD}"' in release_file.read_text()

    server.stack.unhealthy.clear()
    assert run_cave("update", "--check").code == 0
    assert f'"latest": "{NEW}"' in release_file.read_text()
    put_request(server)

    assert run_cave("update", "--request").code == 0
    assert server.stack.running == NEW


def test_with_automatic_updates_off_the_night_forgets_the_repair_too(server, run_cave, ctx):
    ctx.env["CAVE_AUTO_UPDATE"] = "0"
    server.release(NEW)
    server.stack.unhealthy.update({OLD, NEW})
    assert run_cave("update").code == 2
    server.stack.unhealthy.clear()

    assert run_cave("update", "--auto").code == 0

    assert server.record()["failed"] == {}
    assert server.stack.running == OLD


def test_a_server_whose_containers_are_not_there_yet_gets_the_time_to_start_them(
    server, run_cave, clock, notifications
):
    server.release(NEW)
    server.stack.running = None
    ready = clock.now + 60

    def appear(release):
        if server.stack.running is None and clock.now >= ready:
            server.stack.start(OLD)

    server.stack.before["ps"] = appear

    assert run_cave("update", "--auto").code == 0

    assert notifications()[-1].startswith(f"Installed {NEW} (was {OLD}); the stack is healthy.")


def test_a_stack_stopped_on_purpose_is_not_waited_for(server, run_cave, clock):
    server.release(NEW)
    assert run_cave("down").code == 0
    began = clock.now

    assert run_cave("update").code == 1

    assert clock.now == began
    assert running(server) == []
