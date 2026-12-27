"""A recovery (``cave update --recover``: at boot and after every run of the update's units) leaves
a stack that runs in order alone, unless it brings back something that can be read and is missing;
and a release that was found healthy is recorded as installed, not taken back."""

from __future__ import annotations

import errno
import os

import pytest

from cave_ops.commands import _server, watch
from cave_ops.commands import _update_state as state
from cave_ops.health import NOT_FOR_THE_HEATING

from .conftest import SERVICES
from .test_command_alerts import headlines, receiver  # noqa: F401  (receiver is a fixture)
from .test_update_aborts import (
    ALL,
    NEW,
    NEWER,
    OLD,
    RADIO,
    add,
    disk_full_from,
    ids,
    lose_the_coordinator,
    running,
    stop_one,
)


def every_id(server):
    return {name: box.id for name, box in server.stack.containers.items()}


def learnt(server):
    """A file that Home Assistant wrote since: nothing but the running state holds it."""
    path = server.data / "homeassistant/learnt-since"
    path.write_text("a week of heating\n")
    return path


def killed_at(server, run_cave, killed, moment, *argv):
    def die(release):
        raise killed

    server.stack.before[moment] = die
    with pytest.raises(killed):
        run_cave("update", *(argv or ("--auto",)))
    server.stack.before.clear()


def spoil(ctx):
    [name] = state.snapshots(ctx)
    manifest = state.snapshots_dir(ctx) / name / "snapshot.json"
    whole = manifest.read_text()
    manifest.write_text("{")
    return manifest, whole


# ------------------------------------------------------------ a snapshot that cannot be put back
def test_a_snapshot_that_cannot_be_read_stops_nothing_that_runs(
    server, run_cave, ctx, notifications
):
    """The way back stopped, could not put it back and started the release from before."""
    server.release(NEW)
    server.stack.unhealthy.add(NEW)
    server.stack.before["down"] = lambda release: release == NEW and spoil(ctx)
    assert run_cave("update", "--auto").code == 3
    server.stack.before.clear()
    server.stack.ops.clear()
    file, told, before = learnt(server), len(notifications()), every_id(server)

    for _boot_or_unit in range(3):
        result = run_cave("update", "--recover")
        assert result.code == 3
        assert "left alone" in result.err
    assert len(notifications()) == told

    assert run_cave("update", "--auto").code == 3  # the night
    assert server.stack.ops == []
    assert every_id(server) == before
    assert file.exists()
    assert server.checked_out() == OLD
    assert state.load(ctx).switch.restored is False


def test_a_snapshot_that_can_be_read_again_is_put_back(server, run_cave, ctx):
    server.release(NEW)
    server.stack.unhealthy.add(NEW)
    kept = []
    server.stack.before["down"] = lambda release: release == NEW and kept.append(spoil(ctx))
    assert run_cave("update", "--auto").code == 3
    server.stack.before.clear()
    assert server.schema() == NEW
    manifest, whole = kept[0]
    manifest.write_text(whole)

    assert run_cave("update", "--recover").code == 2

    assert server.schema() == OLD
    assert server.record()["switch"] is None


@pytest.mark.parametrize("why", ["the manifest", "no room for what is set aside"])
def test_a_new_release_that_runs_is_not_stopped_for_a_snapshot_that_cannot_be_put_back(
    server, run_cave, ctx, killed, monkeypatch, notifications, why
):
    """Cut off once the new release ran and before its check had ended. Without the snapshot the
    release from before would start on the new one's state."""
    server.release(NEW)
    killed_after_the_start(server, run_cave, killed)
    if why == "the manifest":
        spoil(ctx)
    else:
        own = _server.require_own_directory

        def full(path, create=None):
            if path.name == _server.DISCARD_DIR:
                raise OSError(errno.ENOSPC, "No space left on device")
            return own(path, create)

        monkeypatch.setattr(_server, "require_own_directory", full)
    server.stack.ops.clear()
    before = every_id(server)

    first = run_cave("update", "--recover")
    again = run_cave("update", "--recover")

    assert (first.code, again.code) == (3, 3)
    assert server.stack.ops == []
    assert every_id(server) == before
    assert server.checked_out() == NEW
    assert f"{NEW} is still installed and was left running" in notifications()[-1]


