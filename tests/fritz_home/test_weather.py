"""The outdoor temperature from Met.no and the summer mode on the home of work package 18
(concept section 5.7, requirement R1): the real ``cave_heating`` on three FRITZ!Smart Thermo 302,
the real Met.no integration answered in-process (``metno.py``), and ``cave_costs`` beside them.

Met.no failing in every way makes the outdoor temperature unavailable and switches nothing: no
thermostat receives a command, no room's target moves, the home mode stays. Where the home mode
does change (a warm spell, a cold one), every thermostat receives exactly the command of
section 5.5 for it and nothing else. Days last an hour here (``summer_day: 3600``), so that a
spell takes hours of simulated time instead of days.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import Event, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.cave_costs.const import DOMAIN as COSTS
from custom_components.cave_costs.counters import hour_key
from custom_components.cave_heating.const import STORAGE_KEY
from tests.cave_costs.rig import write_applied
from tests.cave_costs.synthetic import config_data, with_factors
from tests.devices.rig import MIN
from tests.fritz_home.metno import ASKED, ENTITY, MetNo, add_entry, refresh
from tests.fritz_home.preheat_rig import learnt, seeded
from tests.fritz_home.rig import BATHROOM, ECO, ROOMS, FritzHome, heating

OUTDOOR = "sensor.cave_outdoor_temperature"
MODE = "select.cave_home_mode"
NOTHING: dict[str, list[tuple[str, object]]] = {room.id: [] for room in ROOMS}
HOUR = 60 * MIN
# From 05:00 to 10:30 the integration refreshes every 60 minutes, and PyMetno asks Met.no when its
# stored answer is three hours old: at the start and once more, at 08:00 or the refresh after it.
MET_REQUESTS = 2
JANUARY_MEAN = 0.9  # the costs table's long-term mean of January (DWD 1991 to 2020)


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


def with_weather(**extra: Any) -> dict[str, Any]:
    """The FRITZ! home's heating.yaml with the outdoor temperature of Met.no."""
    return {**heating(), "outdoor_temperature": ENTITY, **extra}


async def start(home: FritzHome, config: dict[str, Any], **kwargs: Any) -> None:
    async def weather(home: FritzHome) -> None:
        # Nothing leaves the machine: the integration's session is the mocked one.
        session = async_get_clientsession(home.hass)
        assert session._request.__self__.__class__.__name__ == "AiohttpClientMocker"  # type: ignore[attr-defined]
        await add_entry(home.hass)

    await home.start_home(config=config, before_heating=weather, **kwargs)
    await home.settle()


def targets(home: FritzHome) -> dict[str, Any]:
    return {room.id: home.at(room) for room in ROOMS}


def local(year: int, month: int, day: int, hour: int = 10) -> datetime:
    return datetime(year, month, day, hour, tzinfo=dt_util.get_default_time_zone())


# --- the source ---------------------------------------------------------------------------------


async def test_met_no_is_asked_for_the_rounded_location_and_its_temperature_reaches_the_heating(
    home: FritzHome, met: MetNo
) -> None:
    await start(home, with_weather())
    assert met.seen == [ASKED], "exactly the rounded lat, lon and altitude that bootstrap stored"
    state = home.state(OUTDOOR)
    assert (state.state, state.attributes["source"]) == ("7.4", ENTITY)
    before = targets(home)
    home.mark_sent()
    met.temperature = 25.0
    await refresh(home.hass)
    assert home.state(OUTDOOR).state == "25.0"
    await home.advance(10 * MIN)
    assert home.sent_everywhere() == NOTHING, "the outdoor temperature changes no room's target"
    assert targets(home) == before


async def test_met_no_is_asked_at_most_every_three_hours(home: FritzHome, met: MetNo) -> None:
    """Since Home Assistant 2026.12 (PyMetno 0.14) the integration's refresh of about once an
    hour asks Met.no only when the stored answer is three hours old, and reads that answer again
    in between: fewer requests leave the home, and a new temperature arrives up to three hours
    and one refresh later."""
    await start(home, with_weather())
    assert met.seen == [ASKED]
    met.temperature = 25.0
    await home.advance(2 * HOUR + 50 * MIN)  # two or three refreshes of the integration's own
    assert met.seen == [ASKED]
    assert home.state(OUTDOOR).state == "7.4"
    await home.advance(HOUR + 10 * MIN)  # past three hours and one more refresh (55 to 65 min)
    assert met.seen == [ASKED, ASKED]
    assert home.state(OUTDOOR).state == "25.0"


