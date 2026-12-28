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
    ctx: Context,
    lamps: bytes,
    heating: bytes,
    label: str,
    garage: bytes | None = None,
    laundry: bytes | None = None,
) -> tuple[Result, tuple[str, ...]]:
    """Validate exactly these bytes of ``lamps.yaml`` against these bytes of ``heating.yaml`` and,
    in a home with a garage door, of ``garage.yaml``, whose relay and contact are no lamp, and
    in one with a laundry, of ``laundry.yaml``, whose machines' switches are none either.

    They are staged in ``cave/`` under names of their own for this run and removed afterwards,
    so that the file a person saves meanwhile is not the one judged. Returns the validator's
    result and its messages, with the staged names replaced by ``label``, ``heating.yaml``,
    ``garage.yaml`` and ``laundry.yaml``.
    """
    try:
        staging = nofollow.Staging(ctx.paths.ha_config / "cave", ctx.paths.data)
    except NotRegularFile as error:
        return refused(error)
    replaced: dict[str, str] = {}
    with staging:
        lamps_name = staging.add(lamps, STAGED_PREFIX, ".yaml", 0o644)
        heating_name = staging.add(heating, STAGED_PREFIX, ".yaml", 0o644)
        lamps_file = f"{CONTAINER_CONFIG}/cave/{lamps_name}"
        heating_file = f"{CONTAINER_CONFIG}/cave/{heating_name}"
        command = [LAMPS_VALIDATOR, lamps_file, "--heating", heating_file]
        for flag, name, content in (
            ("--garage", "garage.yaml", garage),
            ("--laundry", "laundry.yaml", laundry),
        ):
            if content is not None:
                staged = staging.add(content, STAGED_PREFIX, ".yaml", 0o644)
                replaced[f"{CONTAINER_CONFIG}/cave/{staged}"] = name
                command += [flag, f"{CONTAINER_CONFIG}/cave/{staged}"]
        if laundry is None:
            command.append("--no-laundry")
        result = run_in_homeassistant(ctx, command, workdir=CONTAINER_CONFIG)
    lines = [
        line.rstrip().replace(lamps_file, label).replace(heating_file, "heating.yaml")
        for line in result.output.splitlines()
    ]
    for staged, name in replaced.items():
        lines = [line.replace(staged, name) for line in lines]
    return result, tuple(line for line in lines if line.strip())


def validation_result(ctx: Context) -> tuple[Result, tuple[str, ...]]:
    """The applied ``lamps.yaml`` against the applied ``heating.yaml``, and the applied
    ``garage.yaml`` and ``laundry.yaml`` where there are any, for ``update``'s check of a new
    release and ``restore``'s check of what it put in place."""
    paths = ctx.paths
    try:
        lamps = nofollow.read_bytes(paths.applied("lamps"), paths.data)
        heating = nofollow.read_bytes(paths.heating_applied, paths.data)
        garage, laundry = (
            nofollow.read_bytes(path, paths.data) if path.is_file() else None
            for path in (paths.applied("garage"), paths.applied("laundry"))
        )
    except NotRegularFile as error:
        return refused(error)
    return validate(ctx, lamps, heating, str(paths.applied("lamps")), garage, laundry)


def store_applied(ctx: Context, content: bytes | None) -> bool:
    """Store ``content`` as the applied copy, atomically, or remove the copy for ``None`` (the
    lamps were taken out). Returns whether anything changed. Validate first: ``apply`` does."""
    target = ctx.paths.applied("lamps")
    if content is None:
        return nofollow.remove(target, ctx.paths.data)
    if nofollow.holds(target, ctx.paths.data, content):
        return False
    nofollow.replace(target, ctx.paths.data, content, 0o644, ".lamps-")
    return True


def generated_files(paths: Paths) -> dict[str, bytes]:
    """The files Home Assistant loads from the directory of generated automations: every
    ``*.yaml`` in it that is not hidden, by name, as its ``!include_dir_merge_list`` reads them.
    Empty when the directory is missing. Read without following a link (``nofollow``).

    The include also reads every ``*.yaml`` in a subdirectory that is not hidden, at any depth,
    and the generator writes none: such a subdirectory, a link, or a ``*.yaml`` that is not a
    regular file, is ``NotRegularFile``, so that nothing there is taken for what the generator
    made (``_update_dashboard.automations_now``)."""
    try:
        directory = nofollow.open_directory(paths.automations, paths.data)
    except FileNotFoundError:
        return {}
    try:
        names = sorted(os.listdir(directory))
        found: dict[str, bytes] = {}
        for name in names:
            if name.startswith("."):
                continue  # Home Assistant's include skips what is hidden, files and directories
            mode = os.stat(name, dir_fd=directory, follow_symlinks=False).st_mode
            if stat.S_ISDIR(mode) or stat.S_ISLNK(mode):
                raise NotRegularFile(
                    f"{paths.automations / name} is a directory or a link; Home Assistant's "
                    "include reads the *.yaml in it, and the generator writes none"
                )
            if not name.endswith(".yaml"):
                continue
            if not stat.S_ISREG(mode):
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
        applied: bytes | None = nofollow.read_bytes(paths.applied("lamps"), paths.data)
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
