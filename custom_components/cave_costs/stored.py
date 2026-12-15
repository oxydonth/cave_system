"""Stored state that the code cannot read (concept section 11, issue #166).

What an integration keeps across a restart in Home Assistant's ``.storage`` is written by its own
code, so a part it cannot read takes an unusual event: a way back to an older release that meets
a newer file, a damaged file, a date stored while the clock was far off. Whatever the file holds,
the integration starts. A stored part that cannot be read, the whole file or one part of it, is

* kept: the file that holds it is copied, its bytes unchanged, beside it as
  ``<name>.unreadable-<UTC time>`` in the same ``.storage`` directory, once per store and start of
  Home Assistant, before the integration writes the file for the first time after it. The copy
  has the mode of the file (or 0600), a link is never followed, and only the newest
  ``COPIES_KEPT`` copies of a store are kept. A part found while the integration sets up is
  copied from the bytes read at its start (``async_load``), so the copy is the file as it was
  read even when a write overtakes it;
* logged, with what went wrong and the copy's name;
* reported once, by the repair notice ``stored_state_unreadable`` of the integration, which
  names every such part since Home Assistant started, the kind of error and the copy, never a
  stored value. Home Assistant does not keep the notice across a restart: it is raised again only
  by a start that again cannot read a part. It is no refusal of the applied copy and does not make
  the stack "not healthy" (concept section 4.5): the integration runs;
* replaced by the first-start value of that part only. The next write stores that value in its
  place; the copy, and the backups, still hold what the file held.

The same file is in ``cave_heating``, ``cave_costs``, ``cave_cooling`` and ``cave_garage``; a test
holds the copies identical. Each copy reports under its own domain.
"""

from __future__ import annotations

import logging
import os
import stat
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

_LOGGER = logging.getLogger(__name__)

ISSUE_STORED_STATE: Final = "stored_state_unreadable"
# How many copies of one store's unreadable file are kept; older ones are removed.
COPIES_KEPT: Final = 3
COPY_INFIX: Final = ".unreadable-"
_DEFAULT_MODE: Final = 0o600
NO_COPY: Final = ", no copy kept (see the log)"


@dataclass
class _Found:
    """What one integration found unreadable since Home Assistant started."""

    parts: dict[str, str] = field(default_factory=dict)  # part to the kind of error and copy
    copies: dict[str, str] = field(default_factory=dict)  # store key to its copy's name
    failed: set[str] = field(default_factory=set)  # the copies that could not be written
    # Store key to its file's bytes and mode as read at the start, until the set-up ends.
    read: dict[str, tuple[bytes, int]] = field(default_factory=dict)


def _found(hass: HomeAssistant, domain: str) -> _Found:
    key: HassKey[_Found] = HassKey(f"{domain}_unreadable")
    return hass.data.setdefault(key, _Found())


def unreadable(hass: HomeAssistant, domain: str) -> dict[str, str]:
    """The parts of ``domain`` reported since Home Assistant started, each with the kind of
    error and the copy kept (for the diagnostics)."""
    return dict(_found(hass, domain).parts)


def _path(hass: HomeAssistant, key: str) -> Path:
    return Path(hass.config.path(".storage", key))


