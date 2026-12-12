"""The cooling configuration: validating ``cooling.yaml`` and storing its applied copy.

Concept sections 4.2, 4.5 and 14.5: the edited file is ``cave/cooling.yaml``, optional; the
applied copy ``cave/.applied/cooling.yaml`` is the only file of its own ``cave_cooling`` reads,
and a home without cooling has neither. The validator is
``python -m custom_components.cave_cooling.validate <file> --heating <heating.yaml>``, run in a
one-off Home Assistant container with ``/config`` as the working directory, because a cooled
room's heating room must be a room of the heating's file it is applied with. This module only
runs it through the runner and never imports it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import nofollow
from .container import run_in_homeassistant
from .heating import refused
from .nofollow import NotRegularFile
from .paths import CONTAINER_CONFIG
from .runner import Result

if TYPE_CHECKING:
    from .context import Context

VALIDATOR_MODULE = "custom_components.cave_cooling.validate"
STAGED_PREFIX = ".validating-"


def validate(
    ctx: Context, cooling: bytes, heating: bytes, label: str
) -> tuple[Result, tuple[str, ...]]:
    """Validate exactly these bytes of ``cooling.yaml`` against these bytes of ``heating.yaml``.

    Both are staged in ``cave/`` under names of their own for this run and removed afterwards,
    so that the file a person saves meanwhile is not the one judged. Returns the validator's
    result and its messages, with the staged name replaced by ``label``.
    """
    try:
        staging = nofollow.Staging(ctx.paths.ha_config / "cave", ctx.paths.data)
    except NotRegularFile as error:
        return refused(error)
    with staging:
        cooling_name = staging.add(cooling, STAGED_PREFIX, ".yaml", 0o644)
        heating_name = staging.add(heating, STAGED_PREFIX, ".yaml", 0o644)
        cooling_file = f"{CONTAINER_CONFIG}/cave/{cooling_name}"
        heating_file = f"{CONTAINER_CONFIG}/cave/{heating_name}"
        result = run_in_homeassistant(
            ctx,
            ["-m", VALIDATOR_MODULE, cooling_file, "--heating", heating_file],
            workdir=CONTAINER_CONFIG,
        )
    lines = (
        line.rstrip().replace(cooling_file, label).replace(heating_file, "heating.yaml")
        for line in result.output.splitlines()
    )
    return result, tuple(line for line in lines if line.strip())


def validation_result(ctx: Context) -> tuple[Result, tuple[str, ...]]:
    """The applied ``cooling.yaml`` against the applied ``heating.yaml``, for ``update``'s check
    of a new release."""
    paths = ctx.paths
    try:
        cooling = nofollow.read_bytes(paths.cooling_applied, paths.data)
        heating = nofollow.read_bytes(paths.heating_applied, paths.data)
    except NotRegularFile as error:
        return refused(error)
    return validate(ctx, cooling, heating, str(paths.cooling_applied))


def store_applied(ctx: Context, content: bytes | None) -> bool:
    """Store ``content`` as the applied copy, atomically, or remove the copy for ``None`` (cooling
    was removed). Returns whether anything changed. Validate first: ``apply`` does."""
    target = ctx.paths.cooling_applied
    if content is None:
        if not target.exists():
            return False
        target.unlink()
        return True
    if nofollow.holds(target, ctx.paths.data, content):
        return False
    nofollow.replace(target, ctx.paths.data, content, 0o644, ".cooling-")
    return True
