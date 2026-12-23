"""The rules of concept section 14.3 in simulated time, without Home Assistant.

Each test names the rule it shows in its name. Every test in which a command could be sent
asserts exactly which commands were sent (``rig.kinds()`` or ``rig.commands``).
"""

from __future__ import annotations

import itertools
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from custom_components.cave_cooling.language import written
from custom_components.cave_cooling.logic import (
    RESTORED_TOLERANCE,
    Heating,
    Reason,
    RoomLogic,
    Stored,
    Thermostat,
    UnitReport,
    UnitStatus,
    radiators_off,
    restored_moments,
    thermostat_status,
    unit_target,
)
from custom_components.cave_cooling.schema import Timing
from custom_components.cave_heating.logic import HomeMode
from custom_components.cave_heating.logic import Reason as HeatingReason
from tests.cave_cooling.rig import (
    START,
    SWITCH,
    TRV,
    UNIT,
    FakeUnit,
    Rig,
    cooling_room,
    minutes,
)
from tests.empty_home import says_empty_home

# --- C1: never against the radiators --------------------------------------------------------


def test_c1_a_thermostat_counts_as_off_only_with_ok_and_its_entity_off() -> None:
    off = Thermostat(TRV, "ok", "off", None, 8.0, ("heat", "off"))
    assert thermostat_status(off) == "off"
    # ok alone is not enough: during the debounce or under the budget the entity still heats.
    assert thermostat_status(replace(off, state="heat", target=21.0)) == "heating"
    # The entity off but the heating waits for a confirmation.
    for status in ("pending", "unresponsive", "blocked", "held", "unavailable", "missing"):
        assert thermostat_status(replace(off, status=status)) == status
    assert thermostat_status(replace(off, status=None)) == "unknown"
    assert thermostat_status(replace(off, state=None)) == "missing"
    assert thermostat_status(replace(off, state="unavailable")) == "unavailable"
    assert thermostat_status(replace(off, state="unknown")) == "unknown"
    # Without an off mode: its minimum target is off, anything else heats.
    no_off = Thermostat(TRV, "ok", "heat", 5.0, 5.0, ("heat",))
    assert thermostat_status(no_off) == "off"
    assert thermostat_status(replace(no_off, target=5.5)) == "heating"


def test_c1_a_named_heating_room_must_be_summer_or_room_off() -> None:
    off = Thermostat(TRV, "ok", "off", None, 8.0, ("heat", "off"))
    for reason in ("summer", "room_off"):
        assert radiators_off(Heating(True, "auto", reason, (off,))).holds
    for reason in ("comfort", "eco", "away", "window", "boost", "override", None):
        check = radiators_off(Heating(True, "off", reason, (off,)))
        assert not check.holds, reason


def test_c1_without_a_heating_room_the_home_mode_must_be_off_and_every_thermostat_off() -> None:
    off = Thermostat(TRV, "ok", "off", None, 8.0, ("heat", "off"))
    other = Thermostat("climate.kitchen", "ok", "off", None, 8.0, ("heat", "off"))
    assert radiators_off(Heating(False, "off", None, (off, other))).holds
    for mode in ("auto", "away", None):
        assert not radiators_off(Heating(False, mode, None, (off, other))).holds
    heating = replace(other, state="heat", target=21.0)
    assert not radiators_off(Heating(False, "off", None, (off, heating))).holds


def test_c1_the_room_does_not_cool_while_the_home_mode_is_auto() -> None:
    rig = Rig()
    rig.home_mode = "auto"
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(30))
    assert rig.commands == []
    assert rig.reason == Reason.HEATING
    rig.set_heating(home_mode="off")
    rig.advance(minutes(1))
    assert rig.kinds() == ["start"]


def test_c1_debounce_ok_but_the_thermostat_still_heats_keeps_the_room_from_cooling() -> None:
    # The home mode went off; the heating's debounce has not sent the off yet: the problem
    # sensor says ok, the thermostat's own entity still heats. C1 must not hold.
    rig = Rig()
    rig.thermostat = Thermostat(TRV, "ok", "heat", 21.0, 8.0, ("heat", "off"))
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(20))
    assert rig.commands == []
    assert rig.reason == Reason.HEATING
    assert rig.logic.radiators.statuses == {TRV: "heating"}
    rig.set_thermostat(state="off", target=None)
    rig.advance(minutes(1))
    assert rig.kinds() == ["start"]


def test_c1_a_pending_thermostat_keeps_the_room_from_cooling_until_it_reports_off() -> None:
    rig = Rig()
    rig.thermostat = Thermostat(TRV, "pending", "heat", 21.0, 8.0, ("heat", "off"))
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(25))
    assert rig.commands == []
    rig.set_thermostat(status="ok", state="off")
    rig.advance(minutes(1))
    assert rig.kinds() == ["start"]


def test_c1_ends_a_running_cooling_at_once_without_min_run() -> None:
    rig = cooling_room(Rig())
    assert rig.kinds() == ["start"]
    # One minute into the run; min_run is 10 minutes.
    rig.advance(minutes(1))
    rig.set_heating(home_mode="auto")
    assert rig.kinds() == ["start", "stop"]
    assert rig.unit.mode == "off"
    rig.advance(minutes(30))
    assert rig.kinds() == ["start", "stop"]


def test_c1_with_a_named_heating_room_reads_its_reason() -> None:
    rig = Rig(heating_room="bedroom")
    rig.heating_reason = "comfort"
    rig.home_mode = "auto"
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(10))
    assert rig.commands == []
    rig.set_heating(home_mode="auto", reason="room_off")
    rig.advance(minutes(1))
    assert rig.kinds() == ["start"]


