"""A clock that was ahead and is set back while the heating runs lengthens no wait (work package
113, concept section 5.4).

Each home runs twice and more: once with a clock that is right, else with one that is ahead and is
set right between two minutes. What the home does has to come at the same true time. The parts
without Home Assistant are asked how far their next moment is off, before and after.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any, Final

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from custom_components.cave_heating import builtin_features
from custom_components.cave_heating.airing import Airing, AiringConfig
from custom_components.cave_heating.builtin_features import MouldFeature
from custom_components.cave_heating.clock_step import ClockStep
from custom_components.cave_heating.const import DOMAIN
from custom_components.cave_heating.correction import SENSOR_GRACE, Correction, Hold
from custom_components.cave_heating.driver import Feed, ThermostatDriver, Want
from custom_components.cave_heating.dry_air import DryAir, DryAirConfig, RoomSpec
from custom_components.cave_heating.failing import Failing
from custom_components.cave_heating.full_warmup import PAUSE, TRUST, FullWarmup
from custom_components.cave_heating.guest_devices import NewDevices
from custom_components.cave_heating.guest_mode import GuestConfig, GuestMode
from custom_components.cave_heating.leaving import Leaving, LeavingConfig, Note
from custom_components.cave_heating.limits import DEFAULT_LIMITS
from custom_components.cave_heating.logic import (
    AwayTracker,
    Presence,
    PresenceReadings,
    WindowPause,
)
from custom_components.cave_heating.mould import MouldConfig, MouldGuard, Risk
from custom_components.cave_heating.on_our_way import OnOurWay
from custom_components.cave_heating.preheat import Basis, Preheat, PreheatConfig, RoomSetup
from custom_components.cave_heating.schema import Timing
from custom_components.cave_heating.summer import DayClock, DayMeans
from custom_components.cave_heating.summer_hints import COOLED_FOR, SummerHints, SummerHintsConfig
from custom_components.cave_heating.window_reminder import (
    Conditions,
    Contact,
    Source,
    WindowReminder,
    WindowReminderConfig,
)
from tests.cave_heating.fakes import FakeHome, config, room
from tests.cave_heating.test_clock_watch import NOON, ONE, Clocks
from tests.cave_heating.test_clock_watch import clocks as clocks
from tests.cave_heating.test_driver import report
from tests.cave_heating.test_features import raising
from tests.cave_heating.test_sensor_freshness import _iso, _sensor_device
from tests.cave_heating.test_stored_state_ha import LIVING, every_feature, thermostats
from tests.cave_heating.test_window_guess import MIN, SEC
from tests.cave_heating.test_window_guess import Home as GuessHome

TRV: Final = "climate.living_trv"
ROOM: Final = "climate.cave_living"
HOUR: Final = timedelta(hours=1)
# How far the clock is ahead: right, a little more than a step, more than any wait, days.
AHEAD: Final = [timedelta(0), 8 * ONE, 13 * HOUR, timedelta(days=3)]

ahead_or_right = pytest.mark.parametrize("ahead", AHEAD, ids=["right", "8min", "13h", "3d"])
# Whole days, for what waits for a time of the day.
whole_days = pytest.mark.parametrize("ahead", [timedelta(0), timedelta(days=1), timedelta(days=7)])


async def start(home: FakeHome, clocks: Clocks, ahead: timedelta, **fields: Any) -> Any:
    clocks.freezer.move_to(NOON + ahead)
    living = await home.thermostat(TRV, target=15.0)
    await home.start(config(room("living", TRV, comfort_temperature=21, **fields)))
    await home.advance(clocks.freezer, 10 * ONE)
    assert living.target_temperature == 21
    return living


async def set_right(clocks: Clocks, ahead: timedelta) -> None:
    """A minute in which the clock is set right, and the check that notices."""
    await clocks.pass_interval(-ahead)
    noticed = ir.async_get(clocks.hass).async_get_issue(DOMAIN, "clock_step") is not None
    assert noticed or not ahead


async def call(hass: HomeAssistant, domain: str, service: str, **data: Any) -> None:
    await hass.services.async_call(domain, service, {"entity_id": ROOM, **data}, blocking=True)


# --- the drivers and the rooms --------------------------------------------------------------------


@ahead_or_right
async def test_a_thermostat_that_refused_is_tried_again_within_the_hour(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks, ahead: timedelta
) -> None:
    living = await start(home, clocks, ahead)
    living.refuse = "Summer mode active"
    await call(hass, "climate", "set_temperature", temperature=23)
    await home.advance(clocks.freezer, ONE)
    before = len(living.sent)
    living.refuse = None
    await set_right(clocks, ahead)
    await home.advance(clocks.freezer, 27 * ONE)
    assert len(living.sent) == before, "retry_interval is 30 minutes"
    await home.advance(clocks.freezer, 3 * ONE)
    assert living.target_temperature == 23


@ahead_or_right
async def test_the_commands_of_the_time_ahead_do_not_stay_in_the_budget(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks, ahead: timedelta
) -> None:
    living = await start(home, clocks, ahead)

    async def switch(times: int) -> None:
        for index in range(times):
            await call(hass, "climate", "set_temperature", temperature=22 + index % 2)
            await home.advance(clocks.freezer, ONE)

    await switch(18)
    await set_right(clocks, ahead)
    await switch(4)
    assert living.target_temperature != 23, "20 commands an hour"
    await home.advance(clocks.freezer, HOUR)
    assert living.target_temperature == 23
    before = len(living.sent)
    await switch(15)
    assert len(living.sent) == before + 15


@ahead_or_right
async def test_a_boost_lasts_as_long_as_it_was_asked_for(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks, ahead: timedelta
) -> None:
    await start(home, clocks, ahead)
    await call(hass, DOMAIN, "boost", duration={"hours": 1})
    await home.advance(clocks.freezer, 20 * ONE)
    await set_right(clocks, ahead)
    await home.advance(clocks.freezer, 38 * ONE)
    assert home.state(ROOM).attributes["reason"] == "boost"
    await home.advance(clocks.freezer, 2 * ONE)
    assert home.state(ROOM).attributes["reason"] == "comfort"


@ahead_or_right
async def test_a_turned_dial_lasts_as_long_and_what_it_stands_for_with_it(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks, ahead: timedelta
) -> None:
    home.set("sensor.living", "20.0")
    living = await start(
        home,
        clocks,
        ahead,
        temperature_sensor="sensor.living",
        sensor_correction=True,
        override_max="02:00:00",
    )
    await home.advance(clocks.freezer, 20 * ONE)
    home.set("sensor.living", "20.1")
    await home.advance(clocks.freezer, ONE)
    found = home.runtime().rooms["living"].correction
    assert found is not None
    found.offset = 2.0
    home.runtime().evaluate()
    await home.advance(clocks.freezer, ONE)
    assert living.target_temperature == 23.0
    living.turn_dial(5.0)  # the lowest: 2 K below what the room takes
    await home.advance(clocks.freezer, 10 * ONE)
    assert home.state(ROOM).attributes["reason"] == "override"
    await set_right(clocks, ahead)
    for minutes, reason in ((105, "override"), (6, "comfort")):
        await home.advance(clocks.freezer, minutes * ONE)
        assert home.state(ROOM).attributes["reason"] == reason
        if reason == "override":
            assert (living.target_temperature, found.hidden) == (5.0, 2.0)


@ahead_or_right
async def test_a_change_at_the_dial_settles(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks, ahead: timedelta
) -> None:
    living = await start(home, clocks, ahead)
    living.turn_dial(24.0)
    await set_right(clocks, ahead)
    await home.advance(clocks.freezer, ONE)
    assert home.state(ROOM).attributes["reason"] == "override"


@ahead_or_right
async def test_a_turn_after_the_step_counts(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks, ahead: timedelta
) -> None:
    """The first minutes after a start, in which no report is a turn, were long over."""
    living = await start(home, clocks, ahead)
    await home.advance(clocks.freezer, 2 * HOUR)
    await set_right(clocks, ahead)
    await home.advance(clocks.freezer, 10 * ONE)
    living.turn_dial(24.0)
    await home.advance(clocks.freezer, ONE)
    assert home.state(ROOM).attributes["reason"] == "override"
    assert living.target_temperature == 24


async def test_a_clock_set_forward_moves_nothing(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks
) -> None:
    """The boost ends when the clock says so: early by the step, and not by twice the step."""
    await start(home, clocks, timedelta(0))
    await call(hass, DOMAIN, "boost", duration={"hours": 1})
    await clocks.pass_interval(20 * ONE)
    assert ir.async_get(hass).async_get_issue(DOMAIN, "clock_step") is not None
    await home.advance(clocks.freezer, 38 * ONE)
    assert home.state(ROOM).attributes["reason"] == "boost"
    await home.advance(clocks.freezer, 2 * ONE)
    assert home.state(ROOM).attributes["reason"] == "comfort"


@ahead_or_right
async def test_a_hold_ends_in_time(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks, ahead: timedelta
) -> None:
    living = await start(home, clocks, ahead)
    await hass.services.async_call(
        DOMAIN, "hold", {"entity_id": TRV, "duration": {"minutes": 30}}, blocking=True
    )
    await call(hass, "climate", "set_temperature", temperature=19)
    await home.advance(clocks.freezer, 4 * ONE)
    await set_right(clocks, ahead)
    await home.advance(clocks.freezer, 24 * ONE)
    assert living.target_temperature == 21
    await home.advance(clocks.freezer, 2 * ONE)
    assert living.target_temperature == 19


@ahead_or_right
async def test_a_window_pause_begins_and_ends_in_time(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks, ahead: timedelta
) -> None:
    home.set("binary_sensor.window", "off")
    living = await start(
        home, clocks, ahead, windows=["binary_sensor.window"], window_open_delay="00:05:00"
    )
    home.set("binary_sensor.window", "on")
    await home.advance(clocks.freezer, 2 * ONE)
    await set_right(clocks, ahead)
    await home.advance(clocks.freezer, ONE)
    assert living.hvac_mode == "heat"
    await home.advance(clocks.freezer, 2 * ONE)
    assert living.hvac_mode == "off"
    home.set("binary_sensor.window", "off")
    await home.advance(clocks.freezer, 5 * ONE)
    assert living.hvac_mode == "heat"


@ahead_or_right
async def test_a_window_that_the_file_names_after_the_step_pauses_in_time(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks, ahead: timedelta
) -> None:
    """Home Assistant says of the contact that it changed at a time still to come."""
    home.set("binary_sensor.window", "on")
    living = await start(home, clocks, ahead)
    home.set("binary_sensor.window", "off")
    home.set("binary_sensor.window", "on")
    await set_right(clocks, ahead)
    windows = {"windows": ["binary_sensor.window"], "window_open_delay": "00:05:00"}
    await home.reload(config(room("living", TRV, comfort_temperature=21, **windows)))
    await home.advance(clocks.freezer, 6 * ONE)
    assert living.hvac_mode == "off"


@ahead_or_right
async def test_an_empty_home_is_set_back_and_a_silent_phone_counts_as_home_in_time(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks, ahead: timedelta
) -> None:
    clocks.freezer.move_to(NOON + ahead)
    await home.thermostat(TRV)
    home.set("person.a", "home")
    await home.start(config(room("living", TRV), presence=["person.a"], away_delay="00:30:00"))

    def occupied() -> bool:
        return bool(home.state("binary_sensor.cave_home_occupied").state == "on")

    home.set("person.a", "not_home")
    await home.advance(clocks.freezer, 10 * ONE)
    await set_right(clocks, ahead)
    await home.advance(clocks.freezer, 18 * ONE)
    assert occupied()
    await home.advance(clocks.freezer, ONE)
    assert not occupied()
    clocks.freezer.move_to(clocks.freezer().replace(tzinfo=UTC) + ahead)
    await clocks.pass_interval()
    home.set("person.a", "unavailable")
    await home.advance(clocks.freezer, 10 * ONE)
    await set_right(clocks, ahead)
    await home.advance(clocks.freezer, 18 * ONE)
    assert not occupied()
    await home.advance(clocks.freezer, ONE)
    assert occupied()


@ahead_or_right
async def test_a_sensor_that_fell_silent_counts_as_stale_in_time(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks, ahead: timedelta
) -> None:
    """Home Assistant keeps the time of its last state by the clock that was ahead, also once the
    clock has passed it; the next report counts again."""
    home.set("sensor.living", "18.0")
    await start(home, clocks, ahead, temperature_sensor="sensor.living")
    controller = home.runtime()

    def fresh() -> bool:
        return bool(controller.rooms["living"].sensor_fresh)

    home.set("sensor.living", "18.1")
    await home.advance(clocks.freezer, HOUR)
    await set_right(clocks, ahead)
    await home.advance(clocks.freezer, 118 * ONE)
    assert fresh()
    await home.advance(clocks.freezer, ONE)
    assert not fresh()
    await home.advance(clocks.freezer, 11 * HOUR)
    assert not fresh()
    home.set("sensor.living", "18.1")
    await home.advance(clocks.freezer, ONE)
    assert fresh()


@ahead_or_right
async def test_a_zigbee_sensor_that_fell_silent_counts_as_stale_in_time(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks, ahead: timedelta
) -> None:
    """What its ``last_seen`` shows is a time of the clock that was ahead too."""
    clocks.freezer.move_to(NOON + ahead)
    temperature, humidity, seen = _sensor_device(hass)
    home.set(temperature, "18.0")
    home.set(humidity, "50")
    home.set(seen, _iso(home.now() - 30 * ONE))
    await start(home, clocks, ahead, temperature_sensor=temperature)
    await home.advance(clocks.freezer, 20 * ONE)
    await set_right(clocks, ahead)
    living = home.runtime().rooms["living"]
    assert Timing().sensor_stale == 3 * HOUR
    await home.advance(clocks.freezer, 118 * ONE)
    assert living.sensor_fresh
    await home.advance(clocks.freezer, 2 * ONE)
    assert not living.sensor_fresh


EMPTY_BLOCKS: Final = (
    *("insights", "preheat", "holiday", "mould", "airing_reminder", "leaving_note"),
    *("radiator_check", "summer_hints", "dry_air", "days_off"),
)


def whole() -> dict[str, Any]:
    """A home with every feature, so that each has the part that keeps its moments."""
    bath: dict[str, Any] = {
        "temperature_sensor": "sensor.bath",
        "humidity_sensor": "sensor.bath_humidity",
        "sensor_correction": True,
        "full_warmup": True,
        "schedule": "schedule.bath",
    }
    return config(
        room("bath", "climate.bath_trv", **bath),
        room("living", TRV, windows=["binary_sensor.window"]),
        presence=["person.a"],
        outdoor_temperature="sensor.outdoor",
        outdoor_humidity="sensor.outdoor_humidity",
        **{block: {} for block in EMPTY_BLOCKS},
        window_reminder={"guess": True},
        guest_mode={"entity": "input_boolean.guests", "ask_new_devices": True},
    )


@ahead_or_right
async def test_a_feature_and_a_room_that_fail_at_the_step_leave_the_others_to_it(
    hass: HomeAssistant,
    home: FakeHome,
    clocks: Clocks,
    monkeypatch: pytest.MonkeyPatch,
    ahead: timedelta,
) -> None:
    clocks.freezer.move_to(NOON + ahead)
    await thermostats(home)
    await home.start(every_feature())
    seen: list[str] = []
    for feature in home.runtime()._features:
        moved = feature.clock_stepped
        monkeypatch.setattr(
            feature,
            "clock_stepped",
            raising
            if isinstance(feature, MouldFeature)
            else lambda step, f=feature, m=moved: (seen.append(f.name), m(step)),
        )
    monkeypatch.setattr(home.runtime().rooms["bedroom"].windows, "clock_stepped", raising)
    await clocks.pass_interval(-ahead or 2 * HOUR)
    assert len(seen) == len(home.runtime()._features) - 1
    failing = home.runtime().diagnostics()["failing"]
    assert failing == {
        "room bedroom: the changed clock": "RuntimeError",
        "the mould guard: the changed clock": "RuntimeError",
    }


@ahead_or_right
async def test_the_calendars_are_read_and_the_checkpoints_kept_in_time(
    hass: HomeAssistant, home: FakeHome, clocks: Clocks, ahead: timedelta
) -> None:
    """Every moment a feature keeps for itself moves: its retries, its reads, its checkpoints."""
    clocks.freezer.move_to(NOON + ahead)
    await thermostats(home)
    await home.start(every_feature())
    controller = home.runtime()
    now = home.now()
    ends = [
        (feature, name)
        for feature in controller._features
        for name in ("retry", "calendar_due")
        if name in vars(feature) and feature is not controller._outdoor
    ]
    starts = [(feature, "checkpoint") for feature in (controller._insights, controller._preheat)]
    assert len(ends) == 7
    for feature, name in ends:
        setattr(feature, name, now + 20 * ONE)
    for feature, name in starts:
        setattr(feature, name, now - 20 * ONE)
    step = ClockStep(now - ahead, ahead, ONE)
    for feature in controller._features:
        feature.clock_stepped(step)
    for feature, name in ends:
        assert getattr(feature, name) == now - ahead + 20 * ONE, (feature.name, name)
    for feature, name in starts:
        assert getattr(feature, name) == now - ahead - 20 * ONE, feature.name
    # While Home Assistant starts, a calendar is due and is not read: it is no later due then.
    calendars = [feature for feature, name in ends if name == "calendar_due"]
    assert len(calendars) == 2
    for feature in calendars:
        feature.calendar_due = now - 3 * ONE
        feature.clock_stepped(step)
        assert feature.calendar_due == now - ahead - 3 * ONE, feature.name
    # And the controller's own: a setting that is owed, the feed, what fails.
    living = controller.rooms["living_room"]
    living.settings_due[LIVING] = now + 20 * ONE
    living.feeds[LIVING] = Feed(Timing(), last_at=now - 20 * ONE)
    controller._room_clock_stepped(living, step)
    assert living.settings_due[LIVING] == now - ahead + 20 * ONE
    assert living.feeds.pop(LIVING).last_at == now - ahead - 20 * ONE
    del living.settings_due[LIVING]
    controller._failing.failed("a part nobody asks", ValueError(), now - 5 * ONE)
    controller.clock_stepped(step)
    assert controller._failing.next_told() == [now - ahead + 5 * ONE]
    controller._failing.works("a part nobody asks")


async def test_every_part_that_keeps_moments_is_told(
    hass: HomeAssistant, home: FakeHome, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A part with a ``clock_stepped`` that its feature or its room does not call would wait."""
    await home.thermostat("climate.bath_trv")
    await home.thermostat(TRV)
    await home.start(whole())
    controller = home.runtime()
    without = {f.name for f in controller._features if getattr(f, "instance", None) is None}
    assert without == {
        "the outdoor temperature",
        "the summer mode",
        "the presence",
        "the sensor correction",
    }
    rooms = list(controller.rooms.values())
    told: list[object] = []
    parts = [
        part
        for owner in (
            *(vars(feature) for feature in controller._features),
            *({name: getattr(room, name) for name in room.__slots__} for room in rooms),
        )
        for part in owner.values()
        if part is not controller and hasattr(type(part), "clock_stepped")
    ]
    parts += [driver for room in rooms for driver in room.drivers]
    [full] = [room.correction.full for room in rooms if room.correction is not None]
    assert full is not None
    now = home.now()
    full.reported = now + HOUR
    controller.clock_stepped(ClockStep(now, HOUR, ONE))
    assert full.reported == now
    for kind in {type(part) for part in parts}:
        monkeypatch.setattr(kind, "clock_stepped", lambda part, _step: told.append(part))
    controller.clock_stepped(ClockStep(home.now(), HOUR, ONE))
    assert {id(part) for part in parts} <= {id(part) for part in told}


