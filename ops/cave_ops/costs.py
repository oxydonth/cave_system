"""The cost configuration: validating ``costs.yaml`` and storing its applied copy.

Concept sections 4.2, 4.5 and 15.9: the edited file is ``cave/costs.yaml``, optional; the
applied copy ``cave/.applied/costs.yaml`` is the only file ``cave_costs`` reads, and a home
without costs has neither. The validator is
``python -m custom_components.cave_costs.validate <file> --heating <heating.yaml>`` with
``--cooling <cooling.yaml>``, or ``--no-cooling`` for a home without ``cave/cooling.yaml``, run in
a one-off Home Assistant container with ``/config`` as the working directory, because a radiator
must belong to a room of the heating's file it is applied with, and a costed cooled room to a
room of the cooling's file (issue #90). This module only runs it through the runner and never
imports it.

The applied and the staged copies are 0600: with allocators received by radio, the file holds
their keys (work package 30). Home Assistant's container reads them as root.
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

VALIDATOR_MODULE = "custom_components.cave_costs.validate"
STAGED_PREFIX = ".validating-"


def validate(
    ctx: Context, costs: bytes, heating: bytes, label: str, cooling: bytes | None
) -> tuple[Result, tuple[str, ...]]:
    """Validate exactly these bytes of ``costs.yaml`` against these bytes of ``heating.yaml``
    and of ``cooling.yaml``, or against no cooling for ``None``.

    Each is staged in ``cave/`` under a name of its own for this run and removed afterwards, so
    that the file a person saves meanwhile is not the one judged. Returns the validator's result
    and its messages, with the staged names replaced by ``label``, ``heating.yaml`` and
    ``cooling.yaml``.
    """
    try:
        staging = nofollow.Staging(ctx.paths.ha_config / "cave", ctx.paths.data)
    except NotRegularFile as error:
        return refused(error)
    with staging:
        costs_file, heating_file = (
            f"{CONTAINER_CONFIG}/cave/{staging.add(content, STAGED_PREFIX, '.yaml', 0o600)}"
            for content in (costs, heating)
        )
        arguments = ["-m", VALIDATOR_MODULE, costs_file, "--heating", heating_file]
        renamed = {costs_file: label, heating_file: "heating.yaml"}
        if cooling is None:
            arguments.append("--no-cooling")
        else:
            staged = staging.add(cooling, STAGED_PREFIX, ".yaml", 0o600)
            cooling_file = f"{CONTAINER_CONFIG}/cave/{staged}"
            arguments += ["--cooling", cooling_file]
            renamed[cooling_file] = "cooling.yaml"
        result = run_in_homeassistant(ctx, arguments, workdir=CONTAINER_CONFIG)
    lines: list[str] = []
    for line in result.output.splitlines():
        for staged_name, shown in renamed.items():
            line = line.replace(staged_name, shown)
        if line.strip():
            lines.append(line.rstrip())
    return result, tuple(lines)


def validation_result(ctx: Context) -> tuple[Result, tuple[str, ...]]:
    """The applied ``costs.yaml`` against the applied ``heating.yaml`` and the applied
    ``cooling.yaml`` (or no cooling without one), for ``update``'s check of a new release."""
    paths = ctx.paths
    try:
        costs = nofollow.read_bytes(paths.costs_applied, paths.data)
        heating = nofollow.read_bytes(paths.heating_applied, paths.data)
        cooling = (
            nofollow.read_bytes(paths.cooling_applied, paths.data)
            if paths.cooling_applied.is_file()
            else None
        )
    except NotRegularFile as error:
        return refused(error)
    return validate(ctx, costs, heating, str(paths.costs_applied), cooling)


def store_applied(ctx: Context, content: bytes | None) -> bool:
    """Store ``content`` as the applied copy, atomically, or remove the copy for ``None`` (the
    costs were removed). Returns whether anything changed. Validate first: ``apply`` does."""
    target = ctx.paths.costs_applied
    if content is None:
        if not target.exists():
            return False
        target.unlink()
        return True
    if nofollow.holds(target, ctx.paths.data, content):
        return False
    nofollow.replace(target, ctx.paths.data, content, 0o600, ".costs-")
    return True
