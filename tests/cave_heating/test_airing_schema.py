"""The keys of concept sections 5.1 and 5.14 in heating.yaml: the top-level key
``outdoor_humidity`` and the block ``airing_reminder``, each error named by its field."""

from __future__ import annotations

from datetime import time
from typing import Any

import pytest

from custom_components.cave_heating.airing import AiringConfig
from custom_components.cave_heating.schema import ConfigError, HeatingConfig, parse

TEMPERATURE = "sensor.bedroom_temperature"
HUMIDITY = "sensor.bedroom_humidity"
OUTDOOR = {"outdoor_temperature": "sensor.outdoor_t", "outdoor_humidity": "sensor.outdoor_h"}


def _room(room_id: str = "bedroom", **fields: Any) -> dict[str, Any]:
    return {
        "id": room_id,
        "name": "Bedroom",
        "trvs": [{"entity": f"climate.{room_id}"}],
        "temperature_sensor": TEMPERATURE,
        "humidity_sensor": HUMIDITY,
    } | fields


def _config(**fields: Any) -> dict[str, Any]:
    return {"version": 1, "rooms": [_room()], "mould": {}, **OUTDOOR} | fields


def _errors(**fields: Any) -> list[str]:
    with pytest.raises(ConfigError) as caught:
        parse(_config(**fields))
    return caught.value.errors


def _block(**keys: Any) -> AiringConfig:
    parsed = parse(_config(airing_reminder=keys)).airing_reminder
    assert parsed is not None
    return parsed


def test_a_file_without_the_new_keys_is_as_before() -> None:
    config = parse({"version": 1, "rooms": [_room()]})
    assert config.airing_reminder is None
    assert config.outdoor_humidity is None
    assert config == HeatingConfig(rooms=config.rooms)


def test_the_outdoor_humidity_alone_is_a_key_and_changes_nothing_else() -> None:
    config = parse(_config())
    assert config.outdoor_humidity == "sensor.outdoor_h"
    assert config.airing_reminder is None


def test_an_empty_block_takes_every_default() -> None:
    assert _block() == AiringConfig(
        time=time(8, 0),
        dew_point_gap=3.0,
        catch_up_until=time(11, 0),
        surface_from=70.0,
        max_rooms=3,
        recipients=(),
    )


def test_every_key_at_both_bounds() -> None:
    low = _block(
        time="00:00",
        catch_up_until="00:00",
        dew_point_gap=0.5,
        surface_from=50,
        max_rooms=1,
        recipients=[],
    )
    assert low == AiringConfig(time(0, 0), 0.5, time(0, 0), 50.0, 1, ())
    high = _block(
        time="23:59",
        catch_up_until="23:59",
        dew_point_gap=15,
        surface_from=95.0,
        max_rooms=10,
        recipients=["notify.mobile_app_phone_a", "notify.mobile_app_phone_b"],
    )
    assert high == AiringConfig(
        time(23, 59),
        15.0,
        time(23, 59),
        95.0,
        10,
        ("notify.mobile_app_phone_a", "notify.mobile_app_phone_b"),
    )


def test_catch_up_until_equal_to_time_is_accepted() -> None:
    assert _block(time="09:30", catch_up_until="09:30").catch_up_until == time(9, 30)


