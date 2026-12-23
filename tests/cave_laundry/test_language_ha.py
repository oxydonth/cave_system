"""The laundry's messages in the household's language, and its recipients (WP73, L4, L8)."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_mock_service

from custom_components.cave_laundry.schema import ConfigError, parse
from tests.cave_laundry.test_integration import (
    BUTTON,
    FILE,
    PROBLEM,
    SENSOR,
    Home,
    home,  # noqa: F401  (fixture)
)

SETTING = "input_select.cave_message_language"
ONE = "notify.mobile_app_one"
TWO = "notify.mobile_app_two"


def two_phones() -> dict[str, Any]:
    return {**FILE, "recipients": [ONE, TWO]}


async def test_a_run_is_told_in_german_and_a_change_of_language_sends_nothing(
    hass: HomeAssistant,
    home: Home,  # noqa: F811
) -> None:
    sent = async_mock_service(hass, "script", "cave_notify")
    hass.states.async_set(SETTING, "Deutsch")
    await home.start()
    await home.run_to_done()
    (call,) = sent
    ended = int(dt_util.utcnow().timestamp())
    assert call.data == {
        "title": "Wäsche",
        "message": "Waschmaschine ist fertig: 31 Min., 0,9 kWh.",
        "notification_id": "cave_laundry_washing_machine",
        "actions": [
            {"action": f"CAVE_LAUNDRY_EMPTIED:washing_machine|{ended}", "title": "Ausgeräumt"}
        ],
        "tv": True,
    }
    hass.states.async_set(SETTING, "English")
    await hass.async_block_till_done()
    assert len(sent) == 1
    assert home.state(SENSOR) == "done"
    # The button of the German message still works.
    hass.bus.async_fire(
        "mobile_app_notification_action", {"action": call.data["actions"][0]["action"]}
    )
    await hass.async_block_till_done()
    assert home.state(SENSOR) == "idle"


async def test_the_problem_sensor_speaks_the_language_chosen_now(
    hass: HomeAssistant,
    home: Home,  # noqa: F811
) -> None:
    async_mock_service(hass, "script", "cave_notify")
    await home.start()
    await home.power(3000.0, then=600)
    english = home.attribute(PROBLEM, "messages")
    assert " the " in english[0]
    hass.states.async_set(SETTING, "Deutsch")
    await hass.async_block_till_done()
    german = home.attribute(PROBLEM, "messages")
    assert len(german) == len(english)
    assert german != english
    assert " the " not in german[0]


async def test_each_recipient_gets_the_message_once_with_its_button(
    hass: HomeAssistant,
    home: Home,  # noqa: F811
) -> None:
    sent = async_mock_service(hass, "script", "cave_notify")
    await home.start(two_phones())
    await home.run_to_done()
    assert [call.data["notify_service"] for call in sent] == [ONE, TWO]
    assert all(call.data["actions"] for call in sent)
    assert {call.data["notification_id"] for call in sent} == {"cave_laundry_washing_machine"}
    action = sent[1].data["actions"][0]["action"]
    for _ in range(2):  # a second press does no harm
        hass.bus.async_fire("mobile_app_notification_action", {"action": action})
        await hass.async_block_till_done()
    assert home.state(SENSOR) == "idle"


@pytest.mark.parametrize("content", [FILE, {**FILE, "recipients": []}])
async def test_without_recipients_the_helpers_phone_gets_it(
    hass: HomeAssistant,
    home: Home,  # noqa: F811
    content: dict[str, Any],
) -> None:
    sent = async_mock_service(hass, "script", "cave_notify")
    await home.start(content)
    await home.run_to_done()
    (call,) = sent
    assert "notify_service" not in call.data


async def test_one_recipient_that_fails_does_not_keep_it_from_the_other(
    hass: HomeAssistant,
    home: Home,  # noqa: F811
) -> None:
    reached: list[str] = []

    async def script(call: ServiceCall) -> None:
        if call.data["notify_service"] == ONE:
            raise ValueError("that phone is gone")
        reached.append(call.data["notify_service"])

    hass.services.async_register("script", "cave_notify", script)
    await home.start(two_phones())
    await home.run_to_done()
    assert reached == [TWO]
    assert home.notifications() == {}
    assert home.state(BUTTON) is not None


@pytest.mark.parametrize(
    ("recipients", "said"),
    [
        ("notify.one", "must be a list"),
        (["light.hall"], "must be a notify action"),
        (["mobile_app_one"], "must be a notify action"),
        ([ONE, ONE], "is listed twice"),
    ],
)
def test_a_recipient_that_is_no_notify_action_or_twice_is_refused(
    recipients: Any, said: str
) -> None:
    with pytest.raises(ConfigError) as caught:
        parse({**FILE, "recipients": recipients})
    assert said in str(caught.value)
    assert "recipients" in str(caught.value)
