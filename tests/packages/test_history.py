"""packages/cave_history.yaml against a real recorder (work package 78, V5 and V6).

Numbers are kept for 30 days, everything else for 90, and the rows of what configuration.yaml no
longer records go at once; the hourly statistics are never touched. A database of the release
before is opened as it is.
"""

from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components import recorder
from homeassistant.components.recorder import Recorder
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_test_home_assistant
from pytest_homeassistant.components.recorder.common import (
    async_wait_purge_done,
    async_wait_recording_done,
)
from pytest_homeassistant.typing import RecorderInstanceContextManager

from tests.packages.helpers import START
from tests.packages.history import (
    hourly,
    import_hourly,
    load_history,
    night,
    put,
    recorder_section,
    rows,
)

DAY = timedelta(days=1)
# The recorder's section of the release before this package existed.
BEFORE = {
    "purge_keep_days": 90,
    "commit_interval": 30,
    "exclude": {
        "entity_globs": ["sensor.*_last_seen"],
        "entities": ["automation.cave_notify_about_what_needs_attention"],
        "event_types": ["cave_attention_check"],
    },
}
MEASUREMENT = {"state_class": "measurement", "unit_of_measurement": "°C"}
# The measured numbers: thinned after 30 days.
NUMBERS = {
    "sensor.wohnzimmer_temperature": MEASUREMENT,
    "sensor.cave_living_room_temperature": MEASUREMENT,
    "sensor.cave_living_room_heat_call_time": {"state_class": "total"},
    "sensor.washer_energy": {"state_class": "total_increasing"},
    "sensor.cave_living_room_mould_risk": {"device_class": "enum"},
}
# Everything else: kept for 90.
REST = (
    "sensor.cave_living_room_reason",
    "binary_sensor.wohnzimmer_fenster",
    "climate.cave_living_room",
    "select.cave_home_mode",
    "light.wohnzimmer_lamp",
    "person.max",
)
# The first 04:05 is 0.7 days after START, so 31 days are over 30 then and 27 stay under it for
# the next night too; 89 days are under 90.
AGES = (100, 89, 60, 31, 27, 1)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(clock: FrozenDateTimeFactory, no_logged_errors: None) -> None:
    """In place of the one of conftest.py, which would set Home Assistant up before the
    recorder; nothing here needs an integration of this repository."""


@pytest.fixture
def recorder_config() -> dict[str, Any]:
    return recorder_section()


def ages(found: Sequence[tuple[str, str | None, float]], entity_id: str) -> list[int]:
    """The ages in days of an entity's rows."""
    now = START.timestamp()
    return sorted(round((now - at) / 86400) for name, _, at in found if name == entity_id)