@pytest.mark.parametrize("failure", ["status 500", "no answer"])
async def test_met_no_failing_makes_it_unavailable_and_switches_nothing(
    home: FritzHome, met: MetNo, failure: str
) -> None:
    await start(home, with_weather(summer={}))
    assert home.state(OUTDOOR).state == "7.4"
    before = targets(home)
    home.mark_sent()
    if failure == "status 500":
        met.status = 500
    else:
        met.error = TimeoutError()  # PyMetno gives up after 30 seconds without an answer
    await refresh(home.hass)
    assert home.state(ENTITY).state == "unavailable"
    assert home.state(OUTDOOR).state == "unavailable"
    await home.advance(3 * HOUR)
    assert home.state(MODE).state == "auto"
    assert home.sent_everywhere() == NOTHING
    assert targets(home) == before
    # Met.no back: the temperature is back, and still nothing was switched.
    met.status, met.error = 200, None
    await refresh(home.hass)
    assert home.state(OUTDOOR).state == "7.4"
    assert home.sent_everywhere() == NOTHING


async def test_an_entry_that_is_not_ready_at_the_start_switches_nothing(
    home: FritzHome, met: MetNo
) -> None:
    met.status = 500
    await start(home, with_weather(summer={}))
    (entry,) = home.hass.config_entries.async_entries("met")
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert home.hass.states.get(ENTITY) is None
    assert home.state(OUTDOOR).state == "unavailable"
    # The rooms are where they are without any outdoor temperature: eco at 10:00.
    assert {room.id: home.at(room)[:2] for room in ROOMS} == {
        room.id: (ECO, "eco") for room in ROOMS
    }
    home.mark_sent()
    await home.advance(4 * HOUR)
    assert home.state(MODE).state == "auto"
    assert home.sent_everywhere() == NOTHING


@pytest.mark.parametrize("preheat", [False, True], ids=["without_preheat", "with_preheat"])
async def test_the_pre_heat_asks_met_no_nothing_more(
    home: FritzHome, met: MetNo, hass_storage: dict[str, Any], preheat: bool
) -> None:
    """Nothing new leaves the home (concept section 5.9, P12): from 05:00 to 10:30, through the
    bathroom's pre-heat before 06:00, Met.no is asked exactly as often as without pre-heat. The
    integration asks every 55 to 65 minutes, drawn at random when its entry is set up; here it is
    60 minutes, so that the count is the same in both runs."""
    reason = f"sensor.cave_{BATHROOM.id}_reason"
    config = with_weather()
    if preheat:
        config["preheat"] = {}
        config["rooms"][2]["preheat"] = True  # the bathroom, which has no room sensor

    reasons: list[str] = []

    @callback
    def record(event: Event[Any]) -> None:
        if event.data["entity_id"] == reason and event.data["new_state"] is not None:
            reasons.append(event.data["new_state"].state)

    async def before(home: FritzHome) -> None:
        home.hass.bus.async_listen(EVENT_STATE_CHANGED, record)
        if preheat:
            await seeded(hass_storage, {BATHROOM: learnt(BATHROOM)})(home)
        with patch("homeassistant.components.met.coordinator.randrange", return_value=60):
            await add_entry(home.hass)

    await home.start_home(config=config, before_heating=before, at=(5, 0))
    await home.settle()
    await home.advance(5 * HOUR + 30 * MIN)
    assert ("preheat" in reasons) is preheat
    assert met.seen == [ASKED] * MET_REQUESTS


# --- the summer mode on FRITZ! thermostats --------------------------------------------------------


async def test_a_warm_spell_switches_the_fritz_home_off_and_a_cold_one_back_on(
    home: FritzHome, met: MetNo
) -> None:
    met.temperature = 8.0
    await start(home, with_weather(summer={}, timing={"summer_day": 3600}))
    await home.advance(3 * HOUR)  # a whole cold hour and more: the heating season
    assert home.state("sensor.cave_season").state == "heating"
    home.mark_sent()
    met.temperature = 21.0
    await refresh(home.hass)
    await home.advance(4 * HOUR)
    assert home.state(MODE).state == "off"
    assert home.state(MODE).attributes["set_by"] == "summer"
    assert {room.id: home.at(room)[2] for room in ROOMS} == {room.id: "summer" for room in ROOMS}
    # Section 5.5: off is the mode off, once per thermostat, and nothing else.
    assert home.sent_everywhere() == {room.id: [("mode", "off")] for room in ROOMS}

    home.mark_sent()
    met.temperature = 9.0
    await refresh(home.hass)
    await home.advance(3 * HOUR)
    assert home.state(MODE).state == "auto"
    assert {room.id: home.at(room) for room in ROOMS} == {
        room.id: (ECO, "eco", "eco") for room in ROOMS
    }
    # Section 5.5: heat is the target, once per thermostat, and nothing else.
    assert home.sent_everywhere() == {room.id: [("target", ECO)] for room in ROOMS}