# --- the parts without Home Assistant -------------------------------------------------------------


def step_at(now: datetime, ahead: timedelta) -> ClockStep:
    return ClockStep(now - ahead, ahead, ONE)


def driven(at: datetime, target: float = 21.0) -> ThermostatDriver:
    """A driver since ``at`` whose thermostat has what is wanted of it, 21 °C."""
    driver = ThermostatDriver(TRV, Timing(), slow=False, now=at)
    driver.set_want(Want(heat=True, target=21.0), at)
    driver.on_report(report(target), at)
    return driver


@ahead_or_right
def test_a_target_that_waits_to_be_sent_is_sent_in_time(ahead: timedelta) -> None:
    now = NOON + ahead
    driver = driven(now - HOUR)
    driver.set_want(Want(heat=True, target=22.0), now)
    driver.clock_stepped(step_at(now, ahead))
    debounce = Timing().debounce
    assert driver.tick(NOON + debounce - timedelta(milliseconds=1)) is None
    command = driver.tick(NOON + debounce)
    assert command is not None
    assert command.target == 22.0


@ahead_or_right
def test_a_thermostat_that_came_back_is_heard_again_in_time(ahead: timedelta) -> None:
    """What it says just after it came back is no turn at its dial (concept section 5.5)."""
    now = NOON + ahead
    exempt = Timing().confirm_timeout
    for later, turned in ((exempt - 2 * SEC, None), (exempt, 24.0)):
        driver = driven(now)
        driver.clock_stepped(step_at(now, ahead))
        assert driver.on_report(report(24.0), NOON + later, adopt=True).hand_target == turned


