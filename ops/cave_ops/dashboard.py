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

from . import integrations, nofollow
from .container import DEFAULT_TIMEOUT, run_in_homeassistant
from .paths import (
    APPLIED_IN_CONTAINER,
    AUTOMATIONS_IN_CONTAINER,
    DASHBOARD_IN_CONTAINER,
    GENERATOR,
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
    for row in integrations.ROWS:
        if row.generator_flag is not None and row.applied(paths).is_file():
            arguments += [row.generator_flag, row.applied_in_container]
    # Always: without lamps the generator removes what it made for them, and makes no directory.
    return [*arguments, "--automations", AUTOMATIONS_IN_CONTAINER]


def _content(ctx: Context) -> tuple[tuple[bytes, int] | None, ...]:
    """The bytes and mode of each file the generator writes into ``dashboards/`` (the heating's,
    the wall's, the neon look's, the floor plan's and the month's): it writes a file when one is
    not what it makes. ``None`` for one that cannot be read, is not there or is not a regular
    file (read without following a link, ``nofollow``)."""
    found: list[tuple[bytes, int] | None] = []
    paths = ctx.paths
    for path in (
        paths.dashboard,
        paths.wall_dashboard,
        paths.neon_dashboard,
        paths.floor_plan_dashboard,
        paths.month_dashboard,
    ):
        try:
            found.append(nofollow.read_bytes_and_mode(path, ctx.paths.data))
        except OSError:
            found.append(None)
    return tuple(found)


def regenerate(ctx: Context, *, timeout: float | None = DEFAULT_TIMEOUT) -> Regenerated:
    """Run the checked-out release's generator on the applied copies. Raises nothing of its own;
    a generator that failed or could not run is ``ok`` false, and the old file is untouched."""
    before = _content(ctx)
    result = run_in_homeassistant(ctx, generator_arguments(ctx.paths), timeout=timeout)
    changed = result.ok and _content(ctx) != before
    return Regenerated(result, changed)
