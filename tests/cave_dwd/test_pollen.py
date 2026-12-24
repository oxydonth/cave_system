"""The pure rules of the pollen forecast (concept section 22.7: U14, U15, U17, U20) and the
``pollen:`` block of ``dwd.yaml``. Every value is invented."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_dwd import pollen, schema
from custom_components.cave_dwd.pollen import Forecast, Level, Unreadable

from .pollen_rig import body, days, document

ZONE = ZoneInfo("Europe/Berlin")
KINDS = ("hazel", "alder", "ash")


def read(day: str, values: dict[str, Any], region: int = 11) -> Forecast:
    return pollen.read_answer(body(day, {region: values}))


def levels(forecast: Forecast | None, day: date, region: int = 11) -> dict[str, float | None]:
    return {item.kind: item.level for item in pollen.levels(forecast, region, KINDS, day)}


@pytest.mark.parametrize(
    ("given", "level"),
    [
        ("0", 0.0),
        ("0-1", 0.5),
        ("1", 1.0),
        ("1-2", 1.5),
        ("2", 2.0),
        ("2-3", 2.5),
        ("3", 3.0),
        ("-1", None),
        ("4", None),
        ("", None),
        (2, None),
        (None, None),
    ],
)
def test_only_the_seven_texts_are_levels(given: object, level: float | None) -> None:
    values: dict[str, Any] = {
        "hazel": None if given is None else {"today": given, "tomorrow": "1", "dayafter_to": "0"},
        "alder": days("2"),
    }
    forecast = read("2030-03-03", values)
    found = levels(forecast, date(2030, 3, 3))
    assert found == {"hazel": level, "alder": 2.0, "ash": 0.0}
    # Not known for that kind and day only.
    if given is not None:
        assert levels(forecast, date(2030, 3, 4))["hazel"] == 1.0


def test_a_kind_that_is_no_object_is_not_known() -> None:
    forecast = read("2030-03-03", {"hazel": "3", "alder": days("1")})
    assert levels(forecast, date(2030, 3, 3)) == {"hazel": None, "alder": 1.0, "ash": 0.0}


@pytest.mark.parametrize(
    ("given", "state", "order"),
    [
        ((1.0, 3.0, 0.0), 3.0, ["alder", "hazel", "ash"]),
        ((2.0, None, 2.0), 2.0, ["hazel", "ash", "alder"]),
        ((None, 0.5, None), 0.5, ["alder", "hazel", "ash"]),
        ((0.0, 0.0, 0.0), 0.0, ["hazel", "alder", "ash"]),
        ((0.0, None, 0.0), None, ["hazel", "ash", "alder"]),
        ((None, None, None), None, ["hazel", "alder", "ash"]),
    ],
)
def test_not_known_is_not_none(
    given: tuple[float | None, ...], state: float | None, order: list[str]
) -> None:
    forecast = Forecast(
        date(2030, 3, 3),
        {11: {kind: (value, None, None) for kind, value in zip(KINDS, given, strict=True)}},
    )
    found = pollen.levels(forecast, 11, KINDS, date(2030, 3, 3))
    assert [item.kind for item in found] == order
    assert pollen.state(found) == state


def test_high_is_from_the_level_on() -> None:
    found = [Level("hazel", 2.0), Level("alder", None)]
    assert pollen.is_high(found, 1.5)
    assert pollen.is_high(found, 2.0)
    assert not pollen.is_high(found, 2.5)
    assert not pollen.is_high([Level("alder", None)], 1.0)


@pytest.mark.parametrize(
    ("file", "today", "tomorrow"),
    [
        # Yesterday's file before 11:00: its "today" is yesterday.
        ("2030-03-02", 3.0, 1.0),
        ("2030-03-03", 0.0, 3.0),
        ("2030-03-01", 1.0, None),
        ("2030-02-28", None, None),
        # Dated ahead: nothing for today until that date.
        ("2030-03-04", None, 0.0),
        ("2030-03-05", None, None),
    ],
)
def test_values_belong_to_a_date(file: str, today: float | None, tomorrow: float | None) -> None:
    forecast = read(file, {"hazel": days("0", "3", "1")})
    day = date(2030, 3, 3)
    assert levels(forecast, day)["hazel"] == today
    assert levels(forecast, day + timedelta(days=1))["hazel"] == tomorrow


@pytest.mark.parametrize(("file", "next_day"), [("2030-03-30", 31), ("2030-12-31", 1)])
def test_the_nights_of_the_clock_change_and_of_the_new_year(file: str, next_day: int) -> None:
    forecast = read(file, {"hazel": days("1", "2", "3")})
    day = date.fromisoformat(file) + timedelta(days=1)
    assert day.day == next_day
    assert levels(forecast, day)["hazel"] == 2.0


def test_an_older_file_is_not_taken_unless_the_held_one_lies_ahead() -> None:
    held, older = read("2030-03-03", {}), read("2030-03-02", {})
    assert not pollen.newer(held, older, date(2030, 3, 3))
    assert pollen.newer(held, held, date(2030, 3, 3))
    assert pollen.newer(older, held, date(2030, 3, 3))
    assert pollen.newer(held, older, date(2030, 3, 2))


@pytest.mark.parametrize(
    ("file", "now", "newest"),
    [
        ("2030-03-02", "11:09", True),
        ("2030-03-02", "11:10", False),
        ("2030-03-03", "11:10", True),
        ("2030-03-03", "08:00", True),
        ("2030-03-01", "08:00", False),
        ("2030-03-04", "12:00", False),
    ],
)
def test_the_newest_file(file: str, now: str, newest: bool) -> None:
    moment = datetime.fromisoformat(f"2030-03-03 {now}").replace(tzinfo=ZONE)
    assert pollen.is_newest(read(file, {}), moment) is newest
    assert not pollen.is_newest(None, moment)


@pytest.mark.parametrize(
    ("now", "within"), [("06:59", False), ("07:00", True), ("10:00", True), ("10:01", False)]
)
def test_the_hours_of_the_message(now: str, within: bool) -> None:
    moment = datetime.fromisoformat(f"2030-03-03 {now}:30").replace(tzinfo=ZONE)
    assert pollen.message_hours(moment) is within


def test_the_regions_of_the_dwd() -> None:
    assert len(pollen.REGIONS) == 27
    assert {20, 50} <= set(pollen.REGIONS)
    forecast = pollen.read_answer(body("2030-03-03", {20: {"hazel": days("3")}}))
    assert set(forecast.regions) == set(pollen.REGIONS)
    assert levels(forecast, date(2030, 3, 3), 20)["hazel"] == 3.0


def test_an_answer_that_lacks_regions_is_taken() -> None:
    forecast = pollen.read_answer(body("2030-03-03", regions=(12, 50)))
    assert set(forecast.regions) == {12, 50}
    assert levels(forecast, date(2030, 3, 3))["hazel"] is None


def mutated(**change: Any) -> bytes:
    data = document("2030-03-03")
    data.update(change)
    return json.dumps(data).encode()


@pytest.mark.parametrize(
    "answered",
    [
        b"<!DOCTYPE html><p>nothing</p>",
        body("2030-03-03")[:-20],
        b"[" * 100_000 + b"]" * 100_000,
        b'{"a":' * 40_000 + b"1" + b"}" * 40_000,
        b"9" * 6000,
        b"\xff\xfe",
        b"[]",
        mutated(content={}),
        mutated(content=[]),
        mutated(content=[1, {"Pollen": 1}, {"Pollen": {}, "region_id": 7, "partregion_id": -1}]),
        mutated(last_update=None),
        mutated(last_update="soon"),
        mutated(last_update="2030-02-30 11:00 Uhr"),
        mutated(last_update="9999-12-31 11:00 Uhr"),
        mutated(last_update="2030-03-03 11:00 Uhr extra"),
    ],
)
def test_what_is_not_the_file_is_refused(answered: bytes) -> None:
    with pytest.raises(Unreadable) as raised:
        pollen.read_answer(answered)
    assert str(raised.value) == ""


def test_the_store_holds_every_region_and_kind_as_numbers() -> None:
    forecast = read("2030-03-03", {"hazel": days("2-3", "-1", "1")})
    data = json.loads(json.dumps(pollen.to_data(forecast)))
    assert pollen.from_data(data) == forecast
    assert data["regions"]["11"]["hazel"] == [2.5, None, 1.0]
    assert set(data["regions"]) == {str(region) for region in pollen.REGIONS}
    assert "Planted" not in json.dumps(data)


@pytest.mark.parametrize(
    "data",
    [
        None,
        {},
        {"date": "2030-03-03"},
        {"date": "9999-12-31", "regions": {}},
        {"date": "2030-03-03", "regions": {"11": {"hazel": [1, 2]}}},
        {"date": "2030-03-03", "regions": {"11": {"hazel": [True, None, None]}}},
        {"date": "2030-03-03", "regions": {"11": {"hazel": [7, None, None]}}},
        {"date": "2030-03-03", "regions": {"11": {"oak": [1, 1, 1]}}},
    ],
)
def test_a_stored_forecast_that_is_none_raises(data: object) -> None:
    with pytest.raises((ValueError, TypeError, KeyError, AttributeError)):
        pollen.from_data(data)


# --- the block ----------------------------------------------------------------------------------


def config(**block: Any) -> schema.PollenConfig | None:
    given = {"region": 11, "kinds": ["hazel", "alder"], **block}
    given = {key: value for key, value in given.items() if value is not ...}
    return schema.parse({"version": 1, "pollen": given}).pollen


def test_the_block_and_its_defaults() -> None:
    assert schema.parse({"version": 1}).pollen is None
    found = config()
    assert found == schema.PollenConfig(11, ("hazel", "alder"), 2.5, False)
    chosen = config(region=124, kinds=list(pollen.KINDS), from_level=1, message=True)
    assert chosen == schema.PollenConfig(124, pollen.KINDS, 1.0, True)


@pytest.mark.parametrize("region", pollen.REGIONS)
def test_every_number_of_the_list_is_taken(region: int) -> None:
    found = config(region=region)
    assert found is not None
    assert found.region == region


def test_the_block_is_in_no_representation() -> None:
    found = schema.parse({"version": 1, "pollen": {"region": 124, "kinds": ["ragweed"]}})
    assert "124" not in repr(found)
    assert "ragweed" not in repr(found)


@pytest.mark.parametrize(
    ("block", "field"),
    [
        ({"region": 10}, "pollen.region"),
        ({"region": 120}, "pollen.region"),
        ({"region": -1}, "pollen.region"),
        ({"region": 13}, "pollen.region"),
        ({"region": "11"}, "pollen.region"),
        ({"region": True}, "pollen.region"),
        ({"region": 11.0}, "pollen.region"),
        ({"region": ...}, "pollen.region"),
        ({"kinds": ...}, "pollen.kinds"),
        ({"kinds": []}, "pollen.kinds"),
        ({"kinds": "hazel"}, "pollen.kinds"),
        ({"kinds": ["hazel", "oakish"]}, "pollen.kinds[1]"),
        ({"kinds": ["hazel", "hazel"]}, "pollen.kinds[1]"),
        ({"kinds": [["hazel"]]}, "pollen.kinds[0]"),
        ({"from_level": True}, "pollen.from_level"),
        ({"from_level": 0.5}, "pollen.from_level"),
        ({"from_level": "2.5"}, "pollen.from_level"),
        ({"from_level": 4}, "pollen.from_level"),
        ({"message": "yes"}, "pollen.message"),
        ({"message": 1}, "pollen.message"),
        ({"secretish": 1}, "pollen"),
        ({"ragweed": True}, "pollen"),
    ],
)
def test_each_refusal_names_its_field_and_no_value(block: dict[str, Any], field: str) -> None:
    with pytest.raises(schema.ConfigError) as raised:
        config(**block)
    (error,) = raised.value.errors
    assert error.startswith(f'field "{field}":')


@pytest.mark.parametrize(
    "block",
    [
        {"region": 987654},
        {"region": "zzsecret"},
        {"kinds": ["zzsecret"]},
        {"kinds": "zzsecret"},
        {"from_level": "zzsecret"},
        {"from_level": 987654},
        {"message": "zzsecret"},
        {"Zz Secret": 1},
    ],
)
def test_no_refusal_holds_the_value(block: dict[str, Any]) -> None:
    with pytest.raises(schema.ConfigError) as raised:
        config(**block)
    told = str(raised.value)
    assert [word for word in ("zzsecret", "987654", "Zz Secret") if word in told] == []


def test_a_region_with_parts_says_so() -> None:
    with pytest.raises(schema.ConfigError) as raised:
        config(region=110)
    assert raised.value.errors == ['field "pollen.region": has parts: enter the number of the part']


@pytest.mark.parametrize("block", [None, [], 11, "hazel"])
def test_a_block_that_is_no_mapping(block: object) -> None:
    with pytest.raises(schema.ConfigError) as raised:
        schema.parse({"version": 1, "pollen": block})
    assert raised.value.errors == ['field "pollen": must be a mapping with "region" and "kinds"']
