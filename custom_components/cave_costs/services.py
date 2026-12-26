"""The services of concept section 15.9: record, correct and confirm a reading, record the
monthly information, reload the applied configuration, and ask the calculator (concept section
15.7), which answers and changes nothing (rule K1).

A value that rule K3 refuses fails the call with the reason, so the dashboard's form and a
script both see why; a held value succeeds and says so in the response.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import probatio as vol
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.util import dt as dt_util

from .calculator import ALL_CHANGES, Question
from .const import (
    DOMAIN,
    SERVICE_CALCULATE,
    SERVICE_CONFIRM_READING,
    SERVICE_CORRECT_READING,
    SERVICE_MONTH,
    SERVICE_RECORD_MONTHLY_INFORMATION,
    SERVICE_RECORD_READING,
    SERVICE_RELOAD,
)
from .ledger import SOURCE_SERVICE, Outcome
from .month_days import MONTH_PATTERN
from .runtime import CostsRuntime, read_applied

ATTR_RADIATOR = "radiator"
ATTR_VALUE = "value"
ATTR_TIME = "time"
ATTR_REFERENCE_VALUE = "reference_value"
ATTR_CHECK_VALUE = "check_value"
ATTR_READING_ID = "reading_id"
ATTR_MONTH = "month"
ATTR_UNITS = "units"
ATTR_KWH = "kwh"
ATTR_CHANGE = "change"
ATTR_AMOUNT = "amount"
ATTR_ROOM = "room"
ATTR_FROM = "from"
ATTR_TO = "to"

_VALUE = vol.All(vol.Coerce(float), vol.Range(min=0))
_MONTH = re.compile(MONTH_PATTERN)

RECORD_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_RADIATOR): cv.string,
        vol.Required(ATTR_VALUE): _VALUE,
        vol.Optional(ATTR_TIME): cv.datetime,
        vol.Optional(ATTR_REFERENCE_VALUE): _VALUE,
        vol.Optional(ATTR_CHECK_VALUE): cv.string,
    }
)
CORRECT_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_RADIATOR): cv.string,
        vol.Optional(ATTR_VALUE): _VALUE,
        vol.Optional(ATTR_REFERENCE_VALUE): _VALUE,
        vol.Optional(ATTR_READING_ID): vol.Coerce(int),
    }
)
CALCULATE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CHANGE): vol.In(ALL_CHANGES),
        vol.Required(ATTR_AMOUNT): vol.All(vol.Coerce(float), vol.Range(min=-366, max=366)),
        vol.Optional(ATTR_ROOM): cv.string,
        vol.Optional(ATTR_FROM): cv.date,
        vol.Optional(ATTR_TO): cv.date,
    }
)
MONTH_SCHEMA = vol.Schema({vol.Optional(ATTR_MONTH): vol.Match(_MONTH)})
CONFIRM_SCHEMA = vol.Schema({vol.Required(ATTR_RADIATOR): cv.string})
MONTHLY_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_MONTH): vol.Match(_MONTH),
        vol.Optional(ATTR_UNITS): _VALUE,
        vol.Optional(ATTR_KWH): _VALUE,
    }
)


def _runtime(hass: HomeAssistant) -> CostsRuntime:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries or entries[0].runtime_data.config is None:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_configured")
    runtime: CostsRuntime = entries[0].runtime_data
    return runtime


def answer(outcome: Outcome) -> ServiceResponse:
    """The response of a call that was not refused."""
    if outcome.status == "refused":
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="refused",
            translation_placeholders={"reason": outcome.reason},
        )
    reading = outcome.reading
    return {
        "status": outcome.status,
        "reason": outcome.reason,
        "reading_id": reading.id if reading else None,
        "needs_reference_value": outcome.needs_reference,
    }


def _local_time(hass: HomeAssistant, value: Any) -> Any:
    """A time given without a zone is the home's local time."""
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=dt_util.get_default_time_zone())


def async_setup_services(hass: HomeAssistant) -> None:
    """Register the services; they refuse while no cost configuration is applied.

    The services that write or correct the ledger, record the monthly information, or reload the
    applied configuration require an administrator: they are registered as admin services, so a
    call made by a user who is not an administrator is refused. A call with no user (an automation
    or an internal call) is allowed, as Home Assistant allows for its own admin services. The
    calculator (``calculate``) changes nothing (rule K1) and stays open to any logged-in user.
    """

    async def record(call: ServiceCall) -> ServiceResponse:
        outcome = await _runtime(hass).async_record(
            call.data[ATTR_RADIATOR],
            call.data[ATTR_VALUE],
            at=_local_time(hass, call.data.get(ATTR_TIME)),
            reference_value=call.data.get(ATTR_REFERENCE_VALUE),
            check_value=call.data.get(ATTR_CHECK_VALUE),
        )
        return answer(outcome)

    async def correct(call: ServiceCall) -> ServiceResponse:
        outcome = await _runtime(hass).async_correct(
            call.data[ATTR_RADIATOR],
            reading_id=call.data.get(ATTR_READING_ID),
            value=call.data.get(ATTR_VALUE),
            reference_value=call.data.get(ATTR_REFERENCE_VALUE),
            source=SOURCE_SERVICE,
        )
        return answer(outcome)

    async def confirm(call: ServiceCall) -> ServiceResponse:
        return answer(await _runtime(hass).async_confirm(call.data[ATTR_RADIATOR]))

    async def monthly(call: ServiceCall) -> None:
        if ATTR_UNITS not in call.data and ATTR_KWH not in call.data:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="monthly_needs_a_figure"
            )
        await _runtime(hass).async_record_monthly(
            call.data[ATTR_MONTH], call.data.get(ATTR_UNITS), call.data.get(ATTR_KWH)
        )

    async def reload(call: ServiceCall) -> None:
        # An invalid file fails the call, so that `cave apply` can tell the owner that the new
        # configuration was not taken; the running one stays. A valid one, or none at all (the
        # costs removed), reloads the entry, which builds the entities anew.
        result = await hass.async_add_executor_job(read_applied, Path(hass.config.config_dir))
        if result.errors:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="reload_failed",
                translation_placeholders={"errors": " ".join(result.errors)},
            )
        for entry in hass.config_entries.async_entries(DOMAIN):
            await hass.config_entries.async_reload(entry.entry_id)

    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_RECORD_READING,
        record,
        RECORD_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_CORRECT_READING,
        correct,
        CORRECT_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_CONFIRM_READING,
        confirm,
        CONFIRM_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    async_register_admin_service(
        hass, DOMAIN, SERVICE_RECORD_MONTHLY_INFORMATION, monthly, MONTHLY_SCHEMA
    )
    async_register_admin_service(hass, DOMAIN, SERVICE_RELOAD, reload)

    async def calculate(call: ServiceCall) -> ServiceResponse:
        runtime = _runtime(hass)
        return runtime.async_calculate(
            Question(
                call.data[ATTR_CHANGE],
                call.data[ATTR_AMOUNT],
                call.data.get(ATTR_ROOM),
                call.data.get(ATTR_FROM),
                call.data.get(ATTR_TO),
            )
        )

    async def month(call: ServiceCall) -> ServiceResponse:
        return _runtime(hass).async_month(call.data.get(ATTR_MONTH))

    hass.services.async_register(
        DOMAIN,
        SERVICE_MONTH,
        month,
        MONTH_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CALCULATE,
        calculate,
        CALCULATE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