def test_c1_an_unknown_reason_or_home_mode_counts_as_heating() -> None:
    rig = Rig()
    rig.home_mode = None
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(10))
    assert rig.commands == []
    assert rig.reason == Reason.HEATING


# --- C2: cool or off, nothing else ----------------------------------------------------------


def test_c2_only_cool_and_off_are_sent_and_never_presets_or_swing() -> None:
    rig = cooling_room(Rig())
    rig.unit.current = 24.0
    rig.advance(minutes(15))
    rig.unit.current = 27.0
    rig.advance(minutes(15))
    services = {(c.service, c.data.get("hvac_mode")) for c in rig.commands}
    assert services <= {
        ("set_temperature", "cool"),
        ("set_hvac_mode", "off"),
        ("set_hvac_mode", "cool"),
    }
    assert rig.kinds() == ["start", "stop", "start"]


def test_c2_a_unit_in_heat_is_switched_off_not_to_heat() -> None:
    rig = Rig()
    rig.unit.mode = "heat"
    rig.unit.current = 20.0
    rig.start()
    rig.advance(minutes(5))
    assert rig.kinds() == ["stop"]
    assert rig.commands[0].data == {"entity_id": UNIT, "hvac_mode": "off"}


# --- C3: which temperature decides ----------------------------------------------------------


def test_c3_the_room_sensor_decides_while_it_is_fresh() -> None:
    rig = Rig(sensor=True)
    rig.env = replace(rig.env, sensor=24.0)
    rig.unit.current = 28.0  # the unit's own reading would start cooling
    rig.start()
    rig.advance(minutes(10))
    assert rig.commands == []
    assert rig.logic.temperature == 24.0
    assert rig.logic.source == "sensor.bedroom_temperature"
    assert rig.logic.problems == []


def test_c3_a_stale_sensor_hands_over_to_the_unit_with_a_problem_and_a_notification() -> None:
    rig = Rig(sensor=True)
    rig.env = replace(rig.env, sensor=24.0)
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(3))
    rig.set_env(sensor=None, sensor_problem="stale")
    assert rig.logic.source == UNIT
    assert any("stale" in problem for problem in rig.logic.problems)
    assert rig.note_keys() == ["sensor"]
    rig.advance(minutes(6))
    assert rig.kinds() == ["start"]
    # Once: not again while it stays stale; dismissed when it is fresh again.
    rig.advance(minutes(30))
    assert rig.note_keys() == ["sensor"]
    rig.set_env(sensor=27.0, sensor_problem=None)
    assert rig.dismissed == ["sensor"]
    assert rig.logic.problems == []


def test_c3_without_any_reading_nothing_starts() -> None:
    rig = Rig()
    rig.unit.current = None  # type: ignore[assignment]
    rig.start()
    rig.advance(minutes(20))
    assert rig.commands == []
    assert rig.reason == Reason.NO_TEMPERATURE


# --- C4: on above, off below ----------------------------------------------------------------


def test_c4_starts_only_after_the_temperature_stayed_above_for_start_delay() -> None:
    rig = Rig()
    rig.unit.current = 25.5  # T + start_above
    rig.start()
    rig.advance(minutes(4) + 50)
    assert rig.commands == []
    assert rig.reason == Reason.START_DELAY
    rig.advance(20)
    assert rig.kinds() == ["start"]


def test_c4_a_dip_below_the_threshold_restarts_the_delay() -> None:
    rig = Rig()
    rig.unit.current = 26.0
    rig.start()
    rig.advance(minutes(4))
    rig.unit.current = 25.4
    rig.advance(31)
    rig.unit.current = 26.0
    rig.advance(minutes(4))
    assert rig.commands == []
    rig.advance(minutes(2))
    assert rig.kinds() == ["start"]


def test_c4_the_unit_target_is_t_minus_offset_rounded_down_and_clamped() -> None:
    timing = Timing()
    assert unit_target(25.0, timing, 16, 30) == 24.0
    assert unit_target(25.5, timing, 16, 30) == 24.0  # 24.5 down to the whole degree
    assert unit_target(16.5, timing, 16, 30) == 16.0  # clamped to the unit's range
    assert unit_target(30.0, replace(timing, setpoint_offset=0.0), 16, 29) == 29.0
    half = replace(timing, unit_step=0.5)
    assert unit_target(25.5, half, 16, 30) == 24.5


def test_c4_cooling_ends_at_t_minus_stop_below_and_not_before() -> None:
    rig = cooling_room(Rig())
    rig.advance(minutes(15))  # past min_run
    rig.unit.current = 24.6
    rig.advance(minutes(5))
    assert rig.kinds() == ["start"]
    assert rig.reason == Reason.COOLING
    rig.unit.current = 24.5
    rig.advance(31)
    assert rig.kinds() == ["start", "stop"]


def test_c4_a_new_target_in_the_ui_is_sent_once() -> None:
    rig = cooling_room(Rig())
    rig.logic.set_target(rig.now, 24.0)
    rig.advance(10)
    assert rig.kinds() == ["start", "target"]
    assert rig.commands[-1].data["temperature"] == 23.0
    rig.advance(minutes(10))
    assert rig.kinds() == ["start", "target"]


def test_c4_while_a_preset_is_on_only_on_and_off_are_sent() -> None:
    rig = Rig()
    rig.unit.preset = "eco"
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(6))
    assert rig.commands[0].service == "set_hvac_mode"
    assert rig.commands[0].data == {"entity_id": UNIT, "hvac_mode": "cool"}
    # ECO raises the target to 24 by itself; the room's new target sends nothing.
    rig.person(target=26.0)
    rig.logic.set_target(rig.now, 23.0)
    rig.advance(minutes(5))
    assert rig.kinds() == ["start"]
    assert rig.reason == Reason.COOLING


