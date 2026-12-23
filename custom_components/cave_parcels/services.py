"""The service of concept section 19.4, registered once when the integration is set up.

``cave_parcels.reload`` reads the applied copy again (``./cave apply`` calls it on every run); an
invalid file fails the call and the running configuration stays. A copy that reads the same as
the running configuration only reads the mailbox again; any other reloads the entry, which keeps
the list.
"""

from __future__ import annotations

from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.service import async_register_admin_service

from .const import DOMAIN, SERVICE_RELOAD
from .runtime import CaveParcelsConfigEntry, applied_file_path, read_applied_file


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register ``reload``.

    ``reload`` changes the applied configuration and requires an administrator: it is registered
    as an admin service, so a call made by a user who is not an administrator is refused, while a
    call with no user (``cave apply`` with the script token, or an internal call) is allowed, as
    Home Assistant allows for its own admin services.
    """

    async def reload(call: ServiceCall) -> None:
        entries: list[CaveParcelsConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_loaded")
        entry = entries[0]
        result = await hass.async_add_executor_job(read_applied_file, applied_file_path(hass))
        if result.errors:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="reload_failed",
                translation_placeholders={"errors": " ".join(result.errors)},
            )
        running = entry.runtime_data.config if entry.runtime_data is not None else None
        if result.config == running:
            if entry.runtime_data is not None:
                entry.runtime_data.async_request_step()
            return
        await hass.config_entries.async_reload(entry.entry_id)

    async_register_admin_service(hass, DOMAIN, SERVICE_RELOAD, reload)