@pytest.mark.parametrize(
    ("block", "message"),
    [
        ("yes", 'Field "airing_reminder": must be a mapping of keys to values, but is "yes".'),
        (
            {"dew_point_gap": 0.4},
            'Field "airing_reminder.dew_point_gap": must be a number from 0.5 to 15 K, but is 0.4.',
        ),
        (
            {"dew_point_gap": 15.1},
            'Field "airing_reminder.dew_point_gap": must be a number from 0.5 to 15 K, but is '
            "15.1.",
        ),
        (
            {"dew_point_gap": True},
            'Field "airing_reminder.dew_point_gap": must be a number from 0.5 to 15 K, but is '
            "True.",
        ),
        (
            {"surface_from": 49.9},
            'Field "airing_reminder.surface_from": must be a number from 50 to 95 %, but is 49.9.',
        ),
        (
            {"surface_from": 95.1},
            'Field "airing_reminder.surface_from": must be a number from 50 to 95 %, but is 95.1.',
        ),
        (
            {"max_rooms": 0},
            'Field "airing_reminder.max_rooms": must be a whole number from 1 to 10, but is 0.',
        ),
        (
            {"max_rooms": 11},
            'Field "airing_reminder.max_rooms": must be a whole number from 1 to 10, but is 11.',
        ),
        (
            {"max_rooms": 2.5},
            'Field "airing_reminder.max_rooms": must be a whole number from 1 to 10, but is 2.5.',
        ),
        (
            {"max_rooms": True},
            'Field "airing_reminder.max_rooms": must be a whole number from 1 to 10, but is True.',
        ),
        (
            {"time": "8:00"},
            'Field "airing_reminder.time": must be a time of day such as "08:00" (hours:minutes, '
            'from 00:00 to 23:59), but is "8:00".',
        ),
        (
            {"time": "24:00"},
            'Field "airing_reminder.time": must be a time of day such as "08:00" (hours:minutes, '
            'from 00:00 to 23:59), but is "24:00".',
        ),
        (
            {"catch_up_until": 660},
            'Field "airing_reminder.catch_up_until": must be a time of day such as "08:00" '
            "(hours:minutes, from 00:00 to 23:59), but is 660.",
        ),
        (
            {"time": "09:00", "catch_up_until": "08:59"},
            'Field "airing_reminder.catch_up_until": must not be before time (09:00), but is '
            '"08:59".',
        ),
        (
            {"catch_up_until": "07:59"},
            'Field "airing_reminder.catch_up_until": must not be before time (08:00, its '
            'default), but is "07:59".',
        ),
        (
            {"time": "11:01"},
            'Field "airing_reminder.time": must not be after catch_up_until (11:00, its default), '
            'but is "11:01".',
        ),
        (
            {"recipients": "notify.mobile_app_phone"},
            'Field "airing_reminder.recipients": must be a list of notify actions such as '
            'notify.mobile_app_pixel_8, but is "notify.mobile_app_phone".',
        ),
        (
            {"recipients": ["notify.mobile_app_phone", "script.cave_notify"]},
            'Field "airing_reminder.recipients[1]": must be an entity of the domain notify, but '
            'is "script.cave_notify".',
        ),
        (
            {"recipients": ["mobile_app_phone"]},
            'Field "airing_reminder.recipients[0]": must be an entity ID such as '
            'climate.living_room, but is "mobile_app_phone".',
        ),
        (
            {"recipients": ["notify.mobile_app_phone", "notify.mobile_app_phone"]},
            'Field "airing_reminder.recipients[1]": "notify.mobile_app_phone" is listed twice.',
        ),
        (
            {"recipients": [3]},
            'Field "airing_reminder.recipients[0]": must be an entity ID such as '
            "climate.living_room, but is 3.",
        ),
        (
            {"silence": True},
            'Field "airing_reminder.silence": is not a known field; the known fields are: '
            "catch_up_until, dew_point_gap, max_rooms, recipients, surface_from, time.",
        ),
    ],
)
def test_problems_of_the_block_name_the_field(block: Any, message: str) -> None:
    assert _errors(airing_reminder=block) == [message]


def test_the_block_needs_the_outdoor_humidity() -> None:
    fields = {"outdoor_humidity": None, "airing_reminder": {}}
    assert _errors(**fields) == [
        'Field "airing_reminder": needs outdoor_humidity: the reminder compares the outdoor '
        "air's dew point with the rooms', so name the outdoor humidity sensor there."
    ]


def test_the_block_needs_the_mould_guard() -> None:
    assert _errors(mould=None, airing_reminder={}) == [
        'Field "airing_reminder": needs the mould guard, which supplies the rooms and the '
        'humidity of their walls: add "mould: {}".'
    ]


def test_the_outdoor_humidity_needs_the_outdoor_temperature() -> None:
    assert _errors(outdoor_temperature=None) == [
        'Field "outdoor_humidity": needs outdoor_temperature: a dew point needs both, so name a '
        "weather entity or a temperature sensor there."
    ]


@pytest.mark.parametrize(
    ("value", "message"),
    [
        (
            "weather.home",
            'Field "outdoor_humidity": must be an entity of the domain sensor, but is '
            '"weather.home".',
        ),
        (
            "outdoor",
            'Field "outdoor_humidity": must be an entity ID such as climate.living_room, but is '
            '"outdoor".',
        ),
        (
            ["sensor.a"],
            'Field "outdoor_humidity": must be an entity ID such as climate.living_room, but is '
            "['sensor.a'].",
        ),
    ],
)
def test_the_outdoor_humidity_is_one_sensor(value: Any, message: str) -> None:
    assert _errors(outdoor_humidity=value) == [message]


def test_every_problem_is_reported_in_one_go() -> None:
    errors = _errors(
        outdoor_humidity=None,
        mould=None,
        airing_reminder={"max_rooms": 0, "recipients": ["x.y"]},
    )
    assert len(errors) == 4
