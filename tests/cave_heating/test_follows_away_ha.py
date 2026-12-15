"""A room kept out of the away setback (``follows_away: false``, concept sections 5.1 and 5.3,
row 5) through Home Assistant: the owner's guest room, at eco (8 °C) all the time and at comfort
(24 °C) while its guest switch, an input_boolean used as its schedule, is on, also while the home
is away. The rule itself is tested in test_follows_away.py."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall

from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room

SEC = timedelta(seconds=1)
MIN = timedelta(minutes=1)
LIVING = "climate.cave_living_room"
GUEST = "climate.cave_guest_room"
GUEST_MODE = "input_boolean.guest_mode"
MODE = "select.cave_home_mode"
OCCUPIED = "binary_sensor.cave_home_occupied"


def shown(home: FakeHome, climate: str) -> tuple[float, str, str]:
    """The room thermostat's target, preset and reason."""
    attributes = home.state(climate).attributes
    return attributes["temperature"], attributes["preset_mode"], attributes["reason"]


async def call(hass: HomeAssistant, domain: str, service: str, **data: Any) -> None:
    await hass.services.async_call(domain, service, data, blocking=True)


async def two_rooms(home: FakeHome, follows_away: bool | None) -> tuple[FakeThermostat, ...]:
    """The living room on its schedule (on), and the guest room with its guest switch (off);
    ``follows_away`` of the guest room, ``None`` leaves the key out."""
    living = await home.thermostat("climate.wohnzimmer", target=21.0)
    guest = await home.thermostat("climate.gast", target=8.0)
    home.set("schedule.living", "on")
    home.set(GUEST_MODE, "off")
    home.set("person.max", "home")
    key = {} if follows_away is None else {"follows_away": follows_away}
    await home.start(
        config(
            room("living_room", "climate.wohnzimmer", schedule="schedule.living"),
            room(
                "guest_room",
                "climate.gast",
                schedule=GUEST_MODE,
                comfort_temperature=24.0,
                eco_temperature=8.0,
                **key,
            ),
            presence=["person.max"],
            away_delay="00:10:00",
        )
    )
    return living, guest


async def gone(home: FakeHome, freezer: FrozenDateTimeFactory) -> None:
    """Nobody home for the away delay."""
    home.set("person.max", "not_home")
    await home.advance(freezer, 10 * MIN + SEC)
    assert home.state(OCCUPIED).state == "off"


@pytest.mark.parametrize("cause", ["presence", "home_mode"])
async def test_the_guest_room_keeps_its_schedule_while_the_home_is_away(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, cause: str
) -> None:
    """Eco while the guest switch is off, comfort while it is on, whether the home is away by
    presence or by the home mode; the living room drops to the away temperature as before, and
    the reason sensor shows comfort and eco as usual."""
    living, guest = await two_rooms(home, follows_away=False)
    assert shown(home, GUEST) == (8.0, "eco", "eco")
    if cause == "presence":
        await gone(home, freezer)
    else:
        await call(hass, "select", "select_option", entity_id=MODE, option="away")
    await home.advance(freezer, 3 * SEC)
    assert shown(home, LIVING) == (16.0, "away", "away")
    assert living.commands[-1] == ("set_temperature", {"temperature": 16.0})
    assert shown(home, GUEST) == (8.0, "eco", "eco")
    assert home.state("sensor.cave_guest_room_reason").state == "eco"
    guest.commands.clear()
    home.set(GUEST_MODE, "on")
    await home.advance(freezer, 3 * SEC)
    assert shown(home, GUEST) == (24.0, "comfort", "comfort")
    assert home.state("sensor.cave_guest_room_reason").state == "comfort"
    assert guest.commands == [("set_temperature", {"temperature": 24.0})]
    assert shown(home, LIVING) == (16.0, "away", "away")
    home.set(GUEST_MODE, "off")
    await home.advance(freezer, 3 * SEC)
    assert shown(home, GUEST) == (8.0, "eco", "eco")
    assert guest.commands[-1] == ("set_temperature", {"temperature": 8.0})


@pytest.mark.parametrize("follows_away", [None, True])
async def test_a_room_that_follows_away_is_set_back_as_before(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, follows_away: bool | None
) -> None:
    """Without the key, or with ``true``: the away temperature, guest switch on or off."""
    _, guest = await two_rooms(home, follows_away=follows_away)
    await gone(home, freezer)
    assert shown(home, GUEST) == (16.0, "away", "away")
    home.set(GUEST_MODE, "on")
    await home.advance(freezer, 3 * SEC)
    assert shown(home, GUEST) == (16.0, "away", "away")
    assert guest.commands[-1] == ("set_temperature", {"temperature": 16.0})


