"""``cave update``: install the newest release, and roll back if it is not healthy.

Concept section 9, in this order, holding the lock of section 4.5:

1. Fetch the tags and find a release newer than the installed one, skipping one that failed
   before unless ``--force``, and never past one that must not be jumped over
   (``_releases.STEPS_FILE``), which is installed first, alone.
2. **Before anything is touched:** Docker must say what runs, and the stack must not be stopped on
   purpose; the checkout must have no local changes; there must be room for the snapshot. The new
   release is exported into ``CAVE_DATA/.cave/ops/tmp/release``, its images are pulled, and the
   Home Assistant configuration, the applied ``heating.yaml`` and the applied copy of every
   optional file the home has (``integrations.ROWS``) are validated by that release in its
   image; Home Assistant's own check on a copy of the state, never on the live ``/config``
   (``_update_precheck``).
   A failure here costs no downtime. Last, ``_update_plan`` finds out, by content, which
   services run anything the release changes.
   An installed release that is not healthy (``Health.heating``: something the heating needs is
   wrong) does not hold a newer one back, which may be what repairs it: the whole stack is then
   restarted, with the same checks, snapshot and way back.
3. **The switch:** stop what has to restart, snapshot the state it writes, check out the
   release, start what was stopped, wait for healthy. What has to restart is the whole stack, as
   before work package 47, when every service or anything outside the services changes; some
   services, whose state entries alone the snapshot copies while the others keep running; or
   none, when no service runs anything the release changes: then nothing is stopped, no snapshot
   is taken (with the services writing, it could not be consistent, and nothing it would keep
   is changed by the switch), and the switch is the checkout and a look at the health. Healthy
   enough is ``Health.blocking``: nothing the heating needs is wrong, and no other part is that
   was in order before; what was not in order before may stay so, and the message tells it.
4. **On failure:** stop the whole stack, put back the snapshot (if one was taken) and the
   previous release, start, wait for healthy. If even that is not healthy, the previous release
   is left running and the message says so. After an attempt to repair, the stack ends as it was:
   the release is remembered as failed over one that is not healthy (``_releases.OVER_UNHEALTHY``),
   so that it and the ones before it are not tried every night, and is forgotten again once the
   installed release is healthy.
5. **After an install,** once it is recorded: the new release's generator makes the heating
   dashboard and the lamps', cameras' and TV's automations from the applied copies, and Home
   Assistant reloads its automations when those changed (``_update_dashboard``). That changes no
   outcome; a failure is notified once per release. ``--recover`` and a run that finds nothing to
   install make a dashboard and automations that are owed (a regeneration or reload cut off or
   failed, a restore).

Every step that changes something is announced in ``CAVE_DATA/.cave/ops/update.json`` first, so
that a run after a kill or a power cut (``cave update --recover``, which systemd runs at boot and
after the update service stops) finishes the job: an update interrupted before the snapshot was
complete starts the previous release again; one interrupted later is rolled back.

Every run that holds the lock also writes the release file for Home Assistant (concept section 4.6,
``_update_button``): when it starts, at each stage (``checking``, ``preparing``, ``switching``,
``starting``, ``rolling-back``), at each step of ``preparing``, with how far it is
(``_update_progress``), and at its end. A write that fails is a warning and changes nothing else.
Run as root, every run first puts the two directories of section 4.6 right, renews the release
check's timer when it is still an earlier release's and no switch or restore is left to finish
(``--recover`` after the update that brings the new one included), and says, once per installed
release, when the Install button is not set up.

Two modes serve Home Assistant:

``--check``
    The release check, as the service user (``cave-release-check.service``): fetch the tags,
    choose as an update would, write the release file. It installs, stops and removes nothing,
    sends no notification, holds the lock as "release check" for at most ``CHECK_LIMIT`` seconds
    and writes nothing on a half-done state. Exit status 0 checked, 1 failed, 75 the lock was
    taken, 76 an interrupted update or an unfinished restore comes first.
``--request``
    Started by ``cave-update-request.path`` as root: take ``request.json`` and check it
    (``_update_button``); a check starts ``cave-release-check.service``, an install waits for the
    lock and installs exactly the requested release if it is the one an update would choose now,
    whatever ``CAVE_AUTO_UPDATE`` says. ``last-request.json`` says what became of it. The run
    holds ``request-run.lock`` for its whole life; ``--recover`` ends as ``interrupted`` a last
    request still under way while no run holds that lock.

One mode is the owner's:

``--back``
    Go back to the release the installed one came from, as the record says (``previous``), with
    its images, which ``_images`` keeps. Without ``--state`` it only says what it would do and
    what the choice about the state means, and changes nothing. With ``--state keep`` today's
    state stays, once the older release has checked it as an update's would be; with ``--state
    snapshot`` the state from before the update is put back, from the snapshot of it. It is a
    switch like an update's: the whole stack stops, a snapshot of today's state is taken, and
    when the older release is not healthy, everything is put back. Afterwards the release it came
    from, and those between, are recorded as failed, so that no nightly run brings them back.
    While an update waits for its owner (``state.ASKED``) it is that decision instead: ``keep``
    ends the update with today's state, ``snapshot`` puts back the one from before it.

docs/operations.md explains every outcome to the owner. Exit status: 0 installed or nothing to
do; 1 not updated, the previous release runs as before; 2 the release failed and was rolled
back, the previous release runs healthy (or as it did, if it was not before); 3 the previous
release could not be brought back healthy, or nothing runs: act now.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import os
import re
import signal
import tarfile
from collections.abc import Callable, Collection, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from types import FrameType
from typing import Any

from .. import alert, integrations, logins, nofollow, radio, starting
from ..container import run_in_homeassistant
from ..context import Context
from ..errors import CaveError, worded
from ..ha import read_token
from ..health import NOT_FOR_THE_HEATING, Health, check_health, wait_healthy
from ..heating import validation_result
from ..lock import CHECK_NAME, Lock, LockBusy, holder_text, holder_words
from ..notify import INSTALLED_WAITS, can_wait, notify
from ..paths import CONTAINER_CONFIG
from ..pull import pull
from ..records import clear_stopped, stopped
from ..runner import Result
from ..runner import tail as _tail
from ..signals import handled, outlives_the_terminal
from ..texts import Text, join, msg, when, word
from . import _databases, _images, _releases, _server
from . import _update_button as button
from . import _update_dashboard as dashboard
from . import _update_plan as planning
from . import _update_precheck as precheck
from . import _update_progress as progress
from . import _update_state as state
from ._common import require_initialised

# Before the checkout can change under this process (see `load_validators`).
integrations.load_validators()

HELP = "Install the newest release: validate it first, then switch with a snapshot and roll back"

TITLE = msg("title.update")
UPDATE_PROJECT = "cave-update"
"""The Compose project of the one-off checks with the exported release; never the home's."""

OK, NOT_UPDATED, ROLLED_BACK, BROKEN = 0, 1, 2, 3

WARNINGS = {
    "rolled-back": (
        "update rolled back",
        "A new release failed and was rolled back: the previous release runs again, with the "
        "state from before the update.",
    ),
    "not-repaired": (
        "an update did not repair the stack",
        "The installed release was not healthy. Another one was tried, was not healthy either, and "
        "was rolled back: the stack is as it was before, not healthy.",
    ),
    "broken": (
        "update failed, act now",
        "A new release failed, and the way back did not end with the previous release running "
        "and healthy, or it was not clean.",
    ),
    "start-finished": (
        "restored stack not healthy",
        "A restore had been cut off before it started the stack. The stack was started now, and "
        "it is not healthy.",
    ),
    "start-owed": (
        "restored stack not started",
        "A restore had been cut off before it started the stack, and it could not be started now.",
    ),
}
"""What the alert says (``alert.warn_owner``) for each outcome that ends with exit status 2 or 3:
fixed words, never the message itself."""

FETCH_TIMEOUT = 300.0
CHECK_FETCH_TIMEOUT = 60.0
CHECK_LIMIT = 90
"""Seconds after which the release check ends itself, whatever it is doing (an alarm)."""
CHECKED, CHECK_FAILED, CHECK_BUSY, CHECK_UNFINISHED = 0, 1, 75, 76
INSTALL_WAIT = 1800.0
"""How long an install requested from Home Assistant waits for the lock."""
UNCOUNTED = frozenset({"not-the-request"})
"""The outcomes of an install request's update that changed nothing and pulled nothing: the
release was no longer the one to choose once the tags were fetched (a newer one, installed
already, failed meanwhile or withdrawn). Such a request does not count for ``INSTALL_SPACING``:
pressing Install for the release offered now works at once. (One whose wait for the lock ran out
needs nothing of the kind: ``INSTALL_WAIT`` is longer than the spacing, so it was accepted long
enough ago.) Every other outcome counts, a failed fetch included, so that a request repeated by
a forged file fetches at most once every 5 minutes; one that changed nothing fetched once, for a
release that had appeared, and ``judge_release`` refuses its release from then on without
fetching."""
HELD_AT_MOST = 3 * 86400.0
"""How long held thermostats postpone the update. A hold lasts four hours at most (``HOLD_MAX`` of
``device_check.py``), so one found at every look for days is not a check that is waited for."""
HELD_BREAK = 30 * 3600.0
"""Two looks further apart than this (a night without a run) do not make one postponement."""
LOCK_POLL = 5.0
REQUEST_RUN_WAIT = 2.0
"""Seconds a request run tries for ``request-run.lock``: ``--recover`` holds it for an instant."""
CHECK_UNIT_TIMEOUT = 150.0
"""How long the request service waits for ``cave-release-check.service``, whose own backstop is
two minutes."""
PULL_TIMEOUT = 3600.0
"""Seconds for the pull of a release's images: all its tries and the waits between them
(``pull.pull``), as long as a single pull had before they were tried again."""
DOWN_TIMEOUT = 300.0
UP_TIMEOUT = 900.0
STOPPING = 15.0
"""Seconds until Docker has finished a stop whose command was cut off: it kills after ten."""
SETTLE = 120.0
"""How long a stack that is not healthy gets before a newer release is installed over it: a Home
Assistant that has just started needs no repair."""
HEALTH_POLL = 2.0
"""Seconds between two looks at the stack while a switch waits for it to become healthy: Home
Assistant's own check probes every 5 seconds while it starts (compose.yaml)."""
RECOVER_WAIT = 4 * 3600.0
"""How long ``--recover`` waits for the lock (a backup may hold it at boot)."""
DISK_MARGIN = 256 * 1024 * 1024
RECORDER_DIR = "recorder"
"""``CAVE_DATA/.cave/ops/recorder``, root's alone: where the recorder's database is looked at."""
SCHEMA_KNOWN = (
    "from homeassistant.components.recorder.db_schema import SCHEMA_VERSION; print(SCHEMA_VERSION)"
)
"""Run in a release's image: the newest schema of the recorder's database that it reads."""
OPERATIONS = "docs/operations.md"
HOME_ASSISTANT = "homeassistant"
DOCKER_TIMEOUT = 120.0
COULD_NOT_RUN = {
    124: msg("check.timeout"),
    125: msg("check.docker"),
    126: msg("check.not_executable"),
    127: msg("check.not_found"),
}


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--force", action="store_true", help="also install the newest release if it failed before"
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--auto",
        action="store_true",
        help="started by the timer: install nothing when CAVE_AUTO_UPDATE=0, only tell Home "
        "Assistant what is installed (an interrupted update is still finished)",
    )
    modes.add_argument(
        "--recover",
        action="store_true",
        help="only finish an interrupted update or request (systemd runs this at boot and after "
        "every update and request)",
    )
    modes.add_argument(
        "--check",
        action="store_true",
        help="the release check: fetch the release tags and tell Home Assistant what an update "
        "would install; installs nothing (cave-release-check.service, as the service user)",
    )
    modes.add_argument(
        "--request",
        action="store_true",
        help="take the request Home Assistant left and carry it out "
        "(cave-update-request.service, as root)",
    )
    modes.add_argument(
        "--back",
        action="store_true",
        help="go back to the release before the installed one; without --state only say what that "
        "means and change nothing",
    )
    parser.add_argument(
        "--state",
        choices=("keep", "snapshot"),
        help="with --back: keep today's state, or put back the snapshot of the state from before "
        "the installed release, or before an update that waits for your decision",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=900.0,
        metavar="SECONDS",
        help="how long a started release may take to become healthy (default 900)",
    )


# The validator's own words for a file it could not open (cave_heating/schema.py, read_file):
# "The file <path> does not exist." and "The file <path> cannot be read: [Errno ...]". A file
# that opens but is not UTF-8 is also "cannot be read", but without "[Errno": that is a problem
# of the file itself, a rejection.
_FILE_NOT_THERE = re.compile(
    r"^the file \S+ (does not exist\.?$|cannot be read: \[Errno )", re.MULTILINE | re.IGNORECASE
)


def could_not_run(result: Result, what: str) -> Text | None:
    """Why a check in the new image did not run at all, or ``None`` when it ran and rejected.

    The validator and Home Assistant's ``check_config`` exit with 1 for a file they reject and
    write no traceback. Anything else (124 a timeout, 125-127 Docker or the command, 2 the
    validator called wrongly, a traceback, a missing module) says nothing about the file.
    """
    output = result.output
    if "No module named" in output:
        return msg("check.no_module", what=word("what", what))
    if result.returncode == 1 and _FILE_NOT_THERE.search(output):
        # The validator exits 1 also when it cannot find or read the file it was given: then it
        # judged nothing, and the owner must not be told to edit the file.
        return msg("check.file_unread", what=word("what", what))
    if result.returncode == 1 and "Traceback" not in output:
        return None
    return COULD_NOT_RUN.get(result.returncode, msg("check.status", status=result.returncode))


@contextmanager
def _terminate_as_exit() -> Iterator[None]:
    """Turn SIGTERM (``systemctl stop``, shutdown) into ``SystemExit``, so that a switch in
    progress is rolled back instead of leaving the stack stopped."""

    def handler(signum: int, frame: FrameType | None) -> None:
        raise SystemExit(128 + signum)

    with handled((signal.SIGTERM,), handler):
        yield


@contextmanager
def _shielded() -> Iterator[None]:
    """Ignore Ctrl-C and SIGTERM while the way back runs: interrupting it would leave the stack
    stopped. (SIGHUP is ignored in the whole command, ``outlives_the_terminal``.) systemd's
    TimeoutStopSec still ends it by SIGKILL, and ExecStopPost then repeats it."""
    with handled((signal.SIGINT, signal.SIGTERM), signal.SIG_IGN):
        yield


