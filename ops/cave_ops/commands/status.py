"""``cave status``: what is installed, whether it is healthy, how the last update and backup went,
and whether ``heating.yaml``, and ``lamps.yaml``, ``laundry.yaml`` and ``plan.yaml`` in a home with
lamps, laundry or a floor plan, has changes that were not applied.

Read-only and without the lock, so it also answers while an update runs, and as the service user
(``sudo -u cave ./cave status``) as well as root. It does not fetch: "newer release" means newer
than the installed one among the releases the last ``update`` fetched. Exit status 0 when the
stack is healthy and no update was interrupted, else 1.

Three lines are about the update in Home Assistant (concept section 4.6): ``Available`` (what the
release file offers and when it was checked), ``Install button`` (whether the server can take a
request, asked of systemd itself) and ``Last request`` (or a request that waits). None of them
changes the exit status: a button that is not set up leaves the home as healthy as before.

The line ``OS updates`` says whether the server's own operating-system updates are switched on,
when unattended-upgrades last finished a run, and whether a reboot is pending, for which packages
(``_os_updates.py``). It does not change the exit status either: ``cave watch`` alerts when they
are stuck.

The line ``Host files`` says whether the units of ``scripts/systemd/`` and the scripts of
``scripts/host/`` that ``scripts/provision-host.sh`` installed are the checkout's, and names those
that differ (``_host_files.py``); an update changes the checkout and nothing on the host. It does
not change the exit status either: ``cave watch`` alerts once.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from .. import nofollow
from ..context import Context
from ..errors import CaveError
from ..health import check_health
from ..lock import held_by
from ..records import stopped
from . import _archives, _releases, _server
from . import _host_files as host_files
from . import _os_updates as os_updates
from . import _update_button as button
from . import _update_state as state
from ._common import require_initialised
from .backup import settings
from .update import auto_updates_off

HELP = "Show the installed release, health, the last update and backup, unapplied heating.yaml"

WIDTH = 13


def _line(ctx: Context, label: str, text: str) -> None:
    ctx.say(f"{label + ':':<{WIDTH}} {text}")


def _git_lines(ctx: Context, *args: str) -> list[str] | None:
    result = _server.git(ctx, *args)
    return result.stdout.split() if result.ok else None


def run(ctx: Context, args: argparse.Namespace) -> int:
    require_initialised(ctx)
    healthy = _release(ctx)

    health = check_health(ctx)
    _line(ctx, "Stack", health.describe())
    healthy = healthy and health.healthy

    record = state.load(ctx)
    if record.problem:
        _line(ctx, "Update record", record.problem)
    holder = held_by(ctx.paths.lock_file)
    if holder:
        _line(ctx, "Running now", holder)
    if record.switch is not None and not (holder and "update" in holder):
        healthy = False
        _line(
            ctx,
            "INTERRUPTED",
            f"an update from {record.switch.from_label} to {record.switch.to_release} "
            f"({record.switch.phase}, started {record.switch.started}) was interrupted. "
            "`sudo ./cave update --recover` finishes it; it also runs at boot.",
        )
    restoring = _server.restore_in_progress(ctx)
    if restoring is not None and not (holder and "restore" in holder):
        healthy = False
        _line(
            ctx,
            "INTERRUPTED",
            f"a restore of {restoring} was interrupted; the state may be half restored. Run the "
            "same `sudo ./cave restore` again, restore another archive, or `sudo ./cave restore "
            "--undo`.",
        )
    owed = _server.restore_start_owed(ctx)
    if owed is not None and not (holder and "restore" in holder):
        healthy = False
        _line(
            ctx,
            "NOT STARTED",
            f"{owed} put the state in place but did not start the stack. "
            "`sudo ./cave update --recover` starts it (the boot does too)"
            + (
                "."
                if _server.restore_start_owed_after_undo(ctx)
                else "; `sudo ./cave restore --undo` puts the state from before the restore "
                "back instead."
            ),
        )
    unconfirmed = _server.restore_unconfirmed(ctx)
    if unconfirmed is not None and not (holder and "restore" in holder):
        # Not a failure of its own: the stack's line says whether it is healthy now.
        _line(
            ctx,
            "RESTORED",
            f"the restore of {unconfirmed} started the stack, which was not healthy when the "
            "restore ended. `sudo ./cave restore --undo` puts the state from before the restore "
            "back; once the stack is healthy, the next `cave update` forgets that restore.",
        )
    deliberately = stopped(ctx.paths)
    # The record says what was meant; only a stack of which nothing runs is stopped. Over running
    # containers it is stale (a start without `cave`), and the stack's line says what is wrong.
    if deliberately is not None and health.stopped:
        _line(
            ctx,
            "NOT STARTED",
            f"{deliberately.what} ({deliberately.since}), so the stack was not started: on "
            "purpose, which `cave watch` does not report. `sudo -u cave ./cave up` starts it.",
        )
    if record.last_result:
        last = record.last_result
        _line(ctx, "Last update", f"{last.get('time')}: {last.get('message')}")
    else:
        _line(ctx, "Last update", "none recorded")
    if record.last_check and record.last_check.get("message") != (record.last_result or {}).get(
        "message"
    ):
        _line(
            ctx,
            "Last check",
            f"{record.last_check.get('time')}: {record.last_check.get('message')}",
        )
    for tag, failure in sorted(record.failed.items()):
        _line(
            ctx,
            "Failed",
            f"{tag} on {failure.get('time')}; skipped until a newer release or "
            "`sudo ./cave update --force`",
        )
    _line(
        ctx,
        "Updates",
        "manual only (CAVE_AUTO_UPDATE=0)"
        if auto_updates_off(ctx.env)
        else "nightly, automatic (CAVE_AUTO_UPDATE=1)",
    )

    _button_lines(ctx)

    _line(ctx, "heating.yaml", _heating(ctx))
    lamps = _lamps(ctx)
    if lamps is not None:
        _line(ctx, "lamps.yaml", lamps)
    laundry = _laundry(ctx)
    if laundry is not None:
        _line(ctx, "laundry.yaml", laundry)
    plan = _plan(ctx)
    if plan is not None:
        _line(ctx, "plan.yaml", plan)
    _line(ctx, "Last backup", _last_backup(ctx))
    _line(ctx, "OS updates", _os_updates(ctx))
    files = _host_files(ctx)
    if files is not None:
        _line(ctx, "Host files", files)
    return 0 if healthy else 1


def _os_updates(ctx: Context) -> str:
    """The line about the operating system's own updates; whatever goes wrong in looking is said
    there and changes nothing else."""
    try:
        return os_updates.describe(os_updates.look(ctx), ctx.wall())
    except Exception as error:  # a line of the status, never the status itself
        return f"could not be looked at: {error!r}"


def _host_files(ctx: Context) -> str | None:
    """The line about what the provisioning installed, or ``None`` where nothing is compared;
    whatever goes wrong is said there and changes nothing else."""
    try:
        found = host_files.look(ctx)
    except Exception as error:  # a line of the status, never the status itself
        return f"could not be compared: {error!r}"
    return host_files.describe(found) if found.applies else None


def _button_lines(ctx: Context) -> None:
    release = button.read_status_file(ctx.paths, button.RELEASE_FILE)
    if release is None:
        _line(ctx, "Available", "not known: no release file (the release check writes it)")
    else:
        latest, installed = release.get("latest"), release.get("installed")
        offered = (
            f"{latest}, which Install in Home Assistant installs"
            if latest and latest != installed
            else "no newer release"
        )
        _line(ctx, "Available", f"{offered}; checked {release.get('checked') or 'never'}")
    found = button.button_state(ctx)
    wrong = button.directory_problems(ctx.paths) if found.needs_provisioning else []
    _line(ctx, "Install button", found.describe(wrong))
    if button.request_waits(ctx.paths):
        _line(ctx, "Request", "one waits for cave-update-request.path to take it")
    last = button.read_status_file(ctx.paths, button.LAST_REQUEST_FILE)
    if last is not None:
        what = str(last.get("kind") or "a request")
        if last.get("release"):
            what += f" of {last.get('release')}"
        text = f"{last.get('taken')}: {what}, {last.get('outcome')}"
        if last.get("waiting"):
            text += f", waiting for {last.get('waiting')}"
        if last.get("message"):
            text += f". {last.get('message')}"
        _line(ctx, "Last request", text)


def _release(ctx: Context) -> bool:
    described = _server.git(ctx, "describe", "--tags", "--always", "--dirty")
    merged = _git_lines(ctx, "tag", "--list", _releases.TAG_PATTERN, "--merged", "HEAD")
    known = _git_lines(ctx, "tag", "--list", _releases.TAG_PATTERN)
    if not described.ok or merged is None or known is None:
        _line(ctx, "Release", f"unknown: {ctx.paths.root} is not a Git checkout")
        return False
    installed = _releases.newest(merged)
    newest = _releases.newest(known)
    checked_out = described.stdout.strip()
    text = str(installed or "no release")
    if checked_out != text:
        text += f" (checked out: {checked_out})"
    _line(ctx, "Release", text)
    if newest is not None and (installed is None or newest > installed):
        _line(ctx, "Newer", f"{newest} is available and not installed")
    return True


def _heating(ctx: Context) -> str:
    edited, applied = ctx.paths.heating, ctx.paths.heating_applied
    try:
        edited_bytes = nofollow.read_bytes(edited, ctx.paths.data)
    except FileNotFoundError:
        return f"{edited} is missing"
    except OSError as error:
        return f"cannot read {edited}: {error}"
    try:
        applied_bytes = nofollow.read_bytes(applied, ctx.paths.data)
    except FileNotFoundError:
        return "never applied: run `./cave apply`"
    except OSError as error:
        return f"cannot read {applied}: {error}"
    if edited_bytes == applied_bytes:
        return "applied, no changes since"
    return "CHANGED since the last `./cave apply`; the changes are not in effect until it runs"


def _lamps(ctx: Context) -> str | None:
    """The lamps' file (concept section 18.4) as ``_heating`` says the heating's; ``None`` in a
    home that has neither the file nor its applied copy, whose status has no line for it."""
    return _optional(ctx, ctx.paths.lamps, ctx.paths.lamps_applied, "the lamps stay")


def _laundry(ctx: Context) -> str | None:
    """The laundry's file (concept section 17.4), as ``_lamps`` says the lamps'."""
    return _optional(ctx, ctx.paths.laundry, ctx.paths.laundry_applied, "the machines stay")


def _plan(ctx: Context) -> str | None:
    """The floor plan (concept section 4.5), as ``_lamps`` says the lamps'."""
    return _optional(ctx, ctx.paths.plan, ctx.paths.plan_applied, "the plan's rooms stay")


