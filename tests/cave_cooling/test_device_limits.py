"""Work package 48: the cooled room's target is one the air conditioner accepts.

The fake unit reports a range and a step as the Midea integration does (16 to 30 °C in whole
degrees for a unit without half degrees); the room's target follows them, is refused outside,
and a stored target outside becomes the nearest accepted one.
"""

from __future__ import annotations

import logging
import math
from typing import Any

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from custom_components.cave_cooling.const import DOMAIN, STORAGE_KEY
from custom_components.cave_cooling.logic import (
    DEFAULT_RANGE,
    RoomLogic,
    Stored,
    TargetRange,
    UnitReport,
    room_range,
    target_range,
)
from custom_components.cave_cooling.schema import RoomConfig
from tests.cave_cooling.fakes import CLIMATE, COOLING, UNIT, Cooling


@pytest.fixture
async def cooling(hass: HomeAssistant, freezer: Any) -> Cooling:
    rig = Cooling(hass, freezer)
    await rig.async_setup()
    return rig


def limits(hass: HomeAssistant) -> tuple[float, float, float]:
    found = hass.states.get(CLIMATE)
    assert found is not None
    attributes = found.attributes
    return (attributes["min_temp"], attributes["max_temp"], attributes["target_temp_step"])


def target(hass: HomeAssistant) -> float:
    found = hass.states.get(CLIMATE)
    assert found is not None
    return float(found.attributes["temperature"])


async def set_target(hass: HomeAssistant, value: float) -> None:
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": CLIMATE, "temperature": value}, blocking=True
    )


def with_target(value: float) -> dict[str, Any]:
    rooms = [{**COOLING["rooms"][0], "target": value}]
    return {**COOLING, "rooms": rooms}


