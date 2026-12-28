"""The interface of the heating's features and its one guarded helper (work package 57, the
architecture review's findings F1.1, F3.1 and F5.2).

A feature is one class and one line of ``HeatingRuntime._features``. Every hook of every feature
is called through ``HeatingRuntime.hook``: an error in one feature's hook is logged once, shown
under ``failing`` in the diagnostics and replaced by the hook's first-start value, and it stops
neither the timer, the state file, the other features nor the start of the integration. The
tests add a probe feature the way a new feature is added (one line), and make it fail in each
hook.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from typing import Any, Final

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.diagnostics import REDACTED
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, State

from custom_components.cave_heating import runtime
from custom_components.cave_heating.builtin_features import MouldFeature
from custom_components.cave_heating.const import STORAGE_KEY
from custom_components.cave_heating.correction import Correction
from custom_components.cave_heating.days_off_feature import DaysOffFeature
from custom_components.cave_heating.diagnostics import async_get_config_entry_diagnostics
from custom_components.cave_heating.features import Feature
from custom_components.cave_heating.guest_mode import GuestMode
from custom_components.cave_heating.holiday import Holiday
from custom_components.cave_heating.home_features import PresenceFeature, SummerFeature
from custom_components.cave_heating.logic import PresenceReadings
from custom_components.cave_heating.mould import MouldGuard
from custom_components.cave_heating.preheat import Preheat
from custom_components.cave_heating.room_features import CorrectionFeature
from custom_components.cave_heating.schema import HeatingConfig
from custom_components.cave_heating.summer import DayMeans
from custom_components.cave_heating.window_guess import WindowGuess
from custom_components.cave_heating.window_reminder import WindowReminder
from tests.cave_heating.fakes import FakeHome
from tests.cave_heating.test_stored_state_ha import BED, LIVING, every_feature, thermostats

# The hook, and how the diagnostics name it after the feature: "the probe: <this>".
HOOKS: Final = {
    "configure": "its configuration",
    "next_moments": "the next moment",
    "store": "its part of the state file",
    "started": "its start",
    "before_rooms": "its evaluation",
    "after_rooms": "its evaluation after the rooms",
    "stopping": "its stop",
}
MOMENT: Final = timedelta(minutes=10)


class Probe(Feature[object]):
    """A feature a test adds: it records its hooks and raises in the ones in ``broken``."""

    name = "the probe"
    key = "probe"

    def __init__(self, host: Any, broken: set[str]) -> None:
        super().__init__(host)
        self.broken = broken
        self.calls: list[str] = []

    def _call(self, hook: str) -> None:
        self.calls.append(hook)
        if hook in self.broken:
            raise RuntimeError("a feature nothing foresaw")

    def configure(self, config: HeatingConfig, now: datetime) -> None:
        self._call("configure")

    def next_moments(self, now: datetime) -> Iterable[datetime | None]:
        self._call("next_moments")
        return [now + MOMENT]

    def store(self) -> Any:
        self._call("store")
        return {"calls": len(self.calls)}

    def started(self, now: datetime) -> None:
        self._call("started")

    def before_rooms(self, now: datetime, away: bool) -> None:
        self._call("before_rooms")

    def after_rooms(self, now: datetime, away: bool) -> None:
        self._call("after_rooms")

    def step_failed(self, now: datetime) -> None:
        self._call("step_failed")

    def step_ok(self, now: datetime) -> None:
        self._call("step_ok")

    def stopping(self, now: datetime) -> None:
        self._call("stopping")


@pytest.fixture
def probe(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Add a probe to every controller built: the one line a new feature costs. The test sets
    ``broken`` (the hooks that raise) before it starts the home."""
    made: dict[str, Any] = {"broken": set(), "probe": None}
    original = runtime.HeatingRuntime.__init__

    def init(self: runtime.HeatingRuntime, *args: Any, **kwargs: Any) -> None:
        original(self, *args, **kwargs)
        made["probe"] = Probe(self, made["broken"])
        self._features.append(made["probe"])

    monkeypatch.setattr(runtime.HeatingRuntime, "__init__", init)
    return made


async def boost(hass: HomeAssistant) -> None:
    await hass.services.async_call(
        "climate",
        "set_preset_mode",
        {"entity_id": "climate.cave_bedroom", "preset_mode": "boost"},
        blocking=True,
    )


async def test_a_feature_added_by_one_line_takes_part_in_every_hook(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
    probe: dict[str, Any],
) -> None:
    """Configured, started, asked for its moments (they arm the timer), stepped before and after
    the rooms, stored and stopped, with nothing else of ``runtime.py`` changed."""
    await thermostats(home)
    entry = await home.start(every_feature())
    feature: Probe = probe["probe"]
    assert entry.state is ConfigEntryState.LOADED
    for hook in ("configure", "started", "before_rooms", "after_rooms", "next_moments"):
        assert hook in feature.calls, hook
    assert "step_ok" in feature.calls
    assert "step_failed" not in feature.calls
    before = feature.calls.count("before_rooms")
    await home.advance(freezer, MOMENT + timedelta(seconds=1))
    assert feature.calls.count("before_rooms") > before, "its moment armed the timer"
    controller = home.runtime()
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert "stopping" in feature.calls
    assert hass_storage[STORAGE_KEY]["data"]["probe"]["calls"] > 0
    assert controller.diagnostics()["failing"] == {}


