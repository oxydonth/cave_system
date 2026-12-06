"""Rule S10 of concept section 5.7 in Home Assistant: the forecast ends summer early.

The rule itself is tested in ``test_summer_forecast.py``; here the controller asks a fake weather
entity for its hourly forecast through the real action ``weather.get_forecasts`` of Home
Assistant's weather integration, at the day's judgement just after local midnight in
Europe/Berlin, and applies what the summer mode decides: the home mode, the thermostats'
commands, the notification. Every way the forecast can be missing changes nothing.

Each test starts at 23:30 in summer, the summer mode's own ``off`` in effect and 23.5 warm hours of
the day already counted (restored as after a restart, S8), so that the judgement at midnight
finds a valid warm day and leaves the season ``summer``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterable
from datetime import datetime, timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.weather import Forecast, WeatherEntity, WeatherEntityFeature
from homeassistant.const import EVENT_CALL_SERVICE, UnitOfTemperature
from homeassistant.core import Event, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import Entity
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import (
    MockModule,
    MockPlatform,
    async_fire_time_changed_exact,
    mock_integration,
    mock_platform,
)

from custom_components.cave_heating import runtime
from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room

SOURCE = "weather.fake_outdoor"
SEASON = "sensor.cave_season"
MODE = "select.cave_home_mode"
WEATHER = "fake_weather"
EVENING = datetime(2026, 9, 20, 23, 30)  # local, Europe/Berlin
MIDNIGHT = datetime(2026, 9, 21, 0, 0)
WARM, CHILLY = 18.0, 9.0
HOUR = timedelta(hours=1)
ALL_FEATURES = WeatherEntityFeature.FORECAST_HOURLY | WeatherEntityFeature.FORECAST_DAILY


class FakeWeather(WeatherEntity):
    """A weather entity that answers ``weather.get_forecasts`` with what a test gives it."""

    _attr_should_poll = False
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_condition = "cloudy"

    def __init__(self, temperature: float, features: WeatherEntityFeature) -> None:
        self.entity_id = SOURCE
        self._attr_native_temperature = temperature
        self._attr_supported_features = features
        self.hourly: list[Forecast] = []
        self.asked = 0
        self.asked_daily = 0
        self.fail: Exception | None = None
        self.hang = False
        self.while_asked: Callable[[], Awaitable[None]] | None = None

    async def async_forecast_hourly(self) -> list[Forecast] | None:
        self.asked += 1
        answer = self.hourly  # as asked: a hook may change what later asks get
        if self.while_asked is not None:
            hook, self.while_asked = self.while_asked, None
            await hook()
        if self.fail is not None:
            raise self.fail
        if self.hang:
            await asyncio.Event().wait()
        return answer

    async def async_forecast_daily(self) -> list[Forecast] | None:
        self.asked_daily += 1
        return [{"datetime": MIDNIGHT.isoformat(), "native_temperature": 5.0}]  # type: ignore[typeddict-item]

    def report(self) -> None:
        """A new poll: the same values written again, so that the report is fresh."""
        self.async_write_ha_state()


def local(moment: datetime) -> datetime:
    return moment.replace(tzinfo=dt_util.get_default_time_zone())


def hourly(start: datetime, *means: float) -> list[Forecast]:
    """Met.no's 48 hourly steps, 24 of each mean in turn, from local ``start`` on."""
    steps: list[Forecast] = []
    at = local(start)
    for mean in means:
        for _ in range(24):
            steps.append({"datetime": at.isoformat(), "native_temperature": mean})  # type: ignore[typeddict-item]
            at += HOUR
    return steps


