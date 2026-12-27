"""The room-sensor correction of concept section 5.13 in Home Assistant, with fake thermostats:
what is sent, what the room shows, a change at the dial, a stale sensor, a restart, the holds,
and a home that does not ask for it."""

from __future__ import annotations

import dataclasses
from datetime import datetime, timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant

from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from custom_components.cave_heating.correction import Correction, Hold
from custom_components.cave_heating.logic import Decision, Preset, Reason
from custom_components.cave_heating.room_features import correction_setback
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room

SEC = timedelta(seconds=1)
MIN = timedelta(minutes=1)
STEP = timedelta(minutes=15)
LIVING = "climate.cave_living_room"
TRV = "climate.wohnzimmer_heizung"
SENSOR = "sensor.wohnzimmer_temperature"


def targets(trv: FakeThermostat) -> list[float]:
    """Every target the thermostat was sent, in order."""
    return [data["temperature"] for _name, data in trv.commands if "temperature" in data]


def living(**fields: Any) -> dict[str, Any]:
    """The living room with one thermostat, its room sensor and ``fields``."""
    return room("living_room", TRV, temperature_sensor=SENSOR, **fields)


async def begin(
    home: FakeHome, freezer: FrozenDateTimeFactory, reading: float = 19.0, **fields: Any
) -> FakeThermostat:
    """The thermostat at the comfort temperature, the room sensor at ``reading``, the heating
    started with the correction (unless ``fields`` say otherwise)."""
    trv = await home.thermostat(TRV, target=21.0, current=22.0, min_temp=8.0, max_temp=28.0)
    home.set(SENSOR, str(reading), unit_of_measurement="°C")
    await home.start(config(living(**({"sensor_correction": True} | fields))))
    await home.advance(freezer, 3 * SEC)
    return trv


async def steps(
    home: FakeHome, freezer: FrozenDateTimeFactory, count: int, reading: float = 19.0
) -> None:
    """``count`` intervals, the room sensor reporting ``reading`` each minute."""
    for _ in range(count * 15):
        home.set(SENSOR, str(reading), unit_of_measurement="°C")
        await home.advance(freezer, MIN)


def attributes(home: FakeHome) -> dict[str, Any]:
    return dict(home.state(LIVING).attributes)


def diagnostics(home: FakeHome) -> dict[str, Any]:
    """The living room's correction in the diagnostics download."""
    result: dict[str, Any] = home.runtime().diagnostics()["rooms"]["living_room"][
        "sensor_correction"
    ]
    return result


async def test_a_home_that_does_not_ask_for_it_sends_the_room_target(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer, sensor_correction=False)
    await steps(home, freezer, 8)
    assert targets(trv) == []
    assert trv.state == "heat"
    assert "sensor_correction" not in attributes(home)
    assert "sensor_correction_state" not in attributes(home)
    stored = home.runtime()._serialize()["rooms"]["living_room"]
    assert "sensor_correction" not in stored
    assert home.runtime().diagnostics()["rooms"]["living_room"]["sensor_correction"] is None