@ahead_or_right
def test_a_target_held_back_during_the_start_is_sent_after_it(ahead: timedelta) -> None:
    now = NOON + ahead
    driver = driven(now - HOUR)
    driver.set_want(Want(heat=True, target=22.0), now - 3 * ONE)
    assert driver.tick(now - ONE, may_send=False) is None
    driver.clock_stepped(step_at(now, ahead))
    assert driver.tick(NOON, may_send=False) is None
    command = driver.tick(NOON + ONE)
    assert command is not None
    assert command.target == 22.0


@ahead_or_right
def test_a_turn_counts_where_nothing_was_evaluated_since_the_exemption(ahead: timedelta) -> None:
    now = NOON + ahead
    driver = driven(now - HOUR)
    driver.clock_stepped(step_at(now, ahead))
    assert driver.on_report(report(24.0), NOON + ONE, adopt=True).hand_target == 24.0
    driver.tick(NOON + ONE)
    assert driver.exempt_until is None


@pytest.mark.parametrize("ahead", [8 * ONE, timedelta(days=3)], ids=["8min", "3d"])
def test_a_thermostat_that_came_back_after_the_step_is_exempt_as_long_as_any(
    ahead: timedelta,
) -> None:
    """After a power cut the clock is set right and the thermostats return in the same minute."""
    exempt = Timing().confirm_timeout
    for later, turned in ((ONE, None), (exempt - 32 * SEC, None), (exempt, 24.0)):
        driver = driven(NOON - 30 * SEC)  # of the clock that is right again
        driver.clock_stepped(step_at(NOON + ahead, ahead))
        assert driver.on_report(report(24.0), NOON + later, adopt=True).hand_target == turned


