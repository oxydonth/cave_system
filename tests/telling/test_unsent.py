"""A severe weather warning that no call of the script brought to a phone stays stored as not yet
sure, and is sent again after the next start or reload, once (concept section 22.3, U6 and U11).
The script is the notification package's own."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterator
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import EVENT_HOMEASSISTANT_FINAL_WRITE, EVENT_HOMEASSISTANT_STOP
from homeassistant.core import CoreState, HomeAssistant, ServiceCall, callback
from homeassistant.setup import async_setup_component

from tests.cave_dwd.rig import Home, at, service, warning
from tests.packages.helpers import load_package
from tests.telling.test_record import add_package

STORE = "cave_dwd"
TWO = "version: 1\nrecipients:\n  - notify.mobile_app_one\n  - notify.mobile_app_two\n"


@pytest.fixture
def home(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Iterator[Home]:
    with service() as weather:
        yield Home(hass, freezer, weather)


def storm(level: int, end: int) -> dict[str, Any]:
    return warning(52, level, at(1, 9), at(1, end))


def unsure(hass_storage: dict[str, Any]) -> list[bool]:
    return [event["unsure"] for event in hass_storage[STORE]["data"]["events"]]


def phone_copies(hass: HomeAssistant) -> list[str]:
    copies: list[str] = []
    hass.bus.async_listen(
        "cave_notify_copy", callback(lambda event: copies.append(event.data["notification_id"]))
    )
    return copies


async def reload(home: Home) -> None:
    assert await home.hass.config_entries.async_reload(home.entry.entry_id)
    await home.hass.async_block_till_done(wait_background_tasks=True)


async def without_the_script(home: Home, level: int) -> None:
    assert await async_setup_component(home.hass, "persistent_notification", {})
    await home.start(at(1, 8), stub=False)
    await home.poll(storm(level, 12))


async def test_a_severe_one_is_sent_again_after_a_reload_and_then_no_more(
    home: Home, hass_storage: dict[str, Any]
) -> None:
    copies = phone_copies(home.hass)
    await without_the_script(home, 3)
    assert unsure(hass_storage) == [True]

    # Its end moves: the mark is not lost by the next save, and nothing is told again.
    await home.poll(storm(3, 13))
    await home.go(at(1, 8, 30).replace(second=30))
    assert unsure(hass_storage) == [True]
    await add_package(home.hass)
    await home.poll(storm(3, 13))
    assert copies == []

    await reload(home)
    await home.poll(storm(3, 13))
    assert copies == ["cave_dwd_storm"]
    assert unsure(hass_storage) == [False]

    await reload(home)
    await home.poll(storm(3, 13))
    assert copies == ["cave_dwd_storm"]


async def test_one_of_level_2_is_not_sent_again(home: Home, hass_storage: dict[str, Any]) -> None:
    copies = phone_copies(home.hass)
    await without_the_script(home, 2)
    assert unsure(hass_storage) == [False]
    await add_package(home.hass)
    await reload(home)
    await home.poll(storm(2, 12))
    assert copies == []


@pytest.mark.parametrize("over", ["cancelled", "replaced"])
async def test_nothing_is_left_of_one_that_is_over_or_reached_a_phone(
    home: Home, hass_storage: dict[str, Any], over: str
) -> None:
    await without_the_script(home, 3)
    runtime = home.entry.runtime_data
    assert list(runtime._unsent) == ["cave_dwd_storm"]

    if over == "cancelled":
        await home.poll()
        await home.poll()
    else:
        await add_package(home.hass)
        await home.poll(storm(4, 12))

    assert runtime._unsent == {}
    assert True not in unsure(hass_storage)


async def spin(home: Home) -> None:
    """Let what is ready run, without waiting for what hangs."""
    for _ in range(50):
        # A moment of real time: asyncio's own timers stand still while the clock is frozen.
        await asyncio.get_running_loop().run_in_executor(None, time.sleep, 0.002)


@pytest.mark.parametrize("way", ["the script is turned off", "Home Assistant stops"])
async def test_one_whose_run_is_stopped_while_it_waits_stays_unsure(
    home: Home, hass_storage: dict[str, Any], way: str
) -> None:
    """The script runs one call after the other: the warning's waits behind another one, which
    never ends."""
    hass = home.hass
    assert await async_setup_component(hass, "persistent_notification", {})
    await home.start(at(1, 8, 0).replace(second=30), stub=False)

    def change(package: dict[str, Any]) -> None:
        hang = {"wait_for_trigger": [{"trigger": "event", "event_type": "never"}]}
        package["script"]["cave_notify"]["sequence"].insert(0, hang)

    await load_package(hass, settle=False, change=change)
    copies = phone_copies(hass)
    home.freezer.tick(5)  # past the package's first evaluation
    data = {"title": "Title", "message": "Text"}
    hass.async_create_task(hass.services.async_call("script", "cave_notify", data, blocking=True))
    await spin(home)
    home.service.warnings = [storm(3, 20)]
    assert home.dwd is not None
    hass.async_create_task(home.dwd.runtime_data.async_refresh())
    for _ in range(20):
        await spin(home)
        if hass_storage.get(STORE, {}).get("data", {}).get("events"):
            break
    await spin(home)

    if way == "the script is turned off":
        script = {"entity_id": "script.cave_notify"}
        hass.async_create_task(
            hass.services.async_call("script", "turn_off", script, blocking=True)
        )
        await spin(home)
    else:
        hass.set_state(CoreState.stopping)
        hass.bus.async_fire_internal(EVENT_HOMEASSISTANT_STOP)
        await spin(home)
        hass.set_state(CoreState.final_write)
        hass.bus.async_fire_internal(EVENT_HOMEASSISTANT_FINAL_WRITE)
        await spin(home)

    assert unsure(hass_storage) == [True]
    assert copies == []
    hass.set_state(CoreState.running)
    hass.bus.async_fire("never")
    await spin(home)


async def test_one_whose_second_recipient_is_cut_off_by_a_stop_stays_unsure(
    home: Home, hass_storage: dict[str, Any]
) -> None:
    """The first call works, so the message counts as sent; the second hangs when Home Assistant
    stops."""
    hass = home.hass
    hang = {
        "if": "{{ notify_service == 'notify.mobile_app_two' }}",
        "then": [{"action": "test.hang"}],
    }
    script = {"cave_notify": {"mode": "queued", "sequence": [hang]}}
    assert await async_setup_component(hass, "persistent_notification", {})
    assert await async_setup_component(hass, "script", {"script": script})
    never, called = asyncio.Event(), asyncio.Event()

    async def wait(call: ServiceCall) -> None:
        called.set()
        await never.wait()

    hass.services.async_register("test", "hang", wait)
    await home.start(at(1, 8), TWO, stub=False)
    home.freezer.tick(5)
    home.service.warnings = [storm(3, 20)]
    assert home.dwd is not None
    hass.async_create_task(home.dwd.runtime_data.async_refresh())
    for _ in range(20):
        await spin(home)
        if called.is_set():
            break
    assert called.is_set()

    hass.set_state(CoreState.stopping)
    hass.bus.async_fire_internal(EVENT_HOMEASSISTANT_STOP)
    await spin(home)
    hass.set_state(CoreState.final_write)
    hass.bus.async_fire_internal(EVENT_HOMEASSISTANT_FINAL_WRITE)
    await spin(home)

    assert unsure(hass_storage) == [True]
    never.set()
    hass.set_state(CoreState.running)
    await spin(home)
