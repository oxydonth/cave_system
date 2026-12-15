"""The integration's two files in Home Assistant's ``.storage`` directory (concept section 13.4).

Home Assistant's own ``Store`` logs a write that fails and carries on, and moves a file it cannot
parse aside and reads it as missing. Neither is right here: a switch turned off has to stay off
across a power cut, and a standing problem must not disappear with a damaged file. So these files
are written and read directly, in the same document format as ``Store`` (``version``,
``minor_version``, ``key``, ``data``): a write either replaces the file in one step or raises,
and a read tells a missing file from a damaged one. A file of another ``version`` than this code
writes counts as damaged: what another release meant by it is not known (issue #166). Both are
blocking; run them in the executor.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

FORMAT_VERSION = 1


@dataclass(frozen=True, slots=True)
class Loaded:
    """What a read found: no file, a damaged file, or its data."""

    exists: bool
    damaged: bool = False
    data: Any = None


def read(path: Path) -> Loaded:
    """Read a document; never raises."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return Loaded(exists=False)
    except OSError, UnicodeDecodeError:
        return Loaded(exists=True, damaged=True)
    try:
        document = json.loads(text)
    except ValueError:
        return Loaded(exists=True, damaged=True)
    if not isinstance(document, dict) or "data" not in document:
        return Loaded(exists=True, damaged=True)
    version = document.get("version")
    if isinstance(version, bool) or version != FORMAT_VERSION:
        return Loaded(exists=True, damaged=True)
    return Loaded(exists=True, data=document["data"])


def write(path: Path, key: str, data: Any) -> None:
    """Replace the document in one step, the file and its directory synced to the disk.
    Raises ``OSError`` on failure."""
    text = json.dumps(
        {"version": FORMAT_VERSION, "minor_version": 1, "key": key, "data": data}, indent=2
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    # The rename itself is on the disk only once the directory is: a switch turned off stays off
    # across a power cut (concept section 13.4).
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def remove(path: Path) -> None:
    """Remove the document; a missing one is fine. Raises ``OSError`` on failure."""
    path.unlink(missing_ok=True)