@ahead_or_right
def test_a_reminder_that_was_held_back_comes_when_nothing_holds_it(ahead: timedelta) -> None:
    now = NOON + ahead
    found, _due = reminder(now - HOUR)
    assert found.step(now, Conditions(summer_off=True)) == []
    found.clock_stepped(step_at(now, ahead))
    [message] = found.step(NOON + ONE, Conditions())
    assert "for 1 hour and 6 minutes" in str(message.message)


@ahead_or_right
def test_a_silent_sensor_is_not_trusted_anew(ahead: timedelta) -> None:
    """A full target needs a report of the last half hour; the end of the trust stays."""
    full = FullWarmup(trusted_until=NOON + ahead - 10 * ONE)
    full.clock_stepped(step_at(NOON + ahead, ahead))
    assert full.trusted_until == NOON - 10 * ONE
    # One that reported after the step is trusted for as long as any.
    full = FullWarmup(trusted_until=NOON - 30 * SEC + TRUST)
    full.clock_stepped(step_at(NOON + ahead, ahead))
    assert full.trusted_until == NOON - 30 * SEC + TRUST


@ahead_or_right
def test_a_budget_used_up_for_hours_is_told_in_time(ahead: timedelta) -> None:
    now = NOON + ahead
    driver = driven(now - HOUR)
    driver.budget_streak_start = now - 90 * ONE
    driver.budget_last_exhausted = now - 30 * ONE
    driver.clock_stepped(step_at(now, ahead))
    assert Timing().budget_exhausted_hours == 3
    for minutes, disagrees in ((29, False), (89, False), (90, True)):
        driver._budget_used_up(NOON + minutes * ONE)
        assert driver.disagreeing is disagrees
    # One that is used up again after more than an hour without is no streak of the time before.
    driver = driven(now - HOUR)
    driver.budget_streak_start = driver.budget_last_exhausted = now - 150 * ONE
    driver.clock_stepped(step_at(now, ahead))
    driver._budget_used_up(NOON + 30 * ONE)
    assert not driver.disagreeing


