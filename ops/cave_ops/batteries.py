"""The batteries' configuration: validating ``batteries.yaml`` and storing its applied copy.

Concept sections 4.2, 4.5 and 6: the edited file is ``cave/batteries.yaml``, optional; the
applied copy ``cave/.applied/batteries.yaml`` is the only file ``cave_batteries`` reads, and a
home without the battery forecast has neither. The validator is
``python -m custom_components.cave_batteries.validate <file>``, run in a one-off Home Assistant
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

VALIDATOR_MODULE = "custom_components.cave_batteries.validate"
STAGED_PREFIX = ".validating-"


def validate(ctx: Context, content: bytes, label: str) -> tuple[Result, tuple[str, ...]]:
    """Validate exactly these bytes of ``batteries.yaml``.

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
    """The applied ``batteries.yaml``, for ``update``'s and ``restore``'s check of a release."""
    paths = ctx.paths
    try:
        content = nofollow.read_bytes(paths.applied("batteries"), paths.data)
    except NotRegularFile as error:
        return refused(error)
    return validate(ctx, content, str(paths.applied("batteries")))


def store_applied(ctx: Context, content: bytes | None) -> bool:
    """Store ``content`` as the applied copy, atomically, or remove the copy for ``None`` (the
    battery forecast was taken out). Returns whether anything changed. Validate first: ``apply``
    does."""
    target = ctx.paths.applied("batteries")
    if content is None:
        return nofollow.remove(target, ctx.paths.data)
    if nofollow.holds(target, ctx.paths.data, content):
        return False
    nofollow.replace(target, ctx.paths.data, content, 0o644, ".batteries-")
    return True
