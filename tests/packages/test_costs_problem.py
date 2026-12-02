"""The costs' problem sensor through the notifications package (rule K11).

``binary_sensor.cave_costs_problem`` of the real ``cave_costs`` is reported like a room's problem
sensor: after the package's delay, with the sensor's messages, and taken back when the problem
is solved. A home without costs has no such sensor and so no such notification.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from tests.packages.helpers import advance, load_package

HEATING = {
    "version": 1,
    "rooms": [{"id": "bedroom", "name": "Schlafzimmer", "trvs": [{"entity": "climate.x"}]}],
}
COSTS = {
    "version": 1,
    "reference_date": "12-31",
    "readings": {"max_units_per_day": 20},
    "radiators": [
        {
            "id": "bedroom_wall",
            "room": "bedroom",
            "allocator": {"serial": "1", "from": "2020-10-01"},
        }
    ],
}


async def start(hass: HomeAssistant) -> None:
    def write() -> None:
        for name, data in (("heating.yaml", HEATING), ("costs.yaml", COSTS)):
            path = Path(hass.config.path("cave", ".applied", name))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(yaml.safe_dump(data), encoding="utf-8")

    await hass.async_add_executor_job(write)
    assert await async_setup_component(hass, "cave_costs", {"cave_costs": None})
    await hass.async_block_till_done()


async def record(hass: HomeAssistant, value: int, time: str | None = None) -> None:
    data: dict[str, object] = {"radiator": "bedroom_wall", "value": value}
    if time:
        data["time"] = time
    await hass.services.async_call("cave_costs", "record_reading", data, blocking=True)


async def test_a_held_reading_is_reported_after_the_delay_and_taken_back(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    await start(hass)
    shown = await load_package(hass, freezer)
    await record(hass, 100, "2026-01-01T10:00:00+00:00")
    await record(hass, 5000)  # far more than 20 units a day since 1 January: held
    assert hass.states.get("binary_sensor.cave_costs_problem").state == "on"  # type: ignore[union-attr]

    await advance(hass, freezer, 9)
    assert shown.current == {}
    await advance(hass, freezer, 3)
    assert shown.titles == ["Heating problem"]
    (message,) = shown.messages
    assert message.startswith("Heating costs Problem: bedroom_wall: the reading 5000 of ")
    assert message.endswith("is held as implausible until it is confirmed or corrected")

    await hass.services.async_call(
        "cave_costs", "confirm_reading", {"radiator": "bedroom_wall"}, blocking=True
    )
    await advance(hass, freezer, 1)
    assert shown.current == {}