async def test_the_room_follows_the_units_range_and_step(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    """The fake unit reports 16 to 30 °C in whole degrees; the room's target keeps its half
    degrees (it is never sent, C4). A narrower report narrows the room at once, without a
    restart, to the half degrees within it."""
    await cooling.async_start()
    assert limits(hass) == (16.0, 30.0, 0.5)
    cooling.unit.person(min_temp=17.2, max_temp=29.0, target_temperature_step=1.0)
    await hass.async_block_till_done()
    assert limits(hass) == (17.5, 29.0, 0.5)


async def test_a_target_outside_is_refused_with_the_range_in_the_message(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    await cooling.async_start()
    cooling.unit.person(min_temp=18.0, max_temp=28.0)
    await hass.async_block_till_done()
    with pytest.raises(ServiceValidationError):
        await set_target(hass, 17.0)
    runtime = hass.config_entries.async_entries(DOMAIN)[0].runtime_data
    with pytest.raises(ServiceValidationError) as raised:
        runtime.set_target("bedroom", 29.0)
    error = raised.value
    assert (error.translation_domain, error.translation_key) == (
        DOMAIN,
        "temperature_out_of_range",
    )
    assert error.translation_placeholders == {
        "temperature": "29",
        "min": "18",
        "max": "28",
        "step": "0.5",
    }
    assert target(hass) == 25.0, "unchanged"
    await set_target(hass, 23.5)
    assert target(hass) == 23.5, "within: half degrees on a unit of whole degrees"
    await set_target(hass, 23.3)
    assert target(hass) == 23.5, "rounded to half degrees, half up"


async def test_a_stored_target_outside_becomes_the_nearest_accepted_and_is_kept(
    hass: HomeAssistant,
    cooling: Cooling,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A target of 16 °C from cooling.yaml on a unit that accepts 18 to 28: 18, logged once,
    and stored."""
    cooling.unit.person(min_temp=18.0, max_temp=28.0)
    await hass.async_block_till_done()
    with caplog.at_level(logging.INFO):
        await cooling.async_start(with_target(16.0))
        await cooling.advance(10 * 60)
    assert target(hass) == 18.0
    said = [record for record in caplog.records if "the cooling target was 16" in record.message]
    assert len(said) == 1
    assert said[0].levelno == logging.INFO
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    room = hass_storage[STORAGE_KEY]["data"]["rooms"]["bedroom"]
    assert room["target"] == 18.0
    assert room["unit_range"] == [18.0, 28.0, 1.0]


async def test_the_last_range_is_kept_across_a_restart(
    hass: HomeAssistant, cooling: Cooling, hass_storage: dict[str, Any]
) -> None:
    """An unreachable unit after a restart still limits the room by the range it reported."""
    cooling.unit.person(min_temp=18.0, max_temp=28.0, target_temperature_step=0.5)
    await hass.async_block_till_done()
    await cooling.async_start()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    cooling.unit.set_available(False)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert limits(hass) == (18.0, 28.0, 0.5)


async def test_a_stored_half_degree_target_is_kept_on_a_unit_of_whole_degrees(
    hass: HomeAssistant, cooling: Cooling, hass_storage: dict[str, Any]
) -> None:
    """Review 1 of work package 48: only the unit's range limits T, not its step."""
    cooling.unit.person(min_temp=16.0, max_temp=30.0, target_temperature_step=1.0)
    await hass.async_block_till_done()
    await cooling.async_start(with_target(24.5))
    await cooling.advance(10 * 60)
    assert target(hass) == 24.5


def test_without_a_report_a_stored_target_is_not_fitted() -> None:
    """The PortaSplit's default range never rewrites a target; only a reported range does."""
    logic = RoomLogic(RoomConfig(id="bedroom", name="Schlafzimmer", unit=UNIT))
    logic.state.target = 31.0
    assert logic.fit_target() is None
    assert logic.target == 31.0
    logic.unit_report(1.0, UnitReport(mode="off", min_temp=16.0, max_temp=30.0, step=1.0))
    assert logic.fit_target() == (31.0, 30.0)
    assert logic.target == 30.0


DAMAGED: list[Any] = [1e30, 1e15, -1e30, math.nan, math.inf, "inf", "warm"]


@pytest.mark.parametrize("value", DAMAGED, ids=repr)
async def test_a_damaged_stored_target_takes_the_default_and_says_so(
    hass: HomeAssistant,
    cooling: Cooling,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
    value: Any,
) -> None:
    """Issue #133: a target outside -50 to 100 °C, not a number or a string, which only a file
    edited by hand holds: the setup succeeds, the room's target is the configured one (1e15 is
    not clamped to 30), and one warning names the setting."""
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {"rooms": {"bedroom": {"target": value, "unit_range": [16.0, 30.0, 1.0]}}},
    }
    with caplog.at_level(logging.WARNING):
        await cooling.async_start(with_target(24.0))
        await cooling.advance(10 * 60)
    assert hass.config_entries.async_entries(DOMAIN)[0].state is ConfigEntryState.LOADED
    assert target(hass) == 24.0
    warnings = [
        record.getMessage()
        for record in caplog.records
        if record.levelno == logging.WARNING and "The state file holds" in record.getMessage()
    ]
    assert len(warnings) == 1, warnings
    assert "room bedroom: the cooling target" in warnings[0]


@pytest.mark.parametrize(("value", "kept"), [(-50.0, 16.0), (100.0, 30.0), (31.0, 30.0)])
def test_a_stored_target_within_the_window_is_read(value: float, kept: float) -> None:
    """Within -50 to 100 °C a stored target is read as it is, and fitted to the unit's range
    once it has reported, as before issue #133."""
    stored = Stored.from_dict({"target": value})
    assert stored.target == value
    logic = RoomLogic(RoomConfig(id="bedroom", name="Schlafzimmer", unit=UNIT), stored)
    logic.unit_report(1.0, UnitReport(mode="off", min_temp=16.0, max_temp=30.0, step=1.0))
    assert logic.fit_target() == (value, kept)


@pytest.mark.parametrize(
    ("value", "fitted"),
    [(1e30, 30.0), (1e300, 30.0), (-1e30, 16.0), (math.inf, 30.0), (-math.inf, 16.0)],
)
def test_fit_takes_any_value_however_large(value: float, fitted: float) -> None:
    assert TargetRange(16.0, 30.0, 0.5).fit(value) == fitted


def test_fit_refuses_not_a_number() -> None:
    with pytest.raises(ValueError, match="not a number"):
        TargetRange(16.0, 30.0, 0.5).fit(math.nan)


@pytest.mark.parametrize(
    ("unit", "expected"),
    [
        (TargetRange(16.0, 30.0, 1.0), TargetRange(16.0, 30.0, 0.5)),
        (TargetRange(16.2, 29.8, 1.0), TargetRange(16.5, 29.5, 0.5)),
        (TargetRange(16.0, 30.0, 0.1), TargetRange(16.0, 30.0, 0.5)),
        (TargetRange(20.1, 20.4, 0.1), TargetRange(20.1, 20.1, 0.5)),
    ],
)
def test_the_rooms_range_is_the_units_in_half_degrees(
    unit: TargetRange, expected: TargetRange
) -> None:
    accepted = room_range(unit)
    assert accepted == expected
    for value in (accepted.minimum, accepted.maximum, unit.minimum, unit.maximum, 22.3):
        fitted = accepted.fit(value)
        assert accepted.fit(fitted) == fitted, "a fitted target fits to itself"


def test_without_a_report_the_range_is_the_portasplits() -> None:
    logic = RoomLogic(RoomConfig(id="bedroom", name="Schlafzimmer", unit=UNIT))
    assert logic.target_range == DEFAULT_RANGE == TargetRange(16.0, 30.0, 0.5)
    logic.unit_report(0.0, UnitReport(mode=None))
    assert logic.target_range == DEFAULT_RANGE, "an unreachable unit reports no range"
    logic.unit_report(1.0, UnitReport(mode="off", min_temp=17.0, max_temp=31.0, step=None))
    assert logic.target_range == TargetRange(17.0, 31.0, 0.5), "no step: half degrees"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ([18, 28, 1], (18.0, 28.0, 1.0)),
        ([28, 18, 1], None),
        ([18, 28], None),
        (["18", 28, 1], None),
        ([True, 28, 1], None),
        ("18-28", None),
    ],
)
def test_a_stored_range_is_read_only_when_it_is_one(raw: Any, expected: Any) -> None:
    assert Stored.from_dict({"unit_range": raw}).unit_range == expected


@pytest.mark.parametrize(
    ("minimum", "maximum", "step", "expected"),
    [
        (16.0, 30.0, 1.0, TargetRange(16.0, 30.0, 1.0)),
        (16.0, 30.0, 0.0, TargetRange(16.0, 30.0, 0.5)),
        (16.0, 30.0, float("nan"), TargetRange(16.0, 30.0, 0.5)),
        (30.0, 16.0, 1.0, None),
        (float("-inf"), 30.0, 1.0, None),
    ],
)
def test_a_units_range(
    minimum: float, maximum: float, step: float, expected: TargetRange | None
) -> None:
    assert target_range(minimum, maximum, step) == expected


@pytest.mark.parametrize(
    ("value", "fitted"),
    [(15.0, 18.0), (18.0, 18.0), (22.5, 23.0), (22.4, 22.0), (28.0, 28.0), (31.0, 28.0)],
)
def test_fit_rounds_half_up_then_clamps(value: float, fitted: float) -> None:
    assert TargetRange(18.0, 28.0, 1.0).fit(value) == fitted
