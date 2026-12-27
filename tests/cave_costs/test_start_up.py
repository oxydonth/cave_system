"""A start-up step that fails keeps none of the others from running, above all not the radio."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.cave_costs import runtime
from custom_components.cave_costs.const import DOMAIN, STORAGE_KEY
from tests.cave_costs.rig import call, start_costs
from tests.cave_costs.synthetic import at
from tests.cave_costs.test_radio import LIVING, payload, radio_data

TOPICS = ["cave/radio/telegram/+", "cave/radio/problem/+"]
NOT_SUBSCRIBED = "Subscribing to the allocators' telegrams"


@pytest.fixture(autouse=True)
async def clock(freezer: FrozenDateTimeFactory, hass: HomeAssistant) -> FrozenDateTimeFactory:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(at(2026, 1, 20, 12))
    return freezer


class Held:
    """A call that waits until it is released."""

    def __init__(self) -> None:
        self.entered = asyncio.Event()
        self.released = asyncio.Event()

    async def wait(self) -> None:
        self.entered.set()
        async with asyncio.timeout(10):
            await self.released.wait()


class Broker:
    """Home Assistant's MQTT standing in: what is subscribed, what is still subscribed, and the
    subscriptions that fail or wait."""

    def __init__(self) -> None:
        self.subscribed: list[str] = []
        self.failing: list[str] = []
        """Each entry fails one subscription of that topic."""
        self.active: list[tuple[str, Callable[[Any], None]]] = []
        self.available: bool | Exception = True
        self.held_ready: Held | None = None
        self.held_subscribe: Held | None = None

    async def ready(self, _hass: HomeAssistant) -> bool:
        if self.held_ready is not None:
            await self.held_ready.wait()
        if isinstance(self.available, Exception):
            raise self.available
        return self.available

    async def subscribe(
        self, _hass: HomeAssistant, topic: str, on_message: Callable[[Any], None]
    ) -> Callable[[], None]:
        if self.held_subscribe is not None:
            await self.held_subscribe.wait()
        if topic in self.failing:
            self.failing.remove(topic)
            raise HomeAssistantError(f"no subscription of {topic}")
        self.subscribed.append(topic)
        subscription = (topic, on_message)
        self.active.append(subscription)
        return lambda: self.active.remove(subscription)

    def deliver(self, topic: str, payload: str) -> None:
        """A message to every subscription of its topic that is still there."""
        for pattern, on_message in list(self.active):
            if pattern.removesuffix("+") == topic[: topic.rindex("/") + 1]:
                on_message(SimpleNamespace(topic=topic, payload=payload))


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


async def test_an_error_while_stopping_that_is_no_runtime_error_is_not_swallowed(
    hass: HomeAssistant, broker: Broker, caplog: pytest.LogCaptureFixture
) -> None:
    error = OSError("database disk image is malformed")
    with (
        patch.object(runtime.CostsRuntime, "async_rebuild_statistics", failing(error)),
        patch.object(runtime.CostsRuntime, "_stopping", lambda _self: True),
    ):
        ended = await start(hass)

    assert ended == [error]
    assert [e for _, e in logged(caplog)] == [error]


async def test_an_error_while_waiting_for_mqtt_is_a_problem_and_tried_again(
    hass: HomeAssistant,
    broker: Broker,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    broker.available = HomeAssistantError("no client")
    ended = await start(hass)

    assert ended == [None]
    assert any(NOT_SUBSCRIBED in m for m in messages(hass))
    assert [str(e) for _, e in logged(caplog)] == ["no client"]

    broker.available = True
    await next_check(hass, freezer)
    assert broker.subscribed == TOPICS
    assert not any(NOT_SUBSCRIBED in m for m in messages(hass))


async def test_reminders_that_fail_do_not_keep_the_radio_from_being_tried_again(
    hass: HomeAssistant, broker: Broker
) -> None:
    broker.failing = [TOPICS[0]]
    await start(hass)
    [entry] = hass.config_entries.async_entries(DOMAIN)

    error = OSError("no storage")
    with (
        patch.object(runtime.CostsRuntime, "_async_check_reminders", failing(error)),
        pytest.raises(OSError, match="no storage"),
    ):
        await entry.runtime_data._async_tick()

    assert broker.subscribed == TOPICS


async def unload(hass: HomeAssistant) -> None:
    [entry] = hass.config_entries.async_entries(DOMAIN)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_unloading_unsubscribes_both_topics(
    hass: HomeAssistant, broker: Broker, caplog: pytest.LogCaptureFixture
) -> None:
    await start(hass)
    [entry] = hass.config_entries.async_entries(DOMAIN)
    stopped = entry.runtime_data
    assert [topic for topic, _ in broker.active] == TOPICS
    await unload(hass)
    assert broker.active == []

    # A later attempt on the stopped costs does not even ask for MQTT's client.
    broker.available = HomeAssistantError("asked for the client")
    await stopped._async_subscribe_radio()
    assert logged(caplog) == []


async def retry_waiting_for_mqtt(
    hass: HomeAssistant, broker: Broker, freezer: FrozenDateTimeFactory
) -> tuple[Held, Callable[[], None]]:
    """A check's retry, waiting for MQTT's client."""
    broker.available = False
    await start(hass)
    broker.available = True
    held = broker.held_ready = Held()
    freezer.tick(timedelta(minutes=5, seconds=1))
    async_fire_time_changed(hass)
    async with asyncio.timeout(10):
        await held.entered.wait()
    broker.held_ready = None
    return held, held.released.set


async def test_a_retry_waiting_for_mqtt_subscribes_nothing_after_an_unload(
    hass: HomeAssistant, broker: Broker, freezer: FrozenDateTimeFactory
) -> None:
    _, release = await retry_waiting_for_mqtt(hass, broker, freezer)
    await unload(hass)
    release()
    await hass.async_block_till_done(wait_background_tasks=True)

    assert broker.subscribed == []


async def test_a_reading_after_a_reload_is_not_overwritten_by_the_stopped_costs(
    hass: HomeAssistant,
    broker: Broker,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    _, release = await retry_waiting_for_mqtt(hass, broker, freezer)
    [entry] = hass.config_entries.async_entries(DOMAIN)
    assert await hass.config_entries.async_reload(entry.entry_id)
    release()
    await hass.async_block_till_done(wait_background_tasks=True)
    await call(hass, "record_reading", radiator="living_window", value=150)

    freezer.tick(timedelta(days=1))
    broker.deliver(f"cave/radio/telegram/{LIVING}", payload(LIVING, 160))
    await hass.async_block_till_done(wait_background_tasks=True)

    readings = hass_storage[STORAGE_KEY]["data"]["ledger"]["readings"]
    assert [float(r["value"]) for r in readings] == [150.0, 160.0]


async def test_a_retry_behind_the_reminders_subscribes_nothing_after_an_unload(
    hass: HomeAssistant, broker: Broker, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also when the check does not come to an end while the unload waits for it."""
    monkeypatch.setattr(runtime, "STOP_WAIT", 0)  # the clock stands still here
    broker.available = False
    await start(hass)
    broker.available = True
    [entry] = hass.config_entries.async_entries(DOMAIN)
    held = Held()

    async def reminders(_self: runtime.CostsRuntime) -> None:
        await held.wait()

    with patch.object(runtime.CostsRuntime, "_async_check_reminders", reminders):
        tick = hass.async_create_task(entry.runtime_data._async_tick())
        async with asyncio.timeout(10):
            await held.entered.wait()
        await unload(hass)
        held.released.set()
        await tick

    assert broker.subscribed == []


