"""The lamps' configuration: validating ``lamps.yaml``, storing its applied copy, and what the
generator made of it.

Concept sections 4.2, 4.5 and 18.4: the edited file is ``cave/lamps.yaml``, optional; the applied
copy ``cave/.applied/lamps.yaml`` is what the dashboard generator reads, and a home without lamps
has neither. ``cave_heating`` never reads it. The validator is ``python3 /cave/tools/lamps.py
<file> --heating <heating.yaml>``, beside the generator, run in a one-off Home Assistant container
with ``/config`` as the working directory, because a lamp's room must be a room of the heating's
file it is applied with. This module only runs it through the runner and never imports it.

The generator writes rule B3's automations into ``cave/.automations`` (``Paths.automations``),
which only it writes and Home Assistant's configuration includes. ``automations_digest`` says what
is there, together with the applied copy they were made from, so that the update's record
(``_update_dashboard``) knows when Home Assistant has to load them again.
"""

from __future__ import annotations

import hashlib
import os
import stat
from typing import TYPE_CHECKING

from . import nofollow
from .container import run_in_homeassistant
from .heating import refused
from .nofollow import NotRegularFile
from .paths import CONTAINER_CONFIG, LAMPS_VALIDATOR
from .runner import Result

if TYPE_CHECKING:
    from .context import Context
    from .paths import Paths

STAGED_PREFIX = ".validating-"


def validate(
    ctx: Context, lamps: bytes, heating: bytes, label: str
) -> tuple[Result, tuple[str, ...]]:
    """Validate exactly these bytes of ``lamps.yaml`` against these bytes of ``heating.yaml``.

    Both are staged in ``cave/`` under names of their own for this run and removed afterwards,
    so that the file a person saves meanwhile is not the one judged. Returns the validator's
    result and its messages, with the staged names replaced by ``label`` and ``heating.yaml``.
    """
    try:
        staging = nofollow.Staging(ctx.paths.ha_config / "cave", ctx.paths.data)
    except NotRegularFile as error:
        return refused(error)
    with staging:
        lamps_name = staging.add(lamps, STAGED_PREFIX, ".yaml", 0o644)
        heating_name = staging.add(heating, STAGED_PREFIX, ".yaml", 0o644)
        lamps_file = f"{CONTAINER_CONFIG}/cave/{lamps_name}"
        heating_file = f"{CONTAINER_CONFIG}/cave/{heating_name}"
        result = run_in_homeassistant(
            ctx, [LAMPS_VALIDATOR, lamps_file, "--heating", heating_file], workdir=CONTAINER_CONFIG
        )
    lines = (
        line.rstrip().replace(lamps_file, label).replace(heating_file, "heating.yaml")
        for line in result.output.splitlines()
    )
    return result, tuple(line for line in lines if line.strip())


def validation_result(ctx: Context) -> tuple[Result, tuple[str, ...]]:
    """The applied ``lamps.yaml`` against the applied ``heating.yaml``, for ``update``'s check of
    a new release and ``restore``'s check of what it put in place."""
    paths = ctx.paths
    try:
        lamps = nofollow.read_bytes(paths.lamps_applied, paths.data)
        heating = nofollow.read_bytes(paths.heating_applied, paths.data)
    except NotRegularFile as error:
        return refused(error)
    return validate(ctx, lamps, heating, str(paths.lamps_applied))


def store_applied(ctx: Context, content: bytes | None) -> bool:
    """Store ``content`` as the applied copy, atomically, or remove the copy for ``None`` (the
    lamps were taken out). Returns whether anything changed. Validate first: ``apply`` does."""
    target = ctx.paths.lamps_applied
    if content is None:
        return nofollow.remove(target, ctx.paths.data)
    if nofollow.holds(target, ctx.paths.data, content):
        return False
    nofollow.replace(target, ctx.paths.data, content, 0o644, ".lamps-")
    return True


def generated_files(paths: Paths) -> dict[str, bytes]:
    """The files Home Assistant loads from the directory of generated automations: every
    ``*.yaml`` in it that is not hidden, by name, as its ``!include_dir_merge_list`` reads them.
    Empty when the directory is missing. Read without following a link (``nofollow``): a link,
    or an entry that is not a regular file, is ``NotRegularFile``."""
    try:
        directory = nofollow.open_directory(paths.automations, paths.data)
    except FileNotFoundError:
        return {}
    try:
        names = sorted(os.listdir(directory))
        found: dict[str, bytes] = {}
        for name in names:
            if name.startswith(".") or not name.endswith(".yaml"):
                continue
            info = os.stat(name, dir_fd=directory, follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode):
                raise NotRegularFile(
                    f"{paths.automations / name} is not a regular file; the generator writes "
                    "only regular files there"
                )
            found[name] = nofollow.read_bytes(paths.automations / name, paths.data)
        return found
    finally:
        os.close(directory)


def automations_digest(paths: Paths) -> str | None:
    """The SHA-256 of the applied ``lamps.yaml`` and of the generated automations together, or
    ``None`` when there is neither: a home without lamps, as every home was before work package
    64. Raises ``OSError`` when one of them cannot be read."""
    files = generated_files(paths)
    try:
        applied: bytes | None = nofollow.read_bytes(paths.lamps_applied, paths.data)
    except FileNotFoundError:
        applied = None
    if applied is None and not files:
        return None
    digest = hashlib.sha256()
    digest.update(b"applied\0" + (applied if applied is not None else b"-") + b"\0")
    for name, content in sorted(files.items()):
        digest.update(f"{name}\0{len(content)}\0".encode())
        digest.update(content)
    return digest.hexdigest()
