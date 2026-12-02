"""The readings as long-term statistics per allocator, rebuilt from the storage (rule K10)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.recorder import Recorder, get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.core import HomeAssistant
from pytest_homeassistant.components.recorder.common import async_wait_recording_done

from custom_components.cave_costs.const import DOMAIN
from tests.cave_costs.rig import call, start_costs
from tests.cave_costs.synthetic import at, config_data

LIVING = "cave_costs:living_window_units"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    recorder_mock: Recorder, enable_custom_integrations: None
) -> None:
    """The recorder before Home Assistant starts, as its test fixture requires."""


@pytest.fixture(autouse=True)
async def clock(freezer: FrozenDateTimeFactory, hass: HomeAssistant) -> FrozenDateTimeFactory:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(at(2026, 4, 2, 12))
    return freezer


async def statistics(
    hass: HomeAssistant, statistic: str = LIVING
) -> list[tuple[datetime, float, float]]:
    await hass.async_block_till_done(wait_background_tasks=True)
    await async_wait_recording_done(hass)
    rows: dict[str, list[Any]] = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        at(2020, 1, 1),
        None,
        {statistic},
        "hour",
        None,
        {"state", "sum"},
    )
    return [
        (datetime.fromtimestamp(row["start"], tz=at(2026, 1, 1).tzinfo), row["state"], row["sum"])
        for row in rows.get(statistic, [])
    ]


async def readings(hass: HomeAssistant) -> None:
    for when, value in (
        (at(2026, 1, 1, 9, 20), 30),
        (at(2026, 2, 1, 18, 5), 330),
        (at(2026, 3, 1, 8), 590),
    ):
        await call(
            hass, "record_reading", radiator="living_window", value=value, time=when.isoformat()
        )


async def test_the_readings_are_statistics_per_allocator(hass: HomeAssistant) -> None:
    await start_costs(hass, config_data())
    await readings(hass)
    assert await statistics(hass) == [
        (at(2026, 1, 1, 9), 30.0, 30.0),
        (at(2026, 2, 1, 18), 330.0, 330.0),
        (at(2026, 3, 1, 8), 590.0, 590.0),
    ]


async def test_emptied_statistics_are_rebuilt_from_the_storage(hass: HomeAssistant) -> None:
    await start_costs(hass, config_data())
    await readings(hass)
    # The start-up check of the statistics runs in the background; let it and the recorder
    # finish first, so that it cannot write after the statistics have been emptied.
    await hass.async_block_till_done(wait_background_tasks=True)
    await async_wait_recording_done(hass)
    get_instance(hass).async_clear_statistics([LIVING])
    assert await statistics(hass) == []
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert [row[2] for row in await statistics(hass)] == [30.0, 330.0, 590.0]


async def test_a_corrected_past_reading_rewrites_the_statistics_after_it(
    hass: HomeAssistant,
) -> None:
    await start_costs(hass, config_data())
    await readings(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    ledger = entry.runtime_data.ledger
    february = next(r for r in ledger.readings if r.time == at(2026, 2, 1, 18, 5))
    await call(hass, "correct_reading", radiator="living_window", reading_id=february.id, value=300)
    assert await statistics(hass) == [
        (at(2026, 1, 1, 9), 30.0, 30.0),
        (at(2026, 2, 1, 18), 300.0, 300.0),
        (at(2026, 3, 1, 8), 590.0, 590.0),
    ]
    # The old value is kept in the storage, superseded.
    assert [(r.value, r.superseded_by is not None) for r in entry.runtime_data.ledger.readings] == [
        (30, False),
        (330, True),
        (590, False),
        (300, False),
    ]