async def test_three_days_without_met_no_return_the_summer_modes_off_to_auto(
    home: FritzHome, met: MetNo
) -> None:
    met.temperature = 22.0
    await start(home, with_weather(summer={}, timing={"summer_day": 3600}))
    await home.advance(5 * HOUR)
    assert home.state(MODE).state == "off"
    home.mark_sent()
    met.status = 500
    await refresh(home.hass)
    await home.advance(2 * HOUR)
    assert home.state(MODE).state == "off", "two missing days switch nothing"
    await home.advance(2 * HOUR)
    assert home.state("sensor.cave_season").state == "unknown"
    assert home.state(MODE).state == "auto"
    assert home.sent_everywhere() == {room.id: [("target", ECO)] for room in ROOMS}


async def test_met_nos_cold_forecast_ends_the_summer_modes_off_just_after_midnight(
    home: FritzHome, met: MetNo, hass_storage: dict[str, Any]
) -> None:
    """Concept section 5.7, S10, with the real Met.no integration: its hourly forecast of 48
    steps, read through ``weather.get_forecasts``, gives today and tomorrow means below 14 °C,
    so the summer mode's own off becomes auto at the day's judgement, two days before the
    measured rule would. The day just ended counts as warm: 22 warm hours were stored before
    the start (S8)."""
    met.temperature, met.steps = 9.0, 49
    evening = dt_util.now().replace(hour=22, minute=0, second=0, microsecond=0)
    if evening <= dt_util.now():
        evening += timedelta(days=1)
    day_start = dt_util.start_of_local_day(evening)
    covered = (evening - day_start).total_seconds()
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {
            "home": {"mode": "off", "set_by": "summer", "held": False},
            "rooms": {},
            "summer": {"season": "summer", "last_known": "summer", "warm": 4},
            "summer_day": {
                "day_start": dt_util.as_utc(day_start).isoformat(),
                "weighted": 20.0 * covered,
                "covered": covered,
                "at": dt_util.as_utc(evening).isoformat(),
            },
        },
    }
    await start(home, with_weather(summer={}), at=(22, 0))
    assert home.state(MODE).state == "off"
    assert home.state("sensor.cave_season").state == "summer"
    home.mark_sent()
    midnight = day_start + timedelta(days=1)

    def until(moment: datetime) -> float:
        return (moment - dt_util.now()).total_seconds()

    # 23:30: the forecast runs from midnight for 48 hours. Asking now also moves the
    # integration's next request of its own to 00:25 at the earliest (every 55 to 65 minutes).
    await home.advance(until(midnight - timedelta(minutes=30)))
    await refresh(home.hass)
    await home.advance(until(midnight - timedelta(seconds=MIN)))
    assert home.state(MODE).state == "off"
    requests = len(met.seen)
    await home.advance(MIN + 10)
    assert home.state("sensor.cave_season").state == "heating"
    assert len(met.seen) == requests, (
        "the forecast is read from Home Assistant, not asked of Met.no"
    )
    await home.advance(5 * MIN)
    assert home.state(MODE).state == "auto"
    assert home.state(MODE).attributes["set_by"] == "summer"
    assert home.sent_everywhere() == {room.id: [("target", ECO)] for room in ROOMS}


# --- the costs' outdoor temperature ---------------------------------------------------------------


async def test_the_cost_counters_use_the_entity_and_the_table_for_the_hours_without_it(
    home: FritzHome, met: MetNo
) -> None:
    """Concept sections 5.7 and 15.7: ``sensor.cave_outdoor_temperature`` named as
    ``outdoor_temperatures.entity``. An hour with Met.no counts the eco target minus its
    temperature; an hour while Met.no fails counts the table's January mean instead."""
    at = local(2026, 1, 12, 10)
    home.freezer.move_to(at - timedelta(hours=1))
    await start(home, with_weather(), at=(10, 0))
    costs = with_factors(config_data())
    costs["outdoor_temperatures"] = {"entity": OUTDOOR}
    await home.hass.async_add_executor_job(write_applied, home.hass, "costs.yaml", costs)
    assert await async_setup_component(home.hass, COSTS, {COSTS: None})
    await home.hass.async_block_till_done()
    await home.advance(60 * MIN - (dt_util.utcnow() - at.astimezone(dt_util.UTC)).total_seconds())
    met.status = 500
    await refresh(home.hass)
    assert home.state(OUTDOOR).state == "unavailable"
    await home.advance(HOUR)
    counters = home.hass.config_entries.async_entries(COSTS)[0].runtime_data.counters
    for room in ROOMS:
        ten = counters.hours[room.id][hour_key(local(2026, 1, 12, 10))]
        eleven = counters.hours[room.id][hour_key(local(2026, 1, 12, 11))]
        # Per hour with the radiators wanted on (the costs began a few minutes after ten).
        assert ten.degree_hours / ten.on == pytest.approx(ECO - 7.4, abs=0.01), room.id
        assert eleven.on > 0.5
        assert eleven.degree_hours / eleven.on == pytest.approx(ECO - JANUARY_MEAN, abs=0.01)