# --- C5: the compressor is protected --------------------------------------------------------


def test_c5_min_run_keeps_a_run_going_when_the_room_is_cool_or_nobody_is_home() -> None:
    rig = cooling_room(Rig())
    rig.unit.current = 24.0
    rig.set_env(occupied=False)
    rig.advance(minutes(8))
    assert rig.kinds() == ["start"]
    assert rig.reason == Reason.PROTECTION
    rig.advance(minutes(2))
    assert rig.kinds() == ["start", "stop"]


def test_c5_min_off_after_any_stop() -> None:
    rig = cooling_room(Rig(timing=replace(Timing(), min_off=timedelta(minutes=8))))
    rig.advance(minutes(3))  # min_off from the start: nothing was stored
    assert rig.kinds() == ["start"]
    rig.advance(minutes(11))
    rig.unit.current = 24.0
    rig.advance(31)
    assert rig.kinds() == ["start", "stop"]
    rig.unit.current = 28.0
    rig.advance(minutes(7))  # the start delay has run, min_off has not
    assert rig.kinds() == ["start", "stop"]
    assert rig.reason == Reason.PROTECTION
    rig.advance(minutes(1) + 1)
    assert rig.kinds() == ["start", "stop", "start"]


def test_c5_min_off_also_after_the_unit_stopped_by_itself() -> None:
    rig = cooling_room(Rig(timing=replace(Timing(), min_off=timedelta(minutes=8))))
    rig.advance(minutes(20))
    assert rig.kinds() == ["start"]
    rig.person(mode="off")  # the tank is full: an override
    rig.logic.resume(rig.now)
    rig.advance(minutes(7))
    assert rig.kinds() == ["start"]
    rig.advance(minutes(1) + 1)
    assert rig.kinds() == ["start", "start"]


def test_c5_at_most_max_starts_per_hour() -> None:
    timing = replace(
        Timing(),
        min_run=timedelta(seconds=30),
        min_off=timedelta(seconds=30),
        start_delay=timedelta(seconds=0),
    )
    rig = Rig(timing=timing)
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(3))
    for _ in range(6):
        rig.unit.current = 24.0
        rig.advance(minutes(1))
        rig.unit.current = 28.0
        rig.advance(minutes(1))
    assert rig.kinds().count("start") == 4
    assert rig.reason == Reason.PROTECTION
    rig.advance(minutes(60))
    assert rig.kinds().count("start") == 5


def test_c5_a_person_switching_the_room_off_ends_the_run_at_once() -> None:
    rig = cooling_room(Rig())
    rig.advance(minutes(1))
    rig.logic.set_mode(rig.now, False)
    rig.evaluate()
    assert rig.kinds() == ["start", "stop"]
    assert rig.reason == Reason.ROOM_OFF


def test_c5_nothing_stored_counts_the_times_as_just_now() -> None:
    rig = Rig()
    rig.unit.mode = "cool"
    rig.unit.current = 24.0  # cool enough: the rules want off
    rig.start()
    rig.advance(minutes(5))
    # The start counts as just now: min_run holds the off.
    assert rig.commands == []
    assert rig.reason == Reason.PROTECTION
    rig.advance(minutes(6))
    assert rig.kinds() == ["stop"]


def test_c5_a_unit_stored_cooling_and_found_off_counts_as_stopped_just_now() -> None:
    start = 1_800_000_000.0
    stored = Stored(
        unit_cooling=True, running=True, last_start=start - 7200, last_stop=start - 9000
    )
    rig = Rig(stored=Stored.from_dict(stored.to_dict()))
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(4) + 50)
    assert rig.commands == []
    rig.advance(20)
    assert rig.kinds() == ["start"]


def test_c5_a_unit_found_cooling_as_stored_keeps_the_systems_start() -> None:
    start = 1_800_000_000.0
    stored = Stored(unit_cooling=True, running=True, last_start=start - 3600)
    rig = Rig(stored=Stored.from_dict(stored.to_dict()))
    rig.unit.mode = "cool"
    rig.unit.target = 24.0
    rig.unit.current = 24.0  # cool enough: off as soon as the waiting time is over
    rig.start()
    rig.advance(minutes(3))
    assert rig.kinds() == ["stop"]


def test_c5_a_unit_stored_off_and_found_cooling_counts_as_started_just_now() -> None:
    stored = Stored(unit_cooling=False, last_stop=1_700_000_000.0)
    rig = Rig(stored=Stored.from_dict(stored.to_dict()))
    rig.unit.mode = "cool"
    rig.unit.current = 24.0
    rig.start()
    rig.advance(minutes(5))
    assert rig.commands == []
    rig.advance(minutes(6))
    assert rig.kinds() == ["stop"]


# --- C6: the schedule and quiet hours -------------------------------------------------------


def test_c6_the_schedule_off_keeps_the_unit_off_and_on_lets_it_cool() -> None:
    rig = Rig()
    rig.env = replace(rig.env, schedule=False)
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(30))
    assert rig.commands == []
    assert rig.reason == Reason.SCHEDULE
    rig.set_env(schedule=True)
    assert rig.kinds() == ["start"]  # the start delay ran meanwhile


def test_c6_schedule_off_ends_a_run_after_min_run() -> None:
    rig = cooling_room(Rig())
    rig.set_env(schedule=False)
    assert rig.kinds() == ["start"]
    rig.advance(minutes(10))
    assert rig.kinds() == ["start", "stop"]


