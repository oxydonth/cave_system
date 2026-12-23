"""``cave_heating.month`` in Home Assistant with its recorder: what it reads, who may call it, what
it refuses, and an outage as the real recorder compiles it."""

from __future__ import annotations

import asyncio
import threading
import time
from datetime import date, datetime, timedelta
from typing import Any
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.components.recorder import Recorder, get_instance, statistics
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockUser, async_fire_time_changed
from pytest_homeassistant.components.recorder.common import (
    async_wait_recording_done,
    do_adhoc_statistics,
)

from custom_components.cave_heating import services
from custom_components.cave_heating.book import RoomDay
from custom_components.cave_heating.const import DOMAIN
from tests.cave_heating.fakes import FakeHome, config, room

TRV = "climate.living_trv"
SENSOR = "sensor.t"
ZONE = "Europe/Berlin"
BOOK_KEY = "cave_heating.days"
NOW = "2027-03-10 12:00:00+01:00"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    recorder_mock: Recorder, enable_custom_integrations: None
) -> None:
    """The recorder before Home Assistant starts, as its test fixture requires."""


def book(first: date, last: date, outage: date | None = None) -> dict[str, Any]:
    days = {}
    day = first
    while day <= last:
        line = RoomDay(heat=3600, heat_known=86400).line()
        run = 4 * 3600 if day == outage else 86400
        days[day.isoformat()] = {"run": run, "rooms": {"living_room": line}}
        day += timedelta(days=1)
    return {"rooms": {"living_room": "Living room"}, "days": days}


def store(hass_storage: dict[str, Any], data: dict[str, Any]) -> None:
    hass_storage[BOOK_KEY] = {"version": 1, "minor_version": 1, "key": BOOK_KEY, "data": data}


async def start(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, **more: Any
) -> None:
    await hass.config.async_set_time_zone(ZONE)
    freezer.move_to(NOW)
    await home.thermostat(TRV, target=21.0, current=20.0)
    home.set(SENSOR, "19.0", unit_of_measurement="°C")
    await home.start(
        config(room("living_room", TRV, temperature_sensor=SENSOR), **{"insights": {}, **more})
    )


async def month(hass: HomeAssistant, asked: str | None = None, **context: Any) -> dict[str, Any]:
    data = {} if asked is None else {"month": asked}
    return await hass.services.async_call(
        DOMAIN, "month", data, blocking=True, return_response=True, **context
    )


def plant(hass: HomeAssistant, statistic: str, first: datetime, hours: int, mean: float) -> None:
    async_import_statistics(
        hass,
        StatisticMetaData(
            mean_type=StatisticMeanType.ARITHMETIC,
            has_sum=False,
            name=None,
            source="recorder",
            statistic_id=statistic,
            unit_class="temperature",
            unit_of_measurement="°C",
        ),
        [
            StatisticData(start=first + timedelta(hours=n), mean=mean, min=mean, max=mean)
            for n in range(hours)
        ],
    )


async def test_two_years_of_statistics_and_only_three_ranges_and_sensors_are_read(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
) -> None:
    store(hass_storage, book(date(2027, 1, 1), date(2027, 3, 9)))
    await start(hass, home, freezer)
    # Two years, hour by hour, of the room's sensor and of one the answer has no use for.
    first = datetime(2025, 3, 1, tzinfo=dt_util.UTC)
    hours = 24 * 365 * 2
    plant(hass, SENSOR, first, hours, 20.0)
    plant(hass, "sensor.other", first, hours, 30.0)
    await async_wait_recording_done(hass)
    calls: list[tuple[set[str], str, int]] = []
    real = statistics.statistics_during_period

    def counting(*args: Any) -> Any:
        found = real(*args)
        calls.append((args[3], args[4], sum(len(rows) for rows in found.values())))
        return found

    with patch.object(statistics, "statistics_during_period", counting):
        answer = await month(hass, "2027-02")

    assert [(ids, period) for ids, period, _rows in calls] == [({SENSOR}, "hour")] * 3
    # February 2027 (672 hours), January 2027 (744) and February 2026 (672), of one sensor.
    assert [rows for _ids, _period, rows in calls] == [672, 744, 672]
    mean = answer["climate"][0]["temperature"]["mean"]
    assert mean["year"] == {"value": 20.0, "days": 28, "change": 0.0, "why": None}


async def test_without_a_sensor_to_read_the_recorder_is_not_asked(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
) -> None:
    """An empty set of statistics would ask the recorder for every one there is."""
    store(hass_storage, book(date(2027, 2, 1), date(2027, 3, 9)))
    await hass.config.async_set_time_zone(ZONE)
    freezer.move_to(NOW)
    await home.thermostat(TRV, target=21.0, current=20.0)
    await home.start(config(room("living_room", TRV), insights={}))
    with (
        patch("custom_components.cave_heating.services.month_rooms", return_value=[]),
        patch.object(statistics, "statistics_during_period") as asked,
    ):
        await month(hass, "2027-02")

    asked.assert_not_called()