def runs_as_root() -> bool:
    return os.geteuid() == 0


def warn_of_other_home_assistant_login(ctx: Context) -> None:
    """Warn, and notify, when ``CAVE_MQTT_USER`` is not the login the broker's access control list
    gives Home Assistant's topics to: the stack would come up healthy and Home Assistant would
    receive none. The update goes on; the message names the variable and its value, no password."""
    problem = logins.home_assistant_user_problem(ctx.env)
    if problem is None:
        return
    ctx.warn(problem)
    notify(ctx, TITLE, problem)


def ensure_broker_logins(ctx: Context) -> None:
    """As root, before anything of a release is looked at: the broker has a login for every
    client (``logins``), whatever this run goes on to do. This is the first code of a release
    that has the logins to run on a server: the update that installed it ran the code before.

    It holds the lock of concept section 4.5 while it does, as ``update`` itself does, so that no
    other command (an update, a restore, ``apply``) runs beside it and two runs never generate a
    password each. It waits for the lock as long as a command of the update's own does (lock.py);
    while another command holds it, nothing is done and the next run does it. Released before the
    run goes on: the release check holds the lock under a name of its own, and a request run
    takes it only when it installs.

    Root alone can write the password file once the broker's container owns it. A failure is a
    warning and never stops the update.
    """
    if not runs_as_root():
        return
    warn_of_other_home_assistant_login(ctx)
    lock = ctx.lock("update")
    try:
        lock.acquire()
    except LockBusy as busy:
        ctx.say(f"The broker's logins were not checked: {busy}. The next run of update does it.")
        return
    try:
        changes = logins.ensure(ctx.paths, ctx.env)
    except (CaveError, OSError) as error:
        ctx.warn(f"The broker's logins were not completed: {error}")
        return
    finally:
        lock.release()
    for change in changes:
        ctx.say(f"Broker logins: {change}.")


@outlives_the_terminal()
def run(ctx: Context, args: argparse.Namespace) -> int:
    require_initialised(ctx)
    if args.force and (args.check or args.request):
        raise CaveError("--force goes with neither --check nor --request. Nothing was changed.")
    if args.force and args.back:
        raise CaveError("--force does not go with --back. Nothing was changed.")
    if args.state is not None and not args.back:
        raise CaveError("--state goes with --back only. Nothing was changed.")
    ensure_broker_logins(ctx)
    if args.check:
        return run_check(ctx)
    _server.require_state_access(ctx, "update")
    if args.request:
        with _terminate_as_exit():
            return _RequestRun(ctx, args).run()
    found: button.ButtonState | None = None
    if args.recover:
        # Without the lock, as the request service does before it takes a request.
        found = prepare_button(ctx)
        end_interrupted_request(ctx)
    dashboard_only = False
    if args.recover and nothing_to_recover(ctx):
        # Without waiting for the lock: after every run of the update units (ExecStopPost) a
        # backup may hold it for an hour, and the unit would wait with it.
        if dashboard.owed(ctx) is None:
            ctx.say("No interrupted update: nothing to recover.")
            return OK
        # Only the heating dashboard is owed (_update_dashboard): it takes the lock as `apply`
        # does (two seconds against a holder, up to lock.CHECK_WAIT while the release check holds
        # it), and is left for the next run if it cannot.
        dashboard_only = True
    lock = ctx.lock("update")
    try:
        if args.recover and not dashboard_only:
            _wait_for_lock(ctx, lock)
        else:
            lock.acquire()
    except LockBusy as busy:
        if dashboard_only:
            ctx.say(
                "No interrupted update: nothing to recover. The heating dashboard is owed, and is "
                f"left for the next run: {busy}."
            )
            return OK
        message = msg("update.not_updated_busy", busy=busy.text)
        ctx.warn(message)
        notify(ctx, TITLE, message)
        return NOT_UPDATED
    kind = "recover" if args.recover else "nightly" if args.auto else "manual"
    try:
        with _terminate_as_exit():
            if found is None:
                found = prepare_button(ctx)
            update = _Update(ctx, args, kind=kind, button_state=found)
            try:
                status = update.run()
            finally:
                update.tell(None)
            tell_about_button(ctx, found, update.offered)
        # After a way back, and before one that was only asked about, every image stays.
        if not (args.recover or args.back or (args.auto and button.auto_updates_off(ctx.env))):
            _remove_old_images(ctx)
        return status
    finally:
        lock.release()


def nothing_to_recover(ctx: Context) -> bool:
    """No update in flight and no restore marker: ``--recover`` has nothing to finish. Read without
    the lock; a command that starts a switch later finishes it itself."""
    if (_server.ops_dir(ctx) / _server.RESTORE_MARKER).exists():
        return False
    record = state.load(ctx)
    return record.switch is None and not record.problem


INTERRUPTED = {
    "install": (
        "The request service was stopped before it ended (killed, or a power cut). `cave update "
        "--recover` finishes whatever it had begun; press Install again if the release is still "
        "offered."
    ),
    "check": "The request service was stopped before the check ended (killed, or a power cut).",
}
"""The message of a last request that ``--recover`` finds ``accepted`` or ``checking``."""


def end_interrupted_request(ctx: Context) -> None:
    """``--recover`` (after every request run, and at boot): a last request still ``accepted`` or
    ``checking`` while no request run is alive was interrupted by a kill or a power cut. It ends
    ``interrupted``, so that Home Assistant neither waits for it nor refuses Install for hours.
    Never raises: the recovery does not depend on it."""
    try:
        with button.request_run(ctx, wait=0) as alone:
            if not alone:
                return
            last = button.read_status_file(ctx.paths, button.LAST_REQUEST_FILE)
            if last is None or last.get("outcome") not in ("accepted", "checking"):
                return
            message = INTERRUPTED["check" if last.get("kind") == "check" else "install"]
            now = button.iso(ctx.wall())
            last.update(outcome="interrupted", waiting=None, message=message, ended=now)
            last["written"] = now
            button.write_status_file(ctx.paths, button.LAST_REQUEST_FILE, last)
            ctx.say(f"The last request was interrupted: {message}")
            ctx.journal(f"{TITLE}: request {last.get('id')}: interrupted. {message}")
    except OSError as error:
        ctx.warn(f"Whether the last request was interrupted could not be found out: {error}.")


def _settled(ctx: Context) -> bool:
    """No switch in flight and no restore to finish (``nothing_to_recover``), so the release
    checked out is the one that stays. A unit renewed while a switch is unsettled would belong to
    a release that the recovery may then leave for the one before, whose button finds the renewed
    file out of date until ``provision-host.sh`` runs. The first run after the recovery renews it.
    ``False`` when the record cannot be read: the renewal waits for a run that can."""
    try:
        return nothing_to_recover(ctx)
    except Exception:  # the update reports an unreadable record itself
        return False


def prepare_button(ctx: Context) -> button.ButtonState:
    """Before a run's first write of the release file: as root, put the two directories right
    (concept section 4.6) and renew a unit file that an earlier release installed
    (``EARLIER_UNITS``); then find out whether the Install button is set up. Never raises: the
    update does not depend on the button."""
    button.make_directories(ctx)
    if _settled(ctx):
        button.renew_quietly(ctx)
    try:
        return button.button_state(ctx)
    except Exception as error:  # the update goes on, whatever this finds
        ctx.warn(f"Whether the Install button is set up could not be found out: {error}.")
        return button.ButtonState("missing", button.UNITS)


def tell_about_button(
    ctx: Context, found: button.ButtonState, offered: button.Offer | None
) -> None:
    """When the Install button is not set up, say so with the command that sets it up, in the
    output and the journal, and notify it once per installed release (concept section 4.6, the
    owner's decision 5). A notification, not an alert: the home works."""
    try:
        if not found.needs_provisioning:
            if found.ready and button.notified_release(ctx) is not None:
                button.remember_notified(ctx, None)
            return
        message = msg("button.not_set_up", problem=found.problem(), command=button.PROVISION)
        ctx.warn(message)
        release = (offered.installed if offered else None) or "no release"
        if button.notified_release(ctx) == release:
            ctx.journal(f"{TITLE}: {message}")
            return
        notify(ctx, TITLE, message)  # which writes the journal line too
        button.remember_notified(ctx, release)
    except OSError as error:
        ctx.warn(f"Whether the Install button was reported could not be recorded: {error}.")


class _CheckTooLong(BaseException):
    """The release check's alarm: it ran for ``CHECK_LIMIT`` seconds. No ``Exception``, like
    ``KeyboardInterrupt``: it can arrive anywhere, and what takes any error for an answer of its
    own (``_update_button.button_state``) must not take this one. ``run_check`` alone catches it."""


@contextmanager
def _alarm(seconds: int) -> Iterator[None]:
    """Raise ``_CheckTooLong`` in this process after ``seconds``, whatever it is doing."""

    def handler(signum: int, frame: FrameType | None) -> None:
        raise _CheckTooLong

    try:
        previous = signal.signal(signal.SIGALRM, handler)
    except ValueError:  # not the main thread
        yield
        return
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def run_check(ctx: Context) -> int:
    """``cave update --check``: the release check of concept section 4.6, as the service user.

    It does not wait for the lock: whoever holds it writes the release file anyway, and the next
    check comes within the hour. Holding it, it knows that no update runs, so it writes ``run``
    as ``null``."""
    lock = ctx.lock("update", name=CHECK_NAME, wait_for_check=False)
    holder = lock.try_acquire()
    if holder is not None:
        ctx.say(f"Release check skipped: {holder} holds the lock and tells Home Assistant itself.")
        return CHECK_BUSY
    try:
        with _alarm(CHECK_LIMIT):
            return _check_releases(ctx)
    except _CheckTooLong:
        ctx.warn(
            f"The release check ended itself after {CHECK_LIMIT} s; the release file is as the "
            "last run left it."
        )
        return CHECK_FAILED
    finally:
        lock.release()


def _check_releases(ctx: Context) -> int:
    pending = state.maintenance_pending(ctx) or _server.restore_start_owed(ctx)
    switch = state.load(ctx).switch
    if pending is None and switch is not None:
        pending = f"the way back from {switch.to_release} is not finished"
    if pending is not None:
        ctx.say(
            f"Release check: nothing was written, because {pending}. The run that finishes it "
            "writes the release file."
        )
        return CHECK_UNFINISHED
    record = state.load(ctx)
    fetched = _server.git(
        ctx,
        "fetch",
        "--prune",
        "--prune-tags",
        "--force",
        "--tags",
        "origin",
        timeout=CHECK_FETCH_TIMEOUT,
    )
    now = ctx.wall()
    if not fetched.ok:
        ctx.warn(f"Release check: could not fetch the releases: {_tail(fetched)}.")
    try:
        offered = button.offer(ctx, _server.git, still_failed(ctx, record.failed))
    except CaveError as error:
        ctx.warn(f"Release check: could not list the releases: {error}. Nothing was written.")
        return CHECK_FAILED
    try:
        button.create_directories(ctx.paths)
    except OSError as error:
        ctx.warn(f"Release check: the directories for Home Assistant could not be made: {error}.")
    document = button.release_document(
        offered,
        written=now,
        checked=button.iso(now) if fetched.ok else button.last_checked(ctx.paths),
        auto_update=not button.auto_updates_off(ctx.env),
        button=button.button_state(ctx),
        run=None,
    )
    try:
        button.write_status_file(ctx.paths, button.RELEASE_FILE, document)
    except OSError as error:
        ctx.warn(f"Release check: the release file could not be written: {error}.")
        return CHECK_FAILED
    ahead = button.tags_ahead(ctx, _server.git)
    if ahead:
        ctx.say(f"Release check: {button.left_out(ahead)}")
    if not fetched.ok:
        return CHECK_FAILED
    if offered.latest != offered.installed:
        ctx.say(f"Release check: {offered.latest} is available ({offered.installed} is installed).")
    else:
        ctx.say(
            f"Release check: no newer release ({offered.installed or 'no release'} is installed)."
        )
    return CHECKED


def still_failed(ctx: Context, failed: dict[str, Any]) -> dict[str, Any]:
    """``failed`` without the releases that failed while the installed one was not healthy, once it
    is: that said little about them, so each is worth another try, like any release."""
    over = {tag for tag, why in failed.items() if why.get("over") == _releases.OVER_UNHEALTHY}
    if not over or not check_health(ctx).heating:
        return failed
    return {tag: why for tag, why in failed.items() if tag not in over}