def test_c6_quiet_hours_set_the_silent_fan_and_switch_once_and_restore_them() -> None:
    rig = cooling_room(Rig())
    rig.unit.fan = "high"
    rig.report()
    rig.set_env(quiet=True)
    rig.advance(minutes(1))
    assert rig.kinds() == ["start", "fan", "silent"]
    assert rig.unit.fan == "silent"
    assert rig.switch is True
    rig.advance(minutes(30))
    assert rig.kinds() == ["start", "fan", "silent"]
    rig.set_env(quiet=False)
    rig.advance(minutes(1))
    assert rig.kinds() == ["start", "fan", "silent", "fan", "silent"]
    assert rig.unit.fan == "high"
    assert rig.switch is False


def test_c6_quiet_hours_begun_while_off_restore_auto() -> None:
    rig = Rig()
    rig.unit.fan = "high"
    rig.unit.current = 24.0
    rig.start()
    rig.set_env(quiet=True)
    rig.unit.current = 28.0
    rig.advance(minutes(7))
    assert rig.kinds() == ["start", "fan", "silent"]
    rig.set_env(quiet=False)
    rig.advance(minutes(1))
    assert rig.commands[-2].data["fan_mode"] == "auto"
    assert rig.kinds()[-1] == "silent"


def test_c6_a_fan_changed_by_a_person_during_quiet_hours_is_left_as_set() -> None:
    rig = cooling_room(Rig())
    rig.set_env(quiet=True)
    rig.advance(minutes(1))
    assert rig.kinds() == ["start", "fan", "silent"]
    rig.person(fan="medium")
    assert rig.reason == Reason.COOLING  # a fan change starts no override
    rig.set_env(quiet=False)
    rig.advance(minutes(1))
    assert rig.kinds() == ["start", "fan", "silent", "silent"]
    assert rig.unit.fan == "medium"


def test_c6_without_a_silent_switch_only_the_fan() -> None:
    rig = cooling_room(Rig(silent_switch=False))
    rig.set_env(quiet=True)
    rig.advance(minutes(1))
    assert rig.kinds() == ["start", "fan"]


def test_c6_quiet_begun_while_cooling_starts_is_applied_when_cooling_starts() -> None:
    rig = Rig()
    rig.env = replace(rig.env, quiet=True)
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(7))
    assert rig.kinds() == ["start", "fan", "silent"]


# --- C7: nobody home, no cooling ------------------------------------------------------------


def test_c7_nobody_home_no_cooling() -> None:
    rig = Rig()
    rig.env = replace(rig.env, occupied=False)
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(30))
    assert rig.commands == []
    assert rig.reason == Reason.AWAY
    rig.set_env(occupied=True)
    assert rig.kinds() == ["start"]


def test_c7_away_ends_a_running_cooling_under_c5() -> None:
    rig = cooling_room(Rig())
    rig.advance(minutes(2))
    rig.set_env(occupied=False)
    assert rig.kinds() == ["start"]
    rig.advance(minutes(10))
    assert rig.kinds() == ["start", "stop"]


# --- C8: the unit cannot be reached ---------------------------------------------------------


def test_c8_nothing_is_sent_or_kept_while_unreachable_and_after_return_it_waits() -> None:
    rig = Rig()
    rig.unit.current = 24.0
    rig.start()
    rig.advance(minutes(5))
    rig.unit.reachable = False
    rig.report()
    rig.unit.current = 28.0
    rig.advance(minutes(10))
    assert rig.commands == []
    assert rig.reason == Reason.UNREACHABLE
    rig.unit.reachable = True
    rig.report()
    rig.evaluate()
    assert rig.reason == Reason.STARTING
    rig.advance(minutes(2) - 1)
    assert rig.commands == []
    rig.advance(minutes(4))  # min_off from the return (the times count as just now)
    assert rig.kinds() == ["start"]


def test_c8_unreachable_longer_than_the_grace_raises_the_problem_and_notifies_once() -> None:
    rig = Rig()
    rig.start()
    rig.unit.reachable = False
    rig.report()
    rig.advance(minutes(14))
    assert rig.notes == []
    assert rig.logic.problems == []
    rig.advance(minutes(2))
    assert rig.note_keys() == ["unreachable"]
    assert rig.logic.problems
    rig.advance(minutes(60))
    assert rig.note_keys() == ["unreachable"]
    rig.unit.reachable = True
    rig.report()
    assert rig.note_keys() == ["unreachable", "unreachable"]
    assert "reached again" in rig.notes[-1].message


def test_c8_a_start_sends_nothing_before_home_assistant_started() -> None:
    rig = Rig()
    rig.unit.current = 28.0
    rig.report()
    rig.evaluate()
    rig.advance(minutes(30), polls=True)
    assert rig.commands == []
    assert rig.reason == Reason.STARTING


# --- C9: a change at the unit is a person's -------------------------------------------------


def test_c9_a_change_at_the_remote_is_an_override_until_override_max() -> None:
    rig = cooling_room(Rig())
    rig.advance(minutes(20))
    rig.person(mode="off")
    assert rig.reason == Reason.OVERRIDE
    assert rig.note_keys() == ["stopped"]  # the tank may be full
    rig.advance(minutes(359))
    assert rig.kinds() == ["start"]
    rig.advance(minutes(2))
    assert rig.kinds() == ["start", "start"]


def test_c9_the_override_ends_with_the_next_change_of_the_schedule() -> None:
    rig = Rig()
    rig.unit.current = 24.0
    rig.start()
    rig.advance(minutes(11))  # past min_run from the start (nothing stored)
    rig.person(mode="cool", target=20.0)
    assert rig.reason == Reason.OVERRIDE
    assert rig.notes == []
    rig.set_env(schedule=False)
    assert rig.kinds() == ["stop"]


