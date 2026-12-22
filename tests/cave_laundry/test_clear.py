"""The laundry's messages leave every recipient's phone once the machine is emptied or runs again
(concept section 17.3, L4; issue #245).

The tests use a stand-in for the scripts and record what the laundry asks of them;
``tests/packages/test_laundry_clear.py`` runs the real notification package down to the phones."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, ServiceCall
from pytest_homeassistant.common import async_fire_time_changed, async_mock_service

from tests.cave_laundry.test_integration import (
    BUTTON,
    FILE,
    SENSOR,
    Home,
    home,  # noqa: F401  (fixture)
)

ONE = "notify.mobile_app_one"
TWO = "notify.mobile_app_two"
TAG = "cave_laundry_washing_machine"
CLEARED = [{"tag": TAG, "notify_service": ONE}, {"tag": TAG, "notify_service": TWO}]
EMPTIED = "mobile_app_notification_action"


def two_phones(**changes: Any) -> dict[str, Any]:
    washer, dryer = FILE["machines"]
    return {**FILE, "recipients": [ONE, TWO], "machines": [{**washer, **changes}, dryer]}


def scripts(hass: HomeAssistant) -> tuple[list[ServiceCall], list[ServiceCall]]:
    return (
        async_mock_service(hass, "script", "cave_notify"),
        async_mock_service(hass, "script", "cave_notify_clear"),
    )


@pytest.mark.parametrize("way", ["dashboard", "phone", "next run", "twelve hours"])
async def test_every_end_of_done_clears_every_recipients_phone(
    hass: HomeAssistant,
    home: Home,  # noqa: F811
    way: str,
) -> None:
    sent, cleared = scripts(hass)
    await home.start(two_phones())
    await home.run_to_done()
    assert [call.data["tag"] for call in sent] == [TAG, TAG]
    assert cleared == []
    if way == "dashboard":
        await hass.services.async_call("button", "press", {"entity_id": BUTTON}, blocking=True)
    elif way == "phone":
        hass.bus.async_fire(EMPTIED, {"action": sent[0].data["actions"][0]["action"]})
    elif way == "next run":
        await home.power(200.0, then=60)
    else:
        await home.tick(12 * 3600)
    await hass.async_block_till_done()
    assert home.state(SENSOR) == ("running" if way == "next run" else "idle")
    assert [dict(call.data) for call in cleared] == CLEARED


async def test_switching_the_machine_off_clears_every_recipients_phone_once(
    hass: HomeAssistant,
    home: Home,  # noqa: F811
) -> None:
    """With off_power, also across a reload (L7); run_to_done leaves the machine on at 0.5 W."""
    _, cleared = scripts(hass)
    await home.start(two_phones(off_power=0.3))
    await home.run_to_done()
    await hass.config_entries.async_reload(home.entry().entry_id)
    await hass.async_block_till_done()
    await home.power(0.0, then=239)
    assert home.state(SENSOR) == "done"
    assert cleared == []
    await home.tick(1)
    assert home.state(SENSOR) == "idle"
    assert [dict(call.data) for call in cleared] == CLEARED
    await home.tick(13 * 3600)
    assert len(cleared) == len(CLEARED)


async def test_a_reminder_has_the_same_tag_and_each_machine_its_own(
    hass: HomeAssistant,
    home: Home,  # noqa: F811
) -> None:
    sent, _ = scripts(hass)
    await home.start(two_phones(remind_after="00:30:00"))
    await home.run_to_done()
    await home.tick(30 * 60)
    assert [call.data["tag"] for call in sent] == [TAG] * 4
    await home.power(4000.0, then=600, entity="sensor.trockner_power")
    others = {call.data["tag"] for call in sent[4:]}
    assert others == {"cave_laundry_dryer_overload"}


async def test_without_recipients_nothing_is_tagged_or_cleared(
    hass: HomeAssistant,
    home: Home,  # noqa: F811
) -> None:
    sent, cleared = scripts(hass)
    await home.start()
    await home.run_to_done()
    await hass.services.async_call("button", "press", {"entity_id": BUTTON}, blocking=True)
    await hass.async_block_till_done()
    assert home.state(SENSOR) == "idle"
    assert "tag" not in sent[0].data
    assert cleared == []


async def test_a_clear_that_fails_for_one_recipient_still_reaches_the_other(
    hass: HomeAssistant,
    home: Home,  # noqa: F811
) -> None:
    scripts(hass)
    reached: list[str] = []

    async def clear(call: ServiceCall) -> None:
        if call.data["notify_service"] == ONE:
            raise ValueError("that phone is gone")
        reached.append(call.data["notify_service"])

    hass.services.async_register("script", "cave_notify_clear", clear)
    await home.start(two_phones())
    await home.run_to_done()
    await hass.services.async_call("button", "press", {"entity_id": BUTTON}, blocking=True)
    await hass.async_block_till_done()
    assert reached == [TWO]
    assert home.state(SENSOR) == "idle"


async def test_emptied_while_the_message_goes_out_clears_after_the_last_copy(
    hass: HomeAssistant,
    home: Home,  # noqa: F811
) -> None:
    order: list[tuple[str, str]] = []
    release = asyncio.Event()

    async def send(call: ServiceCall) -> None:
        if call.data["notify_service"] == ONE:
            await release.wait()
        order.append(("copy", call.data["notify_service"]))

    async def clear(call: ServiceCall) -> None:
        order.append(("clear", call.data["notify_service"]))

    hass.services.async_register("script", "cave_notify", send)
    hass.services.async_register("script", "cave_notify_clear", clear)
    await home.start(two_phones())
    await home.power(200.0, then=60)
    await home.tick(30 * 60)
    home.set_power(0.5)
    await hass.async_block_till_done()
    home.freezer.tick(10 * 60)
    async_fire_time_changed(hass)
    for _ in range(20):
        await asyncio.sleep(0)
    assert home.state(SENSOR) == "done"
    hass.data["entity_components"]["button"].get_entity(BUTTON).runtime.emptied("washing_machine")
    for _ in range(20):
        await asyncio.sleep(0)
    release.set()
    await hass.async_block_till_done()
    assert order == [("copy", ONE), ("copy", TWO), ("clear", ONE), ("clear", TWO)]


async def test_a_hold_that_ran_out_while_down_clears_once_home_assistant_has_started(
    hass: HomeAssistant,
    home: Home,  # noqa: F811
) -> None:
    _, cleared = scripts(hass)
    await home.start(two_phones())
    await home.run_to_done()
    entry = home.entry()
    assert await hass.config_entries.async_unload(entry.entry_id)
    home.freezer.tick(13 * 3600)
    hass.set_state(CoreState.starting)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert home.state(SENSOR) == "idle"
    assert cleared == [], "nothing may be there yet to hear it"
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert [dict(call.data) for call in cleared] == CLEARED
