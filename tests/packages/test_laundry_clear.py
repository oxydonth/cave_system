"""The laundry's messages taken off every recipient's phone, through the real notification
package down to the phone apps' notify actions (concept sections 6 and 17.3, L4; issue #245)."""

from __future__ import annotations

from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant.common import async_mock_service

import custom_components.cave_laundry  # noqa: F401  (import-time side effect, see conftest.py)
from tests.cave_laundry.test_clear import EMPTIED, ONE, TAG, two_phones
from tests.cave_laundry.test_integration import SENSOR, Home
from tests.packages.helpers import failed_copy, idle, load_package, set_helper

CLEAR = {"message": "clear_notification", "data": {"tag": TAG}}
RAISED = "that phone cannot be reached"


def failed_clear(reason: str) -> list[str]:
    """``failed_copy``'s patterns for the automation's step that removes, its third."""
    return [p.replace("step 2", "step 3").replace("pos 2", "pos 3") for p in failed_copy(reason)]


@pytest.mark.parametrize("first", ["answers", "raises", "is missing"])
async def test_emptied_on_one_phone_takes_the_message_off_the_other(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    expected_errors: list[str],
    first: str,
) -> None:
    attempts: list[dict[str, Any]] = []

    async def fails(call: ServiceCall) -> None:
        attempts.append(dict(call.data))
        raise HomeAssistantError(RAISED)

    one: list[ServiceCall] = []
    if first == "answers":
        one = async_mock_service(hass, "notify", "mobile_app_one")
    elif first == "raises":
        hass.services.async_register("notify", "mobile_app_one", fails)
        expected_errors += failed_copy(RAISED) + failed_clear(RAISED)
    else:
        missing = f"Action {ONE} not found"
        expected_errors += failed_copy(missing) + failed_clear(missing)
    two = async_mock_service(hass, "notify", "mobile_app_two")
    helpers = async_mock_service(hass, "notify", "mobile_app_helper")
    await load_package(hass)
    home = Home(hass, freezer)
    await home.start(two_phones())
    await set_helper(hass, "cave_notify_service", "notify.mobile_app_helper")
    await home.run_to_done()
    await idle(hass)
    (message,) = [c.data for c in two]
    assert message["data"]["tag"] == TAG
    hass.bus.async_fire(EMPTIED, {"action": message["data"]["actions"][0]["action"]})
    await idle(hass)
    assert home.state(SENSOR) == "idle"
    assert [c.data for c in two][1:] == [CLEAR]
    if first == "answers":
        assert [c.data for c in one][1:] == [CLEAR]
    if first == "raises":
        assert attempts[1:] == [CLEAR]
    assert helpers == [], "the helper's phone is not one of the recipients"
    assert home.notifications() == {}
