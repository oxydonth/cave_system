"""A recipient of its own: ``script.cave_notify``'s field ``notify_service`` (concept section 6).

The copy goes to the notify action named there instead of the one in
``input_text.cave_notify_service``, with the same text, and the buttons and the tag go along only
to the Home Assistant phone app's (``notify.mobile_app_...``), whoever names it. The persistent
notification is created as always. Without the field, or with it empty, the helper decides, as
every notification did before. The last tests run the airing reminder of the real ``cave_heating``
with two recipients through the real package.
"""

import asyncio
import logging
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from pytest_homeassistant.common import async_mock_service

from tests.cave_heating.fakes import FakeHome
from tests.packages.helpers import Shown, advance, idle, load_package, set_helper

PHONE_A = "mobile_app_phone_a"
PHONE_B = "mobile_app_phone_b"
OTHER = "test_phone"
OPEN_DASHBOARD = {"action": "URI", "title": "Open dashboard", "uri": "/cave-heating/room-bedroom"}
TAG = "cave_heating_airing"
CLEAR = {"message": "clear_notification", "data": {"tag": TAG}}


@pytest.fixture
async def shown(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Shown:
    return await load_package(hass, freezer)


@pytest.fixture
def phone_a(hass: HomeAssistant) -> list[ServiceCall]:
    return async_mock_service(hass, "notify", PHONE_A)


@pytest.fixture
def phone_b(hass: HomeAssistant) -> list[ServiceCall]:
    return async_mock_service(hass, "notify", PHONE_B)


@pytest.fixture
def other(hass: HomeAssistant) -> list[ServiceCall]:
    return async_mock_service(hass, "notify", OTHER)


async def notify(hass: HomeAssistant, **data: Any) -> None:
    await hass.services.async_call("script", "cave_notify", data, blocking=True)
    await idle(hass)


PLAIN = {"title": "Airing", "message": "Air the rooms"}
WITH_BUTTON = {"actions": [OPEN_DASHBOARD], "tag": TAG, "notification_id": TAG}


async def test_the_named_action_gets_the_copy_and_the_helper_none(
    hass: HomeAssistant, shown: Shown, phone_a: list[ServiceCall], phone_b: list[ServiceCall]
) -> None:
    await set_helper(hass, "cave_notify_service", f"notify.{PHONE_A}")
    await notify(hass, **PLAIN, notify_service=f"notify.{PHONE_B}")
    assert [c.data for c in phone_b] == [PLAIN]
    assert phone_a == []
    assert shown.messages == ["Air the rooms"], "the persistent notification as always"


@pytest.mark.parametrize("name", [f"notify.{PHONE_B}", PHONE_B, f"  notify.{PHONE_B} "])
async def test_the_name_may_come_with_or_without_the_prefix_and_spaces(
    hass: HomeAssistant, shown: Shown, phone_b: list[ServiceCall], name: str
) -> None:
    await notify(hass, **PLAIN, notify_service=name)
    assert [c.data for c in phone_b] == [PLAIN]


async def test_it_works_with_the_helper_empty(
    hass: HomeAssistant, shown: Shown, phone_b: list[ServiceCall]
) -> None:
    await notify(hass, **PLAIN, notify_service=f"notify.{PHONE_B}")
    assert len(phone_b) == 1


async def test_an_absent_name_leaves_the_helper_in_charge(
    hass: HomeAssistant,
    shown: Shown,
    phone_a: list[ServiceCall],
    phone_b: list[ServiceCall],
) -> None:
    await set_helper(hass, "cave_notify_service", f"notify.{PHONE_A}")
    await notify(hass, **PLAIN, notify_service=None)
    await notify(hass, **PLAIN)
    assert [c.data for c in phone_a] == [PLAIN, PLAIN]
    assert phone_b == []


@pytest.mark.parametrize("bad", ["", "   ", "unknown", "None", 123, True, [], {"a": 1}])
async def test_an_invalid_name_is_refused_with_a_log_line_and_never_the_default_phone(
    hass: HomeAssistant,
    shown: Shown,
    phone_a: list[ServiceCall],
    caplog: pytest.LogCaptureFixture,
    bad: Any,
) -> None:
    await set_helper(hass, "cave_notify_service", f"notify.{PHONE_A}")
    await notify(hass, **PLAIN, notify_service=bad)
    assert phone_a == [], "the helper's phone is not used instead"
    assert shown.messages == ["Air the rooms"]
    assert any(
        "The notify_service of a notification is" in r.getMessage()
        and "is not a notify action" in r.getMessage()
        for r in caplog.records
    )


async def test_without_the_field_the_helper_decides_as_before(
    hass: HomeAssistant, shown: Shown, phone_a: list[ServiceCall], other: list[ServiceCall]
) -> None:
    await set_helper(hass, "cave_notify_service", f"notify.{PHONE_A}")
    await notify(hass, **PLAIN, **WITH_BUTTON)
    assert [c.data for c in phone_a] == [
        {**PLAIN, "data": {"actions": [OPEN_DASHBOARD], "tag": TAG}}
    ]
    assert other == []


async def test_the_phone_app_named_gets_the_buttons_and_the_tag(
    hass: HomeAssistant, shown: Shown, phone_b: list[ServiceCall]
) -> None:
    await notify(hass, **PLAIN, **WITH_BUTTON, notify_service=f"notify.{PHONE_B}")
    assert [c.data for c in phone_b] == [
        {**PLAIN, "data": {"actions": [OPEN_DASHBOARD], "tag": TAG}}
    ]


async def test_another_notify_action_named_gets_the_text_without_buttons_or_tag(
    hass: HomeAssistant, shown: Shown, other: list[ServiceCall], phone_a: list[ServiceCall]
) -> None:
    """Also when the helper names the phone app: the rule follows the action the copy goes to."""
    await set_helper(hass, "cave_notify_service", f"notify.{PHONE_A}")
    await notify(hass, **PLAIN, **WITH_BUTTON, notify_service=f"notify.{OTHER}")
    assert [c.data for c in other] == [PLAIN]
    assert phone_a == []


async def test_the_phone_app_named_gets_the_buttons_although_the_helper_names_another(
    hass: HomeAssistant, shown: Shown, other: list[ServiceCall], phone_b: list[ServiceCall]
) -> None:
    await set_helper(hass, "cave_notify_service", f"notify.{OTHER}")
    await notify(hass, **PLAIN, **WITH_BUTTON, notify_service=PHONE_B)
    assert [c.data["data"]["actions"] for c in phone_b] == [[OPEN_DASHBOARD]]
    assert other == []


@pytest.mark.parametrize(
    "value", ["script.cave_notify", "homeassistant.restart", "light.turn_on", "..", "notify."]
)
@pytest.mark.timeout(30, func_only=True)
async def test_a_named_action_that_is_not_a_notify_action_is_logged_and_never_run(
    hass: HomeAssistant,
    shown: Shown,
    phone_a: list[ServiceCall],
    caplog: pytest.LogCaptureFixture,
    value: str,
) -> None:
    other = async_mock_service(hass, "light", "turn_on")
    restarts = async_mock_service(hass, "homeassistant", "restart")
    await set_helper(hass, "cave_notify_service", f"notify.{PHONE_A}")
    await notify(hass, **PLAIN, notify_service=value)
    assert shown.messages == ["Air the rooms"]
    assert phone_a == [], "the helper is not used instead: the caller asked for another recipient"
    assert other == []
    assert restarts == []
    assert any(
        "The notify_service of a notification is" in record.getMessage()
        and "is not a notify action" in record.getMessage()
        for record in caplog.records
    )


async def test_copy_false_sends_nothing_also_to_a_named_action(
    hass: HomeAssistant, shown: Shown, phone_b: list[ServiceCall]
) -> None:
    await notify(hass, **PLAIN, copy=False, notify_service=f"notify.{PHONE_B}")
    assert phone_b == []
    assert shown.messages == ["Air the rooms"]


async def test_a_clear_without_a_recipient_goes_where_the_helper_points(
    hass: HomeAssistant, shown: Shown, phone_a: list[ServiceCall], phone_b: list[ServiceCall]
) -> None:
    await set_helper(hass, "cave_notify_service", f"notify.{PHONE_A}")
    await clear(hass, notification_id=TAG, tag=TAG)
    assert [c.data for c in phone_a] == [CLEAR]
    assert phone_b == []


@pytest.mark.parametrize("value", [f"notify.{PHONE_B}", PHONE_B])
async def test_a_clear_with_a_recipient_goes_to_that_phone_only(
    hass: HomeAssistant,
    shown: Shown,
    phone_a: list[ServiceCall],
    phone_b: list[ServiceCall],
    value: str,
) -> None:
    await set_helper(hass, "cave_notify_service", f"notify.{PHONE_A}")
    await clear(hass, tag=TAG, notify_service=value)
    assert [c.data for c in phone_b] == [CLEAR]
    assert phone_a == []


@pytest.mark.parametrize("value", ["", "None", None, "light.turn_on", "script.cave_notify"])
async def test_a_clear_with_a_recipient_that_is_no_notify_action(
    hass: HomeAssistant,
    shown: Shown,
    phone_a: list[ServiceCall],
    caplog: pytest.LogCaptureFixture,
    value: str | None,
) -> None:
    """None is the field left out; anything else given is logged and never the helper's."""
    other = async_mock_service(hass, "light", "turn_on")
    await set_helper(hass, "cave_notify_service", f"notify.{PHONE_A}")
    await clear(hass, tag=TAG, notify_service=value)
    assert [c.data for c in phone_a] == ([CLEAR] if value is None else [])
    assert other == []
    logged = [
        r
        for r in caplog.records
        if r.levelno == logging.WARNING and "Nothing was removed" in r.getMessage()
    ]
    assert len(logged) == (0 if value is None else 1)


async def test_a_clear_with_an_unusable_helper_logs_nothing_as_before(
    hass: HomeAssistant, shown: Shown, caplog: pytest.LogCaptureFixture
) -> None:
    """Only a recipient of its own is logged for a clear: the helper's is logged by the copy."""
    await set_helper(hass, "cave_notify_service", "light.turn_on")
    await clear(hass, tag=TAG)
    assert "Nothing was removed" not in caplog.text


async def test_a_clear_for_another_notify_action_sends_and_logs_nothing(
    hass: HomeAssistant, shown: Shown, caplog: pytest.LogCaptureFixture
) -> None:
    other = async_mock_service(hass, "notify", "test_phone")
    await clear(hass, tag=TAG, notify_service="notify.test_phone")
    assert other == []
    assert "Nothing was removed" not in caplog.text


async def clear(hass: HomeAssistant, **data: Any) -> None:
    await hass.services.async_call("script", "cave_notify_clear", data, blocking=True)
    await idle(hass)


# --- the airing reminder through the real package ---------------------------------------------


async def airing_home(home: FakeHome, freezer: FrozenDateTimeFactory, **block: Any) -> None:
    """Two rooms with damp walls and dry air outside, the package, and the reminder due at 04:05
    local time (the clock of this directory starts at 04:00:30)."""
    from tests.cave_heating.test_airing_ha import PHONE, PLAN_A, PLAN_B, TRV_A, TRV_B, heating
    from tests.cave_heating.test_airing_ha import readings as airing_readings

    for plan in (PLAN_A, PLAN_B):
        home.set(plan, "off")
    home.set(PHONE, "home")
    airing_readings(home)
    await home.thermostat(TRV_A, target=15.0, current=17.0)
    await home.thermostat(TRV_B, target=15.0, current=17.0)
    await home.start(heating(airing={"time": "04:05", "catch_up_until": "04:30"} | block))
    await load_package(home.hass, freezer)


async def test_the_airing_reminder_reaches_each_recipient_and_the_button_only_the_phone_app(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    app_a = async_mock_service(hass, "notify", "mobile_app_phone_a")
    app_b = async_mock_service(hass, "notify", "mobile_app_phone_b")
    group = async_mock_service(hass, "notify", "family_group")
    helper = async_mock_service(hass, "notify", "mobile_app_helper_phone")
    await airing_home(
        home,
        freezer,
        recipients=[
            "notify.mobile_app_phone_a",
            "notify.family_group",
            "notify.mobile_app_phone_b",
        ],
    )
    await set_helper(hass, "cave_notify_service", "notify.mobile_app_helper_phone")
    await advance(hass, freezer, 6)
    assert [call.data["title"] for call in app_a + app_b + group] == ["Airing"] * 3
    button = {"action": "URI", "title": "Open dashboard", "uri": "/cave-heating/room-room_b"}
    for app in (app_a, app_b):
        (call,) = app
        assert call.data["data"] == {"actions": [button], "tag": "cave_heating_airing"}
    (plain,) = group
    assert "data" not in plain.data, "another notify action gets the text without the button"
    assert plain.data["message"] == app_a[0].data["message"]
    assert helper == [], "named recipients are not also sent to the helper's action"
    await advance(hass, freezer, 60)
    assert len(app_a) == len(app_b) == len(group) == 1


async def test_without_recipients_the_airing_reminder_goes_where_every_notification_goes(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    helper = async_mock_service(hass, "notify", "mobile_app_helper_phone")
    await airing_home(home, freezer)
    await set_helper(hass, "cave_notify_service", "notify.mobile_app_helper_phone")
    await advance(hass, freezer, 6)
    (call,) = helper
    assert call.data["title"] == "Airing"
    assert call.data["data"]["actions"][0]["title"] == "Open dashboard"


@pytest.mark.parametrize("kind", ["copies", "clears"])
async def test_ten_messages_at_once_reach_ten_slow_phones(
    hass: HomeAssistant, shown: Shown, kind: str, caplog: pytest.LogCaptureFixture
) -> None:
    """The limits of the two scripts and of the copies' automation: none of the 100 is dropped
    while the phones take their time."""
    answer = asyncio.Event()
    received: list[tuple[str, str]] = []

    async def slow(call: ServiceCall) -> None:
        await answer.wait()
        said = call.data["data"]["tag"] if kind == "clears" else call.data["message"]
        received.append((call.service, said))

    phones = [f"mobile_app_slow_{number}" for number in range(10)]
    for phone in phones:
        hass.services.async_register("notify", phone, slow)
    messages = [f"message_{number}" for number in range(10)]

    async def send(phone: str, message: str) -> None:
        script, data = (
            ("cave_notify_clear", {"tag": message})
            if kind == "clears"
            else ("cave_notify", {"title": "Title", "message": message})
        )
        await hass.services.async_call(
            "script", script, {**data, "notify_service": f"notify.{phone}"}, blocking=True
        )

    await asyncio.gather(*(send(phone, message) for message in messages for phone in phones))
    answer.set()
    await idle(hass)
    assert sorted(received) == sorted((phone, message) for message in messages for phone in phones)
    assert "Maximum number of runs exceeded" not in caplog.text
    assert "Already running" not in caplog.text
