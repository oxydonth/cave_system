"""The heating insights in Home Assistant (concept section 5.8).

The rules themselves are tested in ``test_insights.py``; here the controller runs them on fake
thermostats: the entities with their attributes, what a thermostat that reports its action and
one that does not count as, window contacts and a ``window_detection`` sensor that pauses nothing,
the summer mode's ``off``, a reload, a restart, Home Assistant stopping, and the weekly summary
through ``script.cave_notify``. Days last two hours (``insights_day: 7200``), so that a day's
figure in tenths of an hour moves in minutes; the summary's test uses days of a minute.

Every test starts at the same moment, ``START``, not at the real time: shortened days count their
weekdays from the epoch, so a Monday, with its weekly summary and the store that comes with it,
begins every fourteen hours of the real clock, and a start with a fraction of a second can leave
the timer at a day's boundary unfired at the moment the test moves to.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.climate import HVACAction
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room

DAY = timedelta(seconds=7200)
MIN = timedelta(minutes=1)
TIMING = {"insights_day": 7200, "debounce": 0}
TRV = "climate.living_trv"
HEAT = "sensor.cave_living_room_heat_call_time"
WINDOW = "sensor.cave_living_room_window_open_time"
REASON = "sensor.cave_living_room_reason"
PAUSE = "binary_sensor.cave_living_room_window_open"
DETECTION = "binary_sensor.living_trv_open_window_detected"
CONTACT = "binary_sensor.living_window"
MODE = "select.cave_home_mode"
# A Wednesday, whole seconds; the first day after it begins at 10:00 and is a Thursday of the
# shortened days, whose Monday begins at 18:00, after any test's first day.
START = "2026-12-02 09:20:00+00:00"


@pytest.fixture(autouse=True)
def fixed_start(freezer: FrozenDateTimeFactory) -> None:
    """Start at ``START`` whatever the time of day the tests run at."""
    freezer.move_to(START)


def heating(*, insights: dict[str, Any] | None = None, **room_fields: Any) -> dict[str, Any]:
    """One room at comfort (21 °C) with one thermostat, and the insights."""
    return config(
        room("living_room", TRV, **room_fields),
        insights={} if insights is None else insights,
        timing=TIMING,
    )


async def to_day_start(home: FakeHome, freezer: FrozenDateTimeFactory) -> None:
    """Move to the start of the next insights day, so that the following days are whole."""
    boundary = home.runtime().insights.next_boundary()
    await home.advance(freezer, boundary - dt_util.utcnow())
    assert home.runtime().insights.day_start == boundary, "the new day has begun"


async def started(
    home: FakeHome, freezer: FrozenDateTimeFactory, **room_fields: Any
) -> FakeThermostat:
    """The heating on one room, its thermostat reading 20 °C at the room's 21, at a day's start."""
    trv = await home.thermostat(TRV, target=21.0, current=20.0)
    await home.start(heating(**room_fields))
    await to_day_start(home, freezer)
    trv.commands.clear()
    return trv


def figure(home: FakeHome, entity_id: str) -> tuple[str, dict[str, Any]]:
    state = home.state(entity_id)
    return state.state, dict(state.attributes)


# --- the entities ---------------------------------------------------------------------------------


async def test_a_home_without_insights_has_no_new_entity(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await home.thermostat(TRV, target=21.0)
    await home.start(config(room("living_room", TRV, windows=[CONTACT])))
    assert hass.states.get(HEAT) is None
    assert hass.states.get(WINDOW) is None
    assert home.runtime().insights is None
    registry = er.async_get(hass)
    for key in ("heat_call_time", "window_open_time"):
        assert registry.async_get_entity_id("sensor", DOMAIN, f"living_room_{key}") is None


async def test_the_heat_call_sensor_shows_todays_hours_with_its_statistics_class(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, freezer)
    start = home.runtime().insights.day_start
    await home.advance(freezer, 30 * MIN)
    state, attributes = figure(home, HEAT)
    assert state == "0.5"
    assert attributes["device_class"] == "duration"
    assert attributes["unit_of_measurement"] == "h"
    assert attributes["state_class"] == "total"
    assert attributes["last_reset"] == start.isoformat()
    assert attributes["unknown_hours"] == 0.0
    assert attributes["basis"] == "temperature"
    assert attributes["friendly_name"] == "Living Room Called for heat today"
    assert hass.states.get(WINDOW) is None, "a room without a window source has no such figure"
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("sensor", DOMAIN, "living_room_heat_call_time") == HEAT


async def test_a_completed_day_goes_into_days_and_today_starts_again(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await started(home, freezer)
    await home.advance(freezer, 45 * MIN)
    trv.report(current=21.0)
    await home.advance(freezer, DAY - 45 * MIN)
    state, attributes = figure(home, HEAT)
    assert state == "0.0"
    assert attributes["last_reset"] == home.runtime().insights.day_start.isoformat()
    day = attributes["days"][-1]
    assert day["hours"] == 0.8  # 45 minutes, to a tenth of an hour
    assert day["unknown_hours"] == 0.0


async def test_a_thermostat_that_reports_its_action_is_believed_over_the_temperature(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await started(home, freezer)
    trv.report(action=HVACAction.HEATING, current=22.0)  # above the target, and heating
    await home.advance(freezer, 30 * MIN)
    assert figure(home, HEAT)[0] == "0.5"
    assert figure(home, HEAT)[1]["basis"] == "thermostat"
    trv.report(action=HVACAction.IDLE, current=18.0)  # below the target, and idle
    await home.advance(freezer, 30 * MIN)
    assert figure(home, HEAT)[0] == "0.5"
    trv.clear_action()  # back to the temperature: 18 °C is below 21
    await home.advance(freezer, 30 * MIN)
    assert figure(home, HEAT)[0] == "1.0"
    assert figure(home, HEAT)[1]["basis"] == "temperature"


async def test_a_room_at_its_target_does_not_call(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await started(home, freezer)
    trv.report(current=21.0)
    await home.advance(freezer, 30 * MIN)
    assert figure(home, HEAT)[0] == "0.0"
    assert figure(home, HEAT)[1]["unknown_hours"] == 0.0


async def test_a_thermostat_gone_is_not_known_not_zero(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await started(home, freezer)
    trv.set_available(False)
    await home.advance(freezer, 30 * MIN)
    state, attributes = figure(home, HEAT)
    assert state == "unknown", "nothing of today is known"
    assert attributes["unknown_hours"] == 0.5
    trv.set_available(True)
    await home.advance(freezer, 12 * MIN)
    state, attributes = figure(home, HEAT)
    assert state == "0.2"
    assert attributes["unknown_hours"] == 0.5


async def test_the_summer_modes_off_counts_as_not_calling(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """Any ``off`` of the home mode, by the summer mode or by hand: the room does not call,
    and that is known (I1)."""
    await started(home, freezer)
    await hass.services.async_call(
        "select", "select_option", {"entity_id": MODE, "option": "off"}, blocking=True
    )
    await home.advance(freezer, 30 * MIN)
    assert home.state(REASON).state == "summer"
    assert figure(home, HEAT)[0] == "0.0"
    assert figure(home, HEAT)[1]["unknown_hours"] == 0.0


# --- windows -------------------------------------------------------------------------------------


async def test_window_detection_counts_as_windows_open_and_pauses_nothing(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    home.set(DETECTION, "off")
    trv = await started(home, freezer, window_detection=[DETECTION])
    await home.advance(freezer, 6 * MIN)
    home.set(DETECTION, "on")
    await home.settle()
    await home.advance(freezer, 18 * MIN)
    home.set(DETECTION, "off")
    await home.settle()
    await home.advance(freezer, 6 * MIN)
    state, attributes = figure(home, WINDOW)
    assert state == "0.3"
    assert attributes["sources"] == [DETECTION]
    assert attributes["unknown_hours"] == 0.0
    assert "basis" not in attributes
    assert home.state(PAUSE).state == "off"
    assert home.state(REASON).state == "comfort"
    assert trv.commands == [], "the detection is counted and sends nothing"
    assert figure(home, HEAT)[0] == "0.5", "the room went on calling for heat meanwhile"


async def test_a_window_contact_is_counted_and_pauses_the_room_as_before(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    home.set(CONTACT, "off")
    home.set(DETECTION, "off")
    trv = await started(home, freezer, windows=[CONTACT], window_detection=[DETECTION])
    home.set(CONTACT, "on")
    await home.settle()
    await home.advance(freezer, 30 * MIN)
    assert home.state(REASON).state == "window"
    assert trv.commands == [("set_hvac_mode", {"hvac_mode": "off"})]
    assert figure(home, WINDOW)[0] == "0.5"
    assert figure(home, WINDOW)[1]["sources"] == [CONTACT, DETECTION]
    assert figure(home, HEAT)[0] == "0.0", "a paused room does not call"


async def test_a_source_that_is_unavailable_makes_the_windows_not_known(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    home.set(DETECTION, "off")
    await started(home, freezer, window_detection=[DETECTION])
    home.set(DETECTION, "unavailable")
    await home.settle()
    await home.advance(freezer, 30 * MIN)
    assert figure(home, WINDOW)[0] == "unknown"
    assert figure(home, WINDOW)[1]["unknown_hours"] == 0.5


# --- reload, restart, stop ------------------------------------------------------------------------


async def test_a_reload_adds_and_removes_the_entities(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, freezer)
    await home.advance(freezer, 30 * MIN)
    home.set(DETECTION, "on")
    await home.reload(heating(window_detection=[DETECTION]))
    await home.advance(freezer, 6 * MIN)
    assert figure(home, WINDOW)[0] == "0.1"
    assert figure(home, WINDOW)[1]["unknown_hours"] == 0.5, "it started at the reload"
    assert figure(home, HEAT)[0] == "0.6", "the figure that stays keeps its count"
    await home.reload(heating())
    assert hass.states.get(WINDOW) is None
    await home.reload(config(room("living_room", TRV), timing=TIMING))
    assert hass.states.get(HEAT) is None
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("sensor", DOMAIN, "living_room_heat_call_time") is None
    assert home.runtime().insights is None


async def test_a_restart_in_the_middle_of_a_day_continues_it_with_the_stop_not_known(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await started(home, freezer)
    await home.advance(freezer, 30 * MIN)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    saved = hass_storage[STORAGE_KEY]["data"]["insights"]
    assert saved["tracks"]["living_room.heat_call"]["on"] == pytest.approx(1800, abs=1)
    freezer.tick(12 * MIN)  # stopped for twelve minutes
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await home.advance(freezer, 6 * MIN)
    state, attributes = figure(home, HEAT)
    assert state == "0.6"
    assert attributes["unknown_hours"] == 0.2


async def test_home_assistant_stopping_stores_the_figures_up_to_then(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """Home Assistant does not unload its entries when it stops; the figures are counted up to
    the stop and written with the state file's last write (I7)."""
    await started(home, freezer)
    await home.advance(freezer, 40 * MIN)  # within the hour: no checkpoint since the start
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    await home.advance(freezer, 6 * timedelta(seconds=1))  # the state file's delayed write
    saved = hass_storage[STORAGE_KEY]["data"]["insights"]
    assert saved["tracks"]["living_room.heat_call"]["on"] == pytest.approx(2400, abs=1)


