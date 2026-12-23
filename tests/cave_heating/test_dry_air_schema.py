"""The ``dry_air:`` block of ``heating.yaml`` (concept section 5.17): its defaults, its bounds
and each refusal by its field."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.cave_heating.dry_air import DryAirConfig
from custom_components.cave_heating.schema import ConfigError, parse

NEEDS_GUARD = (
    'Field "dry_air": needs the mould guard, which supplies the rooms and says which are damp: '
    'add "mould: {}".'
)
NEEDS_OUTDOOR = 'Field "dry_air": needs outdoor_temperature, to know the cold days.'


def heating(block: Any, **fields: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "version": 1,
        "outdoor_temperature": "sensor.outdoor_temperature",
        "mould": {},
        "dry_air": block,
        "rooms": [
            {
                "id": "a",
                "name": "Room A",
                "trvs": [{"entity": "climate.a"}],
                "temperature_sensor": "sensor.a_t",
                "humidity_sensor": "sensor.a_h",
            }
        ],
    }
    data.update(fields)
    return {key: value for key, value in data.items() if value is not None}


def errors(data: dict[str, Any]) -> list[str]:
    with pytest.raises(ConfigError) as raised:
        parse(data)
    return raised.value.errors


def test_an_empty_block_takes_every_default() -> None:
    assert parse(heating({})).dry_air == DryAirConfig(below=35.0, days=3, recipients=())


def test_a_home_without_the_block_has_none() -> None:
    assert parse(heating(None)).dry_air is None


@pytest.mark.parametrize(("key", "value"), [("below", 20), ("below", 40), ("days", 2), ("days", 7)])
def test_both_bounds_are_accepted(key: str, value: int) -> None:
    config = parse(heating({key: value})).dry_air
    assert config is not None
    assert getattr(config, key) == value


def test_recipients() -> None:
    config = parse(heating({"recipients": ["notify.mobile_app_pixel_8"]})).dry_air
    assert config is not None
    assert config.recipients == ("notify.mobile_app_pixel_8",)


@pytest.mark.parametrize(
    ("block", "field"),
    [
        ({"below": 19.9}, "dry_air.below"),
        ({"below": 40.1}, "dry_air.below"),
        ({"below": True}, "dry_air.below"),
        ({"below": "35"}, "dry_air.below"),
        ({"days": 1}, "dry_air.days"),
        ({"days": 8}, "dry_air.days"),
        ({"days": True}, "dry_air.days"),
        ({"days": 2.5}, "dry_air.days"),
        ({"days": "3"}, "dry_air.days"),
        ({"recipients": "notify.mobile_app_pixel_8"}, "dry_air.recipients"),
        ({"recipients": ["sensor.x"]}, "dry_air.recipients[0]"),
        ({"recipients": ["notify.a", "notify.a"]}, "dry_air.recipients[1]"),
        ({"above": 60}, "dry_air.above"),
        ([], "dry_air"),
    ],
)
def test_each_refusal_names_its_field(block: Any, field: str) -> None:
    (error,) = errors(heating(block))
    assert f'"{field}"' in error, error


def test_without_the_mould_guard_it_is_refused() -> None:
    assert errors(heating({}, mould=None)) == [NEEDS_GUARD]


def test_without_the_outdoor_temperature_it_is_refused() -> None:
    assert NEEDS_OUTDOOR in errors(heating({}, outdoor_temperature=None, mould=None))
    assert errors(heating({}, outdoor_temperature=None)) == [NEEDS_OUTDOOR]
