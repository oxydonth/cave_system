"""The actions of concept section 22.5, registered once when the integration is set up.

``cave_dwd.reload`` reads the applied copy again (``./cave apply`` calls it on every run); an
invalid copy fails the call and what runs stays. ``cave_dwd.test`` sends such a warning's message
at once, with the windows as they are, and changes neither the store nor the entity; with
``kind: pollen`` it sends the pollen message. Both are for
administrators; a call with no user (``cave apply`` with the script token) is allowed, as Home
Assistant allows for its own admin services.
"""

from __future__ import annotations

from datetime import timedelta

import probatio as vol
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.util import dt as dt_util

from .const import DOMAIN, POLLEN_KIND, SERVICE_RELOAD, SERVICE_TEST
from .events import Message
from .reader import KINDS
from .runtime import CaveDwdConfigEntry, read_applied

TEST_SCHEMA = vol.Schema(
    {
        vol.Required("kind"): vol.In((*KINDS, POLLEN_KIND)),
        vol.Optional("level", default=2): vol.All(vol.Coerce(int), vol.Range(min=1, max=4)),
        vol.Optional("advance", default=False): cv.boolean,
    }
)


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register ``reload`` and ``test``."""

    def loaded() -> CaveDwdConfigEntry:
        entries: list[CaveDwdConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_loaded")
        return entries[0]

    async def reload(call: ServiceCall) -> None:
        entry = loaded()
        result = await hass.async_add_executor_job(read_applied, hass)
        if result.errors:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="reload_failed",
                translation_placeholders={"errors": " ".join(result.errors)},
            )
        runtime = entry.runtime_data
        if runtime is not None and result.config == runtime.config:
            runtime.async_request_step()
            return
        await hass.config_entries.async_reload(entry.entry_id)

    async def test(call: ServiceCall) -> None:
        runtime = loaded().runtime_data
        if runtime is None:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_loaded")
        if call.data["kind"] == POLLEN_KIND:
            if runtime.pollen is None:
                raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_pollen")
            # The level "high", whatever ``level`` and ``advance`` say.
            await runtime.pollen.async_tell(3.0, f"{DOMAIN}_test", "pollen_test_title")
            return
        start = dt_util.utcnow().replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        level = None if call.data["advance"] else call.data["level"]
        message = Message(call.data["kind"], level, start, start + timedelta(hours=5))
        await runtime.async_tell(message, f"{DOMAIN}_test", "test_title")

    async_register_admin_service(hass, DOMAIN, SERVICE_RELOAD, reload)
    async_register_admin_service(hass, DOMAIN, SERVICE_TEST, test, schema=TEST_SCHEMA)
