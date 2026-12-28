"""The update's part in the heating dashboard and the generated automations: after a release is
installed, its generator makes the dashboard from the applied copies (``dashboard.regenerate``, as
``apply`` does; never from edits that were not applied), so that a release that changes the
dashboard shows it without a ``./cave apply``. The same run makes the lamps' and cameras'
automations from the applied ``lamps.yaml`` and ``cameras.yaml`` (concept sections 18.4 and 20.4),
and Home Assistant is told to reload its automations once it is healthy, so that the ones running
are the release's.

Why reload after the start, rather than generate before it: the dashboard is made after the
install is recorded, with the release that runs, and the automations come from the same run of
the same generator, so that one record and one recovery cover both. Made before the start, they
would need a one-off container of the new release inside the switch, a second generator run on
the way back, and a reload all the same when the switch restarts nothing.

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
    owner is told once per release however often the next runs try again; with `` incomplete``
    after it, the one whose dashboard was made without a part. So a failure after a missing part is
    notified too, and the other way round: the newer text replaces the older. A whole
    dashboard clears it. A notification that only reached the journal (Home Assistant down) is
    not recorded, so the next run tries again.
``automations``
    The SHA-256 of the applied ``lamps.yaml`` and the generated automations together
    (``lamps.automations_digest``) that Home Assistant was last told to load, by a reload of its
    automations that it accepted; ``null`` for a home without either, as every home was before
    work package 64, so that a record written before it, which lacks the key, reads the same.

The dashboard is **owed** while an applied ``heating.yaml`` exists and the checked-out commit, the
dashboard file, or the applied ``lamps.yaml`` with the generated automations is not the recorded
one, or Home Assistant says the language of the messages is another than the dashboard's
(``dashboard.asked_language``; without an answer the language owes nothing). Nothing else decides
it, so every way a regeneration can be missed ends the same: an install
whose regeneration or reload was cut off (a kill, a power cut, ``systemctl stop``) or failed; a
release installed by an update of a version without this step; a restore, which puts back a
dashboard and automations made by the release of its backup, from its own ``lamps.yaml``; a file
edited by hand or gone. After ``apply``, whose generator is the checked-out one, nothing is owed:
it records what it made, so no later run starts the generator for it; only a reload it could not
do is left owed, for the next run to do.

The update regenerates right after an install, once it is recorded; ``--recover`` (after every run
of the update units, and at boot) and a run that finds nothing to install regenerate an owed
dashboard. A rollback puts the snapshot back, which holds the dashboard from before the update,
made for the release it returns to; since the regeneration only runs once an install is recorded,
no rollback follows it. The generated automations are in the same state directory: the snapshot
holds them as the release it returns to made them, and the stack it starts again loads them; a
switch that took no snapshot had not touched them.

The automations are loaded by Home Assistant only when it starts or reloads them. So after a
regeneration whose files differ from what Home Assistant was last told to load, ``refresh`` calls
``automation.reload`` (which replaces only the automations whose configuration changed); one that
Home Assistant does not take (down, starting, no token) leaves them owed, and the next run tries
again; meanwhile a start of Home Assistant loads them anyway. In a home without lamps there is
nothing to load and nothing is reloaded.

The dashboard is read by Home Assistant only: a regeneration never touches the heating, and none
of this changes an update's outcome or exit status.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from .. import dashboard, lamps, nofollow, records
from ..context import Context
from ..errors import CaveError, worded
from ..notify import notify
from ..texts import Text, join, msg
from . import _server
from . import _update_button as button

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
    automations: str | None = None
    wall: str | None = None
    floor_plan: str | None = None
    neon: str | None = None
    month: str | None = None
    extras: str | None = None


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
    keys = ("commit", "dashboard", "notified", "automations", "wall", "floor_plan", "neon")
    values = [raw.get(key) for key in (*keys, "month", "extras")]
    return Stamp(*(value if isinstance(value, str) else None for value in values))


def save(ctx: Context, stamp: Stamp) -> None:
    """Write the record; as root, give it to the owner of ``.cave``, so that ``apply``, run as the
    service user, can replace it."""
    path = stamp_file(ctx)
    text = json.dumps(asdict(stamp), indent=2) + "\n"
    records.write_atomic(path, text.encode(), 0o644)
    records.give_to_directory_owner(path)


def digest(ctx: Context, path: Path | None = None) -> str | None:
    """The SHA-256 of the dashboard file (or of ``path``), or ``None`` when it cannot be read, is
    not there or is not a regular file (it is read without following a link, ``nofollow``)."""
    try:
        content = nofollow.read_bytes(path or ctx.paths.dashboard, ctx.paths.data)
    except OSError:
        return None
    return hashlib.sha256(content).hexdigest()


def wall_digest(ctx: Context) -> str | None:
    """``digest`` of the wall dashboard, which the generator writes beside the other."""
    return digest(ctx, ctx.paths.wall_dashboard)


def floor_plan_digest(ctx: Context) -> str | None:
    """``digest`` of the floor plan's dashboard, written beside the other two."""
    return digest(ctx, ctx.paths.floor_plan_dashboard)


