"""The list of runs (rule Y6 of work package 84, concept section 17.3): the lines themselves, and
cave_laundry recording every run that ended once. All names and figures are invented."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from custom_components.cave_laundry.const import DOMAIN, RUNS_KEY, STORAGE_KEY
from custom_components.cave_laundry.runs import Run, Runs
from tests.cave_laundry import test_integration
from tests.cave_laundry.test_integration import ENERGY, SENSOR, SWITCH, Home

home = test_integration.home  # the fixture of the laundry's Home Assistant tests


def test_a_run_is_a_line_and_is_recorded_once() -> None:
    runs = Runs("2026-03-02")
    run = Run("washer", 1_772_442_000, 102, 0.9, 0.29)
    assert runs.add(run)
    assert not runs.add(Run("washer", 1_772_442_000, 99, None, None)), "the same run"
    assert runs.add(Run("dryer", 1_772_442_000, 50, None, None))
    assert runs.lines == [
        "washer,1772442000,102,0.900,0.29",
        "dryer,1772442000,50,,",
    ]
    assert runs.runs()[1] == Run("dryer", 1_772_442_000, 50, None, None), "missing, not zero"
    again = Runs(Runs.read_since(runs.to_dict()))
    for line in runs.to_dict()["runs"]:  # type: ignore[attr-defined]
        again.keep(line)
    assert not again.add(run)


@pytest.mark.parametrize(
    "line", [None, "washer,1,2,3", ",1,2,,", "washer,x,2,,", "washer,1,-2,,", "washer,1,2,nan,"]
)
def test_a_line_that_cannot_be_read_is_refused(line: object) -> None:
    with pytest.raises(ValueError, match=r"."):
        Run.read(line)


# --- in Home Assistant ------------------------------------------------------------------------


def lines(hass_storage: dict[str, Any]) -> list[Run]:
    return [Run.read(line) for line in hass_storage[RUNS_KEY]["data"]["runs"]]


async def restart(hass: HomeAssistant, home: Home) -> None:
    entry = home.entry()
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_a_run_that_ended_is_recorded_once_also_across_restarts(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any]
) -> None:
    await home.start()
    assert hass_storage[RUNS_KEY]["data"] == {"since": "2026-03-02", "runs": []}
    await home.run_to_done()
    (run,) = lines(hass_storage)
    assert (run.machine, run.minutes, run.kwh, run.euros) == ("washing_machine", 31, 0.9, None)
    assert run.finished == int(dt_util.utcnow().timestamp()) - 10 * 60
    await restart(hass, home)
    await restart(hass, home)
    assert lines(hass_storage) == [run]


async def test_a_run_whose_moments_were_ahead_of_the_clock_is_not_listed_twice(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any]
) -> None:
    ahead = dt_util.parse_datetime("2026-03-09 09:00:00+00:00")
    assert ahead is not None
    moment = ahead.timestamp()
    machine = {
        "phase": "done",
        "started": moment - 3600,
        "finished": moment,
        "ended": moment,
        "energy": 0.9,
    }
    line = f"washing_machine,{int(moment)},60,0.900,"
    for key, data in (
        (STORAGE_KEY, {"machines": {"washing_machine": machine}}),
        (RUNS_KEY, {"since": "2026-03-01", "runs": [line]}),
    ):
        hass_storage[key] = {"version": 1, "minor_version": 1, "key": key, "data": data}
    await home.start()  # a week before those moments
    assert hass_storage[RUNS_KEY]["data"]["runs"] == [line]


async def test_a_list_whose_runs_cannot_be_read_begins_today(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any]
) -> None:
    data = {"since": "2026-01-01", "runs": "garbled"}
    hass_storage[RUNS_KEY] = {"version": 1, "minor_version": 1, "key": RUNS_KEY, "data": data}
    await home.start()
    await home.run_to_done()
    assert hass_storage[RUNS_KEY]["data"]["since"] == "2026-03-02"


async def test_a_run_shorter_than_min_run_is_none(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any]
) -> None:
    await home.start()
    await home.power(200.0, then=5 * 60)
    await home.power(0.5, then=11 * 60)
    assert home.state(SENSOR) == "idle"
    assert lines(hass_storage) == []


async def test_a_stopped_run_is_recorded_with_an_energy_not_known_left_out(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any]
) -> None:
    await home.start()
    await home.power(200.0, then=60)
    await home.tick(20 * 60)
    hass.states.async_set(ENERGY, "0.0", {"unit_of_measurement": "kWh"})  # the counter reset
    hass.states.async_set(SWITCH, "off")
    await home.power(0.5, then=10 * 60)
    assert home.state(SENSOR) == "stopped"
    (run,) = lines(hass_storage)
    assert (run.kwh, run.euros) == (None, None)


async def test_a_run_over_midnight_belongs_to_the_day_it_finished(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any]
) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    await home.start()
    await home.tick(13.5 * 3600)  # 23:30 local
    await home.power(200.0, then=60)
    await home.tick(40 * 60)
    await home.power(0.5, then=10 * 60)
    (run,) = lines(hass_storage)
    finished = dt_util.as_local(dt_util.utc_from_timestamp(run.finished))
    assert finished.date().isoformat() == "2026-03-03"
    assert run.minutes == 41


async def test_a_stop_between_a_runs_end_and_its_write_neither_loses_nor_doubles_it(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any]
) -> None:
    await home.start()
    await home.run_to_done()
    (run,) = lines(hass_storage)
    # What a stop in between leaves: the machine's state written, the list not yet.
    lost = json.loads(json.dumps(hass_storage[RUNS_KEY]))
    lost["data"]["runs"] = []
    assert await hass.config_entries.async_unload(home.entry().entry_id)
    hass_storage[RUNS_KEY] = lost
    assert hass_storage[STORAGE_KEY]["data"]["machines"]["washing_machine"]["finished"]
    home.freezer.tick(timedelta(hours=1))
    assert await hass.config_entries.async_setup(home.entry().entry_id)
    await hass.async_block_till_done()
    assert lines(hass_storage) == [run]
    await restart(hass, home)
    assert lines(hass_storage) == [run]


async def test_the_machines_state_is_written_before_the_run(
    hass: HomeAssistant, home: Home, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stop between the two writes then leaves the state from which the run is added."""
    await home.start()
    runtime = home.entry().runtime_data
    order: list[str] = []
    for name, store in (("state", runtime._store), ("runs", runtime._runs_store)):

        async def save(data: Any, name: str = name) -> None:
            order.append(name)

        monkeypatch.setattr(store, "async_save", save)
    await home.run_to_done()
    assert order[-2:] == ["state", "runs"]


@pytest.mark.parametrize(
    ("data", "kept"),
    [
        (["nonsense"], 0),
        ({"since": "2026-01-01", "runs": ["washing_machine,100,20,,", "garbled"]}, 1),
    ],
    ids=["the whole list", "one run"],
)
async def test_an_unreadable_list_is_set_aside_and_reported_and_the_laundry_goes_on(
    hass: HomeAssistant,
    home: Home,
    hass_storage: dict[str, Any],
    data: Any,
    kept: int,
) -> None:
    hass_storage[RUNS_KEY] = {"version": 1, "minor_version": 1, "key": RUNS_KEY, "data": data}
    await home.start()
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "stored_state_unreadable")
    assert issue is not None
    assert RUNS_KEY in str(issue.translation_placeholders)
    await home.run_to_done()
    assert home.state(SENSOR) == "done"
    assert len(lines(hass_storage)) == kept + 1
