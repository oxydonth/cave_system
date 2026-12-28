"""The floor plan's configuration: validating ``plan.yaml`` and storing its applied copy.

Concept sections 4.2, 4.4, 4.5 and 6 (work package 68): the edited file is ``cave/plan.yaml``,
optional; the applied copy ``cave/.applied/plan.yaml`` is what the dashboard generator reads for
its plan view, and a home without a plan has neither. No integration reads it. The validator is
``python3 /cave/tools/plan.py <file> --heating <heating.yaml> [--lamps <lamps.yaml>]
[--laundry <laundry.yaml>] [--tv <tv.yaml>] [--cameras <cameras.yaml>] [--edited]``, beside the
generator, run in a one-off Home Assistant container with ``/config`` as the working directory,
because the rooms, lamps, machines and cameras it places must be those of the files it is applied
with. This module only runs it through the runner and never imports it.

``--edited`` marks the file as a person edits it: an old version of the format is then refused.
The check of an *applied* copy (``validation_result``) leaves it out, so that a home whose applied
copy is version 1 still updates and restores (work package 70).
"""

from __future__ import annotations

import re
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
    ctx: Context,
    plan: bytes,
    heating: bytes,
    label: str,
    lamps: bytes | None = None,
    laundry: bytes | None = None,
    tv: bytes | None = None,
    cameras: bytes | None = None,
    *,
    applied: bool = False,
) -> tuple[Result, tuple[str, ...]]:
    """Validate exactly these bytes of ``plan.yaml`` against these bytes of ``heating.yaml`` and,
    in a home with lamps, a laundry, a TV or cameras, of ``lamps.yaml``, ``laundry.yaml``,
    ``tv.yaml`` and ``cameras.yaml``; ``applied`` for the applied copy, which may be of an old
    version.

    They are staged in ``cave/`` under names of their own for this run and removed afterwards,
    so that the file a person saves meanwhile is not the one judged. Returns the validator's
    result and its messages, with the staged names replaced by ``label``, ``heating.yaml``,
    ``lamps.yaml``, ``laundry.yaml``, ``tv.yaml`` and ``cameras.yaml``.
    """
    try:
        staging = nofollow.Staging(ctx.paths.ha_config / "cave", ctx.paths.data)
    except NotRegularFile as error:
        return refused(error)
    others = {
        "lamps.yaml": ("--lamps", lamps),
        "laundry.yaml": ("--laundry", laundry),
        "tv.yaml": ("--tv", tv),
        "cameras.yaml": ("--cameras", cameras),
    }
    replaced: dict[str, str] = {}
    with staging:
        plan_name = staging.add(plan, STAGED_PREFIX, ".yaml", 0o644)
        heating_name = staging.add(heating, STAGED_PREFIX, ".yaml", 0o644)
        plan_file = f"{CONTAINER_CONFIG}/cave/{plan_name}"
        heating_file = f"{CONTAINER_CONFIG}/cave/{heating_name}"
        command = [PLAN_VALIDATOR, plan_file, "--heating", heating_file]
        for name, (flag, content) in others.items():
            if content is not None:
                staged = staging.add(content, STAGED_PREFIX, ".yaml", 0o644)
                replaced[f"{CONTAINER_CONFIG}/cave/{staged}"] = name
                command += [flag, f"{CONTAINER_CONFIG}/cave/{staged}"]
        if not applied:
            command.append("--edited")
        result = run_in_homeassistant(ctx, command, workdir=CONTAINER_CONFIG)
    lines = [
        line.rstrip().replace(plan_file, label).replace(heating_file, "heating.yaml")
        for line in result.output.splitlines()
    ]
    for staged, name in replaced.items():
        lines = [line.replace(staged, name) for line in lines]
    return result, tuple(line for line in lines if line.strip())


def validation_result(ctx: Context) -> tuple[Result, tuple[str, ...]]:
    """The applied ``plan.yaml`` against the applied ``heating.yaml``, ``lamps.yaml``,
    ``laundry.yaml``, ``tv.yaml`` and ``cameras.yaml`` where there are any, for ``update``'s check
    of a new release and ``restore``'s check of what it put in place."""
    paths = ctx.paths
    try:
        plan = nofollow.read_bytes(paths.applied("plan"), paths.data)
        heating = nofollow.read_bytes(paths.heating_applied, paths.data)
        others = [
            nofollow.read_bytes(path, paths.data) if path.is_file() else None
            for path in (
                paths.applied("lamps"),
                paths.applied("laundry"),
                paths.applied("tv"),
                paths.applied("cameras"),
            )
        ]
    except NotRegularFile as error:
        return refused(error)
    return validate(ctx, plan, heating, str(paths.applied("plan")), *others, applied=True)


def store_applied(ctx: Context, content: bytes | None) -> bool:
    """Store ``content`` as the applied copy, atomically, or remove the copy for ``None`` (the
    plan was taken out). Returns whether anything changed. Validate first: ``apply`` does."""
    target = ctx.paths.applied("plan")
    if content is None:
        return nofollow.remove(target, ctx.paths.data)
    if nofollow.holds(target, ctx.paths.data, content):
        return False
    nofollow.replace(target, ctx.paths.data, content, 0o644, ".plan-")
    return True


VERSION_ONE = re.compile(rb"^version:[ \t]*1[ \t]*(#.*)?\r?$", re.MULTILINE)


def note(ctx: Context) -> str | None:
    """What ``cave status`` adds to the plan's line: an applied copy of the old format, which
    ``cave update`` let through and the dashboard does not draw."""
    try:
        applied = nofollow.read_bytes(ctx.paths.applied("plan"), ctx.paths.data)
    except OSError:
        return None
    if VERSION_ONE.search(applied) is None:
        return None
    return (
        "the applied copy is version 1, which is not drawn: rewrite cave/plan.yaml as version 2 "
        "(docs/dashboard-and-notifications.md), then `./cave apply`"
    )
