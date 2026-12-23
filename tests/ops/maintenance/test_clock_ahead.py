"""Issue #247: a time ahead of the clock, written while the clock was wrong, keeps nothing quiet.

The runs, the receiver and the host's files are those of ``test_watch``, ``test_os_updates`` and
``test_backup_restore_reports``: the wall clock is ``START`` plus the fake clock."""

# The fixtures imported from the neighbouring tests are the arguments of the tests.
# ruff: noqa: F811
from __future__ import annotations

import dataclasses
import json

from cave_ops import alert, records
from cave_ops.commands import _update_button as button

from .test_backup_restore_reports import (  # noqa: F401
    backups,
    every_five_hours,
    make_archive,
    written,
)
from .test_os_updates import host, hourly, os_alerts, os_line  # noqa: F401
from .test_update_button import (  # noqa: F401
    check_unit,
    fetched,
    put_request,
    status_file,
    wall,
)
from .test_watch import (  # noqa: F401
    NEW,
    START,
    every_five_minutes,
    headlines,
    receiver,
    watch,
)

HOUR = 3600.0
DAY = 24 * HOUR
AHEAD = START + 30 * DAY


def dated_ahead(backups):
    """An archive written while the clock was thirty days ahead, beside what is there."""
    backups.mkdir(parents=True, exist_ok=True)
    path = backups / "cave-backup-20270301T000000Z.tar.gz"
    path.write_bytes(b"an archive\n")
    written(path, AHEAD)


def remember(ctx, **fields):
    alert.save_memory(ctx.paths, alert.Memory(**fields))


# ------------------------------------------------------------------------------ the backups
def test_an_archive_dated_ahead_is_no_backup(server, backups, receiver, watch):
    watch(0)
    dated_ahead(backups)

    every_five_hours(watch, 50)
    watch(50 * 60 + 5)

    assert headlines(receiver) == ["no backup for two nights"]
    assert "Every backup archive is dated ahead of the server's clock" in receiver.received[0].body


def test_an_archive_dated_ahead_does_not_hide_an_old_one_or_send_the_all_clear(
    server,
    ctx,
    backups,
    receiver,
    watch,
):
    watch(0)
    make_archive(backups, START + 60)
    every_five_hours(watch, 50)
    watch(50 * 60 + 5)
    assert headlines(receiver) == ["no backup for two nights"]
    dated_ahead(backups)

    watch(50 * 60 + 10)

    assert headlines(receiver) == ["no backup for two nights"]


def test_an_archive_a_few_minutes_ahead_counts(server, backups, receiver, watch):
    watch(0)
    every_five_hours(watch, 50)
    make_archive(backups, START + 50 * HOUR + 5 * 60 + records.CLOCK_SLACK)

    watch(50 * 60 + 5)

    assert receiver.received == []


def test_status_does_not_take_an_archive_dated_ahead_for_the_last_backup(
    server,
    run_cave,
    backups,
    ctx,
):
    ctx.wall = lambda: START
    real = make_archive(backups, START - 7 * HOUR)
    dated_ahead(backups)

    out = run_cave("status").out

    assert f"Last backup:  {real}, 0.0 MiB, 7 h old; 2 kept, 1 dated ahead" in out
    real.unlink()
    assert "Last backup:  none but 1 dated ahead of the server's clock" in run_cave("status").out


# -------------------------------------------------------------------------- the alert times
def test_an_incident_alerted_while_the_clock_was_ahead_is_alerted_again_once(
    server,
    ctx,
    receiver,
    watch,
):
    remember(ctx, since=AHEAD, alerted=AHEAD, last=AHEAD, what="the stack is stopped")
    server.stack.running = None

    every_five_minutes(watch, 0, 60)

    assert headlines(receiver) == ["the stack is stopped"]


def test_a_count_begun_while_the_clock_was_ahead_starts_again(
    server,
    ctx,
    receiver,
    watch,
):
    """A command marked the incident's ``since`` meanwhile, and the watch ran just before."""
    remember(ctx, since=AHEAD, last=START - 300.0)
    server.stack.running = None

    every_five_minutes(watch, 0, 15)

    assert headlines(receiver) == ["the stack is stopped"]


