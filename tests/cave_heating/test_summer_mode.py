"""The outdoor temperature and the summer mode in Home Assistant (concept section 5.7).

The rules themselves are tested in ``test_summer.py``; here the controller runs them on fake
thermostats: what it reads as the outdoor temperature and when it counts as missing, the entities
and their attributes, the home mode it sets with the effects of section 5.3, the commands the
thermostats receive for it, the notifications, a reload and a restart. Days last a minute
(``summer_day: 60``), as in the demo.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, ServiceCall
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from custom_components.cave_heating.diagnostics import async_get_config_entry_diagnostics
from custom_components.cave_heating.summer import SummerMode
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room

SOURCE = "sensor.outdoor"
DAY = timedelta(seconds=60)
STALE = timedelta(seconds=600)
SEC = timedelta(seconds=1)
WARM, COLD = 20.0, 8.0
OUTDOOR = "sensor.cave_outdoor_temperature"
SEASON = "sensor.cave_season"
MODE = "select.cave_home_mode"
TIMING = {"summer_day": 60, "outdoor_stale": 600, "debounce": 0}


def heating(**fields: Any) -> dict[str, Any]:
    """One room with one thermostat, the outdoor sensor and the summer mode; a field given as
    ``None`` is left out."""
    values = {"summer": {"summer_days": 3, "heating_days": 2}, "timing": TIMING, **fields}
    return config(
        room("living_room", "climate.living_trv"),
        outdoor_temperature=SOURCE,
        **{key: value for key, value in values.items() if value is not None},
    )


def outdoor(home: FakeHome, value: float | str, **attributes: Any) -> None:
    attributes = {"unit_of_measurement": "°C", "device_class": "temperature", **attributes}
    home.set(SOURCE, str(value), **attributes)


async def to_day_start(home: FakeHome, freezer: FrozenDateTimeFactory) -> None:
    """Move to the start of the next day, so that the following days are whole."""
    await home.advance(freezer, home.runtime().days.next_boundary() - dt_util.utcnow())


async def days(home: FakeHome, freezer: FrozenDateTimeFactory, value: float, count: int) -> None:
    """``count`` whole days at ``value``, the sensor reporting every ten seconds."""
    for _ in range(count * 6):
        outdoor(home, value)
        await home.settle()
        await home.advance(freezer, 10 * SEC)


async def started(home: FakeHome, freezer: FrozenDateTimeFactory) -> FakeThermostat:
    """The heating on one room at comfort, everything confirmed, at the start of a day."""
    trv = await home.thermostat("climate.living_trv", target=21.0)
    outdoor(home, COLD)
    await home.start(heating())
    await to_day_start(home, freezer)
    trv.commands.clear()
    return trv


def failing(home: FakeHome) -> dict[str, str]:
    found: dict[str, str] = home.runtime()._failing.kinds
    return found


def season(home: FakeHome) -> tuple[str, dict[str, Any]]:
    state = home.state(SEASON)
    return state.state, dict(state.attributes)


# --- the outdoor temperature --------------------------------------------------------------------


async def test_a_home_without_the_keys_has_no_new_entity(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await home.thermostat("climate.living_trv", target=21.0)
    await home.start(config(room("living_room", "climate.living_trv")))
    assert hass.states.get(OUTDOOR) is None
    assert hass.states.get(SEASON) is None
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("sensor", DOMAIN, "home_outdoor_temperature") is None
    assert registry.async_get_entity_id("sensor", DOMAIN, "home_season") is None
    assert home.state(MODE).attributes["set_by"] == "hand"


async def test_the_outdoor_temperature_of_a_sensor_is_shown_in_celsius(
    hass: HomeAssistant, home: FakeHome
) -> None:
    outdoor(home, 12.3)
    await home.start(config(outdoor_temperature=SOURCE))
    state = home.state(OUTDOOR)
    assert state.state == "12.3"
    assert state.attributes["unit_of_measurement"] == "°C"
    assert state.attributes["device_class"] == "temperature"
    assert state.attributes["state_class"] == "measurement"
    assert state.attributes["source"] == SOURCE
    assert state.attributes["daily_means"] == []
    assert hass.states.get(SEASON) is None, "the season exists only with summer:"


async def test_the_download_has_the_outdoor_temperature_and_its_day(
    hass: HomeAssistant, home: FakeHome
) -> None:
    outdoor(home, 12.3)
    entry = await home.start(config(outdoor_temperature=SOURCE))
    shown = await async_get_config_entry_diagnostics(hass, entry)
    assert shown["outdoor_temperature"] == 12.3
    assert shown["summer_day"] == home.runtime()._serialize()["summer_day"]
    assert shown["summer_day"].keys() == {"day_start", "weighted", "covered", "at"}


async def test_a_weather_entitys_temperature_attribute_is_read_and_fahrenheit_converted(
    home: FakeHome,
) -> None:
    home.set("weather.cave_outdoor", "cloudy", temperature=54.5, temperature_unit="°F")
    await home.start(config(outdoor_temperature="weather.cave_outdoor"))
    assert home.state(OUTDOOR).state == "12.5"
    home.set("weather.cave_outdoor", "sunny", temperature=7.1, temperature_unit="°C")
    await home.settle()
    assert home.state(OUTDOOR).state == "7.1"


@pytest.mark.parametrize(
    ("state", "attributes"),
    [
        ("unavailable", {}),
        ("unknown", {}),
        ("warm", {}),
        ("12.0", {"unit_of_measurement": "K"}),
        ("12.0", {"unit_of_measurement": None}),
        ("nan", {}),
    ],
)
async def test_the_outdoor_temperature_is_unavailable_without_a_number_in_degrees(
    home: FakeHome,
    caplog: pytest.LogCaptureFixture,
    state: str,
    attributes: dict[str, Any],
) -> None:
    outdoor(home, state, **attributes)
    await home.start(config(outdoor_temperature=SOURCE))
    assert home.state(OUTDOOR).state == "unavailable"
    assert "Counting the outdoor temperature failed" not in caplog.text, "missing, not a fault"


async def test_a_missing_source_makes_it_unavailable(home: FakeHome) -> None:
    await home.start(config(outdoor_temperature=SOURCE))
    assert home.state(OUTDOOR).state == "unavailable"
    outdoor(home, 3.0)
    await home.settle()
    assert home.state(OUTDOOR).state == "3.0"
    home.hass.states.async_remove(SOURCE)
    await home.settle()
    assert home.state(OUTDOOR).state == "unavailable"


async def test_a_source_older_than_outdoor_stale_is_unavailable_until_it_reports(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    outdoor(home, 4.0)
    await home.start(config(outdoor_temperature=SOURCE, timing=TIMING))
    await home.advance(freezer, STALE - 5 * SEC)
    assert home.state(OUTDOOR).state == "4.0"
    await home.advance(freezer, 10 * SEC)
    assert home.state(OUTDOOR).state == "unavailable"
    outdoor(home, 4.0)  # the same value again: a new report
    await home.settle()
    assert home.state(OUTDOOR).state == "4.0"


async def test_a_reading_counts_only_until_it_is_stale_when_the_clock_jumps(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The machine sleeps, the container is paused or the clock jumps: no timer fires for five
    days. When the timers fire late, the last reading has counted only until its report plus
    ``outdoor_stale`` (half a day here), so those days are missing and nothing is switched off
    (S1, S7), where one reading would otherwise have made five warm days."""
    trv = await home.thermostat("climate.living_trv", target=21.0)
    outdoor(home, COLD)
    await home.start(heating(timing={**TIMING, "outdoor_stale": 30}))
    await to_day_start(home, freezer)
    await days(home, freezer, COLD, 2)
    await days(home, freezer, WARM, 2)
    trv.commands.clear()
    outdoor(home, WARM)
    await home.settle()
    freezer.tick(5 * DAY)  # no timer fires meanwhile
    await home.advance(freezer, SEC)  # the timers that were due fire now, late
    assert [day.mean for day in home.runtime().summer.days[-5:]] == [None] * 5
    assert home.state(MODE).state == "auto"
    assert season(home)[0] == "unknown"
    assert trv.commands == []


