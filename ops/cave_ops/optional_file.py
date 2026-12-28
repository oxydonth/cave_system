"""An optional file of the home: validating it and storing its applied copy (concept sections 4.2
and 4.5).

These three functions do it for every row of ``integrations.ROWS``; what differs from file to file
is said by the row. A file that needs more has a module of its own (``bins.py``, ``dwd.py``,
``plan.py``: ``Integration.module``), which calls these for the rest.

The validators run in a one-off Home Assistant container with ``/config`` as the working
directory. This module only runs them through the runner and never imports them.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

from . import nofollow
from .container import run_in_homeassistant
from .heating import refused
from .nofollow import NotRegularFile
from .paths import CONTAINER_CONFIG

if TYPE_CHECKING:
    from .context import Context
    from .integrations import Integration, Others, Verdict

STAGED_PREFIX = ".validating-"


def validate(
    ctx: Context,
    row: Integration,
    content: bytes,
    label: str,
    heating: bytes,
    others: Others,
    options: Sequence[str] = (),
) -> Verdict:
    """Validate exactly these bytes of the row's file against these bytes of ``heating.yaml`` and
    of the files in ``row.needs`` that the home has; ``options`` are added to the command.

    Each is staged in ``cave/`` under a name of its own for this run and removed afterwards, so
    that the file a person saves meanwhile is not the one judged. Returns the validator's result
    and its messages, with the staged names replaced by ``label`` and the files' own names.
    """
    try:
        staging = nofollow.Staging(ctx.paths.ha_config / "cave", ctx.paths.data)
    except NotRegularFile as error:
        return refused(error)
    shown: dict[str, str] = {}

    def staged(given: bytes, name: str) -> str:
        """Stage ``given``; its path in the container, which the messages show as ``name``."""
        file = staging.add(given, STAGED_PREFIX, ".yaml", row.mode)
        in_container = f"{CONTAINER_CONFIG}/cave/{file}"
        shown[in_container] = name
        return in_container

    with staging:
        command = [*row.validator_command, staged(content, label)]
        if row.against_heating:
            command += ["--heating", staged(heating, "heating.yaml")]
        for key in row.needs:
            other = others[key]
            if other is not None:
                command += [f"--{key}", staged(other, f"{key}.yaml")]
            elif key in row.told_without:
                command.append(f"--no-{key}")
        command += options
        result = run_in_homeassistant(ctx, command, workdir=CONTAINER_CONFIG)
    lines = [line.rstrip() for line in result.output.splitlines()]
    for in_container, name in shown.items():
        lines = [line.replace(in_container, name) for line in lines]
    return result, tuple(line for line in lines if line.strip())


def validation_result(
    ctx: Context, row: Integration, judge: Callable[..., Verdict] = validate
) -> Verdict:
    """The applied copy against the applied copies it needs, for ``update``'s check of a new
    release and ``restore``'s check of what it put in place. ``judge``: another ``validate``."""
    paths = ctx.paths
    try:
        content = nofollow.read_bytes(row.applied(paths), paths.data)
        heating = b""
        if row.against_heating:
            heating = nofollow.read_bytes(paths.heating_applied, paths.data)
        others: dict[str, bytes | None] = {}
        for key in row.needs:
            file = paths.applied(key)
            others[key] = nofollow.read_bytes(file, paths.data) if file.is_file() else None
    except NotRegularFile as error:
        return refused(error)
    return judge(ctx, row, content, str(row.applied(paths)), heating, others)


def store_applied(ctx: Context, row: Integration, content: bytes | None) -> bool:
    """Store ``content`` as the applied copy, atomically, or remove the copy for ``None`` (the
    file was taken out). Returns whether anything changed. Validate first: ``apply`` does."""
    target = row.applied(ctx.paths)
    if content is None:
        return nofollow.remove(target, ctx.paths.data)
    if nofollow.holds(target, ctx.paths.data, content):
        return False
    nofollow.replace(target, ctx.paths.data, content, row.mode, f".{row.key}-")
    return True
