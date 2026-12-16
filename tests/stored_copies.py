"""The copies an integration keeps of a stored file it cannot read (``stored.py`` of each
integration, issue #166), for the integrations' own tests.

Home Assistant's test harness keeps what a ``Store`` reads in ``hass_storage``, not on the disk;
the copy is made from the file on the disk. So a test that looks at the copy writes the same
document to both.

A part found unreadable while the set-up runs is copied in an executor job the set-up does not
wait for (only a whole file that cannot be read is). The set-up of a config entry runs in a task
Home Assistant does not track, so the job counts as a background task, and
``async_block_till_done()`` returns without it: the copy, and the notice's and the log's name
for it, may come later. A test that looks at a part's copy waits for it with
``copies_written`` first.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

COPY_NAMED = re.compile(r", (kept as [^)\s]+|no copy kept \(see the log\))\)")


def without_copies(parts: str | None) -> str | None:
    """The repair notice's list of parts without what it says of the copies: their names hold a
    time, and a test that keeps its file only in ``hass_storage`` has none."""
    return None if parts is None else COPY_NAMED.sub(")", parts)


def storage(config_dir: str) -> Path:
    path = Path(config_dir, ".storage")
    path.mkdir(parents=True, exist_ok=True)
    return path


def store_file(
    config_dir: str, hass_storage: dict[str, Any], document: dict[str, Any], mode: int = 0o600
) -> bytes:
    """``document`` as the store ``document["key"]`` reads it and as the file on the disk holds
    it, with ``mode``; returns the file's bytes."""
    key = document["key"]
    hass_storage[key] = json.loads(json.dumps(document))
    path = storage(config_dir) / key
    data = json.dumps(document, indent=2).encode()
    path.write_bytes(data)
    path.chmod(mode)
    return data


def copies(config_dir: str, key: str) -> list[Path]:
    """The copies kept of store ``key``'s file, oldest first."""
    return sorted(storage(config_dir).glob(f"{key}.unreadable-*"))


async def copies_written(hass: HomeAssistant) -> None:
    """Every copy begun is written, or has failed, and the notice and the log say so: the
    background tasks, the copies' executor jobs among them, are done and their callbacks run."""
    await hass.async_block_till_done(wait_background_tasks=True)