def killed_after_the_start(server, run_cave, killed):
    """The new release has started, and the run ends in the wait until it is healthy."""

    def look(release):
        if release == NEW:
            raise killed

    server.stack.before["ps"] = look
    with pytest.raises(killed):
        run_cave("update", "--auto")
    server.stack.before.clear()
    assert server.stack.running == NEW


# ------------------------------------------- the record cannot be written from its second write on
@pytest.mark.parametrize("before", ["healthy", "not healthy"])
def test_while_the_disk_is_full_the_recovery_recreates_nothing(
    server, run_cave, monkeypatch, before
):
    if before == "not healthy":
        server.stack.unhealthy.add(OLD)
    server.release(NEW)
    with monkeypatch.context() as patch:
        disk_full_from(2, patch)
        assert run_cave("update", "--auto").code == 1
        assert server.record()["switch"]["phase"] == state.BEFORE_SWITCH
        server.stack.ops.clear()
        was, file = every_id(server), learnt(server)

        for _boot_or_unit in range(3):
            assert run_cave("update", "--recover").code == 1
        assert server.record()["switch"] is not None

    assert run_cave("update", "--recover").code == 1  # there is room again

    assert server.record()["switch"] is None
    assert server.stack.ops == []
    assert every_id(server) == was
    assert file.exists()


def test_a_service_stopped_before_the_snapshot_is_started_again(server, run_cave, killed, clock):
    server.release(NEW)
    killed_at(server, run_cave, killed, "down")
    stop_one(server, "homeassistant")
    began = clock.now

    assert run_cave("update", "--recover").code == 1

    assert running(server) == sorted(SERVICES)
    assert clock.now - began < 60, "it is not waited for before it is started"


# ------------------------------------------------------------- the last write of the record fails
def test_an_install_that_could_not_be_recorded_is_recorded_later(server, run_cave, monkeypatch):
    server.release(NEW)
    with monkeypatch.context() as patch:
        disk_full_from(3, patch)
        assert run_cave("update", "--auto").code == 0
        before, file = every_id(server), learnt(server)
        server.stack.ops.clear()
        assert run_cave("update", "--recover").code == 0
        assert server.record()["switch"] is not None

    assert run_cave("update", "--recover").code == 0  # there is room again

    record = server.record()
    assert record["switch"] is None
    assert record["last_result"]["outcome"] == "installed"
    assert record["previous"]["release"] == OLD
    assert record["failed"] == {}
    assert file.exists()
    assert every_id(server) == before
    assert server.stack.ops == []
    assert server.checked_out() == NEW


def test_a_step_back_that_could_not_be_recorded_is_recorded_later(server, run_cave, monkeypatch):
    """With the releases it leaves behind, so that the night does not install them again."""
    server.release(NEW)
    assert run_cave("update", "--auto").code == 0
    with monkeypatch.context() as patch:
        disk_full_from(3, patch)
        assert run_cave("update", "--back", "--state", "keep").code == 0
    server.stack.ops.clear()

    assert run_cave("update", "--recover").code == 0

    assert server.record()["last_result"]["outcome"] == "went-back"
    assert server.record()["failed"][NEW]["by"] == state.LEFT_BEHIND
    assert server.checked_out() == OLD
    assert run_cave("update", "--auto").code == 0
    assert server.stack.ops == []


def test_what_went_wrong_after_the_check_takes_nothing_back(
    server, run_cave, monkeypatch, notifications
):
    server.release(NEW)
    with monkeypatch.context() as patch:
        disk_full_from(3, patch)
        assert run_cave("update", "--auto").code == 0
    server.stack.unhealthy.add(NEW)
    file = learnt(server)

    assert run_cave("update", "--recover").code == 0

    assert file.exists()
    assert server.checked_out() == NEW
    assert "homeassistant" in notifications()[-1]


def test_a_release_cut_off_before_its_check_had_ended_goes_back(server, run_cave, killed):
    """However healthy it looks when the recovery runs: nobody had found it so."""
    server.release(NEW)
    killed_after_the_start(server, run_cave, killed)

    assert run_cave("update", "--recover").code == 2

    assert server.checked_out() == OLD
    assert server.schema() == OLD


