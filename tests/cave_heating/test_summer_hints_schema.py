"""``summer_hints:`` and ``damp_in_summer`` in ``heating.yaml`` (concept sections 5.1, 5.15)."""

from __future__ import annotations

from datetime import time
from typing import Any

import pytest

from custom_components.cave_heating.schema import ConfigError, parse
from custom_components.cave_heating.summer_hints import SummerHintsConfig
from tests.cave_heating.fakes import config, room


def cellar(**fields: Any) -> dict[str, Any]:
    return {
        "id": "cellar",
        "name": "Cellar",
        "temperature_sensor": "sensor.cellar_temperature",
        "humidity_sensor": "sensor.cellar_humidity",
        **fields,
    }


def document(**fields: Any) -> dict[str, Any]:
    fields.setdefault("outdoor_temperature", "sensor.outdoor")
    fields.setdefault("outdoor_humidity", "sensor.outdoor_humidity")
    fields.setdefault("summer_hints", {})
    return config(room("room_a", "climate.room_a"), **fields)


def errors(data: dict[str, Any]) -> str:
    with pytest.raises(ConfigError) as caught:
        parse(data)
    return "\n".join(caught.value.errors)


def test_the_defaults() -> None:
    assert parse(document()).summer_hints == SummerHintsConfig(
        room_from=25.0,
        cooler_by=2.0,
        day_from=18.0,
        evening=(time(18), time(22, 30)),
        morning=(time(6, 30), time(12)),
        weather=None,
        wall_below=2.0,
        recipients=(),
    )


def test_every_key() -> None:
    block = {
        "room_from": 24,
        "cooler_by": 1.5,
        "day_from": 17,
        "evening": "17:00-23:00",
        "morning": "05:00-11:00",
        "weather": "weather.cave_outdoor",
        "wall_below": 0,
        "recipients": ["notify.mobile_app_phone_a"],
    }
    found = parse(document(summer_hints=block)).summer_hints
    assert found is not None
    assert (found.evening, found.weather, found.wall_below, found.recipients) == (
        (time(17), time(23)),
        "weather.cave_outdoor",
        0.0,
        ("notify.mobile_app_phone_a",),
    )


@pytest.mark.parametrize(
    ("block", "says"),
    [
        ({"evening": "22:30-18:00"}, "summer_hints.evening"),
        ({"morning": "06:30"}, "summer_hints.morning"),
        ({"wall_below": 6.5}, "summer_hints.wall_below"),
        ({"room_from": "warm"}, "summer_hints.room_from"),
        ({"weather": "sensor.outdoor"}, "summer_hints.weather must not be the outdoor_temperature"),
        ({"weather": "climate.x"}, "summer_hints.weather"),
        ({"recipients": "notify.a"}, "summer_hints.recipients"),
        ({"rooms": []}, "summer_hints.rooms"),
    ],
)
def test_a_wrong_block_is_refused(block: dict[str, Any], says: str) -> None:
    assert says.split()[0] in errors(document(summer_hints=block))


def test_the_block_needs_outdoor_temperature() -> None:
    data = document()
    del data["outdoor_temperature"]
    del data["outdoor_humidity"]
    assert "needs outdoor_temperature" in errors(data)


def test_a_marked_room_needs_both_sensors_the_outdoor_humidity_and_the_block() -> None:
    assert (
        parse(document(watched_rooms=[cellar(damp_in_summer=True)])).watched_rooms[0].damp_in_summer
    )
    without = cellar(damp_in_summer=True)
    del without["humidity_sensor"]
    assert "needs a temperature_sensor and a humidity_sensor" in errors(
        document(watched_rooms=[without])
    )
    data = document(watched_rooms=[cellar(damp_in_summer=True)])
    del data["outdoor_humidity"]
    assert "needs outdoor_humidity" in errors(data)
    data = document(watched_rooms=[cellar(damp_in_summer=True)])
    del data["summer_hints"]
    assert "are not configured" in errors(data)
    heated = document()
    heated["rooms"][0]["damp_in_summer"] = True
    assert "rooms[0]" in errors(heated)


def test_without_the_block_nothing_changes() -> None:
    data = config(room("room_a", "climate.room_a"))
    assert parse(data).summer_hints is None
    assert not parse(data).rooms[0].damp_in_summer
