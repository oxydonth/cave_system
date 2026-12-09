"""The week of a room's schedule helper on its reason sensor (concept section 5.2, ``week``).

The dashboard's week plan (concept section 6) renders this attribute; templates cannot read a
schedule helper's week themselves. The pure conversion is tested first, then the sensor in Home
Assistant with the real schedule integration, its helpers created and edited through the same
websocket commands as the UI uses.
"""

from __future__ import annotations

from datetime import time
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components.cave_heating.week import WEEKDAYS, week_from_schedule
from tests.cave_heating.fakes import FakeHome, config, room

REASON = "sensor.cave_living_room_reason"
ALL_DAY = [{"from": "00:00:00", "to": "24:00:00"}]
WORKDAY = [{"from": "17:00:00", "to": "22:00:00"}, {"from": "06:00:00", "to": "08:00:00"}]


# --- the conversion ---------------------------------------------------------------------------


def test_the_week_lists_each_day_in_order_with_its_periods_sorted() -> None:
    answer = {
        "monday": [
            {"from": time(17, 0), "to": time(22, 30)},
            {"from": time(6, 0), "to": time(8, 0)},
        ],
        "saturday": [{"from": time(8, 0), "to": time.max}],
    }

    week = week_from_schedule(answer)

    assert week is not None
    assert list(week) == list(WEEKDAYS)
    assert week["monday"] == ["06:00-08:00", "17:00-22:30"]
    assert week["saturday"] == ["08:00-24:00"]
    assert week["tuesday"] == []
    assert week["sunday"] == []


@pytest.mark.parametrize(
    ("start", "end", "shown"),
    [
        ("06:00:00", "24:00:00", "06:00-24:00"),
        ("06:30", "07:45", "06:30-07:45"),
        (time(6, 0, 30), time(7, 0), "06:00:30-07:00"),
    ],
)
def test_times_arrive_as_times_or_as_their_text(start: Any, end: Any, shown: str) -> None:
    week = week_from_schedule({"friday": [{"from": start, "to": end, "data": {"x": 1}}]})

    assert week is not None
    assert week["friday"] == [shown]


@pytest.mark.parametrize(
    "answer",
    [
        None,
        [],
        {"monday": "06:00-08:00"},
        {"monday": ["06:00"]},
        {"monday": [{"from": "06:00:00"}]},
        {"monday": [{"from": "6 o'clock", "to": "08:00:00"}]},
        {"monday": [{"from": "25:00:00", "to": "26:00:00"}]},
    ],
)
def test_an_answer_that_is_not_a_week_gives_none(answer: Any) -> None:
    assert week_from_schedule(answer) is None


# --- in Home Assistant ------------------------------------------------------------------------


async def _helper(
    hass: HomeAssistant, ws: WebSocketGenerator, name: str, **days: list[dict[str, str]]
) -> dict[str, Any]:
    client = await ws(hass)
    await client.send_json_auto_id({"type": "schedule/create", "name": name, **days})
    reply = await client.receive_json()
    assert reply["success"], reply
    await hass.async_block_till_done()
    item: dict[str, Any] = reply["result"]
    return item


async def _edit(
    hass: HomeAssistant, ws: WebSocketGenerator, item: dict[str, Any], **days: list[Any]
) -> None:
    client = await ws(hass)
    unchanged = {day: item.get(day, []) for day in WEEKDAYS}
    await client.send_json_auto_id(
        {
            "type": "schedule/update",
            "schedule_id": item["id"],
            "name": item["name"],
            **unchanged,
            **days,
        }
    )
    reply = await client.receive_json()
    assert reply["success"], reply
    item.update(days)
    await hass.async_block_till_done()


async def _start(home: FakeHome, schedule: str | None) -> None:
    await home.thermostat("climate.trv", target=21.0)
    fields = {"schedule": schedule} if schedule else {}
    await home.start(config(room("living_room", "climate.trv", **fields)))


@pytest.fixture
def expected_lingering_timers() -> bool:
    """A schedule helper keeps a timer for its next change, which may outlive the test."""
    return True


def _other_day() -> str:
    """A weekday that is not today, so that editing it changes neither state nor next event."""
    return WEEKDAYS[(dt_util.now().weekday() + 3) % 7]


async def test_the_reason_sensor_shows_the_week_of_the_rooms_schedule_helper(
    hass: HomeAssistant, home: FakeHome, hass_ws_client: WebSocketGenerator
) -> None:
    assert await async_setup_component(hass, "schedule", {})
    await _helper(
        hass,
        hass_ws_client,
        "living_room_heating",
        monday=WORKDAY,
        saturday=[{"from": "08:00:00", "to": "24:00:00"}],
    )
    await _start(home, "schedule.living_room_heating")
    await home.settle()

    week = home.state(REASON).attributes["week"]

    assert week == {
        "monday": ["06:00-08:00", "17:00-22:00"],
        "tuesday": [],
        "wednesday": [],
        "thursday": [],
        "friday": [],
        "saturday": ["08:00-24:00"],
        "sunday": [],
    }


