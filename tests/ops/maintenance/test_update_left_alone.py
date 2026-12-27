"""A recovery (``cave update --recover``: at boot and after every run of the update's units) leaves
a stack that runs in order alone, unless it brings back something that can be read and is missing;
and a release that was found healthy is recorded as installed, not taken back."""

from __future__ import annotations

import errno
import os
import shutil
from pathlib import Path

import pytest

from cave_ops.commands import _update_state as state
from cave_ops.commands import watch
from cave_ops.health import NOT_FOR_THE_HEATING

from .conftest import SERVICES, git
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
def left_running(server, run_cave, ctx, monkeypatch, why="busy", phase=state.ASKED):
    """A night whose way back could not put the snapshot back and left the release from before
    running, in order, on the state the new one had left. What makes it possible again."""
    server.release(NEW)
    server.stack.unhealthy.add(NEW)
    whole, rename = [], os.rename
    if why == "busy":

        def busy(old, new, **kwargs):
            if ".cave/ops/snapshots" in str(old) and str(new).endswith("/mosquitto"):
                raise OSError(errno.EBUSY, "Device or resource busy")
            rename(old, new, **kwargs)

        monkeypatch.setattr(os, "rename", busy)
    else:
        server.stack.before["down"] = lambda release: release == NEW and whole.append(spoil(ctx))
    assert run_cave("update", "--auto").code == 3
    server.stack.before.clear()
    server.stack.ops.clear()
    assert running(server) == sorted(SERVICES)
    assert server.checked_out() == OLD
    assert state.load(ctx).switch.phase == phase

    def again():
        monkeypatch.setattr(os, "rename", rename)
        for manifest, text in whole:
            manifest.write_text(text)

    return again


@pytest.mark.parametrize("why", ["busy", "the manifest"])
def test_a_question_that_a_full_disk_keeps_from_the_record_is_asked_all_the_same(
    server, run_cave, ctx, monkeypatch, notifications, why
):
    """The record still says that the update was cut off while it switched."""
    save = state.save
    disk_full_from(3, monkeypatch)
    again = left_running(server, run_cave, ctx, monkeypatch, why, phase=state.SWITCHING)
    file, before = learnt(server), every_id(server)

    for _boot_or_unit in range(2):
        assert run_cave("update", "--recover").code == 3
    again()
    monkeypatch.setattr(state, "save", save)  # there is room again
    told = len(notifications())
    for command in ("--recover", "--recover", "--auto"):
        assert run_cave("update", command).code == 3

    assert server.stack.ops == []
    assert every_id(server) == before
    assert file.exists()
    assert server.schema() == NEW
    assert state.load(ctx).switch.phase == state.ASKED
    assert len(notifications()) == told + 1
    assert "--back --state keep" in notifications()[-1]


def test_the_owner_answers_a_question_that_was_not_recorded(server, run_cave, ctx, monkeypatch):
    with monkeypatch.context() as patch:
        disk_full_from(3, patch)
        left_running(server, run_cave, ctx, patch, phase=state.SWITCHING)
    file = learnt(server)

    assert run_cave("update", "--back", "--state", "keep").code == 0

    assert server.stack.ops == []
    assert file.exists()
    assert server.record()["switch"] is None


def full(ctx, patch, what):
    """A disk without room for ``what`` a put-back makes before it stops anything."""
    new = str(state.snapshots_dir(ctx))
    if what == "the record":
        disk_full_from(1, patch)
        return
    name = {"the directory": "mkdir", "the manifest": "write_text"}[what]
    real = getattr(Path, name)

    def no_room(path, *args, **kwargs):
        if str(path).startswith(new) and state.PARTIAL in str(path):
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(path, *args, **kwargs)

    patch.setattr(Path, name, no_room)


@pytest.mark.parametrize("what", ["the directory", "the manifest", "the record"])
def test_without_room_to_keep_todays_state_the_owner_is_refused(
    server, run_cave, ctx, monkeypatch, what
):
    left_running(server, run_cave, ctx, monkeypatch)()
    file, before = learnt(server), every_id(server)

    with monkeypatch.context() as patch:
        full(ctx, patch, what)
        result = run_cave("update", "--back", "--state", "snapshot")

    assert result.code == 1
    assert "Nothing was changed" in result.err
    assert server.stack.ops == []
    assert every_id(server) == before
    assert file.exists()
    assert state.load(ctx).switch.phase == state.ASKED
    assert run_cave("update", "--back", "--state", "snapshot").code == 2, "with room it goes on"
    assert server.schema() == OLD