class _RequestRun:
    """``cave update --request``, as root: steps 1 to 6 of concept section 4.6. ``last`` is what
    ``last-request.json`` says, which this run writes; besides it only the recovery does, to end a
    request that was interrupted."""

    def __init__(self, ctx: Context, args: argparse.Namespace) -> None:
        self.ctx = ctx
        self.args = args
        self.last: dict[str, Any] = {}

    def run(self) -> int:
        with button.request_run(self.ctx, wait=REQUEST_RUN_WAIT) as alone:
            if not alone:
                raise CaveError(
                    "Another `cave update --request` is under way. Nothing was taken; it takes "
                    "the next request when it has ended."
                )
            return self.take()

    def take(self) -> int:
        ctx = self.ctx
        found = prepare_button(ctx)
        try:
            taken = button.take_request(ctx)
        except OSError as error:
            message = f"The request could not be taken: {error}. Nothing was done."
            ctx.warn(message)
            ctx.journal(f"{TITLE}: {message}")
            return NOT_UPDATED
        if taken is None:
            ctx.say("No request to take: nothing was done.")
            ctx.journal(f"{TITLE}: no request to take")
            return OK
        now = ctx.wall()
        self.last = {
            "format": button.FORMAT,
            "id": None,
            "kind": None,
            "release": None,
            "taken": button.iso(now),
            "waiting": None,
            "outcome": None,
            "message": "",
            "newer": None,
            "ended": None,
        }
        memory = button.load_memory(ctx)
        try:
            request = button.parse_request(taken, now, memory)
            if request.kind == "install":
                judge_release(ctx, request)
        except button.Refused as refused:
            self.remember(memory)
            # The rule in fixed words, never the content.
            message = f"Request refused: {refused.rule}. Nothing was done."
            self.write(
                id=refused.id,
                kind=refused.kind,
                release=refused.release,
                outcome="refused",
                message=message,
                ended=button.iso(now),
            )
            ctx.warn(message)
            ctx.journal(f"{TITLE}: {message}")
            return NOT_UPDATED
        self.last.update(id=request.id, kind=request.kind, release=request.release)
        who = f"Home Assistant user {request.user}" if request.user else "an automation (no user)"
        try:
            if request.kind == "check":
                return self.check(request, memory, who)
            return self.install(request, memory, found, who)
        except BaseException as error:
            if self.last.get("ended") is None:
                self.write(
                    outcome="failed" if request.kind == "check" else "not-updated",
                    waiting=None,
                    message=(
                        f"The request service ended before it was done ({type(error).__name__}: "
                        f"{error}). `journalctl -u {button.REQUEST_SERVICE}` says more."
                    ),
                    ended=button.iso(ctx.wall()),
                )
            raise

    def remember(self, memory: button.Memory) -> None:
        try:
            button.save_memory(self.ctx, memory)
        except OSError as error:
            self.ctx.warn(f"What the request service remembers could not be written: {error}.")

    def write(self, **changes: Any) -> None:
        self.last.update(changes)
        self.last["written"] = button.iso(self.ctx.wall())
        try:
            button.write_status_file(self.ctx.paths, button.LAST_REQUEST_FILE, self.last)
        except OSError as error:
            self.ctx.warn(f"The last request for Home Assistant could not be written: {error}.")

    # ------------------------------------------------------------------------------- a check
    def check(self, request: button.Request, memory: button.Memory, who: str) -> int:
        """Step 3: run the release check through its own unit, as the service user, and wait."""
        ctx = self.ctx
        self.remember(memory)
        self.write(outcome="checking")
        ctx.journal(f"{TITLE}: check request {request.id} from {who} accepted")
        started = ctx.runner.run(
            ["systemctl", "start", button.CHECK_SERVICE], timeout=CHECK_UNIT_TIMEOUT
        )
        shown = ctx.runner.run(
            ["systemctl", "show", button.CHECK_SERVICE, "--property=ExecMainStatus", "--value"],
            timeout=30.0,
        )
        status = shown.stdout.strip() if shown.ok else ""
        newer: bool | None = None
        if started.ok and status == str(CHECKED):
            current = button.read_status_file(ctx.paths, button.RELEASE_FILE) or {}
            latest = current.get("latest")
            newer = latest is not None and latest != current.get("installed")
            outcome = "checked"
            message = f"Checked: {latest} is available." if newer else "Checked: no newer release."
        elif started.ok and status in (str(CHECK_BUSY), str(CHECK_UNFINISHED)):
            outcome = "busy"
            message = (
                "Not checked: another command held the lock, or an interrupted update or an "
                "unfinished restore must be finished first. That run tells Home Assistant itself."
            )
        else:
            outcome = "failed"
            message = (
                f"The check failed ({button.CHECK_SERVICE}: exit status {status or 'unknown'}); "
                f"`journalctl -u {button.CHECK_SERVICE}` says why."
            )
        memory.check_ended = ctx.wall()
        self.remember(memory)
        self.write(outcome=outcome, newer=newer, message=message, ended=button.iso(ctx.wall()))
        ctx.journal(f"{TITLE}: check request {request.id}: {outcome}. {message}")
        (ctx.warn if outcome == "failed" else ctx.say)(message)
        return NOT_UPDATED if outcome == "failed" else OK

    # ----------------------------------------------------------------------------- an install
    def install(
        self,
        request: button.Request,
        memory: button.Memory,
        found: button.ButtonState,
        who: str,
    ) -> int:
        """Steps 4 to 6: wait for the lock at most ``INSTALL_WAIT``, then update to exactly the
        requested release if it is the one an update would choose now."""
        ctx = self.ctx
        release = str(request.release)
        counted = memory.install
        memory.install = ctx.wall()
        self.remember(memory)
        self.write(outcome="accepted", message=f"Accepted: installing {release}.")
        ctx.journal(f"{TITLE}: install request {request.id} for {release} from {who} accepted")
        lock = ctx.lock("update")
        deadline = ctx.monotonic() + INSTALL_WAIT
        while (holder := lock.try_acquire()) is not None:
            if ctx.monotonic() >= deadline:
                message = msg(
                    "update.lock_timeout",
                    holder=holder_text(holder),
                    minutes=INSTALL_WAIT / 60,
                    release=release,
                )
                ctx.warn(message)
                notify(ctx, TITLE, message)
                self.write(
                    outcome="not-updated",
                    waiting=None,
                    message=message,
                    ended=button.iso(ctx.wall()),
                )
                return NOT_UPDATED
            words = holder_words(holder)
            if words != self.last.get("waiting"):
                ctx.say(f"Waiting for {holder} to finish ...")
                self.write(waiting=words)
            ctx.sleep(LOCK_POLL)
        try:
            if self.last.get("waiting") is not None:
                self.write(waiting=None)
            update = _Update(
                ctx,
                self.args,
                kind="request",
                request_id=request.id,
                target=release,
                button_state=found,
            )
            try:
                status = update.run()
            finally:
                update.tell(None)
            tell_about_button(ctx, found, update.offered)
            if update.outcome in UNCOUNTED:
                self.uncount(memory, counted)
            said = update.message
            if not update.judged:
                said += (
                    f" The request for {release} was not carried out and is not tried again: "
                    "press Install again."
                )
            self.write(
                outcome=request_outcome(update, status),
                message=said,
                ended=button.iso(ctx.wall()),
            )
            _remove_old_images(ctx)
            return status
        finally:
            lock.release()

    def uncount(self, memory: button.Memory, counted: float | None) -> None:
        """The install ended with nothing changed (``UNCOUNTED``): it does not count for the
        spacing of installs, which goes back to the last install that did."""
        memory.install = counted
        self.remember(memory)
        self.ctx.journal(
            f"{TITLE}: the install request changed nothing and does not count for the "
            f"{button.INSTALL_SPACING / 60:.0f} minutes between installs"
        )


def judge_release(ctx: Context, request: button.Request) -> None:
    """The last rules of a request to install, when it is taken: its release is compared with the
    releases this server has listed (no fetch, no lock), and one that is not newer than the
    installed release, failed before, or is not a release on main is refused (concept section 4.6,
    step 5), and so is one older than a release listed here that an update would choose instead (a
    fetch since the button was shown brought it). Whether it is still the one to choose after the
    fetch is decided once the lock is held."""
    release = str(request.release)
    known = {"id": request.id, "kind": request.kind, "release": request.release}
    record = state.load(ctx)
    head = record.switch.from_commit if record.switch is not None else "HEAD"
    try:
        installed = button.installed_release(ctx, _server.git, head)
        asked = _releases.parse_tag(release)
        if installed is not None and asked is not None and asked <= installed:
            raise button.Refused("its release is not newer than the installed one", **known)
        failed = still_failed(ctx, record.failed)
        if release in failed:
            raise button.Refused("its release failed before and is skipped", **known)
        newer = button.newer_on_main(ctx, _server.git, installed)
        listed = [version.tag for version in newer]
        reachable = button.reachable(ctx, _server.git, newer, installed)
    except CaveError:
        raise button.Refused(
            "its release could not be compared with the releases listed here", **known
        ) from None
    if release not in listed:
        raise button.Refused("its release is not a release on main that is listed here", **known)
    if release not in [version.tag for version in reachable]:
        raise button.Refused("another release has to be installed before it", **known)
    chosen = _releases.installable(reachable, failed)
    if chosen is None and reachable[0] != newer[0]:
        raise button.Refused(
            "a release that must not be jumped over failed, and the installed one is not healthy",
            **known,
        )
    if chosen is None:
        raise button.Refused(
            "a newer release failed while the installed one was not healthy, so only one newer "
            "than that is installed",
            **known,
        )
    if release != chosen.tag:
        raise button.Refused("a newer release is offered now", **known)


def request_outcome(update: _Update, status: int) -> str:
    """The last request's final outcome of an install run."""
    if status == BROKEN:
        return "broken"
    if update.attempted and status == OK:
        return "installed"
    if update.attempted and status == ROLLED_BACK:
        return "rolled-back"
    return "not-updated"


def _remove_old_images(ctx: Context) -> None:
    """Still holding the lock: remove the images no release needs any more (``_images``). What
    happens here never changes the exit status."""
    try:
        pruned = _images.prune(ctx)
    except Exception as error:  # whatever goes wrong here, the update's outcome stands
        ctx.warn(f"Old images were not removed: {type(error).__name__}: {error}.")
        return
    if pruned.skipped:
        ctx.say(f"Old images were not removed: {pruned.skipped}.")
        return
    if pruned.removed:
        message = (
            f"{TITLE}: removed {len(pruned.removed)} image(s) that no release here needs any "
            f"more: {', '.join(pruned.removed)}."
        )
        ctx.say(message)
        ctx.journal(message)
    if pruned.refused:
        ctx.say(f"Docker kept these images (a container uses them): {', '.join(pruned.refused)}.")


def _wait_for_lock(ctx: Context, lock: Lock) -> None:
    """``--recover`` must not give up because a backup runs: the stack may be stopped."""
    deadline = ctx.monotonic() + RECOVER_WAIT
    while True:
        try:
            lock.acquire()
            return
        except LockBusy:
            if ctx.monotonic() >= deadline:
                raise
            ctx.sleep(10)


