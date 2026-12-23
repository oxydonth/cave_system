"""The DWD's two sensors, found through the entity registry, and whether the set-up is right
(concept section 22.2, rule U10). Nothing here is logged or shown with the region: the entry's
title, its data and, until the guide's names are used, the entity IDs hold it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import (
    ADVANCE_KEY,
    ADVANCE_NAME,
    CURRENT_KEY,
    CURRENT_NAME,
    DWD_DOMAIN,
)

# The repair issues; all but the last stop the reading.
NO_ENTRY: Final = "dwd_entry"
WRONG_REGION: Final = "dwd_region"
SENSOR_DISABLED: Final = "dwd_sensor_disabled"
SENSOR_NAMES: Final = "dwd_sensor_names"
DEVICE_NAME: Final = "dwd_device_name"
ISSUES: Final = (NO_ENTRY, WRONG_REGION, SENSOR_DISABLED, SENSOR_NAMES, DEVICE_NAME)


@dataclass(frozen=True, slots=True)
class Sources:
    """What was found. With a ``problem`` nothing is read."""

    problem: str | None = None
    current: str | None = None
    advance: str | None = None
    renamed: bool = False
    # The device still has the name Home Assistant gave it, which is the place's.
    unnamed: bool = False


@callback
def find(hass: HomeAssistant) -> Sources:
    """The one DWD entry's two sensors, or what is wrong with the set-up."""
    entries = hass.config_entries.async_entries(DWD_DOMAIN, include_ignore=False)
    if len(entries) != 1:
        return Sources(problem=NO_ENTRY)
    entry = entries[0]
    region = entry.data.get("region_identifier")
    # A warn cell ID: a number. A name is not unique, and a device tracker would send the
    # phone's position to the service.
    if "region_device_tracker" in entry.data or not str(region or "").isdecimal():
        return Sources(problem=WRONG_REGION)
    found: dict[str, er.RegistryEntry] = {}
    for item in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        for key in (CURRENT_KEY, ADVANCE_KEY):
            if item.domain == "sensor" and item.unique_id.endswith(f"-{key}"):
                found[key] = item
    if entry.disabled_by is not None or any(item.disabled for item in found.values()):
        return Sources(problem=SENSOR_DISABLED)
    current = found[CURRENT_KEY].entity_id if CURRENT_KEY in found else None
    advance = found[ADVANCE_KEY].entity_id if ADVANCE_KEY in found else None
    renamed = current not in (None, CURRENT_NAME) or advance not in (None, ADVANCE_NAME)
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    unnamed = any(not device.name_by_user for device in devices)
    return Sources(current=current, advance=advance, renamed=renamed, unnamed=unnamed)
