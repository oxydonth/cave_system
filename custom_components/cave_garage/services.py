"""The services of concept section 13.5, registered once when the integration is set up.

``cave_garage.reload`` reads the applied copy again (``./cave apply`` calls it on every run);
an invalid file fails the call and the running configuration stays. A copy that reads the same
as the running configuration changes nothing; any other is a start: the door takes no impulse
for one travel time afterwards (G6). ``cave_garage.clear_problem`` is what the button
does. Opening and closing are the cover's own services.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.service import async_register_admin_service

from .const import DOMAIN, SERVICE_CLEAR_PROBLEM, SERVICE_RELOAD
from .runtime import applied_file_path, read_applied_file

if TYPE_CHECKING:
    from .runtime import CaveGarageConfigEntry, GarageRuntime


def _entry(hass: HomeAssistant) -> CaveGarageConfigEntry:
    entries: list[CaveGarageConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_loaded")
    return entries[0]


def _runtime(hass: HomeAssistant) -> GarageRuntime:
    runtime = _entry(hass).runtime_data
    if runtime is None:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_door")
    return runtime


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register ``reload`` and ``clear_problem``.

    Both require an administrator: they are registered as admin services, so a call made by a
    user who is not an administrator is refused. A call with no user (an automation or an internal
    call) is allowed, as Home Assistant allows for its own admin services. The button does not
    come through here: every login may press it (concept section 10).
    """

    async def reload(call: ServiceCall) -> None:
        entry = _entry(hass)
        result = await hass.async_add_executor_job(read_applied_file, applied_file_path(hass))
        if result.errors:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="reload_failed",
                translation_placeholders={"errors": " ".join(result.errors)},
            )
        running = entry.runtime_data.config if entry.runtime_data is not None else None
        if result.config == running:
            # The same configuration runs already: a reload would only be a start, after which
            # the door waits one travel time (G6). `./cave apply` calls this on every run.
            return
        await hass.config_entries.async_reload(entry.entry_id)

    async def clear_problem(call: ServiceCall) -> None:
        _runtime(hass).clear_problem()

    async_register_admin_service(hass, DOMAIN, SERVICE_RELOAD, reload)
    async_register_admin_service(hass, DOMAIN, SERVICE_CLEAR_PROBLEM, clear_problem)