async def test_a_cold_room_gets_a_higher_target_sent_and_shows_its_own(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    assert targets(trv) == []
    assert attributes(home)["sensor_correction"] == 0.0
    await steps(home, freezer, 4)
    assert targets(trv) == [21.5, 22.0, 22.5, 23.0]
    shown = attributes(home)
    # The room's own target is what the entity shows and the costs count.
    assert shown["temperature"] == 21.0
    assert shown["reason"] == "comfort"
    assert shown["override_until"] is None
    assert shown["sensor_correction"] == 2.0
    assert shown["sensor_correction_state"] == "active"
    assert home.state("binary_sensor.cave_living_room_problem").state == "off"
    room_diagnostics = home.runtime().diagnostics()["rooms"]["living_room"]
    assert room_diagnostics["sensor_correction"]["applied"] == 2.0
    assert room_diagnostics["sensor_correction"]["offset"] == 2.0
    # Up to its maximum, and no further.
    await steps(home, freezer, 4)
    assert targets(trv)[-1] == 24.0
    assert attributes(home)["sensor_correction"] == 3.0


async def test_the_maximum_is_the_rooms_key(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer, reading=17.0, sensor_correction_max=1.0)
    await steps(home, freezer, 4, reading=17.0)
    assert targets(trv) == [21.5, 22.0]


async def test_the_corrected_target_reported_back_is_never_a_hand_change(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """A slow thermostat reports each corrected target minutes later: no override arises, and
    no command is sent twice."""
    trv = await begin(home, freezer)
    trv.delay = timedelta(minutes=4)
    await steps(home, freezer, 3)
    await home.advance(freezer, 5 * MIN)
    assert targets(trv) == [21.5, 22.0, 22.5]
    assert trv.target_temperature == 22.5
    assert attributes(home)["reason"] == "comfort"
    assert attributes(home)["override_until"] is None


async def test_a_dial_turned_all_the_way_wins_and_the_correction_starts_again_after_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """Turned within its range, a dial counts from what it showed (``test_dial_ha.py``)."""
    trv = await begin(home, freezer)
    await steps(home, freezer, 3)
    assert targets(trv)[-1] == 22.5
    sent = len(trv.commands)
    trv.turn_dial(28.0)
    await home.advance(freezer, MIN)
    shown = attributes(home)
    assert shown["reason"] == "override"
    assert shown["temperature"] == 28.0
    assert shown["sensor_correction"] == 0.0
    assert shown["sensor_correction_state"] == "hand"
    # The thermostat keeps what was set at it, for as long as the override lasts.
    await steps(home, freezer, 4)
    assert len(trv.commands) == sent
    assert trv.target_temperature == 28.0
    assert home.runtime().rooms["living_room"].correction.offset == 0.0
    # The override ends: the room's target again, and the correction from zero.
    await hass.services.async_call(DOMAIN, "resume_schedule", {"entity_id": LIVING}, blocking=True)
    await home.advance(freezer, 3 * SEC)
    assert targets(trv)[sent:] == [21.0]
    await steps(home, freezer, 2)
    assert targets(trv)[sent:] == [21.0, 21.5, 22.0]


async def test_a_temperature_set_in_the_app_keeps_the_correction(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 2)
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": LIVING, "temperature": 22.0}, blocking=True
    )
    await home.advance(freezer, 3 * SEC)
    assert targets(trv)[-1] == 23.0
    assert attributes(home)["sensor_correction_state"] in ("active", "holding")


async def test_a_silent_room_sensor_holds_it_and_a_stale_one_drops_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 4)
    assert targets(trv)[-1] == 23.0
    # Silent from now: its reading may be frozen, so after two intervals the correction holds,
    # though the reading stays fresh (and cold) for three hours.
    await home.advance(freezer, 35 * MIN)
    held = targets(trv)[-1]
    assert attributes(home)["sensor_correction_state"] == "holding"
    assert diagnostics(home)["holding"] == "quiet"
    await home.advance(freezer, timedelta(hours=3) - 40 * MIN)
    assert targets(trv)[-1] == held
    assert attributes(home)["sensor_correction_state"] == "holding"
    # Stale: the room's target is sent at once.
    await home.advance(freezer, 6 * MIN)
    assert targets(trv)[-1] == 21.0
    assert attributes(home)["sensor_correction"] == 0.0
    assert attributes(home)["sensor_correction_state"] == "no_sensor"
    # Back: it starts again from zero.
    await steps(home, freezer, 2)
    assert targets(trv)[-2:] == [21.0, 21.5]


async def test_a_quiet_room_sensor_that_reports_again_lets_it_move(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 2)
    assert targets(trv)[-1] == 22.0
    await home.advance(freezer, 50 * MIN)
    assert diagnostics(home)["holding"] == "quiet"
    held = home.runtime().rooms["living_room"].correction.offset
    # The same reading again is a report: the correction moves at its next step.
    await steps(home, freezer, 2)
    assert home.runtime().rooms["living_room"].correction.offset > held
    assert diagnostics(home)["holding"] is None


