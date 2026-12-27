"""``cave watch``: tell the owner through ``CAVE_ALERT_URL`` when the stack is down, also while Home
Assistant cannot, when no backup was made for two nights, and when the server's own operating-system
updates are stuck.

``cave-watch.timer`` runs it every five minutes as the service user, who may ask Docker.

First, before anything else and also while a command holds the lock, the silence alarm reports
(``silence.py``, work package 101), when ``CAVE_SILENCE_URL`` is set. ``--silence-test`` only
tests that receiver. Whatever goes wrong there changes nothing else of the run.

The rest does nothing while ``CAVE_ALERT_URL`` is unset. Otherwise, each run:

1. Reads who holds the lock of concept section 4.5, without taking it (``held_by``): while a
   command is at work (an update switching, a restore, a backup), the stack may be stopped on
   purpose, so the watch says nothing and skips the run. The count of an incident it saw before
   goes on: a holder of a moment (a release check) delays an alert by the one run it
   skipped, not by another fifteen minutes. It never takes the lock, so a nightly update that
   starts at the same moment is not refused because of it.
2. Decides whether there is an incident: an update that was interrupted, a restore that stopped
   half-way, or the stack not healthy or stopped. A stack that is stopped on purpose is none:
   after ``cave down``, after a restore or ``--undo`` with ``--no-start``, and before the first
   ``cave up`` (``records.py``). An update that waits, for a service to start or for its owner,
   is a condition of its own (``_watch_update``): the stack is judged without that service, so
   that neither alert hides the other.
3. Alerts once when an incident has lasted ``ALERT_AFTER`` (15 minutes; at the fourth run that
   sees it, whatever the timer's noise: see ``TOLERANCE``), and once when the stack
   is healthy again. What it has alerted is remembered in ``CAVE_DATA/.cave/watch.json``
   (``alert.Memory``), which the service user may write and which no snapshot or backup
   contains. An alert that could not be delivered is tried again at the next run.

When the memory cannot be written (a full disk), what was loaded from it is not trusted for staying
silent: each run tries the write first, and if it fails, an incident is alerted at once and at
every run, saying so, whatever the memory says was alerted, and no all-clear is sent (it would
repeat every five minutes for as long as the disk is full). An unwritable memory causes more
incident alerts, never fewer. A memory that cannot be read counts as empty, which can only cause
an alert, never silence.

A record of a stack stopped on purpose that containers still outlive by more than ``INTERVAL`` is
removed: the stop did not happen, or the stack was started without ``cave``.

Two runs more than ``GAP`` apart (the server was off, the clock jumped) start the count afresh,
so that a stack that is still starting after a power cut is not reported for the hours it was off.

A time ahead of the clock was written by a clock that was wrong (``records.ahead_of_clock``; a
few minutes are allowed). The memory's times count as not there, so that an alert remembered at
one is sent again, once, rather than never; an archive dated ahead is no backup, also after the
clock has reached its date (``Memory.ahead``); and such a time
of the operating system's files or of the stopped record does not keep the watch quiet.

Each run that is not skipped also looks at the backups (concept section 4.5, "Alerts without Home
Assistant"): when the newest archive in ``CAVE_BACKUP_DIR`` was written more than
``BACKUP_MAX_AGE`` (50 hours) ago, it alerts once, at once, that no backup was made for two
nights, and once when one is made again. A home that has no archive yet, or a server that was off,
is measured from when the watch began to look (``Memory.watching``: its first run, or its first
after a break longer than ``BACKUP_GAP``), so that neither a new home nor a server switched on
after a holiday hears of it before it has had two nights to make one. A directory the service user
cannot read counts as one without an archive. While the memory cannot be written, the archive's
age alone decides (without an archive, how long the watch has looked is not known, and it says
nothing), and a backup that is overdue is alerted at every run, as an incident is, and no
all-clear follows. ``cave-watch.timer`` and ``cave-backup.timer`` are
installed and enabled together by ``scripts/provision-host.sh``, so a server whose watch runs has
its nightly backup too: one switched off by hand makes no backups, which is what this is for.

Each run that is not skipped also looks at the operating system's own updates
(``_os_updates.py``), on Debian or Raspberry Pi OS run by systemd only: it alerts once, at once,
when a reboot that an installed update asked for has been pending for more than three days, and
once when unattended-upgrades is not switched on, or has not finished a run for more than three
days; and once each when that is over (the reboot was made; a run finished again). Both are
measured from no earlier than ``Memory.os_watching``, which starts as ``Memory.watching`` does,
from the first run of a release that watches them, and afresh after a break longer than
``BACKUP_GAP``. While the memory cannot be written, the files' times alone decide, an alert that is
due goes out at every run, saying so, and no all-clear follows, as for the backups.

Each run that is not skipped also compares the units and scripts that ``scripts/provision-host.sh``
installed with the checkout's (``_host_files.py``), on Debian or Raspberry Pi OS run by systemd
only: when some differ it alerts once, at once, naming them and the command that installs the
checkout's, and once when they are the checkout's again. Not while an update runs (the run is
skipped then): the checkout moves first and the host's files stay where they were. It installs
nothing. Without a memory that can be written, as for the others, the alert repeats.

Each run that is not skipped also looks at whether this server follows the releases, which the
update itself tells only through Home Assistant or not at all: it alerts once, at once, when a
newer release has been waiting here for more than three days, whatever the reason (postponed,
refused by a check, failed, the nightly timer not running), unless ``CAVE_AUTO_UPDATE`` is off,
where waiting is the owner's choice; and once when nobody has been able to look for a release for
more than three days (GitHub does not answer, the timers do not run), whatever
``CAVE_AUTO_UPDATE`` says; and once each when that is over. It asks the checkout, whose tags the
nightly update and the release check fetch, and the release file; it fetches nothing.

A release waits from the first run that sees it here with automatic updates switched on
(``Memory.releases_waiting``), not from the date in its tag: one that comes with the internet after
days without, or is there when automatic updates are switched on, has its three days before it.
Each has its own time, and the one that has waited longest counts, so that a new release every day
does not hide that none is installed. One that the owner passed over is not waited for
(``_update_state.passed_over``); one that failed is, although the update skips it: the server does
not follow the releases until it installs a newer one. While ``CAVE_AUTO_UPDATE`` is off, what was
alerted about a waiting release is forgotten too.

A look is measured from the release file's ``checked``. Both are measured from no earlier than
``Memory.release_watching``, which starts as ``Memory.os_watching`` does. Without a memory that can
be written, what it held before and the release file alone decide, and the alert repeats, as for
the others; since when a release waits that it does not hold is not known, and the watch says
nothing about it.

With ``CAVE_OFFSITE_TO`` set, each run that is not skipped also reads the record of ``cave
offsite`` (``offsite.py``) and tells what that command cannot tell itself: once that it has not
finished a run for three nights, and once that no test of the copy outside the home has succeeded
for 40 days; and once each when that is over. Both are measured from no earlier than
``Memory.offsite_watching``. Without a memory that can be written the record's times alone decide
and the alert repeats.
"""