def neon_digest(ctx: Context) -> str | None:
    """``digest`` of the wall dashboard in the neon look."""
    return digest(ctx, ctx.paths.neon_dashboard)


def month_digest(ctx: Context) -> str | None:
    """``digest`` of the month's dashboard."""
    return digest(ctx, ctx.paths.month_dashboard)


def extras_digest(ctx: Context) -> str | None:
    """``digest`` of the page "Extras"."""
    return digest(ctx, ctx.paths.extras_dashboard)


UNREADABLE = "unreadable"
"""What ``automations_now`` gives for an applied ``lamps.yaml`` or generated automations that
cannot be read: never a recorded value, so they are owed, and the regeneration says why."""


def unreadable_note(ctx: Context) -> str:
    """What ``refresh`` and ``apply`` say when ``automations_now`` is ``UNREADABLE``."""
    return (
        f"The generated automations are not known to be loaded: {ctx.paths.applied('lamps')} or an "
        f"entry of {ctx.paths.automations} cannot be read without following a link, or is not a "
        "regular file (a directory there is read by Home Assistant's include too). Only the "
        f"generator writes there; remove what else is there and run `{APPLY}`."
    )


def automations_now(ctx: Context) -> str | None:
    """``lamps.automations_digest`` of the state, or ``UNREADABLE``."""
    try:
        return lamps.automations_digest(ctx.paths)
    except OSError:
        return UNREADABLE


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
        made = made and stamp.wall == wall_digest(ctx) and stamp.neon == neon_digest(ctx)
        made = made and stamp.floor_plan == floor_plan_digest(ctx)
        made = made and stamp.month == month_digest(ctx)
        made = made and stamp.extras == extras_digest(ctx)
        loaded = stamp.automations == automations_now(ctx)
        if not (stamp.commit == commit and made and loaded):
            return commit
        answered = dashboard.asked_language(ctx)
        return commit if answered not in (None, dashboard.file_language(ctx)) else None
    except Exception:  # whatever goes wrong, the recovery goes on
        return None


def made_by_apply(ctx: Context, automations: str | None) -> None:
    """Record that the dashboard, which ``apply`` has just regenerated with the checked-out
    release's generator, is what that release makes, and that ``automations``
    (``lamps.automations_digest``) is what Home Assistant was last told to load: what ``apply``
    has just had it reload, or the record's value when it could not; so that nothing but such a
    reload is owed after an apply, and no later run (the boot's recovery, beside a backup) starts
    the generator for it. ``apply`` holds the lock meanwhile. Never raises and says nothing: a
    record that cannot be written leaves the dashboard owed, and the next run of ``cave update``
    finds it right and leaves it."""
    try:
        head = _server.git(ctx, "rev-parse", "--verify", "HEAD", timeout=GIT_TIMEOUT)
        commit = head.stdout.strip() if head.ok else ""
        made = digest(ctx)
        if commit and made is not None:
            stamp = Stamp(commit=commit, dashboard=made, automations=automations)
            stamp.wall, stamp.floor_plan = wall_digest(ctx), floor_plan_digest(ctx)
            stamp.neon, stamp.month = neon_digest(ctx), month_digest(ctx)
            stamp.extras = extras_digest(ctx)
            save(ctx, stamp)
    except Exception:  # whatever goes wrong here, apply's outcome stands
        return


def reload_automations(ctx: Context) -> str | None:
    """Tell Home Assistant to reload its automations; ``None`` when it did, else why not, in
    words for a sentence. Never raises."""
    try:
        client = ctx.ha()
        if client is None:
            return "there is no script token yet (`./cave bootstrap` creates it)"
        client.call_service("automation", "reload")
    except CaveError as error:
        return str(error)
    except Exception as error:  # whatever goes wrong here, the update's outcome stands
        return f"{type(error).__name__}: {error}"
    return None


def _label(ctx: Context, commit: str) -> str:
    described = button.describe(ctx, _server.git, timeout=GIT_TIMEOUT)
    lines = described.stdout.strip().splitlines() if described.ok else []
    return lines[0].strip() if lines and lines[0].strip() else commit[:12]


def _tail(output: str, lines: int = 5) -> str:
    text = [line.strip() for line in output.strip().splitlines() if line.strip()][-lines:]
    return " / ".join(text)


