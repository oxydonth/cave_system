"""No step of ``script.cave_notify`` or ``script.cave_notify_clear`` waits (work package 119).

Every integration shares the two scripts, which run one call after the other, and some give a call
only a limited time. So each must be over before the event loop has had a turn, whatever a phone
does: the phones are served by an automation that no sender waits for."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from pytest_homeassistant.common import async_fire_time_changed

from tests.packages.helpers import START, load_package

PHONE = "notify.mobile_app_one"
NOTE = {
    "title": "Title",
    "message": "Text",
    "notification_id": "cave_test",
    "tag": "cave_test",
    "actions": [{"action": "A", "title": "Done"}],
    "tv": True,
}
REMOVAL = {"notification_id": "cave_test", "tag": "cave_test"}


@pytest.fixture
def expected_lingering_tasks() -> bool:
    """The phone that never answers is left behind."""
    return True


def finishes_at_once(call: Any) -> bool:
    """Run ``call`` by hand: it is over at its first step, or it has given the loop a turn."""
    try:
        call.send(None)
    except StopIteration:
        return True
    call.close()
    return False


async def spin() -> None:
    for _ in range(50):
        await asyncio.sleep(0)


@pytest.mark.parametrize("phone", [None, PHONE])
@pytest.mark.parametrize(
    ("script", "data"), [("cave_notify", NOTE), ("cave_notify_clear", REMOVAL)]
)
async def test_the_script_is_over_without_waiting(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    script: str,
    data: dict[str, Any],
    phone: str | None,
) -> None:
    reached = asyncio.Event()
    stuck = asyncio.Event()

    async def never_returns(_call: ServiceCall) -> None:
        reached.set()
        await stuck.wait()

    hass.services.async_register("notify", "mobile_app_one", never_returns)
    freezer.move_to(START)
    await load_package(hass, settle=False)
    if phone is not None:
        data = {**data, "notify_service": phone}

    try:
        for _ in range(2):  # the second call, while the phone still hangs on the first
            call = hass.services.async_call("script", script, data, blocking=True)
            assert finishes_at_once(call), f"a step of script.{script} waits"
            if phone is not None:
                await spin()
                assert reached.is_set(), "the phone is not reached, so nothing is shown here"
    finally:  # let a step that waits end, or Home Assistant waits for it for ever
        stuck.set()
        freezer.tick(60)
        async_fire_time_changed(hass)
        await spin()
