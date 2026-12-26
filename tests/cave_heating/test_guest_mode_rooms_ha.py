"""Rooms the guest does not use, in Home Assistant (work package 103, step 2; rule G12 of concept
section 5.19): a room with ``guest_mode: false`` beside one without the key, while guest mode keeps
the home as it is. Every date is synthetic, in 2030, in Europe/Berlin.
"""

from __future__ import annotations

from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant

from custom_components.cave_heating.const import STORAGE_KEY
from tests.cave_heating import test_holiday_return_ha as returning
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room
from tests.cave_heating.test_guest_mode_ha import (
    AWAY_DELAY,
    END,
    GUEST,
    HOLIDAY,
    HOUR,
    MIN,
    OVER,
    PHONE,
    PHONE_2,
    START,
    T0,
    WARMUP_FROM,
    Notes,
    arm_holiday,
    has_started,
    occupied,
    phones,
    restart,
    switch,
    until,
)
from tests.cave_heating.test_holiday_return_ha import Flat

LIVING, STUDY, GUEST_ROOM = "climate.living_room_trv", "climate.study_trv", "climate.guest_trv"
CONTACT = "binary_sensor.study_window"
COMFORT, AWAY = 21.0, 16.0


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(T0)


@pytest.fixture
def notes(hass: HomeAssistant) -> Notes:
    return Notes(hass)


def heating(*, keyed: bool = True, **study: Any) -> dict[str, Any]:
    """The living room, a guest's room that never follows anybody, and the study, which follows
    the residents unless ``keyed`` is False."""
    if keyed:
        study["guest_mode"] = False
    return config(
        room("living_room", LIVING),
        room("study", STUDY, schedule="schedule.study", **study),
        room("guest_room", GUEST_ROOM, follows_away=False),
        presence=[PHONE, PHONE_2],
        guest_mode={"entity": GUEST},
        holiday={},
        timing={"debounce": 0},
    )


async def started(
    home: FakeHome,
    cfg: dict[str, Any] | None = None,
    *,
    guest: str = "on",
    at: str | None = "home",
) -> dict[str, FakeThermostat]:
    if at is not None:
        home.set(PHONE, at)
        home.set(PHONE_2, at)
    home.set(GUEST, guest)
    home.set("schedule.study", "on")
    home.set(CONTACT, "off")
    thermostats = {
        entity: await home.thermostat(entity, target=COMFORT, current=20.0)
        for entity in (LIVING, STUDY, GUEST_ROOM)
    }
    await home.start(cfg if cfg is not None else heating())
    return thermostats


def shown(home: FakeHome, room_id: str) -> tuple[str, float]:
    attributes = home.state(f"climate.cave_{room_id}").attributes
    return str(attributes["reason"]), float(attributes["temperature"])


def reasons(home: FakeHome) -> tuple[str, str, str]:
    """Living room, study, guest room."""
    living, study, guest = (shown(home, item)[0] for item in ("living_room", "study", "guest_room"))
    return living, study, guest


HEATED = ("comfort", "comfort", "comfort")
SET_BACK = ("comfort", "away", "comfort")


# --- side by side ---------------------------------------------------------------------------------