def test_the_proof_of_one_switch_is_none_for_the_next(server, run_cave, ctx, killed):
    server.release(NEW)
    assert run_cave("update", "--auto").code == 0
    assert run_cave("update", "--back", "--state", "keep").code == 0
    record = state.load(ctx)
    record.failed.clear()
    state.save(ctx, record)
    killed_after_the_start(server, run_cave, killed)

    assert run_cave("update", "--recover").code == 2

    assert server.checked_out() == OLD


def test_a_proven_release_with_another_checkout_goes_back(server, run_cave, monkeypatch):
    server.release(NEW)
    with monkeypatch.context() as patch:
        disk_full_from(3, patch)
        assert run_cave("update", "--auto").code == 0
    (server.root / "RELEASE").write_text("edited\n")

    assert run_cave("update", "--recover").code == 2

    assert server.checked_out() == OLD


def test_the_watch_says_that_a_healthy_release_stays(server, run_cave, ctx, monkeypatch):
    server.release(NEW)
    with monkeypatch.context() as patch:
        disk_full_from(3, patch)
        assert run_cave("update", "--auto").code == 0

    finding = watch.assess(ctx)

    assert "a release that had been found healthy stays" in finding.happened


# --------------------------------------------------- commands while a service is waited for
def test_the_heating_is_adjustable_while_a_service_does_not_start(server, run_cave, ctx, fake_ha):
    fake_ha.services["cave_heating"] = ["reload"]
    lose_the_coordinator(server, run_cave)
    assert state.maintenance_pending(ctx) is None
    heating = server.data / "homeassistant/cave/heating.yaml"
    heating.write_text(heating.read_text() + "# warmer\n")

    assert run_cave("apply").code == 0
    server.stack.ops.clear()

    applied = server.data / "homeassistant/cave/.applied/heating.yaml"
    assert "# warmer" in applied.read_text()
    for command in ("--recover", "--auto", "--recover"):
        assert run_cave("update", command).code == 3
        assert "# warmer" in applied.read_text()
    assert "down" not in server.stack.names()


@pytest.mark.parametrize("argv", [("up",), ("up", "--no-wait"), ("restart", "homeassistant")])
def test_up_and_restart_run_while_a_service_does_not_start(server, run_cave, argv):
    """And what cannot start takes nothing with it."""
    lose_the_coordinator(server, run_cave)

    result = run_cave(*argv)

    assert result.code == 1  # that service is still missing
    assert "Not started" not in result.err
    assert "Not restarted" not in result.err
    assert running(server) == sorted(SERVICES)


def test_a_release_check_still_leaves_the_file_to_the_run_that_ends_it(server, run_cave):
    lose_the_coordinator(server, run_cave)

    assert run_cave("update", "--check").code == 76


def test_a_file_edited_while_a_service_is_waited_for_stays(server, run_cave):
    where = lose_the_coordinator(server, run_cave)
    edited = server.root / "RELEASE"
    before = ids(server)
    server.release(NEWER)
    edited.write_text(f"{OLD}\n# mine\n")

    assert run_cave("update", "--recover").code == 3
    night = run_cave("update", "--auto")
    assert night.code == 3
    assert "RELEASE" in night.err, "the update names it and does not go on"
    where.touch()
    run_cave("update", "--recover")

    assert "# mine" in edited.read_text()
    assert ids(server) == before
    assert "down" not in server.stack.names()
    assert running(server) == ALL


# ----------------------------------------------------------- what a cut-off had not reached yet
def cut_off_after_the_broker(server, run_cave, killed):
    def die(release):
        if release == OLD:
            server.stack.start(OLD, ["mosquitto"])
            raise killed

    server.stack.before["up"] = die
    with pytest.raises(killed):
        run_cave("update", "--auto")
    server.stack.before.clear()


def test_a_repair_over_nothing_that_ran_starts_the_whole_heating(server, run_cave, killed):
    server.release(NEW)
    server.stack.unhealthy.add(NEW)
    for name in SERVICES:
        stop_one(server, name)
    cut_off_after_the_broker(server, run_cave, killed)
    assert server.record()["switch"]["ran"] == []

    assert run_cave("update", "--recover").code == 2

    assert running(server) == sorted(SERVICES)