from __future__ import annotations

import argparse
import datetime
import functools
import math
from collections.abc import Callable
from dataclasses import dataclass

from .. import alert, offsite, retention, silence
from ..context import Context
from ..health import Health, check_health
from ..lock import held_by
from ..records import ahead_of_clock, clear_stopped, stopped
from . import _archives, _server
from . import _host_files as host_files
from . import _os_updates as os_updates
from . import _update_button as button
from . import _update_state as state
from ._common import require_initialised

HELP = "Alert through CAVE_ALERT_URL when the stack has been down for 15 minutes (the timer's job)"

INTERVAL = 5 * 60
"""How often ``cave-watch.timer`` runs it."""
ALERT_AFTER = 15 * 60
"""How long an incident lasts before it is alerted."""
TOLERANCE = INTERVAL // 2
"""How much short of ``ALERT_AFTER`` an incident may be and still be alerted.

The runs fall on a five-minute grid (``OnCalendar=*:0/5``, fired anywhere within ``AccuracySec``,
30 s), so that the fourth run that sees an incident finds it ``ALERT_AFTER`` old plus or minus the
noise of the timer and of the process's start: with the threshold exactly there, half of the
incidents were alerted at the fifth run, 20 minutes in, where 15 are promised. Any threshold
between the third run (two intervals) and the fourth (three, minus noise) alerts at the fourth;
half an interval before ``ALERT_AFTER`` is the one furthest from both. A third run that was late by
more than the tolerance (a skipped or delayed timer, short of ``GAP``) alerts early, by at most
this much, which the text of the alert does not claim to be exact about (see ``_minutes``)."""
GAP = 2 * INTERVAL + 60
"""Two runs further apart than this did not watch the time in between."""
BACKUP_MAX_AGE = 50 * 60 * 60
"""How old the newest archive may be before the watch alerts that no backup was made.

``cave-backup.timer`` runs at 02:30, up to ten minutes late (``RandomizedDelaySec``), and the
archive's time is when its backup ended: two nights apart are 48 hours, give or take those ten
minutes and the difference between the two backups' durations, and 49 across a change from summer
time. So an archive more than 50 hours old means that two nights in a row made none, and one night
that failed (which ``backup`` alerts itself) does not count as two."""
BACKUP_GAP = 6 * 60 * 60
"""A break between two runs longer than this (the server was off) starts the backups' measure
afresh at the run after it (``Memory.watching``). Longer than ``GAP``: a reboot of a few minutes
does not start it afresh, so that a server that reboots every night is still watched."""
SPACE_FOR = 60 * 60
"""How long a disk has to be short of room, without a break, before the watch alerts."""
SPACE_SPARE = 1024**3
"""Short of room: less free than twice the state's size and this."""
OFFSITE_NOT_RUN = 74 * 60 * 60
"""``cave-offsite.timer`` runs at 04:15: three nights without a finished run are 72 hours and the
run's own time."""
OFFSITE_NOT_TESTED = 40 * 86400
"""The test is monthly and tried again the next night when it could not finish."""
RELEASE_WAITS = 3 * 86400
"""How long a newer release may wait here, or nobody look for one, before the watch alerts: the
update runs every night, so three of them have not installed it."""
GIT_TIMEOUT = 20.0
"""Seconds for each question to the checkout: the unit ends the whole run after four minutes."""
COMMAND = "watch"


