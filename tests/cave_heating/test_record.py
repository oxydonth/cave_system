"""The record of a played home (work package 118): what must not change while the wiring of the
features moves.

A home with every block of ``heating.yaml`` (``record_home.py``) is played for six days, and what
it did is compared with the files in ``record/`` (``record_files.py`` says how to read them)::

    days.txt       what people and things did, in order, and what followed: each command to a
                   thermostat, message, refusal and writing of a state file
    entities.txt   every registry entry of the integration
    states.txt     every state and attribute, and the repair notices
    stored.txt     what the state files hold
    download.txt   the controller's state, and what of it the diagnostics download leaves out;
                   what stored.txt has as well only by name
    order.txt      which feature the controller asks what, and in which order, also after each
                   press of a switch, a number or a button
    wanted.txt     which entities each block of the file brings
    unmade.txt     what the home's entities say when no feature can be made
    guard.txt      what fails with a feature, and what the owner is told of it
    one_room.txt   the same of a home with one room and no block

After a change that is meant, write them anew and read the diff::

    UPDATE_GOLDEN=1 uv run pytest tests/cave_heating/test_record.py

Not recorded, since work package 118 changes them: the log, the names of tasks, and the order in
which the entities of one evaluation are written.
"""

from __future__ import annotations

import asyncio
import difflib
import logging
import os
import re
from collections.abc import Collection, Iterator, Mapping
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any, Final
from unittest.mock import Mock

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CoreState, HomeAssistant, ServiceCall
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir

from custom_components.cave_heating import schema
from custom_components.cave_heating.clock_step import ClockStep
from custom_components.cave_heating.const import DOMAIN
from custom_components.cave_heating.language import SETTING
from custom_components.cave_heating.runtime import ISSUE_FEATURE_FAILING, HeatingRuntime
from tests.cave_heating.fakes import FakeHome, config, room
from tests.cave_heating.record_files import EVALUATION, Hooks, Record, for_rooms, wrapped
from tests.cave_heating.record_home import (
    BATH_WINDOW,
    BLOCKS,
    DEN_WINDOW,
    GUEST,
    HEATED,
    HOLIDAYS,
    HOUR,
    IRON,
    MIN,
    NEEDS,
    PHONE_A,
    PHONE_B,
    STUDY_WINDOW,
    PlayedHome,
    at,
    full,
    leave_nothing_to_chance,
    only,
    without_blocks,
)

FILES: Final = Path(__file__).parent / "record"


@pytest.fixture
def expected_lingering_timers() -> bool:
    """Schedule helpers and calendars keep a timer for their next change."""
    return True