async def test_an_override_in_the_guest_room_ends_at_its_next_schedule_change_while_away(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """An override set while the home is away waits for someone home before a schedule change
    ends it (section 5.3), so that the flat can be pre-heated from the phone. The guest room is
    never away: its override ends at the next change of its guest switch, as at home."""
    await two_rooms(home, follows_away=False)
    await gone(home, freezer)
    await call(hass, "climate", "set_temperature", entity_id=GUEST, temperature=20)
    assert shown(home, GUEST) == (20.0, "none", "override")
    home.set(GUEST_MODE, "on")
    await home.advance(freezer, 3 * SEC)
    assert shown(home, GUEST) == (24.0, "comfort", "comfort")


@pytest.mark.parametrize("hand", ["boost", "override"])
async def test_the_home_mode_away_by_hand_ends_no_hand_action_in_the_guest_room(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, hand: str
) -> None:
    """Leaving now does not reach a room with ``follows_away: false`` (section 5.3): a guest's
    boost or own temperature is kept, while the living room's ends as before; ``off`` by hand
    still ends it."""
    await two_rooms(home, follows_away=False)
    for climate in (LIVING, GUEST):
        if hand == "boost":
            await call(hass, "cave_heating", "boost", entity_id=climate)
        else:
            await call(hass, "climate", "set_temperature", entity_id=climate, temperature=20)
    await call(hass, "select", "select_option", entity_id=MODE, option="away")
    await home.advance(freezer, 3 * SEC)
    assert shown(home, LIVING)[2] == "away"
    assert shown(home, GUEST)[2] == hand
    await call(hass, "select", "select_option", entity_id=MODE, option="off")
    await call(hass, "select", "select_option", entity_id=MODE, option="auto")
    await home.advance(freezer, 3 * SEC)
    assert shown(home, GUEST) == (8.0, "eco", "eco")


async def test_the_home_mode_away_by_hand_discards_no_dial_change_settling_in_the_guest_room(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """A dial turned in the guest room shortly before Leaving now is still adopted as its
    override (section 5.3), while one turned in the living room is discarded, as before."""
    living, guest = await two_rooms(home, follows_away=False)
    await home.advance(freezer, 6 * MIN)  # past the start's exemption window (section 5.5)
    living.turn_dial(23.0)
    guest.turn_dial(20.0)
    await home.advance(freezer, 10 * SEC)
    await call(hass, "select", "select_option", entity_id=MODE, option="away")
    await home.advance(freezer, 2 * MIN)  # past manual_settle (45 seconds)
    assert shown(home, GUEST) == (20.0, "none", "override")
    assert shown(home, LIVING) == (16.0, "away", "away")


async def holiday_home(hass: HomeAssistant, home: FakeHome, follows_away: bool | None) -> list[str]:
    """The living room without a schedule and the guest room (guest switch off), with
    ``holiday: {}`` and no presence, so that the warm-up lasts until its end; a holiday from now
    for 10 hours, set on the dashboard: its warm-up begins in 3 hours (a lead of 7). Returns
    the messages sent through ``script.cave_notify``."""
    told: list[str] = []

    async def notify(call: ServiceCall) -> None:
        told.append(call.data["message"])

    hass.services.async_register("script", "cave_notify", notify)
    await home.thermostat("climate.wohnzimmer", target=21.0)
    await home.thermostat("climate.gast", target=8.0)
    home.set(GUEST_MODE, "off")
    key = {} if follows_away is None else {"follows_away": follows_away}
    await home.start(
        config(
            room("living_room", "climate.wohnzimmer"),
            room(
                "guest_room",
                "climate.gast",
                name="Gästezimmer",
                schedule=GUEST_MODE,
                comfort_temperature=24.0,
                eco_temperature=8.0,
                **key,
            ),
            holiday={},
        )
    )
    now = home.now()
    for entity_id, value in (
        ("datetime.cave_holiday_start", now),
        ("datetime.cave_holiday_end", now + timedelta(hours=10)),
    ):
        await call(hass, "datetime", "set_value", entity_id=entity_id, datetime=value)
    await call(hass, "switch", "turn_on", entity_id="switch.cave_holiday")
    return told


async def test_the_holiday_and_its_warm_up_leave_the_guest_room_on_its_schedule(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The owner's decision: a room with ``follows_away: false`` is kept out of the holiday
    (row 4b) and its warm-up (row 4c) as out of away, so guests can have their 24 °C while the
    owners are on holiday; the warm-up's message names it (H7)."""
    told = await holiday_home(hass, home, follows_away=False)
    await home.advance(freezer, 3 * SEC)
    assert shown(home, LIVING) == (8.0, "away", "holiday")
    assert shown(home, GUEST) == (8.0, "eco", "eco")
    home.set(GUEST_MODE, "on")
    await home.advance(freezer, 3 * SEC)
    assert shown(home, GUEST) == (24.0, "comfort", "comfort")
    assert home.state("sensor.cave_guest_room_reason").state == "comfort"
    await home.advance(freezer, timedelta(hours=3))
    assert shown(home, LIVING) == (26.0, "boost", "warmup")
    assert shown(home, GUEST) == (24.0, "comfort", "comfort")
    home.set(GUEST_MODE, "off")
    await home.advance(freezer, 3 * SEC)
    assert shown(home, GUEST) == (8.0, "eco", "eco")
    (message,) = told
    assert "heats to 26 °C until " in message
    assert message.endswith(
        ", except Gästezimmer, which keeps its schedule. Then the rooms follow their schedule "
        "again."
    )


@pytest.mark.parametrize("follows_away", [None, True])
async def test_with_the_key_unset_or_true_the_holiday_holds_the_room_as_before(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, follows_away: bool | None
) -> None:
    told = await holiday_home(hass, home, follows_away=follows_away)
    home.set(GUEST_MODE, "on")
    await home.advance(freezer, 3 * SEC)
    assert shown(home, GUEST) == (8.0, "away", "holiday")
    await home.advance(freezer, timedelta(hours=3))
    assert shown(home, GUEST) == (26.0, "boost", "warmup")
    (message,) = told
    assert "except" not in message


async def test_a_reload_that_sets_the_key_takes_the_room_out_of_away_at_once(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await two_rooms(home, follows_away=None)
    await gone(home, freezer)
    assert shown(home, GUEST) == (16.0, "away", "away")
    await home.reload(
        config(
            room("living_room", "climate.wohnzimmer", schedule="schedule.living"),
            room("guest_room", "climate.gast", schedule=GUEST_MODE, follows_away=False),
            presence=["person.max"],
            away_delay="00:10:00",
        )
    )
    await home.advance(freezer, 3 * SEC)
    assert shown(home, GUEST) == (8.0, "eco", "eco")
    assert shown(home, LIVING) == (16.0, "away", "away")