@dataclass(frozen=True)
class Finding:
    """What the watch found: ``kind`` is ``healthy``, ``on-purpose`` or ``incident``."""

    kind: str
    health: Health
    headline: str = ""
    happened: str = ""


def assess(ctx: Context) -> Finding:
    """Whether there is an incident, as described in the module's documentation."""
    record = state.load(ctx)
    waited = state.waited_for(ctx, record)  # an incident of its own: _watch_update
    health = check_health(ctx, without=waited)
    if record.switch is not None and not state.at_rest(ctx, record):
        return Finding(
            "incident",
            health,
            "an update was interrupted",
            "An update was interrupted, or its end could not be recorded (a full disk?). Until "
            "that is finished, no backup is made. `sudo ./cave update --recover` finishes it: a "
            "release that had been found healthy stays, any other goes back.",
        )
    if _server.restore_in_progress(ctx) is not None:
        return Finding(
            "incident",
            health,
            "a restore stopped half-way",
            "A restore stopped half-way: the state is half restored and the stack is stopped. "
            "Run the same restore again, restore another archive, or `sudo ./cave restore "
            "--undo`.",
        )
    if health.healthy or (health.problems and not health.blocking(waited)):
        return Finding("healthy", health)
    stop = stopped(ctx.paths) if health.stopped else None
    if stop is not None and not stop.unreadable:
        return Finding("on-purpose", health)
    if health.stopped:
        why = "it was not stopped on purpose"
        if stop is not None:
            why = "the record of a stop on purpose cannot be read"
        return Finding(
            "incident",
            health,
            "the stack is stopped",
            f"Nothing runs, and {why}: Home Assistant does not control the heating. The "
            "thermostats keep their last setpoint.",
        )
    if health.running is None:
        return Finding(
            "incident",
            health,
            "Docker does not answer",
            "Docker does not answer, so whether the stack runs is unknown.",
        )
    return Finding(
        "incident", health, "the stack is not healthy", "The stack runs, but it is not healthy."
    )


def _minutes(lasted: float) -> int:
    """The minutes an alert says an incident has lasted: to the nearest run, at least
    ``ALERT_AFTER``.

    The runs are an interval apart, each fired within the timer's accuracy of its mark, and the
    first run that saw an incident is not when it began (that was up to an interval earlier): to
    the minute, an observed 14:30 or 15:40 says nothing more than "the fourth run". Never "14
    minutes" for an alert that is promised after 15, never "16" for noise."""
    return max(ALERT_AFTER, round(lasted / INTERVAL) * INTERVAL) // 60


def _clock(seconds: float) -> str:
    return datetime.datetime.fromtimestamp(seconds, datetime.UTC).strftime("%H:%M UTC")


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--silence-test",
        action="store_true",
        help=f"only test the receiver of {silence.VARIABLE}: one message must arrive",
    )


def _report_silence(ctx: Context) -> None:
    """The silence alarm's part, first in the run: before ``CAVE_ALERT_URL`` and the lock are
    looked at. Whatever goes wrong changes neither the rest of the run nor its exit status."""
    try:
        silence.run(ctx)
    except Exception as error:  # the type only: an exception's text could quote the address
        ctx.warn(f"Silence alarm: unexpected {type(error).__name__}.")


