"""The full target of a warm-up (concept section 5.13, work package 108) in Home Assistant, with
fake thermostats: what is sent and shown, what ends it, a restart, and what the pre-heat notes."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant

from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from custom_components.cave_heating.logic import Decision, Preset, Reason
from custom_components.cave_heating.room_features import correction_warms
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config
from tests.cave_heating.test_correction_ha import (
    LIVING,
    MIN,
    SEC,
    SENSOR,
    TRV,
    attributes,
    begin,
    diagnostics,
    living,
    steps,
    targets,
)

SCHEDULE = "schedule.living_room"
WINDOW = "binary_sensor.wohnzimmer_fenster"


async def full(
    home: FakeHome, freezer: FrozenDateTimeFactory, reading: float = 19.0, **fields: Any
) -> FakeThermostat:
    """A room 2 K below its target of 21 °C, with ``full_warmup``, that a
    correction of 0 K held the day before: at most 3 K more are sent."""
    trv = await begin(home, freezer, reading, full_warmup=True, **fields)
    remember(home)
    home.set(SENSOR, str(reading), unit_of_measurement="°C")
    await home.advance(freezer, MIN)
    return trv


def remember(home: FakeHome, held: float = 0.0) -> None:
    """The living room's correction held it with ``held`` the day before."""
    home.runtime().rooms["living_room"].correction.full.held = held


