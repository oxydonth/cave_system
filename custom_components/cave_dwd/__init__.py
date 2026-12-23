"""The official weather warnings of the cave_system home (concept section 22).

``configuration.yaml`` holds only an empty ``cave_dwd:`` entry. The integration then creates its
config entry itself and reads, at start-up and on ``cave_dwd.reload``, the applied copy of the
configuration, ``cave/.applied/dwd.yaml``. A home without it has nothing of the warnings: no
entity, no card. An invalid one means no entity either, and a repair notice; it never keeps Home
Assistant from starting. It only tells: nothing that switches reads it.
"""

from __future__ import annotations

import logging

from homeassistant.config_entries import SOURCE_IMPORT
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.typing import ConfigType

from . import sources
from .const import DOMAIN, POLLEN_UNIQUE_ID
from .pollen_runtime import async_load_pollen
from .runtime import (
    ISSUE_FILE_INVALID,
    CaveDwdConfigEntry,
    DwdRuntime,
    applied_file_path,
    async_load_stored,
    read_applied,
)
from .services import async_setup_services
from .stored import release

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)

PLATFORMS = [Platform.SENSOR]

_LOGGER = logging.getLogger(__name__)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the services and create the config entry on first start."""
    async_setup_services(hass)
    if not hass.config_entries.async_entries(DOMAIN, include_ignore=True):
        hass.async_create_task(
            hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT}, data={}),
            f"{DOMAIN} create config entry",
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CaveDwdConfigEntry) -> bool:
    """Load the applied file; without it, remove whatever an earlier one left."""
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
        for issue in (*sources.ISSUES, "pollen_entity_id_taken"):
            ir.async_delete_issue(hass, DOMAIN, issue)
        registry = er.async_get(hass)
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
            registry.async_remove(entity.entity_id)
        return True
    stored = await async_load_stored(hass)
    runtime = DwdRuntime(hass, result.config, stored)
    # Pollen runs beside the warnings: what fails of it costs pollen only.
    if result.config.pollen is not None:
        try:
            runtime.pollen = await async_load_pollen(
                hass, entry, result.config.pollen, runtime.async_send, runtime.async_clear
            )
        except Exception as err:  # the type only: an error's words could name the region
            _LOGGER.error("The pollen forecast was not set up (%s)", type(err).__name__)
    release(hass, DOMAIN)
    entry.runtime_data = runtime
    registry = er.async_get(hass)
    if result.config.pollen is None:
        entity_id = registry.async_get_entity_id(Platform.SENSOR, DOMAIN, POLLEN_UNIQUE_ID)
        if entity_id is not None:
            registry.async_remove(entity_id)
        ir.async_delete_issue(hass, DOMAIN, "pollen_entity_id_taken")
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    runtime.async_start()
    if runtime.pollen is not None:
        try:
            runtime.pollen.async_start()
        except Exception as err:  # as above
            _LOGGER.error("The pollen forecast was not started (%s)", type(err).__name__)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: CaveDwdConfigEntry) -> bool:
    """Stop the controller."""
    runtime = entry.runtime_data
    if runtime is None:
        return True
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        if runtime.pollen is not None:
            await runtime.pollen.async_stop()
        await runtime.async_stop()
    return unloaded