def test_a_command_marks_over_an_alert_time_that_is_ahead(ctx):
    ctx.wall = lambda: START
    remember(ctx, since=AHEAD, alerted=AHEAD, what="old")

    alert.mark_alerted(ctx, "cave update: new")

    memory = alert.load_memory(ctx.paths, START)
    assert (memory.since, memory.alerted, memory.what) == (START, START, "cave update: new")


def test_a_few_minutes_ahead_is_still_alerted(server, ctx, receiver, watch):
    remember(ctx, since=START, alerted=START + records.CLOCK_SLACK, last=START - 300.0)
    server.stack.running = None

    every_five_minutes(watch, 0, 30)

    assert receiver.received == []


def test_every_time_of_the_memory_is_judged(ctx):
    """Also a field a later release adds, as long as it is read like the others."""
    names = [f.name for f in dataclasses.fields(alert.Memory) if f.name != "what"]
    ctx.paths.watch_record.parent.mkdir(parents=True, exist_ok=True)
    ctx.paths.watch_record.write_text(json.dumps(dict.fromkeys(names, AHEAD)))

    memory = alert.load_memory(ctx.paths, START)

    assert [getattr(memory, name) for name in names] == [None] * len(names)


def test_a_missing_backup_after_one_alerted_while_the_clock_was_ahead_is_alerted(
    server,
    ctx,
    backups,
    receiver,
    watch,
):
    remember(ctx, last=AHEAD, watching=AHEAD, backup_alerted=AHEAD)

    every_five_hours(watch, 50)
    watch(50 * 60 + 5)
    watch(50 * 60 + 10)

    assert headlines(receiver) == ["no backup for two nights"]


# ------------------------------------------------------------- the other times that are read
def test_a_stopped_record_from_a_clock_ahead_is_removed_while_the_stack_runs(
    server,
    ctx,
    receiver,
    watch,
):
    records.note_stopped(ctx.paths, "`./cave down` stopped it", AHEAD)

    watch(0)

    assert records.stopped(ctx.paths) is None


def test_a_run_of_the_os_updates_dated_ahead_is_no_run(
    server,
    receiver,
    watch,
    host,
):
    host.debian()
    host.ran(30 * DAY)

    result = watch(0)
    assert "is dated ahead of the clock and not counted" in os_line(result.out)
    hourly(watch, 60, 3 * 24 * 60 + 60)

    assert os_alerts(receiver) == ["no OS updates for 3 days"]


def test_a_stamp_dated_ahead_does_not_clear_the_alert_and_send_it_again(
    server,
    receiver,
    watch,
    host,
):
    host.debian()
    hourly(watch, 0, 3 * 24 * 60 + 60)
    host.ran(30 * DAY)

    hourly(watch, 3 * 24 * 60 + 120, 3 * 24 * 60 + 300)

    assert os_alerts(receiver) == ["no OS updates for 3 days"]


def test_a_reboot_asked_for_while_the_clock_was_ahead_is_counted_from_the_first_look(
    server,
    receiver,
    watch,
    host,
):
    host.debian()
    host.reboot_required(30 * DAY)

    hourly(watch, 0, 3 * 24 * 60 + 60, running=host)

    assert os_alerts(receiver) == ["a reboot is pending for 3 days"]


# ------------------------------------------------------------------------ the Install button
def test_an_install_and_a_check_recorded_ahead_refuse_no_request(
    server, run_cave, ctx, check_unit, wall
):
    server.release(NEW)
    fetched(server)
    button.save_memory(ctx, button.Memory(install=wall[0] + DAY, check_ended=wall[0] + DAY))
    put_request(server, release=None, kind="check", when=wall[0])

    assert run_cave("update", "--request").code == 0

    assert check_unit["started"] == 1
    button.save_memory(ctx, button.Memory(install=wall[0] + DAY, check_ended=wall[0] + DAY))
    put_request(server, release=NEW, when=wall[0])
    assert run_cave("update", "--request").code == 0
    assert server.checked_out() == NEW
