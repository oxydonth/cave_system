"""On our way with the real automations (work package 109, Z4 and Z5): the real ``cave_heating``
beside the automations the generators make for the lamps, the camera and the TV's music. While the
rooms warm up for somebody who is coming, none of them takes the home for occupied; the arrival
itself is one for all of them. Simulated time; every name and place is invented.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant

from tests.packages.test_guest_mode_ha import (
    DETECTION,
    HALL,
    HEATING,
    MIN,
    OCCUPIED,
    PHONE,
    TV,
    ZONE,
    passes,
    set_up,
    settle,
)

FILE = HEATING | {"holiday": {}}
WAY, ROOM = "switch.cave_on_our_way", "climate.cave_living_room"
MODE, HOLIDAY = "select.cave_home_mode", "sensor.cave_holiday"


@pytest.fixture
def expected_lingering_tasks() -> bool:
    return True


@pytest.mark.parametrize("how", ["presence", "mode", "holiday"])
async def test_only_the_arrival_lights_the_lamp_and_starts_the_music(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, how: str
) -> None:
    home, stand = await set_up(hass, freezer, at=16, guest="off", phone="not_home", file=FILE)

    async def call(domain: str, service: str, entity: str, **data: str) -> None:
        await hass.services.async_call(
            domain, service, {"entity_id": entity, **data}, blocking=True
        )
        await settle()

    def shown(entity: str) -> str:
        state = hass.states.get(entity)
        assert state is not None, entity
        return state.state

    if how == "mode":
        await call("select", "select_option", MODE, option="away")
    if how == "holiday":
        start = datetime(2030, 1, 8, 16, 30, tzinfo=ZONE)
        for which, moment in (("start", start), ("end", start + timedelta(days=9))):
            await call(
                "datetime",
                "set_value",
                f"datetime.cave_holiday_{which}",
                datetime=moment.isoformat(),
            )
        # The stand records every switch of the home, so the holiday's own is set directly.
        runtime = hass.config_entries.async_entries("cave_heating")[0].runtime_data
        runtime.turn(runtime._holiday, "holiday", True)
        await settle()
    await passes(hass, freezer, timedelta(hours=1))
    home.set(HALL, "off")
    stand.calls.clear()
    before = {entity: shown(entity) for entity in (OCCUPIED, MODE, HOLIDAY, DETECTION)}
    assert before == {
        OCCUPIED: "off",
        MODE: "away" if how == "mode" else "auto",
        HOLIDAY: "holiday" if how == "holiday" else "off",
        DETECTION: "on",
    }

    runtime = hass.config_entries.async_entries("cave_heating")[0].runtime_data
    runtime.turn(runtime._on_our_way, "on_our_way", True)
    await settle()
    room = hass.states.get(ROOM)
    assert room is not None
    assert (shown(WAY), room.attributes["reason"]) == ("on", "warmup")
    await passes(hass, freezer, timedelta(hours=1))
    assert stand.calls == []
    assert {entity: shown(entity) for entity in before} == before

    home.set(PHONE, "home")
    await passes(hass, freezer, MIN)
    assert (shown(WAY), shown(OCCUPIED), shown(DETECTION)) == ("off", "on", "off")
    assert stand.of(HALL) == ["turn_on"]
    assert "turn_on" in stand.of(TV)
