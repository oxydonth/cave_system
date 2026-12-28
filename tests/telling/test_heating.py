"""The heating's messages when the scripts are missing, fail or are stopped, also with the actions
of ``persistent_notification`` gone (work package 119, acceptance point 2): somebody is told,
nothing is left unhandled, and what follows is carried out. Each recipient's call stands by
itself: one that fails shows the note in the UI, whatever happens to the others."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any, Final

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.cave_heating.const import STORAGE_KEY
from custom_components.cave_heating.summer import Notification
from custom_components.cave_heating.texts import say
from custom_components.cave_heating.window_reminder import Message
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room
from tests.telling.test_telling import ONE, TWO, hanging_package, running
from tests.telling.test_waiting import spin

NOTE: Final = Message("secret", say("window_title"), say("clock_step"), markdown="In the UI.")
NEXT: Final = Notification("next", say("window_title"), say("clock_step"))
SHOWN: Final = {"cave_heating_secret": "In the UI."}
SCRIPTS: Final = ("cave_notify", "cave_notify_clear")
WAYS: Final = ("missing", "raising", "failing for one of two")


class Rig:
    """The heating with one thermostat, and stand-ins for the scripts that work, fail or are
    not there."""

    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
        self.hass, self.freezer = hass, freezer
        self.home = FakeHome(hass)
        self.sent: list[tuple[str, str, str | None]] = []
        self.way = ""
        self.thermostat: FakeThermostat

    async def start(self, way: str) -> Any:
        self.way = way
        assert await async_setup_component(self.hass, "persistent_notification", {})
        await self.home.async_setup()
        self.thermostat = await self.home.thermostat("climate.bedroom")
        await self.home.start(config(room("bedroom", "climate.bedroom")))
        if way != "missing":
            for name in SCRIPTS:
                self.hass.services.async_register("script", name, self._script)
        return self.home.runtime()

    async def _script(self, call: ServiceCall) -> None:
        to = call.data.get("notify_service")
        if self.way == "raising" or to == ONE:
            raise HomeAssistantError(f"cannot do {dict(call.data)}")
        self.sent.append((call.service, call.data["notification_id"], to))

    def in_the_ui(self) -> dict[str, str]:
        found = persistent_notification._async_get_or_create_notifications(self.hass)
        return {key: notice["message"] for key, notice in found.items()}

    async def heats_on(self) -> None:
        """A target set by hand still reaches the thermostat."""
        self.thermostat.commands.clear()
        await self.hass.services.async_call(
            "climate",
            "set_temperature",
            {"entity_id": "climate.cave_bedroom", "temperature": 23.0},
            blocking=True,
        )
        await self.home.advance(self.freezer, timedelta(minutes=1))
        assert [name for name, _ in self.thermostat.commands] == ["set_temperature"]
        assert self.thermostat.target_temperature == 23.0


@pytest.fixture
def rig(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Rig:
    return Rig(hass, freezer)


@pytest.fixture
def tasks(monkeypatch: pytest.MonkeyPatch) -> list[asyncio.Task[Any]]:
    """Every task of a config entry."""
    made: list[asyncio.Task[Any]] = []
    create = ConfigEntry.async_create_task

    def kept(*args: Any, **kwargs: Any) -> asyncio.Task[Any]:
        task: asyncio.Task[Any] = create(*args, **kwargs)
        made.append(task)
        return task

    monkeypatch.setattr(ConfigEntry, "async_create_task", kept)
    return made


@pytest.mark.parametrize("way", WAYS)
async def test_somebody_is_told_and_what_follows_is_carried_out(
    rig: Rig, hass_storage: dict[str, Any], way: str
) -> None:
    runtime = await rig.start(way)
    hass_storage.clear()

    runtime.send(NOTE, (ONE, TWO))
    runtime.notify(NEXT, notify_service=TWO)
    await rig.home.settle()

    # The call for the first recipient failed, so the note is in the UI although the second one
    # may have it.
    works = way == "failing for one of two"
    following = {} if works else {"cave_heating_next": str(NEXT.message)}
    assert rig.in_the_ui() == SHOWN | following
    assert sorted(rig.sent) == (
        [("cave_notify", "cave_heating_next", TWO), ("cave_notify", "cave_heating_secret", TWO)]
        if works
        else []
    )
    assert STORAGE_KEY in hass_storage
    await rig.heats_on()

    rig.sent.clear()
    runtime.clear(NOTE.key, (ONE, TWO))
    runtime.dismiss(NEXT.key)
    await rig.home.settle()
    assert rig.in_the_ui() == {}
    assert rig.sent == ([("cave_notify_clear", "cave_heating_secret", TWO)] if works else [])


@pytest.mark.parametrize("way", WAYS)
async def test_without_the_ui_as_well_nothing_is_left_unhandled(
    rig: Rig, hass_storage: dict[str, Any], tasks: list[asyncio.Task[Any]], way: str
) -> None:
    runtime = await rig.start(way)
    for name in ("create", "dismiss"):
        rig.hass.services.async_remove("persistent_notification", name)
    hass_storage.clear()
    tasks.clear()

    runtime.send(NOTE, (ONE, TWO))
    runtime.send_reminder(NOTE)
    runtime.send_mould(NOTE)
    runtime.clear(NOTE.key, (ONE, TWO))
    runtime.dismiss(NOTE.key)
    runtime.notify(NEXT, notify_service=TWO)
    await rig.home.settle()

    assert len(tasks) >= 9
    assert all(task.done() and not task.cancelled() for task in tasks)
    assert [task.exception() for task in tasks if task.exception() is not None] == []
    if way == "failing for one of two":
        assert ("cave_notify", "cave_heating_secret", TWO) in rig.sent
        assert ("cave_notify", "cave_heating_next", TWO) in rig.sent
        assert ("cave_notify_clear", "cave_heating_secret", TWO) in rig.sent
    assert STORAGE_KEY in hass_storage
    await rig.heats_on()


async def test_no_line_of_any_logger_quotes_a_message_that_the_ui_does_not_take(
    rig: Rig, caplog: pytest.LogCaptureFixture
) -> None:
    """Mistake 5. Home Assistant writes the whole call, with the id, the title and the text, for
    an action that fails while nobody waits for it."""

    async def fails(call: ServiceCall) -> None:
        raise HomeAssistantError(f"cannot do {dict(call.data)}")

    runtime = await rig.start("raising")
    for name in ("create", "dismiss"):
        rig.hass.services.async_register("persistent_notification", name, fails)
    caplog.clear()

    runtime.send(NOTE)
    runtime.clear(NOTE.key)
    runtime.dismiss(NOTE.key)
    await rig.home.settle()

    names = [record.name for record in caplog.records if record.levelno >= logging.WARNING]
    assert names == ["custom_components.cave_heating"] * 5
    for words in ("secret", str(NOTE.title), str(NOTE.message), "In the UI."):
        assert words not in caplog.text
    caplog.clear()


async def test_a_message_whose_run_is_stopped_is_in_the_ui(
    rig: Rig, freezer: FrozenDateTimeFactory
) -> None:
    """The first recipient's run hangs and is stopped with every other one, by hand or by a
    reload of the scripts."""
    runtime = await rig.start("missing")
    copies = await hanging_package(rig.hass, freezer)
    begun = running(rig.hass)

    runtime.send(NOTE, (ONE,))
    async with asyncio.timeout(5):
        await begun.wait()
    assert rig.in_the_ui() == {}
    await rig.hass.services.async_call(
        "script", "turn_off", {"entity_id": "script.cave_notify"}, blocking=True
    )
    await rig.home.settle()

    assert rig.in_the_ui() == SHOWN
    assert copies == []


async def test_a_call_that_takes_long_is_never_given_up(
    rig: Rig, freezer: FrozenDateTimeFactory
) -> None:
    """The heating has no time limit: a call that is given up would lose a copy that is only
    late. Nothing waits behind it, and the note is not shown a second time in the meantime."""
    runtime = await rig.start("missing")
    await rig.hass.services.async_call(
        "persistent_notification",
        "create",
        {"notification_id": "cave_heating_next", "message": "Over."},
        blocking=True,
    )
    go_on = asyncio.Event()
    begun: list[str] = []
    done: list[str] = []

    async def slow(call: ServiceCall) -> None:
        begun.append(call.service)
        await go_on.wait()
        done.append(call.service)

    for name in SCRIPTS:
        rig.hass.services.async_register("script", name, slow)

    runtime.send(NOTE, (ONE,))
    runtime.clear(NEXT.key, (ONE,))
    try:
        for _ in range(3):
            await spin()
            freezer.tick(timedelta(minutes=5))
            async_fire_time_changed(rig.hass)
        await spin()
        assert sorted(begun) == sorted(SCRIPTS)
        assert done == []
        assert rig.in_the_ui() == {"cave_heating_next": "Over."}
    finally:
        go_on.set()
    await rig.home.settle()

    assert sorted(done) == sorted(SCRIPTS)
    assert "cave_heating_secret" not in rig.in_the_ui()
