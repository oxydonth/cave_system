"""The outdoor temperature's source asked to update while it has none (concept section 5.7).

Home Assistant's real Met.no integration as ``cave bootstrap`` sets it up, answered in-process
(``tests/fritz_home/metno.py``): a refresh that fails makes ``weather.cave_outdoor`` unavailable,
and without help it stays so until the integration's next refresh, 55 to 65 minutes later. While
it has no temperature, ``cave_heating`` asks Home Assistant every five minutes to update it
(``homeassistant.update_entity``), which refreshes Met.no's coordinator, and stops as soon as the
temperature is back. The requests are counted as the action calls Home Assistant records, and
what reached Met.no as the requests its mocked client answered. A fake temperature sensor that
does not poll stands for a source whose update a test controls: one that hangs, one that only
went stale.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable, Iterable
from datetime import timedelta
from typing import Any

import aiohttp
import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import (
    EVENT_CALL_SERVICE,
    EVENT_HOMEASSISTANT_STOP,
    STATE_UNAVAILABLE,
    UnitOfTemperature,
)
from homeassistant.core import CoreState, Event, HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity import Entity
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockModule, MockPlatform, mock_integration, mock_platform
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.cave_heating import source_retry
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room
from tests.fritz_home.metno import ENTITY, MetNo, add_entry, refresh

OUTDOOR = "sensor.cave_outdoor_temperature"
SENSOR = "sensor.balcony"
TRV = "climate.living_trv"
MIN = timedelta(minutes=1)
SEC = timedelta(seconds=1)
DOWN = aiohttp.ClientConnectionError("Met.no cannot be reached")
WAIT = 5.0  # seconds of real time for the requests under way to finish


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


class FakeOutdoor(SensorEntity):
    """A temperature sensor that does not poll; it counts the updates it is asked for, and
    with ``hang`` it never finishes one until it is cancelled."""

    _attr_should_poll = False
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_device_class = SensorDeviceClass.TEMPERATURE

    def __init__(self) -> None:
        self.entity_id = SENSOR
        self._attr_native_value = 4.0
        self.updates = 0
        self.cancelled = 0
        self.hang = False

    async def async_update(self) -> None:
        self.updates += 1
        if self.hang:
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                self.cancelled += 1
                raise

    def lose(self) -> None:
        """The sensor becomes unavailable (or reports so again)."""
        self._attr_available = False
        self.async_write_ha_state()


async def add_sensor(hass: HomeAssistant) -> FakeOutdoor:
    sensor = FakeOutdoor()

    async def setup(
        hass: HomeAssistant,
        config: dict[str, Any],
        async_add_entities: Callable[[Iterable[Entity]], None],
        discovery_info: Any = None,
    ) -> None:
        async_add_entities([sensor])

    mock_integration(hass, MockModule("fake_outdoor"))
    mock_platform(hass, "fake_outdoor.sensor", MockPlatform(async_setup_platform=setup))
    assert await async_setup_component(hass, "sensor", {"sensor": [{"platform": "fake_outdoor"}]})
    await hass.async_block_till_done()
    return sensor


async def advance(home: FakeHome, freezer: FrozenDateTimeFactory, delta: timedelta) -> None:
    """Move time on, then let the requests made meanwhile finish: they run in the background.

    The wait is bounded in real time, so that a request that never ends fails the test instead
    of hanging it. The loop's own clock is frozen with the simulated time, so the bound is a
    thread that waits on the real clock."""
    await home.advance(freezer, delta)
    done = threading.Event()
    bound = home.hass.loop.run_in_executor(None, done.wait, WAIT)
    settled = asyncio.ensure_future(home.hass.async_block_till_done(wait_background_tasks=True))
    await asyncio.wait({settled, bound}, return_when=asyncio.FIRST_COMPLETED)
    done.set()
    await bound
    if not settled.done():
        settled.cancel()
        pytest.fail(f"the requests under way did not finish within {WAIT} s of real time")


def updates(hass: HomeAssistant) -> list[Any]:
    """The entity named by every call of ``homeassistant.update_entity`` from now on."""
    calls: list[Any] = []

    @callback
    def record(event: Event[Any]) -> None:
        data = event.data
        if data["domain"] == "homeassistant" and data["service"] == "update_entity":
            calls.append(data["service_data"]["entity_id"])

    hass.bus.async_listen(EVENT_CALL_SERVICE, record)
    return calls


async def start(
    home: FakeHome, source: str = ENTITY, *, core: bool = True, **fields: Any
) -> FakeThermostat:
    """Met.no's entry, Home Assistant's own actions (``core``) and the heating on one room."""
    hass = home.hass
    if core:
        assert await async_setup_component(hass, "homeassistant", {})
    session = async_get_clientsession(hass)
    assert session._request.__self__.__class__.__name__ == "AiohttpClientMocker"  # type: ignore[attr-defined]
    await add_entry(hass)
    trv = await home.thermostat(TRV, target=21.0)
    await home.start(config(room("living_room", TRV), outdoor_temperature=source, **fields))
    return trv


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

    await advance(home, freezer, 5 * MIN - SEC)
    assert calls == []
    assert len(met.seen) == asked

    await advance(home, freezer, SEC)
    assert calls == [ENTITY]
    # The coordinator was refreshed: PyMetno's delay after one failure (at most 66 seconds) had
    # passed, so Met.no was asked again, and failed again.
    assert len(met.seen) == asked + 1
    assert home.state(OUTDOOR).state == STATE_UNAVAILABLE

    await advance(home, freezer, 5 * MIN)
    assert calls == [ENTITY, ENTITY]
    assert len(met.seen) == asked + 2
    assert home.state(OUTDOOR).state == STATE_UNAVAILABLE


async def test_the_source_back_ends_the_requests(
    home: FakeHome, met: MetNo, freezer: FrozenDateTimeFactory
) -> None:
    await start(home)
    calls = updates(home.hass)
    await met_fails(home, met)
    await advance(home, freezer, 2 * MIN)
    met.error, met.temperature = None, 3.2  # Met.no is back

    await advance(home, freezer, 3 * MIN)
    assert calls == [ENTITY]
    assert home.state(ENTITY).state != STATE_UNAVAILABLE
    assert home.state(OUTDOOR).state == "3.2", "back after five minutes, not after an hour"

    await advance(home, freezer, 45 * MIN)
    assert calls == [ENTITY]


async def test_a_source_that_comes_back_by_itself_is_not_asked(
    home: FakeHome, met: MetNo, freezer: FrozenDateTimeFactory
) -> None:
    await start(home)
    calls = updates(home.hass)
    await met_fails(home, met)
    await advance(home, freezer, 4 * MIN)
    met.error = None
    await refresh(home.hass)  # another refresh succeeds before five minutes are over
    assert home.state(OUTDOOR).state == "7.4"

    await advance(home, freezer, 30 * MIN)
    assert calls == []


async def test_a_source_with_a_temperature_is_never_asked(
    home: FakeHome, met: MetNo, freezer: FrozenDateTimeFactory
) -> None:
    await start(home)
    calls = updates(home.hass)

    await advance(home, freezer, timedelta(hours=2))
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

    await advance(home, freezer, 15 * MIN)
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
        await advance(home, freezer, 15 * MIN)
        assert caplog.text.count(asking) == 3
        assert caplog.text.count(told) == 1
        assert home.state(OUTDOOR).state == STATE_UNAVAILABLE

        met.error = None
        await refresh(home.hass)
        assert home.state(OUTDOOR).state == "7.4"
        await met_fails(home, met)
        await advance(home, freezer, 5 * MIN)
        assert caplog.text.count(told) == 2


async def test_readings_during_the_outage_do_not_put_the_request_off(
    home: FakeHome, met: MetNo, freezer: FrozenDateTimeFactory
) -> None:
    """At home something reports all the time, and each report evaluates the heating: the
    source writing its unavailable state again and the thermostat a new reading, every 30
    seconds. The requests still come at 5:00 and 10:00."""
    sensor = await add_sensor(home.hass)
    trv = await start(home, SENSOR)
    calls = updates(home.hass)
    sensor.lose()
    await home.settle()

    for step in range(20):
        await advance(home, freezer, 30 * SEC)
        sensor.lose()
        trv.report(current=20.0 + step % 2 / 10)
        await home.settle()
        if step == 9:
            assert calls == [SENSOR]
    assert calls == [SENSOR, SENSOR]
    assert sensor.updates == 2


async def test_a_source_that_is_only_stale_is_not_asked(
    home: FakeHome, met: MetNo, freezer: FrozenDateTimeFactory
) -> None:
    """Asking a sensor that does not poll would only write its last value again and so renew its
    report: a stale one is left alone. Once it is unavailable, it is asked."""
    sensor = await add_sensor(home.hass)
    await start(home, SENSOR, timing={"outdoor_stale": 600})
    calls = updates(home.hass)
    assert home.state(OUTDOOR).state == "4.0"

    await advance(home, freezer, timedelta(minutes=30))
    assert home.state(SENSOR).state == "4.0"
    assert home.state(OUTDOOR).state == STATE_UNAVAILABLE, "stale"
    assert calls == []
    assert sensor.updates == 0

    sensor.lose()
    await home.settle()
    await advance(home, freezer, 5 * MIN)
    assert calls == [SENSOR]
    assert sensor.updates == 1


async def test_a_request_gives_up_after_a_minute(
    home: FakeHome,
    met: MetNo,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A source whose update never ends: the request is cancelled after ``TIMEOUT``, told once,
    and the next one is made five minutes after the last."""
    assert source_retry.TIMEOUT == 60.0
    sensor = await add_sensor(home.hass)
    await start(home, SENSOR)
    sensor.hang = True
    sensor.lose()
    await home.settle()
    told = "Asking sensor.balcony to update failed (TimeoutError())"

    await home.advance(freezer, 5 * MIN + 59 * SEC)
    assert (sensor.updates, sensor.cancelled) == (1, 0)
    await advance(home, freezer, SEC)
    assert (sensor.updates, sensor.cancelled) == (1, 1)
    # Home Assistant does not wait for a task that is being cancelled, as the timeout does
    # with the request; a few turns of the loop let it end.
    for _ in range(5):
        await asyncio.sleep(0)
    assert caplog.text.count(told) == 1

    await home.advance(freezer, 4 * MIN)
    assert (sensor.updates, sensor.cancelled) == (2, 1)


