"""``cave update``: install the newest release, and roll back if it is not healthy.

Concept section 9, in this order, holding the lock of section 4.5:

1. Fetch the tags and find a release newer than the installed one, skipping one that failed
   before unless ``--force``.
2. **Before anything is touched:** the running stack must be healthy; the checkout must have no
   local changes; there must be room for the snapshot. The new release is exported into
   ``CAVE_DATA/.cave/ops/tmp/release``, its images are pulled, and the Home Assistant
   configuration, the applied ``heating.yaml`` and, in a home with costs, a garage door,
   cooling, lamps, laundry or a floor plan, the applied ``costs.yaml``, ``garage.yaml``,
   ``cooling.yaml``, ``lamps.yaml``, ``laundry.yaml`` and ``plan.yaml`` are validated by that
   release in its image; Home Assistant's own check on a copy of the state, never on the live
   ``/config`` (``_update_precheck``).
   A failure here costs no downtime. Last, ``_update_plan`` finds out, by content, which
   services run anything the release changes.
3. **The switch:** stop what has to restart, snapshot the state it writes, check out the
   release, start what was stopped, wait for healthy. What has to restart is the whole stack, as
   before work package 47, when every service or anything outside the services changes; some
   services, whose state entries alone the snapshot copies while the others keep running; or
   none, when no service runs anything the release changes: then nothing is stopped, no snapshot
   is taken (with the services writing, it could not be consistent, and nothing it would keep
   is changed by the switch), and the switch is the checkout and a look at the health.
4. **On failure:** stop the whole stack, put back the snapshot (if one was taken) and the
   previous release, start, wait for healthy. If even that is not healthy, the previous release
   is left running and the message says so.
5. **After an install,** once it is recorded: the new release's generator makes the heating
   dashboard and the lamps' automations from the applied copies, and Home Assistant reloads its
   automations when those changed (``_update_dashboard``). That changes no outcome; a failure is
   notified once per release. ``--recover`` and a run that finds nothing to install make a
   dashboard and automations that are owed (a regeneration or reload cut off or failed, a
   restore).

Every step that changes something is announced in ``CAVE_DATA/.cave/ops/update.json`` first, so
that a run after a kill or a power cut (``cave update --recover``, which systemd runs at boot and
after the update service stops) finishes the job: an update interrupted before the snapshot was
complete starts the previous release again; one interrupted later is rolled back.

Every run that holds the lock also writes the release file for Home Assistant (concept section
4.6, ``_update_button``): when it starts, at each stage (``checking``, ``preparing``,
``switching``, ``starting``, ``rolling-back``) and at its end. A write that fails is a warning and
changes nothing else. Run as root, every run first puts the two directories of section 4.6 right,
renews the release check's timer when it is still an earlier release's and no switch or restore is
left to finish (``--recover`` after the update that brings the new one included), and says, once
per installed release, when the Install button is not set up.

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

docs/operations.md explains every outcome to the owner. Exit status: 0 installed or nothing to
do; 1 not updated, the previous release runs as before; 2 the release failed and was rolled
back, the previous release runs healthy; 3 the previous release could not be brought back
healthy, or nothing runs: act now.
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import re
import signal
import tarfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from types import FrameType
from typing import Any

from .. import alert, cooling, costs, garage, lamps, laundry, logins, nofollow, radio
from .. import plan as floor_plan
from ..container import run_in_homeassistant
from ..context import Context
from ..errors import CaveError
from ..ha import read_token
from ..health import Health, check_health, wait_healthy
from ..heating import validation_result
from ..lock import CHECK_NAME, Lock, LockBusy, holder_words
from ..notify import notify
from ..paths import CONTAINER_CONFIG
from ..pull import pull
from ..records import clear_stopped, stopped
from ..runner import Result
from ..runner import tail as _tail
from . import _images, _releases, _server
from . import _update_button as button
from . import _update_dashboard as dashboard
from . import _update_plan as planning
from . import _update_precheck as precheck
from . import _update_state as state
from ._common import require_initialised

HELP = "Install the newest release: validate it first, then switch with a snapshot and roll back"

TITLE = "cave update"
UPDATE_PROJECT = "cave-update"
"""The Compose project of the one-off checks with the exported release; never the home's."""

OK, NOT_UPDATED, ROLLED_BACK, BROKEN = 0, 1, 2, 3