class _Update:
    def __init__(
        self,
        ctx: Context,
        args: argparse.Namespace,
        *,
        kind: str = "manual",
        request_id: str | None = None,
        target: str | None = None,
        button_state: button.ButtonState | None = None,
    ) -> None:
        self.ctx = ctx
        self.args = args
        self.record = state.load(ctx)
        self.notes: list[Text] = []
        self.step: Text | None = None
        """What to say of the release that is installed first because none jumps over it."""
        self.cleanup: Callable[[], None] | None = None
        # What Home Assistant is told (concept section 4.6): the kind of this run, the request
        # that started it and the release it asked for, the stage and what is offered.
        self.kind = kind
        self.request_id = request_id
        self.target = target
        self.button = button_state if button_state is not None else prepare_button(ctx)
        self.checked = button.last_checked(ctx.paths)
        self.offered: button.Offer | None = None
        self.stage: str | None = None
        self.since = ctx.wall()
        self.span: progress.Span | None = None
        """The step's part of the bar in Home Assistant (``_update_progress``)."""
        # How it ended, for the last request: the outcome and message of ``conclude``, whether
        # the requested release was compared with the choice, and whether the switch began.
        self.outcome: str | None = None
        self.message = ""
        self.judged = False
        self.attempted = False
        # What the switch restarts (``_update_plan``), found before anything is touched.
        self.plan: planning.Plan | None = None
        self.restarted: list[str] | None = None
        """The services an install restarted, for the record (``last_result``)."""
        self.before = Health(True)
        """The stack before anything was touched; ``Health.heating`` is false for a repair."""
        self.back: str | None = None
        """What a way back does about the state (``--state``); ``None`` for an update."""
        self.put_back: str | None = None
        """The snapshot it puts back, with ``--state snapshot``."""
        self.can_put_back = False
        """Whether there is such a snapshot, with either choice."""
        self.after = Health(True)
        """The stack when the switch had ended well."""
        self.waited: tuple[state.Switch, dict[str, str]] | None = None
        """The switch that the run found in flight, and ``state.waited_for`` then."""
        self.aside: str | None = None
        """The snapshot that takes what a way back replaces (``prepare_to_put_back``)."""
        self.leaves: list[str] = []
        """The releases that a way back leaves behind (``Switch.leaves``)."""
        self.unfinished: state.Switch | None = None
        """An earlier switch whose way back put everything back but cannot start the stack: in
        flight until this run replaces it by a switch of its own."""

    def tell(self, stage: str | None, seconds: float | None = None, left: float = 0.0) -> None:
        """Write the release file: this run at ``stage``, or with ``None`` its end. While an update
        is in flight, ``installed`` is the release it started from, never a half-switched
        checkout. A failure is a warning and changes nothing else.

        ``seconds`` is how long the step that begins now usually takes and ``left`` what comes
        after it, for the bar; without ``seconds`` the bar shows the stage alone."""
        ctx = self.ctx
        now = ctx.wall()
        if stage != self.stage:
            self.stage, self.since = stage, now
        self.span = None if seconds is None else progress.step(self.span, seconds, left, now)
        try:
            if stage is None or self.offered is None:
                switch = self.record.switch
                head = switch.from_commit if switch is not None else "HEAD"
                self.offered = button.offer(
                    ctx, _server.git, self.record.failed, head=head, forecast=switch is None
                )
            run = (
                None
                if stage is None
                else {
                    "kind": self.kind,
                    "id": self.request_id,
                    "stage": stage,
                    "since": button.iso(self.since),
                    "progress": None if self.span is None else self.span.as_json(button.iso(now)),
                }
            )
            document = button.release_document(
                self.offered,
                written=now,
                checked=self.checked,
                auto_update=not button.auto_updates_off(ctx.env),
                button=self.button,
                run=run,
            )
            button.write_status_file(ctx.paths, button.RELEASE_FILE, document)
        except (CaveError, OSError) as error:
            ctx.warn(f"The release file for Home Assistant was not written: {error}.")

    def restarts_home_assistant(self, tag: str) -> bool:
        """Whether the switch to ``tag`` stops Home Assistant, for the bar only: as the plan says,
        before there is one as the release's files foretell it, and yes when nothing does."""
        if self.plan is not None:
            return self.plan.whole or HOME_ASSISTANT in self.plan.restart
        if self.back is not None or not self.before.heating:
            return True
        offered = self.offered
        if offered is None or offered.latest != tag or offered.restarts is None:
            return True
        return HOME_ASSISTANT in offered.restarts

    def ahead(self, tag: str, checks: bool = True) -> float:
        """The usual seconds of what follows the pull: the checks, unless they are done or left
        out, and the switch."""
        left = sum(progress.switching(self.restarts_home_assistant(tag)))
        if checks and self.back != "snapshot":
            left += progress.CONFIG + progress.HEATING
            left += progress.validators(row.component for row in self.applied_rows())
        return left

    def applied_rows(self) -> list[integrations.Integration]:
        """The optional files this home has, in the order they are validated."""
        return [row for row in integrations.ROWS if row.applied(self.ctx.paths).is_file()]

    # ---------------------------------------------------------------------------- the run
    def run(self) -> int:
        ctx, args, record = self.ctx, self.args, self.record
        if record.problem:
            ctx.warn(record.problem)
        self.tell(
            "checking",
            progress.FETCH,
            progress.EXPORT + progress.PULL_NOTHING + sum(progress.switching(True)),
        )
        if state.complete_undo(ctx):
            # A `restore --undo` was cut off after it had put the state from before back; the
            # update it had superseded (if any) is in flight again and is finished below.
            self.record = record = state.load(ctx)
        owed = _server.restore_start_owed(ctx)
        if owed is not None:
            return self.finish_owed_start(owed)
        if stopped(ctx.paths) is not None and check_health(ctx).healthy:
            clear_stopped(ctx.paths, ctx.wall())  # started since it was stopped on purpose
        unconfirmed = _server.restore_unconfirmed(ctx)
        if unconfirmed is not None and check_health(ctx).healthy:
            # A restore that ended with the stack not healthy, which is healthy now: it is done,
            # and its marker, which kept `restore --undo` possible, goes.
            (_server.ops_dir(ctx) / _server.RESTORE_MARKER).unlink(missing_ok=True)
            ctx.say(
                f"The restore of {unconfirmed} is healthy now: `cave restore --undo` no longer "
                "applies to it."
            )
        restoring = _server.restore_in_progress(ctx)
        if restoring is not None:
            # A refusal changes nothing: an update in flight stays recorded (keep_switch).
            return self.conclude(
                None,
                "refused",
                NOT_UPDATED,
                msg(
                    "update.restore_unfinished",
                    archive=restoring,
                    way_out=_server.RESTORE_WAY_OUT,
                ),
                keep_switch=True,
            )
        if record.switch is not None:
            self.waited = record.switch, state.waited_for(ctx, record)
            if self.runs_on_todays_state():
                return self.owner_decides(args.state if args.back else None)
            if self.waited[1] and not args.back and self.stopped_on_purpose():
                ctx.warn("The stack was stopped on purpose: nothing was done. `cave up` starts it.")
                return OK if args.recover else NOT_UPDATED
            if args.recover and self.waits_unchanged():
                return BROKEN
            status = self.finish_interrupted()
            if args.recover or not state.only_the_start_is_left(ctx, record):
                return status
            return self.leave_what_does_not_start(status)
        if args.recover:
            self.refresh_dashboard()
            ctx.say("No interrupted update: nothing to recover.")
            return OK
        if args.back:
            self.clean_leftovers()
            return self.go_back(args.state)
        if args.auto and button.auto_updates_off(ctx.env):
            self.forget_repairs()  # the Install button may have failed over an unhealthy one
            return self.no_op("Automatic updates are off (CAVE_AUTO_UPDATE=0); nothing was done.")
        self.clean_leftovers()
        return self.look_for_a_newer_one()

    def look_for_a_newer_one(self) -> int:
        """Fetch the releases, choose one as step 1 says, and install it."""
        ctx, args, record = self.ctx, self.args, self.record
        # --force and --prune-tags: the server's tags follow GitHub's, so a tag that was moved
        # or deleted there (a withdrawn release) neither blocks the fetch nor stays installable.
        fetched = _server.git(
            ctx,
            "fetch",
            "--prune",
            "--prune-tags",
            "--force",
            "--tags",
            "origin",
            timeout=FETCH_TIMEOUT,
        )
        if not fetched.ok:
            return self.not_updated(
                None,
                "fetch-failed",
                msg("update.fetch_failed", cause=_tail(fetched)),
            )
        self.checked = button.iso(ctx.wall())
        self.offered = None  # the fetch may have brought new releases
        self.forget_repairs()
        try:
            ahead = button.tags_ahead(ctx, _server.git)
            if ahead:
                ctx.say(button.left_out(ahead))
            merged = self.git_lines("tag", "--list", _releases.TAG_PATTERN, "--merged", "HEAD")
            installed = _releases.newest(merged, _releases.day(ctx.wall()))
            newer = self.newer_on_main(installed)
            reachable = button.reachable(ctx, _server.git, newer, installed)
        except CaveError as error:
            return self.not_updated(
                None, "fetch-failed", msg("update.list_failed", cause=worded(error))
            )
        if self.target is not None:
            self.judged = True
            other = self.not_the_request(self.target, installed, newer, reachable)
            if other is not None:
                return self.not_updated(self.target, "not-the-request", other)
        if not newer:
            return self.no_op(
                f"Up to date: {installed or 'no release'} is installed, there is no newer release.",
                make_dashboard=True,
            )
        # The newest release that has not failed before: one that failed is skipped, but a release
        # between it and the installed one is still installed. --force takes the newest.
        # None is past one that must not be jumped over; what comes after that one is left to the
        # next run, which is the first with its code.
        chosen = _releases.installable(reachable, record.failed, force=args.force)
        step, newest = reachable[0], newer[0]
        held = step != newest
        skipped = [
            version
            for version in reachable
            if version.tag in record.failed and (chosen is None or version > chosen)
        ]
        said = "; ".join(
            f"{version} failed on {record.failed[version.tag].get('time')} "
            f"({record.failed[version.tag].get('reason')})"
            for version in skipped
        )
        if chosen is None:
            until = (
                f" and {'is' if len(skipped) == 1 else 'are'} skipped until a newer release "
                "appears or `sudo ./cave update --force` is run."
                if not held
                else f". {msg('update.step_failed', step=step, newest=newest)}."
            )
            return self.no_op(f"{said}{until}", make_dashboard=True)
        if skipped and held:
            versions = ", ".join(str(version) for version in skipped)
            note = msg("update.step_skipped", versions=versions, chosen=chosen, step=step)
            ctx.say(f"{said}: skipped. {note}.")
            self.notes.append(note)
        elif skipped:
            ctx.say(f"{said}: skipped. {chosen} is the newest release that has not failed.")
            self.notes.append(
                msg(
                    "update.skipped_one" if len(skipped) == 1 else "update.skipped_more",
                    versions=", ".join(str(version) for version in skipped),
                    chosen=chosen,
                )
            )
        elif held:
            self.step = msg("update.step", step=step, newest=newest)
            ctx.say(f"{self.step}.")
        return self.install(chosen.tag)

    def newer_on_main(self, installed: _releases.Version | None) -> list[_releases.Version]:
        """The release tags newer than ``installed`` whose commit is on ``origin/main``, newest
        first.

        Only the pipeline creates release tags, and only for commits on ``main``; a tag that
        matches the pattern on any other commit (pushed by hand, on a branch) is ignored.
        """
        return button.newer_on_main(
            self.ctx,
            _server.git,
            installed,
            ignored=lambda version: self.ctx.say(f"Ignoring {version}: its commit is not on main."),
        )

    def not_the_request(
        self,
        target: str,
        installed: _releases.Version | None,
        newer: list[_releases.Version],
        reachable: list[_releases.Version],
    ) -> Text | None:
        """Why the release a request names is not the one this run would install, or ``None``
        when it is (concept section 4.6, step 5). The request's release is only compared with
        the releases listed here; it is never passed to a command."""
        failed = self.record.failed
        chosen = _releases.installable(reachable, failed)
        if chosen is not None and chosen.tag == target:
            return None
        listed = [version.tag for version in newer]
        if installed is not None and target == installed.tag:
            return msg("request.installed", target=target)
        if target in listed and target in failed:
            return msg(
                "request.failed_before", target=target, time=when(failed[target].get("time"))
            )
        if target not in listed:
            return msg("request.not_listed", target=target, installed=installed or msg("checkout"))
        if target not in [version.tag for version in reachable]:
            return msg("request.step", target=target, step=reachable[0])
        if chosen is None:
            return msg("request.waits", target=target, failed=reachable[0])
        return msg("request.newer", target=target, chosen=chosen)

    # ---------------------------------------------------------------- before anything is touched
    def install(self, tag: str) -> int:
        ctx = self.ctx
        self.tell("preparing", progress.EXPORT, progress.PULL_NOTHING + self.ahead(tag))
        try:
            to_commit = self.git_value("rev-parse", "--verify", f"{tag}^{{commit}}")
            from_commit = self.git_value("rev-parse", "--verify", "HEAD")
            from_label = self.label()
        except CaveError as error:
            return self.not_updated(
                tag, "refused", msg("update.no_tag", release=tag, cause=worded(error))
            )

        ctx.say(f"Checking the running stack before updating {from_label} to {tag} ...")
        # What an earlier way back could not start needs no time to settle.
        settle = self.unfinished is None
        self.before = health = self.settled_health() if settle else check_health(ctx)
        if not health.heating:
            if self.beyond_repair(health):
                return self.not_updated(
                    tag,
                    "refused",
                    msg(
                        "update.stack_unhealthy",
                        release=tag,
                        state=health.describe(),
                        operations=OPERATIONS,
                    ),
                )
            ctx.warn(
                f"The installed release {from_label} is {health.describe()}. {tag} may repair it: "
                "going on, with the way back to where it is now."
            )
        elif health.parts:
            ctx.say(f"Not in order, but not needed by the heating: {join(health.problems, '; ')}.")
        try:
            has_token = read_token(ctx.paths) is not None
        except CaveError as error:
            return self.not_updated(
                tag, "refused", msg("update.no_tag", release=tag, cause=worded(error))
            )
        if not has_token:
            message = msg("update.no_token")
            if self.args.auto or self.kind == "request":
                key = "update.refused_auto" if self.args.auto else "update.refused_request"
                return self.not_updated(tag, "refused", msg(key, release=tag, reason=message))
            ctx.warn(f"Warning: {message}.")

        refused = self.not_movable(tag)
        if refused is not None:
            return refused

        work = _server.ops_dir(ctx) / "tmp"
        try:
            failure = self.check_release(tag, to_commit, work, from_commit)
        finally:
            _server.remove(work)
        if failure is not None:
            return failure
        # Last, right before the stack is stopped: `cave device-check` takes no lock, and stopping
        # Home Assistant under a running check would spoil it.
        held = self.held_thermostats()
        if held and self.still_postponed():
            return self.not_updated(
                tag,
                "postponed",
                msg("update.held", release=tag, thermostats=", ".join(held)),
            )
        self.record.postponed = None
        if held:
            note = msg("update.held_long", thermostats=", ".join(held))
            ctx.say(f"{note}.")
            self.notes.append(note)
        return self.switch(tag, to_commit, from_commit, from_label)

    def go_back(self, choice: str | None) -> int:
        """``cave update --back``: say what going back to the release before the installed one
        means, and with a ``choice`` about the state do it (see the module)."""
        ctx = self.ctx
        previous = self.record.previous or {}
        commit = previous.get("commit")
        if commit is None:
            return self.no_way_back(msg("back.no_record"))
        tag = previous.get("release") or commit[:12]
        try:
            from_commit = self.git_value("rev-parse", "--verify", "HEAD")
            from_label = self.label()
            installed = button.installed_release(ctx, _server.git)
            known = [
                version.tag
                for version in button.newer_on_main(
                    ctx, _server.git, button.installed_release(ctx, _server.git, commit)
                )
                if installed is not None and version <= installed
            ]
        except CaveError as error:
            return self.no_way_back(worded(error))
        older = _server.git(ctx, "merge-base", "--is-ancestor", commit, from_commit)
        if commit == from_commit or not older.ok:
            return self.no_way_back(msg("back.not_older", release=tag))
        snapshot = state.snapshot_before(ctx, (commit, from_commit), f"{tag}-to-{from_label}")
        self.can_put_back = snapshot is not None
        # Of a step that was never tried, there is nothing to say: the next update installs it.
        step = button.next_step(ctx, _server.git, commit)
        if step is not None and step[0].tag not in {*known, *self.record.failed}:
            step = None
        self.describe_way_back(tag, from_label, snapshot, step)
        if choice is None:
            ctx.say("Nothing was changed. Choose one of the two, or stay on this release.")
            return OK
        if choice == "snapshot" and snapshot is None:
            return self.no_way_back(msg("back.no_snapshot", before=from_label))
        self.before = check_health(ctx)
        if self.before.running is None:
            problems = join(self.before.problems, "; ")
            return self.no_way_back(msg("back.no_docker", problems=problems))
        self.back, self.put_back = choice, snapshot if choice == "snapshot" else None
        self.tell("preparing", progress.EXPORT, progress.PULL_NOTHING + self.ahead(tag))
        refused = self.not_movable(tag)
        if refused is not None:
            return refused
        work = _server.ops_dir(ctx) / "tmp"
        try:
            failure = self.check_release(tag, commit, work, from_commit)
        finally:
            _server.remove(work)
        if failure is not None:
            return failure
        self.leaves = known or [from_label]
        return self.switch(tag, commit, from_commit, from_label)

    def describe_way_back(
        self,
        tag: str,
        from_label: str,
        snapshot: str | None,
        step: tuple[_releases.Version, _releases.Version] | None,
    ) -> None:
        """What going back does and what each choice about the state means, before anything."""
        ctx = self.ctx
        until = (
            " until a newer one appears."
            if step is None
            else f". {msg('update.step_failed', step=step[0], newest=step[1])}."
        )
        ctx.say(
            f"{from_label} is installed; the update came from {tag}. Going back stops the whole "
            f"stack for a few minutes and starts it with {tag}. {from_label} and the releases "
            f"between them are then skipped{until}"
        )
        ctx.say(
            "  sudo ./cave update --back --state keep\n"
            f"      keeps today's state: history, settings and learnt values stay. {tag} checks "
            f"it first, and is not started when it cannot read what {from_label} has written."
        )
        if snapshot is None:
            ctx.say(
                f"  There is no whole snapshot of the state from before the update to {from_label},"
                " so --state snapshot is not possible (`cave restore` puts back a backup)."
            )
            return
        created, held = state.snapshot_said(ctx, snapshot)
        what = "the state" if held is None else f"the state of {', '.join(held)}"
        ctx.say(
            "  sudo ./cave update --back --state snapshot\n"
            f"      puts back {what} from before the update ({snapshot}, {created}): what was "
            "recorded, learnt or changed since then is gone from the running system."
        )
        ctx.say("Either way a snapshot of today's state is taken first and kept.")

    def no_way_back(self, cause: Text | str) -> int:
        return self.conclude(
            None, "refused", NOT_UPDATED, msg("back.none", cause=cause, operations=OPERATIONS)
        )

    def not_movable(self, tag: str) -> int | None:
        """The state cannot be put back by renaming, or the checkout is not as it was released:
        refused, for an update and a way back alike."""
        ctx = self.ctx
        elsewhere = _server.entries_elsewhere(ctx)
        if elsewhere:
            return self.not_updated(
                tag,
                "refused",
                msg(
                    "update.elsewhere",
                    release=tag,
                    entries=", ".join(elsewhere),
                    data=ctx.paths.data,
                    operations=OPERATIONS,
                ),
            )

        dirty = _server.git(ctx, "status", "--porcelain", "--untracked-files=no")
        if not dirty.ok or dirty.stdout.strip():
            detail = dirty.stdout.strip() if dirty.ok else _tail(dirty)
            return self.not_updated(
                tag,
                "refused",
                msg(
                    "update.dirty",
                    release=tag,
                    root=ctx.paths.root,
                    detail=detail,
                    operations=OPERATIONS,
                ),
            )
        return None

    def settled_health(self) -> Health:
        """The running stack; one that something is wrong with gets ``SETTLE`` seconds first, also
        when nothing runs yet (the server has just started), unless it was stopped on purpose or
        Docker does not say what runs."""
        health = check_health(self.ctx)
        on_purpose = health.stopped and stopped(self.ctx.paths) is not None
        if health.heating or health.running is None or on_purpose:
            return health
        return wait_healthy(self.ctx, timeout=SETTLE, enough=lambda found: found.heating)

    def beyond_repair(self, health: Health) -> bool:
        """What no release can change: Docker does not say what runs; the stack was stopped on
        purpose, and an update would start it; the applied heating copy is gone, without which no
        release runs a room."""
        return (
            health.running is None
            or (health.stopped and stopped(self.ctx.paths) is not None)
            or not self.ctx.paths.heating_applied.is_file()
        )

    def forget_repairs(self) -> None:
        """The installed release is healthy (again): what failed while it was not is worth another
        try, once, like any release. Saved with the run's outcome."""
        failed = still_failed(self.ctx, self.record.failed)
        over = sorted(set(self.record.failed) - set(failed))
        if over:
            self.record.failed = failed
            self.offered = None
            self.ctx.say(
                f"The installed release is healthy again: {', '.join(over)} is no longer skipped."
            )

    def note_failed(self, tag: str, reason: Text) -> None:
        """Remember that ``tag`` failed: skipped from now on (``_releases.installable``)."""
        failure = {"time": state.now(), "reason": reason}
        if not self.before.heating or (self.record.switch and self.record.switch.repairs):
            failure["over"] = _releases.OVER_UNHEALTHY
        self.record.failed[tag] = failure

    def still_postponed(self) -> bool:
        """A thermostat is held: whether the update still waits for it, at most ``HELD_AT_MOST``
        from the first of the looks that all found one. Then it goes on. That is safe for the
        thermostat: a hold lives in Home Assistant's memory, so the restart ends it and the
        controller sends the room's target, and a check that is really at work waits for Home
        Assistant and puts the target from before back itself (``device_check.py``)."""
        now = self.ctx.wall()
        before = self.record.postponed
        since = now
        if (
            before is not None
            and before["since"] <= before["last"]
            and 0 <= now - before["last"] <= HELD_BREAK
        ):
            since = before["since"]
        self.record.postponed = {"since": since, "last": now}
        return now - since <= HELD_AT_MOST

    def held_thermostats(self) -> list[str]:
        """The thermostats that ``cave_heating`` shows as held: only ``cave device-check`` holds
        one (concept section 5.5). Empty when Home Assistant cannot be asked (it was healthy a
        moment ago, with the same token)."""
        try:
            client = self.ctx.ha()
            listing = client.states() if client is not None else []
        except CaveError as error:
            self.ctx.warn(f"Could not ask Home Assistant whether a thermostat is held: {error}.")
            return []
        held: list[str] = []
        for item in listing:
            entity = str(item.get("entity_id", ""))
            if not (entity.startswith("binary_sensor.cave_") and entity.endswith("_problem")):
                continue
            statuses = (item.get("attributes") or {}).get("thermostats") or {}
            if isinstance(statuses, dict):
                held += sorted(str(name) for name, status in statuses.items() if status == "held")
        return held

    def check_release(self, tag: str, commit: str, work: Path, installed: str) -> int | None:
        """Export the release, pull its images and validate with it; ``None`` when all passed.
        Then find out what the switch from ``installed`` restarts (``self.plan``)."""
        ctx = self.ctx
        ctx.say(f"Exporting {tag} ...")
        _server.remove(work)
        work.mkdir(parents=True, mode=0o700)
        _server.give_to_checkout_owner(ctx, work)
        archive_path = work / "release.tar"
        exported = _server.git(ctx, "archive", "--format=tar", "-o", str(archive_path), commit)
        release_dir = work / "release"
        try:
            if not exported.ok:
                raise CaveError(_tail(exported))
            release_dir.mkdir(mode=0o755)
            with tarfile.open(archive_path) as archive:
                _server.extract(archive, archive.getmembers(), release_dir)
            if not (release_dir / "compose.yaml").is_file():
                raise CaveError(msg("error.no_compose", release=tag))
        except (CaveError, OSError, tarfile.TarError) as error:
            return self.not_updated(
                tag, "check-failed", msg("update.export_failed", release=tag, cause=worded(error))
            )

        # Compose with the release's own files: COMPOSE_FILE names them (and the local
        # compose.override.yaml, which the real start will use too), so the checkout's
        # compose.yaml is not read and the bind mounts are resolved in the export. The values of
        # .env come through the environment, because Compose looks for .env next to the Compose
        # file. A project name of its own keeps the home's containers out of reach.
        files = [str(release_dir / "compose.yaml")]
        override = ctx.paths.root / "compose.override.yaml"
        if override.is_file():
            files.append(str(override))
        release_ctx = dataclasses.replace(
            ctx,
            compose_files=(),
            compose_env={
                **ctx.compose_env,
                **ctx.env,
                "COMPOSE_FILE": os.pathsep.join(files),
                "COMPOSE_PROJECT_NAME": UPDATE_PROJECT,
            },
        )
        configured = release_ctx.compose("config", "--quiet", timeout=DOCKER_TIMEOUT)
        if not configured.ok:
            return self.not_updated(
                tag,
                "check-failed",
                msg("update.compose_config", release=tag, cause=_tail(configured)),
            )
        refused = self.no_device(tag, release_ctx, release_dir)
        if refused is not None:
            return refused
        pulled = None
        here = planning.images_here(release_ctx, release_dir)
        self.tell("preparing", progress.PULL_NOTHING if here else progress.PULL, self.ahead(tag))
        if self.back is None or not here:
            ctx.say(f"Pulling the images of {tag} ...")
            pulled = pull(release_ctx, f"the images of {tag}", budget=PULL_TIMEOUT)
        if pulled is not None and not pulled.ok:
            return self.not_updated(
                tag,
                "pull-failed",
                msg("update.pull_failed", release=tag, cause=_tail(pulled)),
            )

        # Measured after the pull, which usually fills the same disk. The snapshot needs a copy
        # of the state; putting it back is done by renaming and needs nothing more. The copy that
        # the configuration check runs on (_update_precheck) is a part of what the snapshot
        # copies and is removed before it is taken, so this room is enough for it too.
        entries = _server.state_entries(ctx.paths.data)
        needed = int(sum(_server.tree_size(ctx.paths.data / e) for e in entries) * 1.1)
        needed += DISK_MARGIN
        free = _server.free_bytes(ctx.paths.data)
        if free < needed:
            return self.not_updated(
                tag,
                "refused",
                msg(
                    "update.no_space",
                    release=tag,
                    needed=needed // 2**20,
                    free=free // 2**20,
                    data=ctx.paths.data,
                ),
            )

        if self.back != "snapshot":  # the state from before ran with that very release
            failure = self.check_state(tag, release_ctx)
            if failure is not None:
                return failure
        self.plan = planning.plan(ctx, release_ctx, release_dir, installed, commit)
        why = None
        if self.back is not None:
            why = "a way back restarts everything"
        elif not self.before.heating:
            why = "the stack that runs is not healthy"
        if why is not None:
            self.plan = planning.whole(self.plan.services, why)
        ctx.say(f"What the switch to {tag} restarts: {self.plan.describe()}")
        return None

    def no_device(self, tag: str, release_ctx: Context, release_dir: Path) -> int | None:
        """Refused: the device of a service that the heating needs is not there. No release starts
        that service, and the switch would stop the others for nothing. A device of another
        service does not count: that service is started by itself (``starting``)."""
        try:
            config = planning.configuration(release_ctx, release_dir)
        except planning.Unknown:
            return None  # the plan finds the same and restarts everything
        for service, device in starting.missing_devices(self.ctx, config).items():
            if service not in NOT_FOR_THE_HEATING:
                return self.not_updated(
                    tag,
                    "refused",
                    msg(
                        "update.no_device",
                        release=tag,
                        service=service,
                        device=device,
                        operations=OPERATIONS,
                    ),
                )
        return None

    def check_recorder(self, tag: str, release_ctx: Context) -> int | None:
        """A way back that keeps the state: whether the older release's recorder reads the
        database as the installed one left it. With a newer schema than it knows it records
        nothing, and nothing in the health check says so."""
        ctx = self.ctx
        ctx.say(f"Checking whether {tag} reads the database as it is now ...")
        try:
            found = self.recorder_schema()
        except _databases.Damaged as error:
            # No release reads it, so none is better off: Home Assistant starts a new one.
            self.notes.append(msg("back.recorder_unread", cause=worded(error)))
            return None
        except (CaveError, OSError) as error:
            return self.not_updated(
                tag, "check-could-not-run", msg("back.recorder_unknown", cause=worded(error))
            )
        if found is None:
            return None
        # -P: nothing in the container's working directory, the state, is imported.
        asked = run_in_homeassistant(release_ctx, ["-P", "-c", SCHEMA_KNOWN])
        said = asked.stdout.split()
        if not asked.ok or not said or not said[-1].isdecimal():
            return self.not_updated(
                tag, "check-could-not-run", msg("back.recorder_unknown", cause=_tail(asked))
            )
        if found <= int(said[-1]):
            return None
        advice = msg("back.advice_snapshot" if self.can_put_back else "back.advice_backup")
        return self.not_updated(
            tag,
            "refused",
            msg("back.recorder_newer", release=tag, found=found, known=said[-1], advice=advice),
        )

    def recorder_schema(self) -> int | None:
        """The schema of the recorder's database, ``None`` when there is no database or no schema
        in it. Its bytes are read as the backup reads them, SQLite opens a copy without root."""
        ctx = self.ctx
        work = _server.ops_dir(ctx) / RECORDER_DIR
        try:
            directory = nofollow.open_directory(ctx.paths.data / "homeassistant", ctx.paths.data)
        except FileNotFoundError:
            return None
        try:
            if precheck.DATABASE not in os.listdir(directory):
                return None
            _server.require_own_directory(work, create=0o700)
            return _databases.schema_version(ctx.runner, precheck.DATABASE, directory, work)
        finally:
            os.close(directory)
            _server.remove(work)

    def check_state(self, tag: str, release_ctx: Context) -> int | None:
        """The release's Home Assistant and validators on the configuration and the applied files
        that are here; ``None`` when all passed."""
        ctx = self.ctx
        if self.back is not None:
            failure = self.check_recorder(tag, release_ctx)
            if failure is not None:
                return failure
        rows = self.applied_rows()
        switch = self.ahead(tag, checks=False)
        left = progress.validators(row.component for row in rows) + switch
        self.tell("preparing", progress.CONFIG, progress.HEATING + left)
        ctx.say(f"Checking the Home Assistant configuration with {tag}, on a copy of the state ...")
        try:
            checked = self.check_config(release_ctx)
        except (CaveError, OSError) as error:
            return self.not_updated(
                tag,
                "check-could-not-run",
                msg("update.copy_failed", release=tag, cause=worded(error)),
            )
        if not checked.ok:
            return self.check_failed(tag, checked, msg("check.rejects_config"), "check_config")

        self.tell("preparing", progress.HEATING, left)
        ctx.say(f"Validating the applied heating.yaml with {tag} ...")
        if not ctx.paths.heating_applied.is_file():
            return self.not_updated(
                tag,
                "refused",
                msg("update.no_applied", release=tag, file=ctx.paths.heating_applied),
            )
        validated, messages = validation_result(release_ctx, ctx.paths.heating_applied)
        if not validated.ok:
            return self.check_failed(
                tag,
                validated,
                msg("check.rejects_applied", name="heating.yaml"),
                "validator",
                messages,
            )
        for number, row in enumerate(rows, 1):
            left = progress.validators(later.component for later in rows[number:]) + switch
            self.tell("preparing", progress.validator(row.component), left)
            ctx.say(f"Validating the applied {row.name} with {tag} ...")
            validated, messages = row.validation_result(release_ctx)
            if not validated.ok and self.decides_nothing(row.component):
                lines = [line.strip() for line in messages if line.strip()] or [_tail(validated)]
                cause = " / ".join(lines[-10:])
                ctx.warn(f"{tag} does not accept the applied {row.name}: {cause}. Going on.")
                self.notes.append(msg("update.optional_refused", name=row.name, cause=cause))
            elif not validated.ok:
                return self.check_failed(
                    tag,
                    validated,
                    msg("check.rejects_applied", name=row.name),
                    row.validator,
                    messages,
                )
        return None

    def decides_nothing(self, component: str | None) -> bool:
        """Whether a file that the release does not accept is only told: when the release may
        repair the heating, which needs none of the optional files, or when the file's integration
        was not in order before either (``blocking`` counts it the same way)."""
        return not self.before.heating or component in self.before.parts

    def check_config(self, release_ctx: Context) -> Result:
        """The release's ``check_config`` in a one-off container whose ``/config`` is a copy of
        the state (``_update_precheck``): the check may write what it reads, and the live state
        directory is not mounted in it at all. ``OSError`` when the copy cannot be made."""
        with precheck.config_copy(self.ctx) as stand_in:
            copy_ctx = dataclasses.replace(
                release_ctx, compose_env={**release_ctx.compose_env, "CAVE_DATA": str(stand_in)}
            )
            return run_in_homeassistant(
                copy_ctx,
                ["-m", "homeassistant", "--script", "check_config", "--config", CONTAINER_CONFIG],
            )

    def check_failed(
        self,
        tag: str,
        result: Result,
        rejected: Text,
        what: str,
        messages: tuple[str, ...] | None = None,
    ) -> int:
        """A check in the new image failed: a rejection (exit 1 from a check that ran) is
        remembered; a check that could not run at all (Docker, a timeout, a missing module) is
        not, and the next night tries again."""
        output = result.output
        reason = could_not_run(result, what)
        if reason is not None:
            return self.not_updated(
                tag,
                "check-could-not-run",
                msg(
                    "update.check_could_not_run",
                    release=tag,
                    what=word("what", what),
                    reason=reason,
                    tail=_tail(result),
                ),
            )
        lines = list(messages) if messages else [line.strip() for line in output.splitlines()]
        lines = [line.strip() for line in lines if line.strip()]
        detail = " / ".join(lines[-10:]) or msg("no_message")
        edited = integrations.edited_file(what)
        if edited is not None:
            advice = msg("update.advice_adapt", file=edited)
        else:
            advice = msg("update.advice_skip", release=tag)
        return self.not_updated(
            tag,
            "check-failed",
            msg(
                "update.check_failed",
                release=tag,
                rejected=rejected,
                detail=detail,
                advice=advice,
            ),
            remember=True,
        )

    # ------------------------------------------------------------------------------ the switch
    def switch(self, tag: str, to_commit: str, from_commit: str, from_label: str) -> int:
        ctx, record = self.ctx, self.record
        self.attempted = True
        plan = self.plan
        restarts = None if plan is None or plan.whole else list(plan.restart)
        switch = state.Switch(
            state.BEFORE_SWITCH,
            from_commit,
            from_label,
            tag,
            to_commit,
            restarts=restarts,
            unwell=self.before.parts,
            unsteady=sorted({*self.before.restarting, *self.before.starting}),
            repairs=not self.before.heating,
            back=self.back is not None,
            put_back=self.put_back,
            leaves=self.leaves,
            ran=sorted({*self.before.up, *((self.unfinished and self.unfinished.ran) or [])}),
        )
        before = record.switch, record.last_switch
        record.switch = switch
        record.last_switch = {"release": from_label, "commit": from_commit}
        try:
            state.forget_proof(ctx)
            state.save(ctx, record)
        except OSError as error:
            # Without the record a cut-off run could not be finished, so nothing is stopped.
            record.switch, record.last_switch = before
            self.attempted = False
            return self.not_updated(
                tag, "check-could-not-run", msg("update.no_record", cause=worded(error))
            )
        try:
            reason = self.do_switch(switch)
        except (Exception, KeyboardInterrupt, SystemExit) as error:
            # An unexpected error, Ctrl-C or SIGTERM: still never leave the stack stopped.
            reason = msg(
                "reason.exception" if isinstance(error, Exception) else "reason.stopped_run",
                cause=join([f"{type(error).__name__}: ", worded(error)]),
            )
        if reason is not None:
            if switch.phase == state.BEFORE_SWITCH:
                return self.restart_previous(reason)
            return self.roll_back(reason)
        return self.ended_well(switch)

    def ended_well(self, switch: state.Switch) -> int:
        """The release switched to runs, healthy: record that, and tell it."""
        record, tag, from_label = self.record, switch.to_release, switch.from_label
        if switch.back:
            return self.went_back(switch)
        record.failed.pop(tag, None)
        record.previous = {"release": from_label, "commit": switch.from_commit}
        if switch.repairs:
            head = msg("installed.head_repaired", release=tag, before=from_label)
        elif self.after.healthy:
            head = msg("installed.head", release=tag, before=from_label)
        else:
            head = msg("installed.head_heating", release=tag, before=from_label)
        self.note_unwell(self.after)
        if switch.restarts is None:
            told = msg("installed.snapshot", head=head, snapshot=switch.snapshot)
        elif not switch.restarts:
            told = msg("installed.nothing_restarted", head=head)
        else:
            told = msg(
                "installed.some_restarted",
                head=head,
                services=", ".join(switch.restarts),
                snapshot=switch.snapshot,
            )
        # The whole stack: every service, when the plan knew them; else not said.
        everything = list(self.plan.services) if self.plan and self.plan.services else None
        self.restarted = everything if switch.restarts is None else list(switch.restarts)
        status = self.conclude(tag, "installed", OK, told)
        # Only now that the install is recorded: a rollback, which puts back the snapshot with
        # the dashboard from before, can no longer follow.
        self.refresh_dashboard(tag)
        return status

    def went_back(self, switch: state.Switch) -> int:
        """The older release runs, healthy: the ones left behind are skipped from now on, and the
        release before the older one is not known."""
        record, tag = self.record, switch.to_release
        reason = msg("reason.went_back", release=tag)
        for left in switch.leaves:
            record.failed[left] = {
                "time": state.now(),
                "reason": reason,
                "by": state.LEFT_BEHIND,
            }
        record.previous = None
        if switch.put_back is None:
            what = msg("back.kept", snapshot=switch.snapshot)
        else:
            what = msg("back.put_back", before=switch.from_label, snapshot=switch.snapshot)
            put_back = switch.put_back
            self.cleanup = lambda: state.discard_after_restore(self.ctx, put_back)
        self.note_unwell(self.after)
        listed = ", ".join(switch.leaves)
        key = "back.one_skipped" if len(switch.leaves) == 1 else "back.more_skipped"
        status = self.conclude(
            tag,
            "went-back",
            OK,
            msg(
                "back.done",
                before=switch.from_label,
                release=tag,
                state=what,
                skipped=msg(key, releases=listed),
            ),
        )
        self.refresh_dashboard(tag)
        return status

    def do_switch(self, switch: state.Switch) -> Text | None:
        """Stop, snapshot, check out, start, wait. ``None`` on success, else what went wrong;
        ``switch.phase`` then says whether the snapshot is complete.

        ``switch.restarts`` says what is stopped and started (``_update_plan``): the whole stack
        (``None``), as before; some services, whose state entries alone the snapshot copies while
        the others keep running; or none, and then nothing is stopped and no snapshot is taken:
        the switch is the checkout, which changes nothing that runs."""
        ctx, tag = self.ctx, switch.to_release
        stopping, waiting = progress.switching(self.restarts_home_assistant(tag))
        self.tell("switching", stopping, waiting)
        restarts = switch.restarts
        if restarts is not None and not restarts:
            ctx.say(
                f"Switching from {switch.from_label} to {tag} without restarting anything: no "
                "service runs anything the release changes, so nothing is stopped and no "
                "snapshot is needed ..."
            )
            switch.phase = state.SWITCHING
            state.save(ctx, self.record)
        else:
            if restarts is None:
                ctx.say(f"Stopping the stack to switch from {switch.from_label} to {tag} ...")
                halted = ctx.compose("down", timeout=DOWN_TIMEOUT)
            else:
                ctx.say(
                    f"Stopping {', '.join(restarts)} to switch from {switch.from_label} to {tag} "
                    "(the other services keep running) ..."
                )
                halted = ctx.compose("stop", *restarts, timeout=DOWN_TIMEOUT)
            if not halted.ok:
                return msg("reason.stop_failed", cause=_tail(halted))
            ctx.say("Taking a snapshot of the state ...")
            entries = None
            if restarts is not None and self.plan is not None and self.plan.entries is not None:
                entries = list(self.plan.entries)
            try:
                name = state.take_snapshot(
                    ctx,
                    f"{switch.from_label}-to-{tag}",
                    entries,
                    (switch.from_commit, switch.to_commit),
                )
            except OSError as error:
                return msg("reason.snapshot_failed", cause=worded(error))
            switch.snapshot = name
            switch.phase = state.SWITCHING
            try:
                state.save(ctx, self.record)
            except OSError as error:
                # Nothing has changed yet, and what the record says stays true.
                switch.phase, switch.snapshot = state.BEFORE_SWITCH, None
                return msg("reason.no_record", cause=worded(error))
            if switch.put_back is not None:
                ctx.say(f"Putting back the snapshot {switch.put_back} ...")
                try:
                    state.restore_snapshot(ctx, switch.put_back)
                except (OSError, ValueError, KeyError, CaveError) as error:
                    return msg("reason.put_back_failed", cause=worded(error))

        ctx.say(f"Checking out {tag} ...")
        try:
            checked_out = _server.check_out(ctx, switch.to_commit, switch.from_commit)
        except OSError as error:
            return msg("reason.checkout_failed", release=tag, cause=worded(error))
        if not checked_out.ok:
            return msg("reason.checkout_failed", release=tag, cause=_tail(checked_out))
        if restarts is None or restarts:
            ctx.say(f"Starting {tag} ...")
            clear_stopped(ctx.paths, ctx.wall())  # a way back starts a stack stopped on purpose
            radio.prepare(ctx)
            started, not_started = starting.up(ctx, restarts, timeout=UP_TIMEOUT)
            self.tell_not_started(not_started)
            if not started.ok:
                return msg("reason.start_failed", release=tag, cause=_tail(started))
        self.tell("starting", waiting)
        ctx.say("Waiting until healthy ...")
        health = wait_healthy(
            ctx,
            timeout=self.args.timeout,
            interval=HEALTH_POLL,
            enough=lambda found: not self.blocking(found),
        )
        blocking = self.blocking(health)
        if blocking:
            return msg(
                "reason.not_healthy",
                release=tag,
                seconds=self.args.timeout,
                problems=join(blocking, "; "),
            )
        self.after = health
        state.prove(ctx, switch.to_commit)
        return None

    def blocking(self, health: Health, without: Collection[str] = ()) -> tuple[Text, ...]:
        """What is wrong with the stack that the switch in flight may not end with, on the new
        release or on the way back (``Health.blocking``), but for the services ``without``. A
        service that the heating does not need never counts, whether it does not start or starts
        and exits again: only the message tells it. When the release from before was not healthy,
        no part the heating does not need counts: which of them were in order is not known."""
        switch = self._switch()
        if switch.repairs:
            return health.blocking(None)
        return health.blocking({*switch.unwell, *NOT_FOR_THE_HEATING, *without})

    def tell_not_started(self, not_started: starting.NotStarted) -> None:
        """Services that the heating does not need whose container did not start, on the new
        release or on the way back: told, and nothing is decided by them (``blocking``)."""
        for name, cause in not_started.items():
            self.ctx.warn(f"{name} did not start: {cause}. The heating does not need it.")
            note = msg("update.not_started", service=name, cause=cause)
            if note not in self.notes:
                self.notes.append(note)

    def lost(self, health: Health, settled: bool = False) -> list[str]:
        """The services that ran before the switch and do not after the way back; not one that the
        owner has taken out of the stack since. One that Docker keeps starting again does not run,
        unless it may have been so before; nor, once the wait for it is over (``settled``), one
        that has not passed its health check: that is the same one, seen between two restarts."""
        switch = self._switch()
        unsure = {*health.restarting, *(health.starting if settled else ())}
        gone = [
            name
            for name in switch.ran or []
            if name not in health.up or (name in unsure and name not in switch.unsteady)
        ]
        if not gone:
            return []
        there = starting.services(self.ctx)
        return [name for name in gone if name in there or not there]

    def owes_the_start(self, started: bool, health: Health) -> bool:
        """Whether the way back has still to start something that ran before the switch: then the
        update stays in flight, and a later run tries again (``waits_unchanged``)."""
        switch = self._switch()
        switch.waits_for = None
        if not started:
            return switch.ran is None or bool(switch.ran)
        if health.running is None:
            return True  # Docker does not say
        lost = self.lost(health, settled=True)
        if lost and health.up:
            switch.waits_for = self.causes(lost)
        return bool(lost)

    def causes(self, lost: list[str]) -> dict[str, str]:
        """``Switch.waits_for``: these services, each with the device it misses."""
        missing = starting.missing_now(self.ctx)
        return {name: missing.get(name, "") for name in sorted(lost)}

    def waits_unchanged(self) -> bool:
        """The way back is complete but for services that did not start when it was tried last, and
        nothing of that has changed: not another one lost, no device that is there again. The
        recovery runs after every run of the update's units and at boot, and leaves it at that;
        the next nightly update tries again, and ``cave update`` by hand."""
        switch = self._switch()
        if not state.waited_for(self.ctx, self.record):
            return False
        health = check_health(self.ctx)
        if not health.up or self.causes(self.lost(health, settled=True)) != switch.waits_for:
            return False
        self.ctx.warn(
            f"The way back to {switch.from_label} is complete but for "
            f"{', '.join(switch.waits_for)}, which did not start when it was tried last, and "
            "nothing has changed since. The rest of the stack is left alone. The next nightly "
            "update tries again, or `sudo ./cave update` now."
        )
        return True

    def note_unwell(self, health: Health) -> None:
        """Tell what is not in order although the update ended well."""
        if not health.healthy:
            self.notes.append(msg("update.unwell", problems=join(health.problems, "; ")))

    # ------------------------------------------------------------------------- the way back
    @_shielded()
    def restart_previous(self, reason: Text, start_only: bool = False) -> int:
        """Nothing changed yet (the snapshot is incomplete or not taken): start the previous
        release again. ``start_only``: an earlier way back did all but that (``start_the_rest``)."""
        ctx, switch = self.ctx, self._switch()
        self.tell("rolling-back")
        ctx.warn(f"Update to {switch.to_release} stopped: {reason}. Starting {switch.from_label}.")
        try:
            state.remove_partial_snapshots(ctx)
        except OSError as error:
            ctx.warn(f"The partial snapshot could not be removed: {error}")
        if start_only:
            problems: list[Text] = []
            started, health = self.start_the_rest()
        else:
            problems = self.check_out_previous()
            started, health = self.start(way_back=True)
        head = self.head("stopped.head", reason)
        if started and not self.blocking(health) and not problems:
            self.note_unwell(health)
            said = msg("stopped.unchanged", head=head, previous=switch.from_label)
            if switch.back:
                said = msg("back.undone", head=head, before=switch.from_label)
            return self.conclude(switch.to_release, "not-updated", NOT_UPDATED, said)
        if switch.repairs and not switch.back:
            self.note_failed(switch.to_release, reason)  # not again every night
        if self.as_before(started, health, problems):
            return self.conclude(
                switch.to_release,
                "not-updated",
                NOT_UPDATED,
                self.not_repaired(head, health),
            )
        retry = self.owes_the_start(started, health)
        return self.broken(head, started, health, problems, retry=retry)

    @_shielded()
    def roll_back(self, reason: Text, start_only: bool = False, *problems: Text) -> int:
        """Stop, put back the snapshot and the previous release, start it and wait.
        ``start_only``: an earlier way back did all but the last (``start_the_rest``), or
        ``problems`` say why the snapshot is not put back now."""
        ctx, record, switch = self.ctx, self.record, self._switch()
        self.tell("rolling-back")
        ctx.warn(f"Update to {switch.to_release} failed: {reason}. Rolling back.")
        switch.phase = state.ROLLING_BACK
        with contextlib.suppress(OSError):  # nothing may keep the way back from going on
            state.forget_proof(ctx)
        if switch.to_release not in record.failed and not switch.back:
            self.note_failed(switch.to_release, reason)
        self.save_quietly()
        if start_only:
            switch.restored = switch.restored or (switch.snapshot is not None and not problems)
            started, health = self.start_the_rest()
        else:
            problems = tuple(self.undo_the_switch())
            started, health = self.start(way_back=True)
        if switch.restored and switch.snapshot is not None:
            self.cleanup = lambda: self.used_up(switch)
            kept = state.aside_of(ctx, switch.snapshot)
            if kept is not None:
                self.notes.append(msg("way_back.replaced_kept", snapshot=kept))
        # Keep the update in flight, so that a later run (the next night, `--recover` once
        # something has changed) goes on with the way back, when the snapshot is still to be put
        # back or something that ran before does not. A run that installs then also looks for a
        # newer release, which may be what starts (leave_what_does_not_start).
        owes_the_start = self.owes_the_start(started, health)
        missing = switch.snapshot is not None and not switch.restored
        retry = owes_the_start or missing
        in_order = health.up and not owes_the_start
        if missing and in_order and (switch.repairs or not self.blocking(health)):
            switch.phase = state.ASKED
        head = self.head("failed.head", reason)
        if started and not self.blocking(health) and not problems:
            self.note_unwell(health)
            if switch.snapshot is None:
                what = msg("rollback.no_snapshot", previous=switch.from_label)
            else:
                what = msg(
                    "rollback.snapshot", previous=switch.from_label, snapshot=switch.snapshot
                )
            return self.conclude(
                switch.to_release,
                "rolled-back",
                ROLLED_BACK,
                msg("back.undone", head=head, before=switch.from_label)
                if switch.back
                else msg("rollback.done", head=head, what=what, release=switch.to_release),
            )
        if self.as_before(started, health, problems):
            return self.conclude(
                switch.to_release,
                "not-repaired",
                ROLLED_BACK,
                self.not_repaired(head, health),
            )
        return self.broken(head, started, health, problems, retry=retry)

    def runs_on_todays_state(self) -> bool:
        """The release from before is checked out and runs in order, and the state from before is
        not back: so an earlier way back has ended, whatever a full disk let it record, since one
        that was cut off leaves services stopped. What runs has learnt since."""
        ctx, switch = self.ctx, self._switch()
        if switch.phase == state.ASKED:
            return True
        name = switch.snapshot
        if switch.phase == state.BEFORE_SWITCH or name is None:
            return False
        head = state.checked_out(ctx, switch.from_commit, edited=True)
        if state.snapshot_put_back(ctx, name) or not head:
            return False
        starting.await_docker(ctx)
        return self.runs_in_order()

    def prepare_to_put_back(self) -> str | None:
        """Everything about putting the snapshot back that can fail for want of room, before
        anything is stopped: the snapshot that takes what is replaced, and the record that a run
        cut off is finished by. Why it cannot be put back, or ``None``."""
        switch = self._switch()
        name = switch.snapshot or ""
        why = state.cannot_put_back(self.ctx, name)
        if why is not None:
            return why
        try:
            self.aside = state.make_aside(self.ctx, name)
            switch.phase = state.ROLLING_BACK
            state.save(self.ctx, self.record)
        except (OSError, CaveError) as error:
            return worded(error)
        return None

    def not_put_back(self, why: str) -> Text:
        switch = self._switch()
        return msg(
            "rollback.put_back_failed",
            snapshot=switch.snapshot,
            cause=why,
            release=switch.to_release,
        )

    def owner_decides(self, choice: str | None) -> int:
        """The snapshot is not back and the stack runs in order (``runs_on_todays_state``)."""
        ctx, switch = self.ctx, self._switch()
        earlier = msg("reason.earlier_way_back")
        if choice == "keep":
            said = msg("way_back.kept", release=switch.to_release, snapshot=switch.snapshot)
            return self.conclude(switch.to_release, "state-kept", OK, said)
        if choice == "snapshot":
            why = self.prepare_to_put_back()
            if why is None:
                return self.roll_back(msg("reason.owner"))
            self.outcome = "broken"
            self.message = msg("way_back.refused", snapshot=switch.snapshot, cause=why)
            ctx.warn(self.message)
            return NOT_UPDATED
        if switch.phase != state.ASKED:  # not told yet, or not recorded
            why = state.cannot_put_back(ctx, switch.snapshot or "") or earlier
            return self.roll_back(earlier, True, self.not_put_back(why))
        self.outcome, self.message = "broken", msg("broken.asks", snapshot=switch.snapshot)
        ctx.warn(f"The update to {switch.to_release} waits for you.{self.message}")
        return OK if self.args.back else BROKEN

    def stopped_on_purpose(self) -> bool:
        return stopped(self.ctx.paths) is not None and check_health(self.ctx).stopped

    def runs_in_order(self) -> bool:
        """Every service that ran before the switch runs, and nothing that counts is wrong with
        the stack (before a repair it was, and may be). Waited for: at boot it is starting, and
        Docker may still be ending a stop."""
        switch = self._switch()
        self.ctx.sleep(STOPPING)
        health = check_health(self.ctx)
        if switch.ran is None or not health.up or self.lost(health):
            return False
        if switch.repairs:
            return True
        health = self.wait_for_the_rest((), self.args.timeout)
        return not self.blocking(health) and not self.lost(health)

    def undo_the_switch(self) -> list[Text]:
        """Stop the stack, put back the snapshot and check out the previous release. What went
        wrong."""
        ctx, switch = self.ctx, self._switch()
        problems: list[Text] = []
        starting.await_docker(ctx)  # it may be starting again (after a power cut)
        # The whole stack is stopped and started again, whatever the switch restarted: what kept
        # running ran nothing the release changes, so starting it again changes nothing, and
        # the way back does not depend on which services the switch had reached.
        down = ctx.compose("down", timeout=DOWN_TIMEOUT)
        if not down.ok:
            ctx.sleep(10)
            down = ctx.compose("down", timeout=DOWN_TIMEOUT)
        if switch.restarts is not None and not switch.restarts:
            # The switch restarted nothing, so it took no snapshot and changed no state: the
            # services that kept running wrote it as they always do.
            if not down.ok:
                ctx.warn(f"The containers could not be stopped: {_tail(down)}.")
        elif not down.ok:
            problems.append(
                msg("rollback.not_put_back", cause=_tail(down), snapshot=switch.snapshot)
            )
        elif switch.snapshot is None:
            problems.append(msg("rollback.no_snapshot_there"))
        elif state.snapshot_put_back(ctx, switch.snapshot):
            # An earlier run put it back already (the disk is the record of that).
            switch.restored = True
        elif state.holds_nothing(ctx, switch.snapshot):
            # Never said to be put back: the state is what the new release left.
            problems.append(
                msg(
                    "rollback.empty_snapshot",
                    snapshot=switch.snapshot,
                    release=switch.to_release,
                )
            )
            switch.restored = True  # nothing in it can be put back; it is used up
        else:
            ctx.say(f"Putting back the snapshot {switch.snapshot} ...")
            try:
                state.restore_snapshot(ctx, switch.snapshot, self.aside)
            except (OSError, ValueError, KeyError, CaveError) as error:
                problems.append(self.not_put_back(worded(error)))
            else:
                switch.restored = True
                self.save_quietly()
        return problems + self.check_out_previous()

    def as_before(self, started: bool, health: Health, problems: Sequence[Text]) -> bool:
        """The way back of an attempt to repair is complete, and the release from before runs as
        it did: not healthy, and with every service that ran before."""
        switch = self._switch()
        return (
            switch.repairs
            and started
            and bool(health.running)
            and not self.lost(health, settled=True)
            and not problems
        )

    def head(self, key: str, reason: Text) -> Text:
        """How the message about a switch that failed begins: ``key``, or a way back's own."""
        switch = self._switch()
        if switch.back:
            key = "back.failed_head"
        return msg(key, release=switch.to_release, reason=reason)

    def used_up(self, switch: state.Switch) -> None:
        """After the way back is recorded: remove what it set aside and the snapshot it put back,
        and one from before the update that a failed ``--back`` had taken entries from."""
        for name in (switch.snapshot, switch.put_back):
            if name is not None and (name == switch.snapshot or not state.is_whole(self.ctx, name)):
                state.discard_after_restore(self.ctx, name)

    def not_repaired(self, head: Text, health: Health) -> Text:
        switch = self._switch()
        if switch.back:
            return msg(
                "back.undone_unwell",
                head=head,
                before=switch.from_label,
                problems=join(health.problems, "; "),
                operations=OPERATIONS,
            )
        return msg(
            "rollback.as_before",
            head=head,
            previous=switch.from_label,
            problems=join(health.problems, "; "),
            release=switch.to_release,
            operations=OPERATIONS,
        )

    def finish_interrupted(self) -> int:
        switch = self._switch()
        self.ctx.warn(
            f"An update from {switch.from_label} to {switch.to_release}, started "
            f"{switch.started}, was interrupted ({switch.phase}). Finishing it first."
        )
        starting.await_docker(self.ctx)
        if self.had_ended_well() or self.cannot_go_back():
            return self.ended_well(switch)
        ended = state.ended(self.record)  # not an interruption: an earlier run could not finish
        if switch.phase == state.BEFORE_SWITCH:
            # The new release never ran: there is nothing to undo, only something to start.
            if not ended:
                self.ctx.sleep(STOPPING)
            key = "reason.earlier_start" if ended else "reason.killed_before"
            return self.restart_previous(msg(key), self.previous_checked_out())
        name, problems = switch.snapshot, []
        # A switch that restarted nothing has no snapshot: its way back had begun once the record
        # says so.
        needs_none = switch.restarts is not None and not switch.restarts
        if needs_none and switch.phase == state.SWITCHING and self.runs_in_order():
            # Only the checkout has changed, and nothing that runs reads what changed in it.
            start_only = not self.check_out_previous()
        elif needs_none or name is None or state.snapshot_put_back(self.ctx, name):
            # The containers were stopped before the snapshot went back, so what runs runs the
            # previous release; a run cut off since may have left Docker stopping one of them.
            began = name is not None or switch.phase == state.ROLLING_BACK
            start_only = began and self.previous_checked_out()
        else:
            why = self.prepare_to_put_back()
            # With the release from before checked out, an earlier way back has ended, and today's
            # state is not replaced unless it is kept.
            start_only = why is not None and state.checked_out(
                self.ctx, switch.from_commit, edited=True
            )
            if why is not None and start_only:
                problems = [self.not_put_back(why), *self.check_out_previous()]
        if start_only and not needs_none and not ended:
            self.ctx.sleep(STOPPING)
        key = "reason.earlier_way_back" if ended else "reason.killed_during"
        return self.roll_back(msg(key), start_only, *problems)

    def previous_checked_out(self) -> bool:
        """Whole; a file edited while a service is waited for is the owner's."""
        switch = self._switch()
        return state.checked_out(self.ctx, switch.from_commit, edited=bool(switch.waits_for))

    def had_ended_well(self) -> bool:
        """The switch in flight had passed its health check, and only its record is missing (a full
        disk). As after any install, what has gone wrong since is told and takes nothing back, and
        a file edited since stays. One cut off before that check had ended was never found
        healthy, however it looks now, and goes back."""
        ctx, switch = self.ctx, self._switch()
        if switch.phase != state.SWITCHING or state.proven(ctx) != switch.to_commit:
            return False
        if not state.checked_out(ctx, switch.to_commit, edited=True):
            return False
        ctx.say(f"{switch.to_release} had been found healthy: it stays.")
        self.after = self.wait_for_the_rest((), self.args.timeout)
        return True

    def cannot_go_back(self) -> bool:
        """Cut off before the health check had ended, and the snapshot cannot be put back: the
        release from before would run on the state the new one left. The new release, checked out
        whole, gets the health check now, and stays when it passes."""
        ctx, switch = self.ctx, self._switch()
        name = switch.snapshot
        if switch.phase != state.SWITCHING or name is None or state.snapshot_put_back(ctx, name):
            return False
        why = state.cannot_put_back(ctx, name)
        if why is None or not state.checked_out(ctx, switch.to_commit) or not self.runs_in_order():
            return False
        health = self.wait_for_the_rest((), self.args.timeout)  # before a repair too
        if self.blocking(health):
            return False
        self.after = health
        self.notes.append(msg("way_back.impossible", snapshot=name, cause=why))
        return True

    def leave_what_does_not_start(self, status: int) -> int:
        """After ``state.only_the_start_is_left``: nothing of the way back is lost when another
        release takes its place. A newer release may be what starts, and with
        ``--back`` the one before. Until its switch begins the earlier one stays in flight, and
        without one the run ends as its way back did."""
        ctx, args, record = self.ctx, self.args, self.record
        if args.auto and button.auto_updates_off(ctx.env):
            return status
        switch, result, message = self._switch(), record.last_result, self.message
        self.unfinished, self.notes, self.cleanup = switch, [], None
        if switch.restored:
            self.used_up(switch)
        self.clean_leftovers()
        if args.back:
            ended = self.go_back(args.state)
        else:
            ctx.say("The installed release does not start: looking for a newer one ...")
            ended = self.look_for_a_newer_one()
        if self.attempted:
            return ended
        record.last_result = result
        self.save_quietly()
        if self.outcome == "no-op":
            self.outcome, self.message = "broken", message
        return ended if args.back else status

    def finish_owed_start(self, what: str) -> int:
        """A restore or ``--undo`` put the state in place but was cut off before it started the
        stack: start it now, and only then remove the marker."""
        ctx = self.ctx
        # Read while the marker is there: a healthy start removes it.
        archive = _server.restore_start_owed_archive(ctx)
        undone = _server.restore_start_owed_after_undo(ctx)
        self.tell("starting")
        ctx.warn(f"{what[0].upper()}{what[1:]} was cut off before it started the stack.")
        with _shielded():
            started, health = self.start()
        if started and health.healthy:
            (_server.ops_dir(ctx) / _server.RESTORE_MARKER).unlink(missing_ok=True)
        elif started:
            # As at the end of the restore itself: until the stack is healthy, `--undo` can
            # still take a restore back (an undo's marker goes).
            _server.mark_restore_started(ctx)
        key = "owed.head.undo" if undone else "owed.head.restore"
        head = msg(key, archive=archive)
        if started and health.healthy:
            return self.conclude(None, "start-finished", OK, msg("owed.started", head=head))
        if started:
            undo = (
                msg("owed.undo_hint") if _server.restore_unconfirmed(ctx) is not None else join([])
            )
            return self.conclude(
                None,
                "start-finished",
                BROKEN,
                msg(
                    "owed.unhealthy",
                    head=head,
                    state=health.describe(),
                    undo=undo,
                    operations=OPERATIONS,
                ),
            )
        return self.conclude(
            None,
            "start-owed",
            BROKEN,
            msg(
                "owed.nothing_running",
                head=head,
                problems=join(health.problems, "; "),
                operations=OPERATIONS,
            ),
        )

    def check_out_previous(self) -> list[Text]:
        """Check out exactly the previous release, whatever an interrupted checkout left.

        Files are removed only after a forward checkout may have run (the switch had begun),
        and only those whose content is the new release's own.
        """
        switch = self._switch()
        self.ctx.say(f"Checking out {switch.from_label} ...")
        error, kept, removed = _server.check_out_exactly(
            self.ctx,
            switch.from_commit,
            switch.to_commit,
            remove_added=switch.phase != state.BEFORE_SWITCH,
        )
        if kept:
            self.notes.append(msg("way_back.left", files=", ".join(kept)))
        if removed:
            self.notes.append(
                msg("way_back.removed", release=switch.to_release, files=", ".join(removed))
            )
        if error is None:
            return []
        return [msg("way_back.checkout_failed", previous=switch.from_label, cause=error)]

    def start(self, way_back: bool = False) -> tuple[bool, Health]:
        """Start the checkout (one retry) and wait until healthy. On a switch's ``way_back`` what
        cannot be started together is started one by one, so that no service stays down because of
        another; and the wait ends once nothing that counts is wrong (``blocking``) with those
        that did start."""
        ctx = self.ctx
        if way_back:
            starting.await_docker(ctx)
        ctx.say("Starting the stack ...")
        clear_stopped(ctx.paths, ctx.wall())
        radio.prepare(ctx)
        result, not_started = starting.up(ctx, timeout=UP_TIMEOUT)
        if not result.ok:
            ctx.sleep(10)
            result, not_started = starting.up(ctx, timeout=UP_TIMEOUT)
        started, failed = result.ok, starting.NotStarted()
        if not started and way_back:
            ctx.warn(f"The stack did not start: {_tail(result)}. Starting each service by itself.")
            started, failed, not_started = starting.each(ctx, timeout=UP_TIMEOUT)
        if not way_back:
            if not started:
                return False, Health(False, (msg("start.up_failed", cause=_tail(result)),))
            ctx.say("Waiting until healthy ...")
            return True, starting.wait(ctx, not_started, self.args.timeout)
        self.tell_not_started(not_started)
        if not started:
            return False, Health(False, (msg("start.up_failed", cause=_tail(result)),))
        return True, self.wait_for_the_rest(failed, self.args.timeout)

    def not_started(self, health: Health) -> list[str]:
        """What a way back that was cut off may not have reached: what ran before the switch and
        does not; every service of the heating's when none did or that is not known (a release
        that repairs starts them all); and a service the heating does not need that was in order."""
        switch = self._switch()
        aside = [name for name in health.parts if name in NOT_FOR_THE_HEATING]
        missing = [name for name in aside if name not in switch.unwell]
        if not switch.ran:
            there = starting.services(self.ctx)
            missing += [n for n in there if n not in health.up and n not in NOT_FOR_THE_HEATING]
        return missing + self.lost(health)

    def start_the_rest(self) -> tuple[bool, Health]:
        """The state and the release are back, and an earlier run left something not started:
        start that, without stopping or touching anything that runs."""
        ctx = self.ctx
        health = check_health(ctx)
        if health.running is None:
            return True, health  # Docker does not say what runs, so nothing is touched
        if not health.up:
            return self.start(way_back=True)
        clear_stopped(ctx.paths, ctx.wall())
        rest = self.not_started(health)
        if not rest:
            return True, self.wait_for_the_rest((), self.args.timeout)
        ctx.say(f"Starting {', '.join(rest)}; what runs is left alone ...")
        failed = starting.alone_each(ctx, rest, timeout=UP_TIMEOUT)
        aside = {name: failed.pop(name) for name in NOT_FOR_THE_HEATING if name in failed}
        self.tell_not_started(aside)
        lost = [name for name in rest if name not in NOT_FOR_THE_HEATING]
        if not lost:
            return True, self.wait_for_the_rest((), min(SETTLE, self.args.timeout))
        for name, cause in failed.items():
            ctx.warn(f"{name} did not start: {cause}.")
        if len(failed) == len(lost):
            return True, check_health(ctx)
        # What starts and exits again is found every night: no long wait for it.
        patience = self.args.timeout if HOME_ASSISTANT in lost else SETTLE
        return True, self.wait_for_the_rest(failed, min(patience, self.args.timeout))

    def wait_for_the_rest(self, failed: Collection[str], timeout: float) -> Health:
        """Wait until nothing that counts is wrong with the services that did start; the verdict
        is then on all of them."""
        ctx = self.ctx
        ctx.say("Waiting until healthy ...")
        health = wait_healthy(
            ctx,
            timeout=timeout,
            enough=lambda found: not self.blocking(found, failed),
            without=failed,
        )
        return check_health(ctx) if failed else health

    def broken(
        self,
        head: Text,
        started: bool,
        health: Health,
        problems: Sequence[Text],
        retry: bool = False,
    ) -> int:
        """The loud ending: the previous release is not back healthy, or nothing runs.

        ``retry`` keeps the update in flight, so that the way back is tried again."""
        switch = self._switch()
        listed = join(problems, "; ")
        also = msg("broken.also", problems=listed) if problems else join([])
        if not started:
            message = msg(
                "broken.nothing_running",
                head=head,
                previous=switch.from_label,
                problems=join(health.problems, "; "),
                also=also,
                operations=OPERATIONS,
            )
        elif not health.healthy:
            message = msg(
                "broken.unhealthy",
                head=head,
                previous=switch.from_label,
                problems=join(health.problems, "; "),
                also=also,
                operations=OPERATIONS,
            )
        else:
            message = msg(
                "broken.not_clean",
                head=head,
                previous=switch.from_label,
                problems=listed,
                operations=OPERATIONS,
            )
        if problems:
            switch.waits_for = None  # not only the start is left
        if switch.phase == state.ASKED:
            message = join([message, msg("broken.asks", snapshot=switch.snapshot)])
        elif retry and switch.waits_for:
            services = ", ".join(switch.waits_for)
            message = join([message, msg("broken.retry_start", services=services)])
        elif retry:
            message = join([message, msg("broken.retry")])
        return self.conclude(switch.to_release, "broken", BROKEN, message, keep_switch=retry)

    # ---------------------------------------------------------------------------- reporting
    def save_quietly(self) -> bool:
        """Write the record; on the way back a full disk must not stop the stack from starting."""
        try:
            state.save(self.ctx, self.record)
        except OSError as error:
            self.ctx.warn(f"The update record could not be written: {error}")
            return False
        return True

    def _switch(self) -> state.Switch:
        if self.record.switch is None:
            raise CaveError("internal error: no update in flight")
        return self.record.switch

    def step_note(self) -> Text | None:
        """What a release that no update jumps over changes about the next one. Of one that failed
        or was left, whichever run finds it: what the message says of a failed release, that a
        newer one ends the wait, is not so for it."""
        step = button.next_step(self.ctx, _server.git) if self.record.failed else None
        if step is not None and step[0].tag in self.record.failed:
            return msg("update.step_failed", step=step[0], newest=step[1])
        return self.step

    def conclude(
        self, tag: str | None, outcome: str, status: int, message: Text, keep_switch: bool = False
    ) -> int:
        record = self.record
        if record.switch is not None and record.switch is self.unfinished:
            keep_switch = True  # nothing was switched since: it is still to be finished
        if not keep_switch:
            record.switch = None
        step = self.step_note()
        notes = self.notes if step is None else [*self.notes, step]
        if notes:
            message = join([message, msg("update.note", notes=join(notes, "; "))])
        try:
            state.prune_snapshots(self.ctx)  # after every outcome, the newest two are kept
        except OSError as error:
            self.ctx.warn(f"Old snapshots could not be removed: {error}")
        record.last_result = {
            "time": state.now(),
            "outcome": outcome,
            "release": tag,
            "message": message,
            "status": status,
        }
        if outcome == "installed" and self.restarted is not None:
            record.last_result["restarted"] = self.restarted
        record.last_check = {"time": state.now(), "message": message}
        if not self.save_quietly():
            message = join([message, msg("update.record_unwritten")])
        elif not keep_switch and self.cleanup is not None:
            # Only now that the outcome is recorded may the used-up snapshot go.
            try:
                self.cleanup()
            except OSError as error:
                self.ctx.warn(f"The used-up snapshot could not be removed: {error}")
        self.outcome, self.message = outcome, message
        (self.ctx.say if status == OK else self.ctx.warn)(message)
        rests = record.switch is not None and state.at_rest(self.ctx, record)
        if status == BROKEN and rests and self.waits_as_before():
            self.ctx.journal(f"{TITLE}: {message}")  # told when it began
            return status
        # A note or an unwritten record (a full disk) adds its key, so it comes at once.
        notify(
            self.ctx,
            TITLE,
            message,
            later=outcome == "installed" and can_wait(message, INSTALLED_WAITS),
        )
        if status in (ROLLED_BACK, BROKEN) and not self.watch_ends_it(status):
            headline, happened = WARNINGS.get(outcome, WARNINGS["broken"])
            alert.warn_owner(
                self.ctx,
                "update",
                headline,
                happened,
                about_the_stack=status == BROKEN and not rests,
                about_the_update=rests,
            )
        return status

    def waits_as_before(self) -> bool:
        """The run found a way back that waited for services to start, and leaves it waiting for
        the same with nothing else wrong: one message when that begins and one when it ends, not
        one a night. An alert that did not arrive then is ``cave watch``'s to send."""
        if self.waited is None or not self.waited[1]:
            return False
        switch, services = self.waited
        if self.record.switch is not switch or switch.waits_for != services:
            return False
        return not self.blocking(check_health(self.ctx, without=services), services)

    def watch_ends_it(self, status: int) -> bool:
        """The way back that waited has ended: the watch sends the all-clear of its alert."""
        if status != ROLLED_BACK or self.waited is None or not self.waited[1] or self.attempted:
            return False
        return alert.load_memory(self.ctx.paths, self.ctx.wall()).update_alerted is not None

    def not_updated(
        self, tag: str | None, outcome: str, message: Text, remember: bool = False
    ) -> int:
        if self.back is not None:
            message = msg("back.refused", release=tag, said=message)
        elif remember and tag is not None:
            self.note_failed(tag, message)
        return self.conclude(tag, outcome, NOT_UPDATED, message)

    def no_op(self, message: str, make_dashboard: bool = False) -> int:
        """Nothing to do: the journal and the record, but no notification (docs/operations.md).
        ``make_dashboard``: a run that found nothing to install makes an owed heating dashboard."""
        self.record.last_check = {"time": state.now(), "message": message}
        if not self.save_quietly():
            message = join([message, msg("update.record_unwritten")])
        self.outcome, self.message = "no-op", message
        self.ctx.say(message)
        self.ctx.journal(f"{TITLE}: {message}")
        if make_dashboard:
            self.refresh_dashboard()
            if self.message != message:  # the dashboard failed: `status` shows it too
                self.record.last_check = {"time": state.now(), "message": self.message}
                self.save_quietly()
        return OK

    def refresh_dashboard(self, release: str | None = None) -> None:
        """Regenerate the heating dashboard if it is owed (``_update_dashboard``), with the
        checked-out release's generator, from the applied copies; never the edited files. Only
        with no update in flight and no restore unfinished. Its failure is added to the message
        (which the Install button's last request shows) and changes no outcome."""
        note = dashboard.refresh(self.ctx, TITLE, release)
        if note is not None:
            self.message = f"{self.message} {note}".strip()

    # ---------------------------------------------------------------------------------- helpers
    def clean_leftovers(self) -> None:
        state.remove_partial_snapshots(self.ctx)
        # A copy left behind is removed through open directories as well (nofollow.remove_tree).
        try:
            for name in ("tmp", "discard", RECORDER_DIR, precheck.PRECHECK_DIR, _server.CHECK_DIR):
                nofollow.remove_tree(_server.ops_dir(self.ctx) / name, self.ctx.paths.data)
        except nofollow.NotRegularFile as error:
            raise CaveError(f"Not updating: {error}.") from error

    def git_lines(self, *args: str) -> list[str]:
        result = _server.git(self.ctx, *args)
        if not result.ok:
            raise CaveError(msg("error.git_failed", command=" ".join(args), cause=_tail(result)))
        return [line.strip() for line in result.stdout.splitlines() if line.strip()]

    def label(self) -> str:
        """What the checkout is called in messages and in a snapshot's name (``git describe``)."""
        described = button.describe(self.ctx, _server.git)
        if not described.ok or not described.stdout.strip():
            command = "describe --tags --always"
            raise CaveError(msg("error.git_failed", command=command, cause=_tail(described)))
        return str(described.stdout.strip())

    def git_value(self, *args: str) -> str:
        lines = self.git_lines(*args)
        if not lines:
            raise CaveError(msg("error.git_empty", command=" ".join(args)))
        return lines[0]
