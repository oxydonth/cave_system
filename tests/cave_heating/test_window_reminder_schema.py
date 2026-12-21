"""The keys of concept section 5.10 in heating.yaml: the block ``window_reminder`` with its
``other_rooms``, the room key ``window_reminder``, and ``window_detection`` allowed with the
block, validated with each error named by its field."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from custom_components.cave_heating.schema import ConfigError, HeatingConfig, parse
from custom_components.cave_heating.validate import main
from custom_components.cave_heating.window_reminder import OtherRoom, WindowReminderConfig

CONTACT = "binary_sensor.bad_fenster_window"
MAIN = "binary_sensor.badezimmer_fenster_window"
DETECTION = "binary_sensor.bad_heizung_open_window_detected"
OTHER = {"id": "main_bathroom", "name": "Badezimmer", "windows": [MAIN]}


def _room(**fields: Any) -> dict[str, Any]:
    return {"id": "bathroom", "name": "Bad", "trvs": [{"entity": "climate.bad"}], **fields}


def _config(*, room: dict[str, Any] | None = None, **fields: Any) -> dict[str, Any]:
    return {"version": 1, "rooms": [room or _room(windows=[CONTACT])], **fields}


def _errors(**fields: Any) -> list[str]:
    with pytest.raises(ConfigError) as caught:
        parse(_config(**fields))
    return caught.value.errors


def _reminder(**fields: Any) -> list[str]:
    return _errors(window_reminder=fields)


def test_a_file_without_the_new_keys_is_as_before() -> None:
    config = parse(_config())
    assert config.window_reminder is None
    assert config.rooms[0].window_reminder is True
    assert config == HeatingConfig(rooms=config.rooms)


def test_an_empty_block_takes_every_default() -> None:
    assert parse(_config(window_reminder={})).window_reminder == WindowReminderConfig(
        delay=timedelta(minutes=20),
        repeat_every=timedelta(minutes=30),
        repeats=2,
        colder_than=15.0,
        detection=False,
        on_leaving=True,
        other_rooms=(),
    )


def test_a_null_block_is_no_block() -> None:
    assert parse(_config(window_reminder=None)).window_reminder is None


def test_every_key_is_read() -> None:
    config = parse(
        _config(
            room=_room(windows=CONTACT, window_reminder=False),
            window_reminder={
                "delay": "00:00:10",
                "repeat_every": "04:00:00",
                "repeats": 0,
                "colder_than": -30,
                "detection": True,
                "on_leaving": False,
                "other_rooms": [{**OTHER, "name": "  Badezimmer ", "windows": MAIN}],
            },
        )
    )
    assert config.window_reminder == WindowReminderConfig(
        delay=timedelta(seconds=10),
        repeat_every=timedelta(hours=4),
        repeats=0,
        colder_than=-30.0,
        detection=True,
        on_leaving=False,
        other_rooms=(OtherRoom("main_bathroom", "Badezimmer", (MAIN,)),),
    )
    assert config.rooms[0].window_reminder is False


def test_the_owners_home_is_valid() -> None:
    """Concept section 5.10's example: the guest bathroom's contact under its room, the main
    bathroom, without a thermostat, under other_rooms."""
    config = parse(_config(window_reminder={"other_rooms": [OTHER]}))
    assert config.window_reminder is not None
    assert config.window_reminder.other_rooms == (
        OtherRoom("main_bathroom", "Badezimmer", (MAIN,)),
    )


def test_window_detection_is_accepted_with_the_block_as_with_insights() -> None:
    config = parse(_config(room=_room(window_detection=DETECTION), window_reminder={}))
    assert config.rooms[0].window_detection == (DETECTION,)


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        *(
            (
                {key: raw},
                f'Field "window_reminder.{key}": must be from 10 seconds to 4 hours ("00:00:10" '
                f'to "04:00:00"), but is {shown}.',
            )
            for key in ("delay", "repeat_every")
            for raw, shown in (("00:00:09", '"00:00:09"'), (9, "9"), ("04:00:01", '"04:00:01"'))
        ),
        (
            {"delay": "soon"},
            'Field "window_reminder.delay": must be a duration such as "00:05:00" '
            '(hours:minutes:seconds) or a number of seconds, but is "soon".',
        ),
        (
            {"repeat_every": 0},
            'Field "window_reminder.repeat_every": must be longer than zero.',
        ),
        *(
            (
                {"repeats": raw},
                f'Field "window_reminder.repeats": must be a whole number from 0 to 5, but is '
                f"{shown}.",
            )
            for raw, shown in ((-1, "-1"), (6, "6"), (1.5, "1.5"), (True, "True"), ("2", '"2"'))
        ),
        *(
            (
                {"colder_than": raw},
                f'Field "window_reminder.colder_than": must be an outdoor temperature in °C from '
                f"-30 to 40, but is {shown}.",
            )
            for raw, shown in ((-30.5, "-30.5"), (40.1, "40.1"), ("cold", '"cold"'))
        ),
        *(
            (
                {key: "yes"},
                f'Field "window_reminder.{key}": must be true or false, but is "yes".',
            )
            for key in ("detection", "on_leaving")
        ),
        (
            {"quiet_hours": "22:00-07:00"},
            'Field "window_reminder.quiet_hours": is not a known field; the known fields are: '
            "colder_than, delay, detection, guess, guess_baseline, guess_below, guess_deep, "
            "guess_fall, guess_recover, guess_shared, guess_shared_hold, guess_within, on_leaving, "
            "other_rooms, repeat_every, repeats.",
        ),
        (
            {"other_rooms": OTHER},
            'Field "window_reminder.other_rooms": must be a list of rooms, but is '
            "{'id': 'main_bathroom', 'name': 'Badezimmer', 'windows': "
            "['binary_sensor.badezimmer_fenster_window']}.",
        ),
    ],
)
def test_wrong_keys_of_the_block_name_the_field(fields: dict[str, Any], message: str) -> None:
    assert _reminder(**fields) == [message]


def test_the_block_must_be_a_mapping() -> None:
    assert _errors(window_reminder=True) == [
        'Field "window_reminder": must be a mapping of keys to values, but is True.'
    ]


@pytest.mark.parametrize(
    ("entry", "messages"),
    [
        (
            {**OTHER, "id": "Main Bathroom"},
            [
                'Field "window_reminder.other_rooms[0].id": must be lower-case ASCII letters, '
                "digits and single underscores, starting and ending with a letter or digit, but "
                'is "Main Bathroom".'
            ],
        ),
        (
            {"name": "Badezimmer", "windows": [MAIN]},
            ['Field "window_reminder.other_rooms[0].id": is required.'],
        ),
        (
            {"id": "main_bathroom", "windows": [MAIN]},
            ['Field "window_reminder.other_rooms[0].name": is required.'],
        ),
        (
            {**OTHER, "name": " "},
            ['Field "window_reminder.other_rooms[0].name": must be a non-empty text, but is " ".'],
        ),
        (
            {"id": "main_bathroom", "name": "Badezimmer"},
            [
                'Field "window_reminder.other_rooms[0].windows": is required: a room without a '
                "thermostat is in the reminder only for its windows."
            ],
        ),
        (
            {**OTHER, "windows": []},
            [
                'Field "window_reminder.other_rooms[0].windows": must list at least one window '
                "contact."
            ],
        ),
        (
            {**OTHER, "windows": ["sensor.badezimmer_fenster"]},
            [
                'Field "window_reminder.other_rooms[0].windows[0]": must be an entity of the '
                'domain binary_sensor or input_boolean, but is "sensor.badezimmer_fenster".'
            ],
        ),
        (
            {**OTHER, "windows": [MAIN, MAIN]},
            [f'Field "window_reminder.other_rooms[0].windows[1]": "{MAIN}" is listed twice.'],
        ),
        (
            {**OTHER, "trvs": [{"entity": "climate.badezimmer"}]},
            [
                'Field "window_reminder.other_rooms[0].trvs": is not a known field; the known '
                "fields are: id, name, windows."
            ],
        ),
        (
            {**OTHER, "id": "bathroom"},
            ['Field "window_reminder.other_rooms[0].id": "bathroom" is already used by rooms[0].'],
        ),
        (
            {**OTHER, "windows": [CONTACT]},
            [
                f'Field "window_reminder.other_rooms[0].windows[0]": "{CONTACT}" is already named '
                'in room "bathroom" (rooms[0]), windows[0]; a room without a thermostat has '
                "window contacts of its own."
            ],
        ),
        (
            {**OTHER, "windows": [DETECTION]},
            [
                f'Field "window_reminder.other_rooms[0].windows[0]": "{DETECTION}" is already '
                'named in room "bathroom" (rooms[0]), window_detection[0]; a room without a '
                "thermostat has window contacts of its own."
            ],
        ),
        (
            {**OTHER, "windows": ["binary_sensor.phone_home"]},
            [
                'Field "window_reminder.other_rooms[0].windows[0]": "binary_sensor.phone_home" '
                "is already named in presence; a room without a thermostat has window contacts "
                "of its own."
            ],
        ),
    ],
)
def test_a_wrong_entry_of_other_rooms_names_its_field(
    entry: dict[str, Any], messages: list[str]
) -> None:
    room = _room(windows=[CONTACT], window_detection=DETECTION)
    with pytest.raises(ConfigError) as caught:
        parse(
            _config(
                room=room,
                presence="binary_sensor.phone_home",
                window_reminder={"other_rooms": [entry]},
            )
        )
    assert caught.value.errors == messages


def test_two_entries_of_other_rooms_with_one_id_or_one_contact() -> None:
    second = {"id": "main_bathroom", "name": "Gästebad", "windows": [MAIN]}
    assert _reminder(other_rooms=[OTHER, second]) == [
        'Field "window_reminder.other_rooms[1].id": "main_bathroom" is already used by '
        "window_reminder.other_rooms[0].",
        f'Field "window_reminder.other_rooms[1].windows[0]": "{MAIN}" is already named in '
        "window_reminder.other_rooms[0].windows; a room without a thermostat has window contacts "
        "of its own.",
    ]


@pytest.mark.parametrize(("raw", "shown"), [("no", '"no"'), (0, "0"), (None, "None")])
def test_the_room_key_must_be_a_boolean(raw: object, shown: str) -> None:
    assert _errors(room=_room(window_reminder=raw), window_reminder={}) == [
        f'Room "bathroom" (rooms[0]), field "window_reminder": must be true or false, but is '
        f"{shown}."
    ]


def test_the_room_key_needs_the_block() -> None:
    assert _errors(room=_room(window_reminder=False)) == [
        'Room "bathroom" (rooms[0]), field "window_reminder": is a setting of the window '
        'reminder, which is not configured: add "window_reminder: {}" or remove the room\'s '
        "window_reminder."
    ]


def test_window_detection_needs_the_block_or_insights() -> None:
    assert _errors(room=_room(window_detection=DETECTION)) == [
        'Room "bathroom" (rooms[0]), field "window_detection": is read by the heating insights, '
        'the pre-heat and the window reminder only, none of which is configured: add "insights: '
        '{}", "preheat: {}" or "window_reminder: {}", or remove window_detection.'
    ]


def test_the_version_stays_1() -> None:
    assert parse(_config(window_reminder={})).version == 1


def test_the_validator_accepts_the_keys_and_reports_a_wrong_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    good = tmp_path / "good.yaml"
    good.write_text(
        yaml.safe_dump(_config(window_reminder={"other_rooms": [OTHER]})), encoding="utf-8"
    )
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(_config(window_reminder={"repeats": 9})), encoding="utf-8")
    assert main([str(good)]) == 0
    assert main([str(bad)]) == 1
    assert "window_reminder.repeats" in capsys.readouterr().err