def not_in_order(server, run_cave, ctx):
    """A run has ended with the snapshot not back and the release from before not healthy. Its
    manifest and what it held."""
    server.release(NEW)
    server.stack.unhealthy.add(NEW)
    kept = []

    def night(release):
        if release == NEW:
            kept.append(spoil(ctx))
            server.stack.unhealthy.add(OLD)

    server.stack.before["down"] = night
    assert run_cave("update", "--auto").code == 3
    server.stack.before.clear()
    server.stack.ops.clear()
    assert state.load(ctx).switch.phase == state.ROLLING_BACK
    return kept[0]


@pytest.mark.parametrize("what", ["the directory", "the manifest", "the record"])
def test_without_room_to_keep_todays_state_no_run_replaces_it(
    server, run_cave, ctx, monkeypatch, what
):
    """Not in order, so the way back would go on by itself; what runs is left alone."""
    manifest, whole = not_in_order(server, run_cave, ctx)
    manifest.write_text(whole)
    file, before = learnt(server), every_id(server)

    with monkeypatch.context() as patch:
        full(ctx, patch, what)
        for _boot_or_unit in range(2):
            assert run_cave("update", "--recover").code == 3

    assert "down" not in server.stack.names()
    assert every_id(server) == before
    assert file.exists()


def test_a_snapshot_that_cannot_be_read_stops_nothing_at_every_recovery(server, run_cave, ctx):
    not_in_order(server, run_cave, ctx)
    stop_one(server, "mosquitto")
    server.stack.unhealthy.discard(OLD)
    home_assistant = server.stack.containers["homeassistant"].id

    assert run_cave("update", "--recover").code == 3

    assert "down" not in server.stack.names()
    assert server.stack.containers["homeassistant"].id == home_assistant
    assert running(server) == sorted(SERVICES), "and what did not run is started"
    assert state.load(ctx).switch.phase == state.ASKED


def test_after_a_repair_that_cannot_go_back_the_owner_is_asked(server, run_cave, ctx):
    """It runs as before the update, which was not healthy: that is no reason to stop it."""
    server.stack.unhealthy.add(OLD)
    server.release(NEW)
    server.stack.unhealthy.add(NEW)
    server.stack.before["down"] = lambda release: release == NEW and spoil(ctx)
    assert run_cave("update", "--auto").code == 3
    server.stack.before.clear()
    server.stack.ops.clear()

    assert run_cave("update", "--recover").code == 3

    assert server.stack.ops == []
    assert state.load(ctx).switch.phase == state.ASKED


def test_a_stack_that_has_recovered_since_is_not_taken_back(server, run_cave, ctx):
    manifest, whole = not_in_order(server, run_cave, ctx)
    manifest.write_text(whole)
    file = learnt(server)
    server.stack.unhealthy.discard(OLD)

    assert run_cave("update", "--recover").code == 3

    assert server.stack.ops == []
    assert file.exists()
    assert state.load(ctx).switch.phase == state.ASKED


@pytest.mark.parametrize("why", ["busy", "the manifest"])
def test_a_state_that_is_not_back_is_put_back_by_no_run(
    server, run_cave, ctx, monkeypatch, notifications, why
):
    """What runs learns from then on, also once the snapshot could be put back again."""
    again = left_running(server, run_cave, ctx, monkeypatch, why)
    assert "--back --state keep" in notifications()[-1]
    assert server.schema() == NEW, "one whole state, not half of the snapshot"
    file, told, before = learnt(server), len(notifications()), every_id(server)

    for possible in (False, True):
        if possible:
            again()
        for command in ("--recover", "--recover", "--auto", "--recover"):
            result = run_cave("update", command)
            assert result.code == 3
            assert "waits for you" in result.err
    stop_one(server, "homeassistant")
    assert run_cave("update", "--recover").code == 3

    assert server.stack.ops == []
    assert every_id(server) == before
    assert file.exists()
    assert len(notifications()) == told


def test_the_owner_keeps_todays_state(server, run_cave, ctx, monkeypatch):
    left_running(server, run_cave, ctx, monkeypatch)()
    file, before = learnt(server), every_id(server)
    said = run_cave("update", "--back")
    assert said.code == 0
    assert "--state snapshot" in said.err
    assert server.record()["switch"] is not None

    assert run_cave("update", "--back", "--state", "keep").code == 0

    assert server.record()["switch"] is None
    assert server.record()["failed"].keys() == {NEW}
    assert file.exists()
    assert every_id(server) == before
    assert len(state.snapshots(ctx)) == 1
    server.release(NEWER)
    assert run_cave("update", "--auto").code == 0, "and the updates go on"
    assert server.checked_out() == NEWER


