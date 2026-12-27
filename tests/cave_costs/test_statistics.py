"""The readings as long-term statistics per allocator, rebuilt from the storage (rule K10)."""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Iterator
from datetime import datetime
from typing import Any
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.recorder import Recorder, get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant
from pytest_homeassistant.components.recorder.common import async_wait_recording_done

from custom_components.cave_costs.const import DOMAIN
from tests.cave_costs.rig import call, start_costs
from tests.cave_costs.synthetic import at, config_data

LIVING = "cave_costs:living_window_units"
STATISTICS = "homeassistant.components.recorder.statistics"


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


class HeldCheck:
    """The start-up check of the statistics, held in its first look-up of a radiator's last
    statistics until ``release``; every look-up is counted. The look-ups run in the recorder's
    executor, so the events are threads' events."""

    def __init__(self) -> None:
        self.looked_up: list[str] = []
        self.entered = threading.Event()
        self.released = threading.Event()

    def get_last_statistics(
        self, _hass: HomeAssistant, _number: int, identifier: str, *_args: Any
    ) -> dict[str, list[dict[str, float]]]:
        self.looked_up.append(identifier)
        if len(self.looked_up) == 1:
            self.entered.set()
            self.released.wait(10)
        return {identifier: [{"sum": 0.0}]}  # found: nothing is written

    def release(self) -> None:
        self.released.set()

    async def wait_entered(self, hass: HomeAssistant) -> None:
        assert await hass.async_add_executor_job(self.entered.wait, 10)


@pytest.fixture
def held() -> Iterator[HeldCheck]:
    """The check held; released at the latest when the test ends, so no thread waits on."""
    check = HeldCheck()
    with patch(f"{STATISTICS}.get_last_statistics", check.get_last_statistics):
        yield check
    check.release()


def problems(caplog: pytest.LogCaptureFixture) -> list[str]:
    """Every warning and error logged, but the loader's about the custom integrations."""
    return [
        r.getMessage()
        for r in caplog.records
        if r.levelno >= logging.WARNING and r.name != "homeassistant.loader"
    ]


async def test_the_recorder_stopping_during_the_start_up_check_ends_it_quietly(
    hass: HomeAssistant, held: HeldCheck, caplog: pytest.LogCaptureFixture
) -> None:
    """Issue #142: the recorder stops (as at a test's end) while the start-up check of the
    statistics waits for its first look-up. The check ends without an error and asks the stopped
    recorder for nothing more."""
    await start_costs(hass, config_data())
    await held.wait_entered(hass)
    [task] = [t for t in asyncio.all_tasks() if t.get_name() == f"{DOMAIN} start"]
    instance = get_instance(hass)
    executor = instance._db_executor  # the recorder's own executor
    assert executor is not None
    shutdown = executor.shutdown

    def shut_then_release(*args: Any, **kwargs: Any) -> None:
        shutdown(*args, **kwargs)
        held.release()  # the look-up returns once the executor takes no more jobs

    with patch.object(executor, "shutdown", shut_then_release):
        # How the recorder's test fixture stops it, before Home Assistant stops.
        await instance._async_shutdown(None)
    done, _ = await asyncio.wait([task], timeout=10)
    assert done == {task}
    assert not task.cancelled()
    assert task.exception() is None
    assert held.looked_up == [LIVING]
    assert problems(caplog) == []


async def test_unloading_cancels_the_start_up_work_begun_at_home_assistants_start(
    hass: HomeAssistant, held: HeldCheck, caplog: pytest.LogCaptureFixture
) -> None:
    """Set up before Home Assistant has started, the start-up work begins with its start; an
    unload while it waits for its first look-up cancels it: it looks nothing more up, and the
    unload logs nothing."""
    hass.set_state(CoreState.starting)
    await start_costs(hass, config_data())
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await held.wait_entered(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    held.release()
    await hass.async_block_till_done(wait_background_tasks=True)
    await async_wait_recording_done(hass)
    assert held.looked_up == [LIVING]
    assert problems(caplog) == []


async def test_costs_unloaded_before_home_assistant_has_started_do_not_start_with_it(
    hass: HomeAssistant, held: HeldCheck, caplog: pytest.LogCaptureFixture
) -> None:
    hass.set_state(CoreState.starting)
    await start_costs(hass, config_data())
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert held.looked_up == []
    assert problems(caplog) == []


async def test_the_event_alone_starts_no_start_up_work(
    hass: HomeAssistant, held: HeldCheck
) -> None:
    """The core's state says whether Home Assistant has started; the work begins once it has."""
    hass.set_state(CoreState.starting)
    await start_costs(hass, config_data())
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert held.looked_up == []
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await held.wait_entered(hass)
    held.release()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert LIVING in held.looked_up


async def test_a_runtime_error_while_nothing_stops_ends_the_start_up_work_with_it(
    hass: HomeAssistant,
) -> None:
    """Only a stop makes the start-up work swallow a ``RuntimeError`` (issue #142): while Home
    Assistant and its recorder run, the error ends the start-up task, which raises it. The
    look-up fails only once the test holds the task."""
    looked_up: list[str] = []
    entered = threading.Event()
    released = threading.Event()

    def failing(_hass: HomeAssistant, _number: int, identifier: str, *_args: Any) -> None:
        looked_up.append(identifier)
        entered.set()
        released.wait(10)
        raise RuntimeError("the look-up failed")

    with patch(f"{STATISTICS}.get_last_statistics", failing):
        try:
            await start_costs(hass, config_data())
            assert await hass.async_add_executor_job(entered.wait, 10)
            [task] = [t for t in asyncio.all_tasks() if t.get_name() == f"{DOMAIN} start"]
        finally:
            released.set()  # no thread waits on, whatever failed
        done, _ = await asyncio.wait([task], timeout=10)
    assert done == {task}
    assert not task.cancelled()
    error = task.exception()
    assert isinstance(error, RuntimeError)
    assert str(error) == "the look-up failed"
    assert looked_up == [LIVING]
