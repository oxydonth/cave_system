"""What the dashboard generator made of the applied ``lamps.yaml`` (concept section 18.4).

The generator writes rule B3's automations into ``cave/.automations`` (``Paths.automations``),
which only it writes and Home Assistant's configuration includes. ``automations_digest`` says what
is there, together with the applied copy they were made from, so that the update's record
(``_update_dashboard``) knows when Home Assistant has to load them again. The file itself is
validated and stored as every optional file (``optional_file.py``).
"""

from __future__ import annotations

import hashlib
import os
import stat
from typing import TYPE_CHECKING

from . import nofollow
from .nofollow import NotRegularFile

if TYPE_CHECKING:
    from .paths import Paths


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
