"""The laundry's messages and removals wait for each other, and so do those about care in the
laundry and the cooling. A call of a script that hangs holds the laundry's next one back for 20
seconds a recipient and no longer, and a removal never overtakes its message (work package 119,
mistake 3). The weather warnings give each call the same 20 seconds.

The clock is frozen: asyncio's time limits pass only when a test lets time pass."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import async_fire_time_changed

from tests.cave_cooling.fakes import COOLING, Cooling
from tests.cave_dwd import rig as dwd_rig
from tests.cave_laundry.test_integration import BUTTON, DRYER_POWER, FILE, SENSOR, Home
from tests.packages.helpers import load_package
from tests.telling.test_record import runtime_of

ONE, TWO = "notify.mobile_app_one", "notify.mobile_app_two"
DONE = "cave_laundry_washing_machine"
OVERLOAD = "cave_laundry_dryer_overload"


async def spin() -> None:
    """Let what is ready run, without waiting for what hangs."""
    for _ in range(50):
        await asyncio.sleep(0)


async def passes(home: Home, seconds: float) -> None:
    home.freezer.tick(seconds)
    async_fire_time_changed(home.hass)
    await spin()


async def nearly_done(home: Home) -> None:
    """The washing machine has stopped drawing power 6 minutes ago: done 4 minutes from now."""
    await home.power(200.0, then=60)
    await home.tick(30 * 60)
    await home.power(0.5, then=10 * 60 - 240)


async def overload_behind(home: Home, first: Any) -> None:
    """Run ``first``, which queues a call that hangs, 1 second before the dryer's plug has been
    over its limit for two refreshes: the overload's message waits behind it."""
    home.set_power(4000.0, entity=DRYER_POWER)
    await spin()
    await passes(home, 239)
    await first()
    await spin()
    await passes(home, 1)


@pytest.fixture
async def stuck(hass: HomeAssistant) -> AsyncIterator[asyncio.Event]:
    """What a hanging stand-in waits for. Set at the end, so that a test that fails does not
    leave Home Assistant waiting for ever."""
    event = asyncio.Event()
    yield event
    event.set()
    hass.bus.async_fire("never")
    await spin()