async def test_the_figures_are_stored_every_hour_not_at_every_evaluation(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await started(home, freezer)
    await home.advance(freezer, 10 * MIN)
    stored = hass_storage[STORAGE_KEY]["data"]["insights"]["tracks"]["living_room.heat_call"]
    assert stored["on"] == pytest.approx(0, abs=1), "stored at the day's start, and not since"
    await home.advance(freezer, 55 * MIN)
    stored = hass_storage[STORAGE_KEY]["data"]["insights"]["tracks"]["living_room.heat_call"]
    assert stored["on"] == pytest.approx(3600, abs=1)


# --- the weekly summary ---------------------------------------------------------------------------


async def test_the_weekly_summary_goes_through_script_cave_notify(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    calls: list[dict[str, Any]] = []

    async def notify(call: ServiceCall) -> None:
        calls.append(dict(call.data))

    hass.services.async_register("script", "cave_notify", notify)
    await home.thermostat(TRV, target=21.0, current=20.0)
    await home.start(
        config(room("living_room", TRV), insights={}, timing={"insights_day": 60, "debounce": 0})
    )
    insights = home.runtime().insights
    monday = insights.this_monday(dt_util.utcnow()) + 7 * timedelta(seconds=60)
    await home.advance(freezer, monday - dt_util.utcnow() + timedelta(seconds=19))
    assert calls == [], "not before a third of the day (08:00)"
    await home.advance(freezer, timedelta(seconds=2))
    (call,) = calls
    assert call["title"] == "Heating last week"
    assert call["notification_id"] == "cave_heating_insights_week"
    assert call["later"] is True, "it can wait for the daily summary"
    lines = call["message"].splitlines()
    assert lines[1].startswith("Living Room: called for heat ")
    assert lines[-1].startswith("These are durations, not energy")
    await home.advance(freezer, timedelta(seconds=60 * 6))
    assert len(calls) == 1, "once a week"


# --- what the sensors keep and what happens when the insights fail --------------------------------


async def test_the_sensor_shows_the_last_14_days_and_the_recorder_does_not_store_them(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """Three weeks are kept for a summary sent late (I6); ``days`` shows the last 14, and is
    left out of what the recorder stores with each change of today's hours."""
    await started(home, freezer)
    await home.advance(freezer, 20 * DAY, step=DAY / 4)
    assert len(home.runtime().insights.days("living_room.heat_call")) == 21
    _state, attributes = figure(home, HEAT)
    assert len(attributes["days"]) == 14
    sensor = hass.data["sensor"].get_entity(HEAT)
    assert "days" in sensor._unrecorded_attributes
    assert "unknown_hours" not in sensor._unrecorded_attributes


async def test_a_failure_of_the_insights_does_not_make_the_timer_fire_at_once(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Counting that fails leaves the insights' moments in the past (here the hourly store):
    the timer is set at least ``INSIGHTS_RETRY`` ahead, not at once, again and again."""
    await started(home, freezer)
    runtime = home.runtime()
    calls: list[Any] = []

    def broken(*_args: Any) -> None:
        calls.append(dt_util.utcnow())
        raise RuntimeError("broken on purpose")

    monkeypatch.setattr(runtime.insights, "observe", broken)
    runtime._insights_checkpoint = dt_util.utcnow() - 2 * timedelta(hours=1)
    runtime._evaluate()
    now = dt_util.utcnow()
    assert calls == [now]
    assert runtime._timer_at is not None
    assert runtime._timer_at >= now + timedelta(minutes=5)

    await home.advance(freezer, 30 * MIN)
    assert len(calls) <= 30 / 5 + 3, "at most once every five minutes, besides the room's changes"
    monkeypatch.undo()
    await home.advance(freezer, 6 * MIN)
    assert runtime._insights_checkpoint >= now + 30 * MIN, "counting and storing again"
