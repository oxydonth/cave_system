"""The laundry of the cave_system home: a washing machine and a dryer that tell when they are
done (concept section 17).

``configuration.yaml`` holds only an empty ``cave_laundry:`` entry. The integration then creates
its config entry itself and reads the applied copy of the laundry's configuration,
``cave/.applied/laundry.yaml`` in the configuration directory, at start-up and on
``cave_laundry.reload``. A home without that file has nothing of the laundry: no entity, no card,
no notification. An invalid file means no machine either, and a repair notice; it never keeps
Home Assistant from starting. Nothing here switches a plug (L1).
"""

from __future__ import annotations

from collections.abc import Iterable

from homeassistant.config_entries import SOURCE_IMPORT
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .entity import device_identifier
from .hiding import async_get_hider, async_unhide_all
from .runtime import (
    ISSUE_FILE_INVALID,
    CaveLaundryConfigEntry,
    LaundryRuntime,
    applied_file_path,
    async_load_care,
    async_load_runs,
    async_load_stored,
    read_applied_file,
)
from .schema import MachineConfig
from .services import async_setup_services
from .stored import release

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)

PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SENSOR]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the service and create the config entry on first start."""
    async_setup_services(hass)
    if not hass.config_entries.async_entries(DOMAIN, include_ignore=True):
        hass.async_create_task(
            hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT}, data={}),
            f"{DOMAIN} create config entry",
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CaveLaundryConfigEntry) -> bool:
    """Load the applied file; without machines, remove whatever earlier ones left."""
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
    # The plugs' switches leave Home Assistant's own dashboards while a machine is configured
    # on them, and come back without (``hiding.py``, L1).
    hider = await async_get_hider(hass, DOMAIN)
    hider.sync(() if config is None else config.switches)
    entry.async_on_unload(hider.listen())
    if config is None:
        release(hass, DOMAIN)
        entry.runtime_data = None
        _remove_entities(hass, entry, ())
        return True
    stored = await async_load_stored(hass)
    runs = await async_load_runs(hass)
    cared = any(machine.care for machine in config.machines)
    counts = await async_load_care(hass) if cared else None
    runtime = LaundryRuntime(hass, config, stored, runs, counts)
    release(hass, DOMAIN)
    entry.runtime_data = runtime
    _remove_entities(hass, entry, config.machines)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    runtime.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: CaveLaundryConfigEntry) -> bool:
    """Stop the controller and store what outlasts the stop."""
    runtime = entry.runtime_data
    if runtime is None:
        return True
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await runtime.async_stop()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: CaveLaundryConfigEntry) -> None:
    """Show the plugs' switches in Home Assistant's own dashboards again."""
    await async_unhide_all(hass, DOMAIN)


def _remove_entities(
    hass: HomeAssistant, entry: CaveLaundryConfigEntry, configured: Iterable[MachineConfig]
) -> None:
    """Remove the registry entries and devices of machines this configuration no longer has, so
    that a home without the file has nothing of the laundry (17.4), and the care entities of
    entries a machine no longer has."""
    machines = {machine.id for machine in configured}
    cares = {
        (domain, f"{machine.id}:care_{item.id}{suffix}")
        for machine in configured
        for item in machine.care
        for domain, suffix in ((Platform.BINARY_SENSOR, ""), (Platform.BUTTON, "_done"))
    }
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        machine, _, key = entity.unique_id.partition(":")
        stale = key.startswith("care_") and (entity.domain, entity.unique_id) not in cares
        if machine not in machines or stale:
            registry.async_remove(entity.entity_id)
    devices = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(devices, entry.entry_id):
        if not any(device_identifier(machine) in device.identifiers for machine in machines):
            devices.async_remove_device(device.id)
