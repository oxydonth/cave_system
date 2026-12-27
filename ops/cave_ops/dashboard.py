"""The heating dashboard (concept sections 4.5 and 6): regenerated from the applied copies.

``apply`` regenerates it after storing new applied copies, and ``update`` after installing a
release, with that release's generator (``tools/render_dashboard.py`` of the checkout, mounted at
``/cave/tools``), in a one-off Home Assistant container. Both pass the same files: the applied
``heating.yaml``, and the applied ``costs.yaml``, ``garage.yaml``, ``cooling.yaml``,
``lamps.yaml``, ``laundry.yaml``, ``parcels.yaml``, ``cameras.yaml``, ``bins.yaml``,
``dwd.yaml``, ``tv.yaml``, ``household.yaml`` and ``plan.yaml`` where they exist. ``demo`` passes
its own state's.

The dashboard is written in the language of the messages (``language.ENTITY``), asked once per
run. Without an answer it keeps the language of the file there is, which the generator says in a
line of its header; English only without a file. A release's generator from before work package
79 takes no ``--language``, so it is given only for German.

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

from . import integrations, language, nofollow
from .container import DEFAULT_TIMEOUT, run_in_homeassistant
from .paths import (
    APPLIED_IN_CONTAINER,
    AUTOMATIONS_IN_CONTAINER,
    DASHBOARD_IN_CONTAINER,
    GENERATOR,
    Paths,
)
from .runner import Result
from .texts import ENGLISH, GERMAN

if TYPE_CHECKING:
    from .context import Context

LANGUAGE_LINE = "# Language: "
"""What the generator writes into a dashboard's header when it is not English
(``tools/render_dashboard.py``)."""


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

    @property
    def said(self) -> list[str]:
        """What the generator itself said although it succeeded, such as that the page Extras
        could not be made. Only its own lines: Compose writes progress to the same stream."""
        if not self.ok:
            return []
        lines = self.result.output.splitlines()
        return [line.rstrip() for line in lines if line.startswith("render_dashboard:")]


def generator_arguments(paths: Paths) -> list[str]:
    """The generator and its files, as the container sees them, for the applied copies there are."""
    arguments = [GENERATOR, APPLIED_IN_CONTAINER, DASHBOARD_IN_CONTAINER]
    for row in integrations.ROWS:
        if row.generator_flag is not None and row.applied(paths).is_file():
            arguments += [row.generator_flag, row.applied_in_container]
    # Always: without lamps the generator removes what it made for them, and makes no directory.
    return [*arguments, "--automations", AUTOMATIONS_IN_CONTAINER]


def asked_language(ctx: Context) -> str | None:
    """``language.answered_language``, asked once per run (``None``, no answer, included)."""
    if not ctx.language_answers:
        ctx.language_answers.append(language.answered_language(ctx))
    return ctx.language_answers[0]


def file_language(ctx: Context) -> str:
    """The language of the heating dashboard there is, from its header; English when it says
    none, or cannot be read. The generator writes that file after the other dashboards it can
    fail on, so a run cut off half-way keeps the language it had."""
    try:
        content = nofollow.read_bytes(ctx.paths.dashboard, ctx.paths.data)
    except OSError:
        return ENGLISH
    for line in content.split(b"\n"):
        if not line.startswith(b"#"):
            break
        if line == f"{LANGUAGE_LINE}{GERMAN}".encode():
            return GERMAN
    return ENGLISH


def _content(ctx: Context) -> tuple[tuple[bytes, int] | None, ...]:
    """The bytes and mode of each file the generator writes into ``dashboards/`` (the heating's,
    the wall's, the neon look's, the floor plan's, the month's and the page Extras): it writes a
    file when one is not what it makes. ``None`` for one that cannot be read, is not there or is
    not a regular file (read without following a link, ``nofollow``)."""
    found: list[tuple[bytes, int] | None] = []
    paths = ctx.paths
    for path in (
        paths.dashboard,
        paths.wall_dashboard,
        paths.neon_dashboard,
        paths.floor_plan_dashboard,
        paths.month_dashboard,
        paths.extras_dashboard,
    ):
        try:
            found.append(nofollow.read_bytes_and_mode(path, ctx.paths.data))
        except OSError:
            found.append(None)
    return tuple(found)


def regenerate(ctx: Context, *, timeout: float | None = DEFAULT_TIMEOUT) -> Regenerated:
    """Run the checked-out release's generator on the applied copies. Raises nothing of its own;
    a generator that failed or could not run is ``ok`` false, and the old file is untouched."""
    arguments = generator_arguments(ctx.paths)
    if (asked_language(ctx) or file_language(ctx)) == GERMAN:
        arguments += ["--language", GERMAN]
    before = _content(ctx)
    result = run_in_homeassistant(ctx, arguments, timeout=timeout)
    changed = result.ok and _content(ctx) != before
    return Regenerated(result, changed)
