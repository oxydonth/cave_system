"""``restore --undo`` cut off at every point where its marker changes, and at the first changes of
the state, for every kind of marker it can find.

The undo is cut off (a power cut, a dropped SSH session) at one of ``POINTS``; the marker it found
was one of ``KINDS``. What the marker then says decides what the boot's ``update --recover``,
``status``, a second ``--undo`` and a new restore do, and each of them has to do the right thing:
above all, the boot must never start the stack on a state that is part restored and part from
before (the marker of a restore whose start is owed said "complete, only the start is owed" while
the undo was still moving entries).

The states, by marker (``classify``): ``owed`` (the restore's state is complete, only its start is
owed: nothing of the undo has happened), ``half`` (as a restore that stopped half-way: the state
may be mixed; the boot refuses), ``undone`` (the state from before is back, the marker says so, the
start is not owed yet) and ``undone_owed`` (the state from before is back, only the start is owed).
The state directory holds a file that is in the state from before and not in the archive
(``MARK``), so that "from before" and "restored" can be told apart.

Not covered here: ``--undo --no-start`` (the ``no_start`` branch of ``complete_undo``, which
writes the record of a stack stopped on purpose), a cut between ``up`` and the removal of the
marker (the boot issues ``up`` once more, harmlessly), and the restore that superseded an update
beyond the two points of the superseded-update test at the end of this file.
"""

from __future__ import annotations

import json
import os

import pytest

from cave_ops.commands import restore

from .test_backup import archives, backups  # noqa: F401  (backups is a fixture)
from .test_restore_start_owed import _cut_while_moving_in, _start_owed, _state, field, marker

OLD = "v2026.11.14.1"
MARK = "homeassistant/written-after-the-backup"

KINDS = ("owed", "half-moving", "half-env")
"""The restore that is undone: its start is owed; it stopped while it moved the state in (`.env`
still the one from before); it stopped after it had replaced `.env`, before it owed the start."""

POINTS = (
    "at-down",  # after the marker was read, while the stack is stopped, before anything is written
    # right after the first marker write (a half-way marker is not written to: at the first change)
    "after-the-marker-write",
    "during-the-removals",  # after the first entry the restore moved in was removed
    "during-the-moves-back",  # after the first entry from before was moved back
    "before-the-env",  # all entries back, `.env` not yet
    "after-the-env",  # `.env` from before back, `undone` not yet written
    "after-undone",  # `undone` written, `complete_undo` not yet run
    "removing-the-series-directory",  # after `complete_undo`, while removing `before-restore-*`
    "at-the-start",  # the stack's `up` is the cut
)


def classify(kind: str, point: str) -> str:
    if point in ("at-down",):
        return "owed" if kind == "owed" else "half"
    if point == "after-undone":
        return "undone"
    if point in ("removing-the-series-directory", "at-the-start"):
        return "undone_owed"
    return "half"


COMBINATIONS = [
    (kind, point)
    for kind in KINDS
    for point in POINTS
    # a restore cut while it moved entries in has not replaced `.env`: there is no swap to cut
    if not (kind == "half-moving" and point == "after-the-env")
]
FOLLOW_UPS = ("boot", "status", "second-undo", "new-restore")


def _set_up(server, run_cave, backups, monkeypatch, killed, kind):  # noqa: F811
    """A restore of an archive of the state, cut off as ``kind`` says. Returns the archive, the
    state from before it and the `.env` from before it."""
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    (server.data / MARK).write_text("from before\n")
    before = _state(server)
    env_before = (server.root / ".env").read_bytes()
    if kind == "owed":
        _start_owed(server, run_cave, archive, killed)
    elif kind == "half-moving":
        _cut_while_moving_in(server, run_cave, archive, monkeypatch, killed)
    else:
        real = restore._write_marker

        def cut(path, series):
            if series.get("start_owed"):
                raise killed
            real(path, series)

        monkeypatch.setattr(restore, "_write_marker", cut)
        with pytest.raises(killed):
            run_cave("restore", str(archive))
        monkeypatch.undo()
    assert server.stack.running is None
    if kind == "owed":
        assert not (server.data / MARK).exists()
    return archive, before, env_before