def presence(now: datetime) -> tuple[Any, Callable[[datetime], Any]]:
    readings = PresenceReadings(30 * ONE)
    readings.update("person.a", Presence.NOT_HOME, now - HOUR)
    readings.update("person.a", Presence.UNKNOWN, now - 10 * ONE)
    return readings, readings.next_deadline


def reminder(now: datetime) -> tuple[Any, Callable[[datetime], Any]]:
    rooms = (Source("hall", "Hall", contacts=("binary_sensor.hall",)),)
    found = WindowReminder(WindowReminderConfig(), rooms, UTC)
    found.observe("binary_sensor.hall", Contact.OPEN, now - 5 * ONE)
    return found, found.next_deadline


def detected(now: datetime) -> tuple[Any, Callable[[datetime], Any]]:
    rooms = (Source("hall", "Hall", detection=("binary_sensor.hall",)),)
    found = WindowReminder(WindowReminderConfig(detection=True), rooms, UTC)
    found.observe("binary_sensor.hall", Contact.CLOSED, now - HOUR)
    found.observe("binary_sensor.hall", Contact.OPEN, now - 5 * ONE)
    return found, found.next_deadline


def mould(now: datetime, *, lost: bool = False) -> tuple[Any, Callable[[datetime], Any]]:
    guard = MouldGuard(MouldConfig(), {"bath": "Bath"}, 3 * HOUR)
    guard.observe("bath", Risk(20, 60, 0, False, 12, 13, 95), now - 40 * ONE)
    if lost:
        guard.rooms["bath"].high_since = None
        guard.observe("bath", None, now)
    return guard, guard.next_deadline


def guests(now: datetime) -> tuple[Any, Callable[[datetime], Any]]:
    guest = GuestMode(GuestConfig("input_boolean.guests"), 30 * ONE, UTC)
    guest.hear("on", now - 2 * HOUR)
    guest.count(True, None, now - HOUR)
    guest.count(False, None, now - 2 * ONE)
    return guest, guest.next_deadline


def devices(now: datetime) -> tuple[Any, Callable[[datetime], Any]]:
    found = NewDevices(UTC)
    found.seen("aa:bb:cc:dd:ee:ff", now)
    return found, found.next_deadline


def question(now: datetime) -> tuple[Any, Callable[[datetime], Any]]:
    found = NewDevices(UTC)
    found.until = now + 5 * HOUR
    return found, found.next_deadline


def on_the_way(now: datetime) -> tuple[Any, Callable[[datetime], Any]]:
    way = OnOurWay()
    way.press(now - HOUR, {}, ())
    return way, lambda _now: way.next_moments(HOUR)[0]


