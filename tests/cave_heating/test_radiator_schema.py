"""The ``radiator_check:`` block of heating.yaml (work package 88, concept section 5.15)."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.cave_heating.radiator_check import RadiatorConfig
from custom_components.cave_heating.schema import ConfigError, parse

OUTDOOR = "sensor.outdoor_temperature"
NEEDED: dict[str, Any] = {"preheat": {}, "insights": {}, "outdoor_temperature": OUTDOOR}


def _config(**fields: Any) -> dict[str, Any]:
    room = {
        "id": "den",
        "name": "Den",
        "trvs": [{"entity": "climate.den"}],
        "schedule": "schedule.den",
    }
    return {"version": 1, "rooms": [room], **fields}


def _errors(**fields: Any) -> list[str]:
    with pytest.raises(ConfigError) as caught:
        parse(_config(**fields))
    return caught.value.errors


def test_a_file_without_the_block_is_as_before() -> None:
    assert parse(_config()).radiator_check is None
    assert parse(_config(radiator_check=None)).radiator_check is None


def test_an_empty_block_takes_every_default() -> None:
    assert parse(_config(radiator_check={}, **NEEDED)).radiator_check == RadiatorConfig()
    assert RadiatorConfig().slower == 1.6


def test_every_key_is_read() -> None:
    block = {"slower": 2, "recipients": ["notify.mobile_app_phone"]}
    assert parse(_config(radiator_check=block, **NEEDED)).radiator_check == RadiatorConfig(
        2.0, ("notify.mobile_app_phone",)
    )


@pytest.mark.parametrize("missing", ["preheat", "insights", "outdoor_temperature"])
def test_it_needs_what_it_reads(missing: str) -> None:
    fields = {key: value for key, value in NEEDED.items() if key != missing}
    (error,) = _errors(radiator_check={}, **fields)
    assert error.startswith(f'Field "radiator_check": needs {missing}')


@pytest.mark.parametrize(
    ("block", "field"),
    [
        ({"slower": 1.2}, "radiator_check.slower"),
        ({"slower": 3.1}, "radiator_check.slower"),
        ({"slower": "2"}, "radiator_check.slower"),
        ({"faster": 2}, "radiator_check.faster"),
        ({"recipients": "notify.a"}, "radiator_check.recipients"),
        ({"recipients": ["light.a"]}, "radiator_check.recipients[0]"),
    ],
)
def test_a_wrong_value_is_named_by_its_field(block: dict[str, Any], field: str) -> None:
    assert any(field in error for error in _errors(radiator_check=block, **NEEDED))
