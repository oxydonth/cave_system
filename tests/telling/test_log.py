"""A log line about a message that fails holds the type of the error and nothing else: an error's
words can repeat the message (work package 119, mistake 5)."""

from __future__ import annotations

import logging
from datetime import date

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component

from custom_components.cave_batteries.forecast import LOW
from custom_components.cave_batteries.runtime import Battery
from custom_components.cave_bins import due
from custom_components.cave_cooling import logic as cooling_logic
from custom_components.cave_cooling.texts import say
from custom_components.cave_laundry import logic as laundry_logic
from tests.cave_bins.calendars import CONFIG as BINS_CONFIG
from tests.cave_cooling.fakes import Cooling
from tests.cave_laundry.test_integration import FILE as LAUNDRY_FILE
from tests.cave_laundry.test_integration import Home as LaundryHome
from tests.telling.test_record import runtime_of, write

WORDS = "WORDS-OF-THE-ERROR"
ONE = "notify.mobile_app_one"
FILES = {
    "cave_batteries": ("batteries.yaml", "version: 1\n"),
    "cave_bins": ("bins.yaml", BINS_CONFIG),
}


@pytest.mark.parametrize("domain", FILES)
async def test_no_log_line_about_a_message_holds_words_of_the_error(
    hass: HomeAssistant, domain: str, caplog: pytest.LogCaptureFixture
) -> None:
    async def fails(_call: ServiceCall) -> None:
        raise HomeAssistantError(WORDS)

    write(hass, *FILES[domain])
    assert await async_setup_component(hass, "persistent_notification", {})
    assert await async_setup_component(hass, domain, {domain: {}})
    await hass.async_block_till_done()
    hass.services.async_register("script", "cave_notify", fails)
    hass.services.async_remove("persistent_notification", "create")
    runtime = runtime_of(hass, domain)
    caplog.clear()

    if domain == "cave_batteries":
        await runtime._notify([Battery("sensor.a", "Hall", LOW, 8.0, due=True)])
    else:
        await runtime._notify(due.Message(due.LAST_DAY, due.Sent(), last=date(2030, 7, 2)))

    records = [r for r in caplog.records if r.name.startswith(f"custom_components.{domain}")]
    assert [r.levelno for r in records] == [logging.WARNING, logging.ERROR]
    for record, error in zip(records, ("HomeAssistantError", "ServiceNotFound"), strict=True):
        assert record.getMessage().endswith(f"({error})")
        assert WORDS not in record.getMessage()
        assert record.exc_info is None


@pytest.mark.parametrize("domain", ["cave_cooling", "cave_laundry"])
async def test_the_same_for_cooling_and_laundry(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    domain: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def fails(_call: ServiceCall) -> None:
        raise HomeAssistantError(WORDS)

    if domain == "cave_cooling":
        rig = Cooling(hass, freezer)
        await rig.async_setup()
        await rig.async_start()
    else:
        await LaundryHome(hass, freezer).start({**LAUNDRY_FILE, "recipients": [ONE]})
    hass.services.async_register("script", "cave_notify", fails)
    hass.services.async_register("script", "cave_notify_clear", fails)
    hass.services.async_remove("persistent_notification", "create")
    runtime = runtime_of(hass, domain)
    caplog.clear()

    if domain == "cave_cooling":
        note = cooling_logic.Notify("unreachable", say("unreachable", name="Room", since="1"))
        runtime._carry_out("bedroom", [note])
    else:
        runtime._carry_out([laundry_logic.Notify("washing_machine", "Done.")])
        await hass.async_block_till_done()
        runtime._carry_out([laundry_logic.Dismiss("washing_machine")])
    await hass.async_block_till_done()

    records = [r for r in caplog.records if r.name.startswith(f"custom_components.{domain}")]
    expected = [
        (logging.WARNING, "script.cave_notify failed (HomeAssistantError)"),
        (logging.ERROR, "The message could not be shown (ServiceNotFound)"),
    ]
    if domain == "cave_laundry":
        expected.append((logging.WARNING, "script.cave_notify_clear failed (HomeAssistantError)"))
    assert [(r.levelno, r.getMessage()) for r in records] == expected
    assert all(r.exc_info is None for r in records)
