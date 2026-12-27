"""The keys of concept section 5.13 in heating.yaml: the room keys ``sensor_correction`` and
``sensor_correction_max`` and the timing ``sensor_correction_interval``, validated with each error
named by its field."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from custom_components.cave_heating.schema import ConfigError, HeatingConfig, parse
from custom_components.cave_heating.validate import main

SENSOR = "sensor.wohnzimmer_temperature"
WHERE = 'Room "living_room" (rooms[0]), field '


def _room(**fields: Any) -> dict[str, Any]:
    return {
        "id": "living_room",
        "name": "Wohnzimmer",
        "trvs": [{"entity": "climate.wohnzimmer_heizung"}],
    } | fields


def _config(*rooms: dict[str, Any], **fields: Any) -> dict[str, Any]:
    return {"version": 1, "rooms": list(rooms), **fields}


def _errors(*rooms: dict[str, Any], **fields: Any) -> list[str]:
    with pytest.raises(ConfigError) as caught:
        parse(_config(*rooms, **fields))
    return caught.value.errors


def test_a_file_without_the_keys_corrects_nothing() -> None:
    config = parse(_config(_room(temperature_sensor=SENSOR)))
    room = config.rooms[0]
    assert room.sensor_correction is False
    assert room.sensor_correction_max == 3.0
    assert config.timing.sensor_correction_interval == timedelta(minutes=15)
    assert config == HeatingConfig(rooms=config.rooms)


def test_every_key() -> None:
    config = parse(
        _config(
            _room(temperature_sensor=SENSOR, sensor_correction=True, sensor_correction_max=2),
            timing={"sensor_correction_interval": "00:05:00"},
        )
    )
    assert config.rooms[0].sensor_correction is True
    assert config.rooms[0].sensor_correction_max == 2.0
    assert config.timing.sensor_correction_interval == timedelta(minutes=5)
    for bound in (0.5, 5, 6):
        room = _room(temperature_sensor=SENSOR, sensor_correction=True, sensor_correction_max=bound)
        assert parse(_config(room)).rooms[0].sensor_correction_max == bound
    assert parse(_config(_room(sensor_correction=False))).rooms[0].sensor_correction is False


@pytest.mark.parametrize("on", [True, False])
def test_the_full_target_is_off_unless_the_room_asks_for_it(on: bool) -> None:
    room = _room(temperature_sensor=SENSOR, sensor_correction=True)
    assert parse(_config(room)).rooms[0].full_warmup is False
    assert parse(_config(room | {"full_warmup": on})).rooms[0].full_warmup is on
    # Written out as off it is allowed without the correction, which it does not need then.
    assert parse(_config(_room(full_warmup=False))).rooms[0].full_warmup is False


def test_true_needs_a_room_sensor() -> None:
    assert _errors(_room(sensor_correction=True)) == [
        f'{WHERE}"sensor_correction": true needs a temperature_sensor: the correction follows the '
        "room sensor's reading."
    ]


def test_true_is_refused_for_a_thermostat_with_an_input() -> None:
    room = _room(
        temperature_sensor=SENSOR,
        sensor_correction=True,
        trvs=[
            {"entity": "climate.wohnzimmer_heizung"},
            {"entity": "climate.tuer", "external_temperature": "number.tuer_external"},
        ],
    )
    assert _errors(room) == [
        f'{WHERE}"sensor_correction": true is for thermostats without an input for the room\'s '
        "temperature, but trvs[1] has external_temperature: that thermostat regulates on the room "
        "sensor already."
    ]


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        (
            {"sensor_correction": "yes"},
            '"sensor_correction": must be true or false, but is "yes".',
        ),
        (
            {"sensor_correction_max": 2.0},
            '"sensor_correction_max": needs sensor_correction: true.',
        ),
        (
            {"sensor_correction": True, "sensor_correction_max": 0.4},
            '"sensor_correction_max": must be a temperature difference from 0.5 to 6 K, but is '
            "0.4.",
        ),
        (
            {"sensor_correction": True, "sensor_correction_max": 6.5},
            '"sensor_correction_max": must be a temperature difference from 0.5 to 6 K, but is '
            "6.5.",
        ),
        (
            {"sensor_correction": True, "sensor_correction_max": "3"},
            '"sensor_correction_max": must be a temperature difference from 0.5 to 6 K, but is '
            '"3".',
        ),
        (
            {"sensor_correction": True, "full_warmup": "yes"},
            '"full_warmup": must be true or false, but is "yes".',
        ),
        ({"full_warmup": True}, '"full_warmup": true needs sensor_correction: true.'),
        (
            {"sensor_correction": False, "full_warmup": True},
            '"full_warmup": true needs sensor_correction: true.',
        ),
    ],
)
def test_problems_name_the_field(fields: dict[str, Any], message: str) -> None:
    assert _errors(_room(temperature_sensor=SENSOR, **fields)) == [WHERE + message]


def test_the_interval_has_a_lower_bound() -> None:
    assert _errors(
        _room(temperature_sensor=SENSOR), timing={"sensor_correction_interval": "00:00:05"}
    ) == [
        'Field "timing.sensor_correction_interval": must be at least 10 seconds, but is "00:00:05".'
    ]


def test_the_validator_accepts_the_example(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The example of concept section 5.13, through ``cave apply``'s validator."""
    path = tmp_path / "heating.yaml"
    path.write_text(
        yaml.safe_dump(
            _config(_room(temperature_sensor=SENSOR, sensor_correction=True)),
        )
    )
    assert main([str(path)]) == 0
