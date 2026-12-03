"""The garage door of the cave_system home (concept section 13).

``configuration.yaml`` holds only an empty ``cave_garage:`` entry. The integration then creates
its config entry itself and reads the applied copy of the door's configuration,
``cave/.applied/garage.yaml`` in the configuration directory, at start-up and on
``cave_garage.reload``. A home without that file has nothing of the garage door: no entity, no
card, no notification. An invalid file means no door either, and a repair notice; it never keeps
Home Assistant from starting.
"""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import SOURCE_IMPORT
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

from .const import DEVICE_ID, DOMAIN, STATE_STORAGE_KEY, STORAGE_VERSION, SWITCH_STORAGE_KEY
from .logic import Stored
from .runtime import (
    ISSUE_FILE_INVALID,
    CaveGarageConfigEntry,
    GarageRuntime,
    applied_file_path,
    async_load_switch,
    read_applied_file,
)
from .services import async_setup_services

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)

PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.COVER, Platform.SWITCH]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the services and create the config entry on first start."""
    async_setup_services(hass)
    if not hass.config_entries.async_entries(DOMAIN, include_ignore=True):
        hass.async_create_task(
            hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT}, data={}),
            f"{DOMAIN} create config entry",
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CaveGarageConfigEntry) -> bool:
    """Load the applied file; without a door, remove whatever an earlier one left."""
    path = applied_file_path(hass)
    result = await hass.async_add_executor_job(read_applied_file, path)
    if result.errors:
        ir.async_create_issue(
            hass,
            DOMAIN,
            ISSUE_FILE_INVALID,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key=ISSUE_FILE_INVALID,
            translation_placeholders={"path": str(path), "errors": "\n".join(result.errors)},
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, ISSUE_FILE_INVALID)
    config = result.config
    if config is None:
        entry.runtime_data = None
        _remove_entities(hass, entry, keep=set())
        return True

    state_store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STATE_STORAGE_KEY)
    switch_store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, SWITCH_STORAGE_KEY)
    try:
        stored = Stored.from_dict(await state_store.async_load())
    except Exception:  # unreadable: a person looks at the door before it moves again
        stored = Stored(problem=("The garage door's stored state could not be read.",))
    arrival_opening = await async_load_switch(switch_store)
    runtime = GarageRuntime(hass, config, state_store, switch_store, stored, arrival_opening)
    entry.runtime_data = runtime
    keep = {DEVICE_ID, "problem", "clear_problem"}
    if config.arrival is not None:
        keep.add("arrival_opening")
    _remove_entities(hass, entry, keep=keep)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    runtime.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: CaveGarageConfigEntry) -> bool:
    """Stop the controller; what has to be kept is stored at every change already."""
    runtime = entry.runtime_data
    if runtime is None:
        return True
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await runtime.async_stop()
    return unloaded


def _remove_entities(hass: HomeAssistant, entry: CaveGarageConfigEntry, keep: set[str]) -> None:
    """Remove the registry entries this configuration no longer has, and the device with the
    last of them, so that a home without a garage door has nothing of it (13.5)."""
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.unique_id not in keep:
            registry.async_remove(entity.entity_id)
    if not keep:
        devices = dr.async_get(hass)
        device = devices.async_get_device(identifiers={(DOMAIN, DEVICE_ID)})
        if device is not None:
            devices.async_remove_device(device.id)