def _read(path: Path) -> tuple[bytes, int] | None:
    """A regular file's bytes and mode, never through a link; ``None`` without one (blocking)."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return None
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode):
            return None
        return handle.read(), stat.S_IMODE(info.st_mode) or _DEFAULT_MODE


def _keep(path: Path, name: str, content: tuple[bytes, int] | None) -> None:
    """Write ``content`` (else the file as it is now) as ``name`` beside ``path``, and remove
    all but the newest ``COPIES_KEPT`` copies of it (blocking). Raises ``OSError``."""
    if content is None and (content := _read(path)) is None:
        raise FileNotFoundError(f"{path} is no regular file")
    data, mode = content
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    fd = os.open(path.parent / name, flags, mode)
    with os.fdopen(fd, "wb") as handle:
        os.fchmod(handle.fileno(), mode)
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    prefix = f"{path.name}{COPY_INFIX}"
    copies = sorted(entry for entry in os.listdir(path.parent) if entry.startswith(prefix))
    for old in copies[:-COPIES_KEPT]:
        (path.parent / old).unlink(missing_ok=True)


@callback
def _copy(hass: HomeAssistant, domain: str, key: str) -> tuple[str, Any]:
    """The name of the copy of store ``key``'s file, and the job that writes it, or ``None``
    when this start has written it already."""
    found = _found(hass, domain)
    if (name := found.copies.get(key)) is not None:
        return name, None
    stamp = dt_util.utcnow().strftime("%Y%m%dT%H%M%S.%fZ")
    name = found.copies[key] = f"{key}{COPY_INFIX}{stamp}"
    path = _path(hass, key)
    content = found.read.pop(key, None)

    def keep() -> bool:
        try:
            _keep(path, name, content)
        except OSError:
            _LOGGER.exception("%s could not keep a copy of %s as %s", domain, path, name)
            return False
        return True

    @callback
    def kept(job: Any) -> None:
        if job.cancelled() or job.exception() is not None or not job.result():
            # The notice must not name a copy that does not exist.
            found.failed.add(name)
            for part, why in found.parts.items():
                found.parts[part] = why.replace(f", kept as {name}", NO_COPY)
            _publish(hass, domain)

    job = hass.async_add_executor_job(keep)
    job.add_done_callback(kept)
    return name, job


@callback
def _publish(hass: HomeAssistant, domain: str) -> None:
    """Raise the repair notice, or bring it up to date, with every part reported."""
    parts = _found(hass, domain).parts
    ir.async_create_issue(
        hass,
        domain,
        ISSUE_STORED_STATE,
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=ISSUE_STORED_STATE,
        translation_placeholders={
            "parts": "\n".join(f"- {item} ({why})" for item, why in parts.items())
        },
    )


@callback
def report(
    hass: HomeAssistant, domain: str, part: str, error: BaseException | str, *, key: str
) -> Any:
    """``part`` of store ``key`` cannot be read and starts from its first-start value: keep a
    copy of the file, log it, and report it once in the repair notice. Returns the copy's job,
    or ``None`` when it was written before."""
    reason = error if isinstance(error, str) else type(error).__name__
    name, job = _copy(hass, domain, key)
    _LOGGER.warning(
        "%s cannot read %s of its stored state (%s) and starts it from its first-start value; "
        "a copy of the file goes to %s",
        domain,
        part,
        reason,
        name,
        exc_info=error if isinstance(error, BaseException) else None,
    )
    parts = _found(hass, domain).parts
    if part not in parts:
        parts[part] = reason + (
            NO_COPY if name in _found(hass, domain).failed else f", kept as {name}"
        )
        _publish(hass, domain)
    return job


async def async_load(hass: HomeAssistant, domain: str, store: Store[Any]) -> Any:
    """What ``store`` holds, or ``None``, as at the first start, when it cannot be read. The
    file's bytes are kept until ``release``, for a copy if a part of it cannot be read."""
    path = _path(hass, store.key)
    content = await hass.async_add_executor_job(_read, path)
    if content is not None:
        _found(hass, domain).read[store.key] = content
    try:
        return await store.async_load()
    except Exception as err:  # Whatever the file holds, the integration must start.
        if (job := report(hass, domain, store.key, err, key=store.key)) is not None:
            await job
        return None


def read_part[T](
    hass: HomeAssistant,
    domain: str,
    key: str,
    part: str,
    read: Callable[[], T],
    first: Callable[[], T],
) -> T:
    """``read()``, the part of store ``key`` as stored; ``first()``, its first-start value,
    when that fails."""
    try:
        return read()
    except Exception as err:  # Whatever the part holds, the integration must start.
        report(hass, domain, f"{key}: {part}", err, key=key)
        return first()


@callback
def release(hass: HomeAssistant, domain: str) -> None:
    """The set-up has read every part: forget the bytes read at the start. A part found later
    is copied from the file as it is then."""
    _found(hass, domain).read.clear()