def leaving(now: datetime) -> tuple[Any, Callable[[datetime], Any]]:
    note = Leaving(LeavingConfig(), 30 * ONE, UTC)
    note.note = Note(now - 2 * HOUR, (), ())
    return note, lambda at: note.next_deadline(at, None)


def rearmed(now: datetime) -> tuple[Any, Callable[[datetime], Any]]:
    note = Leaving(LeavingConfig(), 30 * ONE, UTC)
    note.judged, note.home_since = True, now - 2 * ONE
    return note, lambda at: note.next_deadline(at, None)


def pending(now: datetime) -> tuple[Any, Callable[[datetime], Any]]:
    note = Leaving(LeavingConfig(), 30 * ONE, UTC)
    note.pending = now + 20 * SEC
    return note, lambda at: note.next_deadline(at, None)


def cooled(now: datetime) -> tuple[Any, Callable[[datetime], Any]]:
    hints = SummerHints(SummerHintsConfig(), UTC)
    hints.cooled_at = now - COOLED_FOR + 3 * ONE
    return hints, hints.next_deadline


def unit_cooled(now: datetime) -> tuple[Any, Callable[[datetime], Any]]:
    hints = SummerHints(SummerHintsConfig(), UTC)
    hints.units_cooled = {"unit": now - COOLED_FOR + 3 * ONE}
    return hints, hints.next_deadline


def compared(now: datetime) -> tuple[Any, Callable[[datetime], Any]]:
    hints = SummerHints(SummerHintsConfig(), UTC)
    hints._since = {"morning": now - 4 * ONE}
    return hints, hints.next_deadline


def correction(now: datetime) -> tuple[Any, Callable[[datetime], Any]]:
    found = Correction(3.0, 15 * ONE)
    found.update(
        now - 4 * ONE,
        temperature=20.0,
        target=21.0,
        override_until=None,
        hold=None,
        limits=DEFAULT_LIMITS,
    )
    return found, lambda _now: found.next_deadline()


def feed(now: datetime) -> tuple[Any, Callable[[datetime], Any]]:
    found = Feed(Timing(), active=True, started=True)
    found.wrote(20.0, now - 4 * ONE)

    class Moved:
        """As the controller moves it (``_room_clock_stepped``)."""

        @staticmethod
        def clock_stepped(step: ClockStep) -> None:
            step.starts(found, "last_at")

    return Moved, lambda at: found.next_deadline(at, 20.0)


def awaited(now: datetime) -> tuple[Any, Callable[[datetime], Any]]:
    found = builtin_features._AwaitedWarnings()
    found.started = now - ONE
    return found, lambda _now: found.moments()[0]


def unreadable(now: datetime) -> tuple[Any, Callable[[datetime], Any]]:
    found = builtin_features._AwaitedWarnings()
    found.unreadable = now - ONE
    return found, lambda _now: found.moments()[0]


@pytest.mark.parametrize(
    "made",
    [
        presence,
        reminder,
        detected,
        mould,
        lambda now: mould(now, lost=True),
        guests,
        devices,
        question,
        on_the_way,
        leaving,
        rearmed,
        pending,
        cooled,
        unit_cooled,
        compared,
        correction,
        feed,
        awaited,
        unreadable,
    ],
)
@whole_days
def test_the_next_moment_is_as_far_off_as_before(
    made: Callable[[datetime], tuple[Any, Callable[[datetime], Any]]], ahead: timedelta
) -> None:
    now = NOON + ahead
    part, due = made(now)
    before = due(now)
    assert before is not None
    assert before > now
    part.clock_stepped(step_at(now, ahead))
    assert due(NOON) - NOON == before - now


@ahead_or_right
def test_an_absence_judged_stays_the_one_judged(ahead: timedelta) -> None:
    """Moved apart, the residents would be told to have left once more."""
    now = NOON + ahead
    guest = GuestMode(GuestConfig("input_boolean.guests"), 30 * ONE, UTC)
    guest.hear("on", now - 9 * HOUR)
    guest.count(True, None, now - 8 * HOUR)
    guest.count(False, None, now - 2 * HOUR)
    assert guest.step(now, said_home=False).message is not None
    guest.told_on = date(2020, 1, 1)
    guest.clock_stepped(step_at(now, ahead))
    assert guest.step(NOON + ONE, said_home=False).message is None
    assert guest.residents.nobody_home_since == NOON - 2 * HOUR


@ahead_or_right
def test_the_full_target_waits_and_trusts_no_longer(ahead: timedelta) -> None:
    now = NOON + ahead
    full = FullWarmup(held=1.0)

    def follow(at: datetime, temperature: float | None, target: float) -> None:
        reported = None if temperature is None else at
        full.follow(at, temperature=temperature, target=target, reported=reported, warms=True)

    follow(now - 5 * ONE, 20.0, 20.5)
    full.paused_until = now + PAUSE - 5 * ONE
    until = full.trusted_until
    full.clock_stepped(step_at(now, ahead))
    assert until is not None
    assert full.trusted_until == until - ahead
    assert full.reported == NOON - 5 * ONE
    assert [at for at, _ in full.readings] == [NOON - 5 * ONE]
    follow(NOON + PAUSE - 6 * ONE, 18.0, 21.0)
    assert not full.runs
    full.readings.clear()
    follow(NOON + PAUSE - 5 * ONE, 18.0, 21.0)
    assert full.runs


