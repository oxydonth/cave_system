"""The garage door of the cave_system home (concept section 13).

``configuration.yaml`` holds only an empty ``cave_garage:`` entry. The integration then creates
its config entry itself and reads the applied copy of the door's configuration,
``cave/.applied/garage.yaml`` in the configuration directory, at start-up and on
``cave_garage.reload``. A home without that file has nothing of the garage door: no entity, no
card, no notification. An invalid file means no door either, and a repair notice; it never keeps
Home Assistant from starting.
"""

from __future__ import annotations

import logging

from homeassistant.config_entries import SOURCE_IMPORT
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.typing import ConfigType

from . import storage
from .const import DEVICE_ID, DOMAIN, STATE_STORAGE_KEY, SWITCH_STORAGE_KEY
from .hiding import async_get_hider, async_unhide_all
from .runtime import (
    ISSUE_FILE_INVALID,
    CaveGarageConfigEntry,
    GarageRuntime,
    applied_file_path,
    load_stored,
    load_switch,
    read_applied_file,
    storage_path,
)
from .services import async_setup_services
from .stored import release, report

_LOGGER = logging.getLogger(__package__)

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)
# Why a file of the door's own storage could not be read (``storage.read``).
UNREADABLE = "damaged, or of another version"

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
    # The relay leaves Home Assistant's own dashboards while the door stands in for it, and
    # comes back without a door (``hiding.py``).
    hider = await async_get_hider(hass, DOMAIN)
    hider.sync(() if config is None else (config.relay,))
    entry.async_on_unload(hider.listen())
    # The records of hidden entities are read (``stored.py``); the door's files are read directly.
    release(hass, DOMAIN)
    switch_path = storage_path(hass, SWITCH_STORAGE_KEY)
    if config is None or config.arrival is None:
        # No arrival rule (any more): a rule configured later starts off, as after the install
        # (13.4), not with a value stored for another rule.
        try:
            await hass.async_add_executor_job(storage.remove, switch_path)
        except OSError as err:
            _LOGGER.error("The stored switch for arrival opening cannot be removed: %s", err)
    if config is None:
        entry.runtime_data = None
        _remove_entities(hass, entry, keep=set())
        return True

    # A file that cannot be read is reported (``stored.py``): the switch starts off, as after
    # the install; the door's state is a standing problem (G2), stricter than a first start.
    stored, damaged = await hass.async_add_executor_job(
        load_stored, storage_path(hass, STATE_STORAGE_KEY)
    )
    if damaged:
        part = f"{STATE_STORAGE_KEY}, which stands as the door's problem"
        if (job := report(hass, DOMAIN, part, UNREADABLE, key=STATE_STORAGE_KEY)) is not None:
            await job
    arrival_opening = False
    if config.arrival is not None:
        arrival_opening, damaged = await hass.async_add_executor_job(load_switch, switch_path)
        if damaged and (
            job := report(hass, DOMAIN, SWITCH_STORAGE_KEY, UNREADABLE, key=SWITCH_STORAGE_KEY)
        ):
            await job
    runtime = GarageRuntime(hass, config, stored, arrival_opening)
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


async def async_remove_entry(hass: HomeAssistant, entry: CaveGarageConfigEntry) -> None:
    """Show the relay in Home Assistant's own dashboards again."""
    await async_unhide_all(hass, DOMAIN)


def _remove_entities(hass: HomeAssistant, entry: CaveGarageConfigEntry, keep: set[str]) -> None:
    """Remove the registry entries this configuration no longer has, and the device with the
    last of them, so that a home without a garage door has nothing of it (13.5)."""
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.unique_id not in keep:
            registry.async_remove(entity.entity_id)
    if not keep:
        devices = dr.async_get(hass)
        device = devices.async_get_device_by_identifier((DOMAIN, DEVICE_ID), entry.entry_id)
        if device is not None:
            devices.async_remove_device(device.id)
