"""A day in an invented home, through the recorder's listener and a real database (work package
78, ``synthetic_day.py``).

The limits are the work package's: at most 80,000 rows a day, and a compressed database that
grows by at most 6 MB from one day to the next, of which at most 1.8 MB stay after the numbers
are thinned. The database is measured once, with today's settings read from configuration.yaml;
that each of V1 and V3 is needed for the limit is counted in rows.
"""

import gzip
import logging
import sqlite3
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components import recorder
from homeassistant.components.recorder import Recorder
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant.components.recorder.common import (
    async_wait_recording_done,
    do_adhoc_statistics,
)

from tests.packages.helpers import START
from tests.packages.history import load_history, night, recorded, recorder_section, rows
from tests.packages.synthetic_day import DAY, Change, day
from tests.packages.test_history import BEFORE
from tests.packages.test_recorder import Bus

ROWS = 80_000
GROWTH = 6_000_000
KEPT_GROWTH = 1_800_000


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(clock: FrozenDateTimeFactory, no_logged_errors: None) -> None:
    """In place of the one of conftest.py, which would set Home Assistant up before the
    recorder."""


@pytest.fixture(autouse=True)
def quiet_logs(caplog: pytest.LogCaptureFixture) -> None:
    """pytest_homeassistant logs every SQL statement at INFO, and pytest keeps each record: the
    day then takes about twice as long."""
    for name in ("sqlalchemy.engine", "homeassistant"):
        caplog.set_level(logging.WARNING, logger=name)


@pytest.fixture
def recorder_config() -> dict[str, Any]:
    return recorder_section()


def without(group: str) -> dict[str, Any]:
    """configuration.yaml's section without one group of what V3 leaves out."""
    section = recorder_section()
    exclude = section["exclude"]
    if group == "device_tracker":
        exclude["domains"] = []
    else:
        names = {
            "radio": ("signal", "rssi", "linkquality"),
            "throughput": ("throughput", "durchsatz"),
        }[group]
        exclude["entity_globs"] = [
            glob for glob in exclude["entity_globs"] if not any(name in glob for name in names)
        ]
    return section


def set_states(hass: HomeAssistant, changes: list[Change], start: float) -> None:
    for change in changes:
        info = None if change.unrecorded is None else {"unrecorded_attributes": change.unrecorded}
        hass.states.async_set_internal(
            change.entity_id,
            change.state,
            change.attributes,
            False,
            None,
            info,
            start + change.at,
        )


async def test_the_day_is_within_the_rows_and_breaks_them_without_each_rule(
    hass: HomeAssistant,
) -> None:
    held = {
        "as configured": Bus(hass, keep=False),
        "with the trackers": Bus(hass, without("device_tracker"), keep=False),
        "with the radio quality": Bus(hass, without("radio"), keep=False),
        "with the throughput": Bus(hass, without("throughput"), keep=False),
    }
    set_states(hass, day(), START.timestamp())
    counts = {name: bus.count for name, bus in held.items()}

    print(f"rows {counts}")  # noqa: T201
    assert counts.pop("as configured") <= ROWS
    assert all(count > ROWS for count in counts.values()), counts


async def test_the_rows_without_the_writing_rule_are_beyond_the_limit(
    hass: HomeAssistant,
) -> None:
    """Without V1 alone, and with today's settings: neither V1 nor V3."""
    unheld = {
        "without V1": Bus(hass, keep=False),
        "today's settings": Bus(hass, BEFORE, keep=False),
    }

    set_states(hass, day(held=False), START.timestamp())
    counts = {name: bus.count for name, bus in unheld.items()}

    print(f"rows {counts}")  # noqa: T201
    assert all(count > ROWS for count in counts.values()), counts


async def size(hass: HomeAssistant, folder: Path) -> int:
    """The bytes of a compact copy of the database, compressed as the backup does it."""
    await recorded(hass)
    source = recorder.get_instance(hass).db_url.removeprefix("sqlite:///")

    def measure() -> int:
        copy = folder / "copy.db"
        copy.unlink(missing_ok=True)
        with sqlite3.connect(source) as connection:
            connection.execute("VACUUM INTO ?", (str(copy),))
        connection.close()
        return len(gzip.compress(copy.read_bytes(), 9))

    return await hass.async_add_executor_job(measure)


async def record(hass: HomeAssistant, age: int, seed: int) -> None:
    """The day ``age`` days before START, with its five-minute statistics."""
    start = (START - timedelta(days=age)).replace(hour=0, minute=0, second=0)
    changes = day(seed=seed)
    for first in range(0, len(changes), 10_000):
        set_states(hass, changes[first : first + 10_000], start.timestamp())
        await async_wait_recording_done(hass)
    for seconds in range(0, DAY, 300):
        do_adhoc_statistics(hass, start=start + timedelta(seconds=seconds))
    await async_wait_recording_done(hass)


async def numbers(hass: HomeAssistant) -> int:
    """The rows of the sensors that have a state class."""
    measured = {
        state.entity_id
        for state in hass.states.async_all("sensor")
        if "state_class" in state.attributes
    }
    return sum(entity_id in measured for entity_id, _, _ in await rows(hass))


@pytest.mark.parametrize("persistent_database", [True])
async def test_a_day_adds_little_to_the_compressed_database_and_less_stays(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    tmp_path: Path,
) -> None:
    """One day that has been thinned, the next day on top of it, and that thinned as well."""
    assert await async_setup_component(hass, "sensor", {})
    await load_history(hass)
    await record(hass, 41, seed=78)
    await night(hass, freezer)
    one = await size(hass, tmp_path)

    await record(hass, 40, seed=178)
    two = await size(hass, tmp_path)
    full = await numbers(hass)
    await night(hass, freezer)
    thinned = await size(hass, tmp_path)
    assert full > 40_000, "the second day's numbers were there"
    assert await numbers(hass) == 0, "and the thinning is complete"

    print(f"one thinned day {one}, with the next {two}, that thinned too {thinned}")  # noqa: T201
    assert two - one <= GROWTH
    assert 0 < thinned - one <= KEPT_GROWTH
