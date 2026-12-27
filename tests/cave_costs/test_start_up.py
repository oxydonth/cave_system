"""A start-up step that fails keeps none of the others from running, above all not the radio."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import timedelta
from typing import Any
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.cave_costs import runtime
from custom_components.cave_costs.const import DOMAIN
from tests.cave_costs.rig import call, start_costs
from tests.cave_costs.synthetic import at
from tests.cave_costs.test_radio import radio_data

TOPICS = ["cave/radio/telegram/+", "cave/radio/problem/+"]
NOT_SUBSCRIBED = "Subscribing to the allocators' telegrams"


@pytest.fixture(autouse=True)
async def clock(freezer: FrozenDateTimeFactory, hass: HomeAssistant) -> FrozenDateTimeFactory:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(at(2026, 1, 20, 12))
    return freezer


class Broker:
    """Home Assistant's MQTT standing in: what is subscribed, and the subscriptions that fail."""

    def __init__(self) -> None:
        self.subscribed: list[str] = []
        self.failing: list[str] = []
        """Each entry fails one subscription of that topic."""

    async def ready(self, _hass: HomeAssistant) -> bool:
        return True

    async def subscribe(
        self, _hass: HomeAssistant, topic: str, _callback: Any
    ) -> Callable[[], None]:
        if topic in self.failing:
            self.failing.remove(topic)
            raise HomeAssistantError(f"no subscription of {topic}")
        self.subscribed.append(topic)
        return lambda: None


@pytest.fixture
def broker(hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch) -> Broker:
    stand_in = Broker()
    monkeypatch.setattr(runtime.mqtt, "async_wait_for_mqtt_client", stand_in.ready)
    monkeypatch.setattr(runtime.mqtt, "async_subscribe", stand_in.subscribe)
    monkeypatch.setattr(
        runtime.mqtt, "async_subscribe_connection_status", lambda _hass, _on: lambda: None
    )
    hass.config.components.add("mqtt")
    return stand_in


async def start(hass: HomeAssistant) -> list[BaseException | None]:
    """The costs started with their start-up work over: the errors its task ended with."""
    ended: list[BaseException | None] = []
    original = runtime.CostsRuntime._async_started

    async def observed(self: runtime.CostsRuntime) -> None:
        try:
            await original(self)
        except Exception as err:
            ended.append(err)
        else:
            ended.append(None)

    with patch.object(runtime.CostsRuntime, "_async_started", observed):
        await start_costs(hass, radio_data())
        await hass.async_block_till_done(wait_background_tasks=True)
    assert [t for t in asyncio.all_tasks() if t.get_name().startswith(DOMAIN)] == []
    return ended


async def next_check(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.tick(timedelta(minutes=5, seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


def messages(hass: HomeAssistant) -> list[str]:
    state = hass.states.get("binary_sensor.cave_costs_problem")
    assert state is not None
    return list(state.attributes["messages"])


def logged(caplog: pytest.LogCaptureFixture) -> list[tuple[str, BaseException]]:
    """The costs' errors, each with the exception whose traceback is logged."""
    return [
        (r.getMessage(), r.exc_info[1])
        for r in caplog.records
        if r.name == runtime.__name__ and r.levelno >= logging.ERROR and r.exc_info
    ]


def failing(error: Exception) -> Any:
    async def step(*_args: Any) -> None:
        raise error

    return step


@pytest.mark.parametrize(
    ("owner", "step"),
    [
        (runtime.CostsRuntime, "async_rebuild_statistics"),
        (runtime.CoolingCosts, "async_sync"),
        (runtime.DeviceCosts, "async_sync"),
        (runtime.CostsRuntime, "_async_tick"),
    ],
)
async def test_a_failing_step_neither_stops_the_others_nor_goes_unseen(
    hass: HomeAssistant,
    broker: Broker,
    caplog: pytest.LogCaptureFixture,
    owner: type,
    step: str,
) -> None:
    error = OSError("database disk image is malformed")
    ran: list[str] = []

    def recording(name: str) -> Any:
        async def run(*_args: Any) -> None:
            ran.append(name)

        return run

    others = {
        (runtime.CostsRuntime, "async_rebuild_statistics"): "statistics",
        (runtime.CoolingCosts, "async_sync"): "cooling",
        (runtime.DeviceCosts, "async_sync"): "devices",
        (runtime.CostsRuntime, "_async_tick"): "tick",
    }
    expected = [name for key, name in others.items() if key != (owner, step)]
    with pytest.MonkeyPatch.context() as patched:
        for (kind, method), name in others.items():
            patched.setattr(kind, method, recording(name))
        patched.setattr(owner, step, failing(error))
        ended = await start(hass)

    assert ran == expected
    assert broker.subscribed == TOPICS
    assert ended == [error]
    assert [e for _, e in logged(caplog)] == [error]


async def test_every_failing_step_is_logged_and_the_first_ends_the_task(
    hass: HomeAssistant, broker: Broker, caplog: pytest.LogCaptureFixture
) -> None:
    first, second = OSError("database is locked"), ValueError("no such table")
    with (
        patch.object(runtime.CostsRuntime, "async_rebuild_statistics", failing(first)),
        patch.object(runtime.DeviceCosts, "async_sync", failing(second)),
    ):
        ended = await start(hass)

    assert broker.subscribed == TOPICS
    assert ended == [first]
    assert [e for _, e in logged(caplog)] == [first, second]


async def test_a_stop_ends_the_start_up_work_before_the_radio(
    hass: HomeAssistant, broker: Broker, caplog: pytest.LogCaptureFixture
) -> None:
    error = RuntimeError("cannot schedule new futures after shutdown")
    with (
        patch.object(runtime.CostsRuntime, "async_rebuild_statistics", failing(error)),
        patch.object(runtime.CostsRuntime, "_stopping", lambda _self: True),
    ):
        ended = await start(hass)

    assert ended == [None]
    assert broker.subscribed == []
    assert logged(caplog) == []


@pytest.mark.parametrize("topic", TOPICS)
async def test_a_failed_subscription_is_a_problem_and_only_what_is_missing_is_tried_again(
    hass: HomeAssistant,
    broker: Broker,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
    topic: str,
) -> None:
    broker.failing = [topic, topic]
    ended = await start(hass)

    assert ended == [None]
    assert topic not in broker.subscribed
    assert any(NOT_SUBSCRIBED in m for m in messages(hass))
    assert [str(e) for _, e in logged(caplog)] == [f"no subscription of {topic}"]

    # A reading calls the check too: the retry that fails again does not fail the action.
    response = await call(hass, "record_reading", radiator="living_window", value=150)
    assert response["status"] == "recorded"
    assert any(NOT_SUBSCRIBED in m for m in messages(hass))

    [entry] = hass.config_entries.async_entries(DOMAIN)
    receiver = entry.runtime_data.radio
    listening_since = receiver.listening_since
    await next_check(hass, freezer)
    assert sorted(broker.subscribed) == sorted(TOPICS)
    # The day without a telegram counts from the first subscription of the telegrams.
    assert (receiver.listening_since == listening_since) == (topic == TOPICS[1])
    assert not any(NOT_SUBSCRIBED in m for m in messages(hass))

    await next_check(hass, freezer)
    assert len(broker.subscribed) == 2