async def test_a_cold_room_is_sent_one_command_and_shows_its_own_target(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The costs and the insights count what the room shows: its target, not the one sent."""
    trv = await full(home, freezer)
    assert targets(trv) == [24.0]
    await steps(home, freezer, 4)
    assert targets(trv) == [24.0]
    shown = attributes(home)
    assert (shown["temperature"], shown["reason"]) == (21.0, "comfort")
    assert shown["override_until"] is None
    assert (shown["sensor_correction"], shown["sensor_correction_state"]) == (3.0, "full")
    assert home.runtime().rooms["living_room"].decision.target == 21.0
    await steps(home, freezer, 1, reading=20.8)
    assert targets(trv)[1:] == [23.0]  # what the correction found meanwhile, by its own steps
    assert attributes(home)["sensor_correction_state"] == "holding"


async def test_a_room_with_the_correction_alone_has_nothing_of_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 4)
    assert targets(trv) == [21.5, 22.0, 22.5, 23.0]
    assert home.runtime().rooms["living_room"].correction.full is None
    stored = home.runtime()._serialize()["rooms"]["living_room"]["sensor_correction"]
    assert set(stored) == {"offset", "hand_until", "checked", "before_setback"}


async def test_a_room_sensor_that_falls_silent_ends_it_by_itself(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """Nothing happens in the home for half an hour: the controller's own timer ends it."""
    trv = await full(home, freezer)
    home.set(SENSOR, "19.0", unit_of_measurement="°C")
    # Without its steps nothing but the deadline of the last report wakes the controller.
    home.runtime().rooms["living_room"].correction.interval = timedelta(hours=2)
    await home.advance(freezer, 29 * MIN)
    assert targets(trv)[-1] == 24.0
    await home.advance(freezer, 2 * MIN)
    assert targets(trv)[-1] < 24.0
    assert attributes(home)["sensor_correction_state"] != "full"


async def test_a_dial_turned_all_the_way_ends_it_and_the_target_sent_is_no_turn(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await full(home, freezer)
    await steps(home, freezer, 1)  # it reports the 24 °C it was sent, which is nobody's change
    assert attributes(home)["reason"] == "comfort"
    trv.turn_dial(28.0)
    await home.advance(freezer, 2 * MIN)
    await steps(home, freezer, 2)
    assert attributes(home)["reason"] == "override"
    assert attributes(home)["temperature"] == 28.0
    assert attributes(home)["sensor_correction_state"] == "hand"
    assert targets(trv) == [24.0]


async def test_eco_from_the_app_ends_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """How a person stops it: a preset or a temperature of their own."""
    trv = await full(home, freezer)
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": LIVING, "temperature": 21.0}, blocking=True
    )
    await home.advance(freezer, 3 * SEC)
    assert attributes(home)["reason"] == "override"
    assert targets(trv)[-1] == 21.0


async def test_an_open_window_ends_it_and_it_goes_on_afterwards(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    home.set(WINDOW, "off")
    trv = await full(home, freezer, windows=WINDOW)
    home.set(WINDOW, "on")
    await home.advance(freezer, 2 * MIN)  # window_open_delay
    await steps(home, freezer, 1, reading=17.0)
    assert trv.state == "off"
    assert attributes(home)["sensor_correction_state"] == "holding"
    home.set(WINDOW, "off")
    await home.advance(freezer, 5 * MIN)
    assert (trv.state, trv.target_temperature) == ("heat", 24.0)


async def test_a_restart_in_it_sends_nothing(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    trv = await full(home, freezer)
    await steps(home, freezer, 1)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    stored = hass_storage[STORAGE_KEY]["data"]["rooms"]["living_room"]["sensor_correction"]
    assert stored["offset"] < 3.0
    assert stored["full_warmup"]["full_report"] is not None
    assert stored["full_warmup"]["identity"] == [SENSOR, TRV]
    home.set(SENSOR, "unknown")
    await home.advance(freezer, 2 * MIN)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.advance(freezer, 5 * MIN)
    assert targets(trv) == [24.0]
    assert attributes(home)["sensor_correction_state"] == "full"
    # The sensor stays away: half an hour after its last report it is over.
    await home.advance(freezer, 26 * MIN)
    assert targets(trv)[-1] < 24.0


async def test_a_start_with_the_wrong_row_does_not_end_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """While Home Assistant starts, the schedule may still say eco: nothing is sent then, and
    the full target stands still. At 20.5 °C one goes on, but none would begin."""
    home.set(SCHEDULE, "on")
    trv = await full(home, freezer, schedule=SCHEDULE)
    await steps(home, freezer, 1, reading=20.5)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.set_state(CoreState.not_running)
    home.set(SCHEDULE, "off")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.advance(freezer, MIN)
    assert attributes(home)["reason"] == "eco"
    home.set(SCHEDULE, "on")
    await home.advance(freezer, MIN)
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await home.advance(freezer, MIN)
    assert attributes(home)["sensor_correction_state"] == "full"
    assert targets(trv) == [24.0]


async def test_a_reload_that_turns_it_off_goes_on_with_the_correction(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await full(home, freezer)
    await steps(home, freezer, 2)
    await home.reload(config(living(sensor_correction=True)))
    await home.advance(freezer, 3 * SEC)
    offset = home.runtime().rooms["living_room"].correction.offset
    assert 0 < offset < 3.0
    assert targets(trv)[-1] == 21.0 + offset
    stored = home.runtime()._serialize()["rooms"]["living_room"]["sensor_correction"]
    assert "full_warmup" not in stored
    assert diagnostics(home)["full_warmup"] is None


async def test_a_reload_with_another_thermostat_forgets_what_held_the_room(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await full(home, freezer, reading=21.0)
    await steps(home, freezer, 4, reading=21.0)
    assert diagnostics(home)["full_warmup"]["held"] == 0.0
    other = "climate.wohnzimmer_tuer"
    await home.thermostat(other, target=21.0, current=21.0, min_temp=8.0, max_temp=28.0)
    changed = living(sensor_correction=True, full_warmup=True)
    changed["trvs"] = [{"entity": TRV}, {"entity": other}]
    await home.reload(config(changed))
    assert diagnostics(home)["full_warmup"]["held"] is None


@pytest.mark.parametrize("on", [True, False])
async def test_the_pre_heat_notes_the_warm_ups_it_ran_in(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, on: bool
) -> None:
    home.set(SCHEDULE, "off")
    trv = await home.thermostat(TRV, target=17.0, current=17.0, min_temp=8.0, max_temp=28.0)
    home.set(SENSOR, "18.0", unit_of_measurement="°C")
    fields = {"sensor_correction": True, "full_warmup": on, "schedule": SCHEDULE}
    await home.start(config(living(**fields), preheat={}))
    if on:
        remember(home)
    await steps(home, freezer, 2, reading=18.0)
    assert 24.0 not in targets(trv)  # eco is not a warm-up
    home.set(SCHEDULE, "on")
    await steps(home, freezer, 1, reading=18.0)
    running = home.runtime().preheat.rooms["living_room"].running
    assert running is not None
    assert running.full is on
    assert (targets(trv)[-1] == 24.0) is on


async def test_a_warm_up_in_which_it_begins_later_is_noted_too(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    home.set(SCHEDULE, "off")
    await home.thermostat(TRV, target=17.0, current=17.0, min_temp=8.0, max_temp=28.0)
    home.set(SENSOR, "18.0", unit_of_measurement="°C")
    fields = {"sensor_correction": True, "full_warmup": True, "schedule": SCHEDULE}
    await home.start(config(living(**fields), preheat={}))
    home.set(SCHEDULE, "on")
    await steps(home, freezer, 1, reading=18.0)
    running = home.runtime().preheat.rooms["living_room"].running
    assert running is not None
    assert not running.full
    remember(home)
    await steps(home, freezer, 1, reading=18.0)
    assert home.runtime().preheat.rooms["living_room"].running is running
    assert running.full


WARMS = {Reason.COMFORT, Reason.WARMUP, Reason.PREHEAT, Reason.BOOST}
LOWER = {Reason.ECO, Reason.AWAY, Reason.HOLIDAY, Reason.MOULD}


@pytest.mark.parametrize("reason", list(Reason))
def test_which_rows_warm_a_room(reason: Reason) -> None:
    """Every other row, such as an override, neither warms a room nor lowers it."""
    heating = Decision(target=21.0, preset=Preset.NONE, reason=reason, heating=True)
    expected = True if reason in WARMS else False if reason in LOWER else None
    assert correction_warms(heating) is expected
    off = Decision(target=21.0, preset=Preset.NONE, reason=reason, heating=False)
    assert correction_warms(off) is None
