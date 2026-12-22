"""The services of concept section 14.5, registered once when the integration is set up.

``cave_cooling.reload`` reads the applied copies again (``./cave apply`` calls it on every run
in a home with cooling); an invalid file fails the call and the running configuration stays. A
copy that reads the same as the running configuration changes nothing. ``cave_cooling.resume``
is what each room's resume button does, called on rooms ``climate.cave_cooling_<room>``.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.service import async_extract_entity_ids, async_register_admin_service

from .const import DOMAIN, SERVICE_RELOAD, SERVICE_RESUME, climate_entity
from .runtime import read_applied_file

if TYPE_CHECKING:
    from .runtime import CaveCoolingConfigEntry


def _entry(hass: HomeAssistant) -> CaveCoolingConfigEntry:
    entries: list[CaveCoolingConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_loaded")
    return entries[0]


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register ``reload`` and ``resume``.

    ``reload`` changes the applied configuration and requires an administrator: it is registered
    as an admin service, so a call made by a user who is not an administrator is refused, while a
    call with no user (``cave apply`` with the script token, or an internal call) is allowed, as
    Home Assistant allows for its own admin services. ``resume`` is comfort control and stays open
    to any logged-in user.
    """

    async def reload(call: ServiceCall) -> None:
        entry = _entry(hass)
        result = await hass.async_add_executor_job(read_applied_file, Path(hass.config.config_dir))
        if result.errors:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="reload_failed",
                translation_placeholders={"errors": " ".join(result.errors)},
            )
        running = entry.runtime_data.config if entry.runtime_data is not None else None
        if result.config == running:
            # The same configuration runs already: a reload would only be a start.
            return
        await hass.config_entries.async_reload(entry.entry_id)

    async def resume(call: ServiceCall) -> None:
        runtime = _entry(hass).runtime_data
        rooms = {} if runtime is None else {climate_entity(room): room for room in runtime.rooms}
        targets = await async_extract_entity_ids(call)
        if not targets:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_target")
        for entity_id in sorted(targets):
            if entity_id not in rooms:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="not_a_cooled_room",
                    translation_placeholders={"entity_id": entity_id},
                )
        assert runtime is not None  # noqa: S101  (rooms is empty without it)
        for entity_id in sorted(targets):
            runtime.resume(rooms[entity_id])

    async_register_admin_service(hass, DOMAIN, SERVICE_RELOAD, reload)
    hass.services.async_register(DOMAIN, SERVICE_RESUME, resume)
