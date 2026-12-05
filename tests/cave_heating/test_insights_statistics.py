"""The insights' sensors as Home Assistant's long-term statistics (concept section 5.8).

With the recorder running, Home Assistant compiles hourly statistics of a sensor with the state
class ``total`` and a ``last_reset``: each hour's ``sum`` grows by what the sensor counted, also
across the reset at the start of a day, so a statistics graph shows a day's hours as its change.
Days last an hour here (``insights_day: 3600``), so that one day is one hour of statistics.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.recorder import Recorder, get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant.components.recorder.common import (
    async_wait_recording_done,
    do_adhoc_statistics,
)

from tests.cave_heating.fakes import FakeHome, config, room

HEAT = "sensor.cave_living_room_heat_call_time"
MIN = timedelta(minutes=1)
HOUR = timedelta(hours=1)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    recorder_mock: Recorder, enable_custom_integrations: None
) -> None:
    """The recorder before Home Assistant starts, as its test fixture requires."""


async def compile_hour(hass: HomeAssistant, start: datetime) -> None:
    """Compile the statistics of the hour from ``start`` as the recorder does every 5 minutes."""
    for minute in range(0, 60, 5):
        do_adhoc_statistics(hass, start=start + timedelta(minutes=minute))
    await async_wait_recording_done(hass)


async def sums(hass: HomeAssistant, since: datetime) -> list[tuple[datetime, float]]:
    await async_wait_recording_done(hass)
    rows: dict[str, list[Any]] = await get_instance(hass).async_add_executor_job(
        statistics_during_period, hass, since, None, {HEAT}, "hour", None, {"sum"}
    )
    return [(dt_util.utc_from_timestamp(row["start"]), row["sum"]) for row in rows.get(HEAT, [])]


async def test_a_days_hours_are_the_change_of_its_statistics(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, home: FakeHome
) -> None:
    freezer.move_to("2026-11-30 06:50:00+00:00")
    trv = await home.thermostat("climate.living_trv", target=21.0, current=20.0)
    await home.start(
        config(
            room("living_room", "climate.living_trv"), insights={}, timing={"insights_day": 3600}
        )
    )
    first = datetime(2026, 11, 30, 7, 0, tzinfo=dt_util.UTC)
    await home.advance(freezer, first - dt_util.utcnow())
    await home.advance(freezer, 30 * MIN)  # 07:00 to 07:30 calling
    trv.report(current=21.0)
    await home.advance(freezer, 30 * MIN)  # 07:30 to 08:00 not
    trv.report(current=20.0)
    await home.advance(freezer, 12 * MIN)  # 08:00 to 08:12 calling
    trv.report(current=21.0)
    await home.advance(freezer, 49 * MIN)  # to 09:01
    days = home.state(HEAT).attributes["days"]
    assert [day["hours"] for day in days[-2:]] == [0.5, 0.2]
    for hour in (first - HOUR, first, first + HOUR):
        await compile_hour(hass, hour)
    rows = await sums(hass, first - HOUR)
    by_hour = dict(rows)
    assert by_hour[first] - by_hour.get(first - HOUR, 0.0) == pytest.approx(0.5)
    assert by_hour[first + HOUR] - by_hour[first] == pytest.approx(0.2)
