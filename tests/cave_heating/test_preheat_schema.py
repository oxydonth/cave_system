"""The keys of concept section 5.9 in heating.yaml: ``preheat``, the room key ``preheat``,
``window_detection`` beside ``preheat`` and the timing value ``preheat_check``, validated with
each error named by its field."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from custom_components.cave_heating.preheat import PreheatConfig, parse_heat_hours
from custom_components.cave_heating.schema import ConfigError, HeatingConfig, parse
from custom_components.cave_heating.validate import main

DETECTION = "binary_sensor.bad_heizung_open_window_detected"
SCHEDULE = "schedule.bathroom_heating"


def _room(**fields: Any) -> dict[str, Any]:
    return {"id": "bathroom", "name": "Bad", "trvs": [{"entity": "climate.bad"}], **fields}


def _config(*, room: dict[str, Any] | None = None, **fields: Any) -> dict[str, Any]:
    return {"version": 1, "rooms": [room or _room()], **fields}


def _errors(**fields: Any) -> list[str]:
    with pytest.raises(ConfigError) as caught:
        parse(_config(**fields))
    return caught.value.errors


def test_a_file_without_the_new_keys_is_as_before() -> None:
    config = parse(_config(room=_room(schedule=SCHEDULE)))
    assert config.preheat is None
    assert config.rooms[0].preheat is None
    assert config.timing.preheat_check == timedelta(minutes=5)
    assert config == HeatingConfig(rooms=config.rooms)


def test_an_empty_block_takes_every_default() -> None:
    assert parse(_config(preheat={})).preheat == PreheatConfig(
        max_lead=timedelta(hours=2),
        dead_time=timedelta(minutes=15),
        margin=timedelta(minutes=10),
        min_rise=1.0,
        min_samples=8,
        heat_hours=None,
    )


def test_a_null_block_is_no_block() -> None:
    assert parse(_config(preheat=None)).preheat is None


def test_every_key_is_read() -> None:
    config = parse(
        _config(
            room=_room(schedule=SCHEDULE, preheat=True, window_detection=DETECTION),
            preheat={
                "max_lead": "01:30:00",
                "dead_time": 600,
                "margin": "00:00:00",
                "min_rise": 1.5,
                "min_samples": 5,
                "heat_hours": "05:00-23:00",
            },
            timing={"preheat_check": 60},
        )
    )
    assert config.preheat == PreheatConfig(
        max_lead=timedelta(minutes=90),
        dead_time=timedelta(minutes=10),
        margin=timedelta(0),
        min_rise=1.5,
        min_samples=5,
        heat_hours=(300, 1380),
    )
    room = config.rooms[0]
    assert room.preheat is True
    assert room.window_detection == (DETECTION,)
    assert config.timing.preheat_check == timedelta(minutes=1)


@pytest.mark.parametrize(
    ("fields", "takes_part"),
    [
        ({"schedule": SCHEDULE}, True),
        ({"schedule": SCHEDULE, "preheat": True}, True),
        ({"schedule": SCHEDULE, "preheat": False}, False),
        ({"schedule": "input_boolean.bad_heizen"}, False),
        ({"schedule": "binary_sensor.bad_heizen"}, False),
        ({}, False),
    ],
)
def test_which_room_takes_part(fields: dict[str, Any], takes_part: bool) -> None:
    """P10: unless left out, a room whose schedule is a schedule entity."""
    config = parse(_config(room=_room(**fields), preheat={}))
    assert config.rooms[0].takes_part is takes_part


@pytest.mark.parametrize(
    ("text", "minutes"),
    [
        ("05:00-23:00", (300, 1380)),
        ("00:00-24:00", (0, 1440)),
        (" 06:30 - 22:15 ", (390, 1335)),
        ("23:00-05:00", None),
        ("05:00-05:00", None),
        ("5:00-23:00", None),
        ("05:00-24:01", None),
        ("05:60-23:00", None),
        ("05:00", None),
        ("05:00-12:00-23:00", None),
    ],
)
def test_heat_hours(text: str, minutes: tuple[int, int] | None) -> None:
    assert parse_heat_hours(text) == minutes


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        (
            {"preheat": []},
            'Field "preheat": must be a mapping of keys to values, but is [].',
        ),
        (
            {"preheat": {"lead": "01:00:00"}},
            'Field "preheat.lead": is not a known field; the known fields are: dead_time, '
            "heat_hours, margin, max_lead, min_rise, min_samples.",
        ),
        (
            {"preheat": {"max_lead": "00:14:59"}},
            'Field "preheat.max_lead": must be from 15 minutes to 4 hours, but is "00:14:59".',
        ),
        (
            {"preheat": {"max_lead": "04:00:01"}},
            'Field "preheat.max_lead": must be from 15 minutes to 4 hours, but is "04:00:01".',
        ),
        (
            {"preheat": {"dead_time": "01:00:01"}},
            'Field "preheat.dead_time": must be up to 1 hour, but is "01:00:01".',
        ),
        (
            {"preheat": {"margin": 3601}},
            'Field "preheat.margin": must be up to 1 hour, but is 3601.',
        ),
        (
            {"preheat": {"margin": "soon"}},
            'Field "preheat.margin": must be a duration such as "00:05:00" '
            '(hours:minutes:seconds) or a number of seconds, but is "soon".',
        ),
        *(
            (
                {"preheat": {"min_rise": value}},
                'Field "preheat.min_rise": must be a temperature difference from 0.5 to 5 K, '
                f"but is {shown}.",
            )
            for value, shown in ((0.4, "0.4"), (5.1, "5.1"), ("1", '"1"'), (True, "True"))
        ),
        *(
            (
                {"preheat": {"min_samples": value}},
                'Field "preheat.min_samples": must be a whole number from 3 to 30, '
                f"but is {shown}.",
            )
            for value, shown in ((2, "2"), (31, "31"), (8.0, "8.0"), (True, "True"))
        ),
        *(
            (
                {"preheat": {"heat_hours": value}},
                'Field "preheat.heat_hours": must be the local hours the boiler heats, such as '
                '"05:00-23:00" (HH:MM-HH:MM, the start before the end), but is '
                f"{shown}.",
            )
            for value, shown in (("23:00-05:00", '"23:00-05:00"'), (500, "500"))
        ),
        (
            {"preheat": {}, "timing": {"preheat_check": 9}},
            'Field "timing.preheat_check": must be at least 10 seconds, but is 9.',
        ),
    ],
)
def test_wrong_preheat_keys_name_the_field(fields: dict[str, Any], message: str) -> None:
    assert _errors(**fields) == [message]


@pytest.mark.parametrize(
    ("room", "message"),
    [
        (
            _room(schedule=SCHEDULE, preheat="yes"),
            'Room "bathroom" (rooms[0]), field "preheat": must be true or false, but is "yes".',
        ),
        (
            _room(schedule="input_boolean.bad_heizen", preheat=True),
            'Room "bathroom" (rooms[0]), field "preheat": true needs a schedule that is a '
            "schedule entity: pre-heat looks ahead to its next comfort start, which an "
            "input_boolean or binary_sensor does not have.",
        ),
        (
            _room(preheat=True),
            'Room "bathroom" (rooms[0]), field "preheat": true needs a schedule: pre-heat looks '
            "ahead to the next comfort start of the room's schedule entity.",
        ),
    ],
)
def test_a_wrong_room_preheat_names_the_room_and_field(room: dict[str, Any], message: str) -> None:
    assert _errors(room=room, preheat={}) == [message]


def test_a_room_preheat_needs_the_block() -> None:
    assert _errors(room=_room(schedule=SCHEDULE, preheat=False)) == [
        'Room "bathroom" (rooms[0]), field "preheat": is a setting of the pre-heat, which is not '
        'configured: add "preheat: {}" or remove the room\'s preheat.'
    ]


def test_window_detection_is_allowed_beside_preheat_alone() -> None:
    config = parse(_config(room=_room(window_detection=DETECTION), preheat={}))
    assert config.insights is None
    assert config.rooms[0].window_detection == (DETECTION,)


def test_the_validator_accepts_the_keys_and_reports_a_wrong_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    good = tmp_path / "good.yaml"
    good.write_text(
        yaml.safe_dump(
            _config(
                room=_room(schedule=SCHEDULE, preheat=True, window_detection=DETECTION),
                preheat={"heat_hours": "05:00-23:00"},
            )
        ),
        encoding="utf-8",
    )
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(_config(preheat={"max_lead": "05:00:00"})), encoding="utf-8")
    assert main([str(good)]) == 0
    assert main([str(bad)]) == 1
    assert "preheat.max_lead" in capsys.readouterr().err