async def test_the_outdoor_temperature_changes_no_rooms_target(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await home.thermostat("climate.living_trv", target=21.0)
    outdoor(home, 5.0)
    await home.start(
        config(room("living_room", "climate.living_trv"), outdoor_temperature=SOURCE, timing=TIMING)
    )
    await home.advance(freezer, 10 * SEC)
    before = home.state("climate.cave_living_room").attributes["temperature"]
    trv.commands.clear()
    for value in (-15.0, 0.0, 16.0, 25.0, 35.0, 12.0):
        outdoor(home, value)
        await home.advance(freezer, 3 * DAY)
    assert trv.commands == []
    assert home.state("climate.cave_living_room").attributes["temperature"] == before
    assert home.state(MODE).state == "auto"


async def test_daily_means_show_the_completed_days(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    outdoor(home, 0.0)
    await home.start(config(outdoor_temperature=SOURCE, timing=TIMING))
    await to_day_start(home, freezer)
    await days(home, freezer, 10.0, 1)
    await days(home, freezer, 12.0, 1)
    means = home.state(OUTDOOR).attributes["daily_means"]
    # Hours with two decimals: a day of 60 seconds shows 0.02.
    assert [(item["mean"], item["hours"]) for item in means[-2:]] == [(10.0, 0.02), (12.0, 0.02)]


# --- the summer mode ------------------------------------------------------------------------------


async def test_a_warm_spell_switches_the_heating_off_and_a_cold_one_back_on(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await started(home, freezer)
    await days(home, freezer, COLD, 2)
    assert season(home)[0] == "heating"
    assert trv.commands == []

    await days(home, freezer, WARM, 2)
    assert home.state(MODE).state == "auto"
    assert season(home)[1]["streak"] == 2
    await days(home, freezer, WARM, 1)
    assert home.state(MODE).state == "off"
    assert home.state(MODE).attributes["set_by"] == "summer"
    assert home.state("sensor.cave_living_room_reason").state == "summer"
    state, attributes = season(home)
    assert (state, attributes["held"], attributes["weather"], attributes["streak"]) == (
        "summer",
        False,
        "ok",
        0,
    )
    assert attributes["since"] is not None
    # Exactly the command of section 5.5 for off, and nothing else.
    assert trv.commands == [("set_hvac_mode", {"hvac_mode": "off"})]
    trv.commands.clear()

    await days(home, freezer, COLD, 2)
    assert home.state(MODE).state == "auto"
    assert home.state("sensor.cave_living_room_reason").state == "comfort"
    assert trv.commands == [("set_temperature", {"temperature": 21.0, "hvac_mode": "heat"})]


async def test_its_change_of_the_home_mode_ends_a_boost_as_a_change_by_hand_does(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, freezer)
    await days(home, freezer, COLD, 2)
    await days(home, freezer, WARM, 2)
    await hass.services.async_call(
        DOMAIN,
        "boost",
        {"entity_id": "climate.cave_living_room", "duration": {"hours": 2}},
        blocking=True,
    )
    assert home.state("climate.cave_living_room").attributes["preset_mode"] == "boost"
    await days(home, freezer, WARM, 1)
    assert home.state(MODE).state == "off"
    await days(home, freezer, COLD, 2)
    climate = home.state("climate.cave_living_room").attributes
    assert (climate["preset_mode"], climate["reason"]) == ("comfort", "comfort")


async def test_a_hand_auto_in_summer_holds_and_shows_who_set_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await started(home, freezer)
    await days(home, freezer, COLD, 2)
    await days(home, freezer, WARM, 3)
    assert home.state(MODE).state == "off"
    await hass.services.async_call(
        "select", "select_option", {"entity_id": MODE, "option": "auto"}, blocking=True
    )
    assert home.state(MODE).attributes["set_by"] == "hand"
    assert season(home)[1]["held"] is True
    await home.advance(freezer, SEC)
    assert trv.commands[-1] == ("set_temperature", {"temperature": 21.0, "hvac_mode": "heat"})
    trv.commands.clear()
    await days(home, freezer, WARM, 5)
    assert home.state(MODE).state == "auto"
    assert trv.commands == []


async def test_the_sensor_missing_during_a_warm_spell_switches_nothing_off(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await started(home, freezer)
    await days(home, freezer, COLD, 2)
    await days(home, freezer, WARM, 2)
    outdoor(home, "unavailable")
    await home.advance(freezer, 4 * DAY)
    assert home.state(MODE).state == "auto"
    assert season(home)[0] == "unknown"
    assert season(home)[1]["weather"] == "missing"
    assert trv.commands == []


async def test_notifications_go_through_script_cave_notify(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    calls: list[dict[str, Any]] = []

    async def notify(call: ServiceCall) -> None:
        calls.append(dict(call.data))

    hass.services.async_register("script", "cave_notify", notify)
    await started(home, freezer)
    await days(home, freezer, COLD, 2)
    await days(home, freezer, WARM, 3)
    await home.settle()
    (call,) = calls
    assert call["notification_id"] == "cave_heating_summer_mode"
    assert call["title"] == "Heating"
    assert "switched off" in call["message"]
    assert "(20.0 °C, 20.0 °C, 20.0 °C)" in call["message"]


async def test_without_the_script_the_notification_is_shown_in_the_ui(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    created: list[dict[str, Any]] = []

    async def create(call: ServiceCall) -> None:
        created.append(dict(call.data))

    hass.services.async_register("persistent_notification", "create", create)
    await started(home, freezer)
    await days(home, freezer, COLD, 2)
    await days(home, freezer, WARM, 3)
    await home.settle()
    (item,) = created
    assert item["notification_id"] == "cave_heating_summer_mode"


async def test_a_fault_in_the_summer_mode_stops_no_room(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A bug in the counting of the outdoor temperature is logged, the outdoor temperature counts
    as missing, and every room is still driven."""
    trv = await started(home, freezer)

    def broken(*_args: Any) -> None:
        raise ZeroDivisionError

    monkeypatch.setattr(SummerMode, "judge", broken)
    await days(home, freezer, COLD, 1)
    assert "Counting the outdoor temperature failed" in caplog.text
    assert home.state(OUTDOOR).state == "unavailable"
    await hass.services.async_call(
        "select", "select_option", {"entity_id": MODE, "option": "off"}, blocking=True
    )
    await home.advance(freezer, SEC)
    assert trv.commands == [("set_hvac_mode", {"hvac_mode": "off"})]


# --- the summer mode's own off, which is every room at once ---------------------------------------


async def switched_off(home: FakeHome, freezer: FrozenDateTimeFactory) -> FakeThermostat:
    """The heating on one room, which a warm spell has switched off."""
    trv = await started(home, freezer)
    await days(home, freezer, COLD, 2)
    await days(home, freezer, WARM, 3)
    assert who_set(home) == ("off", "summer")
    trv.commands.clear()
    return trv


def who_set(home: FakeHome) -> tuple[str, str]:
    state = home.state(MODE)
    return state.state, state.attributes["set_by"]


async def restarted(hass: HomeAssistant, home: FakeHome, applied: dict[str, Any]) -> None:
    """Home Assistant starts again with ``applied``."""
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    assert await hass.config_entries.async_unload(entry.entry_id)
    home.write_applied(applied)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.settle()


def raises(*_args: Any) -> None:
    raise ZeroDivisionError


BACK_ON = [("set_temperature", {"temperature": 21.0, "hvac_mode": "heat"})]


@pytest.mark.parametrize("fails", ["judge", "to_dict", "owner_to_dict"])
async def test_while_the_summer_mode_fails_its_off_stays_and_works_again_after_a_restart(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
    fails: str,
) -> None:
    """No room is switched on or off by the failure, and nothing of whose ``off`` it is, is lost."""
    trv = await switched_off(home, freezer)
    with monkeypatch.context() as broken:
        broken.setattr(SummerMode, fails, raises)
        await days(home, freezer, WARM, 1)
        assert any("summer" in name or "outdoor" in name for name in failing(home))
        assert (who_set(home), trv.commands) == (("off", "summer"), [])
        await hass.config_entries.async_unload(
            hass.config_entries.async_entries(DOMAIN)[0].entry_id
        )
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.settle()
    assert (who_set(home), season(home)[0], trv.commands) == (("off", "summer"), "summer", [])
    await to_day_start(home, freezer)
    await days(home, freezer, COLD, 2)
    assert (who_set(home), trv.commands) == (("auto", "summer"), BACK_ON)


async def test_a_person_switches_the_heating_on_while_the_summer_mode_fails(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    trv = await switched_off(home, freezer)
    for name in ("judge", "to_dict", "owner_to_dict"):
        monkeypatch.setattr(SummerMode, name, raises)
    await days(home, freezer, WARM, 1)
    await hass.services.async_call(
        "select", "select_option", {"entity_id": MODE, "option": "auto"}, blocking=True
    )
    await home.advance(freezer, SEC)
    assert (who_set(home), trv.commands) == (("auto", "hand"), BACK_ON)


async def test_its_off_stays_over_a_restart(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await switched_off(home, freezer)
    await restarted(hass, home, heating())
    assert (who_set(home), season(home)[0], trv.commands) == (("off", "summer"), "summer", [])
    await to_day_start(home, freezer)
    await days(home, freezer, COLD, 2)
    assert (who_set(home), trv.commands) == (("auto", "summer"), BACK_ON)


@pytest.mark.parametrize("again", ["reload", "restart"])
@pytest.mark.parametrize("gone", ["summer", "summer and its source"])
async def test_without_its_block_its_off_ends_and_the_sensors_go(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    gone: str,
    again: str,
) -> None:
    """Also when the block was taken out while Home Assistant was stopped, and once: a restart
    after it changes nothing more."""
    trv = await switched_off(home, freezer)
    applied = heating(summer=None)
    if gone != "summer":
        del applied["outdoor_temperature"]
    await (home.reload(applied) if again == "reload" else restarted(hass, home, applied))
    await home.advance(freezer, SEC)
    assert (who_set(home), trv.commands) == (("auto", "summer"), BACK_ON)
    registry = er.async_get(hass)
    there = [registry.async_get(entity) is not None for entity in (SEASON, OUTDOOR)]
    assert there == [False, gone == "summer"]
    trv.commands.clear()
    await restarted(hass, home, applied)
    await home.advance(freezer, SEC)
    assert (home.state(MODE).state, trv.commands) == ("auto", [])


# --- reload and restart ---------------------------------------------------------------------------


async def test_removing_summer_returns_its_own_off_to_auto_and_tells_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """Nothing else would ever switch the summer mode's own off back. Added again, the summer
    mode starts as at the first start: the season is unknown until a warm spell."""
    calls: list[dict[str, Any]] = []

    async def notify(call: ServiceCall) -> None:
        calls.append(dict(call.data))

    hass.services.async_register("script", "cave_notify", notify)
    trv = await started(home, freezer)
    await days(home, freezer, COLD, 2)
    await days(home, freezer, WARM, 3)
    assert home.state(MODE).state == "off"
    trv.commands.clear()
    calls.clear()
    await home.reload(heating(summer=None))
    await home.advance(freezer, SEC)
    assert home.state(MODE).state == "auto"
    assert home.state(MODE).attributes["set_by"] == "summer"
    assert trv.commands == [("set_temperature", {"temperature": 21.0, "hvac_mode": "heat"})]
    (call,) = calls
    assert call["notification_id"] == "cave_heating_summer_mode"
    assert "no longer configured" in call["message"]
    await home.reload(heating())
    assert season(home)[0] == "unknown"
    await to_day_start(home, freezer)
    await days(home, freezer, WARM, 3)
    assert home.state(MODE).state == "off"


async def test_removing_summer_leaves_an_off_set_by_hand(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await started(home, freezer)
    await hass.services.async_call(
        "select", "select_option", {"entity_id": MODE, "option": "off"}, blocking=True
    )
    await home.advance(freezer, SEC)
    trv.commands.clear()
    await home.reload(heating(summer=None))
    await home.advance(freezer, 3 * DAY)
    assert home.state(MODE).state == "off"
    assert trv.commands == []


@pytest.mark.parametrize("applied", [None, "not: [valid"], ids=["missing", "invalid"])
async def test_a_file_that_cannot_be_read_at_a_start_changes_nothing_of_the_summer_mode(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    applied: str | None,
) -> None:
    """Without a readable file there is no configuration, not one without ``summer:``: the summer
    mode's own off stays, nothing is told, and the season, the streaks and the last known
    season are kept for when a valid file is applied."""
    since = (dt_util.utcnow() - 5 * DAY).isoformat()
    summer = {"season": "summer", "since": since, "last_known": "summer", "cold": 1}
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {
            "home": {"mode": "off", "set_by": "summer", "held": False},
            "rooms": {},
            "summer": summer,
        },
    }
    calls: list[dict[str, Any]] = []

    async def notify(call: ServiceCall) -> None:
        calls.append(dict(call.data))

    hass.services.async_register("script", "cave_notify", notify)
    await home.start(applied)
    assert home.runtime().loaded is False
    await home.advance(freezer, 3 * DAY)
    assert (home.state(MODE).state, home.state(MODE).attributes["set_by"]) == ("off", "summer")
    assert calls == []
    saved = hass_storage[STORAGE_KEY]["data"]["summer"]
    assert (saved["season"], saved["since"], saved["last_known"], saved["cold"]) == (
        "summer",
        since,
        "summer",
        1,
    )


async def test_a_reload_adds_and_removes_the_home_entities(
    hass: HomeAssistant, home: FakeHome
) -> None:
    outdoor(home, 6.0)
    await home.start(config())
    assert hass.states.get(OUTDOOR) is None
    await home.reload(config(outdoor_temperature=SOURCE, summer={}))
    assert home.state(OUTDOOR).state == "6.0"
    assert home.state(SEASON).state == "unknown"
    await home.reload(config(outdoor_temperature=SOURCE))
    assert hass.states.get(SEASON) is None
    assert er.async_get(hass).async_get_entity_id("sensor", DOMAIN, "home_season") is None
    await home.reload(config())
    assert hass.states.get(OUTDOOR) is None
    assert er.async_get(hass).async_get_entity_id("sensor", DOMAIN, "home_outdoor_temperature") is (
        None
    )


async def test_a_restart_in_the_middle_of_a_streak_continues_it(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await started(home, freezer)
    await days(home, freezer, COLD, 2)
    await days(home, freezer, WARM, 2)
    await days(home, freezer, WARM, 0)
    outdoor(home, WARM)
    await home.advance(freezer, 40 * SEC)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    saved = hass_storage[STORAGE_KEY]["data"]
    assert saved["summer"]["warm"] == 2
    assert saved["summer_day"]["covered"] == pytest.approx(40.0)
    assert saved["home"]["set_by"] == "hand"
    freezer.tick(5 * SEC)  # stopped for five seconds
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await home.advance(freezer, 15 * SEC)  # 40 + 15 of 60 seconds: valid
    assert home.state(MODE).state == "off"
    assert home.state(MODE).attributes["set_by"] == "summer"


async def test_nothing_is_switched_before_home_assistant_has_started(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """Two warm days counted and a third whole one stored: it is judged only after the start.

    The start is five seconds into the next day, so that the start does not reach the day after
    it, whose missing time would end the streak (S7).
    """
    trv = await home.thermostat("climate.living_trv", target=21.0)
    boundary = datetime.fromtimestamp((dt_util.utcnow().timestamp() // 60 + 1) * 60, tz=dt_util.UTC)
    freezer.move_to(boundary + 5 * SEC)
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {
            "home": {"mode": "auto", "set_by": "summer", "held": False},
            "rooms": {},
            "summer": {"season": "heating", "last_known": "heating", "warm": 2},
            "summer_day": {
                "day_start": (boundary - DAY).isoformat(),
                "weighted": WARM * 60,
                "covered": 60.0,
                "at": boundary.isoformat(),
            },
        },
    }
    hass.set_state(CoreState.not_running)
    outdoor(home, WARM)
    await home.start(heating())
    await home.advance(freezer, 30 * SEC)
    assert home.state(MODE).state == "auto"
    assert trv.commands == []
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert home.state(MODE).state == "off"
    await home.advance(freezer, 3 * SEC)
    assert trv.commands == [("set_hvac_mode", {"hvac_mode": "off"})]


async def test_the_running_day_is_stored_every_hour_not_at_every_report(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The state file is written when what it holds changes: a report a minute for three hours is
    no change (work package 113, A8). What a crash loses is less than an hour of the day."""
    begin = datetime(2026, 7, 14, 15, 0, tzinfo=dt_util.UTC)  # 8:00 in the tests' time zone
    freezer.move_to(begin)
    await home.thermostat("climate.living_trv", target=21.0)
    outdoor(home, WARM)
    await home.start(heating(timing={"debounce": 0}))
    controller = home.runtime()
    stored: list[Any] = []
    for minute in range(180):
        outdoor(home, WARM + minute % 2)
        await home.settle()
        await home.advance(freezer, 60 * SEC)
        if not stored or controller._saved != stored[-1]:
            stored.append(controller._saved)
        kept = datetime.fromisoformat(stored[-1]["summer_day"]["at"])
        assert dt_util.utcnow() - kept <= timedelta(hours=1)
        assert stored[-1]["summer_day"]["covered"] == (kept - begin).total_seconds()
    assert len(stored) == 3, "at the start and after each hour"
    assert controller.days.running_hours() == pytest.approx(179 / 60)
    # A day that begins is stored at once.
    begun = controller.days.next_boundary()
    await home.advance(freezer, begun - dt_util.utcnow() - 600 * SEC)
    controller.evaluate()
    await home.advance(freezer, 600 * SEC)
    assert controller._saved["summer_day"]["day_start"] == begun.isoformat()
    # And so is one that a reload begins anew.
    await home.advance(freezer, 60 * SEC)
    await home.reload(heating(timing={"debounce": 0, "summer_day": 7000}))
    assert controller._saved["summer_day"]["day_start"] == controller.days.day_start.isoformat()
    assert controller.days.day_start != begun


async def test_home_assistant_stopping_stores_the_running_day_up_to_then(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """Home Assistant does not unload its entries when it stops; the running day is counted up
    to the stop all the same, and written with the state file's last write (S1, S8)."""
    await started(home, freezer)
    outdoor(home, WARM)
    await home.settle()
    await home.advance(freezer, 40 * SEC)  # no report meanwhile: nothing counted the day since
    await hass.async_stop(force=True)  # writes what waits to be written
    saved = hass_storage[STORAGE_KEY]["data"]["summer_day"]
    assert saved["covered"] == pytest.approx(40.0, abs=0.5)
    assert saved["weighted"] == pytest.approx(40.0 * WARM, abs=10)
