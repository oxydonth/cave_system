"""The cameras' configuration: validating ``cameras.yaml`` and storing its applied copy.

Concept sections 4.2, 4.5 and 20.4: the edited file is ``cave/cameras.yaml``, optional; the applied
copy ``cave/.applied/cameras.yaml`` is what the dashboard generator reads, and a home without
cameras has neither. ``cave_heating`` never reads it. The validator is ``python3
/cave/tools/cameras.py <file> --heating <heating.yaml>``, beside the generator, run in a one-off
Home Assistant container with ``/config`` as the working directory, because a camera's room must be
a room of the heating's file, and no camera may name an entity of the other files. This module only
runs it through the runner and never imports it. The automations made from the applied copy are
digested with the lamps' (``lamps.automations_digest``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import nofollow
from .container import run_in_homeassistant
from .heating import refused
from .nofollow import NotRegularFile
from .paths import CAMERAS_VALIDATOR, CONTAINER_CONFIG
from .runner import Result

if TYPE_CHECKING:
    from .context import Context

STAGED_PREFIX = ".validating-"


def validate(
    ctx: Context,
    cameras: bytes,
    heating: bytes,
    label: str,
    garage: bytes | None = None,
    lamps: bytes | None = None,
    laundry: bytes | None = None,
) -> tuple[Result, tuple[str, ...]]:
    """Validate exactly these bytes of ``cameras.yaml`` against these of ``heating.yaml`` and,
    where the home has them, of ``garage.yaml``, ``lamps.yaml`` and ``laundry.yaml``.

    They are staged in ``cave/`` under names of their own for this run and removed afterwards, so
    that the file a person saves meanwhile is not the one judged. Returns the validator's result
    and its messages, with the staged names replaced by ``label`` and the files' own names.
    """
    try:
        staging = nofollow.Staging(ctx.paths.ha_config / "cave", ctx.paths.data)
    except NotRegularFile as error:
        return refused(error)
    replaced: dict[str, str] = {}
    with staging:
        command = [CAMERAS_VALIDATOR]
        for flag, name, content in (
            (None, label, cameras),
            ("--heating", "heating.yaml", heating),
            ("--garage", "garage.yaml", garage),
            ("--lamps", "lamps.yaml", lamps),
            ("--laundry", "laundry.yaml", laundry),
        ):
            if content is not None:
                staged = staging.add(content, STAGED_PREFIX, ".yaml", 0o644)
                replaced[f"{CONTAINER_CONFIG}/cave/{staged}"] = name
                command += [flag] if flag else []
                command.append(f"{CONTAINER_CONFIG}/cave/{staged}")
        result = run_in_homeassistant(ctx, command, workdir=CONTAINER_CONFIG)
    lines = [line.rstrip() for line in result.output.splitlines()]
    for staged, name in replaced.items():
        lines = [line.replace(staged, name) for line in lines]
    return result, tuple(line for line in lines if line.strip())


def validation_result(ctx: Context) -> tuple[Result, tuple[str, ...]]:
    """The applied ``cameras.yaml`` against the applied copies it needs, for ``update``'s check of
    a new release and ``restore``'s check of what it put in place."""
    paths = ctx.paths
    try:
        cameras = nofollow.read_bytes(paths.applied("cameras"), paths.data)
        heating = nofollow.read_bytes(paths.heating_applied, paths.data)
        garage, lamps, laundry = (
            nofollow.read_bytes(path, paths.data) if path.is_file() else None
            for path in (paths.applied("garage"), paths.applied("lamps"), paths.applied("laundry"))
        )
    except NotRegularFile as error:
        return refused(error)
    label = str(paths.applied("cameras"))
    return validate(ctx, cameras, heating, label, garage, lamps, laundry)


def store_applied(ctx: Context, content: bytes | None) -> bool:
    """Store ``content`` as the applied copy, atomically, or remove the copy for ``None`` (the
    cameras were taken out). Returns whether anything changed. Validate first: ``apply`` does."""
    target = ctx.paths.applied("cameras")
    if content is None:
        return nofollow.remove(target, ctx.paths.data)
    if nofollow.holds(target, ctx.paths.data, content):
        return False
    nofollow.replace(target, ctx.paths.data, content, 0o644, ".cameras-")
    return True
