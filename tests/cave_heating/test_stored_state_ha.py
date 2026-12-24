"""Stored state the code cannot read, and the controller's shared paths (issue #166, the
architecture review's findings F3.1 and F5.2; concept section 11, "Stored state the code cannot
read").

A part of the state file that cannot be read is logged, reported once by the repair notice
``stored_state_unreadable`` and replaced by its first-start value; the rest of the file is kept and
the heating starts. While it runs, a feature whose next moment or part of the state file fails
leaves the timer armed and the other parts written.
"""

from __future__ import annotations

import logging
import os
import re
from datetime import timedelta
from pathlib import Path
from typing import Any, Final

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant.typing import ClientSessionGenerator

from custom_components.cave_heating import runtime
from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from custom_components.cave_heating.correction import Correction
from custom_components.cave_heating.holiday import Holiday
from custom_components.cave_heating.insights import Insights
from custom_components.cave_heating.logic import PresenceReadings
from custom_components.cave_heating.mould import MouldGuard
from custom_components.cave_heating.preheat import Preheat
from custom_components.cave_heating.summer import DayMeans, SummerMode
from custom_components.cave_heating.window_reminder import WindowReminder
from tests.cave_heating.fakes import FakeHome, config, room
from tests.refusals import refused
from tests.stored_copies import copies, copies_written, storage, store_file, without_copies

ISSUE: Final = "stored_state_unreadable"
LIVING: Final = "climate.living_trv"
BED: Final = "climate.bed_trv"
YEAR_1: Final = "0001-01-01T00:00:00+00:00"
COMPONENTS: Final = Path(__file__).resolve().parents[2] / "custom_components"


def every_feature() -> dict[str, Any]:
    """Two rooms and every feature that keeps a part of the state file."""
    living = room(
        "living_room",
        LIVING,
        temperature_sensor="sensor.living_temperature",
        humidity_sensor="sensor.living_humidity",
        sensor_correction=True,
        windows=["binary_sensor.living_window"],
        schedule="schedule.living",
    )
    return config(
        living,
        room("bedroom", BED),
        timing={"debounce": 0},
        outdoor_temperature="sensor.outdoor",
        insights={},
        preheat={},
        window_reminder={},
        holiday={},
        mould={},
    )


def state_file(version: int = 1, **parts: Any) -> dict[str, Any]:
    """A state file: the home away, the rooms' temperatures set in the UI, and ``parts``."""
    data = {
        "home": {"mode": "away", "presence": {}},
        "rooms": {
            "living_room": {"mode": "heat", "comfort_temperature": 22.5, "eco_temperature": 18.0},
            "bedroom": {"mode": "heat", "comfort_temperature": 23.0, "eco_temperature": 17.0},
        },
        **parts,
    }
    return {"version": version, "minor_version": 1, "key": STORAGE_KEY, "data": data}


async def thermostats(home: FakeHome) -> None:
    await home.thermostat(LIVING, target=21.0)
    await home.thermostat(BED, target=21.0)


def reported(hass: HomeAssistant) -> str | None:
    """The parts the repair notice names, or ``None`` without the notice."""
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE)
    if issue is None or not issue.active:
        return None
    return without_copies((issue.translation_placeholders or {})["parts"])


def named_copy(hass: HomeAssistant) -> str:
    """The one copy the repair notice names."""
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE)
    assert issue is not None
    names = re.findall(r", kept as ([^)\s]+)\)", (issue.translation_placeholders or {})["parts"])
    assert len(set(names)) == 1, names
    return str(names[0])


def comfort(home: FakeHome, room_id: str) -> float:
    return float(home.state(f"number.cave_{room_id}_comfort_temperature").state)


