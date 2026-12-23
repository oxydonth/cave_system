"""The service of concept section 17.4, registered once when the integration is set up.

``cave_laundry.reload`` reads the applied copy again (``./cave apply`` calls it on every run); an
invalid file fails the call and the running configuration stays. A copy that reads the same as
the running configuration changes nothing; any other reloads the entry, and each machine keeps
what was stored for it (L7). "Emptied" is the button's own service.
"""

from __future__ import annotations

import probatio as vol
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.service import async_register_admin_service

from .const import DOMAIN, SERVICE_MONTH, SERVICE_RELOAD
from .month_days import MONTH_PATTERN
from .runtime import CaveLaundryConfigEntry, applied_file_path, read_applied_file

ATTR_MONTH = "month"
MONTH_SCHEMA = vol.Schema({vol.Optional(ATTR_MONTH): vol.Match(MONTH_PATTERN)})


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register ``reload`` and ``month``.

    ``reload`` changes the applied configuration and requires an administrator: it is registered
    as an admin service, so a call made by a user who is not an administrator is refused, while a
    call with no user (``cave apply`` with the script token, or an internal call) is allowed, as
    Home Assistant allows for its own admin services.
    """

    async def reload(call: ServiceCall) -> None:
        entries: list[CaveLaundryConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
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
            return
        await hass.config_entries.async_reload(entry.entry_id)

    async_register_admin_service(hass, DOMAIN, SERVICE_RELOAD, reload)

    async def month(call: ServiceCall) -> ServiceResponse:
        entries: list[CaveLaundryConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries or entries[0].runtime_data is None:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_loaded")
        return entries[0].runtime_data.async_month(call.data.get(ATTR_MONTH))

    hass.services.async_register(
        DOMAIN,
        SERVICE_MONTH,
        month,
        schema=MONTH_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