def run(ctx: Context, args: argparse.Namespace) -> int:
    require_initialised(ctx)
    if args.silence_test:
        return silence.test(ctx)
    _report_silence(ctx)
    if not alert.configured(ctx):
        if silence.configured(ctx.env):
            ctx.say(
                f"{alert.VARIABLE} is not set: only the silence alarm reports; nothing else is "
                "watched."
            )
        else:
            ctx.say(
                f"{alert.VARIABLE} is not set: nothing is watched, and nothing leaves the server."
            )
        return 0
    now = ctx.wall()
    memory = alert.load_memory(ctx.paths, now)
    watched = memory.last is not None and 0 <= now - memory.last <= GAP
    afresh = memory.last is None or not 0 <= now - memory.last <= BACKUP_GAP
    if memory.watching is None or afresh:
        memory.watching = now
    if memory.os_watching is None or afresh:
        memory.os_watching = now
    if memory.release_watching is None or afresh:
        memory.release_watching = now
    memory.last = now
    # The one rule for a memory that cannot be written: what was loaded from it is not trusted for
    # staying silent. Whether it can be written is found out first, before any decision.
    unwritable = _try_save(ctx, memory)

    holder = held_by(ctx.paths.lock_file)
    if holder is not None:
        # The run is skipped; ``since`` stays, so the count goes on (1. above).
        ctx.say(f"{holder} is at work: nothing to say until it has finished.")
        return _done(ctx, memory, unwritable)

    finding = assess(ctx)
    _watch_backups(ctx, memory, finding.health, now, unwritable)
    _watch_space(ctx, memory, finding.health, now, unwritable, watched)
    _watch_os_updates(ctx, memory, finding.health, now, unwritable)
    _watch_host_files(ctx, memory, finding.health, now, unwritable)
    _watch_releases(ctx, memory, finding.health, now, unwritable)
    _watch_offsite(ctx, memory, finding.health, now, unwritable, afresh)
    _watch_update(ctx, memory, finding.health, now, unwritable)
    _drop_a_stale_record(ctx, finding, now)
    if finding.kind == "healthy":
        memory.since = None
        if unwritable is not None:
            # No all-clear while the memory cannot be written: without it, an all-clear would go
            # out again every five minutes for as long as the disk is full, which teaches the
            # owner to ignore the channel. The incident's alerts, which said that they repeat,
            # stop instead.
            ctx.say("The stack is healthy (no all-clear while the memory cannot be written).")
            return _done(ctx, memory, unwritable)
        if memory.alerted is None:
            ctx.say("The stack is healthy.")
            return _done(ctx, memory, unwritable)
        return _alert(
            ctx, memory, finding, "healthy again", "The stack is running and healthy again.", True
        )
    if finding.kind == "on-purpose":
        # Not an incident. An incident alerted before stays open until the stack is healthy.
        memory.since = None
        ctx.say("The stack is stopped on purpose: nothing to report.")
        return _done(ctx, memory, unwritable)

    if unwritable is not None:
        # Neither "alerted already" nor the count of fifteen minutes can be trusted or kept: alert
        # at every run, saying so. An unwritable memory causes more alerts, never fewer.
        return _alert(ctx, memory, finding, finding.headline, finding.happened, False, unwritable)
    if memory.since is None or not watched:
        memory.since = now
    if memory.alerted is not None:
        ctx.say(f"{finding.headline[:1].upper()}{finding.headline[1:]}: alerted already.")
        return _save(ctx, memory)
    lasted = now - memory.since
    if lasted < ALERT_AFTER - TOLERANCE:
        ctx.say(
            f"{finding.headline[:1].upper()}{finding.headline[1:]} (since "
            f"{_clock(memory.since)}): alerted once it has lasted {ALERT_AFTER // 60} minutes."
        )
        return _save(ctx, memory)
    happened = (
        f"{finding.happened} This has lasted {_minutes(lasted)} minutes, since "
        f"{_clock(memory.since)}."
    )
    return _alert(ctx, memory, finding, finding.headline, happened, False)