def test_c9_the_resume_button_ends_the_override() -> None:
    rig = Rig()
    rig.unit.current = 24.0
    rig.start()
    rig.advance(minutes(5))
    rig.person(mode="cool")
    rig.advance(minutes(30))
    assert rig.commands == []
    rig.logic.resume(rig.now)
    rig.evaluate()
    assert rig.kinds() == ["stop"]


def test_c9_switching_the_room_off_ends_the_override() -> None:
    rig = Rig()
    rig.unit.current = 24.0
    rig.start()
    rig.advance(minutes(5))
    rig.person(mode="cool")
    rig.logic.set_mode(rig.now, False)
    rig.evaluate()
    assert rig.kinds() == ["stop"]


def test_c9_fan_swing_and_presets_start_no_override() -> None:
    rig = cooling_room(Rig())
    rig.person(fan="low")
    rig.person(preset="sleep", target=25.0)  # sleep shifts the target by itself
    rig.person(target=26.0)  # and again, while the preset is on
    rig.person(preset="none", target=24.0)
    assert rig.reason == Reason.COOLING
    assert rig.logic.override_until is None
    assert rig.kinds() == ["start"]


def test_c9_a_person_who_cools_while_c1_does_not_hold_is_told_once() -> None:
    rig = Rig()
    rig.home_mode = "auto"
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(5))
    rig.person(mode="cool")
    rig.advance(minutes(30))
    rig.person(target=22.0)
    rig.advance(minutes(30))
    assert rig.note_keys() == ["heating", "hand_cooling"]
    assert rig.commands == []


def test_c9_reports_during_the_waiting_time_are_no_hand_change() -> None:
    rig = Rig()
    rig.unit.current = 24.0
    rig.start()
    rig.person(mode="cool")  # within the waiting time after the start
    assert rig.logic.override_until is None
    rig.advance(minutes(3))
    # The waiting time is over: brought to what the rules want, with C5 (just now).
    assert rig.commands == []
    rig.advance(minutes(10))
    assert rig.kinds() == ["stop"]


# --- C10: one command at a time ------------------------------------------------------------


def test_c10_a_lost_command_is_sent_again_after_confirm_timeout_and_never_sooner() -> None:
    rig = Rig()
    rig.unit.lose_next = 1
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(5) + 10)
    assert rig.kinds() == ["start"]
    assert rig.unit.mode == "off"
    rig.advance(minutes(2) - 15)
    assert rig.kinds() == ["start"]
    rig.advance(20)
    assert rig.kinds() == ["start", "start"]
    assert rig.unit.mode == "cool"


def test_c10_after_resend_attempts_the_unit_is_unresponsive_and_retried_every_interval() -> None:
    rig = Rig()
    rig.unit.lose = True
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(5) + 10)
    rig.advance(minutes(7))
    assert rig.kinds() == ["start", "start", "start"]
    assert rig.logic.unresponsive
    assert rig.note_keys() == ["unresponsive"]
    assert any("confirm" in problem for problem in rig.logic.problems)
    rig.advance(minutes(28))
    assert rig.kinds() == ["start"] * 3
    rig.unit.lose = False
    rig.advance(minutes(2))
    assert rig.kinds() == ["start"] * 4
    assert not rig.logic.unresponsive
    assert rig.logic.problems == []


def test_c10_a_target_rounded_or_clamped_within_1_k_is_confirmed_without_override_or_resend() -> (
    None
):
    timing = replace(Timing(), unit_step=0.5)
    rig = Rig(timing=timing, target=25.5, unit=FakeUnit(handling="round_up"))
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(6))
    assert rig.commands[0].data["temperature"] == 24.5
    assert rig.unit.target == 25.0
    rig.advance(minutes(30))
    assert rig.kinds() == ["start"]
    assert rig.logic.override_until is None
    assert rig.logic.unit.target == 25.0  # type: ignore[union-attr]
    assert rig.logic.wanted_unit_target == 24.5


def test_c10_a_clamping_unit_is_confirmed_too() -> None:
    rig = Rig(target=17.0, unit=FakeUnit(handling="clamp", clamp=(17.0, 30.0)))
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(30))
    assert rig.kinds() == ["start"]
    assert rig.unit.target == 17.0
    assert rig.logic.override_until is None


def test_c10_commands_follow_each_other_no_sooner_than_command_spacing() -> None:
    rig = Rig()
    rig.env = replace(rig.env, quiet=True)
    rig.unit.current = 28.0
    sent: list[float] = []
    original = rig.send

    def record(command):  # type: ignore[no-untyped-def]
        sent.append(rig.now)
        original(command)

    rig.send = record  # type: ignore[method-assign]
    rig.start()
    # Home Assistant applies the rules at every state change, here every second: each command is
    # confirmed at once, so only command_spacing keeps the next one back.
    for _ in range(7 * 60):
        rig.now += 1
        rig.evaluate()
    assert rig.kinds() == ["start", "fan", "silent"]
    assert [round(b - a) for a, b in itertools.pairwise(sent)] == [5, 5]


def test_c10_at_most_command_budget_per_hour() -> None:
    timing = replace(Timing(), command_budget_per_hour=3, confirm_timeout=timedelta(seconds=30))
    rig = Rig(timing=timing)
    rig.unit.lose = True
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(20))
    assert len(rig.commands) == 3
    assert any("budget" in problem for problem in rig.logic.problems)


def test_c10_a_command_refused_by_home_assistant_is_not_repeated_until_the_state_changes() -> None:
    rig = Rig()
    rig.unit.refuse = "the unit is not connected"
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(30))
    assert rig.kinds() == ["start"]
    assert any("refused" in problem for problem in rig.logic.problems)
    rig.unit.refuse = None
    rig.person(target=23.0)  # a change of the unit's state
    rig.logic.resume(rig.now)  # the person's change was an override; resumed
    rig.advance(minutes(10))
    assert rig.kinds() == ["start", "start"]