WARNINGS = {
    "rolled-back": (
        "update rolled back",
        "A new release failed and was rolled back: the previous release runs again, with the "
        "state from before the update.",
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
HEALTH_POLL = 2.0
"""Seconds between two looks at the stack while a switch waits for it to become healthy: Home
Assistant's own check probes every 5 seconds while it starts (compose.yaml)."""
RECOVER_WAIT = 4 * 3600.0
"""How long ``--recover`` waits for the lock (a backup may hold it at boot)."""
DISK_MARGIN = 256 * 1024 * 1024
OPERATIONS = "docs/operations.md"
DOCKER_TIMEOUT = 120.0
COULD_NOT_RUN = {
    124: "it timed out",
    125: "Docker could not run the container",
    126: "the command could not be executed",
    127: "the command was not found",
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
    parser.add_argument(
        "--timeout",
        type=float,
        default=900.0,
        metavar="SECONDS",
        help="how long a started release may take to become healthy (default 900)",
    )


# The file a person edits for each validator that can refuse an applied copy.
EDITED_FILES = {
    "validator": "cave/heating.yaml",
    "costs validator": "cave/costs.yaml",
    "garage validator": "cave/garage.yaml",
    "cooling validator": "cave/cooling.yaml",
    "lamps validator": "cave/lamps.yaml",
    "laundry validator": "cave/laundry.yaml",
    "plan validator": "cave/plan.yaml",
}

# The validator's own words for a file it could not open (cave_heating/schema.py, read_file):
# "The file <path> does not exist." and "The file <path> cannot be read: [Errno ...]". A file
# that opens but is not UTF-8 is also "cannot be read", but without "[Errno": that is a problem
# of the file itself, a rejection.
_FILE_NOT_THERE = re.compile(
    r"^the file \S+ (does not exist\.?$|cannot be read: \[Errno )", re.MULTILINE | re.IGNORECASE
)


def could_not_run(result: Result, what: str) -> str | None:
    """Why a check in the new image did not run at all, or ``None`` when it ran and rejected.

    The validator and Home Assistant's ``check_config`` exit with 1 for a file they reject and
    write no traceback. Anything else (124 a timeout, 125-127 Docker or the command, 2 the
    validator called wrongly, a traceback, a missing module) says nothing about the file.
    """
    output = result.output
    if "No module named" in output:
        return f"the {what} is not in this release"
    if result.returncode == 1 and _FILE_NOT_THERE.search(output):
        # The validator exits 1 also when it cannot find or read the file it was given: then it
        # judged nothing, and the owner must not be told to edit the file.
        return f"the {what} could not read the file it was given"
    if result.returncode == 1 and "Traceback" not in output:
        return None
    return COULD_NOT_RUN.get(result.returncode, f"exit status {result.returncode}")


def auto_updates_off(env: dict[str, str]) -> bool:
    return env.get("CAVE_AUTO_UPDATE", "1").strip().lower() in ("0", "false", "no", "off")


@contextmanager
def _terminate_as_exit() -> Iterator[None]:
    """Turn SIGTERM (``systemctl stop``, shutdown) into ``SystemExit``, so that a switch in
    progress is rolled back instead of leaving the stack stopped."""

    def handler(signum: int, frame: FrameType | None) -> None:
        raise SystemExit(128 + signum)

    try:
        previous = signal.signal(signal.SIGTERM, handler)
    except ValueError:  # not the main thread
        yield
        return
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, previous)


@contextmanager
def _shielded() -> Iterator[None]:
    """Ignore Ctrl-C and SIGTERM while the way back runs: interrupting it would leave the stack
    stopped. systemd's TimeoutStopSec still ends it by SIGKILL, and ExecStopPost then repeats it."""
    try:
        previous = {
            number: signal.signal(number, signal.SIG_IGN)
            for number in (signal.SIGINT, signal.SIGTERM)
        }
    except ValueError:  # not the main thread
        yield
        return
    try:
        yield
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)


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


def run(ctx: Context, args: argparse.Namespace) -> int:
    require_initialised(ctx)
    if args.force and (args.check or args.request):
        raise CaveError("--force goes with neither --check nor --request. Nothing was changed.")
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
        message = f"Not updated: {busy}. Nothing was changed."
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
        if not args.recover and not (args.auto and auto_updates_off(ctx.env)):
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
        message = (
            f"The Install button in Home Assistant is not set up: {found.problem()}. "
            f"`{button.PROVISION}` sets it up; until then Home Assistant refuses Install and the "
            "check for updates, and the nightly update and `sudo ./cave update` work as before."
        )
        ctx.warn(message)
        release = (offered.installed if offered else None) or "no release"
        if button.notified_release(ctx) == release:
            ctx.journal(f"{TITLE}: {message}")
            return
        notify(ctx, TITLE, message)  # which writes the journal line too
        button.remember_notified(ctx, release)
    except OSError as error:
        ctx.warn(f"Whether the Install button was reported could not be recorded: {error}.")


class _CheckTooLong(Exception):
    """The release check's alarm: it ran for ``CHECK_LIMIT`` seconds."""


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
        offered = button.offer(ctx, _server.git, record.failed)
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
        auto_update=not auto_updates_off(ctx.env),
        button=button.button_state(ctx),
        run=None,
    )
    try:
        button.write_status_file(ctx.paths, button.RELEASE_FILE, document)
    except OSError as error:
        ctx.warn(f"Release check: the release file could not be written: {error}.")
        return CHECK_FAILED
    if not fetched.ok:
        return CHECK_FAILED
    if offered.latest != offered.installed:
        ctx.say(f"Release check: {offered.latest} is available ({offered.installed} is installed).")
    else:
        ctx.say(
            f"Release check: no newer release ({offered.installed or 'no release'} is installed)."
        )
    return CHECKED