def overdue_backup(
    ctx: Context, memory: alert.Memory, now: float, trusted: bool
) -> tuple[str | None, float | None]:
    """What the alert says when no backup was made for two nights, or ``None`` (see the module),
    in fixed words with no path; and when the newest archive was written (``None``: none, or the
    directory cannot be read). ``trusted``: the memory can be written, so ``Memory.watching`` may
    keep the watch silent."""
    directory = _archives.backup_dir(ctx.env)
    unreadable = dated_ahead = False
    try:
        memory.ahead = _archives.seen_ahead(directory, now, memory.ahead)
        newest = _archives.newest(directory, now, memory.ahead)
        dated_ahead = newest is None and _archives.newest(directory, math.inf) is not None
    except FileNotFoundError:
        newest = None
    except OSError:
        newest, unreadable = None, True
    written = newest[1] if newest is not None else None
    if not trusted and written is None:
        # How long the watch has looked is not known: the archive's age alone decides.
        return None, written
    since = written if written is not None else float("-inf")
    if trusted and memory.watching is not None:
        since = max(since, memory.watching)
    if now - since <= BACKUP_MAX_AGE:
        return None, written
    if written is not None:
        hours = int((now - written) // 3600)
        return (
            f"The newest backup archive is {hours} hours old: no backup was made for two nights. "
            "The nightly backup did not run or did not finish, and said nothing that arrived."
        ), written
    if unreadable:
        return (
            "cave watch cannot read the backup directory (CAVE_BACKUP_DIR), so it cannot see "
            "whether a backup was made in two nights."
        ), written
    if dated_ahead:
        return (
            "Every backup archive was dated ahead of the server's clock, so none counts, and cave "
            "watch has looked for two nights: no backup was made. Check the server's clock."
        ), written
    return (
        "There is no backup archive, and cave watch has looked for two nights: the nightly backup "
        "did not run or did not finish, and said nothing that arrived."
    ), written


BACKUP_REPEATS = (
    "cave watch cannot write what it has sent, so this repeats every five minutes until a backup "
    "is made, and no all-clear follows."
)


def _watch_backups(
    ctx: Context, memory: alert.Memory, health: Health, now: float, unwritable: str | None
) -> None:
    """Alert once that no backup was made for two nights, and once when one is made again: only
    when an archive newer than the alert exists. A break that starts the measure afresh ends the
    overdue state without an archive; the alert then stays open, silent, until one is written.
    The memory is saved by the run's end, as for an incident."""
    overdue, written = overdue_backup(ctx, memory, now, trusted=unwritable is None)
    if overdue is None:
        made_since = (
            memory.backup_alerted is not None
            and written is not None
            and written > memory.backup_alerted
        )
        if made_since and unwritable is None:
            sent = _send(
                ctx, "a backup was made again", "A new backup archive was written.", health
            )
            if sent.delivered:
                memory.backup_alerted = None
        return
    if unwritable is not None:
        _send(ctx, "no backup for two nights", f"{overdue} {BACKUP_REPEATS}", health)
        return
    if memory.backup_alerted is not None:
        ctx.say("No backup for two nights: alerted already.")
        return
    sent = _send(ctx, "no backup for two nights", overdue, health)
    if sent.delivered:
        memory.backup_alerted = now


def _short_of_room(ctx: Context) -> tuple[bool, bool] | None:
    """Whether the disk of the state or of ``CAVE_BACKUP_DIR`` is short of room, and whether
    both have a quarter more than that again; ``None`` when it cannot be judged (no record of
    ``cave backup``, or no disk could be asked)."""
    record = retention.read_record(ctx.paths)
    if record is None or record.state_size is None:
        return None
    limit = 2 * record.state_size + SPACE_SPARE
    free = []
    for path in (ctx.paths.data, _archives.backup_dir(ctx.env)):
        try:
            free.append(_server.free_bytes(path))
        except OSError:
            continue
    if not free:
        return None
    return min(free) < limit, min(free) >= limit * 5 // 4


def _watch_space(
    ctx: Context,
    memory: alert.Memory,
    health: Health,
    now: float,
    unwritable: str | None,
    watched: bool,
) -> None:
    """Alert once that a disk has been short of room for an hour without a break, and once when
    there is a quarter more again (work package 78, V11). Fixed words: no path and no size."""
    found = _short_of_room(ctx)
    if found is None:
        memory.space_low = None
        return
    short, plenty = found
    if not short:
        memory.space_low = None
    elif memory.space_low is None or not watched:
        memory.space_low = now
    lasted = memory.space_low is not None and now - memory.space_low >= SPACE_FOR - TOLERANCE
    _condition(
        ctx,
        memory,
        "space_alerted",
        (
            "the server's disk is short of room",
            "The disk of the state or of the backup directory has had less free than twice the "
            "state's size and 1 GB for an hour: a backup or an update may soon find no room.",
        )
        # Without a memory the hour cannot be counted: at once, at every run.
        if short and (lasted or unwritable is not None)
        else None,
        lambda alerted: plenty,
        ("the server's disk has room again", "The server's disk has room again."),
        health,
        now,
        unwritable,
    )


OS_REPEATS = (
    "cave watch cannot write what it has sent, so this repeats every five minutes while it lasts, "
    "and no all-clear follows."
)


def _watch_os_updates(
    ctx: Context, memory: alert.Memory, health: Health, now: float, unwritable: str | None
) -> None:
    """Alert once that a reboot has been pending for three days, and once that the operating
    system's updates are off or have not run for three days; and once each when that is over (see
    the module). Says one line about them where they are watched, nothing elsewhere. Whatever goes
    wrong is said and alerts nothing more: the watch's other work goes on."""
    try:
        _os_updates_run(ctx, memory, health, now, unwritable)
    except Exception as error:  # never at the expense of the stack's and the backups' watch
        ctx.warn(f"The operating system's updates could not be looked at: {error!r}.")


def _os_updates_run(
    ctx: Context, memory: alert.Memory, health: Health, now: float, unwritable: str | None
) -> None:
    found = os_updates.look(ctx)
    if not found.applies:
        return
    ctx.say(f"OS updates: {os_updates.describe(found, now)}.")
    due = os_updates.stuck(found, now, memory.os_watching if unwritable is None else None)
    _condition(
        ctx,
        memory,
        "reboot_alerted",
        due.reboot,
        lambda alerted: os_updates.reboot_made(found, alerted),
        ("the pending reboot was made", "No reboot is pending any more."),
        health,
        now,
        unwritable,
    )
    _condition(
        ctx,
        memory,
        "os_updates_alerted",
        due.updates,
        lambda alerted: os_updates.updates_run_again(found, alerted),
        ("OS updates run again", "unattended-upgrades has finished a run again."),
        health,
        now,
        unwritable,
    )


def _condition(
    ctx: Context,
    memory: alert.Memory,
    field: str,
    due: tuple[str, str] | None,
    over: Callable[[float], bool],
    all_clear: tuple[str, str],
    health: Health,
    now: float,
    unwritable: str | None,
) -> None:
    """One condition that is alerted once and cleared once: ``due`` is its alert (headline and
    text) or ``None``, ``over`` says whether what was alerted at a time is over, and
    ``memory.<field>`` is when its alert was delivered. An alert that is over gets its all-clear
    first, so that the same condition met anew is alerted anew."""
    alerted: float | None = getattr(memory, field)
    if (
        alerted is not None
        and unwritable is None
        and over(alerted)
        and _send(ctx, *all_clear, health).delivered
    ):
        setattr(memory, field, None)
        alerted = None
    if due is None:
        return
    headline, happened = due
    if unwritable is not None:
        _send(ctx, headline, f"{happened} {OS_REPEATS}", health)
        return
    if alerted is not None:
        ctx.say(f"{headline[:1].upper()}{headline[1:]}: alerted already.")
        return
    if _send(ctx, headline, happened, health).delivered:
        setattr(memory, field, now)


def _watch_update(
    ctx: Context, memory: alert.Memory, health: Health, now: float, unwritable: str | None
) -> None:
    """Alert once that an update waits for a service to start or for its owner, unless its own
    alert arrived, and once when it does not any more. Apart from the stack's incident: neither
    hides the other."""
    record = state.load(ctx)
    due = None
    if state.waited_for(ctx, record):
        due = (
            "a service did not start again after an update",
            "An update did not go through, and the state and the release from before it are back, "
            "but something that ran before does not start. The nightly update tries again. "
            "`./cave status` says what is not running.",
        )
    elif state.at_rest(ctx, record):
        due = (
            "an update waits for your decision",
            "An update did not go through, and the state from before it could not be put back. "
            "What runs is in order and stays. `sudo ./cave update --back` says what you can "
            "choose.",
        )
    ended = ("the update does not wait any more", "What an update had left open is done.")
    _condition(
        ctx, memory, "update_alerted", due, lambda _: due is None, ended, health, now, unwritable
    )


def _watch_host_files(
    ctx: Context, memory: alert.Memory, health: Health, now: float, unwritable: str | None
) -> None:
    """Alert once that installed units or scripts differ from the checkout's, and once when they
    do not (see the module). Whatever goes wrong is said and alerts nothing more."""
    try:
        found = host_files.look(ctx)
        if not found.applies:
            return
        ctx.say(f"Host files: {host_files.describe(found)}")
        due = (
            (
                "installed units or scripts differ from the checkout's",
                f"{len(found.differ)} of the installed units and scripts differ from the "
                f"checkout's: {', '.join(found.differ[: host_files.SHOWN])}"
                + (
                    f" and {len(found.differ) - host_files.SHOWN} more"
                    if len(found.differ) > host_files.SHOWN
                    else ""
                )
                + f". An update changes the checkout and nothing on the host. "
                f"`{host_files.PROVISION}` installs the checkout's; a timer you disabled stays "
                "disabled.",
            )
            if found.differ
            else None
        )
        _condition(
            ctx,
            memory,
            "host_alerted",
            due,
            lambda alerted: not found.differ and found.unknown is None,
            (
                "the host's files are the checkout's again",
                "The installed units and scripts are the checkout's.",
            ),
            health,
            now,
            unwritable,
        )
    except Exception as error:  # never at the expense of the stack's and the backups' watch
        ctx.warn(f"The host's files could not be compared: {error!r}.")


def _watch_releases(
    ctx: Context, memory: alert.Memory, health: Health, now: float, unwritable: str | None
) -> None:
    """Alert once that a newer release has waited for three days, and once that nobody has looked
    for one for three days; and once each when that is over (see the module). Whatever goes wrong
    is said and alerts nothing more; a checkout that Git cannot read keeps the release check from
    finishing too, which the second alert tells."""
    since = memory.release_watching if unwritable is None else None
    try:
        _look_for_releases(ctx, memory, health, now, unwritable, since)
    except Exception as error:  # never at the expense of the stack's and the backups' watch
        ctx.warn(f"When a release was last looked for could not be judged: {error!r}.")
    try:
        _waiting_release(ctx, memory, health, now, unwritable, since)
    except Exception as error:
        ctx.warn(f"Whether a newer release waits could not be found out: {error!r}.")


def _waited(times: tuple[float | None, ...], now: float) -> bool:
    """Whether the latest of ``times`` is more than ``RELEASE_WAITS`` ago; not when there is
    none."""
    known = [at for at in times if at is not None]
    return bool(known) and now - max(known) > RELEASE_WAITS


def _look_for_releases(
    ctx: Context,
    memory: alert.Memory,
    health: Health,
    now: float,
    unwritable: str | None,
    since: float | None,
) -> None:
    looked = button.last_checked_at(ctx.paths, now)
    overdue = _waited((looked, since), now)
    _condition(
        ctx,
        memory,
        "release_check_alerted",
        (
            "no look for a new release for 3 days",
            "This server has not been able to look for a new release for more than three days: "
            "GitHub did not answer, or the timers do not run. A newer release would not be known "
            "here.",
        )
        if overdue
        else None,
        lambda alerted: looked is not None and looked > alerted,
        ("new releases are looked for again", "This server has looked for a new release again."),
        health,
        now,
        unwritable,
    )


def _waiting_release(
    ctx: Context,
    memory: alert.Memory,
    health: Health,
    now: float,
    unwritable: str | None,
    since: float | None,
) -> None:
    git = functools.partial(_server.git, timeout=GIT_TIMEOUT)
    installed = button.installed_release(ctx, git)
    newer = button.newer_on_main(ctx, git, installed)
    passed_over = state.passed_over(state.load(ctx))
    waiting = [version for version in newer if version.tag not in passed_over]
    if newer:
        ctx.say(
            f"Releases: {(waiting or newer)[0]} is newer than the installed "
            f"{installed or 'checkout'}{'' if waiting else ', and passed over'}."
        )
    else:
        ctx.say("Releases: no newer one is known here.")
    if button.auto_updates_off(ctx.env):  # the owner installs, when it suits
        memory.releases_waiting, memory.release_alerted = {}, None
        return
    seen = memory.releases_waiting
    memory.releases_waiting = {version.tag: seen.get(version.tag, now) for version in waiting}
    longest = min(memory.releases_waiting.values(), default=None)
    overdue = longest is not None and _waited((longest, since), now)
    _condition(
        ctx,
        memory,
        "release_alerted",
        (
            "a newer release has waited for 3 days",
            "A newer release has been waiting on this server for more than three days, and the "
            "nightly update has not installed it: it was postponed, refused by a check or "
            "failed, or it does not run. `./cave status` shows the last result.",
        )
        if overdue
        else None,
        lambda alerted: not waiting,
        (
            "no newer release waits any more",
            "No release waits on this server to be installed.",
        ),
        health,
        now,
        unwritable,
    )


def _watch_offsite(
    ctx: Context,
    memory: alert.Memory,
    health: Health,
    now: float,
    unwritable: str | None,
    afresh: bool,
) -> None:
    """The backup outside the home: not run for three nights, not tested for 40 days (see the
    module). Without ``CAVE_OFFSITE_TO`` nothing is looked at and what was alerted is forgotten."""
    if not offsite.configured(ctx.env):
        memory.offsite_watching = None
        memory.offsite_run_alerted = memory.offsite_test_alerted = None
        return
    if memory.offsite_watching is None or afresh:
        memory.offsite_watching = now
    try:
        _offsite_conditions(ctx, memory, health, now, unwritable)
    except Exception as error:  # never at the expense of the stack's watch
        ctx.warn(f"The backup outside the home could not be looked at: {error!r}.")


def _offsite_conditions(
    ctx: Context, memory: alert.Memory, health: Health, now: float, unwritable: str | None
) -> None:
    record = offsite.read_summary(ctx.paths) or offsite.Summary()
    trusted = unwritable is None
    since = memory.offsite_watching if trusted else None

    def believed(value: float | None) -> float | None:
        # A time ahead of the clock is a wrong clock's: it would never be overdue, and it would
        # end every alert again.
        return value if value is not None and value <= now + offsite.FUTURE else None

    last_run, passed_at = believed(record.last_run), believed(record.passed_at)

    def overdue(last: float | None, limit: float) -> bool:
        start = max((value for value in (last, since) if value is not None), default=None)
        return start is not None and now - start > limit

    _condition(
        ctx,
        memory,
        "offsite_run_alerted",
        (
            "the backup outside the home does not run",
            "`cave offsite` has not finished a run for three nights: nothing new leaves the home. "
            "`journalctl -u cave-offsite.service` says why.",
        )
        if overdue(last_run, OFFSITE_NOT_RUN)
        else None,
        lambda alerted: last_run is not None and last_run > alerted,
        ("the backup outside the home runs again", "`cave offsite` has run again."),
        health,
        now,
        unwritable,
    )
    _condition(
        ctx,
        memory,
        "offsite_test_alerted",
        (
            "no test of the backup outside the home for 40 days",
            "No test of the copy outside the home has succeeded for 40 days: it is not shown "
            "that it can be read back. `sudo ./cave offsite --check` tests it now.",
        )
        if overdue(passed_at, OFFSITE_NOT_TESTED)
        else None,
        lambda alerted: passed_at is not None and passed_at > alerted,
        (
            "the backup outside the home was tested again",
            "A test of the copy outside the home has succeeded.",
        ),
        health,
        now,
        unwritable,
    )


REPEATS = (
    "cave watch cannot write what it has sent (a full disk, or CAVE_DATA/.cave not writable by "
    "the service user), so this repeats every five minutes while the incident lasts, and no "
    "all-clear follows: the repeats stop when the stack is healthy again."
)


def _alert(
    ctx: Context,
    memory: alert.Memory,
    finding: Finding,
    headline: str,
    happened: str,
    closes: bool,
    unwritable: str | None = None,
) -> int:
    """Send an alert (``closes``: the all-clear) and remember it; with ``unwritable`` (the memory
    cannot be written, which ``run`` found out first) the alert says that it repeats."""
    if unwritable is not None:
        happened = f"{happened} {REPEATS}"
    sent = _send(ctx, headline, happened, finding.health)
    if sent.delivered:
        memory.alerted, memory.what = (None, None) if closes else (ctx.wall(), headline)
    if unwritable is not None:
        _say_unwritable(ctx, unwritable)
        return 1
    return _save(ctx, memory, sent.delivered)


def _done(ctx: Context, memory: alert.Memory, unwritable: str | None) -> int:
    """The end of a run that sent nothing: save what changed, or say that it cannot be."""
    if unwritable is not None:
        _say_unwritable(ctx, unwritable)
        return 1
    return _save(ctx, memory)


def _drop_a_stale_record(ctx: Context, finding: Finding, now: float) -> None:
    """Containers run an interval after the stack was stopped on purpose: the stop did not happen
    (Docker failed under `cave down`), or the stack was started without `cave`."""
    record = stopped(ctx.paths)
    if record is None or not finding.health.running:
        return
    at = record.at or 0.0
    if not ahead_of_clock(at, now) and now - at <= INTERVAL:
        return
    try:
        clear_stopped(ctx.paths, now)
    except OSError as error:
        ctx.warn(f"The record of a stack stopped on purpose could not be removed: {error}.")


def _send(ctx: Context, headline: str, happened: str, health: Health) -> alert.Sent:
    title, body = alert.compose(f"cave {COMMAND}", headline, happened, health.state())
    sent = alert.send(ctx, title, body)
    if sent.delivered:
        ctx.say(f"Alert sent: {headline}.")
    else:
        ctx.warn(
            f"The alert ({headline}) could not be sent: {sent.error}. The next run tries again."
        )
    return sent


def _try_save(ctx: Context, memory: alert.Memory, alert_changed: bool = False) -> str | None:
    """Write the memory; what went wrong, or ``None``. Unless this run changed what was alerted,
    an alert a command marked meanwhile is kept (``alert.save_memory``)."""
    try:
        alert.save_memory(ctx.paths, memory, keep_marked=None if alert_changed else ctx.wall())
    except OSError as error:
        return str(error)
    return None


def _say_unwritable(ctx: Context, error: str) -> None:
    message = (
        f"cave watch cannot remember what it has alerted ({error}): until the memory can be "
        "written it alerts an incident at once and at every run, and sends no all-clear."
    )
    ctx.warn(message)
    ctx.journal(message)


def _save(ctx: Context, memory: alert.Memory, alert_changed: bool = False) -> int:
    error = _try_save(ctx, memory, alert_changed)
    if error is not None:
        _say_unwritable(ctx, error)
        return 1
    return 0
