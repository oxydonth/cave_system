"""The update's part in the heating dashboard: after a release is installed, its generator makes
the dashboard from the applied copies (``dashboard.regenerate``, as ``apply`` does; never from
edits that were not applied), so that a release that changes the dashboard shows it without a
``./cave apply``.

What was last made is recorded in ``CAVE_DATA/.cave/dashboard.json`` (``save``), by the update
and by ``apply`` (``made_by_apply``), which neither a snapshot nor a backup contains
(``_server.NOT_STATE``). It lies in ``.cave``, not in ``.cave/ops``, because ``apply`` runs as the
service user, who cannot write in ``.cave/ops``; written by root, it is given to the owner of
``.cave`` as ``stopped.json`` is.

``commit``
    The checked-out commit whose generator last made the dashboard or found it right.
``dashboard``
    The SHA-256 of the dashboard file it made or found right.
``notified``
    The commit for which a regeneration that failed was notified in Home Assistant, so that the
    owner is told once per release however often the next runs try again. A notification that only
    reached the journal (Home Assistant down) is not recorded, so the next failure tries again.

The dashboard is **owed** while an applied ``heating.yaml`` exists and the checked-out commit or
the dashboard file is not the recorded one. Nothing else decides it, so every way a regeneration
can be missed ends the same: an install whose regeneration was cut off (a kill, a power cut,
``systemctl stop``) or failed; a release installed by an update of a version without this step;
a restore, which puts back a dashboard made by the release of its backup; a file edited by hand
or gone. After ``apply``, whose generator is the checked-out one, nothing is owed: it records what
it made, so no later run starts the generator for it.

The update regenerates right after an install, once it is recorded; ``--recover`` (after every run
of the update units, and at boot) and a run that finds nothing to install regenerate an owed
dashboard. A rollback puts the snapshot back, which holds the dashboard from before the update,
made for the release it returns to; since the regeneration only runs once an install is recorded,
no rollback follows it.

The dashboard is read by Home Assistant only: a regeneration never touches the heating, and none
of this changes an update's outcome or exit status.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from .. import dashboard, nofollow, records
from ..context import Context
from ..notify import notify
from . import _server

STAMP_FILE = "dashboard.json"
"""In ``CAVE_DATA/.cave``; ``_server.NOT_STATE`` names it: no snapshot or backup holds it."""
TIMEOUT = 300.0
"""Seconds the generator may take; it needs one or two, the image is there already."""
GIT_TIMEOUT = 30.0
APPLY = "sudo -u cave ./cave apply"


@dataclass
class Stamp:
    commit: str | None = None
    dashboard: str | None = None
    notified: str | None = None


def stamp_file(ctx: Context) -> Path:
    return _server.cave_dir(ctx) / STAMP_FILE


def load(ctx: Context) -> Stamp:
    """The record; an empty one when it is missing or cannot be read (the dashboard is then made
    again, which changes nothing when it is right)."""
    try:
        raw = json.loads(stamp_file(ctx).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Stamp()
    if not isinstance(raw, dict):
        return Stamp()
    values = [raw.get(key) for key in ("commit", "dashboard", "notified")]
    return Stamp(*(value if isinstance(value, str) else None for value in values))


def save(ctx: Context, stamp: Stamp) -> None:
    """Write the record; as root, give it to the owner of ``.cave``, so that ``apply``, run as the
    service user, can replace it."""
    path = stamp_file(ctx)
    text = json.dumps(asdict(stamp), indent=2) + "\n"
    records.write_atomic(path, text.encode(), 0o644)
    records.give_to_directory_owner(path)


def digest(ctx: Context) -> str | None:
    """The SHA-256 of the dashboard file, or ``None`` when it cannot be read, is not there or is
    not a regular file (it is read without following a link, ``nofollow``)."""
    try:
        return hashlib.sha256(nofollow.read_bytes(ctx.paths.dashboard, ctx.paths.data)).hexdigest()
    except OSError:
        return None


def owed(ctx: Context) -> str | None:
    """The checked-out commit while the dashboard is owed (above), else ``None``: also when there
    is no applied ``heating.yaml`` to make it from, or the checkout cannot be read. Never raises:
    ``--recover`` asks this before anything else, and must still end."""
    try:
        if not ctx.paths.heating_applied.is_file():
            return None
        head = _server.git(ctx, "rev-parse", "--verify", "HEAD", timeout=GIT_TIMEOUT)
        commit = head.stdout.strip() if head.ok else ""
        if not commit:
            return None
        stamp = load(ctx)
        made = stamp.dashboard is not None and stamp.dashboard == digest(ctx)
        return None if stamp.commit == commit and made else commit
    except Exception:  # whatever goes wrong, the recovery goes on
        return None


def made_by_apply(ctx: Context) -> None:
    """Record that the dashboard, which ``apply`` has just regenerated with the checked-out
    release's generator, is what that release makes; so that nothing is owed after an apply and
    no later run (the boot's recovery, beside a backup) starts the generator for it. ``apply``
    holds the lock meanwhile. Never raises and says nothing: a record that cannot be written
    leaves the dashboard owed, and the next run of ``cave update`` finds it right and leaves it."""
    try:
        head = _server.git(ctx, "rev-parse", "--verify", "HEAD", timeout=GIT_TIMEOUT)
        commit = head.stdout.strip() if head.ok else ""
        made = digest(ctx)
        if commit and made is not None:
            save(ctx, Stamp(commit=commit, dashboard=made))
    except Exception:  # whatever goes wrong here, apply's outcome stands
        return


def _label(ctx: Context, commit: str) -> str:
    described = _server.git(ctx, "describe", "--tags", "--always", timeout=GIT_TIMEOUT)
    lines = described.stdout.strip().splitlines() if described.ok else []
    return lines[0].strip() if lines and lines[0].strip() else commit[:12]


def _tail(output: str, lines: int = 5) -> str:
    text = [line.strip() for line in output.strip().splitlines() if line.strip()][-lines:]
    return " / ".join(text)


def refresh(ctx: Context, title: str, release: str | None = None) -> str | None:
    """Regenerate the dashboard when it is owed, with the checked-out release's generator.

    Returns the sentence that the run's message gains when the dashboard could not be made, else
    ``None``. Never raises and never changes the run's outcome: a failure leaves the old file,
    says so in the output and the journal, and is notified once per release; an interruption
    (Ctrl-C, ``systemctl stop``) ends this step only, and the next run makes it.
    """
    try:
        return _refresh(ctx, title, release)
    except (KeyboardInterrupt, SystemExit) as stop:
        said = (
            f"The regeneration of the heating dashboard was interrupted ({type(stop).__name__}); "
            "the dashboard file is the old one or the new one, never half of one, and the next run "
            "of `cave update` makes it."
        )
        ctx.warn(said)
        ctx.journal(f"{title}: {said}")
        return None


def _refresh(ctx: Context, title: str, release: str | None) -> str | None:
    commit = owed(ctx)
    if commit is None:
        return None
    label = release or commit[:12]
    try:
        label = release or _label(ctx, commit)
        ctx.say(f"Regenerating the heating dashboard with the generator of {label} ...")
        made = dashboard.regenerate(ctx, timeout=TIMEOUT)
    except Exception as error:  # whatever goes wrong here, the update's outcome stands
        return _failed(ctx, title, commit, label, f"{type(error).__name__}: {error}")
    if not made.ok:
        result = made.result
        detail = _tail(result.output) or "no message"
        reason = f"the generator ended with exit status {result.returncode}: {detail}"
        return _failed(ctx, title, commit, label, reason)
    said = (
        f"The heating dashboard was regenerated with {label}."
        if made.changed
        else f"The heating dashboard is already the one {label} makes; it was left as it is."
    )
    ctx.say(said)
    ctx.journal(f"{title}: {said}")
    try:
        save(ctx, Stamp(commit=commit, dashboard=digest(ctx)))
    except OSError as error:
        ctx.warn(f"That could not be recorded ({error}); the next run makes it again.")
    return None


def _failed(ctx: Context, title: str, commit: str, label: str, reason: str) -> str:
    message = (
        f"The heating dashboard was not regenerated with {label} ({reason}). Home Assistant shows "
        f"the dashboard file as it was, which may lack what {label} changes in it; the heating is "
        f"not affected. `{APPLY}` on the server regenerates it; otherwise the next run of "
        "`cave update` tries again."
    )
    ctx.warn(message)
    try:
        stamp = load(ctx)
        if stamp.notified == commit:
            ctx.journal(f"{title}: {message}")
            return message
        # notify writes the journal line too. Only a notification that reached Home Assistant
        # counts as told: one that reached the journal alone (Home Assistant down, as it can be
        # at a boot's recovery) is tried again by the next run that fails.
        if not notify(ctx, title, message).delivered:
            return message
        stamp.notified = commit
        save(ctx, stamp)
    except OSError as error:
        ctx.warn(f"Whether this was notified could not be recorded: {error}.")
    return message
