"""The services of concept section 19.4, registered once when the integration is set up.

``cave_parcels.details`` answers what is in each parcel, only to a user who is logged in as a
person of ``details_for`` (P11). Home Assistant sets the user of a call; no field of the call
can change it. Everybody else, a call without a user and a home without the key get
``{"allowed": false}``: an answer, not an error, which Home Assistant would log at every visit
of the page.

``cave_parcels.done`` takes one parcel off the list, for the same people (P12). Everybody else
is refused with an error that says nothing about parcels.

``cave_parcels.reload`` reads the applied copy again (``./cave apply`` calls it on every run); an
invalid file fails the call and the running configuration stays. A copy that reads the same as
the running configuration only reads the mailbox again; any other reloads the entry, which keeps
the list.
"""

from __future__ import annotations

from typing import cast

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

from .const import DOMAIN, SERVICE_DETAILS, SERVICE_DONE, SERVICE_RELOAD
from .ledger import ID_LENGTH
from .runtime import CaveParcelsConfigEntry, applied_file_path, read_applied_file


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register ``reload``, ``details`` and ``done``.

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

    async def details(call: ServiceCall) -> ServiceResponse:
        entries: list[CaveParcelsConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
        runtime = entries[0].runtime_data if entries else None
        if runtime is None or not runtime.user_is_named(call.context.user_id):
            return {"allowed": False}
        return cast("ServiceResponse", {"allowed": True, "parcels": runtime.details()})

    hass.services.async_register(
        DOMAIN,
        SERVICE_DETAILS,
        details,
        schema=vol.Schema({}),
        supports_response=SupportsResponse.ONLY,
    )

    async def done(call: ServiceCall) -> None:
        entries: list[CaveParcelsConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
        runtime = entries[0].runtime_data if entries else None
        # Who calls is looked at first: nobody else learns whether an id names anything. (A
        # malformed one never gets here: the schema refuses it for everybody.)
        if runtime is None or not runtime.user_is_named(call.context.user_id):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_allowed")
        if not await runtime.async_done(call.data["parcel"]):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="unknown_id")

    hass.services.async_register(
        DOMAIN,
        SERVICE_DONE,
        done,
        schema=vol.Schema(
            {vol.Required("parcel"): vol.All(str, vol.Match(rf"\A[0-9a-f]{{{ID_LENGTH}}}\Z"))}
        ),
    )
