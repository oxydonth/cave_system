"""The update in Home Assistant (concept section 4.6): the two directories, the release file, the
last request, the request, and whether the Install button is set up.

Home Assistant and the server exchange files in two directories below ``CAVE_DATA/.cave/update``,
mounted into the Home Assistant container:

``status/`` (``/cave/update/status``, read-only in the container)
    ``release.json``, what is installed and what an Install would install, written by every run
    of ``cave update`` that holds the lock and by the release check; ``last-request.json``, what
    became of the last request, written by the request service alone.
``request/`` (``/cave/update/request``, writable by the container)
    ``request.json``, which ``cave_update`` writes and ``cave update --request`` takes.

Both belong to the owner of ``CAVE_DATA`` (the service user); ``.cave/update`` and ``status/``
mode 0755, ``request/`` 0700. Like the lock and ``.cave/ops`` they are records of the commands, in
no snapshot and no backup (``_server.NOT_STATE``).
"""

from __future__ import annotations

import os
from pathlib import Path

from ..paths import Paths

UPDATE_DIR = Path(".cave") / "update"
STATUS = "status"
REQUEST = "request"
RELEASE_FILE = "release.json"
LAST_REQUEST_FILE = "last-request.json"
REQUEST_FILE = "request.json"

DIRECTORIES = (
    (UPDATE_DIR, 0o755),
    (UPDATE_DIR / STATUS, 0o755),
    (UPDATE_DIR / REQUEST, 0o700),
)
"""The directories below ``CAVE_DATA``, parents first, with their modes."""


def directories(paths: Paths) -> list[tuple[Path, int]]:
    """The two directories and their parent, as paths on the server, with their modes."""
    return [(paths.data / relative, mode) for relative, mode in DIRECTORIES]


def create_directories(paths: Paths) -> list[Path]:
    """Create those of the directories that do not exist, as the calling user, with their modes;
    return the ones created. One that exists is left as it is, whatever it is."""
    made: list[Path] = []
    for path, mode in directories(paths):
        if os.path.lexists(path):
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.mkdir(mode=mode)
        os.chmod(path, mode)  # mkdir's mode is subject to the umask
        made.append(path)
    return made