class _RequestRun:
    """``cave update --request``, as root: steps 1 to 6 of concept section 4.6. ``last`` is what
    ``last-request.json`` says; the request service is its only writer."""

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
                message = (
                    f"Not updated: {holder} held the lock for {INSTALL_WAIT / 60:.0f} minutes, so "
                    f"{release} was not installed. Nothing was changed; press Install again."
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
            message = update.message
            if not update.judged:
                message += (
                    f" The request for {release} was not carried out and is not tried again: "
                    "press Install again."
                )
            self.write(
                outcome=request_outcome(update, status),
                message=message,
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
        installed = _releases.newest(
            button.git_lines(
                ctx, _server.git, "tag", "--list", _releases.TAG_PATTERN, "--merged", head
            )
        )
        asked = _releases.parse_tag(release)
        if installed is not None and asked is not None and asked <= installed:
            raise button.Refused("its release is not newer than the installed one", **known)
        if release in record.failed:
            raise button.Refused("its release failed before and is skipped", **known)
        listed = [version.tag for version in button.newer_on_main(ctx, _server.git, installed)]
    except CaveError:
        raise button.Refused(
            "its release could not be compared with the releases listed here", **known
        ) from None
    if release not in listed:
        raise button.Refused("its release is not a release on main that is listed here", **known)
    # The release itself has not failed, so there is a choice.
    chosen = next(tag for tag in listed if tag not in record.failed)
    if release != chosen:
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
        self.notes: list[str] = []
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

    def tell(self, stage: str | None) -> None:
        """Write the release file: this run at ``stage``, or with ``None`` its end. While an update
        is in flight, ``installed`` is the release it started from, never a half-switched
        checkout. A failure is a warning and changes nothing else."""
        ctx = self.ctx
        now = ctx.wall()
        if stage != self.stage:
            self.stage, self.since = stage, now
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
                }
            )
            document = button.release_document(
                self.offered,
                written=now,
                checked=self.checked,
                auto_update=not auto_updates_off(ctx.env),
                button=self.button,
                run=run,
            )
            button.write_status_file(ctx.paths, button.RELEASE_FILE, document)
        except (CaveError, OSError) as error:
            ctx.warn(f"The release file for Home Assistant was not written: {error}.")

    # ---------------------------------------------------------------------------- the run
    def run(self) -> int:
        ctx, args, record = self.ctx, self.args, self.record
        if record.problem:
            ctx.warn(record.problem)
        self.tell("checking")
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
                f"Not updating: a restore of {restoring} was interrupted, and the state may be "
                "half restored. " + _server.RESTORE_WAY_OUT + " Nothing was changed.",
                keep_switch=True,
            )
        if record.switch is not None:
            return self.finish_interrupted()
        if args.recover:
            self.refresh_dashboard()
            ctx.say("No interrupted update: nothing to recover.")
            return OK
        if args.auto and auto_updates_off(ctx.env):
            return self.no_op("Automatic updates are off (CAVE_AUTO_UPDATE=0); nothing was done.")
        self.clean_leftovers()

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
                f"Could not fetch releases: {_tail(fetched)}. Nothing was changed; the next run "
                "tries again.",
            )
        self.checked = button.iso(ctx.wall())
        self.offered = None  # the fetch may have brought new releases
        try:
            installed = _releases.newest(
                self.git_lines("tag", "--list", _releases.TAG_PATTERN, "--merged", "HEAD")
            )
            newer = self.newer_on_main(installed)
        except CaveError as error:
            return self.not_updated(None, "fetch-failed", f"Could not list the releases: {error}.")
        if self.target is not None:
            self.judged = True
            other = self.not_the_request(self.target, installed, newer)
            if other is not None:
                return self.not_updated(self.target, "not-the-request", other)
        if not newer:
            return self.no_op(
                f"Up to date: {installed or 'no release'} is installed, there is no newer release.",
                make_dashboard=True,
            )
        newest = newer[0]
        # The newest release that has not failed before: one that failed is skipped, but a release
        # between it and the installed one is still installed. --force takes the newest.
        chosen = (
            newest
            if args.force
            else next((version for version in newer if version.tag not in record.failed), None)
        )
        skipped = [version for version in newer if chosen is None or version > chosen]
        said = "; ".join(
            f"{version} failed on {record.failed[version.tag].get('time')} "
            f"({record.failed[version.tag].get('reason')})"
            for version in skipped
        )
        if chosen is None:
            return self.no_op(
                f"{said} and {'is' if len(skipped) == 1 else 'are'} skipped until a newer release "
                "appears or `sudo ./cave update --force` is run.",
                make_dashboard=True,
            )
        if skipped:
            ctx.say(f"{said}: skipped. {chosen} is the newest release that has not failed.")
            self.notes.append(
                f"{', '.join(str(version) for version in skipped)} failed before and "
                f"{'was' if len(skipped) == 1 else 'were'} skipped; {chosen} is the newest release "
                "that has not failed (`sudo ./cave update --force` tries the newest)"
            )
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
        self, target: str, installed: _releases.Version | None, newer: list[_releases.Version]
    ) -> str | None:
        """Why the release a request names is not the one this run would install, or ``None``
        when it is (concept section 4.6, step 5). The request's release is only compared with
        the releases listed here; it is never passed to a command."""
        failed = self.record.failed
        chosen = next((version for version in newer if version.tag not in failed), None)
        if chosen is not None and chosen.tag == target:
            return None
        head = f"Not updated: Home Assistant asked for {target}, but"
        listed = [version.tag for version in newer]
        if installed is not None and target == installed.tag:
            return f"{head} it is installed already. Nothing was changed."
        if target in listed and target in failed:
            return (
                f"{head} it failed before ({failed[target].get('time')}) and is skipped. Nothing "
                "was changed; `sudo ./cave update --force` on the server tries it again."
            )
        if target not in listed:
            return (
                f"{head} it is not a release on main newer than the installed "
                f"{installed or 'checkout'}. Nothing was changed."
            )
        return (
            f"{head} a newer release, {chosen}, has appeared since the button was shown. Nothing "
            f"was changed; Home Assistant offers {chosen} now: open its entry again to read its "
            "release notes, and press Install again."
        )

    # ---------------------------------------------------------------- before anything is touched
    def install(self, tag: str) -> int:
        ctx = self.ctx
        self.tell("preparing")
        try:
            to_commit = self.git_value("rev-parse", "--verify", f"{tag}^{{commit}}")
            from_commit = self.git_value("rev-parse", "--verify", "HEAD")
            from_label = self.git_value("describe", "--tags", "--always")
        except CaveError as error:
            return self.not_updated(tag, "refused", f"Not updating to {tag}: {error}")

        ctx.say(f"Checking the running stack before updating {from_label} to {tag} ...")
        health = check_health(ctx)
        if not health.healthy:
            return self.not_updated(
                tag,
                "refused",
                f"Not updating to {tag}: the running stack is {health.describe()}. An unhealthy "
                "stack is left alone, because a rollback could only return to it. Nothing was "
                f"changed. See {OPERATIONS}, 'The running stack is not healthy'.",
            )
        try:
            has_token = read_token(ctx.paths) is not None
        except CaveError as error:
            return self.not_updated(tag, "refused", f"Not updating to {tag}: {error}")
        if not has_token:
            message = (
                "there is no script token yet (`./cave bootstrap` creates it), so the health "
                "check cannot tell a Home Assistant in recovery mode from a working one, and a "
                "broken release could pass as healthy"
            )
            if self.args.auto or self.kind == "request":
                how = "automatically" if self.args.auto else "from Home Assistant"
                return self.not_updated(
                    tag,
                    "refused",
                    f"Not updating to {tag} {how}: {message}. Nothing was changed. Run "
                    "`sudo ./cave update` by hand to update anyway.",
                )
            ctx.warn(f"Warning: {message}.")

        elsewhere = _server.entries_elsewhere(ctx)
        if elsewhere:
            return self.not_updated(
                tag,
                "refused",
                f"Not updating to {tag}: {', '.join(elsewhere)} in {ctx.paths.data} is on another "
                "file system than the rest of the state, so the snapshot could not be put back by "
                f"renaming. Nothing was changed. See {OPERATIONS}, 'One file system'.",
            )

        dirty = _server.git(ctx, "status", "--porcelain", "--untracked-files=no")
        if not dirty.ok or dirty.stdout.strip():
            detail = dirty.stdout.strip() if dirty.ok else _tail(dirty)
            return self.not_updated(
                tag,
                "refused",
                f"Not updating to {tag}: the checkout {ctx.paths.root} has local changes "
                f"({detail}). Nothing was changed. See {OPERATIONS}, 'Local changes'.",
            )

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
        if held:
            return self.not_updated(
                tag,
                "postponed",
                f"Not updating to {tag} now: `cave device-check` holds {', '.join(held)}, and "
                "the switch would stop Home Assistant under it. Nothing was changed; the next run "
                "tries again.",
            )
        return self.switch(tag, to_commit, from_commit, from_label)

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
                raise CaveError(f"{tag} has no compose.yaml")
        except (CaveError, OSError, tarfile.TarError) as error:
            return self.not_updated(
                tag, "check-failed", f"Not updating to {tag}: exporting it failed: {error}."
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
                f"Not updating to {tag}: its Compose file does not accept this server's .env and "
                f"compose.override.yaml: {_tail(configured)}. Nothing was changed. Run "
                "`sudo -u cave ./cave init` (it adds variables a release needs), check "
                "compose.override.yaml, then `sudo ./cave update`.",
            )
        ctx.say(f"Pulling the images of {tag} ...")
        pulled = pull(release_ctx, f"the images of {tag}", budget=PULL_TIMEOUT)
        if not pulled.ok:
            return self.not_updated(
                tag,
                "pull-failed",
                f"Not updating to {tag}: pulling its images failed: {_tail(pulled)}. Nothing was "
                "changed; the next run tries again.",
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
                f"Not updating to {tag}: the snapshot needs about {needed // 2**20} MiB, but "
                f"only {free // 2**20} MiB are free on {ctx.paths.data}. Nothing was changed.",
            )

        ctx.say(f"Checking the Home Assistant configuration with {tag}, on a copy of the state ...")
        try:
            checked = self.check_config(release_ctx)
        except (CaveError, OSError) as error:
            return self.not_updated(
                tag,
                "check-could-not-run",
                f"Not updating to {tag}: the copy of the state for the configuration check could "
                f"not be made: {error}. Nothing was changed; the next run tries again.",
            )
        if not checked.ok:
            return self.check_failed(
                tag, checked, "its Home Assistant rejects the configuration", "check_config"
            )

        ctx.say(f"Validating the applied heating.yaml with {tag} ...")
        if not ctx.paths.heating_applied.is_file():
            return self.not_updated(
                tag,
                "refused",
                f"Not updating to {tag}: {ctx.paths.heating_applied} does not exist. Run "
                "`sudo -u cave ./cave apply`. Nothing was changed.",
            )
        validated, messages = validation_result(release_ctx, ctx.paths.heating_applied)
        if not validated.ok:
            return self.check_failed(
                tag,
                validated,
                "it does not accept the applied heating.yaml",
                "validator",
                messages,
            )
        if ctx.paths.costs_applied.is_file():
            ctx.say(f"Validating the applied costs.yaml with {tag} ...")
            validated, messages = costs.validation_result(release_ctx)
            if not validated.ok:
                return self.check_failed(
                    tag,
                    validated,
                    "it does not accept the applied costs.yaml",
                    "costs validator",
                    messages,
                )
        if ctx.paths.garage_applied.is_file():
            ctx.say(f"Validating the applied garage.yaml with {tag} ...")
            validated, messages = garage.validation_result(release_ctx)
            if not validated.ok:
                return self.check_failed(
                    tag,
                    validated,
                    "it does not accept the applied garage.yaml",
                    "garage validator",
                    messages,
                )
        if ctx.paths.cooling_applied.is_file():
            ctx.say(f"Validating the applied cooling.yaml with {tag} ...")
            validated, messages = cooling.validation_result(release_ctx)
            if not validated.ok:
                return self.check_failed(
                    tag,
                    validated,
                    "it does not accept the applied cooling.yaml",
                    "cooling validator",
                    messages,
                )
        if ctx.paths.lamps_applied.is_file():
            ctx.say(f"Validating the applied lamps.yaml with {tag} ...")
            validated, messages = lamps.validation_result(release_ctx)
            if not validated.ok:
                return self.check_failed(
                    tag,
                    validated,
                    "it does not accept the applied lamps.yaml",
                    "lamps validator",
                    messages,
                )
        if ctx.paths.laundry_applied.is_file():
            ctx.say(f"Validating the applied laundry.yaml with {tag} ...")
            validated, messages = laundry.validation_result(release_ctx)
            if not validated.ok:
                return self.check_failed(
                    tag,
                    validated,
                    "it does not accept the applied laundry.yaml",
                    "laundry validator",
                    messages,
                )
        if ctx.paths.plan_applied.is_file():
            ctx.say(f"Validating the applied plan.yaml with {tag} ...")
            validated, messages = floor_plan.validation_result(release_ctx)
            if not validated.ok:
                return self.check_failed(
                    tag,
                    validated,
                    "it does not accept the applied plan.yaml",
                    "plan validator",
                    messages,
                )
        self.plan = planning.plan(ctx, release_ctx, release_dir, installed, commit)
        ctx.say(f"What the switch to {tag} restarts: {self.plan.describe()}")
        return None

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
        rejected: str,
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
                f"Not updating to {tag}: the {what} could not run ({reason}: {_tail(result)}). "
                "This says nothing about your configuration. Nothing was changed; the next run "
                "tries again.",
            )
        lines = list(messages) if messages else [line.strip() for line in output.splitlines()]
        lines = [line.strip() for line in lines if line.strip()]
        detail = " / ".join(lines[-10:]) or "no message"
        edited = EDITED_FILES.get(what)
        if edited is not None:
            advice = (
                f"Adapt {edited} as the messages say, run `sudo -u cave ./cave apply`, "
                "then `sudo ./cave update --force`."
            )
        else:
            advice = f"{tag} is skipped until a newer release appears or `--force` is given."
        return self.not_updated(
            tag,
            "check-failed",
            f"Not updating to {tag}: {rejected}: {detail}. Nothing was changed. {advice}",
            remember=True,
        )

    # ------------------------------------------------------------------------------ the switch
    def switch(self, tag: str, to_commit: str, from_commit: str, from_label: str) -> int:
        ctx, record = self.ctx, self.record
        self.attempted = True
        plan = self.plan
        restarts = None if plan is None or plan.whole else list(plan.restart)
        switch = state.Switch(
            state.BEFORE_SWITCH, from_commit, from_label, tag, to_commit, restarts=restarts
        )
        record.switch = switch
        record.last_switch = {"release": from_label, "commit": from_commit}
        state.save(ctx, record)
        try:
            reason = self.do_switch(switch)
        except (Exception, KeyboardInterrupt, SystemExit) as error:
            # An unexpected error, Ctrl-C or SIGTERM: still never leave the stack stopped.
            reason = f"the update was interrupted ({type(error).__name__}: {error})"
        if reason is not None:
            if switch.phase == state.BEFORE_SWITCH:
                return self.restart_previous(reason)
            return self.roll_back(reason)

        record.failed.pop(tag, None)
        record.previous = {"release": from_label, "commit": from_commit}
        head = f"Installed {tag} (was {from_label}); the stack is healthy."
        if switch.restarts is None:
            told = (
                f"{head} The snapshot of the state from before the update is kept as "
                f"{switch.snapshot}."
            )
        elif not switch.restarts:
            told = (
                f"{head} Nothing was restarted: the release changes nothing a service runs, so "
                "Home Assistant kept running, and no snapshot was needed."
            )
        else:
            named = ", ".join(switch.restarts)
            told = (
                f"{head} Only {named} restarted, the other services kept running: they run "
                f"nothing the release changes. The snapshot of {named}'s state from before the "
                f"update is kept as {switch.snapshot}."
            )
        # The whole stack: every service, when the plan knew them; else not said.
        everything = list(self.plan.services) if self.plan and self.plan.services else None
        self.restarted = everything if switch.restarts is None else list(switch.restarts)
        status = self.conclude(tag, "installed", OK, told)
        # Only now that the install is recorded: a rollback, which puts back the snapshot with
        # the dashboard from before, can no longer follow.
        self.refresh_dashboard(tag)
        return status

    def do_switch(self, switch: state.Switch) -> str | None:
        """Stop, snapshot, check out, start, wait. ``None`` on success, else what went wrong;
        ``switch.phase`` then says whether the snapshot is complete.

        ``switch.restarts`` says what is stopped and started (``_update_plan``): the whole stack
        (``None``), as before; some services, whose state entries alone the snapshot copies while
        the others keep running; or none, and then nothing is stopped and no snapshot is taken:
        the switch is the checkout, which changes nothing that runs."""
        ctx, tag = self.ctx, switch.to_release
        self.tell("switching")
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
                return f"the stack could not be stopped: {_tail(halted)}"
            ctx.say("Taking a snapshot of the state ...")
            entries = None
            if restarts is not None and self.plan is not None and self.plan.entries is not None:
                entries = list(self.plan.entries)
            try:
                name = state.take_snapshot(ctx, f"{switch.from_label}-to-{tag}", entries)
            except OSError as error:
                return f"the snapshot of the state failed: {error}"
            switch.snapshot = name
            switch.phase = state.SWITCHING
            state.save(ctx, self.record)

        ctx.say(f"Checking out {tag} ...")
        self.remove_stale_git_locks()
        checked_out = _server.git(ctx, "checkout", "--detach", switch.to_commit)
        if not checked_out.ok:
            return f"{tag} could not be checked out: {_tail(checked_out)}"
        if restarts is None or restarts:
            ctx.say(f"Starting {tag} ...")
            radio.prepare(ctx)
            which = [] if restarts is None else ["--no-deps", *restarts]
            started = ctx.compose("up", "--detach", "--force-recreate", *which, timeout=UP_TIMEOUT)
            if not started.ok:
                return f"{tag} could not be started: {_tail(started)}"
        self.tell("starting")
        ctx.say("Waiting until healthy ...")
        health = wait_healthy(ctx, timeout=self.args.timeout, interval=HEALTH_POLL)
        if not health.healthy:
            return f"{tag} did not become healthy within {self.args.timeout:.0f} s: " + "; ".join(
                health.problems
            )
        return None

    # ------------------------------------------------------------------------- the way back
    def restart_previous(self, reason: str) -> int:
        """Nothing changed yet (the snapshot is incomplete or not taken): start the previous
        release again."""
        with _shielded():
            return self._restart_previous(reason)

    def _restart_previous(self, reason: str) -> int:
        ctx, switch = self.ctx, self._switch()
        self.tell("rolling-back")
        ctx.warn(f"Update to {switch.to_release} stopped: {reason}. Starting {switch.from_label}.")
        try:
            state.remove_partial_snapshots(ctx)
        except OSError as error:
            ctx.warn(f"The partial snapshot could not be removed: {error}")
        problems = self.check_out_previous()
        started, health = self.start()
        head = f"Update to {switch.to_release} stopped before the switch: {reason}."
        if started and health.healthy and not problems:
            return self.conclude(
                switch.to_release,
                "not-updated",
                NOT_UPDATED,
                f"{head} Nothing was changed: the previous release {switch.from_label} is running "
                "again and healthy. The next run tries again.",
            )
        return self.broken(head, started, health, problems, retry=not started)

    def roll_back(self, reason: str) -> int:
        """Stop, put back the snapshot and the previous release, start it and wait."""
        with _shielded():
            return self._roll_back(reason)

    def _roll_back(self, reason: str) -> int:
        ctx, record, switch = self.ctx, self.record, self._switch()
        self.tell("rolling-back")
        ctx.warn(f"Update to {switch.to_release} failed: {reason}. Rolling back.")
        switch.phase = state.ROLLING_BACK
        if switch.to_release not in record.failed:
            record.failed[switch.to_release] = {"time": state.now(), "reason": reason}
        self.save_quietly()

        problems: list[str] = []
        # The whole stack is stopped and started again, whatever the switch restarted: what kept
        # running ran nothing the release changes, so starting it again changes nothing, and
        # the way back does not depend on which services the switch had reached.
        down = ctx.compose("down", timeout=DOWN_TIMEOUT)
        if not down.ok:
            ctx.sleep(10)  # Docker may still be starting (after a power cut)
            down = ctx.compose("down", timeout=DOWN_TIMEOUT)
        if switch.restarts is not None and not switch.restarts:
            # The switch restarted nothing, so it took no snapshot and changed no state: the
            # services that kept running wrote it as they always do.
            if not down.ok:
                ctx.warn(f"The containers could not be stopped: {_tail(down)}.")
        elif not down.ok:
            problems.append(
                f"the containers could not be stopped ({_tail(down)}), so the snapshot "
                f"{switch.snapshot} was NOT put back: something might still be writing the state"
            )
        elif switch.snapshot is None:
            problems.append("there is no snapshot to put back")
        elif state.snapshot_put_back(ctx, switch.snapshot):
            # An earlier run put it back already (the disk is the record of that).
            switch.restored = True
        elif state.holds_nothing(ctx, switch.snapshot):
            # Never said to be put back: the state is what the new release left.
            problems.append(
                f"the snapshot {switch.snapshot} holds none of the state entries, so no state was "
                f"put back: the state is partly what {switch.to_release} left behind"
            )
            switch.restored = True  # nothing in it can be put back; it is used up
        else:
            ctx.say(f"Putting back the snapshot {switch.snapshot} ...")
            try:
                state.restore_snapshot(ctx, switch.snapshot)
            except (OSError, ValueError, KeyError, CaveError) as error:
                problems.append(
                    f"the snapshot {switch.snapshot} could not be put back ({error}); the state "
                    f"is partly what {switch.to_release} left behind"
                )
            else:
                switch.restored = True
                self.save_quietly()
        if switch.restored and switch.snapshot is not None:
            # Removed only once the outcome is recorded (see conclude).
            self.cleanup = lambda name=switch.snapshot: state.discard_after_restore(ctx, name)
        problems += self.check_out_previous()
        started, health = self.start()
        # Keep the update in flight, so that the next run (boot, ExecStopPost, the next night,
        # `--recover`) tries the way back again, when the snapshot is still to be put back or
        # nothing runs.
        retry = not started or (switch.snapshot is not None and not switch.restored)
        head = f"Update to {switch.to_release} failed: {reason}."
        if started and health.healthy and not problems:
            if switch.snapshot is None:
                what = (
                    f"the previous release {switch.from_label} is running and healthy; no state "
                    "was put back, since the switch had restarted nothing and so changed none"
                )
            else:
                what = (
                    f"the previous release {switch.from_label} with the state from before the "
                    f"update (snapshot {switch.snapshot}) is running and healthy"
                )
            return self.conclude(
                switch.to_release,
                "rolled-back",
                ROLLED_BACK,
                f"{head} Rolled back: {what}. {switch.to_release} is skipped until a newer "
                "release appears or `sudo ./cave update --force` is run.",
            )
        return self.broken(head, started, health, problems, retry=retry)

    def finish_interrupted(self) -> int:
        switch = self._switch()
        self.ctx.warn(
            f"An update from {switch.from_label} to {switch.to_release}, started "
            f"{switch.started}, was interrupted ({switch.phase}). Finishing it first."
        )
        snapshot_back = switch.snapshot is not None and state.snapshot_put_back(
            self.ctx, switch.snapshot
        )
        # A switch that restarted nothing has no snapshot: its way back had begun once the record
        # says so.
        needs_none = switch.restarts is not None and not switch.restarts
        if switch.phase != state.BEFORE_SWITCH and (
            snapshot_back or (needs_none and switch.phase == state.ROLLING_BACK)
        ):
            done = self.way_back_already_done()
            if done is not None:
                return done
        last = self.record.last_result or {}
        if last.get("outcome") == "broken" and last.get("release") == switch.to_release:
            # Not an interruption: the way back of an earlier run could not finish.
            return (
                self.restart_previous("an earlier attempt could not start the previous release")
                if switch.phase == state.BEFORE_SWITCH
                else self.roll_back("an earlier attempt could not finish the way back")
            )
        if switch.phase == state.BEFORE_SWITCH:
            return self.restart_previous(
                "it was interrupted (killed or a power cut) before the snapshot was complete"
            )
        return self.roll_back("it was interrupted (killed or a power cut) during the switch")

    def way_back_already_done(self) -> int | None:
        """The snapshot is back (or none was needed), the previous release checked out without
        local changes and healthy: an earlier way back finished but could not record it (a full
        disk). Record it now, without stopping anything. ``None`` when that is not the case and
        the way back has to run: a forward checkout cut off half-way leaves HEAD at the previous
        release and the files changed, which only the way back's checkout puts right."""
        ctx, switch = self.ctx, self._switch()
        head = _server.git(ctx, "rev-parse", "--verify", "HEAD")
        if not head.ok or head.stdout.strip() != switch.from_commit:
            return None
        dirty = _server.git(ctx, "status", "--porcelain", "--untracked-files=no")
        if not dirty.ok or dirty.stdout.strip():
            return None
        if not check_health(ctx).healthy:
            return None
        switch.restored = True
        if switch.snapshot is not None:
            self.cleanup = lambda name=switch.snapshot: state.discard_after_restore(ctx, name)
        return self.conclude(
            switch.to_release,
            "rolled-back",
            ROLLED_BACK,
            f"Update to {switch.to_release} failed earlier and was rolled back: the previous "
            f"release {switch.from_label} with the state from before the update runs healthy. "
            "That could not be recorded then (a full disk?); it is now. Nothing was stopped.",
        )

    def finish_owed_start(self, what: str) -> int:
        """A restore or ``--undo`` put the state in place but was cut off before it started the
        stack: start it now, and only then remove the marker."""
        ctx = self.ctx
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
        head = (
            f"{what[0].upper()}{what[1:]} had put the state in place but was cut off before it "
            "started the stack."
        )
        if started and health.healthy:
            return self.conclude(
                None, "start-finished", OK, f"{head} The stack was started and is healthy."
            )
        if started:
            undo = (
                " `sudo ./cave restore --undo` puts the state from before the restore back."
                if _server.restore_unconfirmed(ctx) is not None
                else ""
            )
            return self.conclude(
                None,
                "start-finished",
                BROKEN,
                f"{head} The stack was started but is {health.describe()}.{undo} See "
                f"{OPERATIONS}, 'The rollback is not healthy'.",
            )
        return self.conclude(
            None,
            "start-owed",
            BROKEN,
            f"{head} NOTHING IS RUNNING: the stack could not be started "
            f"({'; '.join(health.problems)}). The next run tries again; see {OPERATIONS}, "
            "'Nothing is running'.",
        )

    def check_out_previous(self) -> list[str]:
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
            self.notes.append(
                "left in place, because they are not the new release's files: " + ", ".join(kept)
            )
        if removed:
            self.notes.append(
                f"removed, because they are {switch.to_release}'s own files, byte for byte (Git "
                f"gives them back with {switch.to_release}): " + ", ".join(removed)
            )
        if error is None:
            return []
        return [
            f"the previous release {switch.from_label} could not be checked out ({error}); "
            "whatever is checked out was started"
        ]

    def remove_stale_git_locks(self) -> None:
        _server.remove_stale_git_locks(self.ctx)

    def start(self) -> tuple[bool, Health]:
        """Start the checkout (one retry) and wait until healthy."""
        ctx = self.ctx
        ctx.say("Starting the stack ...")
        clear_stopped(ctx.paths, ctx.wall())
        radio.prepare(ctx)
        result = ctx.compose("up", "--detach", "--force-recreate", timeout=UP_TIMEOUT)
        if not result.ok:
            ctx.sleep(10)
            result = ctx.compose("up", "--detach", "--force-recreate", timeout=UP_TIMEOUT)
        if not result.ok:
            return False, Health(False, (f"`docker compose up` failed: {_tail(result)}",))
        ctx.say("Waiting until healthy ...")
        return True, wait_healthy(ctx, timeout=self.args.timeout)

    def broken(
        self,
        head: str,
        started: bool,
        health: Health,
        problems: list[str],
        retry: bool = False,
    ) -> int:
        """The loud ending: the previous release is not back healthy, or nothing runs.

        ``retry`` keeps the update in flight, so that the way back is tried again."""
        switch = self._switch()
        listed = "; ".join(problems)
        also = f" Also: {listed}." if problems else ""
        if not started:
            message = (
                f"{head} NOTHING IS RUNNING: the previous release {switch.from_label} could not be "
                f"started ({'; '.join(health.problems)}).{also} Home Assistant does not control "
                "the heating; the thermostats keep their last setpoint. Act now: see "
                f"{OPERATIONS}, 'Nothing is running'."
            )
        elif not health.healthy:
            message = (
                f"{head} The previous release {switch.from_label} was started and left running, "
                f"but it is NOT healthy: {'; '.join(health.problems)}.{also} See {OPERATIONS}, "
                "'The rollback is not healthy'."
            )
        else:
            message = (
                f"{head} The previous release {switch.from_label} is running and healthy, but the "
                f"way back was not clean: {listed}. See {OPERATIONS}, 'The way back was not clean'."
            )
        if retry:
            message += (
                " The way back is tried again at the next start of the server, after the next "
                "update run, or now with `sudo ./cave update --recover`; until then no backup is "
                "made."
            )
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

    def conclude(
        self, tag: str | None, outcome: str, status: int, message: str, keep_switch: bool = False
    ) -> int:
        record = self.record
        if not keep_switch:
            record.switch = None
        if self.notes:
            message += " Note: " + "; ".join(self.notes) + "."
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
            message += (
                " (The update record could not be written; `cave status` may be out of date.)"
            )
        elif not keep_switch and self.cleanup is not None:
            # Only now that the outcome is recorded may the used-up snapshot go.
            try:
                self.cleanup()
            except OSError as error:
                self.ctx.warn(f"The used-up snapshot could not be removed: {error}")
        self.outcome, self.message = outcome, message
        (self.ctx.say if status == OK else self.ctx.warn)(message)
        notify(self.ctx, TITLE, message)
        if status in (ROLLED_BACK, BROKEN):
            headline, happened = WARNINGS.get(outcome, WARNINGS["broken"])
            alert.warn_owner(
                self.ctx, "update", headline, happened, about_the_stack=status == BROKEN
            )
        return status

    def not_updated(
        self, tag: str | None, outcome: str, message: str, remember: bool = False
    ) -> int:
        if remember and tag is not None:
            self.record.failed[tag] = {"time": state.now(), "reason": message}
        return self.conclude(tag, outcome, NOT_UPDATED, message)

    def no_op(self, message: str, make_dashboard: bool = False) -> int:
        """Nothing to do: the journal and the record, but no notification (docs/operations.md).
        ``make_dashboard``: a run that found nothing to install makes an owed heating dashboard."""
        self.record.last_check = {"time": state.now(), "message": message}
        state.save(self.ctx, self.record)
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
            for name in ("tmp", "discard", precheck.PRECHECK_DIR, _server.CHECK_DIR):
                nofollow.remove_tree(_server.ops_dir(self.ctx) / name, self.ctx.paths.data)
        except nofollow.NotRegularFile as error:
            raise CaveError(f"Not updating: {error}.") from error

    def git_lines(self, *args: str) -> list[str]:
        result = _server.git(self.ctx, *args)
        if not result.ok:
            raise CaveError(f"`git {' '.join(args)}` failed: {_tail(result)}")
        return [line.strip() for line in result.stdout.splitlines() if line.strip()]

    def git_value(self, *args: str) -> str:
        lines = self.git_lines(*args)
        if not lines:
            raise CaveError(f"`git {' '.join(args)}` printed nothing")
        return lines[0]