@pytest.fixture
async def played(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> PlayedHome:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(at(1, 6, "23:00"))
    leave_nothing_to_chance(hass, monkeypatch)

    async def nothing(_call: ServiceCall) -> None:
        """The record hears the call itself."""

    hass.services.async_register("script", "cave_notify", nothing)
    hass.services.async_register("script", "cave_notify_clear", nothing)
    record = Record(hass, hass_storage)
    record.watch_the_state_files(monkeypatch)
    return PlayedHome(hass, home, freezer, hass_storage, record)


SWITCHES: Final = (
    "airing_reminder",
    "dry_air",
    "holiday_warmup",
    "leaving_note",
    "mould_protection",
    "preheat",
    "summer_hints",
    "window_reminder",
)


#: What a person can press that a block of the file brings.
HELD: Final = (
    *(f"switch.cave_{name}" for name in SWITCHES),
    "switch.cave_day_off_today",
    "switch.cave_day_off_tomorrow",
    "switch.cave_holiday",
    "switch.cave_on_our_way",
    "datetime.cave_holiday_start",
    "datetime.cave_holiday_end",
    "button.cave_end_holiday",
    "number.cave_holiday_temperature",
    "number.cave_holiday_warmup_lead",
    "number.cave_mould_protection_temperature",
)


async def the_days(play: PlayedHome) -> None:
    """A cold January week, and after a restart the heat of July: the seasons follow each other in
    days, so that nothing of the first is forgotten in the second."""
    await play.furnish()
    play.humidity |= {"den": "30", "kitchen": "72", "cellar": "85"}
    await play.start(full())
    await play.note("started, on a Sunday night", kept=True)
    await windows_on_a_cold_monday(play)
    await what_the_switches_do(play)
    await out_and_on_our_way(play)
    await a_guest(play)
    await a_holiday(play)
    await the_file_changes(play)
    await a_hot_day(play)


async def windows_on_a_cold_monday(play: PlayedHome) -> None:
    await play.until(at(1, 7, "05:30"))
    await play.note("Monday, the pre-heat runs", download=True)
    await play.reload("with the guess from the room sensors", full(guess=True))
    await play.until(at(1, 7, "08:05"))
    await play.note("Monday morning's messages")
    await play.window("den", DEN_WINDOW, opened=True)
    await play.window("study", STUDY_WINDOW, opened=True)
    await play.window("bath", BATH_WINDOW, opened=True)
    await play.window("kitchen", None, opened=True)
    await play.pause(25)
    await play.phone_button("Remind me in 15 min")
    await play.until(at(1, 7, "09:30"))
    await play.note("windows left open, reminded of and guessed")
    await play.phone_button("Stop reminding")
    await play.window("den", DEN_WINDOW, opened=False)
    await play.window("study", STUDY_WINDOW, opened=False)
    await play.window("bath", BATH_WINDOW, opened=False)
    await play.window("kitchen", None, opened=False)
    await play.until(at(1, 7, "10:30"))


async def what_the_switches_do(play: PlayedHome) -> None:
    for name in SWITCHES:
        await play.flip(f"switch.cave_{name}")
    await play.pause(1)
    await play.note("every switch turned the other way", kept=True)
    for name in SWITCHES:
        await play.flip(f"switch.cave_{name}")
    await play.press("climate.cave_den", "set_temperature", temperature=22.0)
    await play.press("climate.cave_den", "set_preset_mode", preset_mode="boost")
    await play.press("button.cave_den_resume_schedule", "press")
    await play.press("climate.cave_study", "set_hvac_mode", hvac_mode="off")
    await play.press("climate.cave_study", "set_temperature", temperature=20.0)
    await play.press("climate.cave_study", "set_hvac_mode", hvac_mode="heat")
    await play.press("number.cave_kitchen_eco_temperature", "set_value", value=16.5)
    await play.press("button.cave_study_radiator_reset", "press")
    play.registry_name("switch.cave_dry_air", "Humidifier")
    play.registry_name("climate.cave_den", "Our den")
    play.thermostats["hall"].turn_dial(23.0)
    await play.until(at(1, 7, "11:00"))
    await play.note("pressed and turned")
    await play.reload("without the guess", full())
    await play.note("a reload that changes one line")


async def out_and_on_our_way(play: PlayedHome) -> None:
    await play.until(at(1, 7, "16:30"))
    await play.press("switch.cave_on_our_way", "turn_on")
    await play.window("den", DEN_WINDOW, opened=True)
    await play.set(IRON, to="on")
    await play.set(PHONE_A, PHONE_B, to="not_home")
    await play.until(at(1, 7, "17:00"))
    await play.note("everybody is out, and something was left on", download=True)
    await play.set(IRON, to="off")
    await play.window("den", DEN_WINDOW, opened=False)
    await play.press("switch.cave_on_our_way", "turn_on")
    await play.until(at(1, 7, "17:30"))
    await play.note("on our way", kept=True)
    await play.set(PHONE_B, to="home")
    await play.pause(1)
    await play.note("somebody is home")
    await play.set(PHONE_A, to="home")


async def a_guest(play: PlayedHome) -> None:
    await play.until(at(1, 7, "18:00"))
    await play.new_phone("02:00:00:aa:bb:01", "Zebulons-phone")
    await play.until(at(1, 7, "18:15"))
    await play.press("switch.cave_day_off_tomorrow", "turn_on")
    await play.note("a new phone, and the question")
    await play.set(GUEST, to="on")
    await play.flip("switch.cave_day_off_today")
    await play.flip("switch.cave_day_off_today")
    await play.press("select.cave_home_mode", "select_option", option="away")
    await play.press("switch.cave_on_our_way", "turn_on")
    await play.press("switch.cave_mould_protection", "turn_on")
    await play.press("number.cave_mould_protection_temperature", "set_value", value=17.0)
    await play.set(PHONE_A, PHONE_B, to="not_home")
    await play.until(at(1, 8, "08:30"))
    await play.note("a guest alone, on a public holiday", kept=True)
    await play.until(at(1, 8, "18:30"))
    await play.note("the guest is still here", kept=True)
    await play.set(GUEST, to="off")
    await play.set(PHONE_A, PHONE_B, to="home")
    await play.press("select.cave_home_mode", "select_option", option="off")
    await play.press("switch.cave_on_our_way", "turn_on")
    await play.press("select.cave_home_mode", "select_option", option="away")
    await play.pause(1)
    await play.note("the home mode away")
    await play.press("select.cave_home_mode", "select_option", option="auto")


async def a_holiday(play: PlayedHome) -> None:
    start, end = "datetime.cave_holiday_start", "datetime.cave_holiday_end"
    await play.until(at(1, 9, "08:30"))
    await play.press("switch.cave_holiday", "turn_on")
    await play.press("button.cave_end_holiday", "press")
    await play.press(end, "set_value", datetime=at(1, 8, "12:00"))
    await play.press(start, "set_value", datetime=at(1, 9, "10:00"))
    await play.press("switch.cave_holiday", "turn_on")
    await play.press(end, "set_value", datetime=at(1, 9, "21:00"))
    await play.press("switch.cave_holiday", "turn_on")
    await play.press("number.cave_holiday_temperature", "set_value", value=12.0)
    await play.press("number.cave_holiday_warmup_lead", "set_value", value=6)
    play.event(HOLIDAYS, at(1, 20, "12:00"), at(1, 22, "12:00"), "Holiday in the mountains")
    await play.note("a holiday is planned, and the air is dry")
    await play.set(PHONE_A, PHONE_B, to="not_home")
    await play.until(at(1, 9, "12:00"))
    await play.press("switch.cave_on_our_way", "turn_on")
    await play.press("switch.cave_on_our_way", "turn_off")
    await play.note("the holiday", download=True)
    await play.until(at(1, 9, "17:00"))
    await play.note("the warm-up before the return")
    await play.set(PHONE_A, PHONE_B, to="home")
    await play.until(at(1, 9, "21:30"))
    await play.note("home again")


async def the_file_changes(play: PlayedHome) -> None:
    held = play.held(*HELD)
    await play.window("den", DEN_WINDOW, opened=True)
    await play.until(at(1, 9, "22:00"))
    await play.note("messages stand", download=True)
    await play.reload("every block is taken out", without_blocks())
    await play.pause(2)
    await play.note("without the blocks", kept=True)
    await play.press_held(held)
    await play.reload("every block is back", full())
    await play.pause(2)
    await play.note("with the blocks again", kept=True)


async def a_hot_day(play: PlayedHome) -> None:
    play.open.clear()
    play.home.set(DEN_WINDOW, "off")
    play.outdoor = ("29.0", "60")
    play.temperature |= {"den": 26.0, "kitchen": 26.5, "study": 27.0, "hall": 25.0, "cellar": 17.0}
    await play.restart(at(1, 10, "08:00"), language="Deutsch")
    await play.until(at(1, 11, "00:30"))
    await play.note("a hot day, after a restart, in German", kept=True)
    await play.until(at(1, 11, "18:00"))
    play.outdoor = ("19.0", "80")
    await play.until(at(1, 11, "20:00"))
    await play.note("a cool evening", download=True)


# --- The tests ------------------------------------------------------------------------------------


def compared(files: Mapping[str, list[str]]) -> None:
    """Each file of the record against what was played now, or written anew (``UPDATE_GOLDEN``)."""
    differences: list[str] = []
    for name, lines in files.items():
        path = FILES / f"{name}.txt"
        if os.environ.get("UPDATE_GOLDEN"):
            path.parent.mkdir(exist_ok=True)
            path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")
            continue
        kept = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        now = "\n".join(lines).strip().splitlines()
        diff = [
            line if len(line) < 300 else f"{line[:300]} ..."
            for line in difflib.unified_diff(
                kept, now, f"record/{name}.txt", "now", lineterm="", n=1
            )
        ]
        differences += diff[:80] + ([f"... {len(diff) - 80} more"] if len(diff) > 80 else [])
    if differences:
        said = "The played home is not as recorded (written anew with UPDATE_GOLDEN=1):"
        pytest.fail("\n".join([said, *differences]), pytrace=False)


#: The tasks a config entry starts, by their names. None says which message it is about.
TASKS: Final = re.compile(
    r"cave_heating (message|notify|clear|dismiss|forecast|holiday calendar"
    r"|calendar of the public holidays|(command|reads the week of) [a-z_]+\.[a-z_0-9]+"
    r"|[a-z_]+\.(set_value|turn_on|turn_off|select_option|press))"
)


async def test_the_days(
    played: PlayedHome, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The record; and in all of it neither the log nor a task's name has the id of one of the
    messages or of a button of one."""
    names: set[str] = set()
    create = ConfigEntry.async_create_task

    def named(self: Any, hass: Any, target: Any, name: str | None = None, **more: Any) -> Any:
        if self.domain == DOMAIN and not str(name).startswith("EntityPlatform "):  # HA's own
            names.add(str(name))
        return create(self, hass, target, name, **more)

    monkeypatch.setattr(ConfigEntry, "async_create_task", named)
    caplog.set_level(logging.DEBUG, "custom_components.cave_heating")
    await the_days(played)
    record = played.record
    days = "\n".join(record.days)
    ids = set(re.findall(r"notification_id=(\S+)|action=(CAVE_HEATING_\w+)", days))
    ids = {found for pair in ids for found in pair if found}
    assert len(ids) > 15, "the messages of the days"
    lines = [
        r.getMessage()
        for r in caplog.records
        if r.name.startswith("custom_components.cave_heating")
    ]
    assert "A button of a notification was pressed on the phone" in lines
    assert not [line for line in lines if any(found in line for found in ids)]
    assert {name for name in names if not TASKS.fullmatch(name)} == set()
    compared(
        {
            "days": record.days,
            "entities": record.entities.text(),
            "states": record.states.text(),
            "stored": record.stored.text(),
            "download": record.download.text(),
        }
    )


async def test_a_home_with_one_room_has_nothing_of_the_features(played: PlayedHome) -> None:
    await played.furnish()
    played.storage.clear()
    await played.start(config(room("den", "climate.den_trv")))
    await played.until(at(1, 7, "09:00"))
    await played.note("one room, and no block", download=True)
    record = played.record
    tables = {"entities": record.entities, "states": record.states, "stored": record.stored}
    tables["download"] = record.download
    parts = [
        line for name, table in tables.items() for line in ["", f"=== {name} ===", *table.text()]
    ]
    compared({"one_room": [*record.days, *parts]})


async def test_the_order_of_the_hooks(
    played: PlayedHome, monkeypatch: pytest.MonkeyPatch, freezer: FrozenDateTimeFactory
) -> None:
    """What the controller asks the features, and in which order, whatever happens."""
    watched: list[Hooks] = []
    make = HeatingRuntime.__init__

    def made(self: HeatingRuntime, *args: Any, **kwargs: Any) -> None:
        make(self, *args, **kwargs)
        watched.append(Hooks(self))

    monkeypatch.setattr(HeatingRuntime, "__init__", made)
    lines: list[str] = []

    def tell(what: str) -> None:
        lines.extend(["", what, *watched[0].told()])

    await played.furnish()
    played.hass.set_state(CoreState.starting)
    await played.home.start(full())
    (hooks,) = watched
    names = [f"  {number} {name}" for number, name in enumerate(hooks.features, 1)]
    lines += ["the features", *names]
    tell("the start")
    await played.has_started()
    tell("Home Assistant has started")
    await played.pause(10)
    hooks.told()
    await played.set("sensor.den_temperature", to="17.0")
    tell("a room's sensor reports")
    await played.set(DEN_WINDOW, to="on")
    tell("a window is opened")
    played.thermostats["hall"].turn_dial(23.0)
    await played.home.settle()
    tell("a dial is turned")
    await played.home.advance(freezer, timedelta(seconds=45))
    tell("the turn has settled")
    played.home.runtime().clock_stepped(ClockStep(played.home.now(), HOUR, 5 * MIN))
    await played.home.settle()
    tell("the clock was set back")
    lines += ["", "what is asked after each press", *await presses(played, hooks)]
    await played.home.reload(full())
    tell("a reload")
    entry = played.hass.config_entries.async_entries(DOMAIN)[0]
    assert await played.hass.config_entries.async_unload(entry.entry_id)
    tell("the stop")
    compared({"order": lines})


def _beside(hass: HomeAssistant, bare: Collection[str] = ()) -> list[str]:
    """The integration's registry entries by name, without those of ``bare``."""
    entries = er.async_get(hass).entities.values()
    return sorted({e.entity_id for e in entries if e.platform == DOMAIN} - set(bare))


async def test_what_each_block_brings(played: PlayedHome) -> None:
    """The entities a file with one block has, beside those the rooms have without any."""
    await played.furnish()
    await played.home.start(without_blocks())
    bare = _beside(played.hass)
    lines = ["what a file has with one block, beside what the rooms have without any", ""]
    for block in BLOCKS:
        await played.home.reload(only(block))
        needs = f" (with {', '.join(NEEDS[block])})" if block in NEEDS else ""
        brought = for_rooms(_beside(played.hass, bare)) or ["nothing"]
        lines += wrapped(f"{block}{needs}: ", brought, ",")
    await played.home.reload(only("presence", follow=False))
    brought = for_rooms(_beside(played.hass, bare)) or ["nothing"]
    lines += wrapped("presence, and no room follows it: ", brought, ",")
    compared({"wanted": lines})


async def test_features_that_cannot_be_made(
    played: PlayedHome, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What the home's entities say while the file has every block and no feature can be made. They
    keep their registry entries, also over a reload, since the file is asked for them and not the
    feature; the sensors of the rooms that go are today's behaviour."""
    await played.furnish()
    await played.home.start(without_blocks())
    bare = _beside(played.hass)
    await played.home.reload(full())
    every, runtime = _beside(played.hass), played.home.runtime()
    entry = played.hass.config_entries.async_entries(DOMAIN)[0]
    assert await played.hass.config_entries.async_unload(entry.entry_id)
    for feature in runtime._features:
        monkeypatch.setattr(type(feature), "configure", Mock(side_effect=LookupError("made")))
    assert await played.hass.config_entries.async_setup(entry.entry_id)
    await played.home.reload(full())
    kept = _beside(played.hass)
    assert set(HELD) <= set(kept)
    there = [f.name for f in played.home.runtime()._features if f.instance is not None]
    lines = wrapped("made all the same: ", there, ",")
    lines += wrapped("gone: ", for_rooms(e for e in every if e not in kept), ",")
    states: dict[str, list[str]] = {}
    for entity in _beside(played.hass, bare):
        states.setdefault(played.home.state(entity).state, []).append(entity)
    for state, entities in sorted(states.items()):
        lines += wrapped(f"{state}: ", for_rooms(entities), ",")
    compared({"unmade": lines})


async def presses(play: PlayedHome, hooks: Hooks) -> list[str]:
    """What the controller asks after each press, a line for each entity. The next press would
    hide an evaluation that is missing, so each is asked about by itself."""
    outcomes: dict[str, list[str]] = {}

    async def press(entity: str, service: str, **data: Any) -> None:
        hooks.told()
        refused = await play.press(entity, service, **data)
        outcomes.setdefault(entity, []).append(
            f"{service}{f' ({refused})' if refused else ''} -> {asked()}"
        )

    def asked() -> str:
        """An evaluation is often followed by one for what a thermostat reports back."""
        said = "; ".join(line.strip() for line in hooks.told()) or "nothing"
        return said.replace(EVALUATION.strip(), "evaluated")

    await play.pause(25)
    hooks.told()
    await play.phone_button("Remind me in 15 min")
    outcomes["the phone's button"] = [f"Remind me in 15 min -> {asked()}"]
    for name in SWITCHES:
        switch = f"switch.cave_{name}"
        services = ["turn_off", "turn_on"]
        on = play.home.state(switch).state == "on"
        for service in services if on else reversed(services):
            await press(switch, service)
    for name in ("day_off_today", "day_off_tomorrow"):
        await press(f"switch.cave_{name}", "turn_on")
        await press(f"switch.cave_{name}", "turn_off")
    now = play.home.now()
    await press("switch.cave_holiday", "turn_on")
    await press("button.cave_end_holiday", "press")
    await press("datetime.cave_holiday_start", "set_value", datetime=now - HOUR)
    await press("datetime.cave_holiday_end", "set_value", datetime=now + 48 * HOUR)
    await press("switch.cave_holiday", "turn_on")
    await press("button.cave_end_holiday", "press")
    await press("switch.cave_holiday", "turn_off")
    await press("number.cave_holiday_temperature", "set_value", value=13.0)
    await press("number.cave_holiday_warmup_lead", "set_value", value=5)
    await press("number.cave_mould_protection_temperature", "set_value", value=17.0)
    await press("switch.cave_on_our_way", "turn_on")
    await play.press("select.cave_home_mode", "select_option", option="away")
    await press("switch.cave_on_our_way", "turn_on")
    await press("switch.cave_on_our_way", "turn_off")
    await play.press("select.cave_home_mode", "select_option", option="auto")
    lines = [
        line for entity, said in outcomes.items() for line in wrapped(f"  {entity}: ", said, ";")
    ]

    held = play.held(*HELD)
    await play.home.reload(without_blocks())
    hooks.told()
    await play.press_held(held)
    lines.append(f"  every one of them after its block was taken out -> {asked()}")
    await play.home.reload(full())
    hooks.told()
    return lines


#: What a feature is told when one of its hooks failed. The guard calls it in place of the hook.
INSTEAD: Final = "step_failed"


class Unreadable:
    """A feature's object of which nothing can be asked. A real one that is broken fails when a
    method is called, not already when it is looked up, and some calls are guarded where the look
    is not: that the rooms fail with an object like this one exists only in this test."""

    def __getattribute__(self, name: str) -> Any:
        raise LookupError(name)


@contextmanager
def stopped_evaluations() -> Iterator[list[str]]:
    """What ends an evaluation because nothing guards it; ``hass`` would fail the test for it."""
    loop, stopped = asyncio.get_running_loop(), list[str]()
    before = loop.get_exception_handler()
    loop.set_exception_handler(lambda _loop, context: stopped.append(str(context["message"])))
    try:
        yield stopped
    finally:
        loop.set_exception_handler(before)


async def test_the_guard(played: PlayedHome) -> None:
    """One feature after the other fails in every hook, and then in what it shows: what is named
    for it, what the owner is told of it in both languages, and what else fails with it."""
    await played.furnish()
    await played.start(full(guess=True))
    runtime = played.home.runtime()
    lines: list[str] = []

    def failing() -> list[str]:
        """What fails; a hook that fails in every room is named once. The entities come last and
        by name, since the order in which they are written is not recorded."""
        names = sorted(runtime._failing.kinds, key=lambda name: name * name.endswith(" shows"))
        for name in list(names):
            hook, _, last = name.rpartition(" of room ")
            every = [f"{hook} of room {room_id}" for room_id in HEATED]
            if last == HEATED[0] and set(every) <= set(names):
                names = [
                    f"{hook} of every room" if n == name else n for n in names if n not in every[1:]
                ]
        return names

    async def told() -> str:
        found = []
        for language in ("Deutsch", "English"):
            await played.set(SETTING, to=language)
            issue = ir.async_get(played.hass).async_get_issue(DOMAIN, ISSUE_FEATURE_FAILING)
            assert issue is not None
            assert issue.translation_placeholders is not None
            found.append(issue.translation_placeholders["parts"])
        return " / ".join(reversed(found)).replace("\n", " ")

    async def tried() -> None:
        """Everything a feature is asked while the heating runs."""
        await played.home.reload(full(guess=True))
        runtime.clock_stepped(ClockStep(played.home.now(), timedelta(0), MIN))
        await played.home.settle()

    every: list[str] = []
    for feature in runtime._features:
        name = feature.name
        broken = [hook for hook in Hooks.NAMES if hook != INSTEAD]
        for hook in broken:
            setattr(feature, hook, Mock(side_effect=LookupError(hook)))
        await tried()
        sent = len(played.thermostats["den"].commands)
        await played.flip_room("den")
        assert len(played.thermostats["den"].commands) > sent, f"{name} stops the heating"
        own = [item.removeprefix(f"{name}: ") for item in failing() if item.startswith(f"{name}: ")]
        others = [item for item in failing() if not item.startswith(f"{name}: ")]
        every = every or own
        assert set(own) <= set(every), f"{name} fails in a hook the first feature has not"
        if own != every:
            missing = ", ".join(item for item in every if item not in own)
            own = [f"every one of the first feature's but {missing}"]
        elif lines:
            own = ["every one of the first feature's"]
        lines += ["", name, *wrapped("  its hooks fail: ", own, ",")]
        if others:
            lines += wrapped("  and with them: ", others, ",")
        await played.pause(11)
        lines += wrapped("  told: ", [await told()], "")
        for hook in broken:
            delattr(feature, hook)
        await tried()
        assert failing() == [], f"{name} does not recover"
        if feature.instance is None:
            continue
        instance, feature.instance = feature.instance, Unreadable()
        with stopped_evaluations() as stopped:
            await played.set("sensor.den_temperature", to="17.0")
        others = [item for item in failing() if not item.startswith(f"{name}: ")]
        if stopped:
            others.append("THE EVALUATION, which ends there")
        try:
            runtime.diagnostics()
        except LookupError:
            others.append("THE DOWNLOAD")
        lines += wrapped("  its object fails, and with it: ", others or ["nothing else"], ",")
        feature.instance = instance
        await played.set("sensor.den_temperature", to="17.1")
        assert failing() == [], f"{name} does not recover"
    compared({"guard": lines})


def test_the_home_has_every_block() -> None:
    """A block that is new in ``heating.yaml`` belongs into the played home."""
    assert BLOCKS.keys() == schema._TOP_KEYS - {"version", "defaults", "rooms", "timing"}


def test_the_record_can_be_read() -> None:
    """No longer than the plan of work package 118 allows."""
    lines = {path.name: len(path.read_text("utf-8").splitlines()) for path in FILES.iterdir()}
    assert sum(lines.values()) <= 3000, (
        f"The record has {sum(lines.values())} lines, 3000 are allowed: {lines}. Leave out no "
        "feature, entity or key. Take away a moment that shows nothing the others do not, or its "
        "kept=True or download=True (each value gets an entry for each moment at which it "
        "changed); or write what repeats once, in Table.text of record_files.py."
    )
