"""The key ``watched_rooms`` of heating.yaml (concept section 5.1, work package 51): rooms with a
sensor and no thermostat, validated with each error named by its room and field."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.cave_heating.schema import (
    ConfigError,
    HeatingConfig,
    WatchedRoomConfig,
    parse,
)

TEMPERATURE = "sensor.bathroom_temperature"
HUMIDITY = "sensor.bathroom_humidity"
AT = 'Watched room "bathroom" (watched_rooms[0]), '


def _heated(room_id: str = "study") -> dict[str, Any]:
    return {"id": room_id, "name": "Study", "trvs": [{"entity": f"climate.{room_id}"}]}


def _watched(room_id: str = "bathroom", **fields: Any) -> dict[str, Any]:
    return {
        "id": room_id,
        "name": "Bathroom",
        "temperature_sensor": TEMPERATURE,
        "humidity_sensor": HUMIDITY,
    } | fields


def _config(*watched: Any, **fields: Any) -> dict[str, Any]:
    return {"version": 1, "rooms": [_heated()], "watched_rooms": list(watched), **fields}


def _errors(*watched: Any, **fields: Any) -> list[str]:
    with pytest.raises(ConfigError) as caught:
        parse(_config(*watched, **fields))
    return caught.value.errors


def test_a_file_without_the_key_is_as_before() -> None:
    config = parse({"version": 1, "rooms": [_heated()]})
    assert config.watched_rooms == ()
    assert config == HeatingConfig(rooms=config.rooms)


def test_a_watched_room_with_both_sensors() -> None:
    config = parse(_config(_watched(), _watched("hallway", name=" Hallway ", humidity_sensor=None)))
    assert config.watched_rooms == (
        WatchedRoomConfig("bathroom", "Bathroom", TEMPERATURE, HUMIDITY),
        WatchedRoomConfig("hallway", "Hallway", TEMPERATURE),
    )
    assert [room.id for room in config.rooms] == ["study"], "no watched room is a heated room"
    assert config.watched_rooms[0].mould_guarded
    assert not config.watched_rooms[1].mould_guarded, "no humidity sensor, no mould guard"


def test_an_empty_list_and_a_home_of_watched_rooms_only() -> None:
    assert parse(_config()).watched_rooms == ()
    config = parse({"version": 1, "watched_rooms": [_watched()]})
    assert config.rooms == ()
    assert [room.id for room in config.watched_rooms] == ["bathroom"]


def test_the_room_key_mould() -> None:
    hallway = _watched("hallway", humidity_sensor="sensor.hallway_humidity", mould=True)
    config = parse(_config(_watched(mould=False), hallway, mould={}))
    assert [room.mould_guarded for room in config.watched_rooms] == [False, True]
    assert _errors(_watched(humidity_sensor=None, mould=True), mould={}) == [
        f'{AT}field "mould": true needs a humidity_sensor: the mould guard reads the room\'s '
        "temperature and humidity."
    ]
    assert _errors(_watched(mould="yes"), mould={}) == [
        f'{AT}field "mould": must be true or false, but is "yes".'
    ]
    assert _errors(_watched(mould=False)) == [
        f'{AT}field "mould": is a setting of the mould guard, which is not configured: add '
        '"mould: {}" or remove the room\'s mould.'
    ]


def test_required_keys_and_unknown_keys() -> None:
    errors = _errors({"name": "Bathroom", "trvs": [], "temperature_sensor": TEMPERATURE})
    first = "Watched room 1 (watched_rooms[0]), "
    assert errors[0].startswith(f'{first}field "trvs": is not a known field')
    assert errors[1:] == [f'{first}field "id": is required.']
    assert _errors(_watched(temperature_sensor=None)) == [
        f'{AT}field "temperature_sensor": is required: a room without a thermostat is watched '
        "through its own sensor."
    ]
    assert _errors(_watched(name="  ")) == [
        f'{AT}field "name": must be a non-empty text, but is "  ".'
    ]


def test_sensors_must_be_sensors() -> None:
    errors = _errors(_watched(temperature_sensor="climate.bathroom", humidity_sensor="humid"))
    assert errors == [
        f'{AT}field "temperature_sensor": must be an entity of the domain sensor, but is '
        '"climate.bathroom".',
        f'{AT}field "humidity_sensor": must be an entity ID such as climate.living_room, but is '
        '"humid".',
    ]
    assert _errors(_watched(humidity_sensor="climate.bathroom", mould="yes"), mould={}) == [
        f'{AT}field "humidity_sensor": must be an entity of the domain sensor, but is '
        '"climate.bathroom".',
        f'{AT}field "mould": must be true or false, but is "yes".',
    ], "a wrong humidity sensor does not hide the next error"


def test_a_heated_rooms_temperature_sensor_is_not_a_room_sensor() -> None:
    """``sensor.cave_<room>_temperature`` is what cave_heating creates for a heated room (work
    package 50), refused as a watched room's sensor as it is as a heated room's."""
    assert _errors(_watched(temperature_sensor="sensor.cave_study_temperature")) == [
        f'{AT}field "temperature_sensor": "sensor.cave_study_temperature" is the temperature '
        'sensor of room "study" that cave_heating creates, not a room sensor.'
    ]
    config = parse(_config(_watched(temperature_sensor="sensor.cave_bathroom_temperature")))
    assert config.watched_rooms[0].temperature_sensor == "sensor.cave_bathroom_temperature", (
        "a watched room creates no such sensor"
    )


def test_each_humidity_sensor_belongs_to_one_room() -> None:
    assert _errors(_watched(humidity_sensor=TEMPERATURE)) == [
        f'{AT}field "humidity_sensor": must not be the temperature_sensor: a sensor reports one '
        "of the two."
    ]
    hallway = _watched("hallway", temperature_sensor="sensor.hallway_temperature")
    assert _errors(_watched(), hallway) == [
        'Watched room "hallway" (watched_rooms[1]), field "humidity_sensor": is already the '
        "humidity_sensor of watched_rooms[0]."
    ]
    hallway["humidity_sensor"] = None
    assert parse(_config(_watched(), hallway)).watched_rooms[1].humidity_sensor is None


def test_ids_are_unique_across_the_file() -> None:
    assert _errors(_watched(), _watched(humidity_sensor="sensor.other_humidity")) == [
        'Watched room "bathroom" (watched_rooms[1]), field "id": is already used by '
        "watched_rooms[0]."
    ]
    assert _errors(_watched("study")) == [
        'Watched room "study" (watched_rooms[0]), field "id": is already used by rooms[0].'
    ]
    reminder = {"other_rooms": [{"id": "bathroom", "name": "Bad", "windows": "binary_sensor.w"}]}
    config = parse(_config(_watched(), window_reminder=reminder))
    assert config.watched_rooms[0].id == "bathroom", "the same room's window contacts"
    assert _errors(_watched("Bath Room")) == [
        'Watched room "Bath Room" (watched_rooms[0]), field "id": must be lower-case ASCII '
        "letters, digits and single underscores, starting and ending with a letter or digit, but "
        'is "Bath Room".'
    ]


def test_the_list_must_be_a_list_of_mappings() -> None:
    with pytest.raises(ConfigError) as caught:
        parse({"version": 1, "watched_rooms": {"id": "bathroom"}})
    assert caught.value.errors == [
        "Field \"watched_rooms\": must be a list of rooms, but is {'id': 'bathroom'}."
    ]
    assert _errors("bathroom")[0].startswith("Watched room 1 (watched_rooms[0]): must be a mapping")
