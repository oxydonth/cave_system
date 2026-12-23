"""What the tests of packages/cave_history.yaml share: the recorder as configuration.yaml sets it
up, loading the package, writing states at moments of the past and reading what the database
holds."""

from collections.abc import Iterable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components import recorder
from homeassistant.components.recorder.db_schema import States, StatesMeta, StatisticsMeta
from homeassistant.components.recorder.db_schema import Statistics as Hourly
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.components.recorder.util import session_scope
from homeassistant.config import merge_packages_config
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import load_yaml_dict
from pytest_homeassistant.common import async_fire_time_changed
from pytest_homeassistant.components.recorder.common import (
    async_wait_purge_done,
    async_wait_recording_done,
)

ROOT = Path(__file__).resolve().parents[2]
CONFIGURATION = ROOT / "homeassistant" / "configuration.yaml"
PACKAGE = ROOT / "homeassistant" / "packages" / "cave_history.yaml"
AUTOMATION = "automation.cave_thin_the_history"


def recorder_section() -> dict[str, Any]:
    """The ``recorder`` section of configuration.yaml."""

    class Loader(yaml.SafeLoader):
        """Home Assistant's ``!include`` tags are read as nothing: only ``recorder`` matters."""

    Loader.add_multi_constructor("!", lambda _loader, _suffix, _node: None)
    configuration = yaml.load(CONFIGURATION.read_text(encoding="utf-8"), Loader=Loader)  # noqa: S506
    section: dict[str, Any] = configuration["recorder"]
    return section


async def load_history(hass: HomeAssistant) -> None:
    """Set up the package's automation."""

    def fail(*args: Any) -> None:
        raise AssertionError(f"package error: {args}")

    package = load_yaml_dict(str(PACKAGE))
    config = await merge_packages_config(hass, {}, {"cave_history": package}, fail)
    assert await async_setup_component(hass, "automation", config)
    await hass.async_block_till_done()
    assert hass.states.get(AUTOMATION) is not None


def put(
    hass: HomeAssistant,
    entity_id: str,
    state: str,
    when: datetime,
    attributes: dict[str, Any] | None = None,
) -> None:
    """A state as of ``when``, as the recorder sees it."""
    hass.states.async_set_internal(
        entity_id, state, attributes, False, None, None, when.timestamp()
    )


async def night(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """The next 04:05 comes, and the recorder finishes what that set off."""
    now = dt_util.now()
    at = now.replace(hour=4, minute=5, second=0, microsecond=0)
    if at <= now:
        at += timedelta(days=1)
    freezer.move_to(at)
    async_fire_time_changed(hass, at)
    await hass.async_block_till_done()
    # purge_entities deletes in batches and queues itself again until it is done: wait for far
    # more of them than any test here needs.
    await async_wait_purge_done(hass, max_number=60)


async def recorded(hass: HomeAssistant) -> None:
    """Everything set so far is committed. Twice: the first wait lets the recorder's thread take
    the events, and only then is there something a commit is asked for."""
    await async_wait_recording_done(hass)
    await async_wait_recording_done(hass)


async def rows(hass: HomeAssistant) -> list[tuple[str, str | None, float]]:
    """Every state row: entity, state, when."""

    def read() -> list[tuple[str, str | None, float]]:
        with session_scope(hass=hass, read_only=True) as session:
            return [
                (entity_id, state, at)
                for entity_id, state, at in session.query(
                    StatesMeta.entity_id, States.state, States.last_updated_ts
                ).join(States, States.metadata_id == StatesMeta.metadata_id)
            ]

    await recorded(hass)
    return sorted(await recorder.get_instance(hass).async_add_executor_job(read), key=repr)


async def hourly(hass: HomeAssistant) -> list[tuple[str, float, float | None]]:
    """Every hourly statistic: id, start, mean."""

    def read() -> list[tuple[str, float, float | None]]:
        with session_scope(hass=hass, read_only=True) as session:
            return [
                (statistic_id, start, mean)
                for statistic_id, start, mean in session.query(
                    StatisticsMeta.statistic_id, Hourly.start_ts, Hourly.mean
                ).join(Hourly, Hourly.metadata_id == StatisticsMeta.id)
            ]

    await recorded(hass)
    return sorted(await recorder.get_instance(hass).async_add_executor_job(read))


async def import_hourly(
    hass: HomeAssistant, entity_id: str, starts: Iterable[datetime], unit: str
) -> None:
    """Long-term statistics of a sensor, as the recorder compiled them long ago."""
    async_import_statistics(
        hass,
        {
            "mean_type": StatisticMeanType.ARITHMETIC,
            "has_sum": False,
            "name": None,
            "source": "recorder",
            "statistic_id": entity_id,
            "unit_class": None,
            "unit_of_measurement": unit,
        },
        [{"start": start, "mean": 20.0, "min": 19.0, "max": 21.0} for start in starts],
    )
    await async_wait_recording_done(hass)
