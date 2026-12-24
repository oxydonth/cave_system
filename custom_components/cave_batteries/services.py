"""``cave_batteries.reload``, registered once when the integration is set up: read the applied
copy again (``./cave apply`` calls it on every run); an invalid copy fails the call and what runs
stays. The same configuration changes nothing."""

from __future__ import annotations

from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.service import async_register_admin_service

from .const import DOMAIN, SERVICE_RELOAD
from .runtime import CaveBatteriesConfigEntry, read_applied


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register ``reload``, for administrators; a call with no user (``cave apply`` with the
    script token) is allowed, as Home Assistant allows for its own admin services."""

    async def reload(call: ServiceCall) -> None:
        entries: list[CaveBatteriesConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_loaded")
        entry = entries[0]
        result = await hass.async_add_executor_job(read_applied, hass)
        if result.errors:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="reload_failed",
                translation_placeholders={"errors": " ".join(result.errors)},
            )
        runtime = entry.runtime_data
        if runtime is not None and result.config == runtime.config:
            return
        await hass.config_entries.async_reload(entry.entry_id)

    async_register_admin_service(hass, DOMAIN, SERVICE_RELOAD, reload)
