"""Stored state that the code cannot read (concept section 11, issue #166).

What an integration keeps across a restart in Home Assistant's ``.storage`` is written by its own
code, so a part it cannot read takes an unusual event: a way back to an older release that meets
a newer file, a damaged file, a date stored while the clock was far off. Whatever the file holds,
the integration starts. A stored part that cannot be read, the whole file or one part of it, is

* logged, with what went wrong;
* reported once, by the repair notice ``stored_state_unreadable`` of the integration, which
  names every such part since Home Assistant started and the kind of error, never a stored
  value. Home Assistant does not keep the notice across a restart: it is raised again only by a
  start that again cannot read a part. It is no refusal of the applied copy and does not make
  the stack "not healthy" (concept section 4.5): the integration runs;
* replaced by the first-start value of that part only. The next write stores that value in its
  place; the backups of the nights before still hold what the file held.

The same file is in ``cave_heating``, ``cave_costs``, ``cave_cooling`` and ``cave_garage``; a test
holds the copies identical. Each copy reports under its own domain.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, Final

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.util.hass_dict import HassKey

_LOGGER = logging.getLogger(__name__)

ISSUE_STORED_STATE: Final = "stored_state_unreadable"


def _key(domain: str) -> HassKey[dict[str, str]]:
    return HassKey(f"{domain}_unreadable")


def unreadable(hass: HomeAssistant, domain: str) -> dict[str, str]:
    """The parts of ``domain`` reported since Home Assistant started, each with the kind of
    error (for the diagnostics)."""
    parts = hass.data.get(_key(domain))
    return {} if parts is None else dict(parts)


@callback
def report(hass: HomeAssistant, domain: str, part: str, error: BaseException | str) -> None:
    """``part`` cannot be read and starts from its first-start value: log it, and report it
    once in the repair notice."""
    reason = error if isinstance(error, str) else type(error).__name__
    _LOGGER.warning(
        "%s cannot read %s of its stored state (%s) and starts it from its first-start value",
        domain,
        part,
        reason,
        exc_info=error if isinstance(error, BaseException) else None,
    )
    parts = hass.data.setdefault(_key(domain), {})
    if part in parts:
        return
    parts[part] = reason
    ir.async_create_issue(
        hass,
        domain,
        ISSUE_STORED_STATE,
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=ISSUE_STORED_STATE,
        translation_placeholders={
            "parts": "\n".join(f"- {name} ({why})" for name, why in parts.items())
        },
    )


async def async_load(hass: HomeAssistant, domain: str, store: Store[Any]) -> Any:
    """What ``store`` holds, or ``None``, as at the first start, when it cannot be read."""
    try:
        return await store.async_load()
    except Exception as err:  # Whatever the file holds, the integration must start.
        report(hass, domain, store.key, err)
        return None


def read_part[T](
    hass: HomeAssistant, domain: str, part: str, read: Callable[[], T], first: Callable[[], T]
) -> T:
    """``read()``, the part as stored; ``first()``, its first-start value, when that fails."""
    try:
        return read()
    except Exception as err:  # Whatever the part holds, the integration must start.
        report(hass, domain, part, err)
        return first()
