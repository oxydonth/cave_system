"""``cave apply``: make an edited ``cave/heating.yaml``, and ``cave/costs.yaml``,
``cave/garage.yaml``, ``cave/cooling.yaml``, ``cave/lamps.yaml``, ``cave/laundry.yaml``,
``cave/parcels.yaml``, ``cave/cameras.yaml``, ``cave/bins.yaml``, ``cave/dwd.yaml``,
``cave/batteries.yaml``, ``cave/tv.yaml``, ``cave/household.yaml`` and ``cave/plan.yaml`` where
they exist, take effect.

It holds the lock of concept section 4.5, the same one as ``update``, ``backup`` and ``restore``,
for its whole run. So two ``apply`` runs cannot interleave (one rendering the dashboard of a copy
the other has just replaced), and ``apply`` cannot change the applied copy between an update's
check of it against the new release and the restart that follows. When the lock is taken it says
who holds it and changes nothing.

Three steps, in this order (concept sections 4.4, 5.1, 13.5, 14.5, 15.9, 17.4, 18.4, 19.4, 20.4,
21.3, 22.5 and 23.3):

1. Validate the edited file, the cost configuration against it when ``cave/costs.yaml`` exists,
   the garage door's configuration when ``cave/garage.yaml`` exists, the cooling's against the
   edited heating file when ``cave/cooling.yaml`` exists, the lamps' against it when
   ``cave/lamps.yaml`` exists, the laundry's when ``cave/laundry.yaml`` exists, the parcels'
   when ``cave/parcels.yaml`` exists, the cameras' against the edited files when
   ``cave/cameras.yaml`` exists, the bins' when ``cave/bins.yaml`` exists, the weather
   warnings' when ``cave/dwd.yaml`` exists, the battery forecast's when ``cave/batteries.yaml``
   exists, the TV's against the edited heating file when
   ``cave/tv.yaml`` exists, and the floor
   plan's against the edited heating and lamps files when ``cave/plan.yaml`` exists (work package
   68); then store them as the applied copies. Before all of it, a ``www/cave`` of the owner's
   that holds anything is refused: the release's cards are mounted there (work package 70). An
   invalid file stops here and changes nothing: the messages name the room, radiator, bill, lamp,
   machine or field, and the applied copies, the dashboard, the generated automations and Home
   Assistant stay as they were. Without
   ``cave/costs.yaml``, ``cave/garage.yaml``, ``cave/cooling.yaml``, ``cave/lamps.yaml``,
   ``cave/laundry.yaml``, ``cave/parcels.yaml``, ``cave/cameras.yaml``, ``cave/bins.yaml``,
   ``cave/dwd.yaml``, ``cave/batteries.yaml``, ``cave/tv.yaml`` or ``cave/plan.yaml`` that
   file's applied copy is
   removed, if there was one: that part was taken out.
   With ``cave/bins.yaml``, the calendar ``cave/bins.ics`` beside it is read and the dates taken
   from it are stored as ``cave/.applied/bins-dates.json`` (``bins.py``, concept section 21); a
   calendar that cannot be taken is a warning and changes nothing else.
   When the cost configuration has a ``radio`` block, write wmbusmeters' configuration and
   meter files into the state directory and restart the service if it runs; when the block was
   removed, remove them and stop it (``radio.py``, work package 30).
2. Regenerate ``dashboards/heating.yaml``, ``dashboards/wall.yaml``, ``dashboards/neon.yaml``,
   ``dashboards/floor_plan.yaml``, ``dashboards/month.yaml`` and ``dashboards/extras.yaml`` from
   the applied copies with
   ``tools/render_dashboard.py``, run in a one-off Home Assistant container (it needs PyYAML,
   which is there); with costs it has a costs view, with a garage door the door's card, with
   cooling the cooling card, with lamps a tile per lamp, with laundry the laundry's card, with a
   plan the plan view; the same run writes rule B3's automations from the applied ``lamps.yaml``,
   the cameras' from ``cameras.yaml``, the TV's from ``tv.yaml`` and the calendars' from
   ``household.yaml`` into ``cave/.automations``,
   or removes them there when that file was taken out. ``dashboard.regenerate`` does it, which
   ``update`` uses after an install too; a dashboard that comes out the same is left untouched.
   What it made is recorded
   in ``CAVE_DATA/.cave/dashboard.json`` (``_update_dashboard.made_by_apply``), so that the next
   run of ``cave update`` does not make it again.
3. Tell Home Assistant to reload ``cave_heating``, ``cave_costs`` while costs are or were
   configured, ``cave_garage`` while a garage door is or was configured, ``cave_cooling`` while
   cooling is or was configured (its rooms read the heating's thermostats, so it is reloaded also
   when only ``heating.yaml`` changed), ``cave_laundry`` while laundry is or was configured (it
   reloads only for a copy that differs from what runs), ``cave_parcels``, ``cave_bins``,
   ``cave_dwd`` and ``cave_batteries`` while their file is or was configured, and its automations
   while lamps are or were configured, or the generated automations differ from what it was last
   told to load (B3 reads the heating's rooms and settings too). A reload of the automations that
   did not happen is recorded as owed, and the next run of ``cave update`` does it.
   ``cave_garage``'s reload restarts the door's controller only when the applied copy differs from
   what runs (a restart is a start for the door: no impulse for one travel time, rule G6), so an
   apply that changes only the heating leaves the door alone, and a second apply after a reload
   that failed still takes effect.
   Without a script token (before ``cave bootstrap``) it says that Home Assistant has to be
   restarted instead.

The applied copies are written one after the other, each atomically. An interruption between
them (Ctrl-C, a full disk) can leave a new heating with the old costs or cooling; running
``./cave apply`` again stores them all from the edited files, and until then ``cave_costs`` and
``cave_cooling`` raise their repair notices if the old copy names a room the new heating
dropped, and ``cave update`` refuses to update.

From step 2 on, the applied copy is already stored, so a failure there cannot undo it. The command
carries on as far as it can and ends with a summary of exactly what state each of the three
things is in, and a non-zero status when something still needs the person's attention:

* The dashboard could not be generated: the old dashboard file is untouched (the generator
  replaces it in one step or not at all), the heating still follows the new applied copy, and the
  message of the generator is shown. Fix the cause and run ``./cave apply`` again.
* Home Assistant could not be told (not running, or ``cave_heating`` is not loaded in it): the
  applied copy and the dashboard are new, and Home Assistant loads the applied copy when it
  starts, so the message says to start or restart it.
"""