@pytest.mark.parametrize("broken", [*HOOKS, "every hook"])
async def test_a_feature_raising_in_a_hook_stops_nothing_and_is_reported_once(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
    probe: dict[str, Any],
    broken: str,
) -> None:
    """The integration starts; the timer is armed for the other features (a boost ends on time);
    the state file is written with every other part; the error is logged once however often the
    hook is called, and shown under ``failing``."""
    hooks = set(HOOKS) if broken == "every hook" else {broken}
    probe["broken"].update(hooks)
    await thermostats(home)
    with caplog.at_level(logging.ERROR):
        entry = await home.start(every_feature())
        assert entry.state is ConfigEntryState.LOADED
        controller = home.runtime()
        rooms = (home.state("climate.cave_living_room"), home.state("climate.cave_bedroom"))
        assert [state.state for state in rooms] == ["heat", "heat"]
        await boost(hass)
        assert home.state("climate.cave_bedroom").attributes["reason"] == "boost"
        await home.advance(freezer, timedelta(minutes=29))
        assert home.state("climate.cave_bedroom").attributes["reason"] == "boost"
        await home.advance(freezer, timedelta(minutes=2))
        assert home.state("climate.cave_bedroom").attributes["reason"] != "boost", "the timer"
        await hass.services.async_call(
            "number",
            "set_value",
            {"entity_id": "number.cave_bedroom_eco_temperature", "value": 16.5},
            blocking=True,
        )
        assert await hass.config_entries.async_unload(entry.entry_id)
    saved = hass_storage[STORAGE_KEY]["data"]
    assert saved["rooms"]["bedroom"]["eco_temperature"] == 16.5, "the state file is written"
    assert "mould" in saved, "and with the other features' parts"
    assert ("probe" in saved) == ("store" not in hooks), "only the failing part is left out"
    failing = controller.diagnostics()["failing"]
    assert failing == {f"the probe: {HOOKS[hook]}": "RuntimeError" for hook in hooks}
    for hook in hooks:
        said = [r for r in caplog.records if f"the probe: {HOOKS[hook]} failed" in r.message]
        assert len(said) == 1, f"{hook} is logged once, not at every call"


async def test_a_hook_that_works_again_is_cleared_and_reported_again_if_it_fails_again(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
    probe: dict[str, Any],
) -> None:
    probe["broken"].add("next_moments")
    await thermostats(home)
    name = "the probe: the next moment"
    with caplog.at_level(logging.ERROR):
        await home.start(every_feature())
        await home.advance(freezer, timedelta(minutes=6))
        assert home.runtime().diagnostics()["failing"] == {name: "RuntimeError"}
        probe["broken"].clear()
        await home.advance(freezer, timedelta(minutes=6))
        assert home.runtime().diagnostics()["failing"] == {}
        probe["broken"].add("next_moments")
        await home.advance(freezer, timedelta(minutes=11))
    said = [r for r in caplog.records if f"{name} failed" in r.message]
    assert len(said) == 2, "once for each time it began to fail"


@pytest.mark.parametrize("broken", ["before_rooms", "after_rooms"])
async def test_a_step_that_fails_tells_the_feature_and_never_that_it_went_well(
    hass: HomeAssistant, home: FakeHome, probe: dict[str, Any], broken: str
) -> None:
    """``step_failed`` once its hook raised, and no ``step_ok`` for that evaluation, also when
    the evaluation's other hook of the feature went well (the holiday's retry relies on it)."""
    probe["broken"].add(broken)
    await thermostats(home)
    await home.start(every_feature())
    calls = probe["probe"].calls
    assert "step_failed" in calls
    assert calls.index("step_failed") > calls.index(broken)
    assert "step_ok" not in calls


@pytest.mark.parametrize("broken", ["before_rooms", "after_rooms"])
async def test_a_feature_that_also_fails_at_what_follows_its_failure_stops_nothing(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    probe: dict[str, Any],
    broken: str,
) -> None:
    """The rooms are driven, the entities follow and it is named; and no more once its evaluation
    works again, also when what follows a failure is then not asked."""
    probe["broken"].update({broken, "step_failed"})
    await home.thermostat(LIVING, target=21.0)
    trv = await home.thermostat(BED, target=21.0)
    await home.start(every_feature())
    sent = len(trv.commands)
    await boost(hass)
    await home.settle()
    assert len(trv.commands) > sent, "the rooms are driven"
    state = hass.states.get("climate.cave_bedroom")
    assert state is not None
    assert state.attributes["preset_mode"] == "boost", "the entities follow"
    failing = home.runtime().diagnostics()["failing"]
    assert failing["the probe: what follows its failure"] == "RuntimeError"

    probe["broken"].discard(broken)
    await home.advance(freezer, MOMENT + timedelta(seconds=1))
    assert home.runtime().diagnostics()["failing"] == {}


