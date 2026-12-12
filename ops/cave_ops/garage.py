"""The garage door's configuration: validating ``garage.yaml`` and storing its applied copy.

Concept sections 4.2, 4.5 and 13.5: the edited file is ``cave/garage.yaml``, optional; the
applied copy ``cave/.applied/garage.yaml`` is the only file ``cave_garage`` reads, and a home
without a garage door has neither. The validator is
``python -m custom_components.cave_garage.validate <file>``, run in a one-off Home Assistant
container with ``/config`` as the working directory. This module only runs it through the runner
and never imports it.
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

VALIDATOR_MODULE = "custom_components.cave_garage.validate"
STAGED_PREFIX = ".validating-"


def validate(ctx: Context, content: bytes, label: str) -> tuple[Result, tuple[str, ...]]:
    """Validate exactly these bytes of ``garage.yaml``.

    They are staged in ``cave/`` under a name of their own for this run and removed afterwards,
    so that the file a person saves meanwhile is not the one judged. Returns the validator's
    result and its messages, with the staged name replaced by ``label``.
    """
    try:
        staging = nofollow.Staging(ctx.paths.ha_config / "cave", ctx.paths.data)
    except NotRegularFile as error:
        return refused(error)
    with staging:
        name = staging.add(content, STAGED_PREFIX, ".yaml", 0o644)
        container_file = f"{CONTAINER_CONFIG}/cave/{name}"
        result = run_in_homeassistant(
            ctx, ["-m", VALIDATOR_MODULE, container_file], workdir=CONTAINER_CONFIG
        )
    lines = (line.rstrip().replace(container_file, label) for line in result.output.splitlines())
    return result, tuple(line for line in lines if line.strip())


def validation_result(ctx: Context) -> tuple[Result, tuple[str, ...]]:
    """The applied ``garage.yaml``, for ``update``'s check of a new release."""
    paths = ctx.paths
    try:
        content = nofollow.read_bytes(paths.garage_applied, paths.data)
    except NotRegularFile as error:
        return refused(error)
    return validate(ctx, content, str(paths.garage_applied))


def store_applied(ctx: Context, content: bytes | None) -> bool:
    """Store ``content`` as the applied copy, atomically, or remove the copy for ``None`` (the
    garage door was taken out). Returns whether anything changed. Validate first: ``apply``
    does."""
    target = ctx.paths.garage_applied
    if content is None:
        if not target.exists():
            return False
        target.unlink()
        return True
    if nofollow.holds(target, ctx.paths.data, content):
        return False
    nofollow.replace(target, ctx.paths.data, content, 0o644, ".garage-")
    return True