from __future__ import annotations

import argparse
import os
from dataclasses import dataclass, field
from pathlib import Path

from .. import dashboard, integrations, nofollow, radio
from ..context import Context
from ..errors import CaveError
from ..ha import HAError, HAUnreachable
from ..heating import store_applied, validate_bytes
from ..lock import LockBusy
from ..signals import outlives_the_terminal
from ._common import require_initialised
from ._update_dashboard import UNREADABLE, automations_now, load, made_by_apply, unreadable_note
from ._update_state import refused_while_pending

HELP = (
    "Validate cave/heating.yaml (and cave/costs.yaml, cave/garage.yaml, cave/cooling.yaml, "
    "cave/lamps.yaml, cave/laundry.yaml, cave/parcels.yaml, cave/cameras.yaml, "
    "cave/bins.yaml, cave/dwd.yaml, cave/batteries.yaml, cave/tv.yaml, cave/household.yaml, "
    "cave/plan.yaml), "
    "then use them: regenerate "
    "the dashboard and the generated automations and reload cave_heating (and cave_costs, "
    "cave_garage, cave_cooling, cave_laundry, cave_parcels, cave_bins, cave_dwd, "
    "cave_batteries, the automations)"
)

RESTART_COMMAND = "./cave restart homeassistant"


@dataclass
class _Outcome:
    """What each of the three things ended up as, for the summary."""

    applied: str = ""
    copies: dict[str, str] = field(default_factory=dict)
    """What became of each optional file's applied copy, by the row's key."""
    radio: str = ""
    dashboard: str = ""
    home_assistant: str = ""
    needs_attention: bool = False


def _regenerate_dashboard(ctx: Context, outcome: _Outcome) -> bool:
    """Run the generator (``dashboard.regenerate``, which ``update`` runs too); on failure show
    its message and say that the old dashboard stands. Whether it ran."""
    made = dashboard.regenerate(ctx)
    result = made.result
    if result.ok:
        for line in made.said:
            ctx.warn(line)
        outcome.dashboard = "regenerated (dashboards/heating.yaml, shown at /cave-heating)"
        return True
    for line in result.output.splitlines():
        if line.strip():
            ctx.warn(line.rstrip())
    outcome.dashboard = (
        f"NOT regenerated (exit status {result.returncode}); the dashboard is still the previous "
        "one and does not match the new applied copy. Fix the cause above and run "
        "`./cave apply` again"
    )
    outcome.needs_attention = True
    return False