async def test_a_stop_event_while_home_assistant_runs_ends_no_request(
    home: FakeHome, met: MetNo, freezer: FrozenDateTimeFactory
) -> None:
    """The core's state says whether Home Assistant stops, not the event; a real stop after it
    still ends the request."""
    hass = home.hass
    sensor = await add_sensor(hass)
    await start(home, SENSOR)
    sensor.hang = True
    sensor.lose()
    await home.settle()
    await home.advance(freezer, 5 * MIN)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await home.settle()
    assert (sensor.updates, sensor.cancelled) == (1, 0)

    hass.set_state(CoreState.stopping)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await home.settle()
    assert sensor.cancelled == 1


async def test_home_assistant_stopping_ends_the_requests(
    home: FakeHome, met: MetNo, freezer: FrozenDateTimeFactory
) -> None:
    """Home Assistant stops without unloading the entries: the request under way is cancelled,
    and nothing more is asked, also when the source reports again while it stops."""
    hass = home.hass
    sensor = await add_sensor(hass)
    await start(home, SENSOR)
    sensor.hang = True
    sensor.lose()
    await home.settle()
    await home.advance(freezer, 5 * MIN)
    assert (sensor.updates, sensor.cancelled) == (1, 0)

    hass.set_state(CoreState.stopping)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await home.settle()
    assert sensor.cancelled == 1
    sensor.lose()
    await home.settle()
    await home.advance(freezer, 15 * MIN)
    assert sensor.updates == 1