def _optional(ctx: Context, edited: Path, applied: Path, stay: str) -> str | None:
    """An optional file as ``_heating`` says the heating's; ``None`` without the file and its
    applied copy. ``stay`` says what stays in effect when only the applied copy is left."""
    try:
        edited_bytes: bytes | None = nofollow.read_bytes(edited, ctx.paths.data)
    except FileNotFoundError:
        edited_bytes = None
    except OSError as error:
        return f"cannot read {edited}: {error}"
    try:
        applied_bytes: bytes | None = nofollow.read_bytes(applied, ctx.paths.data)
    except FileNotFoundError:
        applied_bytes = None
    except OSError as error:
        return f"cannot read {applied}: {error}"
    if edited_bytes is None and applied_bytes is None:
        return None
    if applied_bytes is None:
        return "never applied: run `./cave apply`"
    if edited_bytes is None:
        return f"{edited} was removed, but {stay} in effect until `./cave apply` takes them out"
    if edited_bytes == applied_bytes:
        return "applied, no changes since"
    return "CHANGED since the last `./cave apply`; the changes are not in effect until it runs"


def _last_backup(ctx: Context) -> str:
    try:
        directory, _keep, _copy = settings(ctx)
    except CaveError as error:
        return str(error)
    try:
        names = _archives.archives(directory)
    except OSError as error:
        return f"cannot read {directory}: {error.strerror}"
    if not names:
        return f"none in {directory}"
    newest = Path(directory) / names[-1]
    try:
        info = newest.stat()
        size = f", {info.st_size / 2**20:.1f} MiB, {_archives.age(ctx.wall() - info.st_mtime)}"
    except OSError:
        size = ""
    return f"{newest}{size}; {len(names)} kept"