def stop_wanted(rig: Rig, case: str) -> None:
    """C1 stops holding (the home mode back in auto), or the room is switched off in the UI."""
    if case == "c1":
        rig.set_heating(home_mode="auto")
    else:
        rig.logic.set_mode(rig.now, False)
        rig.evaluate()


@pytest.mark.parametrize("case", ["c1", "room_off"])
def test_c10_a_refused_command_holds_back_only_its_own_repeat_and_a_stop_goes_out(
    case: str,
) -> None:
    rig = cooling_room(Rig())
    assert rig.kinds() == ["start"]
    # Home Assistant refuses the target, as it does when the unit's connection is down for a
    # moment; the connection comes back without a change of the unit's state.
    rig.unit.refuse = "the unit is not connected"
    rig.logic.set_target(rig.now, 24.0)
    rig.evaluate()
    assert rig.kinds() == ["start", "target"]
    rig.unit.refuse = None
    rig.advance(minutes(30))
    assert rig.kinds() == ["start", "target"], "the refused target is not repeated"
    stop_wanted(rig, case)
    assert rig.kinds() == ["start", "target", "stop"]
    assert rig.unit.mode == "off"


def test_c10_a_refused_stop_is_tried_again_after_the_confirmation_time() -> None:
    rig = cooling_room(Rig())
    rig.unit.refuse = "the unit is not connected"
    rig.set_heating(home_mode="auto")
    assert rig.kinds() == ["start", "stop"]
    rig.advance(rig.config.timing.confirm_timeout.total_seconds() - 1)
    assert rig.kinds() == ["start", "stop"]
    rig.unit.refuse = None
    rig.advance(minutes(1))
    assert rig.kinds() == ["start", "stop", "stop"]
    assert rig.unit.mode == "off"


def unresponsive(rig: Rig) -> list[str]:
    """Quiet hours begin and the fan command is never confirmed: after its resends the unit
    counts as unresponsive. Returns the commands so far."""
    rig.unit.lose = True
    rig.set_env(quiet=True)
    rig.advance(minutes(10))
    assert rig.logic.unresponsive
    rig.unit.lose = False
    return rig.kinds()


@pytest.mark.parametrize("case", ["c1", "room_off"])
def test_c10_an_unresponsive_unit_gets_the_c1_and_room_off_stop_without_waiting(
    case: str,
) -> None:
    rig = cooling_room(Rig())
    before = unresponsive(rig)
    assert before == ["start", "fan", "fan", "fan"]
    stop_wanted(rig, case)
    rig.advance(rig.config.timing.command_spacing.total_seconds())
    assert rig.kinds() == [*before, "stop"]
    assert rig.unit.mode == "off"


def test_c10_an_unresponsive_unit_that_was_unreachable_starts_afresh() -> None:
    rig = cooling_room(Rig())
    unresponsive(rig)
    rig.unit.reachable = False
    rig.advance(minutes(1))
    rig.unit.reachable = True
    rig.advance(minutes(1))
    assert not rig.logic.unresponsive
    assert rig.logic.unit_status != UnitStatus.UNRESPONSIVE


def test_c10_a_used_up_command_budget_still_lets_the_c1_stop_through() -> None:
    rig = cooling_room(Rig(timing=replace(Timing(), command_budget_per_hour=3)))
    for target in (24.0, 23.0, 22.0):
        rig.logic.set_target(rig.now, target)
        rig.advance(minutes(1))
    assert rig.kinds() == ["start", "target", "target"]
    assert rig.logic.unit_status == UnitStatus.HELD
    rig.set_heating(home_mode="auto")
    assert rig.kinds() == ["start", "target", "target", "stop"]
    assert rig.unit.mode == "off"


def test_c10_the_default_command_budget_is_20_an_hour() -> None:
    assert Timing().command_budget_per_hour == 20


# --- C11: fails gently ----------------------------------------------------------------------


def test_c11_a_restart_with_the_unit_cooling_sends_nothing_and_restores_the_room() -> None:
    rig = cooling_room(Rig())
    rig.logic.set_target(rig.now, 24.5)
    rig.advance(minutes(1))
    stored = rig.logic.stored()
    assert rig.kinds() == ["start", "target"]  # 24.5 - 1 = 23.5, down to the whole degree 23
    restarted = Rig(stored=Stored.from_dict(stored.to_dict()), unit=rig.unit)
    restarted.now = rig.now + 60
    restarted.start()
    restarted.advance(minutes(30))
    assert restarted.commands == []
    assert restarted.logic.target == 24.5
    assert restarted.reason == Reason.COOLING


def test_c11_an_override_outlasts_a_restart() -> None:
    rig = Rig()
    rig.unit.current = 24.0
    rig.start()
    rig.advance(minutes(5))
    rig.person(mode="cool")
    until = rig.logic.override_until
    stored = rig.logic.stored()
    restarted = Rig(stored=Stored.from_dict(stored.to_dict()), unit=rig.unit)
    restarted.now = rig.now + 60
    restarted.start()
    restarted.advance(minutes(60))
    assert restarted.commands == []
    assert restarted.logic.override_until == until
    assert restarted.reason == Reason.OVERRIDE


def test_c11_the_start_delay_outlasts_a_restart() -> None:
    rig = Rig()
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(3))
    stored = rig.logic.stored()
    assert stored.above_since is not None
    restarted = Rig(stored=Stored.from_dict(stored.to_dict()), unit=rig.unit)
    restarted.now = rig.now + 10
    restarted.start()
    restarted.advance(minutes(2) + 10)
    assert restarted.kinds() == ["start"]