async def test_an_unavailable_room_sensor_keeps_it_for_the_grace_then_drops_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 2)
    sent = len(trv.commands)
    home.set(SENSOR, "unavailable")
    await home.settle()
    await home.advance(freezer, 3 * SEC)
    # Within the grace nothing is sent, and the correction is held as it is.
    await home.advance(freezer, 27 * MIN)
    assert len(trv.commands) == sent
    assert attributes(home)["sensor_correction"] == 1.0
    assert attributes(home)["sensor_correction_state"] == "holding"
    assert diagnostics(home)["holding"] == "quiet"
    # Thirty minutes after the room sensor last reported it drops to zero.
    await home.advance(freezer, 3 * MIN)
    assert targets(trv)[sent:] == [21.0]
    assert attributes(home)["sensor_correction_state"] == "no_sensor"


async def test_a_room_sensor_back_within_the_grace_goes_on(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 2)
    sent = len(trv.commands)
    home.set(SENSOR, "unavailable")
    await home.settle()
    await home.advance(freezer, 20 * MIN)
    await steps(home, freezer, 1)
    assert len(trv.commands) > sent
    assert targets(trv)[sent:] == [22.5]
    assert attributes(home)["sensor_correction_state"] == "active"


async def test_a_restart_keeps_it(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 4)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    stored = hass_storage[STORAGE_KEY]["data"]["rooms"]["living_room"]["sensor_correction"]
    assert stored["offset"] == 2.0
    sent = len(trv.commands)
    # The room sensor has not reported yet after the restart.
    home.set(SENSOR, "unknown")
    await home.advance(freezer, 2 * MIN)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.advance(freezer, MIN)
    assert len(trv.commands) == sent
    assert attributes(home)["sensor_correction"] == 2.0
    assert attributes(home)["sensor_correction_state"] == "holding"
    await steps(home, freezer, 2)
    assert targets(trv)[sent:] == [23.5]


async def test_a_restart_after_a_long_time_starts_from_zero(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 4)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(timedelta(hours=4))
    home.set(SENSOR, "19.0", unit_of_measurement="°C")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.advance(freezer, 3 * SEC)
    assert targets(trv)[-1] == 21.0
    assert attributes(home)["sensor_correction"] == 0.0


async def test_radiators_off_and_a_hold_keep_it_as_it_is(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 2)
    assert targets(trv)[-1] == 22.0
    await hass.services.async_call(
        "climate", "set_hvac_mode", {"entity_id": LIVING, "hvac_mode": "off"}, blocking=True
    )
    await steps(home, freezer, 4, reading=16.0)
    assert attributes(home)["sensor_correction_state"] == "holding"
    assert home.runtime().rooms["living_room"].correction.offset == 1.0
    await hass.services.async_call(
        "climate", "set_hvac_mode", {"entity_id": LIVING, "hvac_mode": "heat"}, blocking=True
    )
    await home.advance(freezer, 3 * SEC)
    assert trv.commands[-1] == ("set_temperature", {"temperature": 22.0, "hvac_mode": "heat"})
    await hass.services.async_call(
        DOMAIN, "hold", {"entity_id": TRV, "duration": "01:00:00"}, blocking=True
    )
    await steps(home, freezer, 3)
    assert home.runtime().rooms["living_room"].correction.offset == 1.0
    assert home.runtime().diagnostics()["rooms"]["living_room"]["sensor_correction"]["holding"] == (
        "thermostats"
    )


async def test_a_boost_and_away_keep_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 2)
    await hass.services.async_call(DOMAIN, "boost", {"entity_id": LIVING}, blocking=True)
    await home.advance(freezer, 3 * SEC)
    assert targets(trv)[-1] == 26.0
    await steps(home, freezer, 1)
    assert home.runtime().rooms["living_room"].correction.offset == 1.0
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.cave_home_mode", "option": "away"},
        blocking=True,
    )
    await steps(home, freezer, 3, reading=21.0)
    assert home.runtime().rooms["living_room"].correction.offset == 1.0
    assert targets(trv)[-1] == 17.0