@pytest.mark.parametrize(
    ("stored", "part"),
    [
        (state_file(version=2), "cave_heating.state (UnsupportedStorageVersionError)"),
        (
            state_file(
                insights={"day_start": YEAR_1, "at": YEAR_1, "summarised": None, "tracks": {}}
            ),
            "cave_heating.state: the insights (OverflowError)",
        ),
    ],
    ids=["a state file of version 2", "a stored day of year 1"],
)
async def test_the_probes_state_files_start_the_heating_with_the_part_reported(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    hass_client: ClientSessionGenerator,
    caplog: pytest.LogCaptureFixture,
    stored: dict[str, Any],
    part: str,
) -> None:
    """The two cases of the review's appendix A ended the set-up with no room; now the entry
    loads with its rooms, only the part that cannot be read starts anew, and the file is kept
    beside it as it was, with its mode, named in the notice and the log."""
    await thermostats(home)
    original = store_file(hass.config.config_dir, hass_storage, stored, mode=0o640)
    entry = await home.start(every_feature())
    await copies_written(hass)
    assert entry.state is ConfigEntryState.LOADED
    assert home.state("climate.cave_living_room").state == "heat"
    assert home.state("climate.cave_bedroom").state == "heat"
    assert reported(hass) == f"- {part}"
    kept = copies(hass.config.config_dir, STORAGE_KEY)
    assert [path.name for path in kept] == [named_copy(hass)]
    assert kept[0].read_bytes() == original
    assert kept[0].stat().st_mode & 0o777 == 0o640
    assert f"as it was, as {kept[0].name}" in caplog.text
    name, kind = part.removesuffix(")").split(" (")
    assert home.runtime().diagnostics()["stored_state_unreadable"] == {
        name: f"{kind}, kept as {kept[0].name}"
    }
    if stored["version"] == 2:
        # The whole file is a first start: the home mode and the rooms' temperatures too.
        assert home.state("select.cave_home_mode").state == "auto"
        assert comfort(home, "bedroom") == 21.0
    else:
        # Only the insights start anew; the rest of the file is kept.
        assert home.state("select.cave_home_mode").state == "away"
        assert comfort(home, "bedroom") == 23.0
    # No refusal of the applied copy: the stack stays healthy (concept section 4.5).
    assert await refused(hass, hass_client, DOMAIN) == []


