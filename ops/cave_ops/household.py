"""The household's configuration: validating ``household.yaml`` and storing its applied copy.

Concept sections 4.2, 4.5 and 24: the edited file is ``cave/household.yaml``, optional; the
applied copy ``cave/.applied/household.yaml`` is what the dashboard generator reads, and a home
without the file has neither. No integration reads it. The validator is
``python3 /cave/tools/household.py <file> --heating <heating.yaml>``, beside the generator, run in a
one-off Home Assistant container with ``/config`` as the working directory.
This module only runs it through the runner and never imports it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import nofollow
from .container import run_in_homeassistant
from .heating import refused
from .nofollow import NotRegularFile
from .paths import CONTAINER_CONFIG, HOUSEHOLD_VALIDATOR
from .runner import Result

if TYPE_CHECKING:
    from .context import Context

STAGED_PREFIX = ".validating-"


def validate(
    ctx: Context, content: bytes, heating: bytes, label: str
) -> tuple[Result, tuple[str, ...]]:
    """Validate exactly these bytes of ``household.yaml`` against these of ``heating.yaml``.

    They are staged in ``cave/`` under names of their own for this run and removed afterwards,
    so that the file a person saves meanwhile is not the one judged. Returns the validator's
    result and its messages, with the staged names replaced by ``label`` and ``heating.yaml``.
    """
    try:
        staging = nofollow.Staging(ctx.paths.ha_config / "cave", ctx.paths.data)
    except NotRegularFile as error:
        return refused(error)
    with staging:
        container_file, heating_file = (
            f"{CONTAINER_CONFIG}/cave/{staging.add(given, STAGED_PREFIX, '.yaml', 0o644)}"
            for given in (content, heating)
        )
        command = [HOUSEHOLD_VALIDATOR, container_file, "--heating", heating_file]
        result = run_in_homeassistant(ctx, command, workdir=CONTAINER_CONFIG)
    lines = (
        line.rstrip().replace(container_file, label).replace(heating_file, "heating.yaml")
        for line in result.output.splitlines()
    )
    return result, tuple(line for line in lines if line.strip())


def validation_result(ctx: Context) -> tuple[Result, tuple[str, ...]]:
    """The applied ``household.yaml`` against the applied ``heating.yaml``, for ``update``'s and
    ``restore``'s check of a release."""
    paths = ctx.paths
    try:
        content = nofollow.read_bytes(paths.applied("household"), paths.data)
        heating = nofollow.read_bytes(paths.heating_applied, paths.data)
    except NotRegularFile as error:
        return refused(error)
    return validate(ctx, content, heating, str(paths.applied("household")))


def store_applied(ctx: Context, content: bytes | None) -> bool:
    """Store ``content`` as the applied copy, atomically, or remove the copy for ``None`` (the
    file was taken out). Returns whether anything changed. Validate first: ``apply`` does."""
    target = ctx.paths.applied("household")
    if content is None:
        return nofollow.remove(target, ctx.paths.data)
    if nofollow.holds(target, ctx.paths.data, content):
        return False
    nofollow.replace(target, ctx.paths.data, content, 0o644, ".household-")
    return True
