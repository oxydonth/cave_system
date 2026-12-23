"""The TV's configuration: validating ``tv.yaml`` and storing its applied copy.

Concept sections 4.2, 4.5 and 23.3: the edited file is ``cave/tv.yaml``, optional; the applied
copy ``cave/.applied/tv.yaml`` is what the dashboard generator reads, and a home without a TV has
neither. ``cave_heating`` never reads it. The validator is ``python3 /cave/tools/tv.py <file>
--heating <heating.yaml>``, beside the generator, run in a one-off Home Assistant container with
``/config`` as the working directory, because the TV may name no entity of the heating. This module
only runs it through the runner and never imports it. The automations made from the applied copy
are digested with the lamps' (``lamps.automations_digest``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import nofollow
from .container import run_in_homeassistant
from .heating import refused
from .nofollow import NotRegularFile
from .paths import CONTAINER_CONFIG, TV_VALIDATOR
from .runner import Result

if TYPE_CHECKING:
    from .context import Context

STAGED_PREFIX = ".validating-"


def validate(ctx: Context, tv: bytes, heating: bytes, label: str) -> tuple[Result, tuple[str, ...]]:
    """Validate exactly these bytes of ``tv.yaml`` against these of ``heating.yaml``.

    They are staged in ``cave/`` under names of their own for this run and removed afterwards, so
    that the file a person saves meanwhile is not the one judged. Returns the validator's result
    and its messages, with the staged names replaced by ``label`` and ``heating.yaml``.
    """
    try:
        staging = nofollow.Staging(ctx.paths.ha_config / "cave", ctx.paths.data)
    except NotRegularFile as error:
        return refused(error)
    with staging:
        tv_file, heating_file = (
            f"{CONTAINER_CONFIG}/cave/{staging.add(content, STAGED_PREFIX, '.yaml', 0o644)}"
            for content in (tv, heating)
        )
        command = [TV_VALIDATOR, tv_file, "--heating", heating_file]
        result = run_in_homeassistant(ctx, command, workdir=CONTAINER_CONFIG)
    lines = [
        line.rstrip().replace(tv_file, label).replace(heating_file, "heating.yaml")
        for line in result.output.splitlines()
    ]
    return result, tuple(line for line in lines if line.strip())


def validation_result(ctx: Context) -> tuple[Result, tuple[str, ...]]:
    """The applied ``tv.yaml`` against the applied ``heating.yaml``, for ``update``'s check of a
    new release and ``restore``'s check of what it put in place."""
    paths = ctx.paths
    try:
        tv = nofollow.read_bytes(paths.tv_applied, paths.data)
        heating = nofollow.read_bytes(paths.heating_applied, paths.data)
    except NotRegularFile as error:
        return refused(error)
    return validate(ctx, tv, heating, str(paths.tv_applied))


def store_applied(ctx: Context, content: bytes | None) -> bool:
    """Store ``content`` as the applied copy, atomically, or remove the copy for ``None`` (the TV
    was taken out). Returns whether anything changed. Validate first: ``apply`` does."""
    target = ctx.paths.tv_applied
    if content is None:
        return nofollow.remove(target, ctx.paths.data)
    if nofollow.holds(target, ctx.paths.data, content):
        return False
    nofollow.replace(target, ctx.paths.data, content, 0o644, ".tv-")
    return True
