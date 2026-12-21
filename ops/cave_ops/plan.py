"""The floor plan's configuration: validating ``plan.yaml`` and storing its applied copy.

Concept sections 4.2, 4.4, 4.5 and 6 (work package 68): the edited file is ``cave/plan.yaml``,
optional; the applied copy ``cave/.applied/plan.yaml`` is what the dashboard generator reads for
its plan view, and a home without a plan has neither. No integration reads it. The validator is
``python3 /cave/tools/plan.py <file> --heating <heating.yaml> [--lamps <lamps.yaml>]``, beside
the generator, run in a one-off Home Assistant container with ``/config`` as the working
directory, because the rooms and lamps it places must be those of the files it is applied with.
This module only runs it through the runner and never imports it. The picture it names is the
owner's, in ``/config/www``; nothing here reads or writes it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import nofollow
from .container import run_in_homeassistant
from .heating import refused
from .nofollow import NotRegularFile
from .paths import CONTAINER_CONFIG, PLAN_VALIDATOR
from .runner import Result

if TYPE_CHECKING:
    from .context import Context

STAGED_PREFIX = ".validating-"


def validate(
    ctx: Context, plan: bytes, heating: bytes, label: str, lamps: bytes | None = None
) -> tuple[Result, tuple[str, ...]]:
    """Validate exactly these bytes of ``plan.yaml`` against these bytes of ``heating.yaml`` and,
    in a home with lamps, of ``lamps.yaml``.

    They are staged in ``cave/`` under names of their own for this run and removed afterwards,
    so that the file a person saves meanwhile is not the one judged. Returns the validator's
    result and its messages, with the staged names replaced by ``label``, ``heating.yaml`` and
    ``lamps.yaml``.
    """
    try:
        staging = nofollow.Staging(ctx.paths.ha_config / "cave", ctx.paths.data)
    except NotRegularFile as error:
        return refused(error)
    lamps_file = None
    with staging:
        plan_name = staging.add(plan, STAGED_PREFIX, ".yaml", 0o644)
        heating_name = staging.add(heating, STAGED_PREFIX, ".yaml", 0o644)
        plan_file = f"{CONTAINER_CONFIG}/cave/{plan_name}"
        heating_file = f"{CONTAINER_CONFIG}/cave/{heating_name}"
        command = [PLAN_VALIDATOR, plan_file, "--heating", heating_file]
        if lamps is not None:
            lamps_name = staging.add(lamps, STAGED_PREFIX, ".yaml", 0o644)
            lamps_file = f"{CONTAINER_CONFIG}/cave/{lamps_name}"
            command += ["--lamps", lamps_file]
        result = run_in_homeassistant(ctx, command, workdir=CONTAINER_CONFIG)
    lines = (
        line.rstrip().replace(plan_file, label).replace(heating_file, "heating.yaml")
        for line in result.output.splitlines()
    )
    if lamps_file is not None:
        lines = (line.replace(lamps_file, "lamps.yaml") for line in lines)
    return result, tuple(line for line in lines if line.strip())


def validation_result(ctx: Context) -> tuple[Result, tuple[str, ...]]:
    """The applied ``plan.yaml`` against the applied ``heating.yaml`` and the applied
    ``lamps.yaml`` where there is one, for ``update``'s check of a new release and ``restore``'s
    check of what it put in place."""
    paths = ctx.paths
    try:
        plan = nofollow.read_bytes(paths.plan_applied, paths.data)
        heating = nofollow.read_bytes(paths.heating_applied, paths.data)
        lamps = (
            nofollow.read_bytes(paths.lamps_applied, paths.data)
            if paths.lamps_applied.is_file()
            else None
        )
    except NotRegularFile as error:
        return refused(error)
    return validate(ctx, plan, heating, str(paths.plan_applied), lamps)


def store_applied(ctx: Context, content: bytes | None) -> bool:
    """Store ``content`` as the applied copy, atomically, or remove the copy for ``None`` (the
    plan was taken out). Returns whether anything changed. Validate first: ``apply`` does."""
    target = ctx.paths.plan_applied
    if content is None:
        return nofollow.remove(target, ctx.paths.data)
    if nofollow.holds(target, ctx.paths.data, content):
        return False
    nofollow.replace(target, ctx.paths.data, content, 0o644, ".plan-")
    return True
