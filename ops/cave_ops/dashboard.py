"""The heating dashboard (concept sections 4.5 and 6): regenerated from the applied copies.

``apply`` regenerates it after storing new applied copies, and ``update`` after installing a
release, with that release's generator (``tools/render_dashboard.py`` of the checkout, mounted at
``/cave/tools``), in a one-off Home Assistant container. Both pass the same files: the applied
``heating.yaml``, and the applied ``costs.yaml``, ``garage.yaml``, ``cooling.yaml``,
``lamps.yaml``, ``laundry.yaml`` and ``plan.yaml`` where they exist. ``demo`` passes its own
state's.

The generator replaces the file in one step or not at all, and leaves a file alone that already
holds exactly what it would write. Home Assistant reads a dashboard in YAML mode again when its
file is newer than what it read, so nothing has to be reloaded after a regeneration.

The same run writes rule B3's automations from the applied ``lamps.yaml`` into
``cave/.automations`` (concept section 18.4), and removes them there when there are no lamps;
Home Assistant loads those only at its start or when told to reload its automations, which
``apply`` and ``update`` do (``_update_dashboard``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import nofollow
from .container import DEFAULT_TIMEOUT, run_in_homeassistant
from .paths import (
    APPLIED_IN_CONTAINER,
    AUTOMATIONS_IN_CONTAINER,
    COOLING_APPLIED_IN_CONTAINER,
    COSTS_APPLIED_IN_CONTAINER,
    DASHBOARD_IN_CONTAINER,
    GARAGE_APPLIED_IN_CONTAINER,
    GENERATOR,
    LAMPS_APPLIED_IN_CONTAINER,
    LAUNDRY_APPLIED_IN_CONTAINER,
    PLAN_APPLIED_IN_CONTAINER,
    Paths,
)
from .runner import Result

if TYPE_CHECKING:
    from .context import Context


@dataclass(frozen=True)
class Regenerated:
    """What became of a regeneration: the generator's ``result``, and whether it wrote the
    dashboard file (``changed``: its bytes or its mode differ from before; never for a generator
    that failed)."""

    result: Result
    changed: bool

    @property
    def ok(self) -> bool:
        return self.result.ok


def generator_arguments(paths: Paths) -> list[str]:
    """The generator and its files, as the container sees them, for the applied copies there are."""
    arguments = [GENERATOR, APPLIED_IN_CONTAINER, DASHBOARD_IN_CONTAINER]
    if paths.costs_applied.is_file():
        arguments += ["--costs", COSTS_APPLIED_IN_CONTAINER]
    if paths.garage_applied.is_file():
        arguments += ["--garage", GARAGE_APPLIED_IN_CONTAINER]
    if paths.cooling_applied.is_file():
        arguments += ["--cooling", COOLING_APPLIED_IN_CONTAINER]
    if paths.lamps_applied.is_file():
        arguments += ["--lamps", LAMPS_APPLIED_IN_CONTAINER]
    if paths.laundry_applied.is_file():
        arguments += ["--laundry", LAUNDRY_APPLIED_IN_CONTAINER]
    if paths.plan_applied.is_file():
        arguments += ["--plan", PLAN_APPLIED_IN_CONTAINER]
    # Always: without lamps the generator removes what it made for them, and makes no directory.
    return [*arguments, "--automations", AUTOMATIONS_IN_CONTAINER]


def _content(ctx: Context) -> tuple[bytes, int] | None:
    """The dashboard file's bytes and mode: the generator writes it when either is not what it
    makes. ``None`` when it cannot be read, is not there or is not a regular file (it is read
    without following a link, ``nofollow``)."""
    try:
        return nofollow.read_bytes_and_mode(ctx.paths.dashboard, ctx.paths.data)
    except OSError:
        return None


def regenerate(ctx: Context, *, timeout: float | None = DEFAULT_TIMEOUT) -> Regenerated:
    """Run the checked-out release's generator on the applied copies. Raises nothing of its own;
    a generator that failed or could not run is ``ok`` false, and the old file is untouched."""
    before = _content(ctx)
    result = run_in_homeassistant(ctx, generator_arguments(ctx.paths), timeout=timeout)
    changed = result.ok and _content(ctx) != before
    return Regenerated(result, changed)
