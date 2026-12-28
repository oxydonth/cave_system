"""What a feature declares (work package 118, ``features.py``): the home's entities it brings, what
its switches show and do, what the diagnostics download has of it, the words of the repair notice,
and how it sends.

The probe of ``test_features.py`` declares two switches here, and nothing else names them.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any, Final, cast

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.diagnostics import REDACTED
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceRegistry, State
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir

from custom_components.cave_heating.builtin_features import (
    LeavingFeature,
    ReminderFeature,
    SummerHintsFeature,
)
from custom_components.cave_heating.button import DECLARED_BUTTONS
from custom_components.cave_heating.const import DOMAIN, ISSUE_FEATURE_FAILING, STORAGE_KEY
from custom_components.cave_heating.datetime import DECLARED_DATES
from custom_components.cave_heating.diagnostics import async_get_config_entry_diagnostics
from custom_components.cave_heating.failing import FAILING_TOLD
from custom_components.cave_heating.features import (
    LEFT_OUT,
    DeclaredEntity,
    DeclaredSwitch,
    Feature,
    OptionalFeature,
)
from custom_components.cave_heating.home_features import PresenceFeature
from custom_components.cave_heating.insights import InsightsConfig
from custom_components.cave_heating.logic import PresenceReadings
from custom_components.cave_heating.number import DECLARED_NUMBERS
from custom_components.cave_heating.runtime import (
    HOME_ENTITIES,
    PHONE_ACTION_EVENT,
    HeatingRuntime,
)
from custom_components.cave_heating.schema import HeatingConfig
from custom_components.cave_heating.sensor import DECLARED_SENSORS, _DeclaredSensor
from custom_components.cave_heating.summer import Notification
from custom_components.cave_heating.texts import say, text
from custom_components.cave_heating.window_reminder import Button, Message
from tests.cave_heating.fakes import FakeHome
from tests.cave_heating.test_features import Probe, adds
from tests.cave_heating.test_stored_state_ha import every_feature, state_file, thermostats

SWITCH: Final = "switch.cave_probe"
OTHER: Final = "switch.cave_probe_other"
UNIQUE: Final = "home_probe"
INSIGHT: Final = "sensor.cave_bedroom_heat_call_time"
EVALUATED: Final = "before_rooms"


class Declares(Probe):
    """A probe with two switches, of which the file has one with ``insights`` and one always."""

    shows = frozenset({"on", "inner"})
    words = "failing_insights"

    def __init__(self, host: Any, broken: set[str]) -> None:
        super().__init__(host, broken)
        self.on = False
        self.turned: list[tuple[str, bool]] = []
        self.entities = (
            DeclaredSwitch(
                key="probe",
                wanted=self._wanted,
                unrecorded=frozenset({"loud"}),
                gone_with_feature=True,
            ),
            DeclaredSwitch(key="probe_other", wanted=lambda config: True),
        )

    def _wanted(self, config: HeatingConfig) -> bool:
        self._call("wanted")
        return config.insights is not None

    def configure(self, config: HeatingConfig, now: datetime) -> None:
        super().configure(config, now)
        self.instance = None if "made" in self.broken else object()

    def is_on(self, key: str, now: datetime) -> bool:
        return self.on and key == "probe"

    def attributes(self, key: str, now: datetime) -> Mapping[str, Any]:
        return {"key": key, "loud": len(self.turned)}

    def turn(self, key: str, on: bool, now: datetime) -> None:
        self.turned.append((key, on))
        if "turn" in self.broken:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="holiday_not_configured"
            )
        self.on = on

    def store(self) -> Any:
        return {"on": self.on, "secret": "away", "inner": {"new": 1}}


@pytest.fixture
def declares(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    return adds(monkeypatch, Declares)


def without_insights() -> dict[str, Any]:
    found = every_feature()
    del found["insights"]
    return found


async def press(hass: HomeAssistant, on: bool, entity: str = SWITCH) -> None:
    await hass.services.async_call(
        "switch", "turn_on" if on else "turn_off", {"entity_id": entity}, blocking=True
    )


def registered(hass: HomeAssistant, unique: str = UNIQUE, domain: str = "switch") -> bool:
    return er.async_get(hass).async_get_entity_id(domain, DOMAIN, unique) is not None


# --- the switch --------------------------------------------------------------------------------


async def test_a_declared_switch_shows_what_the_feature_says_and_hands_it_each_press(
    hass: HomeAssistant, home: FakeHome, declares: dict[str, Any]
) -> None:
    await thermostats(home)
    await home.start(every_feature())
    feature: Declares = declares["probe"]
    state = home.state(SWITCH)
    assert (state.state, state.attributes["key"], state.attributes["loud"]) == ("off", "probe", 0)
    assert home.state(OTHER).attributes["key"] == "probe_other"
    assert registered(hass)
    for number, on in enumerate((True, False), start=1):
        before = feature.calls.count(EVALUATED)
        await press(hass, on)
        assert feature.turned[-1] == ("probe", on)
        assert feature.calls.count(EVALUATED) == before + 1, "evaluated once"
        assert home.state(SWITCH).state == ("on" if on else "off")
        assert home.state(SWITCH).attributes["loud"] == number


async def test_a_refusal_reaches_the_person_and_nothing_is_evaluated(
    hass: HomeAssistant, home: FakeHome, declares: dict[str, Any]
) -> None:
    declares["broken"].add("turn")
    await thermostats(home)
    await home.start(every_feature())
    before = declares["probe"].calls.count(EVALUATED)
    with pytest.raises(ServiceValidationError) as refused:
        await press(hass, True)
    assert refused.value.translation_key == "holiday_not_configured"
    assert declares["probe"].calls.count(EVALUATED) == before
    assert home.state(SWITCH).state == "off"
    assert home.runtime().diagnostics()["failing"] == {}, "a refusal is no failure"


async def test_a_feature_that_does_not_exist_is_asked_and_nothing_is_evaluated(
    hass: HomeAssistant, home: FakeHome, declares: dict[str, Any]
) -> None:
    """It could not be set up: its switch stays, unavailable or off as it declares, since the
    file asks for it."""
    declares["broken"].add("made")
    await thermostats(home)
    await home.start(every_feature())
    feature: Declares = declares["probe"]
    assert home.state(SWITCH).state == "unavailable"
    assert home.state(OTHER).state == "off"
    before = feature.calls.count(EVALUATED)
    await press(hass, True, OTHER)
    assert feature.turned == [("probe_other", True)]
    assert feature.calls.count(EVALUATED) == before


async def test_only_the_attributes_declared_so_are_not_recorded(
    hass: HomeAssistant, home: FakeHome, declares: dict[str, Any]
) -> None:
    """Each switch has a class of its own, else both would have the same."""
    await thermostats(home)
    await home.start(every_feature())
    left_out = {}
    for entity in (SWITCH, OTHER):
        info = home.state(entity).state_info
        assert info is not None
        left_out[entity] = "loud" in info["unrecorded_attributes"]
        assert "key" not in info["unrecorded_attributes"]
    assert left_out == {SWITCH: True, OTHER: False}


@pytest.mark.parametrize(
    ("kind", "key", "shown"),
    [
        (SummerHintsFeature, "summer_hints", {"last": None}),
        (LeavingFeature, "leaving_note", {"last": None}),
        (ReminderFeature, "window_reminder", {"rooms": []}),
    ],
)
def test_a_switch_whose_feature_does_not_exist_is_off_and_shows_as_much(
    kind: type[Feature[Any]], key: str, shown: dict[str, Any]
) -> None:
    """The templates and pages that read the attributes find the same form."""
    feature = kind(cast(Any, None))
    now = datetime(2030, 1, 8, tzinfo=UTC)
    assert [entity.key for entity in feature.entities] == [key]
    assert feature.is_on(key, now) is False
    assert feature.attributes(key, now) == shown
    feature.turn(key, True, now)
    assert feature.is_on(key, now) is False


#: What a press turns until the next one. The holiday, the days off and "on our way" end by
#: themselves and refuse; they are in ``test_declared_targets_ha.py``.
KEPT: Final = {
    "airing_reminder",
    "dry_air",
    "holiday_warmup",
    "leaving_note",
    "mould_protection",
    "preheat",
    "summer_hints",
    "window_reminder",
}


async def test_each_switch_of_the_features_shows_a_press_and_has_it_after_a_restart(
    hass: HomeAssistant, home: FakeHome
) -> None:
    home.set("person.a", "home")
    await thermostats(home)
    entry = await home.start(
        every_feature()
        | {key: {} for key in ("airing_reminder", "dry_air", "leaving_note")}
        | {"summer_hints": {}, "presence": ["person.a"], "outdoor_humidity": "sensor.outdoor_h"}
    )
    features = home.runtime()._features
    switches = {e.key for f in features for e in f.entities if e.platform is Platform.SWITCH}
    assert switches - KEPT == {"holiday", "on_our_way", "day_off_today", "day_off_tomorrow"}
    turned = {}
    for key in KEPT:
        entity = f"switch.cave_{key}"
        first = home.state(entity).state == "on"
        for on in (not first, first, not first):
            await press(hass, on, entity)
            assert home.state(entity).state == ("on" if on else "off"), key
        turned[entity] = home.state(entity).state
    assert set(turned.values()) == {"on", "off"}, "some are off until somebody turns them on"
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert {entity: home.state(entity).state for entity in turned} == turned


# --- which entities there are -------------------------------------------------------------------


async def test_an_entity_goes_when_the_file_no_longer_asks_for_it_and_comes_back(
    hass: HomeAssistant, home: FakeHome, declares: dict[str, Any]
) -> None:
    await thermostats(home)
    await home.start(every_feature())
    await home.reload(without_insights())
    assert hass.states.get(SWITCH) is None
    assert not registered(hass)
    assert home.state(OTHER).state == "off"
    await home.reload(every_feature())
    assert home.state(SWITCH).state == "off"
    await press(hass, True)
    assert home.state(SWITCH).state == "on"


async def test_an_entity_the_file_asks_for_no_more_after_a_restart_goes(
    hass: HomeAssistant, home: FakeHome, declares: dict[str, Any]
) -> None:
    await thermostats(home)
    entry = await home.start(every_feature())
    assert await hass.config_entries.async_unload(entry.entry_id)
    home.write_applied(without_insights())
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.settle()
    assert hass.states.get(SWITCH) is None
    assert not registered(hass)
    assert registered(hass, "home_probe_other")


async def test_when_it_cannot_be_said_what_the_file_asks_for_nothing_comes_or_goes(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    declares: dict[str, Any],
) -> None:
    """A removed entity is missing from every page and automation. The next good reload has it
    right, and until then it is told as any part that fails."""
    await thermostats(home)
    entry = await home.start(every_feature())
    declares["broken"].add("wanted")
    await home.reload(without_insights())
    assert home.state(SWITCH).state == "off"
    assert registered(hass)
    failing = "the probe: whether the file asks for switch.probe"
    assert home.runtime().diagnostics()["failing"] == {failing: "RuntimeError"}
    await home.advance(freezer, FAILING_TOLD + timedelta(minutes=2))
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_FEATURE_FAILING)
    assert issue is not None
    assert issue.translation_placeholders == {"parts": "- Insights"}, "by its own words"

    assert await hass.config_entries.async_unload(entry.entry_id)
    home.write_applied(every_feature())
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.settle()
    assert entry.state is ConfigEntryState.LOADED
    assert home.state(SWITCH).state == "unavailable", "Home Assistant's own word for it"
    assert registered(hass)
    assert home.state(OTHER).state == "off", "the others come"

    declares["broken"].clear()
    await home.reload(every_feature())
    assert home.state(SWITCH).state == "off"
    assert home.runtime().diagnostics()["failing"] == {}


async def test_the_homes_entities_stay_while_no_feature_can_be_set_up(
    hass: HomeAssistant, home: FakeHome, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The real ones: the file is asked for them and not the feature, so a mistake in one costs
    nobody the name or the page of an entity, on a reload or at a start."""

    def of_the_home() -> set[str]:
        entries = er.async_get(hass).entities.values()
        return {e.unique_id for e in entries if e.unique_id.startswith("home_")}

    def broken(*args: object) -> None:
        raise LookupError("a feature nothing foresaw")

    applied = every_feature() | {"days_off": {}, "presence": ["person.a"], "summer": {}}
    home.set("person.a", "home")
    await thermostats(home)
    entry = await home.start(applied)
    before = of_the_home()
    declared = {f"home_{e.key}" for f in home.runtime()._features for e in f.entities}
    assert len(before & declared) > 15
    for feature in home.runtime()._features:
        monkeypatch.setattr(type(feature), "configure", broken)
    await home.reload(applied)
    assert of_the_home() == before
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert home.runtime().window_reminder is None
    await home.reload(applied)
    assert of_the_home() == before