async def test_the_start_up_work_subscribes_nothing_while_the_costs_stop(
    hass: HomeAssistant, broker: Broker
) -> None:
    """The start-up work reaches the radio while the unload saves the readings."""
    held = Held()
    save = runtime.CostsRuntime._save

    async def statistics(_self: runtime.CostsRuntime) -> None:
        await held.wait()

    async def saving(self: runtime.CostsRuntime) -> None:
        if not held.released.is_set():  # the unload's own save, not one of the start-up work's
            held.released.set()
            [task] = [t for t in asyncio.all_tasks() if t.get_name() == f"{DOMAIN} start"]
            done, _ = await asyncio.wait([task], timeout=10)
            assert done == {task}
        await save(self)

    with patch.object(runtime.CostsRuntime, "async_rebuild_statistics", statistics):
        await start_costs(hass, radio_data())
        async with asyncio.timeout(10):
            await held.entered.wait()
    with patch.object(runtime.CostsRuntime, "_save", saving):
        await unload(hass)

    assert held.released.is_set()
    assert broker.subscribed == []


async def test_a_subscription_that_returns_after_an_unload_is_taken_back(
    hass: HomeAssistant, broker: Broker
) -> None:
    held = broker.held_subscribe = Held()
    await start_costs(hass, radio_data())
    async with asyncio.timeout(10):
        await held.entered.wait()
    [task] = [t for t in asyncio.all_tasks() if t.get_name() == f"{DOMAIN} start"]
    [entry] = hass.config_entries.async_entries(DOMAIN)
    # Stopped directly: an unload through Home Assistant would cancel the start-up task.
    await entry.runtime_data.async_stop()
    held.released.set()
    async with asyncio.timeout(10):
        await task

    assert broker.subscribed == [TOPICS[0]]
    assert broker.active == []
