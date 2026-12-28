"""Nothing about a notification is left unhandled when the actions of ``persistent_notification``
are gone (work package 119, mistakes 1 and 2)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.setup import async_setup_component

from custom_components.cave_cooling import logic as cooling_logic
from custom_components.cave_cooling.texts import say as cooling_say
from custom_components.cave_laundry import logic as laundry_logic
from tests.cave_cooling.fakes import COOLING, Cooling
from tests.cave_dwd import rig as dwd_rig
from tests.cave_laundry.test_integration import FILE as LAUNDRY_FILE
from tests.cave_laundry.test_integration import Home as LaundryHome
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


async def laundry(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Any:
    washer, dryer = LAUNDRY_FILE["machines"]
    care = [{"id": "lint", "task": "Clean the lint screen.", "every_runs": 30}]
    await LaundryHome(hass, freezer).start(
        {**LAUNDRY_FILE, "machines": [{**washer, "care": care}, dryer]}
    )
    return runtime_of(hass, "cave_laundry")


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


@pytest.mark.parametrize("way", ["a rule", "care done"])
async def test_cooling_without_the_dismissal_raises_nothing(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    tasks: list[asyncio.Task[Any]],
    way: str,
) -> None:
    runtime = await cooling(hass, freezer)
    hass.services.async_remove("persistent_notification", "dismiss")
    tasks.clear()
    if way == "a rule":
        runtime._carry_out("bedroom", [cooling_logic.Dismiss("sensor")])
    else:
        runtime.care_done("bedroom", "filter")
    assert await raised(hass, tasks) == []


@pytest.mark.parametrize("way", ["a rule", "care done"])
async def test_laundry_without_the_dismissal_raises_nothing(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    tasks: list[asyncio.Task[Any]],
    way: str,
) -> None:
    runtime = await laundry(hass, freezer)
    hass.services.async_remove("persistent_notification", "dismiss")
    tasks.clear()
    if way == "a rule":
        runtime._carry_out([laundry_logic.Dismiss("washing_machine")])
    else:
        runtime.care_done("washing_machine", "lint")
    assert await raised(hass, tasks) == []


async def test_a_weather_warning_without_the_scripts_and_the_ui_raises_nothing(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Each step goes on to its end: what is in force is stored, what is over is noted, and the
    next warning reaches the script once it is there."""
    sent: list[str] = []

    async def script(call: ServiceCall) -> None:
        sent.append(call.data["notification_id"])

    def in_force() -> list[bool]:
        return [event["gone"] is None for event in hass_storage["cave_dwd"]["data"]["events"]]

    assert await async_setup_component(hass, "persistent_notification", {})
    with dwd_rig.service() as weather:
        home = dwd_rig.Home(hass, freezer, weather)
        await home.start(dwd_rig.at(1, 8), stub=False)
        for name in ("create", "dismiss"):
            hass.services.async_remove("persistent_notification", name)
        await home.poll(dwd_rig.warning(52, 2, dwd_rig.at(1, 9), dwd_rig.at(1, 12)))
        assert in_force() == [True]
        await home.poll()
        await home.poll()
        assert in_force() == [False]
        # The one message was not shown; no step ended early.
        errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
        assert errors == ["The message could not be shown (ServiceNotFound)"]
        hass.services.async_register("script", "cave_notify", script)
        await home.poll(dwd_rig.warning(61, 2, dwd_rig.at(1, 9), dwd_rig.at(1, 12)))
    assert sent == ["cave_dwd_rain"]