async def test_a_reload_that_turns_it_off_sends_the_room_target(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 2)
    await home.reload(config(living()))
    await home.advance(freezer, 3 * SEC)
    assert targets(trv)[-1] == 21.0
    assert "sensor_correction" not in attributes(home)


async def test_a_boost_holds_it_for_as_long_as_it_lasts(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer, boost_duration="02:00:00")
    await steps(home, freezer, 2)
    await hass.services.async_call(DOMAIN, "boost", {"entity_id": LIVING}, blocking=True)
    await steps(home, freezer, 4)
    assert targets(trv)[-1] == 26.0
    assert home.runtime().rooms["living_room"].correction.offset == 1.0
    assert diagnostics(home)["holding"] == "boost"


async def set_mode(hass: HomeAssistant, option: str) -> None:
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.cave_home_mode", "option": option},
        blocking=True,
    )


async def test_away_it_shrinks_before_the_valve_opens_and_the_return_takes_it_up_again(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 4)
    assert targets(trv)[-1] == 23.0
    await set_mode(hass, "away")
    await steps(home, freezer, 2, reading=19.0)
    # 16 °C and the 2 K learnt: the thermostat reads 22, its valve is shut.
    assert targets(trv)[-1] == 18.0
    assert diagnostics(home)["holding"] == "closed"
    trv.report(current=18.2)
    await steps(home, freezer, 4, reading=18.9)
    assert targets(trv)[-2:] == [18.0, 17.5]
    assert diagnostics(home)["holding"] == "closed"  # shut again at 17.5
    assert diagnostics(home)["before_setback"] == 2.0

    # A restart meanwhile, as after an update at night, keeps both.
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    stored = hass_storage[STORAGE_KEY]["data"]["rooms"]["living_room"]["sensor_correction"]
    assert (stored["offset"], stored["before_setback"]) == (1.5, 2.0)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.advance(freezer, MIN)
    assert targets(trv)[-1] == 17.5

    await set_mode(hass, "auto")
    await home.advance(freezer, 3 * SEC)
    assert targets(trv)[-1] == 23.0  # the comfort temperature and what was learnt, at once
    assert diagnostics(home)["before_setback"] is None


async def test_away_a_room_below_the_away_temperature_gets_more(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 2)
    await set_mode(hass, "away")
    await steps(home, freezer, 4, reading=14.0)
    assert targets(trv)[-1] > 17.0
    assert diagnostics(home)["before_setback"] == 1.0


@pytest.mark.parametrize("first", ["away", "mould"])
async def test_the_mould_protection_while_away_keeps_what_was_learnt(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
    first: str,
) -> None:
    """The protection raises the away temperature of 16 to 18, from the leaving on or later."""
    trv = await begin(home, freezer)
    await steps(home, freezer, 4)
    assert targets(trv)[-1] == 23.0
    runtime = home.runtime()
    if first == "away":
        await set_mode(hass, "away")
        await steps(home, freezer, 1)
    monkeypatch.setattr(runtime, "_mould_floor", lambda room, now: 18.0)
    await set_mode(hass, "away")
    trv.report(current=19.0)
    await steps(home, freezer, 6)
    assert attributes(home)["reason"] == "mould"
    assert diagnostics(home)["before_setback"] == 2.0
    assert diagnostics(home)["offset"] < 2.0
    await set_mode(hass, "auto")
    await home.advance(freezer, 3 * SEC)
    assert targets(trv)[-1] == 23.0


async def test_a_boost_while_away_is_sent_with_what_was_learnt(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 4)
    await set_mode(hass, "away")
    trv.report(current=18.0)
    await steps(home, freezer, 5)
    assert diagnostics(home)["offset"] < 2.0
    await hass.services.async_call(DOMAIN, "boost", {"entity_id": LIVING}, blocking=True)
    await home.advance(freezer, 3 * SEC)
    assert targets(trv)[-1] == 27.0
    await steps(home, freezer, 3)  # the boost is over, the home still away
    assert attributes(home)["reason"] == "away"
    assert diagnostics(home)["before_setback"] == 2.0


