"""Diagnostics download: the controller's state per room and thermostat.

The file names entities only, and no credentials pass through the integration. Presence is
redacted: the trackers' readings, since when nobody has been home and whether the window
reminder's leaving message was sent for the present time away say who is at home. So are the
holiday's moments (concept section 5.11): whether one is set, its dates and those read from the
calendar say when the home is empty.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

if TYPE_CHECKING:
    from .runtime import CaveHeatingConfigEntry

TO_REDACT = {"presence", "nobody_home_since", "occupied", "away_noted"}
HOLIDAY_REDACT = {"armed", "start", "end", "spans", "done", "told"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: CaveHeatingConfigEntry
) -> dict[str, Any]:
    """Return the controller's state, without who is at home."""
    data: dict[str, Any] = async_redact_data(entry.runtime_data.diagnostics(), TO_REDACT)
    if isinstance(data.get("holiday"), dict):
        data["holiday"] = async_redact_data(data["holiday"], HOLIDAY_REDACT)
    return data