async def test_an_outage_that_the_recorder_compiled_as_a_steady_line_is_in_no_mean(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
) -> None:
    outage = date(2027, 3, 8)
    store(hass_storage, book(date(2027, 3, 1), date(2027, 3, 9), outage=outage))
    await start(hass, home, freezer)
    begins = datetime(2027, 3, 1, tzinfo=dt_util.get_time_zone(ZONE))
    plant(hass, SENSOR, dt_util.as_utc(begins), 24 * 7, 20.0)
    plant(hass, SENSOR, dt_util.as_utc(begins + timedelta(days=8)), 24, 20.0)
    await async_wait_recording_done(hass)
    # On the 8th the sensor read 30 when the system stopped; the recorder compiles every period of
    # the day from that last value.
    start_of_day = dt_util.as_utc(datetime(2027, 3, 8, tzinfo=dt_util.get_time_zone(ZONE)))
    freezer.move_to(start_of_day)
    home.set(
        SENSOR,
        "30.0",
        unit_of_measurement="°C",
        state_class="measurement",
        device_class="temperature",
    )
    await async_wait_recording_done(hass)
    for five in range(24 * 12):
        do_adhoc_statistics(hass, start=start_of_day + timedelta(minutes=5 * five))
    await async_wait_recording_done(hass)
    freezer.move_to(NOW)
    rows = await get_instance(hass).async_add_executor_job(
        statistics.statistics_during_period,
        hass,
        start_of_day,
        start_of_day + timedelta(days=1),
        {SENSOR},
        "hour",
        None,
        {"mean"},
    )
    assert {row["mean"] for row in rows[SENSOR]} == {30.0}  # the steady line is there

    answer = await month(hass, "2027-03")

    levels = answer["climate"][0]["temperature"]
    assert levels["mean"]["now"] == {"value": 20.0, "days": 8}
    assert levels["high"]["now"]["value"] == 20.0


async def test_a_user_who_is_no_administrator_gets_the_answer(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    local_auth: Any,
) -> None:
    store(hass_storage, book(date(2027, 2, 1), date(2027, 3, 9)))
    await start(hass, home, freezer)
    group = await hass.auth.async_get_group(GROUP_ID_USER)
    partner = MockUser(groups=[group]).add_to_hass(hass)

    answer = await month(hass, context=Context(user_id=partner.id))

    assert answer["month"] == "2027-03"  # the month of yesterday
    assert answer["heat"]["total"]["now"] == {"value": 9.0, "days": 9}


@pytest.mark.parametrize(
    ("asked", "key"), [("2027-04", "month_future"), ("2027-01", "month_before")]
)
async def test_a_month_before_the_first_data_or_after_the_running_one_is_refused(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    asked: str,
    key: str,
) -> None:
    store(hass_storage, book(date(2027, 2, 1), date(2027, 3, 9)))
    await start(hass, home, freezer)

    with pytest.raises(ServiceValidationError) as refused:
        await month(hass, asked)

    assert refused.value.translation_key == key


async def test_without_insights_it_is_refused(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await start(hass, home, freezer, insights=None)

    with pytest.raises(ServiceValidationError) as refused:
        await month(hass)

    assert refused.value.translation_key == "month_off"


async def test_one_month_is_answered_at_a_time_and_only_eight_wait(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
) -> None:
    store(hass_storage, book(date(2027, 2, 1), date(2027, 3, 9)))
    await start(hass, home, freezer)
    real = services.answer
    release = threading.Event()
    running: list[None] = []
    together: list[int] = []

    def slow(*args: Any, **kwargs: Any) -> Any:
        running.append(None)
        together.append(len(running))
        release.wait(5)
        running.pop()
        return real(*args, **kwargs)

    with patch.object(services, "answer", slow):
        asked = [hass.async_create_task(month(hass)) for _ in range(10)]
        refused, _ = await asyncio.wait(asked, return_when=asyncio.FIRST_COMPLETED)
        release.set()
        outcomes = await asyncio.gather(*asked, return_exceptions=True)

    errors = [item for item in outcomes if isinstance(item, BaseException)]
    assert [getattr(item, "translation_key", item) for item in errors] == ["month_busy"]
    assert len(refused) == 1  # at once, not after the one in front
    assert together == [1] * 9
    assert (await month(hass))["month"] == "2027-03"  # nothing stays counted


async def test_the_heating_goes_on_while_a_month_is_worked_out(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Worked out on the event loop, the calculation would hold the command below until its wait
    ran out, and it would not have been released."""
    store(hass_storage, book(date(2027, 2, 1), date(2027, 3, 9)))
    await start(hass, home, freezer)
    thermostat = home.hass.data["entity_components"]["climate"].get_entity(TRV)
    real = services.answer
    entered, release = threading.Event(), threading.Event()
    released: list[bool] = []

    def slow(*args: Any, **kwargs: Any) -> Any:
        entered.set()
        released.append(release.wait(5))
        return real(*args, **kwargs)

    with patch.object(services, "answer", slow):
        asked = hass.async_create_task(month(hass))
        assert await hass.async_add_executor_job(entered.wait, 5)
        before = len(thermostat.commands)
        await hass.services.async_call(
            DOMAIN, "boost", {"entity_id": "climate.cave_living_room"}, blocking=True
        )
        for _ in range(100):
            if len(thermostat.commands) > before:
                break
            freezer.tick(timedelta(seconds=1))
            async_fire_time_changed(hass)
            await hass.async_add_executor_job(time.sleep, 0.01)  # the loop's clock stands
        sent = thermostat.commands[before:]
        release.set()
        await asked

    assert [name for name, _data in sent] == ["set_temperature"]
    assert released == [True]


async def test_a_call_that_is_given_up_while_it_waits_gives_its_place_back() -> None:
    turns = services.Turns()
    await turns.__aenter__()  # one is answered
    waiting = [asyncio.create_task(turns.__aenter__()) for _ in range(services.MONTH_WAITING)]
    await asyncio.sleep(0)
    waiting[0].cancel()
    await asyncio.sleep(0)

    late = asyncio.create_task(turns.__aenter__())
    await asyncio.sleep(0)

    assert not late.done()  # it waits, and is not refused
    for task in (*waiting[1:], late):
        task.cancel()
    await asyncio.gather(*waiting, late, return_exceptions=True)