@ahead_or_right
def test_the_correction_keeps_what_the_dial_means_and_its_grace_ends_in_time(
    ahead: timedelta,
) -> None:
    now = NOON + ahead
    found = Correction(3.0, 15 * ONE)

    def update(at: datetime, temperature: float | None, until: datetime | None = None) -> float:
        return found.update(
            at,
            temperature=temperature,
            target=21.0,
            override_until=until,
            hold=None,
            limits=DEFAULT_LIMITS,
            unavailable=temperature is None,
        )

    found.offset = 2.0
    update(now - 10 * ONE, 20.0)
    update(now - 5 * ONE, None)
    assert found.holding is Hold.QUIET
    found.clock_stepped(step_at(now, ahead))
    kept = found.keep_until
    assert kept is not None
    assert NOON < kept < NOON + HOUR
    assert update(kept - SEC, None) == 2.0
    assert update(kept, None) == 0.0
    found.offset = 2.0
    found.turned(
        now + HOUR,
        dial=5.0,
        meant=3.0,
        target=5.0,
        before=21.0,
        distance=2.0,
        limits=DEFAULT_LIMITS,
    )
    found.clock_stepped(step_at(now, ahead))
    update(NOON, 20.0, NOON + HOUR)
    assert found.hidden == 2.0


@ahead_or_right
def test_the_grace_of_a_sensor_lost_after_the_step_counts_from_its_last_report(
    ahead: timedelta,
) -> None:
    now = NOON + ahead
    found, _due = correction(now)
    found.checked = now - 4 * ONE
    assert found.last_report == now - 4 * ONE
    found.clock_stepped(step_at(now, ahead))
    found.update(
        NOON,
        temperature=None,
        target=21.0,
        override_until=None,
        hold=None,
        limits=DEFAULT_LIMITS,
        unavailable=True,
    )
    assert found.keep_until == NOON - 4 * ONE + SENSOR_GRACE
    # What the state file holds is written again an hour after the last time.
    assert found.checked == NOON - 4 * ONE


@ahead_or_right
def test_the_failing_part_is_told_ten_minutes_after_it_began(ahead: timedelta) -> None:
    now = NOON + ahead
    failing = Failing()
    failing.failed("the probe: its step", ValueError(), now - 4 * ONE)
    failing.clock_stepped(step_at(now, ahead))
    assert failing.next_told() == [NOON + 6 * ONE]
    assert failing.lasting(NOON + HOUR) == [], "it was asked once"
    failing.failed("the probe: its step", ValueError(), NOON + 5 * ONE)
    assert failing.lasting(NOON + 5 * ONE) == []
    failing.failed("the probe: its step", ValueError(), NOON + 6 * ONE)
    assert failing.lasting(NOON + 6 * ONE) == ["the probe: its step"]


@ahead_or_right
def test_the_airing_reminders_last_message_moves(ahead: timedelta) -> None:
    """The summer hints wait an hour after it (concept section 5.15)."""
    now = NOON + ahead
    airing = Airing(AiringConfig(), UTC)
    airing.sent_at = now - ONE
    airing.clock_stepped(step_at(now, ahead))
    assert airing.sent_at == NOON - ONE


def silent_window(now: datetime) -> Any:
    """A contact that was closed and fell silent, and one that fell silent while open."""
    pause = WindowPause(ONE, ONE, HOUR, ["binary_sensor.a", "binary_sensor.b"])
    pause.update("binary_sensor.a", Contact.CLOSED, now - 5 * ONE)
    pause.update("binary_sensor.a", Contact.SILENT, now - 5 * ONE)
    pause.update("binary_sensor.b", Contact.OPEN, now - 5 * ONE)
    pause.update("binary_sensor.b", Contact.SILENT, now - 5 * ONE)
    return pause


def remembering(now: datetime) -> Any:
    note = Leaving(LeavingConfig(), 30 * ONE, UTC)
    note.armed_from = now - 5 * ONE
    note.reminded = {"bath": now - 5 * ONE}
    return note


def reminding(now: datetime) -> Any:
    guest = GuestMode(GuestConfig("input_boolean.guests"), 30 * ONE, UTC)
    guest.reminded = now - 5 * ONE
    return guest


def seen(now: datetime) -> Any:
    return devices(now - 5 * ONE)[0]


def following(now: datetime) -> Any:
    return FullWarmup(reported=now - 5 * ONE, stored_report=now - 5 * ONE)


@pytest.mark.parametrize(
    ("made", "moments"),
    [
        (silent_window, lambda pause: [pause._contacts["binary_sensor.a"].closed_since]),
        (silent_window, lambda pause: [track.changed for track in pause._contacts.values()]),
        (remembering, lambda note: [note.armed_from, note.reminded["bath"]]),
        (reminding, lambda guest: [guest.reminded]),
        (seen, lambda found: list(found.recent.values())),
        (following, lambda full: [full.reported, full.stored_report]),
    ],
)
@ahead_or_right
def test_each_moment_kept_is_as_long_ago_as_before(
    made: Callable[[datetime], Any], moments: Callable[[Any], list[datetime]], ahead: timedelta
) -> None:
    part = made(NOON + ahead)
    assert set(moments(part)) == {NOON + ahead - 5 * ONE}
    part.clock_stepped(step_at(NOON + ahead, ahead))
    assert set(moments(part)) == {NOON - 5 * ONE}


@pytest.mark.parametrize("back", [timedelta(0), HOUR], ids=["forward", "back"])
def test_an_absence_on_the_way_is_counted_anew(back: timedelta) -> None:
    """In either direction: it was measured by the clock that was changed (section 5.21, Z5)."""
    way = OnOurWay()
    way.press(NOON - ONE, {}, ())
    assert way.run is not None
    way.run.gone["person.a"] = NOON
    way.clock_stepped(ClockStep(NOON, back, ONE))
    assert way.run.gone == {}