async def test_a_reload_while_away_bounds_what_is_remembered(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await begin(home, freezer)
    await steps(home, freezer, 4)
    await set_mode(hass, "away")
    await steps(home, freezer, 1)
    await home.reload(config(living(sensor_correction=True, sensor_correction_max=1.0)))
    await home.advance(freezer, 3 * SEC)
    assert diagnostics(home)["before_setback"] == 1.0


@pytest.mark.parametrize(
    ("reason", "preset", "setback"),
    [
        (Reason.AWAY, Preset.AWAY, True),
        (Reason.HOLIDAY, Preset.AWAY, True),
        (Reason.MOULD, Preset.AWAY, True),  # it raises away or the holiday
        (Reason.MOULD, Preset.ECO, False),
        (Reason.MOULD, Preset.COMFORT, False),  # the warm-up
        (Reason.WARMUP, Preset.COMFORT, False),
        (Reason.BOOST, Preset.BOOST, False),
        (Reason.OVERRIDE, Preset.NONE, False),
        (Reason.PREHEAT, Preset.COMFORT, False),
        (Reason.COMFORT, Preset.COMFORT, False),
        (Reason.ECO, Preset.ECO, False),
        (Reason.SUMMER, Preset.AWAY, None),
        (Reason.ROOM_OFF, Preset.AWAY, None),
        (Reason.WINDOW, Preset.AWAY, None),
    ],
)
def test_which_rows_set_a_room_back(reason: Reason, preset: Preset, setback: bool | None) -> None:
    heating = setback is not None
    decision = Decision(target=16.0, preset=preset, reason=reason, heating=heating)
    assert correction_setback(decision) is setback


def test_every_row_of_the_decision_table_is_judged() -> None:
    assert len(Reason) == 12, "a new reason: does it begin, end or not touch a setback?"


@pytest.mark.parametrize(
    ("reason", "hold", "offset"),
    [(Reason.WARMUP, None, 3.0), (Reason.PREHEAT, "preheat", 1.0)],
)
async def test_a_preheat_holds_it_and_a_holidays_warmup_does_not(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
    reason: Reason,
    hold: str | None,
    offset: float,
) -> None:
    """The room's decision row is the one these set; its target stays the same here, so that
    only the row could hold the correction."""
    await begin(home, freezer)
    await steps(home, freezer, 2)
    runtime = home.runtime()
    decide = runtime._decide

    def decided(room_runtime: Any, now: datetime, away: bool) -> Decision:
        return dataclasses.replace(decide(room_runtime, now, away), reason=reason)

    monkeypatch.setattr(runtime, "_decide", decided)
    await steps(home, freezer, 4)
    assert runtime.rooms["living_room"].correction.offset == offset
    assert diagnostics(home)["holding"] == hold


async def test_shut_valves_in_a_warm_room_hold_it_until_a_thermostat_reads_below(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The thermostat reads 22.0 with 21.0 set: its valve is shut, and lowering the target
    would wind the correction down for nothing."""
    trv = await begin(home, freezer, reading=23.0)
    await steps(home, freezer, 3, reading=23.0)
    assert targets(trv) == []
    assert diagnostics(home)["holding"] == "closed"
    trv.report(current=21.4)
    await steps(home, freezer, 1, reading=23.0)
    assert targets(trv) == [20.5]


async def test_one_thermostat_still_heating_lets_it_move_down(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    other = "climate.wohnzimmer_heizung_2"
    trv = await home.thermostat(TRV, target=21.0, current=22.0, min_temp=8.0, max_temp=28.0)
    second = await home.thermostat(other, target=21.0, current=21.0, min_temp=8.0, max_temp=28.0)
    home.set(SENSOR, "23.0", unit_of_measurement="°C")
    await home.start(
        config(room("living_room", TRV, other, temperature_sensor=SENSOR, sensor_correction=True))
    )
    await home.advance(freezer, 3 * SEC)
    await steps(home, freezer, 2, reading=23.0)
    assert targets(trv) == [20.5]
    assert targets(second) == [20.5]


async def test_a_restart_during_a_dial_override_keeps_it_at_zero(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 3)
    trv.turn_dial(28.0)
    await home.advance(freezer, MIN)
    assert attributes(home)["sensor_correction_state"] == "hand"
    sent = len(trv.commands)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    stored = hass_storage[STORAGE_KEY]["data"]["rooms"]["living_room"]["sensor_correction"]
    assert stored["hand_until"] is not None
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.advance(freezer, MIN)
    assert attributes(home)["sensor_correction_state"] == "hand"
    await steps(home, freezer, 2)
    assert len(trv.commands) == sent
    assert trv.target_temperature == 28.0
    assert attributes(home)["sensor_correction_state"] == "hand"


async def test_a_dial_override_cut_at_a_restart_keeps_it_at_zero_until_its_new_end(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """Issue #188 and the review of #190: an override turned at the dial, stored by a clock
    three days ahead, is cut to end ``override_max`` (6 hours) from the restart; the correction
    stays at zero and gives way to it until that end (concept section 5.13)."""
    trv = await begin(home, freezer)
    await steps(home, freezer, 3)
    trv.turn_dial(28.0)
    await home.advance(freezer, MIN)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    room = hass_storage[STORAGE_KEY]["data"]["rooms"]["living_room"]
    ahead = (home.now() + timedelta(days=3)).isoformat()
    assert room["hand"]["until"] == room["sensor_correction"]["hand_until"]
    room["hand"]["until"] = room["sensor_correction"]["hand_until"] = ahead
    sent = len(trv.commands)
    assert await hass.config_entries.async_setup(entry.entry_id)
    end = home.now() + timedelta(hours=6)
    await home.advance(freezer, MIN)
    living_room = home.runtime().rooms["living_room"]
    assert living_room.state.hand is not None
    assert living_room.state.hand.until == end, "the override is cut, not dropped"
    assert living_room.correction is not None
    assert living_room.correction.hand_until == end
    assert attributes(home)["sensor_correction_state"] == "hand"
    await steps(home, freezer, 2)
    assert len(trv.commands) == sent, "nothing sent: the dial's target stays"
    assert trv.target_temperature == 28.0
    assert attributes(home)["sensor_correction"] == 0.0
    assert attributes(home)["sensor_correction_state"] == "hand"


async def test_a_temperature_set_in_the_app_after_a_turned_dial_starts_it_again(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 3)
    trv.turn_dial(28.0)
    await home.advance(freezer, MIN)
    assert attributes(home)["sensor_correction_state"] == "hand"
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": LIVING, "temperature": 22.5}, blocking=True
    )
    await home.advance(freezer, 3 * SEC)
    assert targets(trv)[-1] == 22.5
    assert attributes(home)["sensor_correction_state"] != "hand"
    await steps(home, freezer, 2)
    assert targets(trv)[-1] == 23.5


async def test_a_reload_that_keeps_it_keeps_its_size(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 4)
    sent = len(trv.commands)
    await home.reload(config(living(sensor_correction=True)))
    assert attributes(home)["sensor_correction"] == 2.0
    await home.advance(freezer, 3 * SEC)
    assert len(trv.commands) == sent
    assert attributes(home)["sensor_correction"] == 2.0
    assert home.runtime().rooms["living_room"].correction.offset == 2.0


async def test_a_reload_with_another_room_sensor_starts_it_from_zero(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 4)
    other = "sensor.wohnzimmer_temperature_2"
    home.set(other, "19.0", unit_of_measurement="°C")
    await home.reload(
        config(room("living_room", TRV, temperature_sensor=other, sensor_correction=True))
    )
    await home.advance(freezer, 3 * SEC)
    assert targets(trv)[-1] == 21.0
    assert home.runtime().rooms["living_room"].correction.offset == 0.0


async def test_a_reload_with_a_smaller_maximum_cuts_it_back(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 4)
    await home.reload(config(living(sensor_correction=True, sensor_correction_max=1.0)))
    await home.advance(freezer, 3 * SEC)
    assert targets(trv)[-1] == 22.0
    assert home.runtime().rooms["living_room"].correction.offset == 1.0


async def test_a_failing_correction_is_logged_once_and_the_heating_goes_on(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    trv = await begin(home, freezer)

    def broken(*_args: Any, **_kwargs: Any) -> float:
        raise RuntimeError("broken")

    monkeypatch.setattr(Correction, "update", broken)
    await steps(home, freezer, 2)
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": LIVING, "temperature": 22.0}, blocking=True
    )
    await home.advance(freezer, 3 * SEC)
    assert targets(trv) == [22.0]
    assert caplog.text.count("The sensor correction of living_room failed") == 1


async def test_a_failure_in_mid_run_sends_the_rooms_target_and_shows_it(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """With an offset applied: the room's own target is sent, not the last corrected one, and
    the room says the correction failed. Back, it goes on; a second failure is logged again."""
    trv = await begin(home, freezer)
    await steps(home, freezer, 2)
    assert targets(trv)[-1] == 22.0
    working = Correction.update

    def broken(*_args: Any, **_kwargs: Any) -> float:
        raise RuntimeError("broken")

    monkeypatch.setattr(Correction, "update", broken)
    await steps(home, freezer, 1)
    assert targets(trv)[-1] == 21.0
    shown = attributes(home)
    assert shown["sensor_correction"] == 0.0
    assert shown["sensor_correction_state"] == "failed"
    assert diagnostics(home)["failed"] is True
    assert diagnostics(home)["applied"] == 0.0
    assert caplog.text.count("The sensor correction of living_room failed") == 1
    monkeypatch.setattr(Correction, "update", working)
    await steps(home, freezer, 1)
    # It goes on from where it was: the step that fell due meanwhile comes at once.
    assert targets(trv)[-2:] == [21.0, 22.5]
    assert attributes(home)["sensor_correction_state"] == "active"
    assert diagnostics(home)["failed"] is False
    monkeypatch.setattr(Correction, "update", broken)
    await steps(home, freezer, 1)
    assert attributes(home)["sensor_correction_state"] == "failed"
    assert caplog.text.count("The sensor correction of living_room failed") == 2


async def test_a_room_sensor_long_silent_and_then_unavailable_drops_it_at_once(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The grace counts from the room sensor's last report, not from the last evaluation."""
    trv = await begin(home, freezer)
    await steps(home, freezer, 4)
    assert targets(trv)[-1] == 23.0
    await home.advance(freezer, timedelta(hours=2, minutes=50))
    assert targets(trv)[-1] == 23.5
    assert diagnostics(home)["holding"] == "quiet"
    home.set(SENSOR, "unavailable")
    await home.settle()
    await home.advance(freezer, 3 * SEC)
    assert targets(trv)[-1] == 21.0
    assert attributes(home)["sensor_correction_state"] == "no_sensor"


async def test_a_dial_change_that_is_settling_holds_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """A step that falls due while a turned dial is still being collected does not move it: the
    thermostat does not have what was sent."""
    trv = await begin(home, freezer)
    await steps(home, freezer, 2)
    correction = home.runtime().rooms["living_room"].correction
    assert correction.offset == 1.0
    assert correction.due is not None
    await home.advance(freezer, correction.due - home.now() - 10 * SEC)
    trv.turn_dial(24.0)
    await home.advance(freezer, 20 * SEC)
    assert correction.offset == 1.0
    assert diagnostics(home)["holding"] == "thermostats"
    # Once collected, the turned dial wins: 2 K more than the 22 °C it showed.
    await home.advance(freezer, MIN)
    assert attributes(home)["temperature"] == 23.0
    assert attributes(home)["sensor_correction"] == 1.0


async def test_a_send_waiting_holds_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """A send that waits for the debounce or the command budget: what was sent last has not
    been followed by the next one yet."""
    await begin(home, freezer)
    await steps(home, freezer, 2)
    runtime = home.runtime()
    room_runtime = runtime.rooms["living_room"]
    (driver,) = room_runtime.drivers
    now = home.now()
    assert driver.matches()
    assert runtime._correction_hold(room_runtime, room_runtime.decision, now) is None
    driver.send_due = now + timedelta(minutes=40)
    assert runtime._correction_hold(room_runtime, room_runtime.decision, now) is Hold.THERMOSTATS