# Issue #169: a moment stored by a clock that was ahead. The rig starts at START.
AHEAD = START + 3 * 86400.0
TOLERANCE = RESTORED_TOLERANCE


@pytest.mark.parametrize(
    ("until", "kept"),
    [
        (START + 2 * 3600.0, True),
        (START + 6 * 3600.0 + TOLERANCE, True),  # the boundary: override_max and a minute
        (START + 6 * 3600.0 + TOLERANCE + 1, False),
        (AHEAD, False),
    ],
)
def test_c11_a_restored_override_ending_beyond_override_max_is_cut_to_it(
    until: float, kept: bool, caplog: pytest.LogCaptureFixture
) -> None:
    """Issue #188, the owner's decision: an override that would end later than ``override_max``
    from now is cut to end ``override_max`` from now, and keeps its schedule state; it holds
    the warm room until then, and no longer."""
    stored = Stored(override_until=until, override_schedule=True, override_c1_notified=True)
    bounded = restored_moments(stored, START, Timing(), "bedroom")
    end = until if kept else START + 6 * 3600.0
    assert bounded.override_until == end
    assert (bounded.override_schedule, bounded.override_c1_notified) == (True, True)
    assert ("room bedroom: the end of the override" in caplog.text) is not kept
    assert ("is cut to 21600 s from now" in caplog.text) is not kept
    rig = Rig(stored=bounded)
    rig.unit.current = 28.0
    rig.start()
    rig.advance(end - START - 60)
    assert rig.reason == Reason.OVERRIDE
    assert rig.kinds() == []
    rig.advance(minutes(10))
    assert rig.reason == Reason.COOLING
    assert rig.kinds() == ["start"]


@pytest.mark.parametrize(
    ("moment", "kept"),
    [
        (START - 3600.0, True),
        (START + TOLERANCE, True),
        (START + TOLERANCE + 1, False),
        (AHEAD, False),
    ],
)
@pytest.mark.parametrize("name", ["last_start", "last_stop", "above_since"])
def test_c11_a_restored_start_or_stop_ahead_of_now_counts_as_just_now(
    name: str, moment: float, kept: bool, caplog: pytest.LogCaptureFixture
) -> None:
    """As C5 counts a time it does not know."""
    bounded = restored_moments(Stored(**{name: moment}), START, Timing(), "bedroom")
    assert getattr(bounded, name) == (moment if kept else START)
    assert ("The state file holds a moment" in caplog.text) is not kept


def test_c11_a_restored_start_of_the_hour_ahead_of_now_counts_as_just_now() -> None:
    stored = Stored(starts=[START - 600.0, START + TOLERANCE, AHEAD, AHEAD + 60.0])
    bounded = restored_moments(stored, START, Timing(), "bedroom")
    assert bounded.starts == [START - 600.0, START + TOLERANCE, START, START]
    assert stored.starts == [START - 600.0, START + TOLERANCE, AHEAD, AHEAD + 60.0]


def _restored(**values: Any) -> Stored:
    """What a restart reads from a state file holding ``values``."""
    stored = Stored.from_dict(Stored(**values).to_dict())
    return restored_moments(stored, START, Timing(), "bedroom")


def test_c5_a_stop_stored_ahead_of_now_holds_the_start_for_min_off_only() -> None:
    """Without the bound, min_off from a stop three days ahead held the start for three days."""
    rig = Rig(stored=_restored(last_stop=AHEAD, demand=True, above_since=START - 600.0))
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(4) + 50)
    assert rig.commands == []
    assert rig.reason == Reason.PROTECTION
    assert rig.logic.protection_until == START + minutes(5)
    rig.advance(20)
    assert rig.kinds() == ["start"]


def test_c5_a_start_stored_ahead_of_now_holds_the_stop_for_min_run_only() -> None:
    """Without the bound, min_run from a start three days ahead kept the unit cooling."""
    rig = Rig(stored=_restored(unit_cooling=True, running=True, last_start=AHEAD))
    rig.unit.mode = "cool"
    rig.unit.target = 24.0
    rig.unit.current = 24.0  # cool enough: off once min_run from now has passed
    rig.start()
    rig.advance(minutes(9) + 50)
    assert rig.commands == []
    assert rig.reason == Reason.PROTECTION
    rig.advance(20)
    assert rig.kinds() == ["stop"]


def test_c4_a_start_delay_stored_ahead_of_now_begins_now() -> None:
    rig = Rig(stored=_restored(above_since=AHEAD, demand=False))
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(4) + 50)
    assert rig.commands == []
    assert rig.reason == Reason.START_DELAY
    rig.advance(20)
    assert rig.kinds() == ["start"]


def test_c5_starts_stored_ahead_of_now_fill_the_hour_from_now() -> None:
    timing = Timing()
    rig = Rig(stored=_restored(starts=[AHEAD + i for i in range(timing.max_starts_per_hour)]))
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(59))
    assert rig.commands == []
    assert rig.reason == Reason.PROTECTION
    rig.advance(minutes(2))
    assert rig.kinds() == ["start"]


def test_c11_a_restore_of_an_old_state_ends_its_override_and_protects_the_compressor() -> None:
    """A restore (or a rollback) brings back a state stored hours ago: the unit cooling under an
    override. Meanwhile the unit was switched off. The old override has ended by its time, and the
    unit, found off where cooling was stored, counts as stopped just now: one start after
    min_off, nothing before."""
    rig = cooling_room(Rig())
    rig.advance(minutes(15))
    rig.person(target=20.0)
    assert rig.reason == Reason.OVERRIDE
    stored = Stored.from_dict(rig.logic.stored().to_dict())
    rig.unit.mode = "off"
    restored = Rig(stored=stored, unit=rig.unit)
    restored.now = rig.now + 8 * 3600
    restored.start()
    assert restored.logic.override_until is None
    restored.advance(minutes(4))
    assert restored.commands == []
    assert restored.reason == Reason.PROTECTION
    restored.advance(minutes(2))
    assert restored.kinds() == ["start"]
    assert restored.notes == []


