"""Stored state that the code cannot read (concept section 11, issue #166).

What an integration keeps across a restart in Home Assistant's ``.storage`` is written by its own
code, so a part it cannot read takes an unusual event: a way back to an older release that meets
a newer file, a damaged file, a date stored while the clock was far off. Whatever the file holds,
the integration starts. A stored part that cannot be read, the whole file or one part of it, is

* kept: the file that holds it is copied, its bytes unchanged, beside it as
  ``<name>.unreadable-<UTC time>`` in the same ``.storage`` directory, once per store and start of
  Home Assistant, before the integration writes the file for the first time after it. The copy
  has the permission bits of the file (or 0600), a link is never followed, and something other
  than a regular file is not read, nor a directory removed. The new copy always stays; of the
  earlier copies of the store, only the newest ``COPIES_KEPT`` - 1 by their names do, so that a
  clock that was ahead when they were made cannot remove the new one. A part found while the
  integration sets up is copied from the bytes read at its start (``async_load``), so the copy is
  the file as it was read even when a write overtakes it; one found later, from the file as it is
  then;
* logged, with what went wrong, and the copy once it is written (or why it could not be);
* reported once, by the repair notice ``stored_state_unreadable`` of the integration, which
  names every such part since Home Assistant started, the kind of error and the copy once it is
  written, never a stored value. Home Assistant does not keep the notice across a restart: it is
  raised again only by a start that again cannot read a part. It is no refusal of the applied copy
  and does not make the stack "not healthy" (concept section 4.5): the integration runs;
* replaced by the first-start value of that part only. The next write stores that value in its
  place; the copy, and the backups, still hold what the file held.

The same file is in ``cave_heating``, ``cave_costs``, ``cave_cooling``, ``cave_garage``,
``cave_laundry``, ``cave_parcels``, ``cave_bins``, ``cave_dwd`` and ``cave_batteries``; a test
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
# Opened without following a link, without waiting for a pipe's writer, and never as a terminal.
_OPEN: Final = os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY


@dataclass
class _Found:
    """What one integration found unreadable since Home Assistant started."""

    parts: dict[str, tuple[str, str]] = field(default_factory=dict)  # to error kind, store
    copies: dict[str, str] = field(default_factory=dict)  # store key to its copy's name
    written: set[str] = field(default_factory=set)  # the store keys whose copy is written
    failed: set[str] = field(default_factory=set)  # the store keys whose copy failed
    # Store key to its file's bytes and mode as read at the start, until the set-up ends.
    read: dict[str, tuple[bytes, int]] = field(default_factory=dict)


def _found(hass: HomeAssistant, domain: str) -> _Found:
    key: HassKey[_Found] = HassKey(f"{domain}_unreadable")
    return hass.data.setdefault(key, _Found())


def unreadable(hass: HomeAssistant, domain: str) -> dict[str, str]:
    """The parts of ``domain`` reported since Home Assistant started, each with the kind of
    error and the copy kept (for the diagnostics)."""
    found = _found(hass, domain)
    return {part: _said(found, why, key) for part, (why, key) in found.parts.items()}


def _said(found: _Found, why: str, key: str) -> str:
    """The kind of error, and what became of the copy of store ``key``'s file."""
    if key in found.written:
        return f"{why}, kept as {found.copies[key]}"
    return why + NO_COPY if key in found.failed else why


def _path(hass: HomeAssistant, key: str) -> Path:
    return Path(hass.config.path(".storage", key))


def _read(path: Path) -> tuple[bytes, int] | None:
    """A regular file's bytes and mode, never through a link; ``None`` without one (blocking)."""
    try:
        fd = os.open(path, os.O_RDONLY | _OPEN)
    except OSError:
        return None
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode):
            return None
        return handle.read(), (info.st_mode & 0o777) or _DEFAULT_MODE


def _keep(path: Path, name: str, content: tuple[bytes, int] | None) -> None:
    """Write ``content`` (else the file as it is now) as ``name`` beside ``path``, and remove the
    earlier copies but the newest ``COPIES_KEPT`` - 1 (blocking). Raises ``OSError`` when the
    copy cannot be written; one that cannot be removed is left."""
    if content is None and (content := _read(path)) is None:
        raise FileNotFoundError(f"{path} is no regular file")
    data, mode = content
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _OPEN
    fd = os.open(path.parent / name, flags, mode)
    with os.fdopen(fd, "wb") as handle:
        os.fchmod(handle.fileno(), mode)
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    prefix = f"{path.name}{COPY_INFIX}"
    with os.scandir(path.parent) as entries:
        earlier = sorted(
            entry.name
            for entry in entries
            if entry.name.startswith(prefix)
            and entry.name != name
            and not entry.is_dir(follow_symlinks=False)
        )
    for old in earlier[: max(len(earlier) - (COPIES_KEPT - 1), 0)]:
        try:
            (path.parent / old).unlink()
        except OSError:
            _LOGGER.warning("The earlier copy %s could not be removed", path.parent / old)


@callback
def _copy(hass: HomeAssistant, domain: str, key: str) -> Any:
    """The job that writes the copy of store ``key``'s file, or ``None`` when this start has
    begun it already."""
    found = _found(hass, domain)
    if key in found.copies:
        return None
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
        # The notice and the log name a copy only once it is written.
        if job.cancelled() or job.exception() is not None or not job.result():
            found.failed.add(key)
        else:
            found.written.add(key)
            _LOGGER.warning("%s kept %s as it was, as %s", domain, path, name)
        if found.parts:
            _publish(hass, domain)

    job = hass.async_add_executor_job(keep)
    job.add_done_callback(kept)
    return job


@callback
def _publish(hass: HomeAssistant, domain: str) -> None:
    """Raise the repair notice, or bring it up to date, with every part reported."""
    found = _found(hass, domain)
    ir.async_create_issue(
        hass,
        domain,
        ISSUE_STORED_STATE,
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=ISSUE_STORED_STATE,
        translation_placeholders={
            "parts": "\n".join(
                f"- {part} ({_said(found, why, key)})" for part, (why, key) in found.parts.items()
            )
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
    _LOGGER.warning(
        "%s cannot read %s of its stored state (%s) and starts it from its first-start value",
        domain,
        part,
        reason,
        exc_info=error if isinstance(error, BaseException) else None,
    )
    job = _copy(hass, domain, key)
    parts = _found(hass, domain).parts
    if part not in parts:
        parts[part] = (reason, key)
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