def _cut_the_undo(server, run_cave, monkeypatch, killed, point):
    """Run ``restore --undo`` and stop it at ``point``."""
    ops = server.data / ".cave" / "ops"
    real_remove = restore._server.remove
    real_rename = os.rename
    real_replace = os.replace
    seen = {"removed": 0, "renamed": 0}

    def die(*args, **kwargs):
        raise killed

    if point == "at-down":
        server.stack.before["down"] = die
    elif point == "after-the-marker-write":
        if _the_marker(server).get("start_owed"):
            # The undo's first write takes `start_owed` out: cut right after it returned.
            real_write = restore._write_marker

            def write_then_die(path, series):
                real_write(path, series)
                if "undone" not in series:
                    raise killed

            monkeypatch.setattr(restore, "_write_marker", write_then_die)
        else:
            # A half-way marker is not written to before the undo changes the state: the cut is
            # at the first change, the end of the record of a stack stopped on purpose.
            monkeypatch.setattr(restore, "clear_stopped", die)
    elif point == "during-the-removals":

        def remove(path):
            real_remove(path)
            if ops not in path.parents:
                seen["removed"] += 1
                if seen["removed"] == 1:
                    raise killed

        monkeypatch.setattr(restore._server, "remove", remove)
    elif point == "during-the-moves-back":

        def rename(source, target):
            real_rename(source, target)
            seen["renamed"] += 1
            if seen["renamed"] == 1:
                raise killed

        monkeypatch.setattr(restore.os, "rename", rename)
    elif point == "before-the-env":
        monkeypatch.setattr(restore._server, "sync", die)
    elif point == "after-the-env":

        def replace(source, target):
            real_replace(source, target)
            if os.path.basename(target) == ".env":
                raise killed

        monkeypatch.setattr(restore.os, "replace", replace)
    elif point == "after-undone":
        monkeypatch.setattr(restore, "complete_undo", die)
    elif point == "removing-the-series-directory":

        def remove_aside(path):
            if path.name.startswith("before-restore-"):
                raise killed
            real_remove(path)

        monkeypatch.setattr(restore._server, "remove", remove_aside)
    else:
        assert point == "at-the-start"
        server.stack.before["up"] = die
    with pytest.raises(killed):
        run_cave("restore", "--undo")
    monkeypatch.undo()
    server.stack.before.clear()


def _the_marker(server):
    return json.loads(marker(server).read_text())


@pytest.mark.parametrize("follow_up", FOLLOW_UPS)
@pytest.mark.parametrize(("kind", "point"), COMBINATIONS, ids=lambda value: str(value))
def test_an_undo_cut_off_leaves_a_state_every_command_handles(
    server,
    run_cave,
    backups,  # noqa: F811
    monkeypatch,
    killed,
    kind,
    point,
    follow_up,
):
    archive, before, env_before = _set_up(server, run_cave, backups, monkeypatch, killed, kind)
    _cut_the_undo(server, run_cave, monkeypatch, killed, point)
    state = classify(kind, point)
    series = _the_marker(server)
    # What the marker says, whichever point it was cut at.
    assert bool(series.get("start_owed")) == (state in ("owed", "undone_owed"))
    assert bool(series.get("undone")) == (state in ("undone", "undone_owed"))
    assert bool(series.get("was_complete")) == (kind == "owed" and state != "owed")

    if follow_up == "boot":
        run_cave("update", "--recover")
        if state == "half":
            # The state may be mixed: nothing is started, the marker stays, update and backup wait.
            assert server.stack.running is None
            assert marker(server).exists()
            assert run_cave("update").code == 1
        else:
            assert server.stack.running == OLD
            assert not marker(server).exists()
            assert (server.data / MARK).exists() == (state != "owed")

    elif follow_up == "status":
        result = run_cave("status")
        assert result.code == 1
        if state == "half" or state == "undone":
            said = " ".join(field(result.out, "INTERRUPTED"))
            assert "a restore of" in said
            assert "`sudo ./cave restore --undo`" in said
            assert field(result.out, "NOT STARTED") == []
        else:
            said = " ".join(field(result.out, "NOT STARTED"))
            assert field(result.out, "INTERRUPTED") == []
            assert "`sudo ./cave update --recover` starts it" in said
            assert ("`sudo ./cave restore --undo`" in said) == (state == "owed")
            assert ("the undo of the restore of" in said) == (state == "undone_owed")

    elif follow_up == "second-undo":
        result = run_cave("restore", "--undo")
        assert result.code == 0, result.err
        assert _state(server) == before
        assert (server.root / ".env").read_bytes() == env_before
        assert server.stack.running == OLD
        assert not marker(server).exists()
        if kind == "owed":
            assert "had put the state in place but did not start the stack" in result.out
            assert "stopped half-way" not in result.out
        else:
            assert "The restore that stopped half-way was undone" in result.out
        assert run_cave("status").code == 0

    else:
        result = run_cave("restore", str(archive))
        assert result.code == 0, result.err
        assert server.stack.running == OLD
        assert not marker(server).exists()
        assert not (server.data / MARK).exists()  # the archive's state, whole
        assert run_cave("status").code == 0