async def test_numbers_are_kept_30_days_and_the_rest_90(
    recorder_mock: Recorder, hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    for age in reversed(AGES):
        for entity_id, attributes in NUMBERS.items():
            put(hass, entity_id, str(age), START - age * DAY, attributes)
        for entity_id in REST:
            put(hass, entity_id, f"state {age}", START - age * DAY)
    old_hours = [(START - age * DAY).replace(minute=0, second=0) for age in AGES]
    await import_hourly(hass, "sensor.wohnzimmer_temperature", old_hours, "°C")
    statistics = await hourly(hass)
    assert len(statistics) == len(AGES)
    await load_history(hass)

    await night(hass, freezer)
    # Home Assistant's own purge, which follows at 04:12.
    await hass.services.async_call("recorder", "purge", {}, blocking=True)
    await async_wait_purge_done(hass)
    found = await rows(hass)

    for entity_id in NUMBERS:
        assert ages(found, entity_id) == [1, 27], entity_id
    for entity_id in REST:
        assert ages(found, entity_id) == [1, 27, 31, 60, 89], entity_id
    assert await hourly(hass) == statistics

    # A thermometer bought since, with rows older than 30 days, is thinned the next night.
    for age in (40, 2):
        put(hass, "sensor.new_temperature", str(age), START - age * DAY, MEASUREMENT)
    await async_wait_recording_done(hass)
    await night(hass, freezer)
    again = await rows(hass)
    assert ages(again, "sensor.new_temperature") == [2]
    others = [row for row in again if row[0] != "sensor.new_temperature"]
    assert without_itself(others) == without_itself(found)


def without_itself(found: list[tuple[str, str | None, float]]) -> list[Any]:
    """The rows but those of the automation that thins, which each of its runs adds to."""
    return [row for row in found if not row[0].startswith("automation.")]


async def test_a_second_run_changes_nothing(
    recorder_mock: Recorder, hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    for age in (60, 27):
        put(hass, "sensor.wohnzimmer_temperature", str(age), START - age * DAY, MEASUREMENT)
        put(hass, "climate.cave_living_room", f"state {age}", START - age * DAY)
    await load_history(hass)

    await night(hass, freezer)
    first = await rows(hass)
    await night(hass, freezer)

    assert without_itself(await rows(hass)) == without_itself(first)
    assert ages(first, "sensor.wohnzimmer_temperature") == [27]


async def test_a_home_without_any_sensor_has_nothing_refused(
    recorder_mock: Recorder, hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """No sensor with a state class: the call still names something (``no_logged_errors``)."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    await load_history(hass)

    await night(hass, freezer)


EXCLUDED = ("device_tracker.phone", "sensor.thermometer_signal_strength")


@pytest.mark.parametrize("persistent_database", [True])
async def test_a_database_of_the_release_before(
    async_test_recorder: RecorderInstanceContextManager,
    freezer: FrozenDateTimeFactory,
    tmp_path: Path,
) -> None:
    """Opened unchanged; the first night removes the rows of what is no longer recorded and keeps
    their hourly statistics; the release before opens the database after it."""
    old_hour = (START - 40 * DAY).replace(minute=0, second=0)

    async with (
        async_test_home_assistant(config_dir=str(tmp_path)) as hass,
        async_test_recorder(hass, BEFORE),
    ):
        for age in (40, 1):
            for entity_id in (*EXCLUDED, "sensor.wohnzimmer_temperature"):
                put(hass, entity_id, str(age), START - age * DAY, MEASUREMENT)
            put(hass, "climate.cave_living_room", f"state {age}", START - age * DAY)
        for entity_id in ("sensor.thermometer_signal_strength", "sensor.wohnzimmer_temperature"):
            await import_hourly(hass, entity_id, [old_hour], "°C")
        before = await rows(hass)
        statistics = await hourly(hass)
        schema = recorder.get_instance(hass).schema_version
        await hass.async_stop(force=True)
    assert len(before) == 8
    assert len(statistics) == 2

    freezer.move_to(START)
    async with (
        async_test_home_assistant(config_dir=str(tmp_path)) as hass,
        async_test_recorder(hass, recorder_section()),
    ):
        await hass.config.async_set_time_zone("Europe/Berlin")
        assert recorder.get_instance(hass).schema_version == schema
        assert await rows(hass) == before, "opening it changes nothing"
        for entity_id in (*EXCLUDED, "sensor.wohnzimmer_temperature"):
            put(hass, entity_id, "now", dt_util.utcnow(), MEASUREMENT)
        await load_history(hass)
        await night(hass, freezer)
        after = await rows(hass)
        assert await hourly(hass) == statistics
        await hass.async_stop(force=True)
    for entity_id in EXCLUDED:
        assert ages(after, entity_id) == [], entity_id
    assert ages(after, "sensor.wohnzimmer_temperature") == [0, 1]
    assert ages(after, "climate.cave_living_room") == [1, 40]

    freezer.move_to(START + 2 * DAY)
    async with (
        async_test_home_assistant(config_dir=str(tmp_path)) as hass,
        async_test_recorder(hass, BEFORE),
    ):
        assert await rows(hass) == after
        put(hass, "device_tracker.phone", "home", dt_util.utcnow())
        assert len(await rows(hass)) == len(after) + 1
        await hass.async_stop(force=True)