@pytest.fixture
def home(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Home:
    return Home(hass, freezer)


@pytest.mark.parametrize("recipients", [(), (ONE, TWO)])
async def test_an_overload_gets_past_a_message_that_hangs(
    hass: HomeAssistant, home: Home, recipients: tuple[str, ...], stuck: asyncio.Event
) -> None:
    """With the real package, whose script runs one call after the other: a call that is given
    up ends its run, so the next one has its turn."""
    await home.start({**FILE, "recipients": list(recipients)} if recipients else FILE)

    def change(package: dict[str, Any]) -> None:
        wait = {
            "if": "{{ notification_id == '" + DONE + "' }}",
            "then": [{"wait_for_trigger": [{"trigger": "event", "event_type": "never"}]}],
        }
        package["script"]["cave_notify"]["sequence"].insert(0, wait)

    home.freezer.tick(30)  # the package is loaded between two minutes (``check_clock``)
    await load_package(hass, settle=False, change=change)
    copies: list[tuple[str, str | None]] = []
    hass.bus.async_listen(
        "cave_notify_copy",
        # In the loop: a plain function is run in a thread, which ``spin`` does not wait for.
        callback(
            lambda event: copies.append(
                (event.data["notification_id"], event.data.get("notify_service"))
            )
        ),
    )
    await nearly_done(home)

    async def done() -> None:
        pass  # the washing machine's 10 minutes pass together with the dryer's 4

    await overload_behind(home, done)
    assert home.state(SENSOR) == "done"
    calls = len(recipients or (None,))
    for _ in range(calls):
        assert copies == []
        await passes(home, 20)
    assert [sent for sent, _ in copies] == [OVERLOAD] * calls
    await hass.async_block_till_done()
    # The message that was given up is in the UI instead, and its run is over for good.
    assert DONE in home.notifications()
    hass.bus.async_fire("never")
    await hass.async_block_till_done()
    assert [sent for sent, _ in copies] == [OVERLOAD] * calls


async def test_a_call_has_20_seconds_and_a_removal_that_hangs_is_given_up_too(
    hass: HomeAssistant, home: Home, stuck: asyncio.Event
) -> None:
    sent: list[str] = []

    async def send(call: ServiceCall) -> None:
        sent.append(call.data["notification_id"])

    async def hangs(_call: ServiceCall) -> None:
        await stuck.wait()

    hass.services.async_register("script", "cave_notify", send)
    hass.services.async_register("script", "cave_notify_clear", hangs)
    await home.start({**FILE, "recipients": [ONE, TWO]})
    await home.run_to_done()
    sent.clear()

    async def emptied() -> None:
        await hass.services.async_call("button", "press", {"entity_id": BUTTON}, blocking=True)

    await overload_behind(home, emptied)
    await passes(home, 17)  # 18 seconds of the first removal
    await passes(home, 2)  # the second recipient's removal begins
    await passes(home, 18)
    assert sent == []
    await passes(home, 3)
    assert sent == [OVERLOAD, OVERLOAD]


async def test_a_removal_from_the_ui_comes_after_its_message(
    hass: HomeAssistant, home: Home
) -> None:
    release = asyncio.Event()

    async def send(call: ServiceCall) -> None:
        await release.wait()
        data = {name: call.data[name] for name in ("title", "message", "notification_id")}
        await hass.services.async_call("persistent_notification", "create", data, blocking=True)

    hass.services.async_register("script", "cave_notify", send)
    await home.start()
    await nearly_done(home)
    await passes(home, 240)
    assert home.state(SENSOR) == "done"
    hass.data["entity_components"]["button"].get_entity(BUTTON).runtime.emptied("washing_machine")
    await spin()
    release.set()
    await hass.async_block_till_done()
    assert home.notifications() == {}


@pytest.mark.parametrize("domain", ["cave_laundry", "cave_cooling"])
async def test_a_done_care_removes_its_message_after_it_arrived(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, domain: str, stuck: asyncio.Event
) -> None:
    async def send(call: ServiceCall) -> None:
        await stuck.wait()
        data = {name: call.data[name] for name in ("title", "message", "notification_id")}
        await hass.services.async_call("persistent_notification", "create", data, blocking=True)

    if domain == "cave_laundry":
        washer, dryer = FILE["machines"]
        care = [{"id": "lint", "task": "Clean the lint screen.", "every_runs": 30}]
        await Home(hass, freezer).start({**FILE, "machines": [{**washer, "care": care}, dryer]})
        owner, entry, count = "washing_machine", "lint", 30
    else:
        rig = Cooling(hass, freezer)
        await rig.async_setup()
        care = [{"id": "filter", "task": "Clean the filter.", "every_hours": 10}]
        await rig.async_start({**COOLING, "rooms": [{**COOLING["rooms"][0], "care": care}]})
        owner, entry, count = "bedroom", "filter", 10
    hass.services.async_register("script", "cave_notify", send)
    runtime = runtime_of(hass, domain)
    state = runtime._care.states[owner, entry]
    state.told = count
    hass.async_create_task(runtime._care_tell((owner, entry), state.since, count))
    await spin()

    runtime.care_done(owner, entry)
    await spin()
    stuck.set()
    await hass.async_block_till_done()

    notices = persistent_notification._async_get_or_create_notifications(hass)
    assert f"{domain}_{owner}_care_{entry}" not in notices


async def test_a_message_that_waits_is_sent_once_after_an_unload(
    hass: HomeAssistant, home: Home, stuck: asyncio.Event
) -> None:
    sent: list[str] = []

    async def send(call: ServiceCall) -> None:
        sent.append(call.data["notification_id"])
        if call.data["notification_id"] == DONE:
            await stuck.wait()

    hass.services.async_register("script", "cave_notify", send)
    await home.start()
    await nearly_done(home)

    async def done() -> None:
        pass

    await overload_behind(home, done)
    assert sent == [DONE]
    assert await hass.config_entries.async_unload(home.entry().entry_id)
    await passes(home, 20)
    assert sent == [DONE, OVERLOAD]
    await hass.async_block_till_done()


async def test_a_weather_warnings_call_has_20_seconds_too(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, stuck: asyncio.Event
) -> None:
    """Both calls hang: each recipient's is given up, then the message and, later, its removal
    are done in the UI."""
    called: list[str] = []

    async def hangs(call: ServiceCall) -> None:
        called.append(call.data["notify_service"])
        await stuck.wait()

    assert await async_setup_component(hass, "persistent_notification", {})
    hass.services.async_register("script", "cave_notify", hangs)
    hass.services.async_register("script", "cave_notify_clear", hangs)
    notices = persistent_notification._async_get_or_create_notifications(hass)
    with dwd_rig.service() as service:
        home = dwd_rig.Home(hass, freezer, service)
        file = f"version: 1\nrecipients:\n  - {ONE}\n  - {TWO}\n"
        await home.start(dwd_rig.at(1, 8), file, stub=False)
        runtime = home.entry.runtime_data
        for tell, shown in (
            (lambda: runtime.async_send("Title", "Text", "cave_dwd_storm"), ["cave_dwd_storm"]),
            (lambda: runtime.async_clear("cave_dwd_storm"), []),
        ):
            called.clear()
            task = hass.async_create_task(tell())
            await spin()
            await passes(home, 18)
            assert called == [ONE]
            await passes(home, 3)
            assert called == [ONE, TWO]
            await passes(home, 21)
            assert task.done()
            assert list(notices) == shown