async def test_an_edit_that_changes_no_state_still_changes_the_week(
    hass: HomeAssistant, home: FakeHome, hass_ws_client: WebSocketGenerator
) -> None:
    """The helper is on all week; editing another day leaves its state and its next event as
    they were, so only Home Assistant's ``state_reported`` says that it was written."""
    assert await async_setup_component(hass, "schedule", {})
    item = await _helper(
        hass, hass_ws_client, "living_room_heating", **{day: ALL_DAY for day in WEEKDAYS}
    )
    await _start(home, "schedule.living_room_heating")
    await home.settle()
    before = hass.states.get("schedule.living_room_heating")
    assert before is not None
    day = _other_day()
    assert home.state(REASON).attributes["week"][day] == ["00:00-24:00"]

    await _edit(hass, hass_ws_client, item, **{day: [{"from": "06:00:00", "to": "08:00:00"}]})

    after = hass.states.get("schedule.living_room_heating")
    assert after is not None
    assert (after.state, after.attributes) == (before.state, before.attributes)
    assert home.state(REASON).attributes["week"][day] == ["06:00-08:00"]


async def test_a_room_without_a_schedule_helper_has_no_week(
    hass: HomeAssistant, home: FakeHome
) -> None:
    """A room without a schedule, or with an input_boolean as its schedule, shows none."""
    home.set("input_boolean.living_schedule", "on")
    await home.thermostat("climate.trv", target=21.0)
    await home.thermostat("climate.trv_2", target=21.0)
    await home.start(
        config(
            room("living_room", "climate.trv", schedule="input_boolean.living_schedule"),
            room("hall", "climate.trv_2"),
        )
    )
    await home.settle()

    assert "week" not in home.state(REASON).attributes
    assert "week" not in home.state("sensor.cave_hall_reason").attributes
    assert home.state(REASON).state == "comfort"


async def test_a_helper_that_appears_later_is_read_when_it_appears(
    hass: HomeAssistant, home: FakeHome, hass_ws_client: WebSocketGenerator
) -> None:
    """Before the helper exists the week is not known; the helper's first state brings it."""
    await _start(home, "schedule.living_room_heating")
    await home.settle()
    assert home.state(REASON).attributes["week"] is None

    assert await async_setup_component(hass, "schedule", {})
    await _helper(hass, hass_ws_client, "living_room_heating", tuesday=WORKDAY)
    await home.settle()

    assert home.state(REASON).attributes["week"]["tuesday"] == ["06:00-08:00", "17:00-22:00"]


async def test_a_reload_follows_the_rooms_new_schedule(
    hass: HomeAssistant, home: FakeHome, hass_ws_client: WebSocketGenerator
) -> None:
    """Another helper by a reload shows its week, and the old one's edits no longer count; no
    schedule removes the attribute."""
    assert await async_setup_component(hass, "schedule", {})
    first = await _helper(hass, hass_ws_client, "first", wednesday=WORKDAY)
    await _helper(hass, hass_ws_client, "second", thursday=WORKDAY)
    await _start(home, "schedule.first")
    await home.settle()
    assert home.state(REASON).attributes["week"]["wednesday"] == ["06:00-08:00", "17:00-22:00"]

    await home.reload(config(room("living_room", "climate.trv", schedule="schedule.second")))
    await home.settle()
    week = home.state(REASON).attributes["week"]
    assert week["wednesday"] == []
    assert week["thursday"] == ["06:00-08:00", "17:00-22:00"]

    await _edit(hass, hass_ws_client, first, friday=WORKDAY)
    assert home.state(REASON).attributes["week"]["friday"] == []

    await home.reload(config(room("living_room", "climate.trv")))
    await home.settle()
    assert "week" not in home.state(REASON).attributes


async def test_a_removed_helper_makes_the_week_unknown(
    hass: HomeAssistant, home: FakeHome, hass_ws_client: WebSocketGenerator
) -> None:
    assert await async_setup_component(hass, "schedule", {})
    item = await _helper(hass, hass_ws_client, "living_room_heating", friday=WORKDAY)
    await _start(home, "schedule.living_room_heating")
    await home.settle()
    assert home.state(REASON).attributes["week"] is not None

    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "schedule/delete", "schedule_id": item["id"]})
    assert (await client.receive_json())["success"]
    await home.settle()

    assert home.state(REASON).attributes["week"] is None


async def test_the_week_is_not_recorded(
    hass: HomeAssistant, home: FakeHome, hass_ws_client: WebSocketGenerator
) -> None:
    """The recorder leaves the attribute out: it says nothing about the past."""
    assert await async_setup_component(hass, "schedule", {})
    await _helper(hass, hass_ws_client, "living_room_heating", monday=WORKDAY)
    await _start(home, "schedule.living_room_heating")
    await home.settle()
    entity = next(
        entity
        for entity in hass.data["entity_components"]["sensor"].entities
        if entity.entity_id == REASON
    )

    assert "week" in home.state(REASON).attributes
    assert "week" in entity._Entity__combined_unrecorded_attributes  # noqa: SLF001