class SameKey(Probe):
    """A probe whose switch has the key of a sensor of the home."""

    shows = None
    entities = (DeclaredSwitch(key="open_windows", wanted=lambda c: c.insights is not None),)

    def is_on(self, key: str, now: datetime) -> bool:
        return True


async def test_an_entity_is_known_by_its_platform_and_its_key(
    hass: HomeAssistant, home: FakeHome, monkeypatch: pytest.MonkeyPatch
) -> None:
    adds(monkeypatch, SameKey)
    await thermostats(home)
    await home.start(every_feature())
    assert home.state("sensor.cave_open_windows").state == "0"
    assert home.state("switch.cave_open_windows").state == "on"
    await home.reload(without_insights())
    assert home.state("sensor.cave_open_windows").state == "0"
    assert not registered(hass, "home_open_windows")
    assert registered(hass, "home_open_windows", "sensor")
    windowless = every_feature()
    del windowless["rooms"][0]["windows"]
    windowless["window_reminder"] = {"guess": False}
    await home.reload(windowless)
    assert home.state("switch.cave_open_windows").state == "on"
    assert not registered(hass, "home_open_windows", "sensor")


class TwoPlatforms(Probe):
    """A probe with a sensor and a switch of one key, as the holiday has them. What the file asks
    for can be said of the switch, which comes after the sensor."""

    shows = None

    def __init__(self, host: Any, broken: set[str]) -> None:
        super().__init__(host, broken)
        self.entities = (
            DeclaredEntity(platform=Platform.SENSOR, key="probe", wanted=self._wanted),
            DeclaredSwitch(key="probe", wanted=lambda config: True),
        )

    def _wanted(self, config: HeatingConfig) -> bool:
        raise RuntimeError("a feature nothing foresaw")

    def is_on(self, key: str, now: datetime) -> bool:
        return True


