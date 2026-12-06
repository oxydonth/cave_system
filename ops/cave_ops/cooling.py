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

import os
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from .container import run_in_homeassistant
from .paths import CONTAINER_CONFIG
from .runner import Result

if TYPE_CHECKING:
    from .context import Context

VALIDATOR_MODULE = "custom_components.cave_cooling.validate"
STAGED_PREFIX = ".validating-"


def _stage(directory: Path, content: bytes) -> Path:
    fd, name = tempfile.mkstemp(dir=directory, prefix=STAGED_PREFIX, suffix=".yaml")
    with os.fdopen(fd, "wb") as handle:
        handle.write(content)
    os.chmod(name, 0o644)
    return Path(name)


def validate(
    ctx: Context, cooling: bytes, heating: bytes, label: str
) -> tuple[Result, tuple[str, ...]]:
    """Validate exactly these bytes of ``cooling.yaml`` against these bytes of ``heating.yaml``.

    Both are staged in ``cave/`` under names of their own for this run and removed afterwards,
    so that the file a person saves meanwhile is not the one judged. Returns the validator's
    result and its messages, with the staged name replaced by ``label``.
    """
    cave_dir = ctx.paths.ha_config / "cave"
    cave_dir.mkdir(parents=True, exist_ok=True)
    staged_cooling = _stage(cave_dir, cooling)
    staged_heating: Path | None = None
    try:
        staged_heating = _stage(cave_dir, heating)
        cooling_file = f"{CONTAINER_CONFIG}/cave/{staged_cooling.name}"
        heating_file = f"{CONTAINER_CONFIG}/cave/{staged_heating.name}"
        result = run_in_homeassistant(
            ctx,
            ["-m", VALIDATOR_MODULE, cooling_file, "--heating", heating_file],
            workdir=CONTAINER_CONFIG,
        )
    finally:
        staged_cooling.unlink(missing_ok=True)
        if staged_heating is not None:
            staged_heating.unlink(missing_ok=True)
    lines = (
        line.rstrip().replace(cooling_file, label).replace(heating_file, "heating.yaml")
        for line in result.output.splitlines()
    )
    return result, tuple(line for line in lines if line.strip())


def validation_result(ctx: Context) -> tuple[Result, tuple[str, ...]]:
    """The applied ``cooling.yaml`` against the applied ``heating.yaml``, for ``update``'s check
    of a new release."""
    paths = ctx.paths
    return validate(
        ctx,
        paths.cooling_applied.read_bytes(),
        paths.heating_applied.read_bytes(),
        str(paths.cooling_applied),
    )


def store_applied(ctx: Context, content: bytes | None) -> bool:
    """Store ``content`` as the applied copy, atomically, or remove the copy for ``None`` (cooling
    was removed). Returns whether anything changed. Validate first: ``apply`` does."""
    target = ctx.paths.cooling_applied
    if content is None:
        if not target.exists():
            return False
        target.unlink()
        return True
    if target.is_file() and target.read_bytes() == content:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=".cooling-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, target)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
    return True
