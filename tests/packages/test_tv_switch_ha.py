"""F16 (concept section 23.2): "Switch on" in the TV's room and on the floor plan, in a running
Home Assistant with simulated time, against the stand-in TV of the music's tests, whose ``POWER``
toggles and whose state follows late."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant

from tests.packages.test_tv_welcome_ha import (
    FILE,
    HOUSEHOLD,
    OFF,
    TV,
    Home,
    set_up,
)
from tools import tv

ON = tv.ON_BUTTON
ROOMS = replace(HOUSEHOLD, rooms=("living",))
WITH_MUSIC = {**FILE, "room": "living"}
PLAIN = {"version": 1, "name": "Living room TV", "tv": TV, "room": "living"}


@pytest.fixture
def expected_lingering_tasks() -> bool:
    return False


@pytest.fixture
def house(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Home:
    freezer.move_to("2026-12-23 15:00:00+00:00")
    return Home(hass, freezer)


async def ready(house: Home, source: dict[str, Any] = PLAIN) -> None:
    await set_up(house, source, household=ROOMS, switched_on="welcome" in source)


def turned_on(house: Home) -> int:
    return len(house.done("turn_on"))


async def test_a_press_switches_a_tv_that_is_off_on_once(house: Home) -> None:
    await ready(house)

    await house.press(ON)
    await house.passes(seconds=30)

    assert house.services() == ["turn_on"]
    assert house.state() == "on"


@pytest.mark.parametrize("state", ["on", "unavailable", "unknown", None])
async def test_a_tv_that_is_not_exactly_off_gets_nothing(house: Home, state: str | None) -> None:
    await ready(house)
    await house.put(TV, state)

    await house.press(ON)
    await house.passes(seconds=30)

    assert house.services() == []


async def test_a_second_press_does_nothing_while_the_state_lags(house: Home) -> None:
    await ready(house)
    house.follows = None  # the state stays `off` for as long as the test looks

    await house.press(ON)
    for seconds in (1, 8, 10):
        await house.passes(seconds=seconds)
        await house.press(ON)
    assert turned_on(house) == 1

    await house.passes(seconds=2)  # the 20 seconds are over
    await house.press(ON)
    assert turned_on(house) == 2


async def test_on_just_after_off_waits_for_the_off_to_finish_and_stays_on(house: Home) -> None:
    await ready(house)
    await house.put(TV, "on")
    house.screen_on = True

    await house.press(OFF)
    await house.passes(seconds=4)
    assert house.state() == "off"
    await house.press(ON)
    assert turned_on(house) == 0, "the run of the off has not ended"
    await house.passes(seconds=60)

    assert house.services() == ["turn_off", "turn_on"]
    assert house.state() == "on"


async def test_an_off_pressed_while_on_waits_wins(house: Home) -> None:
    await ready(house)
    await house.put(TV, "on")
    house.screen_on = True
    await house.press(OFF)
    await house.passes(seconds=4)

    await house.press(ON)
    await house.press(OFF)
    await house.passes(seconds=60)

    assert house.services() == ["turn_off"]


async def test_the_music_that_has_just_sent_the_key_is_not_followed_by_a_press(
    house: Home,
) -> None:
    await ready(house, WITH_MUSIC)
    house.follows = None

    await house.arrive()
    await house.passes(seconds=3)
    await house.press(ON)

    assert turned_on(house) == 1, "only the music's key"
    await house.passes(seconds=30)  # its run has given up, and the key cannot arrive any more
    await house.press(ON)
    assert turned_on(house) == 2


async def test_somebody_coming_home_just_after_a_press_starts_no_music(house: Home) -> None:
    await ready(house, WITH_MUSIC)
    house.follows = None

    await house.press(ON)
    await house.passes(seconds=3)
    await house.arrive()
    await house.passes(seconds=60)

    assert house.services() == ["turn_on"]


async def test_a_reload_within_the_lag_allows_no_second_key(house: Home) -> None:
    await ready(house)
    house.follows = None
    await house.press(ON)
    await house.passes(seconds=1)

    await house.hass.services.async_call(
        "automation", "turn_off", {"entity_id": tv.ON_AUTOMATION}, blocking=True
    )
    await house.hass.services.async_call(
        "automation", "turn_on", {"entity_id": tv.ON_AUTOMATION}, blocking=True
    )
    await house.press(ON)

    assert turned_on(house) == 1
    (on,) = [item for item in made(PLAIN) if item["id"] == "cave_tv_on"]
    assert on["trace"] == {"stored_traces": 0}


def made(source: dict[str, Any], placed: bool = False) -> list[dict[str, Any]]:
    parsed = replace(tv.parse(source, household=ROOMS), placed=placed)
    found = tv.automations(parsed, ROOMS)
    loaded: list[dict[str, Any]] = yaml.safe_load(tv.render_automations(found))
    return loaded


def test_only_a_tv_in_a_room_or_on_the_plan_gets_the_automation() -> None:
    nowhere = {key: value for key, value in FILE.items() if key != "welcome"}

    assert "cave_tv_on" not in [item["id"] for item in made(nowhere)]
    assert "cave_tv_on" not in str(made(FILE)), "the music asks after it only where it is"
    for switchable in (made(PLAIN), made(nowhere, placed=True)):
        assert [item["id"] for item in switchable] == ["cave_tv_off", "cave_tv_on"]


def test_nothing_of_the_system_presses_switch_on() -> None:
    items = made({**WITH_MUSIC, "notify": "notify.tv"}, placed=True)

    named = [item["id"] for item in items if ON in yaml.safe_dump(item)]

    assert named == ["cave_tv_on"], "no automation presses it; this one only listens"
    on = next(item for item in items if item["id"] == "cave_tv_on")
    assert on["triggers"] == [{"trigger": "button.pressed", "target": {"entity_id": [ON]}}]
    assert ON not in yaml.safe_dump(on["actions"])
