"""Readings by radio in the long-term statistics (work package 30, rule K10): one reading per
allocator and day in the storage, and every telegram's value as the point of its hour in the
statistics only, kept when the next day's reading is written."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.recorder import Recorder, get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import async_fire_mqtt_message
from pytest_homeassistant.components.recorder.common import async_wait_recording_done
from pytest_homeassistant.typing import MqttMockHAClient

from custom_components.cave_costs.const import STORAGE_KEY
from tests.cave_costs.rig import start_costs
from tests.cave_costs.synthetic import LIVING, at, config_data

STATISTIC = "cave_costs:living_window_units"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    recorder_mock: Recorder, enable_custom_integrations: None
) -> None:
    """The recorder before Home Assistant starts, as its test fixture requires."""


@pytest.fixture
def expected_lingering_timers() -> bool:
    """The test library's MQTT client keeps its periodic housekeeping timer after the test."""
    return True


@pytest.fixture(autouse=True)
async def clock(freezer: FrozenDateTimeFactory, hass: HomeAssistant) -> FrozenDateTimeFactory:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(at(2026, 1, 20, 0, 5))
    return freezer


async def statistics(hass: HomeAssistant) -> list[tuple[datetime, float, float]]:
    await hass.async_block_till_done(wait_background_tasks=True)
    await async_wait_recording_done(hass)
    rows: dict[str, list[Any]] = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        at(2020, 1, 1),
        None,
        {STATISTIC},
        "hour",
        None,
        {"state", "sum"},
    )
    return [
        (datetime.fromtimestamp(row["start"], tz=at(2026, 1, 1).tzinfo), row["state"], row["sum"])
        for row in rows.get(STATISTIC, [])
    ]


async def telegram(hass: HomeAssistant, current: int) -> None:
    body = json.dumps({"id": LIVING, "meter": "qcaloric", "current_consumption_hca": current})
    async_fire_mqtt_message(hass, f"cave/radio/telegram/{LIVING}", body)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_the_telegrams_between_the_daily_readings_are_statistics_only(
    hass: HomeAssistant,
    mqtt_mock: MqttMockHAClient,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    data = config_data(radio={"driver": "qcaloric"})
    # Installed on 10 January showing 40: the units are counted from there.
    data["radiators"][0]["allocator"] = {"serial": LIVING, "from": "2026-01-10", "start_value": 40}
    await start_costs(hass, data)
    await hass.async_block_till_done(wait_background_tasks=True)

    await telegram(hass, 100)  # 00:05, the day's reading
    for hour, value in ((1, 103), (2, 107), (2, 108)):
        freezer.move_to(at(2026, 1, 20, hour, 30))
        await telegram(hass, value)
    freezer.move_to(at(2026, 1, 21, 0, 2))
    await telegram(hass, 130)  # the next day's reading

    assert await statistics(hass) == [
        (at(2026, 1, 20, 0), 100.0, 60.0),
        (at(2026, 1, 20, 1), 103.0, 63.0),
        (at(2026, 1, 20, 2), 108.0, 68.0),
        (at(2026, 1, 21, 0), 130.0, 90.0),
    ]
    readings = hass_storage[STORAGE_KEY]["data"]["ledger"]["readings"]
    assert [(r["value"], r["source"]) for r in readings] == [("100", "radio"), ("130", "radio")]