def _reload(ctx: Context, outcome: _Outcome, domain: str = "cave_heating") -> str:
    """Call ``<domain>.reload`` and say what became of it, or what to do instead; it was done
    when the answer is ``reloaded(domain)``."""
    try:
        client = ctx.ha()
    except CaveError as error:
        outcome.needs_attention = True
        return (
            f"not told: {error}. Home Assistant loads the applied copy when it is "
            f"restarted: `{RESTART_COMMAND}`"
        )
    if client is None:
        return (
            "not told, because there is no script token yet (`./cave bootstrap` creates it). "
            f"Home Assistant has to be restarted instead: `{RESTART_COMMAND}`"
        )
    try:
        if not client.has_service(domain, "reload"):
            outcome.needs_attention = True
            return (
                f"not told: the running Home Assistant has no {domain}.reload, so the "
                f"integration is not loaded in it. Restart it: `{RESTART_COMMAND}`"
            )
        client.call_service(domain, "reload")
    except HAUnreachable as error:
        outcome.needs_attention = True
        return (
            f"not told: {error}. It loads the applied copy when it starts; "
            "start it with `./cave up`"
        )
    except HAError as error:
        outcome.needs_attention = True
        if error.status == 401:
            return (
                "not told: Home Assistant did not accept the script token "
                f"({ctx.paths.token}). `./cave bootstrap` creates a new one. The applied copy "
                f"is stored and is loaded when Home Assistant restarts: `{RESTART_COMMAND}`"
            )
        # Home Assistant's own words, in full: for an invalid applied copy they are the problems.
        ctx.warn(str(error))
        return (
            f"reload refused (answer {error.status}, shown above); the configuration that was "
            "running stays in effect. The applied copy is stored and is loaded when Home "
            f"Assistant restarts: `{RESTART_COMMAND}`"
        )
    return reloaded(domain)


def reloaded(domain: str) -> str:
    return f"{domain} reloaded"


def _hidden_by_the_cards(directory: Path) -> Path | None:
    """What the mount of the release's cards at ``www/cave`` would hide: a file, a link or anything
    else where the directory should be, or the first entry in it."""
    if not os.path.lexists(directory):
        return None
    if directory.is_symlink() or not directory.is_dir():
        return directory
    # What a Mac's file manager leaves behind is nobody's file.
    entries = sorted(entry for entry in directory.iterdir() if entry.name != ".DS_Store")
    return entries[0] if entries else None


@dataclass
class _Progress:
    """How far a run got, for the report of an error that ends it."""

    storing: bool = False
    """The heating's applied copy is stored, and the other files follow."""
    changed: list[str] = field(default_factory=list)
    """The applied copies this run has replaced or removed."""


@outlives_the_terminal()
def run(ctx: Context, args: argparse.Namespace) -> int:
    require_initialised(ctx)
    progress = _Progress()
    try:
        with ctx.lock("apply"):
            return _apply(ctx, progress)
    except LockBusy as error:
        ctx.warn(str(error))
        ctx.warn("Nothing was changed.")
        return 1
    except OSError as error:
        # The state directory is read-only or owned by someone else, or a file cannot be read or
        # written. Each file is replaced in one step, but one may be before another fails.
        where = f" ({error.filename})" if error.filename else ""
        ctx.warn(f"cannot read or write the state directory{where}: {error.strerror or error}")
        if progress.storing:
            already = ", ".join(progress.changed)
            named = f" (the applied copy of {already} already was)" if already else ""
            ctx.warn(
                f"Part of it may have been applied{named}; run `./cave apply` again once this "
                "is fixed."
            )
        else:
            ctx.warn("Nothing was changed.")
        return 1


