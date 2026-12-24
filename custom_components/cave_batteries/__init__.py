"""When a battery will be low, and what to buy (concept section 6).

``configuration.yaml`` holds only an empty ``cave_batteries:`` entry. The integration then creates
its config entry itself and reads, at start-up and on ``cave_batteries.reload``, the applied copy
of ``cave/batteries.yaml``. A home without it has nothing of this: no entity, no card, no message.
An invalid one means no entity either, and a repair notice; it never keeps Home Assistant from
starting. It only reads battery sensors; "Low battery" stays the notification package's.
"""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_IMPORT
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .runtime import (
    ISSUE_FILE_INVALID,
    BatteriesRuntime,
    CaveBatteriesConfigEntry,
    applied_file_path,
    async_load_stored,
    read_applied,
)
from .services import async_setup_services
from .stored import release

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)

PLATFORMS = [Platform.SENSOR]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the service and create the config entry on first start."""
    async_setup_services(hass)
    if not hass.config_entries.async_entries(DOMAIN, include_ignore=True):
        hass.async_create_task(
            hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT}, data={}),
            f"{DOMAIN} create config entry",
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CaveBatteriesConfigEntry) -> bool:
    """Load the applied file; without it, remove whatever an earlier one left. What was read
    stays in the store, so that a file put back finds its history."""
    result = await hass.async_add_executor_job(read_applied, hass)
    if result.errors:
        ir.async_create_issue(
            hass,
            DOMAIN,
            ISSUE_FILE_INVALID,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key=ISSUE_FILE_INVALID,
            translation_placeholders={
                "path": str(applied_file_path(hass)),
                "errors": "\n".join(result.errors),
            },
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, ISSUE_FILE_INVALID)
    if result.config is None:
        release(hass, DOMAIN)
        entry.runtime_data = None
        registry = er.async_get(hass)
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
            registry.async_remove(entity.entity_id)
        return True
    stored = await async_load_stored(hass)
    runtime = BatteriesRuntime(hass, result.config, stored)
    release(hass, DOMAIN)
    entry.runtime_data = runtime
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    runtime.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: CaveBatteriesConfigEntry) -> bool:
    """Stop the controller."""
    runtime = entry.runtime_data
    if runtime is None:
        return True
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await runtime.async_stop()
    return unloaded