async def add_weather(
    hass: HomeAssistant,
    temperature: float = WARM,
    features: WeatherEntityFeature = ALL_FEATURES,
    unique_id: str | None = None,
) -> FakeWeather:
    """Home Assistant's weather integration with one fake entity."""
    adders: list[Callable[[Iterable[Entity]], None]] = []

    async def setup(
        hass: HomeAssistant,
        config: dict[str, Any],
        async_add_entities: Callable[[Iterable[Entity]], None],
        discovery_info: Any = None,
    ) -> None:
        adders.append(async_add_entities)

    mock_integration(hass, MockModule(WEATHER))
    mock_platform(hass, f"{WEATHER}.weather", MockPlatform(async_setup_platform=setup))
    assert await async_setup_component(hass, "weather", {"weather": [{"platform": WEATHER}]})
    await hass.async_block_till_done()
    weather = FakeWeather(temperature, features)
    weather._attr_unique_id = unique_id
    adders[0]([weather])
    await hass.async_block_till_done()
    return weather


def stored_summer(
    hass_storage: dict[str, Any],
    *,
    season: str = "summer",
    warm: int = 5,
    cold: int = 0,
    mean: float = WARM,
    day: str = "calendar",
) -> None:
    """The state file as after a restart at 23:30: the season, the summer mode's own off, and
    the running day with 23.5 hours at ``mean`` counted (S8)."""
    if day == "calendar":
        start = local(datetime(2026, 9, 20))
        covered = 23.5 * 3600
    else:  # days of a minute: the running day began at 23:30:00 and is half counted
        start = local(EVENING)
        covered = 30.0
    mode = "off" if season == "summer" else "auto"
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {
            "home": {"mode": mode, "set_by": "summer", "held": False},
            "rooms": {},
            "summer": {"season": season, "last_known": season, "warm": warm, "cold": cold},
            "summer_day": {
                "day_start": dt_util.as_utc(start).isoformat(),
                "weighted": mean * covered,
                "covered": covered,
                "at": dt_util.as_utc(local(EVENING)).isoformat(),
            },
        },
    }


def heating(**summer: Any) -> dict[str, Any]:
    timing: dict[str, Any] = {"debounce": 0}
    for key in ("summer_day", "outdoor_stale"):
        if key in summer:
            timing[key] = summer.pop(key)
    return config(
        room("living_room", "climate.living_trv"),
        outdoor_temperature=summer.pop("source", SOURCE),
        summer=summer,
        timing=timing,
    )