@pytest.mark.parametrize("kind", ["owed", "half-env"])
@pytest.mark.parametrize("point", ["after-undone", "at-the-start", "during-the-moves-back"])
def test_a_new_restore_cut_off_after_a_cut_undo_is_not_started_by_the_boot(
    server,
    run_cave,
    backups,  # noqa: F811
    monkeypatch,
    killed,
    kind,
    point,
):
    """The marker of the cut undo goes on into the new restore's series; the new restore, cut off
    while it moves the state in, must leave the marker of a restore that stopped half-way."""
    archive, *_ = _set_up(server, run_cave, backups, monkeypatch, killed, kind)
    _cut_the_undo(server, run_cave, monkeypatch, killed, point)
    real_rename = os.rename

    def cut(source, target):
        if "restore-staging" in str(source):  # the first entry moved in
            raise killed
        real_rename(source, target)

    monkeypatch.setattr(restore.os, "rename", cut)
    with pytest.raises(killed):
        run_cave("restore", str(archive))
    monkeypatch.undo()
    series = _the_marker(server)
    assert not series.get("start_owed")
    assert not series.get("undone")
    assert not series.get("was_complete")

    run_cave("update", "--recover")

    assert server.stack.running is None
    assert marker(server).exists()
    assert "`sudo ./cave restore --undo`" in " ".join(field(run_cave("status").out, "INTERRUPTED"))

    # What the field is dropped for: the undo of this new restore, which stopped half-way, says so
    # and not that a restore had put its state in place.
    result = run_cave("restore", "--undo")
    assert result.code == 0, result.err
    assert "The restore that stopped half-way was undone" in result.out
    assert "had put the state in place" not in result.out


def test_the_watch_reports_a_cut_undo_of_an_owed_start_as_a_restore_that_stopped_half_way(
    server,
    run_cave,
    backups,  # noqa: F811
    monkeypatch,
    killed,
    ctx,
    alert_endpoint,
    clock,
):
    """The marker `was_complete` goes with is a half-way one for the watch as well: an incident,
    not the quiet "a start is owed"."""
    _set_up(server, run_cave, backups, monkeypatch, killed, "owed")
    _cut_the_undo(server, run_cave, monkeypatch, killed, "during-the-moves-back")
    ctx.env["CAVE_ALERT_URL"] = alert_endpoint.url
    ctx.wall = lambda: 1_800_000_000.0 + clock.now
    for minute in range(0, 21, 5):
        clock.now = max(clock.now, minute * 60.0)
        run_cave("watch")

    assert [title.split(": ", 1)[1] for title in alert_endpoint.titles()] == [
        "a restore stopped half-way"
    ]


def test_a_marker_of_the_released_version_is_read_as_before(
    server,
    run_cave,
    backups,  # noqa: F811
    monkeypatch,
    killed,
):
    """The released version wrote `{start_owed}` without `was_complete`, and an undo it had cut
    off wrote `{undone, start_owed}`: both are still understood, only the second undo's wording
    cannot tell the histories apart (it says what it always said)."""
    _, before, _ = _set_up(server, run_cave, backups, monkeypatch, killed, "owed")
    series = _the_marker(server)
    assert "was_complete" not in series

    # the undo of the released version, cut off after it had put the state back
    _cut_the_undo(server, run_cave, monkeypatch, killed, "removing-the-series-directory")
    legacy = _the_marker(server)
    del legacy["was_complete"]
    marker(server).write_text(json.dumps(legacy))

    assert run_cave("status").code == 1
    result = run_cave("restore", "--undo")

    assert result.code == 0, result.err
    assert _state(server) == before
    assert "The restore that stopped half-way was undone" in result.out
    assert not marker(server).exists()


@pytest.mark.parametrize("point", ["during-the-moves-back", "after-undone"])
def test_an_undo_cut_off_over_an_owed_restore_that_superseded_an_update_ends_in_the_way_back(
    server,
    run_cave,
    backups,  # noqa: F811
    monkeypatch,
    killed,
    point,
):
    """The restore superseded an interrupted update (the marker carries `superseded_update`); its
    undo, cut off, is finished by a second undo, or by the boot once `undone` is written, and the
    update's way back puts the state from before the update back: never the restore's state on
    the release from before."""
    from .test_superseding_restore import interrupted_update

    archive = interrupted_update(server, run_cave, backups, killed)
    server.stack.before["up"] = lambda release: (_ for _ in ()).throw(killed)
    with pytest.raises(killed):
        run_cave("restore", str(archive))
    server.stack.before.clear()
    assert _the_marker(server)["start_owed"] is True
    assert _the_marker(server)["superseded_update"]
    _cut_the_undo(server, run_cave, monkeypatch, killed, point)

    run_cave("update", "--recover")
    if point == "during-the-moves-back":
        assert server.stack.running is None  # the boot refuses a state that may be mixed
        assert run_cave("restore", "--undo").code in (0, 1, 2)

    automations = (server.data / "homeassistant/automations.yaml").read_bytes()
    assert automations == b"- id: made after the backup\n"  # the update's snapshot, not the archive
    assert server.stack.running == OLD
    assert server.record()["switch"] is None
    assert not marker(server).exists()