def _apply(ctx: Context, progress: _Progress) -> int:
    if refused_while_pending(ctx, "Not applied"):
        return 1
    # Only after the check above: a restore that stopped half-way may have set the file aside, and
    # `init` is then the wrong advice.
    paths = ctx.paths
    if not paths.heating.is_file():
        raise CaveError(f"{paths.heating} does not exist; run `./cave init` first")
    hidden = _hidden_by_the_cards(paths.own_www)
    if hidden is not None:
        ctx.warn(
            f"{hidden} is in {paths.own_www}, which the release's own cards are mounted over, so "
            "Home Assistant would not show it. Move it elsewhere in www/ (or remove it), then run "
            "`./cave apply` again."
        )
        ctx.warn("Nothing was changed.")
        return 1
    # Each file is read once: the bytes that are validated are the bytes that are stored. Only a
    # regular file reached without following a link is read (`nofollow`); anything else is an
    # OSError, which `run` reports.
    heating = nofollow.read_bytes(paths.heating, paths.data)
    rows = integrations.ROWS
    edited: dict[str, bytes | None] = {}
    for row in rows:
        file = row.edited(paths)
        edited[row.key] = nofollow.read_bytes(file, paths.data) if file.is_file() else None
    checked, messages = validate_bytes(ctx, heating, str(paths.heating))
    if not checked.ok:
        ctx.warn(f"{paths.heating} is not valid:")
        for line in messages:
            ctx.warn(f"  {line}")
        ctx.warn(
            "Nothing was changed: the applied copy, the dashboard and Home Assistant "
            "are as they were."
        )
        return 1
    row_messages: dict[str, tuple[str, ...]] = {}
    for row in rows:
        content = edited[row.key]
        if content is None:
            continue
        file = row.edited(paths)
        # Against the files it needs, as they are applied with it.
        row_checked, row_messages[row.key] = row.validate(
            ctx, content, str(file), heating, {key: edited.get(key) for key in row.needs}
        )
        if not row_checked.ok:
            ctx.warn(f"{file} is not valid:")
            for line in row_messages[row.key]:
                ctx.warn(f"  {line}")
            ctx.warn(
                f"Nothing was changed: the applied copies, the dashboard{row.also_untouched} "
                "and Home Assistant are as they were."
            )
            return 1

    ctx.say(f"{paths.heating} is valid.")
    for line in messages:
        ctx.say(f"  {line}")
    for row in rows:
        if edited[row.key] is not None:
            ctx.say(f"{row.edited(paths)} is valid.")
            for line in row_messages[row.key]:
                ctx.say(f"  {line}")
    had = {row.key: row.applied(paths).is_file() for row in rows}
    changed = store_applied(ctx, heating)
    progress.storing = True  # from here on more than one file is written, one after another
    if changed:
        progress.changed.append("heating.yaml")
    outcome = _Outcome(applied="updated" if changed else "unchanged (already up to date)")
    for row in rows:
        content = edited[row.key]
        if content is not None:
            replaced = row.store_applied(ctx, content)
            if replaced:
                progress.changed.append(row.edited_name)
            outcome.copies[row.key] = "updated" if replaced else "unchanged (already up to date)"
        elif had[row.key]:
            row.store_applied(ctx, None)
            progress.changed.append(row.edited_name)
            outcome.copies[row.key] = f"removed: there is no {row.edited_name} any more"
        if row is integrations.COSTS:
            # After the applied copies, which the integration's reader of the meters reads.
            wanted = content is not None and any(
                line.startswith(radio.VALIDATOR_MARK) for line in row_messages[row.key]
            )
            if wanted or radio.configured(paths.wmbusmeters):
                outcome.radio, attention = radio.sync(ctx, wanted=wanted)
                outcome.needs_attention = outcome.needs_attention or attention

    made = _regenerate_dashboard(ctx, outcome)
    # What Home Assistant was last told to load, and what the generator has just written.
    told = load(ctx).automations
    written = automations_now(ctx)
    outcome.home_assistant = _reload(ctx, outcome)
    for row in rows:
        if row.component is not None and (edited[row.key] is not None or had[row.key]):
            # Each integration reloads only for a copy that differs from what runs (the cooling
            # also when only heating.yaml changed: its rooms read the heating's thermostats).
            outcome.home_assistant += "; " + _reload(ctx, outcome, row.component)
    loaded = told
    if edited[integrations.LAMPS.key] is not None or had[integrations.LAMPS.key] or written != told:
        # Also when only heating.yaml changed: B3 reads the rooms' follows_away, presence and
        # holiday. Home Assistant replaces only the automations whose configuration changed.
        if not made:
            outcome.home_assistant += (
                "; automations not reloaded: the generator did not run through (above)"
            )
        else:
            said = _reload(ctx, outcome, "automation")
            outcome.home_assistant += "; " + said
            if said == reloaded("automation") and written != UNREADABLE:
                loaded = written
    if made and written == UNREADABLE:
        # Never recorded as loaded: the next run of `cave update` says it again.
        ctx.warn(unreadable_note(ctx))
        outcome.needs_attention = True
    if made:
        made_by_apply(ctx, loaded)

    ctx.say(f"Applied copy:    {outcome.applied}")
    for row in rows:
        if outcome.copies.get(row.key):
            ctx.say(f"{f'Applied {row.key}:':<17}{outcome.copies[row.key]}")
        if row is integrations.COSTS and outcome.radio:
            ctx.say(f"Radio:           {outcome.radio}")
    ctx.say(f"Dashboard:       {outcome.dashboard}")
    ctx.say(f"Home Assistant:  {outcome.home_assistant}")
    return 1 if outcome.needs_attention else 0
