"""The keys of concept section 5.12 in heating.yaml: the block ``mould`` and the room key
``mould``, validated with each error named by its field."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from custom_components.cave_heating.mould import MouldConfig
from custom_components.cave_heating.schema import ConfigError, HeatingConfig, parse
from custom_components.cave_heating.validate import main

TEMPERATURE = "sensor.schlafzimmer_temperature"
HUMIDITY = "sensor.schlafzimmer_humidity"


def _room(room_id: str = "bedroom", **fields: Any) -> dict[str, Any]:
    return {"id": room_id, "name": "Schlafzimmer", "trvs": [{"entity": f"climate.{room_id}"}]} | (
        fields
    )


def _sensed(room_id: str = "bedroom", **fields: Any) -> dict[str, Any]:
    return _room(room_id, temperature_sensor=TEMPERATURE, humidity_sensor=HUMIDITY, **fields)


def _config(*rooms: dict[str, Any], **fields: Any) -> dict[str, Any]:
    return {"version": 1, "rooms": list(rooms) or [_sensed()], **fields}


def _errors(*rooms: dict[str, Any], **fields: Any) -> list[str]:
    with pytest.raises(ConfigError) as caught:
        parse(_config(*rooms, **fields))
    return caught.value.errors


def test_a_file_without_the_new_keys_is_as_before() -> None:
    config = parse(_config())
    assert config.mould is None
    assert config.rooms[0].mould is True
    assert config == HeatingConfig(rooms=config.rooms)


def test_an_empty_block_takes_every_default() -> None:
    assert parse(_config(mould={})).mould == MouldConfig(
        surface_factor=0.70, high_for=timedelta(hours=2)
    )


def test_every_key_of_the_block() -> None:
    mould = parse(_config(mould={"surface_factor": 0.6, "high_for": "00:00:30"})).mould
    assert mould == MouldConfig(surface_factor=0.6, high_for=timedelta(seconds=30))
    for factor, high_for, expected in ((0.3, 10, timedelta(seconds=10)), (0.95, "24:00", None)):
        mould = parse(_config(mould={"surface_factor": factor, "high_for": high_for})).mould
        assert mould == MouldConfig(factor, expected or timedelta(hours=24)), "the bounds"


def test_which_rooms_take_part() -> None:
    """M1: a room with both sensors, unless it says ``mould: false``."""
    config = parse(
        _config(
            _sensed(),
            _room("living_room", temperature_sensor="sensor.wohnzimmer_temperature"),
            _room("bathroom", humidity_sensor="sensor.bad_humidity"),
            _sensed("guest_room", mould=False),
            _room("hall"),
            mould={},
        )
    )
    assert [room.id for room in config.rooms if room.mould_guarded] == ["bedroom"]


@pytest.mark.parametrize(
    ("block", "message"),
    [
        ("yes", 'Field "mould": must be a mapping of keys to values, but is "yes".'),
        (
            {"surface_factor": 0.2},
            'Field "mould.surface_factor": must be a number from 0.3 to 0.95, but is 0.2.',
        ),
        (
            {"surface_factor": 0.96},
            'Field "mould.surface_factor": must be a number from 0.3 to 0.95, but is 0.96.',
        ),
        (
            {"surface_factor": True},
            'Field "mould.surface_factor": must be a number from 0.3 to 0.95, but is True.',
        ),
        (
            {"high_for": "00:00:05"},
            'Field "mould.high_for": must be from 10 seconds to 24 hours ("00:00:10" to '
            '"24:00:00"), but is "00:00:05".',
        ),
        (
            {"high_for": "24:00:01"},
            'Field "mould.high_for": must be from 10 seconds to 24 hours ("00:00:10" to '
            '"24:00:00"), but is "24:00:01".',
        ),
        ({"high_for": 0}, 'Field "mould.high_for": must be longer than zero.'),
        (
            {"protection_temperature": 16},
            'Field "mould.protection_temperature": is not a known field; the known fields are: '
            "high_for, surface_factor.",
        ),
    ],
)
def test_problems_of_the_block_name_the_field(block: Any, message: str) -> None:
    assert _errors(_sensed(), mould=block) == [message]


def test_the_rooms_key_needs_the_block() -> None:
    assert _errors(_sensed(mould=False)) == [
        'Room "bedroom" (rooms[0]), field "mould": is a setting of the mould guard, which is not '
        'configured: add "mould: {}" or remove the room\'s mould.'
    ]


def test_the_rooms_key_is_true_or_false_and_true_needs_both_sensors() -> None:
    assert _errors(_sensed(mould="no"), mould={}) == [
        'Room "bedroom" (rooms[0]), field "mould": must be true or false, but is "no".'
    ]
    message = (
        'Room "bedroom" (rooms[0]), field "mould": true needs a temperature_sensor and a '
        "humidity_sensor: the mould guard reads the room's temperature and humidity where they "
        "are measured, never the thermostats'."
    )
    assert _errors(_room(temperature_sensor=TEMPERATURE, mould=True), mould={}) == [message]
    assert _errors(_room(humidity_sensor=HUMIDITY, mould=True), mould={}) == [message]
    assert parse(_config(_sensed(mould=True), mould={})).rooms[0].mould_guarded
    assert not parse(_config(_room(mould=False), mould={})).rooms[0].mould_guarded


def test_the_validator_accepts_the_example(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The example of concept section 5.12, through ``cave apply``'s validator."""
    path = tmp_path / "heating.yaml"
    path.write_text(
        yaml.safe_dump(
            _config(
                _sensed(),
                _room("bathroom", temperature_sensor="sensor.bad_t", humidity_sensor="sensor.bad_h")
                | {"mould": False},
                outdoor_temperature="weather.cave_outdoor",
                mould={"surface_factor": 0.7, "high_for": "02:00:00"},
            )
        )
    )
    assert main([str(path)]) == 0
