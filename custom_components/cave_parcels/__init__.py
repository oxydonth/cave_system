"""The expected parcels of the cave_system home (concept section 19).

``configuration.yaml`` holds only an empty ``cave_parcels:`` entry. The integration then creates
its config entry itself and reads the applied copy of the configuration,
``cave/.applied/parcels.yaml``, at start-up and on ``cave_parcels.reload``. A home without that
file has nothing of the parcels: no entity, no card. An invalid file means no entity either, and
a repair notice; it never keeps Home Assistant from starting. It only reads the mailbox (P1).
With ``details_for`` it also keeps what is in a parcel and tells it, through
``cave_parcels.details``, to the named people alone (P11), who also take a parcel off the list with
``cave_parcels.done`` (P12). Removing the entry, like removing the
file, drops the texts. Home Assistant's own IMAP actions are for administrators, with and without
the file (``mailbox_access.py``).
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
from .mailbox_access import async_limit_mailbox_actions
from .runtime import (
    ISSUE_FILE_INVALID,
    ISSUE_MAILBOX,
    ISSUE_PEOPLE,
    ISSUE_SETTINGS,
    CaveParcelsConfigEntry,
    ParcelsRuntime,
    applied_file_path,
    async_drop_contents,
    async_load_stored,
    read_applied_file,
)
from .services import async_setup_services
from .stored import release

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)

PLATFORMS = [Platform.SENSOR]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the services, keep the mailbox's actions for administrators, and create the
    config entry on first start."""
    async_setup_services(hass)
    async_limit_mailbox_actions(hass)
    if not hass.config_entries.async_entries(DOMAIN, include_ignore=True):
        hass.async_create_task(
            hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT}, data={}),
            f"{DOMAIN} create config entry",
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CaveParcelsConfigEntry) -> bool:
    """Load the applied file; without it, remove whatever an earlier one left."""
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
    if result.config is None:
        await async_drop_contents(hass)
        release(hass, DOMAIN)
        entry.runtime_data = None
        for issue in (ISSUE_MAILBOX, ISSUE_SETTINGS, ISSUE_PEOPLE):
            ir.async_delete_issue(hass, DOMAIN, issue)
        registry = er.async_get(hass)
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
            registry.async_remove(entity.entity_id)
        return True
    stored = await async_load_stored(hass)
    runtime = ParcelsRuntime(hass, result.config, stored)
    release(hass, DOMAIN)
    entry.runtime_data = runtime
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    runtime.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: CaveParcelsConfigEntry) -> bool:
    """Stop the controller and store what outlasts the stop."""
    runtime = entry.runtime_data
    if runtime is None:
        return True
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await runtime.async_stop()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: CaveParcelsConfigEntry) -> None:
    """A removed integration leaves no text of a parcel behind (P11)."""
    await async_drop_contents(hass)