def test_a_receiver_that_the_cut_off_had_not_reached_is_started(server, run_cave, killed):
    add(server, RADIO)
    assert RADIO in NOT_FOR_THE_HEATING
    server.release(NEW)
    server.stack.unhealthy.add(NEW)

    def die(release):
        if release == OLD:
            server.stack.start(OLD, SERVICES)
            raise killed

    server.stack.before["up"] = die
    with pytest.raises(killed):
        run_cave("update", "--auto")
    server.stack.before.clear()
    assert RADIO not in server.stack.containers
    before = every_id(server)

    assert run_cave("update", "--recover").code == 2

    assert RADIO in running(server)
    assert {name: box for name, box in every_id(server).items() if name != RADIO} == before


def test_home_assistant_seen_between_two_restarts_is_not_as_before(server, run_cave):
    """Docker says "starting" of it then, and not "restarting"."""
    server.stack.unhealthy.add(OLD)
    server.release(NEW)
    server.stack.after["down"] = lambda release: server.stack.starting.update(
        {OLD: 10_000, NEW: 10_000}
    )

    result = run_cave("update", "--auto")

    assert result.code == 3
    assert "homeassistant" in server.record()["switch"]["waits_for"]
    assert "runs again as it did" not in result.err


def test_the_recovery_waits_for_docker_before_it_looks(server, run_cave, killed, clock):
    """At boot Docker may be starting: what it does not say yet is not taken for stopped."""
    server.release(NEW)
    killed_at(server, run_cave, killed, "down")
    server.stack.ops.clear()
    before, looks = every_id(server), []

    def back(release):
        looks.append(release)
        server.stack.docker_down = len(looks) < 5

    server.stack.docker_down = True
    server.stack.before["version"] = back

    assert run_cave("update", "--recover").code == 1

    assert server.stack.ops == []
    assert every_id(server) == before
    assert len(looks) >= 5


# --------------------------------------------------------------------- one alert, one all-clear
def test_a_dead_stick_is_alerted_once_and_its_end_once(
    server,
    run_cave,
    ctx,
    clock,
    notifications,
    receiver,  # noqa: F811
):
    ctx.wall = lambda: 1_800_000_000 + clock.now
    where = lose_the_coordinator(server, run_cave)
    told = len(notifications())
    assert headlines(receiver) == ["update failed, act now"]

    for _night in range(3):
        assert run_cave("update", "--auto").code == 3
        assert run_cave("update", "--recover").code == 3
        for _run in range(5):
            clock.now += 300
            run_cave("watch")
    assert headlines(receiver) == ["update failed, act now"]
    assert len(notifications()) == told

    where.touch()
    assert run_cave("update", "--recover").code == 2
    clock.now += 300
    run_cave("watch")

    assert headlines(receiver) == ["update failed, act now", "healthy again"]
    assert len(notifications()) == told + 1


def test_another_service_lost_meanwhile_is_alerted(
    server,
    run_cave,
    receiver,  # noqa: F811
):
    lose_the_coordinator(server, run_cave)
    server.stack.failing["homeassistant"] = {OLD}
    stop_one(server, "homeassistant")

    assert run_cave("update", "--recover").code == 3

    assert headlines(receiver) == ["update failed, act now"] * 2


def test_a_proof_that_cannot_be_made_takes_the_release_back(server, run_cave, monkeypatch):
    """A disk that takes no new name either: the run is one that was never found healthy."""

    def full(*_args, **_kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    server.release(NEW)
    with monkeypatch.context() as patch:
        disk_full_from(3, patch)
        patch.setattr(os, "symlink", full)
        assert run_cave("update", "--auto").code == 0

    assert run_cave("update", "--recover").code == 2

    assert server.checked_out() == OLD


def test_a_mark_that_cannot_be_removed_does_not_stop_the_way_back(server, run_cave, monkeypatch):
    server.release(NEW)
    server.stack.unhealthy.add(NEW)
    forget, asked = state.forget_proof, []

    def read_only(ctx):
        asked.append(ctx)
        if len(asked) > 1:
            raise OSError(errno.EROFS, "Read-only file system")
        forget(ctx)

    monkeypatch.setattr(state, "forget_proof", read_only)

    assert run_cave("update", "--auto").code == 2

    assert running(server) == sorted(SERVICES)
    assert server.checked_out() == OLD
