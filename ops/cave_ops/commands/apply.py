"""``cave apply``: make an edited ``cave/heating.yaml``, and ``cave/costs.yaml``,
``cave/garage.yaml``, ``cave/cooling.yaml``, ``cave/lamps.yaml``, ``cave/laundry.yaml`` and
``cave/plan.yaml`` where they exist, take effect.

It holds the lock of concept section 4.5, the same one as ``update``, ``backup`` and ``restore``,
for its whole run. So two ``apply`` runs cannot interleave (one rendering the dashboard of a copy
the other has just replaced), and ``apply`` cannot change the applied copy between an update's
check of it against the new release and the restart that follows. When the lock is taken it says
who holds it and changes nothing.

Three steps, in this order (concept sections 4.4, 5.1, 13.5, 14.5, 15.9, 17.4 and 18.4):

1. Validate the edited file, the cost configuration against it when ``cave/costs.yaml`` exists,
   the garage door's configuration when ``cave/garage.yaml`` exists, the cooling's against the
   edited heating file when ``cave/cooling.yaml`` exists, the lamps' against it when
   ``cave/lamps.yaml`` exists, the laundry's when ``cave/laundry.yaml`` exists, and the floor
   plan's against the edited heating and lamps files when ``cave/plan.yaml`` exists (work package
   68); then store them as the applied copies. An invalid file stops here and changes nothing:
   the messages name the room, radiator, bill, lamp, machine or field, and the applied copies,
   the dashboard, the generated automations and Home Assistant stay as they were. Without
   ``cave/costs.yaml``, ``cave/garage.yaml``, ``cave/cooling.yaml``, ``cave/lamps.yaml``,
   ``cave/laundry.yaml`` or ``cave/plan.yaml`` that file's applied copy is removed, if there was
   one: the costs, the door, the cooling, the lamps, the laundry or the plan were taken out.
   When the cost configuration has a ``radio`` block, write wmbusmeters' configuration and
   meter files into the state directory and restart the service if it runs; when the block was
   removed, remove them and stop it (``radio.py``, work package 30).
2. Regenerate ``dashboards/heating.yaml`` from the applied copies with
   ``tools/render_dashboard.py``, run in a one-off Home Assistant container (it needs PyYAML,
   which is there); with costs it has a costs view, with a garage door the door's card, with
   cooling the cooling card, with lamps a tile per lamp, with laundry the laundry's card, with a
   plan the plan view; the same
   run writes rule B3's
   automations from the applied ``lamps.yaml`` into ``cave/.automations``, or removes them there
   when the lamps were taken out. ``dashboard.regenerate`` does it, which ``update`` uses after an
   install too; a dashboard that comes out the same is left untouched. What it made is recorded
   in ``CAVE_DATA/.cave/dashboard.json`` (``_update_dashboard.made_by_apply``), so that the next
   run of ``cave update`` does not make it again.
3. Tell Home Assistant to reload ``cave_heating``, ``cave_costs`` while costs are or were
   configured, ``cave_garage`` while a garage door is or was configured, ``cave_cooling`` while
   cooling is or was configured (its rooms read the heating's thermostats, so it is reloaded also
   when only ``heating.yaml`` changed), ``cave_laundry`` while laundry is or was configured (it
   reloads only for a copy that differs from what runs), and its automations while lamps are or
   were configured, or the generated automations differ from what it was last told to load (B3
   reads the heating's rooms and settings too). A reload of the automations that did not happen is
   recorded as owed, and the next run of ``cave update`` does it. ``cave_garage``'s reload restarts
   the door's controller only when the applied copy differs from what runs (a restart is a start
   for the door: no impulse for one travel time, rule G6), so an apply that changes only the
   heating leaves the door alone, and a second apply after a reload that failed still takes effect.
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
from dataclasses import dataclass

from .. import cooling, costs, dashboard, garage, lamps, laundry, nofollow, plan, radio
from ..context import Context
from ..errors import CaveError
from ..ha import HAError, HAUnreachable
from ..heating import store_applied, validate_bytes
from ..lock import LockBusy
from ._common import require_initialised
from ._update_dashboard import UNREADABLE, automations_now, load, made_by_apply, unreadable_note
from ._update_state import refused_while_pending

HELP = (
    "Validate cave/heating.yaml (and cave/costs.yaml, cave/garage.yaml, cave/cooling.yaml, "
    "cave/lamps.yaml, cave/laundry.yaml, cave/plan.yaml), then use them: regenerate the "
    "dashboard and the lamps' automations and reload cave_heating (and cave_costs, cave_garage, "
    "cave_cooling, cave_laundry, the automations)"
)

RESTART_COMMAND = "./cave restart homeassistant"


@dataclass
class _Outcome:
    """What each of the three things ended up as, for the summary."""

    applied: str = ""
    costs: str = ""
    radio: str = ""
    garage: str = ""
    cooling: str = ""
    lamps: str = ""
    laundry: str = ""
    plan: str = ""
    dashboard: str = ""
    home_assistant: str = ""
    needs_attention: bool = False


def _regenerate_dashboard(ctx: Context, outcome: _Outcome) -> bool:
    """Run the generator (``dashboard.regenerate``, which ``update`` runs too); on failure show
    its message and say that the old dashboard stands. Whether it ran."""
    result = dashboard.regenerate(ctx).result
    if result.ok:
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


def run(ctx: Context, args: argparse.Namespace) -> int:
    require_initialised(ctx)
    try:
        with ctx.lock("apply"):
            return _apply(ctx)
    except LockBusy as error:
        ctx.warn(str(error))
        ctx.warn("Nothing was changed.")
        return 1
    except OSError as error:
        # The state directory is read-only or owned by someone else, or the file cannot be read.
        # Both happen before the applied copy is replaced, and that is done in one step.
        where = f" ({error.filename})" if error.filename else ""
        ctx.warn(f"cannot read or write the state directory{where}: {error.strerror or error}")
        ctx.warn("Nothing was changed.")
        return 1


def _apply(ctx: Context) -> int:
    if refused_while_pending(ctx, "Not applied"):
        return 1
    # Only after the check above: a restore that stopped half-way may have set the file aside, and
    # `init` is then the wrong advice.
    paths = ctx.paths
    if not paths.heating.is_file():
        raise CaveError(f"{paths.heating} does not exist; run `./cave init` first")
    # Each file is read once: the bytes that are validated are the bytes that are stored. Only a
    # regular file reached without following a link is read (`nofollow`); anything else is an
    # OSError, which `run` reports.
    heating = nofollow.read_bytes(paths.heating, paths.data)
    cost_bytes = nofollow.read_bytes(paths.costs, paths.data) if paths.costs.is_file() else None
    garage_bytes = nofollow.read_bytes(paths.garage, paths.data) if paths.garage.is_file() else None
    cooling_bytes = (
        nofollow.read_bytes(paths.cooling, paths.data) if paths.cooling.is_file() else None
    )
    lamp_bytes = nofollow.read_bytes(paths.lamps, paths.data) if paths.lamps.is_file() else None
    laundry_bytes = (
        nofollow.read_bytes(paths.laundry, paths.data) if paths.laundry.is_file() else None
    )
    plan_bytes = nofollow.read_bytes(paths.plan, paths.data) if paths.plan.is_file() else None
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
    cost_messages: tuple[str, ...] = ()
    if cost_bytes is not None:
        cost_checked, cost_messages = costs.validate(
            ctx, cost_bytes, heating, str(paths.costs), cooling_bytes
        )
        if not cost_checked.ok:
            ctx.warn(f"{paths.costs} is not valid:")
            for line in cost_messages:
                ctx.warn(f"  {line}")
            ctx.warn(
                "Nothing was changed: the applied copies, the dashboard and Home Assistant "
                "are as they were."
            )
            return 1
    garage_messages: tuple[str, ...] = ()
    if garage_bytes is not None:
        garage_checked, garage_messages = garage.validate(ctx, garage_bytes, str(paths.garage))
        if not garage_checked.ok:
            ctx.warn(f"{paths.garage} is not valid:")
            for line in garage_messages:
                ctx.warn(f"  {line}")
            ctx.warn(
                "Nothing was changed: the applied copies, the dashboard and Home Assistant "
                "are as they were."
            )
            return 1
    cooling_messages: tuple[str, ...] = ()
    if cooling_bytes is not None:
        cooling_checked, cooling_messages = cooling.validate(
            ctx, cooling_bytes, heating, str(paths.cooling)
        )
        if not cooling_checked.ok:
            ctx.warn(f"{paths.cooling} is not valid:")
            for line in cooling_messages:
                ctx.warn(f"  {line}")
            ctx.warn(
                "Nothing was changed: the applied copies, the dashboard and Home Assistant "
                "are as they were."
            )
            return 1
    lamp_messages: tuple[str, ...] = ()
    if lamp_bytes is not None:
        # Against the garage door being applied with it: its relay is no lamp.
        lamps_checked, lamp_messages = lamps.validate(
            ctx, lamp_bytes, heating, str(paths.lamps), garage_bytes
        )
        if not lamps_checked.ok:
            ctx.warn(f"{paths.lamps} is not valid:")
            for line in lamp_messages:
                ctx.warn(f"  {line}")
            ctx.warn(
                "Nothing was changed: the applied copies, the dashboard, the lamps' automations "
                "and Home Assistant are as they were."
            )
            return 1
    laundry_messages: tuple[str, ...] = ()
    if laundry_bytes is not None:
        laundry_checked, laundry_messages = laundry.validate(ctx, laundry_bytes, str(paths.laundry))
        if not laundry_checked.ok:
            ctx.warn(f"{paths.laundry} is not valid:")
            for line in laundry_messages:
                ctx.warn(f"  {line}")
            ctx.warn(
                "Nothing was changed: the applied copies, the dashboard and Home Assistant "
                "are as they were."
            )
            return 1
    plan_messages: tuple[str, ...] = ()
    if plan_bytes is not None:
        # Against the heating and the lamps being applied with it: it places their rooms and lamps.
        plan_checked, plan_messages = plan.validate(
            ctx, plan_bytes, heating, str(paths.plan), lamp_bytes
        )
        if not plan_checked.ok:
            ctx.warn(f"{paths.plan} is not valid:")
            for line in plan_messages:
                ctx.warn(f"  {line}")
            ctx.warn(
                "Nothing was changed: the applied copies, the dashboard and Home Assistant "
                "are as they were."
            )
            return 1

    ctx.say(f"{paths.heating} is valid.")
    for line in messages:
        ctx.say(f"  {line}")
    if cost_bytes is not None:
        ctx.say(f"{paths.costs} is valid.")
        for line in cost_messages:
            ctx.say(f"  {line}")
    if garage_bytes is not None:
        ctx.say(f"{paths.garage} is valid.")
        for line in garage_messages:
            ctx.say(f"  {line}")
    if cooling_bytes is not None:
        ctx.say(f"{paths.cooling} is valid.")
        for line in cooling_messages:
            ctx.say(f"  {line}")
    if lamp_bytes is not None:
        ctx.say(f"{paths.lamps} is valid.")
        for line in lamp_messages:
            ctx.say(f"  {line}")
    if laundry_bytes is not None:
        ctx.say(f"{paths.laundry} is valid.")
        for line in laundry_messages:
            ctx.say(f"  {line}")
    if plan_bytes is not None:
        ctx.say(f"{paths.plan} is valid.")
        for line in plan_messages:
            ctx.say(f"  {line}")
    had_costs = paths.costs_applied.is_file()
    had_garage = paths.garage_applied.is_file()
    had_cooling = paths.cooling_applied.is_file()
    had_lamps = paths.lamps_applied.is_file()
    had_laundry = paths.laundry_applied.is_file()
    had_plan = paths.plan_applied.is_file()
    changed = store_applied(ctx, heating)
    outcome = _Outcome(applied="updated" if changed else "unchanged (already up to date)")
    if cost_bytes is not None:
        stored = costs.store_applied(ctx, cost_bytes)
        outcome.costs = "updated" if stored else "unchanged (already up to date)"
    elif had_costs:
        costs.store_applied(ctx, None)
        outcome.costs = "removed: there is no cave/costs.yaml any more"
    # After the applied copies, which the integration's reader of the meters reads.
    wanted = cost_bytes is not None and any(
        line.startswith(radio.VALIDATOR_MARK) for line in cost_messages
    )
    if wanted or radio.configured(paths.wmbusmeters):
        outcome.radio, attention = radio.sync(ctx, wanted=wanted)
        outcome.needs_attention = outcome.needs_attention or attention
    if garage_bytes is not None:
        stored_garage = garage.store_applied(ctx, garage_bytes)
        outcome.garage = "updated" if stored_garage else "unchanged (already up to date)"
    elif had_garage:
        garage.store_applied(ctx, None)
        outcome.garage = "removed: there is no cave/garage.yaml any more"
    if cooling_bytes is not None:
        stored_cooling = cooling.store_applied(ctx, cooling_bytes)
        outcome.cooling = "updated" if stored_cooling else "unchanged (already up to date)"
    elif had_cooling:
        cooling.store_applied(ctx, None)
        outcome.cooling = "removed: there is no cave/cooling.yaml any more"
    if lamp_bytes is not None:
        stored_lamps = lamps.store_applied(ctx, lamp_bytes)
        outcome.lamps = "updated" if stored_lamps else "unchanged (already up to date)"
    elif had_lamps:
        lamps.store_applied(ctx, None)
        outcome.lamps = "removed: there is no cave/lamps.yaml any more"
    if laundry_bytes is not None:
        stored_laundry = laundry.store_applied(ctx, laundry_bytes)
        outcome.laundry = "updated" if stored_laundry else "unchanged (already up to date)"
    elif had_laundry:
        laundry.store_applied(ctx, None)
        outcome.laundry = "removed: there is no cave/laundry.yaml any more"
    if plan_bytes is not None:
        stored_plan = plan.store_applied(ctx, plan_bytes)
        outcome.plan = "updated" if stored_plan else "unchanged (already up to date)"
    elif had_plan:
        plan.store_applied(ctx, None)
        outcome.plan = "removed: there is no cave/plan.yaml any more"

    made = _regenerate_dashboard(ctx, outcome)
    # What Home Assistant was last told to load, and what the generator has just written.
    told = load(ctx).automations
    written = automations_now(ctx)
    outcome.home_assistant = _reload(ctx, outcome)
    if cost_bytes is not None or had_costs:
        outcome.home_assistant += "; " + _reload(ctx, outcome, "cave_costs")
    if garage_bytes is not None or had_garage:
        # The integration restarts the door only for a copy that differs from what runs.
        outcome.home_assistant += "; " + _reload(ctx, outcome, "cave_garage")
    if cooling_bytes is not None or had_cooling:
        # Also when only heating.yaml changed: the rooms read the heating's thermostats (C1).
        outcome.home_assistant += "; " + _reload(ctx, outcome, "cave_cooling")
    if laundry_bytes is not None or had_laundry:
        # The integration reloads only for a copy that differs from what runs.
        outcome.home_assistant += "; " + _reload(ctx, outcome, "cave_laundry")
    loaded = told
    if lamp_bytes is not None or had_lamps or written != told:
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
    if outcome.costs:
        ctx.say(f"Applied costs:   {outcome.costs}")
    if outcome.radio:
        ctx.say(f"Radio:           {outcome.radio}")
    if outcome.garage:
        ctx.say(f"Applied garage:  {outcome.garage}")
    if outcome.cooling:
        ctx.say(f"Applied cooling: {outcome.cooling}")
    if outcome.lamps:
        ctx.say(f"Applied lamps:   {outcome.lamps}")
    if outcome.laundry:
        ctx.say(f"Applied laundry: {outcome.laundry}")
    if outcome.plan:
        ctx.say(f"Applied plan:    {outcome.plan}")
    ctx.say(f"Dashboard:       {outcome.dashboard}")
    ctx.say(f"Home Assistant:  {outcome.home_assistant}")
    return 1 if outcome.needs_attention else 0
