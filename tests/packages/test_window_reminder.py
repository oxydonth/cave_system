"""How "Window left open" goes beside the window-open reminder (concept section 5.10, W10).

While ``switch.cave_window_reminder`` is ``on`` or ``off``, the package leaves out the rooms named
in its attribute ``rooms``: the reminder tells of their windows itself. While the switch is
unavailable, or does not exist, every room's "Window left open" works as before. The switch and
the rooms' window-pause sensors are stand-ins with the entity IDs of concept section 5.2.
"""

from datetime import timedelta

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant

from tests.cave_heating.fakes import FakeHome, config, room
from tests.packages.helpers import Shown, advance, in_area, load_package

SWITCH = "switch.cave_window_reminder"
BATHROOM = "binary_sensor.cave_bathroom_window_open"
LIVING = "binary_sensor.cave_living_room_window_open"
BATHROOM_TEXT = "Bad: the heating has been paused for more than 30 minutes because a window is open"
LIVING_TEXT = (
    "Wohnzimmer: the heating has been paused for more than 30 minutes because a window is open"
)


@pytest.fixture
async def shown(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Shown:
    """Two rooms with a window pause, both closed, then the package."""
    in_area(hass, BATHROOM, "Bad")
    in_area(hass, LIVING, "Wohnzimmer")
    hass.states.async_set(BATHROOM, "off")
    hass.states.async_set(LIVING, "off")
    return await load_package(hass, freezer)


def reminder(hass: HomeAssistant, state: str, rooms: list[str] | None = None) -> None:
    attributes = {} if rooms is None else {"rooms": rooms}
    hass.states.async_set(SWITCH, state, attributes)


async def both_open_for_31_minutes(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    hass.states.async_set(BATHROOM, "on")
    hass.states.async_set(LIVING, "on")
    await advance(hass, freezer, 31)


@pytest.mark.parametrize("state", ["on", "off"])
async def test_a_room_the_reminder_covers_gets_no_window_left_open(
    hass: HomeAssistant, shown: Shown, freezer: FrozenDateTimeFactory, state: str
) -> None:
    reminder(hass, state, ["bathroom"])
    await both_open_for_31_minutes(hass, freezer)
    assert shown.titles == ["Window left open"]
    assert shown.messages == [LIVING_TEXT], "the room not named is told as before"


@pytest.mark.parametrize("state", ["unavailable", "unknown", None])
async def test_with_the_switch_unavailable_or_missing_every_room_is_told_as_before(
    hass: HomeAssistant, shown: Shown, freezer: FrozenDateTimeFactory, state: str | None
) -> None:
    if state is not None:
        reminder(hass, state, ["bathroom"])
    await both_open_for_31_minutes(hass, freezer)
    assert shown.messages == [BATHROOM_TEXT, LIVING_TEXT]


async def test_a_covered_rooms_entry_from_before_the_switch_appeared_is_dismissed(
    hass: HomeAssistant, shown: Shown, freezer: FrozenDateTimeFactory
) -> None:
    await both_open_for_31_minutes(hass, freezer)
    assert shown.messages == [BATHROOM_TEXT, LIVING_TEXT]
    reminder(hass, "on", ["bathroom"])
    await advance(hass, freezer, 1)
    assert shown.messages == [LIVING_TEXT]
    assert "cave_windows_binary_sensor.cave_bathroom_window_open" in shown.removed


async def test_a_switch_that_names_no_rooms_leaves_every_room_as_before(
    hass: HomeAssistant, shown: Shown, freezer: FrozenDateTimeFactory
) -> None:
    reminder(hass, "on", [])
    await both_open_for_31_minutes(hass, freezer)
    assert shown.messages == [BATHROOM_TEXT, LIVING_TEXT]


async def test_a_switch_that_becomes_unavailable_brings_the_room_back(
    hass: HomeAssistant, shown: Shown, freezer: FrozenDateTimeFactory
) -> None:
    reminder(hass, "on", ["bathroom", "living_room"])
    await both_open_for_31_minutes(hass, freezer)
    assert shown.messages == []
    reminder(hass, "unavailable")
    await advance(hass, freezer, 1)
    assert shown.messages == [BATHROOM_TEXT, LIVING_TEXT]


async def test_with_the_real_integration_the_reminder_takes_the_place_of_window_left_open(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """cave_heating's own switch and reminder, through the package's real script.cave_notify:
    the reminder is shown at 20 minutes, "Window left open" never, and the closing removes it."""
    await home.thermostat("climate.trv", target=21.0)
    home.set("binary_sensor.window", "off")
    await home.start(
        config(
            room("living_room", "climate.trv", name="Wohnzimmer", windows=["binary_sensor.window"]),
            window_reminder={},
        )
    )
    shown = await load_package(hass)
    await home.advance(freezer, timedelta(minutes=1))
    assert home.state(SWITCH).attributes["rooms"] == ["living_room"]

    home.set("binary_sensor.window", "on")
    await home.advance(freezer, timedelta(minutes=21))
    assert shown.titles == ["Window open"]
    assert list(shown.current) == ["cave_heating_window_living_room"]
    await home.advance(freezer, timedelta(minutes=15))
    assert home.state(LIVING).state == "on", "the room's window pause, over 30 minutes"
    assert shown.titles == ["Window open"], "no Window left open for a covered room"

    home.set("binary_sensor.window", "off")
    await home.advance(freezer, timedelta(minutes=1))
    assert shown.current == {}