async def test_a_feature_that_fails_at_what_follows_its_evaluation_is_logged_once(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    probe: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Under a name of its own: its evaluation, which works, would clear it each time."""
    probe["broken"].add("step_ok")
    await thermostats(home)
    await home.start(every_feature())
    for _ in range(3):
        await home.advance(freezer, MOMENT + timedelta(seconds=1))
    assert probe["probe"].calls.count("step_ok") > 3
    name = "the probe: what follows its evaluation"
    assert home.runtime().diagnostics()["failing"] == {name: "RuntimeError"}
    assert len([r for r in caplog.records if f"{name} failed" in r.message]) == 1
    caplog.clear()


async def test_a_part_that_cannot_be_downloaded_leaves_the_others(
    hass: HomeAssistant,
    home: FakeHome,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The kind of error stands in its place, also in what the owner gets. The summer mode's part
    and the thermostats' ranges are not there when they failed at their first try."""

    def broken(self: object) -> dict[str, Any]:
        raise LookupError("private words")

    monkeypatch.setattr(SummerFeature, "store", broken)
    monkeypatch.setattr(runtime, "ranges_to_dict", broken)
    await thermostats(home)
    entry = await home.start(every_feature())
    before = await async_get_config_entry_diagnostics(hass, entry)
    assert before["preheat"]["rooms"]

    monkeypatch.setattr(Preheat, "to_dict", broken)
    monkeypatch.setattr(home.runtime().rooms["bedroom"], "drivers", [None])
    shown = await async_get_config_entry_diagnostics(hass, entry)
    assert shown["preheat"] == {"failed": "LookupError"}
    assert shown["summer"] is shown["limits"]["thermostats"] is None
    assert shown.keys() == before.keys()
    assert shown["rooms"]["bedroom"] == {"failed": "AttributeError"}
    assert shown["rooms"]["living_room"] == before["rooms"]["living_room"]

    monkeypatch.setattr(Correction, "diagnostics", broken)
    living = (await async_get_config_entry_diagnostics(hass, entry))["rooms"]["living_room"]
    assert living["sensor_correction"] == {"applied": REDACTED, "failed": "LookupError"}
    assert living.keys() == before["rooms"]["living_room"].keys()
    assert "The part preheat of the diagnostics download failed" in caplog.text
    caplog.clear()


async def test_the_download_says_that_the_file_asks_for_days_off_that_could_not_be_set_up(
    hass: HomeAssistant, home: FakeHome, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What a home with the block leaves out of the pre-heat follows the file."""

    def broken(*args: object, **kwargs: object) -> None:
        raise LookupError("a feature nothing foresaw")

    monkeypatch.setattr(DaysOffFeature, "configure", broken)
    await thermostats(home)
    entry = await home.start(every_feature() | {"days_off": {}})
    shown = await async_get_config_entry_diagnostics(hass, entry)
    assert home.runtime().days_off is None
    assert shown["days_off"] is None
    assert shown["preheat"]["rooms"]["living_room"]["held_for"] == REDACTED


async def test_a_step_that_works_tells_the_feature_so_once_the_rooms_are_decided(
    hass: HomeAssistant, home: FakeHome, probe: dict[str, Any]
) -> None:
    await thermostats(home)
    await home.start(every_feature())
    calls = probe["probe"].calls
    assert calls.index("step_ok") > calls.index("after_rooms")


async def test_a_feature_that_cannot_be_created_leaves_the_others_and_keeps_its_stored_part(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A real feature: the mould guard raises while it is created at the start; the holiday mode,
    the reminder, the insights and the rooms are as without the error, and what the file held of
    the guard is written back for the next start, not lost."""
    await thermostats(home)
    held = {"switch": False}
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {"home": {}, "rooms": {}, "mould": held},
    }

    def broken(self: MouldFeature, *args: Any) -> None:
        raise RuntimeError("a feature nothing foresaw")

    monkeypatch.setattr(MouldFeature, "create", broken)
    entry = await home.start(every_feature())
    controller = home.runtime()
    assert entry.state is ConfigEntryState.LOADED
    assert controller.mould is None
    assert controller.holiday is not None
    assert controller.window_reminder is not None
    assert controller.insights is not None
    assert controller.diagnostics()["failing"] == {
        "the mould guard: its configuration": "RuntimeError"
    }
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert hass_storage[STORAGE_KEY]["data"]["mould"] == held


# --- the sensors a feature reads (work package 71) -------------------------------------------

READ: Final = "sensor.probe_input"


class Reader(Probe):
    """A probe that reads a sensor of its own, and says whether it waits for a report."""

    def __init__(self, host: Any, broken: set[str]) -> None:
        super().__init__(host, broken)
        self.waiting = False

    def sensors(self) -> Iterable[str]:
        self.calls.append("sensors")
        if "sensors" in self.broken:
            raise RuntimeError("a feature nothing foresaw")
        return (READ,)

    def awaits_report(self) -> bool:
        self.calls.append("awaits_report")
        if "awaits_report" in self.broken:
            raise RuntimeError("a feature nothing foresaw")
        return self.waiting


@pytest.fixture
def reader(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    made: dict[str, Any] = {"broken": set(), "probe": None}
    original = runtime.HeatingRuntime.__init__

    def init(self: runtime.HeatingRuntime, *args: Any, **kwargs: Any) -> None:
        original(self, *args, **kwargs)
        made["probe"] = Reader(self, made["broken"])
        self._features.append(made["probe"])

    monkeypatch.setattr(runtime.HeatingRuntime, "__init__", init)
    return made


async def test_the_sensors_of_a_feature_are_listened_to_and_judged_by_their_reports(
    hass: HomeAssistant, home: FakeHome, reader: dict[str, Any]
) -> None:
    await thermostats(home)
    home.set(READ, "5")
    await home.start(every_feature())
    controller = home.runtime()
    assert READ in controller._roles, "a change is a reason to evaluate"
    assert READ in controller._sensor_entities, "judged by its device's reports"
    calls = reader["probe"].calls
    before = calls.count("before_rooms")
    home.set(READ, "6")
    await home.settle()
    assert calls.count("before_rooms") > before


@pytest.mark.parametrize("broken", ["sensors", "awaits_report"])
async def test_a_feature_raising_in_its_sensors_stops_nothing_and_is_reported(
    hass: HomeAssistant, home: FakeHome, reader: dict[str, Any], broken: str
) -> None:
    reader["broken"].add(broken)
    await thermostats(home)
    home.set(READ, "5")
    entry = await home.start(every_feature())
    controller = home.runtime()
    assert entry.state is ConfigEntryState.LOADED
    assert controller._feature_awaits_report() is False
    assert controller.diagnostics()["failing"] == {
        "the probe: its sensors" if broken == "sensors" else "the probe: its wait for a report": (
            "RuntimeError"
        )
    }
    assert home.state("climate.cave_bedroom").state == "heat"
    assert (READ in controller._roles) is (broken != "sensors")


async def test_a_feature_that_waits_for_a_report_has_the_report_evaluated(
    hass: HomeAssistant, home: FakeHome, reader: dict[str, Any]
) -> None:
    await thermostats(home)
    await home.start(every_feature())
    feature: Reader = reader["probe"]
    controller = home.runtime()
    assert controller._feature_awaits_report() is False
    feature.waiting = True
    assert controller._feature_awaits_report() is True


# --- what the home's away is worked out from, and the home's part of the state file -----------


class HomeProbe(Probe):
    """A probe that reads something of the home and keeps keys in the state file's ``home``."""

    home_keys = ("probe_home",)

    def read_home(self, now: datetime) -> None:
        self._call("read_home")

    def store_home(self) -> Mapping[str, Any]:
        self._call("store_home")
        return {"probe_home": 2}


def adds(monkeypatch: pytest.MonkeyPatch, kind: type[Probe]) -> dict[str, Any]:
    """Add a ``kind`` to every controller built, as ``probe`` does, but before the others: what
    it breaks must not stop those that come after it."""
    made: dict[str, Any] = {"broken": set(), "probe": None}
    original = runtime.HeatingRuntime.__init__

    def init(self: runtime.HeatingRuntime, *args: Any, **kwargs: Any) -> None:
        original(self, *args, **kwargs)
        made["probe"] = kind(self, made["broken"])
        self._features.insert(0, made["probe"])

    monkeypatch.setattr(runtime.HeatingRuntime, "__init__", init)
    return made


@pytest.fixture
def home_probe(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    return adds(monkeypatch, HomeProbe)


async def test_a_feature_reads_the_home_first_and_stores_its_keys_of_it(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    home_probe: dict[str, Any],
) -> None:
    await thermostats(home)
    entry = await home.start(every_feature())
    calls = home_probe["probe"].calls
    assert calls.index("read_home") < calls.index("before_rooms")
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert hass_storage[STORAGE_KEY]["data"]["home"]["probe_home"] == 2


@pytest.mark.parametrize(
    ("broken", "named"),
    [("read_home", "its readings"), ("store_home", "its part of the home's state")],
)
async def test_a_feature_raising_in_its_part_of_the_home_stops_nothing_and_is_reported(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
    home_probe: dict[str, Any],
    broken: str,
    named: str,
) -> None:
    """The others read and store theirs all the same: the presence is in the state file."""
    home_probe["broken"].add(broken)
    await thermostats(home)
    with caplog.at_level(logging.ERROR):
        entry = await home.start(every_feature())
        assert entry.state is ConfigEntryState.LOADED
        controller = home.runtime()
        assert home.state("climate.cave_bedroom").state == "heat"
        assert await hass.config_entries.async_unload(entry.entry_id)
    saved = hass_storage[STORAGE_KEY]["data"]["home"]
    assert "presence" in saved
    assert saved["mode"] == "auto"
    assert ("probe_home" in saved) == (broken != "store_home")
    assert controller.diagnostics()["failing"] == {f"the probe: {named}": "RuntimeError"}
    said = [r for r in caplog.records if f"the probe: {named} failed" in r.message]
    assert len(said) == 1


# --- the hooks of one room -------------------------------------------------------------------

BROKEN_ROOM: Final = "living_room"


class RoomProbe(Probe):
    """A probe of the hooks of a room: those in ``broken`` raise in ``BROKEN_ROOM`` alone."""

    def __init__(self, host: Any, broken: set[str]) -> None:
        super().__init__(host, broken)
        self.rooms: list[tuple[str, str]] = []

    def _room(self, hook: str, room: Any) -> None:
        self.rooms.append((hook, room.config.id))
        if hook in self.broken and room.config.id == BROKEN_ROOM:
            raise RuntimeError("a feature nothing foresaw")

    def room_preheat(self, room: Any, now: datetime, held_back: bool, schedule: Any) -> bool:
        self._room("room_preheat", room)
        return False

    def room_decided(self, room: Any, now: datetime, decision: Any) -> None:
        self._room("room_decided", room)


ROOM_HOOKS: Final = {
    "room_preheat": "the early heating",
    "room_decided": "what it takes from the decision",
}


@pytest.fixture
def room_probe(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    return adds(monkeypatch, RoomProbe)


@pytest.mark.parametrize("broken", [*ROOM_HOOKS])
async def test_a_feature_raising_in_a_rooms_hook_stops_neither_room_and_is_reported(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
    room_probe: dict[str, Any],
    broken: str,
) -> None:
    """Both rooms are decided and driven, the hook is still called for the other room, and the
    state file is written."""
    room_probe["broken"].add(broken)
    await thermostats(home)
    with caplog.at_level(logging.ERROR):
        entry = await home.start(every_feature())
        assert entry.state is ConfigEntryState.LOADED
        controller = home.runtime()
        for room_id in ("living_room", "bedroom"):
            assert controller.rooms[room_id].error is None
            assert home.state(f"climate.cave_{room_id}").state == "heat"
            assert (broken, room_id) in room_probe["probe"].rooms
        assert await hass.config_entries.async_unload(entry.entry_id)
    assert set(hass_storage[STORAGE_KEY]["data"]["rooms"]) == {"living_room", "bedroom"}
    name = f"the probe: {ROOM_HOOKS[broken]} of room {BROKEN_ROOM}"
    assert controller.diagnostics()["failing"] == {name: "RuntimeError"}
    assert len([r for r in caplog.records if f"{name} failed" in r.message]) == 1


class RoomStateProbe(RoomProbe):
    """A probe of the other hooks of a room: its own key of the room's entry, an offset on the
    target and a moment of its own."""

    room_keys = ("probe_room",)

    def room_configured(self, room: Any, previous: Any, now: datetime) -> None:
        self._room("room_configured", room)

    def room_moments(self, room: Any, now: datetime) -> Iterable[datetime | None]:
        self._room("room_moments", room)
        return [now + MOMENT]

    def room_store(self, room: Any) -> Mapping[str, Any]:
        self._room("room_store", room)
        return {"probe_room": 3}

    def room_target_offset(
        self, room: Any, decision: Any, sensor: float | None, now: datetime
    ) -> float:
        self._room("room_target_offset", room)
        return 0.5

    def room_hand_settled(self, room: Any, until: datetime, carried: float | None) -> None:
        self._room("room_hand_settled", room)


STATE_HOOKS: Final = {
    "room_configured": "its configuration",
    "room_moments": "the next moment",
    "room_store": "its part of the state file",
    "room_target_offset": "what it adds to the target",
    "room_hand_settled": "the change at a thermostat",
}


@pytest.fixture
def room_state_probe(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    return adds(monkeypatch, RoomStateProbe)


@pytest.mark.parametrize("broken", [None, *STATE_HOOKS])
async def test_a_feature_raising_in_a_rooms_state_hook_stops_neither_room_and_is_reported(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
    room_state_probe: dict[str, Any],
    broken: str | None,
) -> None:
    """With nothing broken the probe takes part in each hook; a hook that raises for one room
    leaves it working for the other, and the rooms, the timer and the state file as they are."""
    if broken is not None:
        room_state_probe["broken"].add(broken)
    trvs = [await home.thermostat(entity_id, target=15.0) for entity_id in (LIVING, BED)]
    with caplog.at_level(logging.ERROR):
        entry = await home.start(every_feature())
        assert entry.state is ConfigEntryState.LOADED
        controller = home.runtime()
        feature: RoomStateProbe = room_state_probe["probe"]
        # A change at each thermostat that settles into its room's override.
        await home.advance(freezer, timedelta(minutes=30))
        for trv in trvs:
            trv.turn_dial(19.0)
        await home.advance(freezer, timedelta(minutes=2))
        for room_id in ("living_room", "bedroom"):
            assert controller.rooms[room_id].error is None
            for hook in STATE_HOOKS:
                assert (hook, room_id) in feature.rooms
        before = feature.calls.count("before_rooms")
        await home.advance(freezer, MOMENT + timedelta(seconds=1))
        assert feature.calls.count("before_rooms") > before, "the timer is armed"
        offset = 0.0 if broken == "room_target_offset" else 0.5
        assert controller.rooms["living_room"].correction_applied == pytest.approx(offset)
        assert controller.rooms["bedroom"].correction_applied == 0.5
        assert await hass.config_entries.async_unload(entry.entry_id)
    rooms = hass_storage[STORAGE_KEY]["data"]["rooms"]
    assert rooms["bedroom"]["probe_room"] == 3
    assert ("probe_room" in rooms["living_room"]) == (broken != "room_store")
    assert rooms["living_room"]["mode"] == "heat", "the rest of the room's entry is written"
    name = f"the probe: {STATE_HOOKS.get(broken or '')} of room {BROKEN_ROOM}"
    expected = {} if broken is None else {name: "RuntimeError"}
    assert controller.diagnostics()["failing"] == expected


async def test_a_sensor_correction_that_cannot_be_made_keeps_what_the_file_held(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The room is driven without it, and the next start finds its stored part."""
    await thermostats(home)
    entry = await home.start(every_feature())
    assert await hass.config_entries.async_unload(entry.entry_id)
    held = hass_storage[STORAGE_KEY]["data"]["rooms"]["living_room"]["sensor_correction"]

    def broken(*_args: Any) -> None:
        raise RuntimeError("a feature nothing foresaw")

    monkeypatch.setattr(CorrectionFeature, "_of", broken)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    controller = home.runtime()
    assert controller.rooms["living_room"].correction is None
    assert controller.rooms["living_room"].error is None
    assert controller.diagnostics()["failing"] == {
        "the sensor correction: its configuration of room living_room": "RuntimeError"
    }
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert hass_storage[STORAGE_KEY]["data"]["rooms"]["living_room"]["sensor_correction"] == held


# --- the moved features' own errors, and what a failing hook keeps of the state file ---------


def raising(*_args: Any, **_kwargs: Any) -> Any:
    raise RuntimeError("a part nothing foresaw")


ROOMS: Final = ("living_room", "bedroom")


def scheduled() -> dict[str, Any]:
    """``every_feature`` with a schedule for both rooms, so that the pre-heat takes part."""
    found = every_feature()
    for each in found["rooms"]:
        each["schedule"] = "schedule.living"
    return found


@pytest.mark.parametrize(
    ("owner", "method", "named"),
    [
        (Preheat, "plan", [f"the pre-heat: the early heating of room {r}" for r in ROOMS]),
        (
            Preheat,
            "observe",
            [f"the pre-heat: what it takes from the decision of room {r}" for r in ROOMS],
        ),
        (Preheat, "take_notifications", ["the pre-heat: its evaluation after the rooms"]),
        (Preheat, "stop", ["the pre-heat: its stop"]),
        (Preheat, "to_dict", ["the pre-heat: its checkpoint"]),
        (DayMeans, "observe", ["the outdoor temperature: its readings"]),
    ],
)
async def test_an_error_inside_a_moved_feature_reaches_the_guard(
    hass: HomeAssistant,
    home: FakeHome,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    owner: type,
    method: str,
    named: list[str],
) -> None:
    """Logged once each and shown under ``failing``; the rooms are driven all the same."""
    await thermostats(home)
    home.set("sensor.outdoor", "5", unit_of_measurement="°C")
    home.set("schedule.living", "on")
    monkeypatch.setattr(owner, method, raising)
    with caplog.at_level(logging.ERROR):
        entry = await home.start(scheduled())
        controller = home.runtime()
        await boost(hass)
        for room_id in ROOMS:
            assert controller.rooms[room_id].error is None
        assert home.state("climate.cave_bedroom").attributes["reason"] == "boost"
        if method == "observe" and owner is DayMeans:
            assert controller.outdoor is None, "it counts as missing"
        assert await hass.config_entries.async_unload(entry.entry_id)
    # ``to_dict`` is also what the diagnostics ask the pre-heat itself for.
    failing = controller._failing.kinds
    assert failing == dict.fromkeys(named, "RuntimeError")
    for name in named:
        assert len([r for r in caplog.records if f"{name} failed" in r.message]) == 1


async def test_hooks_that_fail_keep_the_keys_of_home_and_of_a_room_as_written_last(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``store_home`` and ``room_store`` raising lose nothing the file held."""
    found = every_feature()
    found["presence"] = ["person.a"]
    home.set("person.a", "not_home")
    await thermostats(home)
    entry = await home.start(found)
    await home.advance(freezer, timedelta(minutes=1))
    assert await hass.config_entries.async_unload(entry.entry_id)
    before = hass_storage[STORAGE_KEY]["data"]
    since = before["home"]["nobody_home_since"]
    presence = before["home"]["presence"]
    correction = before["rooms"]["living_room"]["sensor_correction"]
    assert since
    assert presence
    assert correction
    monkeypatch.setattr(PresenceFeature, "store_home", raising)
    monkeypatch.setattr(SummerFeature, "store_home", raising)
    monkeypatch.setattr(CorrectionFeature, "room_store", raising)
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
    assert saved["rooms"]["bedroom"]["eco_temperature"] == 16.5, "the file is written"
    assert saved["home"]["nobody_home_since"] == since
    assert saved["home"]["presence"] == presence
    for key in ("set_by", "held", "held_season"):
        # A stored ``null`` is left out instead, which reads as the same.
        assert saved["home"].get(key) == before["home"][key]
    assert saved["rooms"]["living_room"]["sensor_correction"] == correction


# --- what a feature hears, and what the entities show (work package 113) ----------------------

HEARD: Final = "sensor.probe_heard"
SPOILT: Final = "sensor.probe_spoilt"


class Hearer(Probe):
    """A probe that is told two entities; what it hears of ``SPOILT`` raises when broken."""

    def __init__(self, host: Any, broken: set[str]) -> None:
        super().__init__(host, broken)
        self.told: list[tuple[str, str | None]] = []
        self.reads: list[tuple[str, bool]] = []

    def hears(self) -> Iterable[str]:
        self._call("hears")
        return (SPOILT, HEARD, SPOILT)

    def heard(self, entity_id: str, state: State | None, now: datetime) -> None:
        if "heard" in self.broken and entity_id == SPOILT:
            raise RuntimeError("a feature nothing foresaw")
        self.told.append((entity_id, state.state if state else None))

    def read(self, entity_id: str, state: State | None, now: datetime, at_start: bool) -> None:
        self.reads.append((entity_id, at_start))
        super().read(entity_id, state, now, at_start)


@pytest.fixture
def hearer(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    return adds(monkeypatch, Hearer)


async def test_a_feature_is_told_its_entities_at_the_start_on_a_reload_and_when_they_change(
    hass: HomeAssistant, home: FakeHome, hearer: dict[str, Any]
) -> None:
    await thermostats(home)
    home.set(HEARD, "1")
    await home.start(every_feature())
    feature: Hearer = hearer["probe"]
    assert feature.reads == [(SPOILT, True), (HEARD, True)], "each entity once"
    assert feature.told == [(SPOILT, None), (HEARD, "1")]
    before = feature.calls.count("before_rooms")
    home.set(HEARD, "2")
    await home.settle()
    assert feature.told[-1] == (HEARD, "2")
    assert feature.calls.count("before_rooms") > before, "a change is a reason to evaluate"
    await home.reload(every_feature())
    assert feature.reads[2:] == [(SPOILT, False), (HEARD, False)]


async def test_an_entity_a_feature_cannot_be_told_of_costs_only_itself(
    hass: HomeAssistant,
    home: FakeHome,
    hearer: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The other entity is told; it neither clears the failure nor has it logged again; the
    diagnostics do not name the entity, the log does."""
    hearer["broken"].add("heard")
    await thermostats(home)
    with caplog.at_level(logging.ERROR):
        entry = await home.start(every_feature())
        assert entry.state is ConfigEntryState.LOADED
        for value in ("1", "2", "3"):
            home.set(HEARD, value)
            await home.settle()
            before = hearer["probe"].calls.count("before_rooms")
            home.set(SPOILT, value)
            await home.settle()
            assert hearer["probe"].calls.count("before_rooms") > before, "the rooms go on"
    assert [value for _entity, value in hearer["probe"].told][-3:] == ["1", "2", "3"]
    assert len([r for r in caplog.records if f"what it hears of {SPOILT} failed" in r.message]) == 1
    failing = home.runtime().diagnostics()["failing"]
    assert failing == {"the probe: what it hears": "RuntimeError"}
    assert home.state("climate.cave_bedroom").state == "heat"


async def test_a_feature_that_cannot_say_what_it_listens_to_stops_nothing(
    hass: HomeAssistant, home: FakeHome, hearer: dict[str, Any]
) -> None:
    hearer["broken"].add("hears")
    await thermostats(home)
    entry = await home.start(every_feature())
    assert entry.state is ConfigEntryState.LOADED
    assert home.runtime().diagnostics()["failing"] == {
        "the probe: what it listens to": "RuntimeError"
    }


@pytest.mark.parametrize(
    ("owner", "method", "named"),
    [
        (WindowReminder, "observe", "the window-open reminder: what it hears"),
        (WindowReminder, "started", "the window-open reminder: its start"),
        (WindowGuess, "observe", "the window guess: what it hears"),
        (PresenceReadings, "update", "the presence: what it hears"),
        (GuestMode, "hear", "guest mode: what it hears"),
    ],
)
async def test_a_reading_that_raises_ends_neither_the_set_up_nor_the_heating(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
    owner: type,
    method: str,
    named: str,
) -> None:
    """The entry is set up while Home Assistant runs, as by a reload of it: the rooms are
    driven, the timer ends a boost, and a window still switches its radiator off."""
    monkeypatch.setattr(owner, method, raising)
    living = await home.thermostat(LIVING, target=15.0)
    await home.thermostat(BED, target=15.0)
    home.set("binary_sensor.living_window", "off")
    home.set("sensor.living_temperature", "20", unit_of_measurement="°C")
    found = every_feature()
    found["window_reminder"] = {"guess": True}
    found["rooms"][1] |= {"temperature_sensor": "sensor.bed_t", "humidity_sensor": "sensor.bed_h"}
    found["presence"] = ["person.a"]
    found["guest_mode"] = {"entity": "input_boolean.guests"}
    entry = await home.start(found)
    assert entry.state is ConfigEntryState.LOADED
    assert named in home.runtime().diagnostics()["failing"]
    await boost(hass)
    await home.advance(freezer, timedelta(minutes=31))
    assert home.state("climate.cave_bedroom").attributes["reason"] == "comfort", "the timer"
    home.set("binary_sensor.living_window", "on")
    await home.advance(freezer, timedelta(minutes=5))
    assert living.sent[-1] == ("set_hvac_mode", {"hvac_mode": "off"})
    assert home.state("sensor.cave_living_room_reason").state == "window"


@pytest.mark.parametrize(
    ("owner", "method", "entity", "shows", "named"),
    [
        (
            MouldGuard,
            "shown",
            "sensor.cave_living_room_mould_risk",
            "unavailable",
            "the mould guard: its sensor of room living_room",
        ),
        (
            Holiday,
            "shown",
            "sensor.cave_holiday",
            None,
            "what sensor.cave_holiday shows",
        ),
        (
            Preheat,
            "attributes",
            "sensor.cave_living_room_preheat",
            "unknown",
            "the pre-heat: its sensor of room living_room",
        ),
        (
            Correction,
            "shown",
            "climate.cave_living_room",
            "heat",
            "the sensor correction: its state of room living_room",
        ),
    ],
)
@pytest.mark.parametrize("from_the_start", [True, False])
async def test_a_display_that_raises_costs_only_its_own_entity(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    owner: type,
    method: str,
    entity: str,
    shows: str | None,
    named: str,
    from_the_start: bool,
) -> None:
    """The entry is set up, and what is decided afterwards reaches every other entity. The
    holiday's sensor stands for the entities whose display no feature's hook guards."""
    broken = property(raising) if method == "shown" and owner is Correction else raising
    await thermostats(home)
    home.set("schedule.living", "on")
    home.set("binary_sensor.living_window", "off")
    home.set("sensor.living_temperature", "20", unit_of_measurement="°C")
    home.set("sensor.living_humidity", "50", unit_of_measurement="%")
    if from_the_start:
        monkeypatch.setattr(owner, method, broken)
    with caplog.at_level(logging.ERROR):
        entry = await home.start(every_feature())
        assert entry.state is ConfigEntryState.LOADED
        monkeypatch.setattr(owner, method, broken)
        home.set("binary_sensor.living_window", "on")
        await home.advance(freezer, timedelta(minutes=5))
        assert home.state("climate.cave_living_room").attributes["reason"] == "window"
        assert home.state("sensor.cave_living_room_reason").state == "window"
        assert home.state("binary_sensor.cave_living_room_window_open").state == "on"
        if shows is not None:
            assert home.state(entity).state == shows
    failing = home.runtime().diagnostics()["failing"]
    if owner is Holiday and from_the_start:
        assert hass.states.get(entity) is None, "Home Assistant could not add it, and logged why"
    else:
        assert named in failing
        assert len([r for r in caplog.records if f"{named} failed" in r.message]) == 1


async def test_the_features_stand_in_the_order_they_declare(
    hass: HomeAssistant, home: FakeHome
) -> None:
    """A feature that reads what another one said in the same evaluation stands after it
    (``Feature.after``); else it would act on it one evaluation later, an hour in a quiet home."""
    await thermostats(home)
    await home.start(every_feature())
    names = [feature.name for feature in home.runtime()._features]
    assert len(set(names)) == len(names)
    declared = [
        (first, feature.name) for feature in home.runtime()._features for first in feature.after
    ]
    assert {first for first, _then in declared} <= set(names), "a name nobody has holds nothing"
    assert [pair for pair in declared if names.index(pair[0]) >= names.index(pair[1])] == []
    assert ("the presence", "the warm-up on request") in declared


async def test_a_listener_that_raises_leaves_the_others_told(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await thermostats(home)
    await home.start(every_feature())
    controller, told = home.runtime(), []
    stop = controller.async_add_listener(raising, "the broken one")
    controller.async_add_listener(lambda: told.append(True), "the next one")
    controller.evaluate()
    assert told == [True]
    assert controller.diagnostics()["failing"] == {"the broken one": "RuntimeError"}
    stop()
    assert controller.diagnostics()["failing"] == {}, "nothing is left of one that is gone"