@ahead_or_right
def test_the_guess_goes_on_with_its_readings_and_its_opening(ahead: timedelta) -> None:
    """The fall is seen over the step, and the opening ends with the rise after it."""
    home = GuessHome(start=NOON + ahead)
    home.advance(30 * MIN)
    heard = {sensor.heard for track in home.guess.tracks.values() for sensor in track.sensors()}
    held = [len(track.held) for track in home.guess.tracks.values()]
    home.guess.clock_stepped(step_at(home.now, ahead))
    home.now -= ahead
    assert [len(track.held) for track in home.guess.tracks.values()] == held
    assert heard == {home.now + ahead}
    for track in home.guess.tracks.values():
        assert {sensor.heard for sensor in track.sensors()} == {home.now}
    # It is evaluated at the next look, not when the old clock's time has come.
    assert home.guess.next_deadline(home.now) == home.now + (0 * MIN if ahead else MIN)
    home.dew(5.0)
    home.advance(7 * MIN)
    track = home.guess.tracks["bathroom"]
    assert track.opening is not None
    assert track.opening.level == pytest.approx(10.0, abs=0.01), "from before the step"
    assert NOON < track.opening.start <= home.now
    told = len(home.messages)
    assert told
    # And the other way round: an opening of the time ahead.
    home.now += ahead
    home.guess.clock_stepped(step_at(home.now, timedelta(0)))
    home.evaluate()
    home.guess.clock_stepped(step_at(home.now, ahead))
    home.now -= ahead
    assert track.opening.start <= home.now
    home.dew(9.8)
    home.advance(10 * MIN)
    assert track.opening is None


@ahead_or_right
def test_the_running_day_begins_anew_only_when_it_lies_ahead(ahead: timedelta) -> None:
    now = NOON + ahead
    days = DayMeans(DayClock(timedelta(days=1), UTC), 0.5, now - 6 * HOUR)
    days.observe(now - 6 * HOUR, 10.0)
    days.advance(now)
    days.clock_stepped(step_at(now, ahead))
    assert (days.value is None) == (now.date() != NOON.date())
    days.observe(NOON, 10.0)
    same_day = now.date() == NOON.date()
    assert days.covered == (6 * 3600 if same_day else 0)
    assert days.day_start == NOON.replace(hour=0)
    [done] = days.advance(NOON + 12 * HOUR)
    assert (done.label, done.mean) == ("2026-01-20", 10.0)
    # What the clock that was ahead had counted of the same day is not counted twice.
    assert done.hours == pytest.approx((18 * HOUR - ahead) / HOUR if same_day else 12)


@ahead_or_right
def test_the_last_dry_air_message_holds_back_no_longer(ahead: timedelta) -> None:
    now = NOON + ahead
    dry = DryAir(DryAirConfig(), UTC, {"bath": RoomSpec("Bath", "sensor.h", True)}, now)
    dry.last = (now.date(), ("bath",))
    dry._sent_at = now - HOUR
    dry.clock_stepped(step_at(now, ahead))
    assert dry.last == (NOON.date(), ("bath",))
    assert dry._sent_at == NOON - HOUR
    assert dry.rooms["bath"].means.day_start <= NOON


@ahead_or_right
def test_a_comfort_start_of_the_time_ahead_holds_no_pre_heat_off(ahead: timedelta) -> None:
    now = NOON + ahead
    setup = RoomSetup("Bath", Basis.ROOM_SENSOR, True, ("a",), False)
    preheat = Preheat(PreheatConfig(), UTC, 5 * ONE)
    preheat.configure(PreheatConfig(), {"bath": setup})
    found = preheat.rooms["bath"]
    found.held_for = found.held_back = now + HOUR
    found.window_at = now - 10 * ONE
    preheat.clock_stepped(step_at(now, ahead))
    near = ahead + HOUR <= PreheatConfig().max_lead
    assert found.held_for == found.held_back == (now + HOUR if near else None)
    assert found.window_at == NOON - 10 * ONE


@ahead_or_right
def test_since_when_nobody_is_home_moves(ahead: timedelta) -> None:
    now = NOON + ahead
    away = AwayTracker(30 * ONE)
    away.update(False, now - 20 * ONE)
    step_at(now, ahead).starts(away, "nobody_home_since")
    assert away.occupied(NOON + 9 * ONE)
    assert not away.occupied(NOON + 10 * ONE)


@ahead_or_right
def test_what_was_set_after_the_step_stays(ahead: timedelta) -> None:
    """Between the step and the check a moment may already be one of the right clock."""
    step = step_at(NOON + ahead, ahead)
    for name, moment in (("start", NOON - 30 * SEC), ("start", NOON), ("end", NOON + 2 * SEC)):
        assert getattr(step, name)(moment) == moment
    # What may be long over cannot be told from it: it comes early, never late.
    assert step.due(NOON + 2 * SEC) == NOON + 2 * SEC - ahead
    assert step.due(None) is None
    # Unless it is known how long it lasts: then its beginning tells.
    for begun in (NOON - 30 * SEC, NOON):
        assert step.until(begun + HOUR, HOUR) == begun + HOUR
    assert step.until(NOON + ahead - 2 * ONE, HOUR) == NOON - 2 * ONE
    assert step.until(None, HOUR) is None
    assert step.end(None) is None
    assert step.start(None) is None


@ahead_or_right
def test_a_reminder_after_the_step_tells_the_true_time_open(ahead: timedelta) -> None:
    now = NOON + ahead
    found, _due = reminder(now)
    found.clock_stepped(step_at(now, ahead))
    [message] = found.step(NOON + 15 * ONE, Conditions())
    assert "for 20 minutes" in str(message.message)