def refresh(ctx: Context, title: Text, release: str | None = None) -> str | None:
    """Regenerate the dashboard when it is owed, with the checked-out release's generator.

    Returns the sentence that the run's message gains when the dashboard could not be made, or
    the lamps' automations could not be read, else ``None``. Never raises and never changes the
    run's outcome: a failure leaves the old file, says so in the output and the journal, and is
    notified once per release; an interruption (Ctrl-C, ``systemctl stop``) ends this step only,
    and the next run makes it.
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


def _refresh(ctx: Context, title: Text, release: str | None) -> str | None:
    commit = owed(ctx)
    if commit is None:
        return None
    label = release or commit[:12]
    try:
        label = release or _label(ctx, commit)
        ctx.say(f"Regenerating the heating dashboard with the generator of {label} ...")
        made = dashboard.regenerate(ctx, timeout=TIMEOUT)
    except Exception as error:  # whatever goes wrong here, the update's outcome stands
        reason = join([f"{type(error).__name__}: ", worded(error)])
        return _failed(ctx, title, commit, label, reason)
    if not made.ok:
        result = made.result
        detail = _tail(result.output) or msg("no_message")
        reason = msg("dashboard.generator", status=result.returncode, detail=detail)
        return _failed(ctx, title, commit, label, reason)
    said = (
        f"The heating dashboard was regenerated with {label}."
        if made.changed
        else f"The heating dashboard is already the one {label} makes; it was left as it is."
    )
    ctx.say(said)
    ctx.journal(f"{title}: {said}")
    for line in made.said:
        ctx.warn(line)
        ctx.journal(f"{title}: {line}")
    last = load(ctx)
    # Not the line of a page that could not be written, which is the disk's fault.
    missing = [line for line in made.said if "could not be made" in line]
    mark = f"{commit} incomplete"
    told = bool(missing) and (last.notified == mark or _missing(ctx, title, label, missing))
    before = last.automations
    now = automations_now(ctx)
    note = None
    loaded = before
    if now == UNREADABLE:
        note = unreadable_note(ctx)
        ctx.warn(note)
        ctx.journal(f"{title}: {note}")
    elif now != before:
        why = reload_automations(ctx)
        if why is None:
            loaded = now
            said = (
                f"Home Assistant reloaded its automations, so the generated rules of {label} run."
            )
            ctx.say(said)
            ctx.journal(f"{title}: {said}")
        else:
            said = (
                f"The generated automations of {label} were written, but Home Assistant could not "
                f"be told to reload them: {why}. It loads them when it starts; otherwise the next "
                "run of `cave update` tells it again."
            )
            ctx.warn(said)
            ctx.journal(f"{title}: {said}")
    try:
        # A missing part that nobody was told of stays owed, so that the next run says it.
        stamp = Stamp(commit=None if missing and not told else commit, dashboard=digest(ctx))
        stamp.notified, stamp.automations = mark if told else None, loaded
        stamp.wall, stamp.floor_plan = wall_digest(ctx), floor_plan_digest(ctx)
        stamp.neon, stamp.month = neon_digest(ctx), month_digest(ctx)
        stamp.extras = extras_digest(ctx)
        save(ctx, stamp)
    except OSError as error:
        ctx.warn(f"That could not be recorded ({error}); the next run makes it again.")
    return note


def _missing(ctx: Context, title: Text, label: str, said: list[str]) -> bool:
    """Notify that the generator succeeded but left a part out, naming what (its lines name the
    file, or the page Extras). Whether that reached Home Assistant."""
    found = (re.search(r"\w+\.yaml|Extras", line) for line in said)
    missing = ", ".join(dict.fromkeys(match.group() for match in found if match))
    message = msg("dashboard.incomplete", label=label, missing=missing or "?")
    ctx.warn(message)
    return notify(ctx, title, message, notification_id="cave_dashboard_failed").delivered


def _failed(ctx: Context, title: Text, commit: str, label: str, reason: Text) -> str:
    message = msg("dashboard.failed", label=label, reason=reason, apply=APPLY)
    ctx.warn(message)
    try:
        stamp = load(ctx)
        if stamp.notified == commit:
            ctx.journal(f"{title}: {message}")
            return message
        # notify writes the journal line too. Only a notification that reached Home Assistant
        # counts as told: one that reached the journal alone (Home Assistant down, as it can be
        # at a boot's recovery) is tried again by the next run that fails.
        if not notify(ctx, title, message, notification_id="cave_dashboard_failed").delivered:
            return message
        stamp.notified = commit
        save(ctx, stamp)
    except OSError as error:
        ctx.warn(f"Whether this was notified could not be recorded: {error}.")
    return message