async def test_every_part_that_cannot_be_read_is_named_in_the_one_notice(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One notice per integration, naming each part once, in the order they were first read,
    also when a reload of the entry cannot read it again."""
    await thermostats(home)
    hass_storage[STORAGE_KEY] = state_file(
        insights={"day_start": YEAR_1, "at": YEAR_1, "summarised": None, "tracks": {}}
    )
    losses = f"{DOMAIN}.link_losses"
    hass_storage[losses] = {"version": 2, "minor_version": 1, "key": losses, "data": {}}
    entry = await home.start(every_feature())
    monkeypatch.setattr(Insights, "restore", raises)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert reported(hass) == (
        f"- {losses} (UnsupportedStorageVersionError)\n"
        "- cave_heating.state: the insights (OverflowError)"
    )


VERSION_2: Final = state_file(version=2)


async def test_the_copy_is_made_once_per_start_and_only_three_are_kept(
    hass: HomeAssistant, home: FakeHome, hass_storage: dict[str, Any]
) -> None:
    """Three copies from earlier starts: the oldest goes, the newest three stay; a reload of the
    entry that again cannot read the file makes no second copy."""
    await thermostats(home)
    original = store_file(hass.config.config_dir, hass_storage, VERSION_2)
    folder = Path(hass.config.config_dir, ".storage")
    older = [f"{STORAGE_KEY}.unreadable-2026010{day}T000000.000000Z" for day in (1, 2, 3)]
    for name in older:
        (folder / name).write_bytes(b"older")
    entry = await home.start(every_feature())
    kept = [path.name for path in copies(hass.config.config_dir, STORAGE_KEY)]
    assert kept == [*older[1:], named_copy(hass)]
    store_file(hass.config.config_dir, hass_storage, VERSION_2)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert [path.name for path in copies(hass.config.config_dir, STORAGE_KEY)] == kept
    assert (folder / kept[-1]).read_bytes() == original


async def test_a_part_is_copied_as_read_at_the_start_though_a_write_overtakes_it(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await thermostats(home)
    stored = state_file(insights={"tracks": {}})
    original = store_file(hass.config.config_dir, hass_storage, stored)
    path = Path(hass.config.config_dir, ".storage", STORAGE_KEY)

    def overtaken(*_args: Any) -> None:
        path.write_bytes(b"written meanwhile")
        raise RuntimeError("a part nothing foresaw")

    monkeypatch.setattr(Insights, "restore", overtaken)
    await home.start(every_feature())
    await copies_written(hass)
    assert reported(hass) == "- cave_heating.state: the insights (RuntimeError)"
    [kept] = copies(hass.config.config_dir, STORAGE_KEY)
    assert kept.read_bytes() == original


async def test_no_link_is_followed(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """A state file that is a link is not copied through it, and a copy's name that is taken by
    a link is not written through: the heating starts all the same."""
    await thermostats(home)
    hass_storage[STORAGE_KEY] = VERSION_2
    elsewhere = tmp_path_factory.mktemp("elsewhere") / "target"
    elsewhere.write_bytes(b"not ours")
    os.symlink(elsewhere, storage(hass.config.config_dir) / STORAGE_KEY)
    entry = await home.start(every_feature())
    assert entry.state is ConfigEntryState.LOADED
    assert copies(hass.config.config_dir, STORAGE_KEY) == []
    assert elsewhere.read_bytes() == b"not ours"
    # The notice names no copy that does not exist.
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE)
    assert issue is not None
    assert (issue.translation_placeholders or {})["parts"] == (
        f"- {STORAGE_KEY} (UnsupportedStorageVersionError, no copy kept (see the log))"
    )


async def test_a_copys_name_taken_by_a_link_is_not_written_through(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    tmp_path_factory: pytest.TempPathFactory,
    freezer: FrozenDateTimeFactory,
) -> None:
    await thermostats(home)
    store_file(hass.config.config_dir, hass_storage, VERSION_2)
    elsewhere = tmp_path_factory.mktemp("elsewhere") / "target"
    elsewhere.write_bytes(b"not ours")
    stamp = dt_util.utcnow().strftime("%Y%m%dT%H%M%S.%fZ")
    taken = storage(hass.config.config_dir) / f"{STORAGE_KEY}.unreadable-{stamp}"
    os.symlink(elsewhere, taken)
    entry = await home.start(every_feature())
    assert entry.state is ConfigEntryState.LOADED
    assert elsewhere.read_bytes() == b"not ours"
    assert taken.is_symlink()


def raises(*_args: Any, **_kwargs: Any) -> Any:
    raise RuntimeError("a part nothing foresaw")


FEATURES: Final[list[tuple[str, Any, str]]] = [
    ("the presence", PresenceReadings, "restore"),
    ("the summer mode", SummerMode, "restore"),
    ("the thermostats' ranges", runtime, "ranges_from_dict"),
    ("the outdoor day", DayMeans, "restore"),
    ("the insights", Insights, "restore"),
    ("the pre-heat", Preheat, "restore"),
    ("the window-open reminder", WindowReminder, "restore"),
    ("the holiday mode", Holiday, "restore"),
    ("the mould guard", MouldGuard, "restore"),
    ("room living_room: the sensor correction", Correction, "restore"),
]


@pytest.mark.parametrize(("part", "owner", "name"), FEATURES, ids=[f[0] for f in FEATURES])
async def test_a_feature_whose_part_cannot_be_read_starts_alone_from_its_first_start(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    part: str,
    owner: Any,
    name: str,
) -> None:
    """Each feature's restore is guarded by the one helper: its error ends neither the set-up
    nor the restore of the other parts."""
    await thermostats(home)
    stored = state_file(
        summer_day={},
        insights={},
        preheat={},
        window_reminder={},
        holiday={},
        mould={},
    )
    stored["data"]["rooms"]["living_room"]["sensor_correction"] = {}
    hass_storage[STORAGE_KEY] = stored
    monkeypatch.setattr(owner, name, raises)
    entry = await home.start(every_feature())
    assert entry.state is ConfigEntryState.LOADED
    assert reported(hass) == f"- cave_heating.state: {part} (RuntimeError)"
    assert home.state("select.cave_home_mode").state == "away"
    assert (comfort(home, "living_room"), comfort(home, "bedroom")) == (22.5, 23.0)


async def test_a_room_whose_part_cannot_be_read_starts_alone_from_the_file(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await thermostats(home)
    hass_storage[STORAGE_KEY] = state_file()
    original = runtime.HeatingRuntime._initial_room_state

    def living_fails(self: Any, room_config: Any) -> Any:
        if room_config.id == "living_room":
            raise RuntimeError("a part nothing foresaw")
        return original(self, room_config)

    monkeypatch.setattr(runtime.HeatingRuntime, "_initial_room_state", living_fails)
    entry = await home.start(every_feature())
    assert entry.state is ConfigEntryState.LOADED
    assert reported(hass) == "- cave_heating.state: room living_room (RuntimeError)"
    # The living room's first-start value is heating.yaml's; the bedroom keeps the UI's.
    assert (comfort(home, "living_room"), comfort(home, "bedroom")) == (21.0, 23.0)


async def test_a_feature_whose_next_moment_fails_leaves_the_timer_and_the_rooms_running(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The evaluation's ``finally`` arms the next timer from every part's next moment: the
    reminder's error is logged once, it is asked again five minutes later, and a boost in
    another room still ends on time."""
    await thermostats(home)
    monkeypatch.setattr(WindowReminder, "next_deadline", raises)
    with caplog.at_level(logging.ERROR):
        await home.start(every_feature())
        await hass.services.async_call(
            "climate",
            "set_preset_mode",
            {"entity_id": "climate.cave_bedroom", "preset_mode": "boost"},
            blocking=True,
        )
        assert home.state("climate.cave_bedroom").attributes["reason"] == "boost"
        await home.advance(freezer, timedelta(minutes=29))
        assert home.state("climate.cave_bedroom").attributes["reason"] == "boost"
        await home.advance(freezer, timedelta(minutes=2))
    assert home.state("climate.cave_bedroom").attributes["reason"] != "boost"
    failed = [r for r in caplog.records if "the window-open reminder: the next moment" in r.message]
    assert len(failed) == 1, "logged once, though asked at every evaluation"
    failing = home.runtime().diagnostics()["failing"]
    assert failing == {"the window-open reminder: the next moment": "RuntimeError"}


async def test_a_feature_whose_part_of_the_state_file_fails_keeps_it_as_written_last(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The state file is still written with every other part; the failing one keeps what was
    written last."""
    await thermostats(home)
    entry = await home.start(every_feature())
    before = home.runtime().diagnostics()["mould"]
    assert before is not None
    monkeypatch.setattr(MouldGuard, "to_dict", raises)
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.cave_bedroom_eco_temperature", "value": 16.5},
        blocking=True,
    )
    assert await hass.config_entries.async_unload(entry.entry_id)
    saved = hass_storage[STORAGE_KEY]["data"]
    assert saved["rooms"]["bedroom"]["eco_temperature"] == 16.5
    assert saved["mould"] == before
    assert reported(hass) is None, "nothing stored was unreadable"


def test_the_copies_of_the_helper_are_the_same() -> None:
    """cave_heating, cave_costs, cave_cooling, cave_garage, cave_laundry, cave_parcels,
    cave_bins, cave_dwd and cave_batteries share one file."""
    copies: dict[str, bytes] = {
        name: (COMPONENTS / name / "stored.py").read_bytes()
        for name in (
            "cave_heating",
            "cave_costs",
            "cave_cooling",
            "cave_garage",
            "cave_laundry",
            "cave_parcels",
            "cave_bins",
            "cave_dwd",
            "cave_batteries",
        )
    }
    assert len(set(copies.values())) == 1, sorted(copies)


# --- Second round of the review of #187 ------------------------------------------------------


async def test_a_part_whose_to_dict_fails_from_the_first_save_keeps_what_the_file_held(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The review's case: nothing was written in this run yet when ``to_dict`` starts failing;
    the part stays as the file held it at the start, never null."""
    await thermostats(home)
    entry = await home.start(every_feature())
    assert await hass.config_entries.async_unload(entry.entry_id)
    before = hass_storage[STORAGE_KEY]["data"]["mould"]
    assert before is not None
    monkeypatch.setattr(MouldGuard, "to_dict", raises)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.cave_bedroom_eco_temperature", "value": 16.5},
        blocking=True,
    )
    assert await hass.config_entries.async_unload(entry.entry_id)
    saved = hass_storage[STORAGE_KEY]["data"]
    assert saved["rooms"]["bedroom"]["eco_temperature"] == 16.5
    assert saved["mould"] == before


async def test_a_part_whose_to_dict_fails_and_was_never_stored_is_left_out_not_null(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nothing to keep: the part is left out, which the next start reads as its first-start
    value, as for a file without it."""
    await thermostats(home)
    monkeypatch.setattr(MouldGuard, "to_dict", raises)
    monkeypatch.setattr(PresenceReadings, "to_dict", raises)
    entry = await home.start(every_feature())
    assert await hass.config_entries.async_unload(entry.entry_id)
    saved = hass_storage[STORAGE_KEY]["data"]
    assert "mould" not in saved
    assert "presence" not in saved["home"]
    assert saved["home"]["mode"] == "auto"


async def test_a_restore_that_fails_half_way_leaves_nothing_of_it(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``_restored`` returns a fresh feature, not the one the failed restore half filled."""
    await thermostats(home)
    hass_storage[STORAGE_KEY] = state_file(holiday={})

    def half(self: Holiday, _data: object) -> None:
        self.temperature = 12.5
        raise RuntimeError("a part nothing foresaw")

    monkeypatch.setattr(Holiday, "restore", half)
    await home.start(every_feature())
    assert reported(hass) == "- cave_heating.state: the holiday mode (RuntimeError)"
    assert home.runtime().holiday.temperature != 12.5
    assert (
        home.runtime().holiday.to_dict()
        == Holiday(home.runtime().config.holiday, dt_util.get_default_time_zone()).to_dict()
    )


async def test_the_new_copy_stays_though_earlier_ones_carry_a_later_time(
    hass: HomeAssistant, home: FakeHome, hass_storage: dict[str, Any]
) -> None:
    """Copies made while the clock was ahead sort after the new one: they rotate among
    themselves, and the copy the notice names exists."""
    await thermostats(home)
    original = store_file(hass.config.config_dir, hass_storage, VERSION_2)
    folder = storage(hass.config.config_dir)
    ahead = [f"{STORAGE_KEY}.unreadable-2030010{day}T000000.000000Z" for day in (1, 2, 3)]
    for name in ahead:
        (folder / name).write_bytes(b"ahead")
    await home.start(every_feature())
    name = named_copy(hass)
    assert sorted(path.name for path in copies(hass.config.config_dir, STORAGE_KEY)) == sorted(
        [name, *ahead[1:]]
    )
    assert (folder / name).read_bytes() == original


async def test_a_directory_named_as_a_copy_is_left_and_the_copy_still_named(
    hass: HomeAssistant, home: FakeHome, hass_storage: dict[str, Any]
) -> None:
    await thermostats(home)
    store_file(hass.config.config_dir, hass_storage, VERSION_2)
    folder = storage(hass.config.config_dir)
    old = [f"{STORAGE_KEY}.unreadable-2026010{day}T000000.000000Z" for day in (1, 2, 3)]
    (folder / old[0]).mkdir()
    for name in old[1:]:
        (folder / name).write_bytes(b"older")
    await home.start(every_feature())
    name = named_copy(hass)
    assert (folder / name).is_file()
    assert (folder / old[0]).is_dir()


async def test_the_copy_has_the_permission_bits_only(
    hass: HomeAssistant, home: FakeHome, hass_storage: dict[str, Any]
) -> None:
    await thermostats(home)
    store_file(hass.config.config_dir, hass_storage, VERSION_2)
    path = storage(hass.config.config_dir) / STORAGE_KEY
    os.chmod(path, 0o2640)
    await home.start(every_feature())
    [kept] = copies(hass.config.config_dir, STORAGE_KEY)
    assert kept.stat().st_mode & 0o7777 == 0o640


@pytest.mark.timeout(60)
async def test_a_pipe_in_place_of_the_file_holds_nothing_up(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Opened without waiting for a writer, and not read: no copy, the notice and the log say
    so, and the heating starts."""
    await thermostats(home)
    hass_storage[STORAGE_KEY] = VERSION_2
    os.mkfifo(storage(hass.config.config_dir) / STORAGE_KEY)
    entry = await home.start(every_feature())
    assert entry.state is ConfigEntryState.LOADED
    assert copies(hass.config.config_dir, STORAGE_KEY) == []
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE)
    assert issue is not None
    assert (issue.translation_placeholders or {})["parts"] == (
        f"- {STORAGE_KEY} (UnsupportedStorageVersionError, no copy kept (see the log))"
    )
    assert "as it was, as" not in caplog.text, "the log names no copy that was not written"


async def test_a_part_found_after_the_set_up_is_copied_from_the_file_as_it_is_then(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without an applied file at the start, the parts are read at the first valid reload; the
    bytes read at the start were let go at the end of the set-up, so the copy is the file then."""
    await thermostats(home)
    store_file(hass.config.config_dir, hass_storage, state_file(insights={"tracks": {}}))
    monkeypatch.setattr(Insights, "restore", raises)
    await home.start(None)
    later = b'{"version": 1, "written": "later"}'
    (storage(hass.config.config_dir) / STORAGE_KEY).write_bytes(later)
    await home.reload(every_feature())
    await copies_written(hass)
    assert reported(hass) == "- cave_heating.state: the insights (RuntimeError)"
    [kept] = copies(hass.config.config_dir, STORAGE_KEY)
    assert kept.read_bytes() == later