async def test_what_works_for_one_entity_does_not_count_for_another_of_the_same_key(
    hass: HomeAssistant, home: FakeHome, monkeypatch: pytest.MonkeyPatch
) -> None:
    adds(monkeypatch, TwoPlatforms)
    await thermostats(home)
    await home.start(every_feature())
    assert home.state(SWITCH).state == "on"
    failing = "the probe: whether the file asks for sensor.probe"
    assert home.runtime().diagnostics()["failing"] == {failing: "RuntimeError"}


class Forgets(Probe):
    """A probe without a block, that does not say when its switch is wanted."""

    shows = None
    entities = (DeclaredSwitch(key="probe"),)


async def test_a_feature_without_a_block_has_to_say_when_its_entity_is_wanted(
    hass: HomeAssistant, home: FakeHome, monkeypatch: pytest.MonkeyPatch
) -> None:
    adds(monkeypatch, Forgets)
    await thermostats(home)
    await home.start(every_feature())
    assert hass.states.get(SWITCH) is None
    failing = "the probe: whether the file asks for it"
    assert home.runtime().diagnostics()["failing"] == {failing: "TypeError"}


class Late(_DeclaredSensor):
    _key = "late"
    _attr_native_value = 7


class Given(_DeclaredSensor):
    _key = "probe"
    _attr_native_value = 8


class NoClass(Probe):
    """A probe with a sensor that ``sensor.py`` has no class for, and after it one that has. It
    hears an entity while the file has ``insights``."""

    shows = None
    entities = (
        DeclaredEntity(platform=Platform.SENSOR, key="probe", wanted=lambda c: c.mould is not None),
        DeclaredEntity(platform=Platform.SENSOR, key="late", wanted=lambda c: c.mould is not None),
    )

    def hears(self) -> list[str]:
        return [] if self.host.config.insights is None else ["sensor.heard"]

    def read(self, entity_id: str, state: State | None, now: datetime, at_start: bool) -> None:
        self._call("read")

    def heard(self, entity_id: str, state: State | None, now: datetime) -> None:
        self._call("heard")


NOT_ADDED: Final = {"the probe: adding sensor.probe": "KeyError"}


