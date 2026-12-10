"""The block ``holiday`` of concept section 5.11 in heating.yaml, validated with each error named
by its field."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from custom_components.cave_heating.holiday import HolidayConfig
from custom_components.cave_heating.schema import ConfigError, HeatingConfig, parse


def _config(**fields: Any) -> dict[str, Any]:
    room = {"id": "bathroom", "name": "Bad", "trvs": [{"entity": "climate.bad"}]}
    return {"version": 1, "rooms": [room], **fields}


def _errors(**fields: Any) -> list[str]:
    with pytest.raises(ConfigError) as caught:
        parse(_config(**fields))
    return caught.value.errors


def test_a_file_without_the_block_is_as_before() -> None:
    config = parse(_config())
    assert config.holiday is None
    assert config == HeatingConfig(rooms=config.rooms)
    assert parse(_config(holiday=None)).holiday is None


def test_an_empty_block_takes_every_default() -> None:
    assert parse(_config(holiday={})).holiday == HolidayConfig(
        calendar=None, title=None, wait_after_end=timedelta(hours=2)
    )


def test_every_key_is_read() -> None:
    block = {"calendar": "calendar.holidays", "title": "  Holiday ", "wait_after_end": "00:45:00"}
    assert parse(_config(holiday=block)).holiday == HolidayConfig(
        calendar="calendar.holidays", title="Holiday", wait_after_end=timedelta(minutes=45)
    )


@pytest.mark.parametrize(("raw", "wait"), [(0, timedelta(0)), ("24:00:00", timedelta(hours=24))])
def test_wait_after_end_from_0_to_24_hours(raw: object, wait: timedelta) -> None:
    holiday = parse(_config(holiday={"wait_after_end": raw})).holiday
    assert holiday is not None
    assert holiday.wait_after_end == wait


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        (
            {"calendar": "sensor.holidays", "title": "Holiday"},
            'Field "holiday.calendar": must be an entity of the domain calendar, but is '
            '"sensor.holidays".',
        ),
        (
            {"calendar": "holidays", "title": "Holiday"},
            'Field "holiday.calendar": must be an entity ID such as climate.living_room, but is '
            '"holidays".',
        ),
        (
            {"title": "Holiday"},
            'Field "holiday.title": is the text a calendar event\'s title must contain, but no '
            "holiday.calendar is named: name the calendar, or remove the title.",
        ),
        (
            {"calendar": "calendar.holidays"},
            'Field "holiday.title": is needed with holiday.calendar: the text an event\'s title '
            'must contain, such as "Holiday", so that not every event of the calendar is a '
            "holiday.",
        ),
        (
            {"calendar": "calendar.holidays", "title": None},
            'Field "holiday.title": is needed with holiday.calendar: the text an event\'s title '
            'must contain, such as "Holiday", so that not every event of the calendar is a '
            "holiday.",
        ),
        (
            {"calendar": "calendar.holidays", "title": "  "},
            'Field "holiday.title": must be a non-empty text, but is "  ".',
        ),
        (
            {"calendar": "calendar.holidays", "title": 7},
            'Field "holiday.title": must be a non-empty text, but is 7.',
        ),
        (
            {"wait_after_end": "24:00:01"},
            'Field "holiday.wait_after_end": must be from 0 to 24 hours ("00:00:00" to '
            '"24:00:00"), but is "24:00:01".',
        ),
        (
            {"wait_after_end": "later"},
            'Field "holiday.wait_after_end": must be a duration such as "00:05:00" '
            '(hours:minutes:seconds) or a number of seconds, but is "later".',
        ),
        (
            {"start": "2030-01-09"},
            'Field "holiday.start": is not a known field; the known fields are: calendar, title, '
            "wait_after_end.",
        ),
    ],
)
def test_wrong_keys_of_the_block_name_the_field(fields: dict[str, Any], message: str) -> None:
    assert _errors(holiday=fields) == [message]


def test_the_block_must_be_a_mapping() -> None:
    assert _errors(holiday=True) == [
        'Field "holiday": must be a mapping of keys to values, but is True.'
    ]