def test_the_owner_puts_the_state_back_and_todays_is_kept(server, run_cave, ctx, monkeypatch):
    left_running(server, run_cave, ctx, monkeypatch)()
    file = learnt(server)

    result = run_cave("update", "--back", "--state", "snapshot")

    assert result.code == 2
    assert server.schema() == OLD
    assert server.record()["switch"] is None
    assert not file.exists()
    [kept] = state.snapshots(ctx)
    assert kept in result.err
    assert (state.snapshots_dir(ctx) / kept / "data/homeassistant/learnt-since").exists()
    assert "homeassistant" in state.read_manifest(state.snapshots_dir(ctx) / kept)[1]


@pytest.mark.parametrize("why", ["busy", "the manifest", "gone"])
def test_a_state_that_still_cannot_be_put_back_leaves_todays_in_place(
    server, run_cave, ctx, monkeypatch, why
):
    left_running(server, run_cave, ctx, monkeypatch, "the manifest" if why == "gone" else why)
    if why == "gone":
        [name] = state.snapshots(ctx)
        shutil.rmtree(state.snapshots_dir(ctx) / name)
    file = learnt(server)

    result = run_cave("update", "--back", "--state", "snapshot")

    assert result.code == (3 if why == "busy" else 1)
    assert ("down" in server.stack.names()) is (why == "busy")
    assert file.exists()
    assert running(server) == sorted(SERVICES)
    assert state.load(ctx).switch.phase == state.ASKED


def test_the_kept_state_does_not_push_out_the_snapshot_of_the_installed_release(
    server, run_cave, ctx, monkeypatch
):
    """``--back`` needs that one."""
    server.release("v2026.11.14.2")
    assert run_cave("update", "--auto").code == 0
    [needed] = state.snapshots(ctx)
    server.release(NEW)
    server.stack.unhealthy.add(NEW)
    server.stack.before["down"] = lambda release: (
        release == NEW and server.stack.fail.update({"down": 1})
    )
    assert run_cave("update", "--auto").code == 3
    server.stack.before.clear()
    server.stack.fail.clear()

    assert run_cave("update", "--back", "--state", "snapshot").code == 2

    assert needed in state.snapshots(ctx)
    assert len(state.snapshots(ctx)) == 2


