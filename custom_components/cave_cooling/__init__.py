"""Cooling of the cave_system home with a split air conditioner (concept section 14).

``configuration.yaml`` holds only an empty ``cave_cooling:`` entry. The integration then creates
its config entry itself and reads the applied copy of the cooling's configuration,
``cave/.applied/cooling.yaml`` in the configuration directory, with the applied ``heating.yaml``
for the heating's rooms and thermostats, at start-up and on ``cave_cooling.reload``. A home
without that file, or with no cooled room in it, has nothing of cooling: no entity, no card, no
notification. An invalid file means no cooling either, and a repair notice; it never keeps Home
Assistant from starting.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from pathlib import Path

from homeassistant.config_entries import SOURCE_IMPORT
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, ROOM_DEVICE_PREFIX
from .hiding import async_get_hider, async_unhide_all
from .runtime import (
    ISSUE_FILE_INVALID,
    CaveCoolingConfigEntry,
    CoolingRuntime,
    async_load_care,
    async_load_stored,
    read_applied_file,
)
from .schema import RoomConfig
from .services import async_setup_services
from .stored import release

_LOGGER = logging.getLogger(__package__)

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)

PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.CLIMATE, Platform.SENSOR]
ENTITY_KEYS = ("cooling", "reason", "problem", "resume")


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the services and create the config entry on first start."""
    async_setup_services(hass)
    if not hass.config_entries.async_entries(DOMAIN, include_ignore=True):
        hass.async_create_task(
            hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT}, data={}),
            f"{DOMAIN} create config entry",
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CaveCoolingConfigEntry) -> bool:
    """Load the applied file; without cooled rooms, remove whatever earlier ones left."""
    result = await hass.async_add_executor_job(read_applied_file, Path(hass.config.config_dir))
    if result.errors:
        ir.async_create_issue(
            hass,
            DOMAIN,
            ISSUE_FILE_INVALID,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key=ISSUE_FILE_INVALID,
            translation_placeholders={"errors": "\n".join(result.errors)},
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, ISSUE_FILE_INVALID)
    config = result.config
    _remove_stale(hass, entry, () if config is None else config.rooms)
    # The units' own climate entities leave Home Assistant's own dashboards while a room stands
    # in for them, and come back with no cooling (``hiding.py``).
    hider = await async_get_hider(hass, DOMAIN)
    hider.sync(() if config is None else (room.unit for room in config.rooms))
    entry.async_on_unload(hider.listen())
    if config is None:
        release(hass, DOMAIN)
        entry.runtime_data = None
        return True
    stored = await async_load_stored(hass)
    counts = await async_load_care(hass) if any(room.care for room in config.rooms) else None
    runtime = CoolingRuntime(hass, config, stored, counts)
    # Every stored part is read: a part found unreadable later is copied from the file as it is.
    release(hass, DOMAIN)
    entry.runtime_data = runtime
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    runtime.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: CaveCoolingConfigEntry) -> bool:
    """Stop the controller and store its state."""
    runtime = entry.runtime_data
    if runtime is None:
        return True
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await runtime.async_stop()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: CaveCoolingConfigEntry) -> None:
    """Show the units' own climate entities in Home Assistant's own dashboards again."""
    await async_unhide_all(hass, DOMAIN)


def _remove_stale(
    hass: HomeAssistant, entry: CaveCoolingConfigEntry, configured: Iterable[RoomConfig]
) -> None:
    """Remove the registry entries and devices of rooms the configuration no longer has, so
    that a home without cooling has nothing of it (14.5), and the care entities of entries a
    room no longer has."""
    rooms = {room.id for room in configured}
    keep = {f"{room}_{key}" for room in rooms for key in ENTITY_KEYS}
    cares = {
        (domain, f"{room.id}_care_{item.id}{suffix}")
        for room in configured
        for item in room.care
        for domain, suffix in ((Platform.BINARY_SENSOR, ""), (Platform.BUTTON, "_done"))
    }
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.unique_id not in keep and (entity.domain, entity.unique_id) not in cares:
            registry.async_remove(entity.entity_id)
    devices = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(devices, entry.entry_id):
        identifiers = {value for domain, value in device.identifiers if domain == DOMAIN}
        if not identifiers & {f"{ROOM_DEVICE_PREFIX}{room}" for room in rooms}:
            devices.async_remove_device(device.id)
