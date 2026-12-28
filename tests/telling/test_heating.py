"""The heating's messages when nothing takes them (work package 119)."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Final

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component

from custom_components.cave_heating.summer import Notification
from custom_components.cave_heating.texts import say
from custom_components.cave_heating.window_reminder import Message
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room
from tests.telling.test_telling import ONE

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