@pytest.mark.parametrize("moment", ["at the start", "between two entries", "at the last entry"])
def test_a_put_back_that_is_cut_off_is_finished_and_todays_state_is_kept(
    server, run_cave, ctx, killed, monkeypatch, notifications, moment
):
    left_running(server, run_cave, ctx, monkeypatch)()
    learnt(server)
    if moment == "at the start":
        killed_at(server, run_cave, killed, "up", "--back", "--state", "snapshot")
    else:
        # What is there goes into the kept snapshot, the saved one takes its place, twice.
        rename, seen = os.rename, []
        cut = 1 if moment == "between two entries" else 3

        def die(old, new, **kwargs):
            if "/data/" in f"{old}{new}" and ".partial" not in str(old):
                seen.append((str(old), str(new)))
            if len(seen) > cut:
                raise killed
            rename(old, new, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(os, "rename", die)
            with pytest.raises(killed):
                run_cave("update", "--back", "--state", "snapshot")

    assert run_cave("update", "--recover").code == 2

    assert server.schema() == OLD
    assert running(server) == sorted(SERVICES)
    [kept] = state.snapshots(ctx)
    assert (state.snapshots_dir(ctx) / kept / "data/homeassistant/learnt-since").exists()
    assert state.is_whole(ctx, kept), "one snapshot, that lists all it holds"
    assert kept in notifications()[-1]


def test_what_is_kept_already_is_never_replaced(server, run_cave, ctx, monkeypatch):
    """A put-back cut off half-way, and the stack started by hand since."""
    left_running(server, run_cave, ctx, monkeypatch)()
    [name] = state.snapshots(ctx)
    kept = state.make_aside(ctx, name)
    earlier = state.snapshots_dir(ctx) / kept / "data/homeassistant"
    earlier.mkdir()
    (earlier / "learnt-since").write_text("the week before\n")
    file = learnt(server)

    with pytest.raises(FileExistsError):
        state.restore_snapshot(ctx, name, state.make_aside(ctx, name))

    assert (earlier / "learnt-since").read_text() == "the week before\n"
    assert file.exists()
    assert server.schema() == NEW


def test_a_stack_that_is_not_in_order_goes_back_by_itself_and_keeps_todays_state(
    server, run_cave, ctx
):
    manifest, whole = not_in_order(server, run_cave, ctx)
    manifest.write_text(whole)
    learnt(server)

    assert run_cave("update", "--recover").code == 3

    assert server.schema() == OLD
    [name] = state.snapshots(ctx)
    assert (state.snapshots_dir(ctx) / name / "data/homeassistant/learnt-since").exists()


def test_while_the_owner_is_asked_the_home_is_a_home(
    server, run_cave, ctx, monkeypatch, tmp_path, fake_ha
):
    """Backed up, adjustable, and named by the status; only installing waits."""
    left_running(server, run_cave, ctx, monkeypatch)
    ctx.env["CAVE_BACKUP_DIR"] = str(tmp_path / "backups")
    fake_ha.services["cave_heating"] = ["reload"]

    assert run_cave("backup").code == 0
    assert run_cave("apply").code == 0
    assert run_cave("up").code == 0
    assert "until you decide" in " ".join(run_cave("status").out.split())
    assert run_cave("update", "--check").code == 76
    server.release(NEWER)
    assert run_cave("update", "--auto").code == 3
    assert server.checked_out() == OLD


@pytest.mark.parametrize("before", ["healthy", "not healthy"])
def test_a_new_release_that_cannot_go_back_gets_its_health_check(
    server, run_cave, ctx, killed, notifications, before
):
    """Cut off once the new release ran and before its check had ended, and the snapshot cannot be
    read: the release from before would start on the new one's state. After a power cut the stack
    is still starting."""
    if before == "not healthy":
        server.stack.unhealthy.add(OLD)
    server.release(NEW)
    server.stack.starting[NEW] = 5
    killed_after_the_start(server, run_cave, killed)
    spoil(ctx)
    server.stack.ops.clear()
    before = every_id(server)

    assert run_cave("update", "--recover").code == 0

    assert server.stack.ops == []
    assert every_id(server) == before
    assert server.checked_out() == NEW
    assert server.record()["last_result"]["outcome"] == "installed"
    assert "cannot be put back" in notifications()[-1]


def test_a_new_release_that_cannot_go_back_and_is_not_healthy_goes_all_the_same(
    server, run_cave, ctx, killed
):
    server.release(NEW)
    killed_after_the_start(server, run_cave, killed)
    spoil(ctx)
    server.stack.unhealthy.add(NEW)

    assert run_cave("update", "--recover").code == 3

    assert server.checked_out() == OLD
    assert state.load(ctx).switch.phase == state.ASKED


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


def test_a_release_cut_off_before_its_check_had_ended_goes_back(server, run_cave, ctx, killed):
    """However healthy it looks when the recovery runs: nobody had found it so. What the way back
    replaces is kept: how long it ran is not known."""
    server.release(NEW)
    killed_after_the_start(server, run_cave, killed)

    assert run_cave("update", "--recover").code == 2

    assert server.checked_out() == OLD
    assert server.schema() == OLD
    [kept] = state.snapshots(ctx)
    assert "until-back" in kept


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


def test_a_file_edited_beside_a_proven_release_stays(server, run_cave, monkeypatch):
    server.release(NEW)
    with monkeypatch.context() as patch:
        disk_full_from(3, patch)
        assert run_cave("update", "--auto").code == 0
    edited = server.root / "RELEASE"
    edited.write_text("edited\n")

    assert run_cave("update", "--recover").code == 0

    assert edited.read_text() == "edited\n"
    assert server.record()["last_result"]["outcome"] == "installed"


def test_a_mark_counts_only_for_the_release_checked_out(server, run_cave, monkeypatch):
    server.release(NEW)
    with monkeypatch.context() as patch:
        disk_full_from(3, patch)
        assert run_cave("update", "--auto").code == 0
    git("checkout", "--quiet", "--detach", OLD, cwd=server.root)
    stop_one(server, "homeassistant")

    assert run_cave("update", "--recover").code == 2

    assert server.schema() == OLD


def way_back_without_an_end(server, run_cave, ctx, killed):
    """A proven release that was not the one checked out, so that a recovery took the way back,
    which was cut off once the state was back. The mark names the release."""
    server.release(NEW)
    killed_after_the_start(server, run_cave, killed)
    commit = state.load(ctx).switch.to_commit
    state.prove(ctx, commit)
    git("checkout", "--quiet", "--detach", OLD, cwd=server.root)
    stop_one(server, "homeassistant")
    killed_at(server, run_cave, killed, "up", "--recover")
    return commit


def test_the_way_back_takes_the_mark_away(server, run_cave, ctx, killed):
    way_back_without_an_end(server, run_cave, ctx, killed)

    assert state.proven(ctx) is None


def test_a_mark_does_not_end_a_way_back_that_has_begun(server, run_cave, ctx, killed):
    """Even with the release checked out again: the state from before is back."""
    commit = way_back_without_an_end(server, run_cave, ctx, killed)
    state.prove(ctx, commit)
    git("checkout", "--quiet", "--detach", NEW, cwd=server.root)

    assert run_cave("update", "--recover").code == 2

    assert server.checked_out() == OLD
    assert server.schema() == OLD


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


@pytest.mark.parametrize(
    "argv", [("up",), ("up", "--no-wait"), ("restart",), ("restart", "homeassistant")]
)
def test_up_and_restart_run_while_a_service_does_not_start(server, run_cave, argv):
    """And what cannot start takes nothing with it."""
    lose_the_coordinator(server, run_cave)

    result = run_cave(*argv)

    assert result.code == 1  # that service is still missing
    assert "Not started" not in result.err
    assert "Not restarted" not in result.err
    assert running(server) == sorted(SERVICES)


@pytest.mark.parametrize("command", ["--auto", "--recover"])
def test_a_stack_stopped_while_a_service_is_waited_for_stays_stopped(server, run_cave, command):
    where = lose_the_coordinator(server, run_cave)
    assert run_cave("down").code == 0
    server.stack.ops.clear()

    assert run_cave("update", command).code == (0 if command == "--recover" else 1)

    assert server.stack.ops == []
    where.touch()
    assert run_cave("up").code == 0
    assert run_cave("update", "--recover").code == 2
    assert server.record()["switch"] is None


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

    assert headlines(receiver) == ["update failed, act now", "the update does not wait any more"]
    assert len(notifications()) == told + 1


@pytest.mark.parametrize("wrong", ["not healthy", "stopped"])
def test_the_heating_that_fails_during_a_wait_is_an_incident_of_its_own(
    server,
    run_cave,
    ctx,
    clock,
    receiver,  # noqa: F811
    wrong,
):
    """With its own alert, from the watch and from the next night, and its own all-clear."""
    ctx.wall = lambda: 1_800_000_000 + clock.now

    def watch_for(minutes):
        for _run in range(minutes // 5):
            clock.now += 300
            run_cave("watch")

    lose_the_coordinator(server, run_cave)
    watch_for(30)
    assert headlines(receiver) == ["update failed, act now"]
    if wrong == "stopped":
        stop_one(server, "homeassistant")
    else:
        server.stack.unhealthy.add(OLD)
    watch_for(30)
    assert headlines(receiver) == ["update failed, act now", "the stack is not healthy"]

    if wrong == "stopped":
        server.stack.containers["homeassistant"].up = True
    else:
        assert run_cave("update", "--auto").code == 3
        assert headlines(receiver)[2:] == ["update failed, act now"]
        server.stack.unhealthy.discard(OLD)
    watch_for(30)
    assert headlines(receiver)[-1] == "healthy again"
    assert headlines(receiver).count("healthy again") == 1


def test_the_end_of_a_wait_is_told_while_the_receiver_is_missing(
    server,
    run_cave,
    ctx,
    clock,
    receiver,  # noqa: F811
):
    ctx.wall = lambda: 1_800_000_000 + clock.now
    where = lose_the_coordinator(server, run_cave)
    server.stack.services = (*server.stack.services, RADIO)
    where.touch()
    server.stack.failing[RADIO] = {OLD}
    server.stack.mounts[RADIO] = ("RELEASE",)
    server.stack.stateless.add(RADIO)

    assert run_cave("update", "--recover").code == 2
    run_cave("watch")

    assert headlines(receiver) == ["update failed, act now", "the update does not wait any more"]


def test_an_alert_that_did_not_arrive_is_sent_by_the_watch(
    server,
    run_cave,
    ctx,
    monkeypatch,
    receiver,  # noqa: F811
):
    receiver_url = ctx.env.pop("CAVE_ALERT_URL")
    left_running(server, run_cave, ctx, monkeypatch)
    ctx.env["CAVE_ALERT_URL"] = receiver_url

    run_cave("watch")
    run_cave("watch")
    assert headlines(receiver) == ["an update waits for your decision"]
    assert run_cave("update", "--back", "--state", "keep").code == 0
    run_cave("watch")

    assert headlines(receiver)[1:] == ["the update does not wait any more"]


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
