"""Nothing about a notification is left unhandled when the actions of ``persistent_notification``
are gone (work package 119, mistake 1)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant

from custom_components.cave_cooling import logic as cooling_logic
from custom_components.cave_cooling.texts import say as cooling_say
from tests.cave_cooling.fakes import COOLING, Cooling
from tests.telling.test_record import runtime_of


@pytest.fixture
def tasks(hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch) -> list[asyncio.Task[Any]]:
    """Every task made from now on."""
    made: list[asyncio.Task[Any]] = []
    real = hass.async_create_task

    def create(*args: Any, **kwargs: Any) -> asyncio.Task[Any]:
        task = real(*args, **kwargs)
        made.append(task)
        return task

    monkeypatch.setattr(hass, "async_create_task", create)
    return made


async def raised(hass: HomeAssistant, tasks: list[asyncio.Task[Any]]) -> list[BaseException]:
    await hass.async_block_till_done()
    assert tasks, "nothing was carried out"
    assert all(task.done() for task in tasks)
    return [error for task in tasks if (error := task.exception()) is not None]


async def cooling(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Any:
    rig = Cooling(hass, freezer)
    await rig.async_setup()
    cared = {**COOLING["rooms"][0]}
    cared["care"] = [{"id": "filter", "task": "Clean the filter.", "every_hours": 10}]
    await rig.async_start({**COOLING, "rooms": [cared]})
    return runtime_of(hass, "cave_cooling")


async def test_cooling_without_the_script_and_the_ui_raises_nothing(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, tasks: list[asyncio.Task[Any]]
) -> None:
    runtime = await cooling(hass, freezer)
    hass.services.async_remove("script", "cave_notify")
    hass.services.async_remove("persistent_notification", "create")
    tasks.clear()
    note = cooling_logic.Notify("unreachable", cooling_say("unreachable", name="Room", since="1"))
    runtime._carry_out("bedroom", [note])
    assert await raised(hass, tasks) == []