async def test_the_room_follows_the_phones_and_the_others_their_schedules(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    thermostats = await started(home)
    await phones(home, "not_home")
    await home.advance(freezer, AWAY_DELAY - MIN)
    assert reasons(home) == HEATED
    await home.advance(freezer, MIN)
    await home.advance(freezer, MIN)
    assert reasons(home) == SET_BACK
    assert occupied(home) == "on"
    assert shown(home, "study") == ("away", AWAY)
    assert thermostats[STUDY].target_temperature == AWAY
    assert thermostats[LIVING].target_temperature == COMFORT

    home.set(PHONE_2, "home")  # one phone back
    await home.settle()
    assert reasons(home) == HEATED
    await phones(home, "not_home")
    await home.advance(freezer, AWAY_DELAY - MIN)
    assert reasons(home) == HEATED, "the delay begins again"
    await home.advance(freezer, 2 * MIN)
    assert reasons(home) == SET_BACK


async def test_a_home_without_the_key_keeps_every_room_heated(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, heating(keyed=False))
    await phones(home, "not_home")
    await home.advance(freezer, 2 * HOUR)
    assert reasons(home) == HEATED
    assert home.runtime().diagnostics()["rooms"]["study"]["decision"]


async def test_with_guest_mode_off_it_is_away_when_the_home_is_and_not_before(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, guest="off")
    await phones(home, "not_home")
    await home.advance(freezer, AWAY_DELAY - MIN)
    assert reasons(home) == HEATED
    await home.advance(freezer, 2 * MIN)
    assert reasons(home) == ("away", "away", "comfort")


async def test_switched_off_in_an_empty_home_it_does_not_warm_up_for_the_homes_delay(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home)
    await phones(home, "not_home")
    await home.advance(freezer, HOUR)
    await switch(home, "off")
    assert occupied(home) == "on"
    assert reasons(home) == SET_BACK
    await home.advance(freezer, AWAY_DELAY)
    assert reasons(home) == ("away", "away", "comfort")


# --- what counts as gone --------------------------------------------------------------------------


async def test_a_lost_tracker_counts_as_home(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home)
    await switch(home, "unavailable", PHONE_2)
    home.set(PHONE, "not_home")
    await home.advance(freezer, 3 * HOUR)
    assert reasons(home) == HEATED


async def test_a_first_start_without_a_reading_sets_nothing_back(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, at=None)
    await home.advance(freezer, 3 * HOUR)
    assert reasons(home) == HEATED


async def test_a_first_start_with_nobody_home_waits_for_the_delay(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, at="not_home")
    assert reasons(home) == HEATED
    await home.advance(freezer, AWAY_DELAY + MIN)
    assert reasons(home) == SET_BACK


async def test_a_restart_keeps_the_room_set_back(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home)
    await phones(home, "not_home")
    await home.advance(freezer, HOUR)
    await restart(hass, home, heating(), starting=True)
    assert reasons(home) == SET_BACK
    await has_started(hass)
    assert reasons(home) == SET_BACK


async def test_the_key_added_and_taken_out_while_they_are_gone_counts_at_once(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, heating(keyed=False))
    await phones(home, "not_home")
    await home.advance(freezer, HOUR)
    await restart(hass, home, heating())
    assert reasons(home) == SET_BACK
    await restart(hass, home, heating(keyed=False))
    assert reasons(home) == HEATED


# --- what still applies in it ---------------------------------------------------------------------


async def test_an_override_set_in_it_waits_until_a_phone_is_back(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home)
    await phones(home, "not_home")
    await home.advance(freezer, HOUR)
    await hass.services.async_call(
        "climate",
        "set_temperature",
        {"entity_id": "climate.cave_study", "temperature": 23.0},
        blocking=True,
    )
    await switch(home, "off", "schedule.study")  # a schedule change does not end it
    assert shown(home, "study") == ("override", 23.0)
    await phones(home, "home")
    assert shown(home, "study") == ("override", 23.0)
    await switch(home, "on", "schedule.study")  # the next one after the return does
    assert shown(home, "study") == ("comfort", COMFORT)


async def test_a_window_pauses_it_and_the_mould_protection_raises_it(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await started(home, heating(windows=CONTACT))
    await phones(home, "not_home")
    await home.advance(freezer, HOUR)
    monkeypatch.setattr(home.runtime(), "_mould_floor", lambda _room, _now: 18.0)
    await switch(home, "on", CONTACT)
    await home.advance(freezer, 5 * MIN)
    assert shown(home, "study")[0] == "window"
    await switch(home, "off", CONTACT)
    await home.advance(freezer, 5 * MIN)
    assert shown(home, "study") == ("mould", 18.0)


async def test_the_sensor_correction_takes_it_for_a_setback(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """WP106: what was learnt at comfort is remembered, as in a home that is away."""
    sensor = "sensor.study_temperature"
    home.set(sensor, "19.0", unit_of_measurement="°C")
    await started(home, heating(temperature_sensor=sensor, sensor_correction=True))

    async def minutes(count: int) -> None:
        for _ in range(count):
            home.set(sensor, "19.0", unit_of_measurement="°C")
            await home.advance(freezer, MIN)

    def before_setback() -> float | None:
        kept = home.runtime().diagnostics()["rooms"]["study"]["sensor_correction"]
        value: float | None = kept["before_setback"]
        return value

    await minutes(60)
    assert before_setback() is None
    await phones(home, "not_home")
    await minutes(45)
    assert shown(home, "study")[0] == "away"
    assert before_setback() is not None


# --- a holiday that waits -------------------------------------------------------------------------


async def test_in_no_phase_of_a_waiting_holiday_does_it_get_the_holidays_temperature(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    await arm_holiday(hass)
    await phones(home, "not_home")
    for moment in (START - HOUR, START + HOUR, WARMUP_FROM + HOUR, END + HOUR, OVER + HOUR):
        await until(home, freezer, moment)
        assert reasons(home) == SET_BACK, moment
        assert shown(home, "study")[1] == AWAY, moment
    assert notes.warmed() == []
    assert home.state(HOLIDAY).state == "off"


async def test_guest_mode_off_in_the_holiday_it_is_on_holiday_as_every_room(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home)
    await arm_holiday(hass)
    await phones(home, "not_home")
    await until(home, freezer, START + HOUR)
    assert reasons(home) == SET_BACK
    await switch(home, "off")
    assert reasons(home) == ("holiday", "holiday", "comfort")
    await until(home, freezer, WARMUP_FROM + HOUR)
    assert reasons(home) == ("warmup", "warmup", "comfort")


async def test_it_asks_for_no_earlier_warm_up_while_the_holiday_waits(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """WP107: the living room is set back and cold, and by its model needs hours more than the
    lead; the other room is warm. No warm-up begins while guest mode is on. Switched off in a
    holiday, the room asks as any room."""
    freezer.move_to(returning.T0)
    flat = Flat(hass, home, freezer)
    cfg = returning.heating(living_room={"guest_mode": False})
    cfg["guest_mode"] = {"entity": GUEST}
    home.set(GUEST, "on")
    flat.air["bedroom"] = 20.0
    flat.short = {"living_room": 20.0}  # its radiator stays cold
    hass_storage[STORAGE_KEY] = flat.stored()
    await flat.start(cfg)
    await flat.until(returning.END - returning.NEEDED + HOUR)
    assert flat.reasons() == {"away", "eco"}
    assert home.runtime().holiday.begun == set()
    assert flat.told == []
    await switch(home, "off")
    assert flat.reasons() == {"warmup"}
    assert flat.told == [returning.TOLD]


async def test_the_preheat_waits_only_in_the_room_that_is_set_back(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(returning.T0)
    flat = Flat(hass, home, freezer)
    cfg = returning.heating(holiday=False, bedroom={"guest_mode": False})
    cfg["guest_mode"] = {"entity": GUEST}
    home.set(GUEST, "on")
    stored = flat.stored()
    stored["data"]["preheat"]["switch"] = True
    del stored["data"]["holiday"]
    hass_storage[STORAGE_KEY] = stored
    await flat.start(cfg)
    await home.advance(freezer, HOUR)
    comfort = (home.now() + 2 * HOUR).isoformat()
    for room_id in returning.ROOMS:
        home.set(f"schedule.{room_id}", "off", next_event=comfort)
    await home.settle()
    living, bedroom = (
        str(home.state(f"climate.cave_{room_id}").attributes["reason"])
        for room_id in returning.ROOMS
    )
    assert (living, bedroom) == ("preheat", "away")
    assert home.state("sensor.cave_bedroom_preheat").attributes["because"] == "away"