def test_c11_a_room_switched_off_stays_off_after_a_restart() -> None:
    rig = Rig()
    rig.logic.set_mode(rig.now, False)
    restarted = Rig(stored=Stored.from_dict(rig.logic.stored().to_dict()))
    restarted.unit.current = 28.0
    restarted.start()
    restarted.advance(minutes(30))
    assert restarted.commands == []
    assert restarted.reason == Reason.ROOM_OFF


# --- C12: it says what it did not do --------------------------------------------------------


def test_c12_a_room_kept_from_cooling_by_c1_is_notified_once_a_day() -> None:
    rig = Rig()
    rig.home_mode = "auto"
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(10))
    assert rig.note_keys() == ["heating"]
    rig.advance(minutes(60 * 23))
    assert rig.note_keys() == ["heating"]
    rig.advance(minutes(60 * 2))
    assert rig.note_keys() == ["heating", "heating"]


@pytest.mark.parametrize(
    ("heating_room", "home_mode", "reason"),
    [(None, mode, None) for mode in (*(m.value for m in HomeMode if m != "off"), None)]
    + [
        ("bedroom", "auto", reason)
        for reason in (*(r.value for r in HeatingReason if r not in ("summer", "room_off")), None)
    ],
)
def test_c12_no_message_tells_the_heatings_mode_or_reason(
    heating_room: str | None, home_mode: str | None, reason: str | None
) -> None:
    rig = Rig(heating_room=heating_room)
    rig.home_mode = home_mode
    rig.heating_reason = reason
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(10))
    rig.person(mode="cool")
    assert rig.note_keys() == ["heating", "hand_cooling"]
    # What decides is the room's reason with ``heating_room``, else the home mode.
    unknown = (reason if heating_room else home_mode) is None
    for note in rig.notes:
        for language, neutral in (
            (
                "en",
                "(it is not known whether the heating is switched off)"
                if unknown
                else "(the heating is not switched off)",
            ),
            (
                "de",
                "(ob die Heizung ausgeschaltet ist, ist nicht bekannt)"
                if unknown
                else "(die Heizung ist nicht ausgeschaltet)",
            ),
        ):
            said = written(note.message, language)
            assert neutral in said
            assert not says_empty_home(said)


def test_c12_a_blocked_thermostat_is_named_with_what_to_check() -> None:
    rig = Rig()
    rig.thermostat = Thermostat(TRV, "blocked", "heat", 21.0, 8.0, ("heat", "off"))
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(10))
    # Its own notification says why the room does not cool; the day's general one is not sent.
    assert rig.note_keys() == ["thermostats"]
    assert TRV in rig.notes[0].message
    assert "summer mode" in rig.notes[0].message
    assert any(TRV in problem for problem in rig.logic.problems)
    rig.advance(minutes(60 * 3))
    assert rig.note_keys() == ["thermostats"]


def test_c12_a_thermostat_that_becomes_unavailable_later_is_named_the_same_day() -> None:
    rig = Rig()
    rig.thermostat = Thermostat(TRV, "pending", "heat", 21.0, 8.0, ("heat", "off"))
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(10))
    assert rig.note_keys() == ["heating"]
    rig.set_thermostat(status="unavailable")
    assert rig.note_keys() == ["heating", "thermostats"]
    assert TRV in rig.notes[-1].message


def test_c12_nothing_is_notified_when_cooling_simply_starts_or_ends() -> None:
    rig = cooling_room(Rig())
    rig.advance(minutes(15))
    rig.unit.current = 24.0
    rig.advance(minutes(30))
    assert rig.kinds() == ["start", "stop"]
    assert rig.notes == []


def test_c12_a_unit_without_cool_raises_the_problem() -> None:
    rig = Rig(unit=FakeUnit(modes=("off", "fan_only", "dry")))
    rig.unit.current = 28.0
    rig.start()
    rig.advance(minutes(10))
    assert rig.commands == []
    assert rig.reason == Reason.CANNOT_COOL
    assert any("cool" in problem for problem in rig.logic.problems)


# --- What is stored -------------------------------------------------------------------------


def test_stored_round_trips_and_tolerates_junk() -> None:
    stored = Stored(
        mode_on=False,
        target=24.5,
        override_until=1.0,
        starts=[1.0, 2.0],
        absorbed=(24.5, 25.0),
        fan_before_quiet="high",
        c1_notified_day="2026-07-01",
    )
    assert Stored.from_dict(stored.to_dict()).to_dict() == stored.to_dict()
    assert Stored.from_dict({"target": "x", "starts": ["a"], "absorbed": [1]}).target is None
    assert Stored.from_dict(None).exists is False


def test_the_room_logic_uses_the_first_start_target_without_storage() -> None:
    logic = RoomLogic(Rig().config)
    assert logic.target == 25.0
    assert logic.unit_report(0.0, UnitReport(mode=None)) == []


@pytest.mark.parametrize("current", [25.49])
def test_c4_just_below_the_start_threshold_never_starts(current: float) -> None:
    rig = Rig()
    rig.unit.current = current
    rig.start()
    rig.advance(minutes(60))
    assert rig.commands == []
    assert rig.reason == Reason.IDLE
    assert SWITCH  # the switch is configured, and quiet never came