@pytest.fixture
async def evening(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(local(EVENING))


@pytest.fixture
def notes(hass: HomeAssistant) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    async def notify(call: ServiceCall) -> None:
        calls.append(dict(call.data))

    hass.services.async_register("script", "cave_notify", notify)
    return calls


@pytest.fixture
def asked(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Every call of ``weather.get_forecasts``, also one that no entity answers."""
    calls: list[dict[str, Any]] = []

    @callback
    def seen(event: Event) -> None:
        if (event.data["domain"], event.data["service"]) == ("weather", "get_forecasts"):
            calls.append(dict(event.data["service_data"]))

    hass.bus.async_listen(EVENT_CALL_SERVICE, seen)
    return calls


async def start(home: FakeHome, config: dict[str, Any]) -> FakeThermostat:
    trv = await home.thermostat("climate.living_trv", target=21.0)
    await home.start(config)
    await home.settle()
    assert (home.state(MODE).state, home.state(MODE).attributes["set_by"]) == ("off", "summer")
    trv.commands.clear()
    return trv


async def to_midnight(home: FakeHome, freezer: FrozenDateTimeFactory, after: timedelta) -> None:
    """From 23:30 to ``after`` past midnight."""
    await home.advance(freezer, local(MIDNIGHT) + after - dt_util.utcnow())


def mode(home: FakeHome) -> tuple[str, str]:
    state = home.state(MODE)
    return state.state, state.attributes["set_by"]


# --- the forecast ends summer -------------------------------------------------------------------


@pytest.mark.usefixtures("evening")
async def test_a_cold_forecast_switches_the_heating_on_just_after_midnight(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    notes: list[dict[str, Any]],
    asked: list[dict[str, Any]],
) -> None:
    weather = await add_weather(home.hass)
    weather.hourly = hourly(MIDNIGHT, CHILLY, CHILLY - 1)
    stored_summer(hass_storage)
    trv = await start(home, heating())
    await to_midnight(home, freezer, -timedelta(seconds=1))
    assert (weather.asked, mode(home), home.state(SEASON).state) == (0, ("off", "summer"), "summer")
    await to_midnight(home, freezer, timedelta(seconds=5))
    assert weather.asked == 1
    assert asked == [{"entity_id": SOURCE, "type": "hourly"}]
    assert home.state(SEASON).state == "heating"
    assert home.state(SEASON).attributes["streak"] == 0, "summer begins again on new warm days"
    assert mode(home) == ("auto", "summer")
    assert trv.commands == [("set_temperature", {"temperature": 21.0, "hvac_mode": "heat"})]
    (note,) = notes
    assert note["notification_id"] == "cave_heating_summer_mode"
    assert "The forecast gives a daily mean outdoor temperature below 14 °C" in note["message"]
    assert "(2026-09-21: 9.0 °C, 2026-09-22: 8.0 °C)" in note["message"]
    # Judged once a day: two more hours with fresh reports ask nothing more.
    for _ in range(4):
        weather.report()
        await home.advance(freezer, HOUR / 2)
    assert weather.asked == 1
    assert weather.asked_daily == 0, "the hourly forecast, never the daily one"
    saved = hass_storage[STORAGE_KEY]["data"]
    assert (saved["summer"]["season"], saved["summer"]["warm"], saved["home"]["set_by"]) == (
        "heating",
        0,
        "summer",
    )


@pytest.mark.usefixtures("evening")
async def test_a_mild_forecast_leaves_summer_and_asks_again_the_next_day(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    notes: list[dict[str, Any]],
) -> None:
    weather = await add_weather(home.hass)
    weather.hourly = hourly(MIDNIGHT, CHILLY, 15.0)
    stored_summer(hass_storage)
    trv = await start(home, heating())
    await to_midnight(home, freezer, timedelta(seconds=5))
    assert weather.asked == 1
    assert (mode(home), home.state(SEASON).state, notes, trv.commands) == (
        ("off", "summer"),
        "summer",
        [],
        [],
    )
    for _ in range(48):  # a day of fresh reports, the forecast now cold for both days
        weather.report()
        weather.hourly = hourly(MIDNIGHT + timedelta(days=1), CHILLY, CHILLY)
        await home.advance(freezer, HOUR / 2)
    assert weather.asked == 2
    assert mode(home) == ("auto", "summer")


@pytest.mark.usefixtures("evening")
async def test_forecast_days_1_needs_only_today(
    home: FakeHome, freezer: FrozenDateTimeFactory, hass_storage: dict[str, Any]
) -> None:
    weather = await add_weather(home.hass)
    weather.hourly = hourly(MIDNIGHT, CHILLY, 20.0)
    stored_summer(hass_storage)
    await start(home, heating(forecast_days=1))
    await to_midnight(home, freezer, timedelta(seconds=5))
    assert mode(home) == ("auto", "summer")


# --- the forecast missing: the measured days decide alone -----------------------------------------


@pytest.mark.usefixtures("evening")
@pytest.mark.parametrize(
    "why",
    ["forecast_days 0", "no hourly forecast", "fails", "too few hours", "empty"],
)
async def test_without_a_usable_forecast_nothing_changes_and_nothing_is_told(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    notes: list[dict[str, Any]],
    asked: list[dict[str, Any]],
    caplog: pytest.LogCaptureFixture,
    why: str,
) -> None:
    features = WeatherEntityFeature.FORECAST_DAILY if why == "no hourly forecast" else ALL_FEATURES
    weather = await add_weather(home.hass, features=features)
    weather.hourly = hourly(MIDNIGHT, CHILLY, CHILLY)
    if why == "fails":
        weather.fail = HomeAssistantError("the service is down")
    elif why == "too few hours":
        weather.hourly = weather.hourly[:40]  # the next day has 16 of 24 hours
    elif why == "empty":
        weather.hourly = []
    stored_summer(hass_storage)
    trv = await start(home, heating(forecast_days=0) if why == "forecast_days 0" else heating())
    await to_midnight(home, freezer, timedelta(seconds=5))
    expected = 0 if why in ("forecast_days 0", "no hourly forecast") else 1
    assert (len(asked), weather.asked, weather.asked_daily) == (expected, expected, 0)
    assert (mode(home), home.state(SEASON).state) == (("off", "summer"), "summer")
    assert (notes, trv.commands) == ([], [])
    assert [
        record.getMessage()
        for record in caplog.records
        if record.name.startswith("custom_components") and record.levelname != "DEBUG"
    ] == [], "a missing forecast is no fault"
    # The measured days still decide: two cold days switch the heating on as before (S3).
    for _ in range(96):
        weather.report()
        weather._attr_native_temperature = CHILLY
        await home.advance(freezer, HOUR / 2)
    assert mode(home) == ("auto", "summer")


def forecast_tasks() -> list[asyncio.Task[Any]]:
    """The controller's tasks that ask for the forecast and judge it, still running."""
    return [
        task
        for task in asyncio.all_tasks()
        if task.get_name().startswith(f"{DOMAIN} forecast") and not task.done()
    ]


@pytest.mark.usefixtures("evening")
async def test_a_forecast_that_never_comes_is_given_up_after_ten_seconds(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    notes: list[dict[str, Any]],
) -> None:
    """The answer never comes: after ``FORECAST_TIMEOUT`` the controller gives up, changes
    nothing, and the rooms are controlled meanwhile as before. The midnight is crossed by hand,
    because waiting for every task would wait for the answer too."""
    weather = await add_weather(hass)
    weather.hourly = hourly(MIDNIGHT, CHILLY, CHILLY)
    weather.hang = True
    stored_summer(hass_storage)
    trv = await start(home, heating())
    await to_midnight(home, freezer, -timedelta(seconds=1))
    freezer.move_to(local(MIDNIGHT) + timedelta(seconds=1))
    async_fire_time_changed_exact(hass)
    for _ in range(50):
        await asyncio.sleep(0)
    assert weather.asked == 1
    assert runtime.FORECAST_TIMEOUT == 10.0
    assert forecast_tasks(), "the forecast is being asked for"
    freezer.tick(timedelta(seconds=9))
    async_fire_time_changed_exact(hass)
    for _ in range(50):
        await asyncio.sleep(0)
    assert forecast_tasks(), "still waiting after nine seconds"
    assert home.runtime().summer.season.value == "summer"
    # Ticked by hand, not with home.advance, which would wait for every task: without the
    # timeout the test then fails here instead of hanging.
    freezer.tick(timedelta(seconds=2))
    async_fire_time_changed_exact(hass)
    for _ in range(50):
        await asyncio.sleep(0)
    assert not forecast_tasks(), "given up after ten seconds"
    await home.advance(freezer, timedelta(minutes=5))
    assert (mode(home), home.state(SEASON).state, notes, trv.commands) == (
        ("off", "summer"),
        "summer",
        [],
        [],
    )
    weather.hang = False
    weather.hourly = []
    await home.advance(freezer, HOUR)
    assert weather.asked == 1, "asked once a day, also when the answer did not come"


@pytest.mark.usefixtures("evening")
@pytest.mark.parametrize("why", ["unavailable", "stale"])
async def test_a_weather_entity_without_a_value_at_midnight_is_not_asked(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    asked: list[dict[str, Any]],
    why: str,
) -> None:
    """``sensor.cave_outdoor_temperature`` unavailable (S1): its source is not asked either.
    Stale: the entity's last report, at 23:30, is older than ``outdoor_stale`` at midnight."""
    weather = await add_weather(home.hass)
    weather.hourly = hourly(MIDNIGHT, CHILLY, CHILLY)
    stored_summer(hass_storage)
    await start(home, heating(outdoor_stale=1200) if why == "stale" else heating())
    if why == "unavailable":
        weather._attr_available = False
        weather.report()
    await to_midnight(home, freezer, -timedelta(seconds=1))
    assert home.state("sensor.cave_outdoor_temperature").state == "unavailable"
    await to_midnight(home, freezer, timedelta(seconds=5))
    assert (asked, weather.asked) == ([], 0)
    assert mode(home) == ("off", "summer")


@pytest.mark.usefixtures("evening")
async def test_a_sensor_as_the_source_has_no_forecast(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    asked: list[dict[str, Any]],
) -> None:
    weather = await add_weather(home.hass)
    weather.hourly = hourly(MIDNIGHT, CHILLY, CHILLY)
    home.set("sensor.outdoor", str(WARM), unit_of_measurement="°C", device_class="temperature")
    stored_summer(hass_storage)
    await start(home, heating(source="sensor.outdoor"))
    await to_midnight(home, freezer, timedelta(seconds=5))
    assert (asked, weather.asked) == ([], 0)
    assert mode(home) == ("off", "summer")


@pytest.mark.usefixtures("evening")
async def test_days_of_a_minute_use_no_forecast(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    asked: list[dict[str, Any]],
) -> None:
    """The demo's shortened days have no forecast: an hourly value cannot describe them."""
    weather = await add_weather(home.hass)
    weather.hourly = hourly(MIDNIGHT, CHILLY, CHILLY)
    stored_summer(hass_storage, day="minute")
    await start(home, heating(summer_day=60))
    for _ in range(6):
        weather.report()
        await home.advance(freezer, timedelta(seconds=30))
    assert home.runtime().summer.days, "days were judged"
    assert (asked, weather.asked) == ([], 0)
    assert mode(home) == ("off", "summer")


# --- at most one change a day -------------------------------------------------------------------


@pytest.mark.usefixtures("evening")
async def test_the_day_summer_begins_the_forecast_is_not_asked(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    notes: list[dict[str, Any]],
    asked: list[dict[str, Any]],
) -> None:
    """The measured days make it summer at midnight: that is the day's change (S5), and the
    forecast, cold as it is, is first asked at the next midnight."""
    weather = await add_weather(home.hass)
    weather.hourly = hourly(MIDNIGHT, CHILLY, CHILLY)
    stored_summer(hass_storage, season="heating", warm=2)
    trv = await home.thermostat("climate.living_trv", target=21.0)
    await home.start(heating())
    await to_midnight(home, freezer, timedelta(seconds=5))
    assert home.state(SEASON).state == "summer"
    assert mode(home) == ("off", "summer")
    assert (asked, weather.asked) == ([], 0)
    assert trv.commands[-1] == ("set_hvac_mode", {"hvac_mode": "off"})
    assert [note["notification_id"] for note in notes] == ["cave_heating_summer_mode"]


@pytest.mark.usefixtures("evening")
async def test_an_answer_for_a_source_no_longer_configured_is_ignored(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    notes: list[dict[str, Any]],
) -> None:
    """While the forecast is asked for, a reload names a sensor as the outdoor temperature: the
    weather entity's cold answer, which comes after it, no longer decides anything."""
    weather = await add_weather(home.hass)
    weather.hourly = hourly(MIDNIGHT, CHILLY, CHILLY)
    home.set("sensor.outdoor", str(WARM), unit_of_measurement="°C", device_class="temperature")

    async def reload() -> None:
        # As FakeHome.reload, without waiting for every task: this one is among them.
        await home.hass.async_add_executor_job(home.write_applied, heating(source="sensor.outdoor"))
        await home.hass.services.async_call(DOMAIN, "reload", blocking=True)

    weather.while_asked = reload
    stored_summer(hass_storage)
    trv = await start(home, heating())
    await to_midnight(home, freezer, timedelta(seconds=5))
    assert weather.asked == 1
    assert home.runtime().config.outdoor_temperature == "sensor.outdoor"
    assert (mode(home), home.state(SEASON).state, notes, trv.commands) == (
        ("off", "summer"),
        "summer",
        [],
        [],
    )


@pytest.mark.usefixtures("evening")
async def test_the_day_measured_cold_days_end_summer_the_forecast_is_not_asked(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    asked: list[dict[str, Any]],
) -> None:
    """The second measured cold day ends summer at midnight (S3): that is the day's change, and
    there is no summer left for the forecast to end."""
    weather = await add_weather(home.hass, temperature=CHILLY)
    weather.hourly = hourly(MIDNIGHT, CHILLY, CHILLY)
    stored_summer(hass_storage, warm=0, cold=1, mean=CHILLY)
    await start(home, heating())
    await to_midnight(home, freezer, timedelta(seconds=5))
    assert home.state(SEASON).state == "heating"
    assert mode(home) == ("auto", "summer")
    assert (asked, weather.asked) == ([], 0)


@pytest.mark.usefixtures("evening")
async def test_an_answer_after_home_assistant_stopped_is_ignored(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """Home Assistant stops while the forecast is asked for: its cold answer, which comes after
    the controller stopped, changes nothing of the season or the home mode."""
    weather = await add_weather(home.hass)
    weather.hourly = hourly(MIDNIGHT, CHILLY, CHILLY)

    async def stop() -> None:
        await home.runtime().async_stop()

    weather.while_asked = stop
    stored_summer(hass_storage)
    await start(home, heating())
    await to_midnight(home, freezer, timedelta(seconds=5))
    controller = home.runtime()
    assert weather.asked == 1
    assert (controller.summer.season.value, controller.home_mode.value) == ("summer", "off")


@pytest.mark.usefixtures("evening")
async def test_an_answer_that_comes_after_the_day_ended_is_ignored(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The answer for 21 September comes when that day is over: it described a day that is past,
    and decides nothing. The next day's judgement asks again and gets a mild forecast. The
    timeout is lengthened, so that the day that passes meanwhile does not end the wait."""
    monkeypatch.setattr(runtime, "FORECAST_TIMEOUT", 3 * 86400.0)
    weather = await add_weather(hass)
    weather.hourly = hourly(MIDNIGHT, CHILLY, CHILLY)

    async def next_day() -> None:
        weather.hourly = hourly(MIDNIGHT + timedelta(days=1), 15.0, 15.0)
        freezer.tick(timedelta(days=1))
        weather.report()
        async_fire_time_changed_exact(hass)
        for _ in range(20):
            await asyncio.sleep(0)

    weather.while_asked = next_day
    stored_summer(hass_storage)
    trv = await start(home, heating())
    await to_midnight(home, freezer, timedelta(seconds=5))
    assert weather.asked == 2, "the answer for each day was asked"
    assert home.runtime().days.day_start == dt_util.as_utc(local(MIDNIGHT + timedelta(days=1)))
    assert (mode(home), home.state(SEASON).state, trv.commands) == (("off", "summer"), "summer", [])


@pytest.mark.usefixtures("evening")
async def test_a_forecast_in_fahrenheit_is_converted(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """The weather entity shows °F (its unit chosen in the UI): 48.2 °F is 9 °C, below 14 °C."""
    weather = await add_weather(hass, unique_id="fake_outdoor")
    er.async_get(hass).async_update_entity_options(
        SOURCE, "weather", {"temperature_unit": UnitOfTemperature.FAHRENHEIT}
    )
    await hass.async_block_till_done()
    assert home.state(SOURCE).attributes["temperature_unit"] == "°F"
    weather.hourly = hourly(MIDNIGHT, CHILLY, CHILLY)
    stored_summer(hass_storage)
    await start(home, heating())
    outdoor = float(home.state("sensor.cave_outdoor_temperature").state)
    assert outdoor == pytest.approx(WARM, abs=0.3), "64 °F as shown, in °C"
    await to_midnight(home, freezer, timedelta(seconds=5))
    assert weather.asked == 1
    assert mode(home) == ("auto", "summer")
