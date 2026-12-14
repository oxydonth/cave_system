"""The outdoor temperature's source asked to update while it has none (concept section 5.7).

Home Assistant's real Met.no integration as ``cave bootstrap`` sets it up, answered in-process
(``tests/fritz_home/metno.py``): a refresh that fails makes ``weather.cave_outdoor`` unavailable,
and without help it stays so until the integration's next refresh, 55 to 65 minutes later. While
it has no temperature, ``cave_heating`` asks Home Assistant every five minutes to update it
(``homeassistant.update_entity``), which refreshes Met.no's coordinator, and stops as soon as the
temperature is back. The requests are counted as the action calls Home Assistant records, and
what reached Met.no as the requests its mocked client answered.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

import aiohttp
import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import EVENT_CALL_SERVICE, STATE_UNAVAILABLE
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.setup import async_setup_component
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from tests.cave_heating.fakes import FakeHome, config, room
from tests.fritz_home.metno import ENTITY, MetNo, add_entry, refresh

OUTDOOR = "sensor.cave_outdoor_temperature"
MIN = timedelta(minutes=1)
SEC = timedelta(seconds=1)
DOWN = aiohttp.ClientConnectionError("Met.no cannot be reached")


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    aioclient_mock: AiohttpClientMocker, enable_custom_integrations: None
) -> None:
    """The mocked client before Home Assistant creates its shared session, then the
    integrations of this repository."""


@pytest.fixture
def met(aioclient_mock: AiohttpClientMocker) -> MetNo:
    found = MetNo()
    found.install(aioclient_mock)
    return found


def updates(hass: HomeAssistant) -> list[Any]:
    """The entity named by every call of ``homeassistant.update_entity`` from now on."""
    calls: list[Any] = []

    def record(event: Event[Any]) -> None:
        data = event.data
        if data["domain"] == "homeassistant" and data["service"] == "update_entity":
            calls.append(data["service_data"]["entity_id"])

    hass.bus.async_listen(EVENT_CALL_SERVICE, record)
    return calls


async def start(home: FakeHome, source: str = ENTITY, *, core: bool = True) -> None:
    """Met.no's entry, Home Assistant's own actions (``core``) and the heating on one room."""
    hass = home.hass
    if core:
        assert await async_setup_component(hass, "homeassistant", {})
    session = async_get_clientsession(hass)
    assert session._request.__self__.__class__.__name__ == "AiohttpClientMocker"  # type: ignore[attr-defined]
    await add_entry(hass)
    await home.thermostat("climate.living_trv", target=21.0)
    await home.start(config(room("living_room", "climate.living_trv"), outdoor_temperature=source))


async def met_fails(home: FakeHome, met: MetNo) -> None:
    """Met.no cannot be reached at the integration's refresh: the entity becomes unavailable."""
    met.error = DOWN
    await refresh(home.hass)
    assert home.state(ENTITY).state == STATE_UNAVAILABLE
    assert home.state(OUTDOOR).state == STATE_UNAVAILABLE


async def test_an_unavailable_source_is_asked_to_update_every_five_minutes(
    home: FakeHome, met: MetNo, freezer: FrozenDateTimeFactory
) -> None:
    await start(home)
    assert home.state(OUTDOOR).state == "7.4"
    calls = updates(home.hass)
    await met_fails(home, met)
    asked = len(met.seen)

    await home.advance(freezer, 5 * MIN - SEC)
    assert calls == []
    assert len(met.seen) == asked

    await home.advance(freezer, SEC)
    assert calls == [ENTITY]
    # The coordinator was refreshed: PyMetno's delay after one failure (at most 66 seconds) had
    # passed, so Met.no was asked again, and failed again.
    assert len(met.seen) == asked + 1
    assert home.state(OUTDOOR).state == STATE_UNAVAILABLE

    await home.advance(freezer, 5 * MIN)
    assert calls == [ENTITY, ENTITY]
    assert len(met.seen) == asked + 2
    assert home.state(OUTDOOR).state == STATE_UNAVAILABLE


async def test_the_source_back_ends_the_requests(
    home: FakeHome, met: MetNo, freezer: FrozenDateTimeFactory
) -> None:
    await start(home)
    calls = updates(home.hass)
    await met_fails(home, met)
    await home.advance(freezer, 2 * MIN)
    met.error, met.temperature = None, 3.2  # Met.no is back

    await home.advance(freezer, 3 * MIN)
    assert calls == [ENTITY]
    assert home.state(ENTITY).state != STATE_UNAVAILABLE
    assert home.state(OUTDOOR).state == "3.2", "back after five minutes, not after an hour"

    await home.advance(freezer, 45 * MIN)
    assert calls == [ENTITY]


async def test_a_source_that_comes_back_by_itself_is_not_asked(
    home: FakeHome, met: MetNo, freezer: FrozenDateTimeFactory
) -> None:
    await start(home)
    calls = updates(home.hass)
    await met_fails(home, met)
    await home.advance(freezer, 4 * MIN)
    met.error = None
    await refresh(home.hass)  # another refresh succeeds before five minutes are over
    assert home.state(OUTDOOR).state == "7.4"

    await home.advance(freezer, 30 * MIN)
    assert calls == []


async def test_a_source_with_a_temperature_is_never_asked(
    home: FakeHome, met: MetNo, freezer: FrozenDateTimeFactory
) -> None:
    await start(home)
    calls = updates(home.hass)

    await home.advance(freezer, timedelta(hours=2))
    assert calls == []
    assert home.state(OUTDOOR).state == "7.4"


@pytest.mark.parametrize("by_hand", [False, True], ids=["no state", "a state without an entity"])
async def test_a_source_that_is_no_entity_is_not_asked(
    home: FakeHome,
    met: MetNo,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
    by_hand: bool,
) -> None:
    source = "weather.elsewhere"
    if by_hand:
        home.set(source, STATE_UNAVAILABLE)
    await start(home, source)
    calls = updates(home.hass)

    await home.advance(freezer, 15 * MIN)
    assert calls == []
    assert home.state(OUTDOOR).state == STATE_UNAVAILABLE
    assert "Forced update failed" not in caplog.text
    assert "Asking" not in caplog.text


async def test_a_failing_request_is_told_once_per_outage(
    home: FakeHome, met: MetNo, freezer: FrozenDateTimeFactory, caplog: pytest.LogCaptureFixture
) -> None:
    """Without Home Assistant's own actions every request fails: it raises nothing, the
    requests go on every five minutes, and the failure is logged once for each time the source
    is lost."""
    await start(home, core=False)
    asking = "weather.cave_outdoor has no outdoor temperature; asking it to update"
    told = "Asking weather.cave_outdoor to update failed"

    with caplog.at_level(logging.DEBUG, logger="custom_components.cave_heating.source_retry"):
        await met_fails(home, met)
        await home.advance(freezer, 15 * MIN)
        assert caplog.text.count(asking) == 3
        assert caplog.text.count(told) == 1
        assert home.state(OUTDOOR).state == STATE_UNAVAILABLE

        met.error = None
        await refresh(home.hass)
        assert home.state(OUTDOOR).state == "7.4"
        await met_fails(home, met)
        await home.advance(freezer, 5 * MIN)
        assert caplog.text.count(told) == 2