@pytest.fixture
def no_class(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setitem(DECLARED_SENSORS, "late", Late)
    return adds(monkeypatch, NoClass)


async def test_an_entity_that_cannot_be_added_does_not_stop_a_reload(
    hass: HomeAssistant,
    home: FakeHome,
    no_class: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The new configuration is in effect by then: without the rest of the reload nothing would be
    heard, read or decided by it. The entity is tried again at the next reload."""
    without = without_insights()
    del without["mould"]
    await thermostats(home)
    await home.start(without)
    assert home.runtime().diagnostics()["failing"] == {}
    feature: NoClass = no_class["probe"]

    feature.calls.clear()
    await home.reload(every_feature())
    assert home.runtime().diagnostics()["failing"] == NOT_ADDED
    assert [call for call in feature.calls if call in ("read", EVALUATED)] == ["read", EVALUATED]
    hass.states.async_set("sensor.heard", "1")
    await home.settle()
    assert feature.calls.count("heard") == 1, "listened to"
    assert hass.states.get("sensor.cave_probe") is None
    assert home.state("sensor.cave_late").state == "7", "the others come"
    assert home.state(INSIGHT).state != "unavailable", "and what is added after them"

    monkeypatch.setitem(DECLARED_SENSORS, "probe", Given)
    await home.reload(every_feature())
    assert home.state("sensor.cave_probe").state == "8"
    assert home.state("sensor.cave_late").state == "7"
    assert home.runtime().diagnostics()["failing"] == {}


async def test_an_entity_that_cannot_be_added_does_not_stop_the_start(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    no_class: dict[str, Any],
) -> None:
    """What the platform registers after it is there too, so a reload still brings its entities.
    It is told as any part that fails, until the file asks for the entity no more."""
    await thermostats(home)
    await home.start(without_insights())
    assert home.runtime().diagnostics()["failing"] == NOT_ADDED
    assert home.state("sensor.cave_late").state == "7"
    assert hass.states.get(INSIGHT) is None
    await home.reload(every_feature())
    assert home.state(INSIGHT).state != "unavailable"
    assert home.runtime().diagnostics()["failing"] == NOT_ADDED, "tried again"
    await home.advance(freezer, FAILING_TOLD + timedelta(minutes=2))
    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_FEATURE_FAILING) is not None
    without = every_feature()
    del without["mould"]
    await home.reload(without)
    assert home.runtime().diagnostics()["failing"] == {}


class NoSwitch(Probe):
    """A probe with a switch that does not say what a switch has to."""

    shows = None
    entities = (DeclaredEntity(platform=Platform.SWITCH, key="probe", wanted=lambda c: True),)


async def test_a_switch_that_is_not_declared_as_one_is_told(
    hass: HomeAssistant, home: FakeHome, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Passed over in silence, nobody would know why it is missing."""
    adds(monkeypatch, NoSwitch)
    await thermostats(home)
    await home.start(every_feature())
    assert hass.states.get(SWITCH) is None
    assert home.runtime().diagnostics()["failing"] == {
        "the probe: adding switch.probe": "TypeError"
    }


async def test_a_declared_sensor_is_unavailable_when_it_is_no_longer_there(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await thermostats(home)
    await home.start(every_feature())
    runtime = home.runtime()
    known = (Platform.SENSOR, "open_windows")
    for there, state in ((False, "unavailable"), (True, "0")):
        (runtime.declared_added.add if there else runtime.declared_added.discard)(known)
        await press(hass, there, "switch.cave_mould_protection")
        assert home.state("sensor.cave_open_windows").state == state


#: What a platform makes a declared entity from, by its key.
CLASSES: Final[dict[Platform, tuple[str, Mapping[str, Any]]]] = {
    Platform.SENSOR: ("DECLARED_SENSORS", DECLARED_SENSORS),
    Platform.NUMBER: ("DECLARED_NUMBERS", DECLARED_NUMBERS),
    Platform.DATETIME: ("DECLARED_DATES", DECLARED_DATES),
    Platform.BUTTON: ("DECLARED_BUTTONS", DECLARED_BUTTONS),
}


def controllers_own(runtime: HeatingRuntime) -> dict[str, Any]:
    """The entries of the download that the controller writes: what it has without a feature. One
    that is None is the place a feature's own entry has kept."""
    features, runtime._features = runtime._features, []
    try:
        return runtime.diagnostics()
    finally:
        runtime._features = features


def faults(runtime: HeatingRuntime, features: list[Feature[Any]]) -> list[str]:
    """What the declarations of ``features`` lack in the home of ``runtime``."""
    found = []
    known: set[tuple[str, str]] = set()
    declared: list[tuple[str, bool, DeclaredEntity]] = [("home", False, e) for e in HOME_ENTITIES]
    own = controllers_own(runtime)
    stored = runtime._serialize()
    reported: set[str] = set()
    for feature in features:
        if not hasattr(feature, "shows"):
            found.append(f"{feature.name}: shows is missing")
        block = isinstance(feature, OptionalFeature)
        declared += [(feature.name, block, entity) for entity in feature.entities]
        if getattr(feature, "shows", None) is None:
            continue
        for name in feature.reports(stored):
            if own.get(name) is not None:  # without a value it is the place of a feature's part
                found.append(f"{feature.name}: {name} of the download is the controller's")
            if name in reported:
                found.append(f"{feature.name}: {name} is in the download twice")
            reported.add(name)
    for name, block, entity in declared:
        if entity.wanted is None and not block:
            found.append(f"{name}: nothing says when {entity.key} is wanted")
        if entity.platform not in runtime._declared_adders:
            found.append(f"{name}: nothing adds {entity.key} to {entity.platform}")
        if (classes := CLASSES.get(entity.platform)) is not None and entity.key not in classes[1]:
            found.append(f"{name}: {entity.key} has no class in {classes[0]}")
        if entity.platform is Platform.SWITCH and not isinstance(entity, DeclaredSwitch):
            found.append(f"{name}: {entity.key} is no DeclaredSwitch")
        if entity.key.startswith("home_"):
            found.append(f"{name}: home_ of {entity.key} is left out of its unique ID")
        if (entity.platform, entity.key) in known:
            found.append(f"{name}: {entity.platform}.{entity.key} is there twice")
        known.add((entity.platform, entity.key))
    return found


async def test_the_declarations_are_whole(hass: HomeAssistant, home: FakeHome) -> None:
    """Each feature says what the download has of it: without, nobody has thought of it."""
    await thermostats(home)
    await home.start(every_feature())
    assert faults(home.runtime(), home.runtime()._features) == []


async def test_a_declaration_that_lacks_something_is_seen(
    hass: HomeAssistant, home: FakeHome
) -> None:
    class Wrong(Probe):
        entities = (
            DeclaredSwitch(key="home_probe"),
            DeclaredEntity(platform=Platform.SWITCH, key="preheat", wanted=lambda config: True),
            DeclaredEntity(platform=Platform.SENSOR, key="open_windows", wanted=bool),
            DeclaredEntity(platform=Platform.SENSOR, key="probe", wanted=lambda config: True),
            DeclaredEntity(platform=Platform.NUMBER, key="probe", wanted=lambda config: True),
            DeclaredEntity(platform=Platform.SELECT, key="probe", wanted=lambda config: True),
        )

    class Reports(Probe):
        shows = frozenset()

        def reports(self, stored: Mapping[str, Any]) -> Mapping[str, Any]:
            return dict.fromkeys(("probe", "timing", "failing", "airing_reminder"))

    await thermostats(home)
    await home.start(every_feature())
    assert faults(home.runtime(), [Wrong(None, set())]) == [
        "the probe: shows is missing",
        "the probe: nothing says when home_probe is wanted",
        "the probe: home_ of home_probe is left out of its unique ID",
        "the probe: preheat is no DeclaredSwitch",
        "the probe: sensor.open_windows is there twice",
        "the probe: probe has no class in DECLARED_SENSORS",
        "the probe: probe has no class in DECLARED_NUMBERS",
        "the probe: nothing adds probe to select",
    ]
    of_the_controller = [
        f"the probe: {name} of the download is the controller's" for name in ("timing", "failing")
    ]
    twice = [
        line
        for name in ("timing", "failing")
        for line in (
            f"the probe: {name} of the download is the controller's",
            f"the probe: {name} is in the download twice",
        )
    ]
    reports = Reports(None, set())
    assert faults(home.runtime(), [reports]) == of_the_controller
    assert faults(home.runtime(), [reports, reports]) == [
        *of_the_controller,
        "the probe: probe is in the download twice",
        *twice,
        "the probe: airing_reminder is in the download twice",
    ]


# --- the download --------------------------------------------------------------------------------


async def test_a_key_that_is_not_named_is_left_out_of_the_download(
    hass: HomeAssistant, home: FakeHome, declares: dict[str, Any]
) -> None:
    await thermostats(home)
    entry = await home.start(every_feature())
    shown = await async_get_config_entry_diagnostics(hass, entry)
    assert shown["probe"] == {"on": False, "secret": REDACTED, "inner": {"new": 1}}
    assert home.runtime().diagnostics()["probe"]["secret"] == "away", "the state has it"


@pytest.mark.parametrize(
    ("entry", "shown"),
    [
        (None, None),
        (21.5, REDACTED),
        ("away", REDACTED),
        ([], REDACTED),
        ({}, {}),
        ({"on": None, "new": None}, {"on": None, "new": REDACTED}),
    ],
)
def test_what_the_download_has_of_an_entry(entry: Any, shown: Any) -> None:
    assert Declares(None, set()).download("probe", entry, HeatingConfig()) == shown
    assert LEFT_OUT == REDACTED


async def test_the_parts_of_the_download_keep_their_order(
    hass: HomeAssistant, home: FakeHome
) -> None:
    """They stand as before the features reported them, and those of a feature whose block the
    file lacks are there without a value. The days off alone are not there without theirs."""
    parts = [
        *("loaded", "started", "version", "stored_state_unreadable", "failing", "home"),
        *("occupied", "outdoor_temperature", "summer", "summer_day", "preheat"),
        *("window_reminder", "holiday", "on_our_way", "mould", "airing_reminder"),
        *("summer_hints", "leaving_note", "dry_air", "days_off", "limits", "timing", "rooms"),
    ]
    await thermostats(home)
    entry = await home.start(every_feature() | {"days_off": {}})
    assert list(await async_get_config_entry_diagnostics(hass, entry)) == parts
    without = every_feature()
    for block in ("preheat", "holiday", "mould", "window_reminder", "airing_reminder"):
        without.pop(block, None)
    await home.reload(without)
    parts.remove("days_off")
    assert list(await async_get_config_entry_diagnostics(hass, entry)) == parts


class Says(Declares):
    """It reports under two names and shows one as the file says."""

    def reports(self, stored: Mapping[str, Any]) -> Mapping[str, Any]:
        self._call("reports")
        return {"probe": stored["probe"], "probe_too": {"occupied": True, "away": 1}}

    def download(self, name: str, entry: Any, config: HeatingConfig) -> Any:
        self._call("download")
        if name != "probe_too":
            return entry
        return {
            "it was given": str(entry["occupied"]),
            "with insights": config.insights is not None,
        }


async def test_a_feature_says_itself_what_is_seen_after_what_nobody_may_see_is_out(
    hass: HomeAssistant, home: FakeHome, monkeypatch: pytest.MonkeyPatch
) -> None:
    says = adds(monkeypatch, Says)
    await thermostats(home)
    entry = await home.start(every_feature())
    shown = await async_get_config_entry_diagnostics(hass, entry)
    assert shown["probe"]["secret"] == "away", "it said so"
    assert shown["probe_too"] == {"it was given": REDACTED, "with insights": True}
    for broken, names in (("download", ("probe", "probe_too")), ("reports", ("probe",))):
        says["broken"].clear()
        says["broken"].add(broken)
        failed = await async_get_config_entry_diagnostics(hass, entry)
        for name in names:
            assert failed[name] == {"failed": "RuntimeError"}
        assert ("probe_too" in failed) == (broken == "download")
        assert failed["mould"] == shown["mould"], "the others are there"


class ShowsNothing(Declares):
    shows = None


class SaysNothing(Probe):
    """A feature somebody forgot to say it for."""


@pytest.mark.parametrize("kind", [ShowsNothing, SaysNothing])
async def test_a_feature_that_shows_nothing_is_not_in_the_download(
    hass: HomeAssistant, home: FakeHome, monkeypatch: pytest.MonkeyPatch, kind: type[Probe]
) -> None:
    adds(monkeypatch, kind)
    await thermostats(home)
    entry = await home.start(every_feature())
    assert "probe" not in await async_get_config_entry_diagnostics(hass, entry)
    assert "probe" not in home.runtime().diagnostics()


async def test_who_is_at_home_is_not_in_the_download(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The presence's keys are there and say nothing; no phone and no moment of a departure is
    anywhere, and the download reads the same with everybody at home and with nobody."""
    phones = ("device_tracker.first_phone", "device_tracker.second_phone")
    for phone in phones:
        home.set(phone, "home")
    await thermostats(home)
    entry = await home.start(every_feature() | {"presence": list(phones)})
    at_home = await async_get_config_entry_diagnostics(hass, entry)
    for phone in phones:
        home.set(phone, "not_home")
        await home.settle()
    state = home.runtime().diagnostics()
    assert state["home"]["nobody_home_since"] is not None
    assert state["home"]["presence"] == dict.fromkeys(phones, "not_home")
    away = await async_get_config_entry_diagnostics(hass, entry)
    assert away["home"]["presence"] == away["home"]["nobody_home_since"] == REDACTED
    assert away["occupied"] == REDACTED
    assert away == at_home
    shown = json.dumps(away, default=str)
    for found in (*phones, "not_home"):
        assert found not in shown, found


@pytest.mark.parametrize(
    ("broken", "fails"),
    [
        (PresenceReadings, "to_dict"),
        (PresenceFeature, "store_home"),
        (PresenceFeature, "read_home"),
        (PresenceFeature, "residents"),
    ],
    ids=lambda value: getattr(value, "__name__", value),
)
@pytest.mark.parametrize("before", ["home", "not_home"])
async def test_a_presence_that_fails_says_no_more_in_the_download(
    hass: HomeAssistant,
    home: FakeHome,
    monkeypatch: pytest.MonkeyPatch,
    broken: type[Any],
    fails: str,
    before: str,
) -> None:
    """Whoever was at home before it failed, and whoever is while it does."""
    phone = "device_tracker.first_phone"
    home.set(phone, before)
    await thermostats(home)
    entry = await home.start(every_feature() | {"presence": [phone]})
    whole = (await async_get_config_entry_diagnostics(hass, entry))["home"]

    def raises(*_args: Any) -> None:
        raise RuntimeError(phone)

    monkeypatch.setattr(broken, fails, raises)
    for now in ("not_home", "home"):
        home.set(phone, now)
        await home.settle()
        shown = await async_get_config_entry_diagnostics(hass, entry)
        assert shown["home"] == whole
        assert whole["presence"] == whole["nobody_home_since"] == REDACTED
        assert shown["occupied"] == REDACTED
        assert shown["failing"]
        assert (phone in json.dumps(shown), "not_home" in json.dumps(shown)) == (False, False)


# --- sending -------------------------------------------------------------------------------------


NOTE: Final = Message(
    "probe",
    say("window_title"),
    say("clock_step"),
    buttons=(Button("A", say("window_title")), Button("URI", say("window_title"), "/x")),
)


@pytest.fixture
def told(hass: HomeAssistant) -> list[tuple[str, dict[str, Any]]]:
    """What the two scripts and the writing of the state file did, in order."""
    found: list[tuple[str, dict[str, Any]]] = []

    async def script(call: ServiceCall) -> None:
        found.append((call.service, dict(call.data)))

    for name in ("cave_notify", "cave_notify_clear"):
        hass.services.async_register("script", name, script)
    return found


def watch_the_store(runtime: Any, told: list[Any], monkeypatch: pytest.MonkeyPatch) -> None:
    save = runtime._store.async_save

    async def saved(data: dict[str, Any]) -> None:
        await save(data)
        told.append(("saved", {}))

    monkeypatch.setattr(runtime._store, "async_save", saved)


async def test_a_message_goes_once_to_each_recipient_after_the_state_file(
    hass: HomeAssistant, home: FakeHome, told: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    await thermostats(home)
    await home.start(every_feature())
    runtime = home.runtime()
    watch_the_store(runtime, told, monkeypatch)
    told.clear()
    runtime.send(NOTE, ("notify.a", "notify.b"), later=True)
    await home.settle()
    fields = {
        "title": "Window open",
        "message": text("clock_step", "en"),
        "notification_id": "cave_heating_probe",
        "tag": "cave_heating_probe",
        "later": True,
        "actions": [
            {"action": "A", "title": "Window open"},
            {"action": "URI", "title": "Window open", "uri": "/x"},
        ],
    }
    assert told == [
        ("saved", {}),
        ("cave_notify", fields | {"notify_service": "notify.a"}),
        ("cave_notify", fields | {"notify_service": "notify.b"}),
    ]
    told.clear()
    runtime.send(NOTE, stored=False)
    await home.settle()
    del fields["later"]
    assert told == [("cave_notify", fields)], "without a recipient as every other, and no writing"


async def test_a_message_that_is_no_longer_true_does_not_go(
    hass: HomeAssistant, home: FakeHome, told: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """It is asked after the state file is written: what ends meanwhile is not told."""
    await thermostats(home)
    await home.start(every_feature())
    watch_the_store(home.runtime(), told, monkeypatch)
    told.clear()
    asked: list[Any] = []

    def still() -> bool:
        asked.append(list(told))
        return False

    home.runtime().send(NOTE, still=still)
    await home.settle()
    assert asked == [[("saved", {})]]
    assert told == [("saved", {})]


async def test_a_message_without_a_text_sends_nothing_and_clear_takes_one_back(
    hass: HomeAssistant, home: FakeHome, told: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    await thermostats(home)
    await home.start(every_feature())
    watch_the_store(home.runtime(), told, monkeypatch)
    told.clear()
    for stored in (True, False):
        home.runtime().send(Message("probe", say("window_title"), None), stored=stored)
    await home.settle()
    assert told == []
    home.runtime().clear("probe", ("notify.a", "notify.b"))
    home.runtime().clear("probe")
    await home.settle()
    ids = {"notification_id": "cave_heating_probe", "tag": "cave_heating_probe"}
    assert told == [
        ("cave_notify_clear", ids | {"notify_service": "notify.a"}),
        ("cave_notify_clear", ids | {"notify_service": "notify.b"}),
        ("cave_notify_clear", ids),
    ]


async def test_a_message_goes_also_when_the_state_file_cannot_be_written(
    hass: HomeAssistant,
    home: FakeHome,
    told: list[Any],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def fails(_data: Any) -> None:
        raise OSError("no space")

    await thermostats(home)
    await home.start(every_feature())
    told.clear()
    monkeypatch.setattr(home.runtime()._store, "async_save", fails)
    with caplog.at_level(logging.ERROR):
        home.runtime().send(NOTE)
        await home.settle()
    assert [name for name, _ in told] == ["cave_notify"]
    assert "The state file could not be written before a message" in caplog.text
    caplog.clear()


async def test_a_notification_that_the_ui_does_not_remove_is_told(
    hass: HomeAssistant, home: FakeHome, caplog: pytest.LogCaptureFixture
) -> None:
    """``dismiss`` waits for the UI: else Home Assistant alone would hear of the error."""

    async def fails(_call: ServiceCall) -> None:
        raise HomeAssistantError("no")

    await thermostats(home)
    await home.start(every_feature())
    hass.services.async_register("persistent_notification", "dismiss", fails)
    caplog.clear()
    home.runtime().dismiss("probe")
    await home.settle()
    assert "A notification could not be removed (HomeAssistantError)" in caplog.messages
    caplog.clear()


# --- the log -------------------------------------------------------------------------------------

#: The id of a message that would say who is at home, and its words, which an error can repeat.
SECRET: Final = "nobody_home"
SECRETS: Final = Message(SECRET, say("window_title"), say("clock_step"), markdown=say("clock_step"))
PLAIN: Final = Message(SECRET, say("window_title"), say("clock_step"))
GONE: Final = Message(SECRET, say("window_title"), None)

WAYS: Final[dict[str, Callable[[Any], None]]] = {
    "send": lambda r: r.send(SECRETS, ("notify.a",)),
    "send without the state file": lambda r: r.send(SECRETS, stored=False),
    "send without a markdown text": lambda r: r.send(PLAIN),
    "send while it is true": lambda r: r.send(PLAIN, still=lambda: True),
    "send_reminder": lambda r: r.send_reminder(PLAIN),
    "send_mould": lambda r: r.send_mould(PLAIN),
    "notify": lambda r: r.notify(Notification(SECRET, say("window_title"), say("clock_step"))),
}
BACK: Final[dict[str, Callable[[Any], None]]] = {
    "clear": lambda r: r.clear(SECRET, ("notify.a",)),
    "clear without a recipient": lambda r: r.clear(SECRET),
    "send_reminder, removed from the UI": lambda r: r.send_reminder(GONE),
    "send_mould, removed": lambda r: r.send_mould(GONE),
    "dismiss": lambda r: r.dismiss(SECRET),
}


async def test_neither_the_log_nor_a_tasks_name_says_which_message_it_is(
    hass: HomeAssistant,
    home: FakeHome,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    told: list[Any],
) -> None:
    """Whatever fails, and whoever sends: the lines and the names are the same for all, so that
    no list of the ones to hold back can be forgotten. An error's words can repeat the message."""
    await thermostats(home)
    await home.start(every_feature())
    runtime = home.runtime()
    names: list[str] = []
    create, call = ConfigEntry.async_create_task, ServiceRegistry.async_call

    def named(self: Any, hass: Any, target: Any, name: str | None = None, **more: Any) -> Any:
        names.append(str(name))
        return create(self, hass, target, name, **more)

    async def fails(self: Any, domain: str, service: str, data: Any, **more: Any) -> Any:
        if domain in ("script", "persistent_notification"):
            raise HomeAssistantError(f"cannot do {data}")
        return await call(self, domain, service, data, **more)

    async def unwritten(_data: Any) -> None:
        raise OSError("no space")

    monkeypatch.setattr(ConfigEntry, "async_create_task", named)
    monkeypatch.setattr(ServiceRegistry, "async_call", fails)
    monkeypatch.setattr(runtime._store, "async_save", unwritten)
    caplog.set_level(logging.DEBUG, "custom_components.cave_heating")

    async def said(way: Callable[[Any], None]) -> tuple[set[str], set[str]]:
        caplog.clear()
        names.clear()
        way(runtime)
        await home.settle()
        return set(caplog.messages), set(names)

    failed = "script.cave_notify failed (HomeAssistantError); notifying in the UI only"
    shown = {failed, "A notification could not be shown (HomeAssistantError)"}
    unsaved = "The state file could not be written before a message"
    for way, send in WAYS.items():
        lines, tasks = await said(send)
        first = way in ("send", "send without a markdown text", "send while it is true")
        assert lines == shown | ({unsaved} if first else set()), way
        assert tasks == {"cave_heating notify"} | ({"cave_heating message"} if first else set())
    monkeypatch.setattr(runtime.window_reminder, "press", lambda _action, _now: True)
    lines, tasks = await said(
        lambda r: r.hass.bus.async_fire(PHONE_ACTION_EVENT, {"action": f"CAVE_HEATING_{SECRET}"})
    )
    assert (lines, tasks) == ({"A button of a notification was pressed on the phone"}, set())
    runtime._tagged.discard(SECRET)
    for way, take in BACK.items():
        lines, tasks = await said(take)
        by_script = way in ("clear", "clear without a recipient")
        gone = "script.cave_notify_clear failed (HomeAssistantError); removing it from the UI only"
        assert lines == {"A notification could not be removed (HomeAssistantError)"} | (
            {gone} if by_script else set()
        ), way
        assert tasks == {"cave_heating clear" if by_script else "cave_heating dismiss"}, way
    caplog.clear()


# --- a new feature --------------------------------------------------------------------------------


class Draught:
    """The figures of :class:`DraughtFeature`: its switch and what nobody may see."""

    def __init__(self) -> None:
        self.on = False
        self.seen_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"switch": self.on, "seen_at": self.seen_at}


class DraughtFeature(OptionalFeature[Draught, InsightsConfig]):
    """A made-up feature as the README's "Adding a feature" says it: all of it is in here."""

    name = "the draught hint"
    key = "draught"
    entities = (DeclaredSwitch(key="draught", unrecorded=frozenset({"presses"})),)
    shows = frozenset({"switch"})
    words = "failing_dry_air"
    host: HeatingRuntime
    broken = False
    presses = 0

    def block(self, config: HeatingConfig) -> InsightsConfig | None:
        return config.insights

    def create(self, block: InsightsConfig, config: HeatingConfig, now: datetime) -> Draught:
        return Draught()

    def restore_into(self, instance: Draught, stored: Mapping[str, Any], now: datetime) -> None:
        instance.on, instance.seen_at = stored["switch"] is True, str(stored["seen_at"])

    def reconfigure(
        self, instance: Draught, block: InsightsConfig, config: HeatingConfig, now: datetime
    ) -> None:
        """Nothing of the block matters to it."""

    def is_on(self, key: str, now: datetime) -> bool:
        return self.instance is not None and self.instance.on

    def attributes(self, key: str, now: datetime) -> Mapping[str, Any]:
        return {"seen": self.instance is not None and bool(self.instance.seen_at)} | {
            "presses": self.presses
        }

    def turn(self, key: str, on: bool, now: datetime) -> None:
        if self.instance is None:
            return
        self.presses += 1
        self.instance.on = on
        if on:
            self.host.send(Message("draught_secret", say("window_title"), say("clock_step")))

    def before_rooms(self, now: datetime, away: bool) -> None:
        if self.broken:
            raise RuntimeError("a feature nothing foresaw")


async def test_a_new_feature_costs_its_line_in_the_list_and_nothing_else(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    told: list[tuple[str, dict[str, Any]]],
) -> None:
    """The class stands in the place of another one in the controller's list, which makes it with
    its part of the state file. No other line of the integration knows it."""
    monkeypatch.setattr("custom_components.cave_heating.runtime.DryAirFeature", DraughtFeature)
    caplog.set_level(logging.DEBUG, "custom_components.cave_heating")
    names: list[str] = []
    create = ConfigEntry.async_create_task

    def named(self: Any, hass: Any, target: Any, name: str | None = None, **more: Any) -> Any:
        names.append(str(name))
        return create(self, hass, target, name, **more)

    monkeypatch.setattr(ConfigEntry, "async_create_task", named)
    hass_storage[STORAGE_KEY] = state_file(draught={"switch": True, "seen_at": "2030-01-08"})
    await thermostats(home)
    entry = await home.start(every_feature())
    controller = home.runtime()
    (feature,) = (found for found in controller._features if isinstance(found, DraughtFeature))
    assert faults(controller, controller._features) == []

    # The switch goes on from the stored part, is pressed, and one attribute is not recorded.
    state = home.state("switch.cave_draught")
    assert (state.state, state.attributes["seen"], state.attributes["presses"]) == ("on", True, 0)
    assert state.state_info is not None
    assert "presses" in state.state_info["unrecorded_attributes"]
    assert "seen" not in state.state_info["unrecorded_attributes"]
    for on in (False, True):
        await press(hass, on, "switch.cave_draught")
        assert home.state("switch.cave_draught").state == ("on" if on else "off")

    # The message went once, and only it has its id.
    await home.settle()
    assert [(service, call["notification_id"]) for service, call in told] == [
        ("cave_notify", "cave_heating_draught_secret")
    ]
    assert hass_storage[STORAGE_KEY]["data"]["draught"] == {"switch": True, "seen_at": "2030-01-08"}
    assert "cave_heating message" in names
    for line in (*caplog.messages, *names):
        assert "secret" not in line
    shown = await async_get_config_entry_diagnostics(hass, entry)
    assert shown["draught"] == {"switch": True, "seen_at": REDACTED}

    # What keeps failing is told in its words, and leaves with it.
    feature.broken = True
    await press(hass, False, "switch.cave_draught")
    await home.advance(freezer, FAILING_TOLD)
    await press(hass, False, "switch.cave_draught")
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_FEATURE_FAILING)
    assert issue is not None
    assert (issue.translation_placeholders or {})["parts"] == f"- {text('failing_dry_air', 'en')}"
    feature.broken = False
    await press(hass, False, "switch.cave_draught")
    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_FEATURE_FAILING) is None

    # The reload that drops the block takes the switch and the part out.
    await home.reload(without_insights())
    assert hass.states.get("switch.cave_draught") is None
    assert not registered(hass, "home_draught")
    assert (await async_get_config_entry_diagnostics(hass, entry))["draught"] is None
    assert "draught" not in controller._serialize()
