"""A notification's tag and its removal from the phone: ``script.cave_notify``'s field ``tag`` and
``script.cave_notify_clear`` (concept section 6).

The tag goes to the notify action of ``input_text.cave_notify_service`` only when that is the
Home Assistant phone app's (``notify.mobile_app_...``), under ``data``, as the buttons do. A clear
removes the persistent notification by its id and sends that app ``clear_notification`` with the
tag; any other notify action would show that message as text, so it gets nothing. The last tests
run the window-open reminder of the real ``cave_heating`` through the real package to the phone.
"""

from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from pytest_homeassistant.common import async_mock_service

from tests.cave_heating.fakes import FakeHome, config, room
from tests.packages.helpers import Shown, advance, idle, load_package, set_helper

PHONE_APP = "mobile_app_test_phone"
TAG = "cave_heating_window_bathroom"
SNOOZE = {"action": "CAVE_HEATING_WINDOW_SNOOZE:bathroom|1", "title": "Remind me in 15 min"}
CLEAR = {"message": "clear_notification", "data": {"tag": TAG}}


@pytest.fixture
async def shown(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Shown:
    return await load_package(hass, freezer)


@pytest.fixture
def app(hass: HomeAssistant) -> list[ServiceCall]:
    """The phone app's notify action, recording its calls."""
    return async_mock_service(hass, "notify", PHONE_APP)


@pytest.fixture
def other(hass: HomeAssistant) -> list[ServiceCall]:
    """A notify action that is not the phone app's, recording its calls."""
    return async_mock_service(hass, "notify", "test_phone")


async def call(hass: HomeAssistant, script: str, **data: Any) -> None:
    await hass.services.async_call("script", script, data, blocking=True)
    await idle(hass)


# --- the tag ----------------------------------------------------------------------------------


async def test_the_phone_app_gets_the_tag_beside_the_buttons(
    hass: HomeAssistant, shown: Shown, app: list[ServiceCall]
) -> None:
    await set_helper(hass, "cave_notify_service", f"notify.{PHONE_APP}")
    await call(hass, "cave_notify", title="Window open", message="Bad: open", tag=TAG)
    await call(
        hass, "cave_notify", title="Window open", message="Bad: open", tag=TAG, actions=[SNOOZE]
    )
    assert [c.data for c in app] == [
        {"title": "Window open", "message": "Bad: open", "data": {"tag": TAG}},
        {
            "title": "Window open",
            "message": "Bad: open",
            "data": {"actions": [SNOOZE], "tag": TAG},
        },
    ]


async def test_another_notify_action_never_sees_the_tag(
    hass: HomeAssistant, shown: Shown, other: list[ServiceCall]
) -> None:
    await set_helper(hass, "cave_notify_service", "notify.test_phone")
    await call(hass, "cave_notify", title="Window open", message="Bad: open", tag=TAG)
    assert [c.data for c in other] == [{"title": "Window open", "message": "Bad: open"}]


# --- the clear --------------------------------------------------------------------------------


async def test_a_clear_removes_it_from_the_ui_and_from_the_phone_app(
    hass: HomeAssistant, shown: Shown, app: list[ServiceCall]
) -> None:
    await set_helper(hass, "cave_notify_service", PHONE_APP)
    await call(
        hass, "cave_notify", title="Window open", message="Bad: open", notification_id=TAG, tag=TAG
    )
    assert TAG in shown.current
    await call(hass, "cave_notify_clear", notification_id=TAG, tag=TAG)
    assert TAG not in shown.current
    assert [c.data for c in app][1:] == [CLEAR]


@pytest.mark.parametrize("helper", ["notify.test_phone", ""])
async def test_a_clear_sends_nothing_to_another_notify_action_or_none(
    hass: HomeAssistant,
    shown: Shown,
    other: list[ServiceCall],
    app: list[ServiceCall],
    helper: str,
) -> None:
    """No stray "clear_notification" text: only the persistent notification is removed."""
    await set_helper(hass, "cave_notify_service", helper)
    await call(
        hass, "cave_notify", title="Window open", message="Bad: open", notification_id=TAG, tag=TAG
    )
    sent = len(other)
    await call(hass, "cave_notify_clear", notification_id=TAG, tag=TAG)
    assert TAG not in shown.current
    assert len(other) == sent, "nothing after the copy"
    assert app == []


async def test_a_clear_without_a_tag_removes_it_from_the_ui_only(
    hass: HomeAssistant, shown: Shown, app: list[ServiceCall]
) -> None:
    await set_helper(hass, "cave_notify_service", f"notify.{PHONE_APP}")
    await call(hass, "cave_notify", title="Backup", message="Done", notification_id="cave_backup")
    await call(hass, "cave_notify_clear", notification_id="cave_backup")
    assert "cave_backup" not in shown.current
    assert [c.data["message"] for c in app] == ["Done"]


# --- the window-open reminder of the real cave_heating, to the phone ------------------------------

CONTACT = "binary_sensor.bad_fenster_window"


async def reminder_home(home: FakeHome, freezer: FrozenDateTimeFactory, helper: str) -> Shown:
    """The guest bathroom with a contact and the reminder, the package, the helper set."""
    home.set(CONTACT, "off")
    await home.thermostat("climate.bad_heizung", target=21.0, current=20.0)
    await home.start(
        config(
            room("bathroom", "climate.bad_heizung", name="Bad", windows=[CONTACT]),
            window_reminder={},
            timing={"debounce": 0},
        )
    )
    shown = await load_package(home.hass, freezer)
    await set_helper(home.hass, "cave_notify_service", helper)
    return shown


async def test_closing_the_window_removes_the_reminder_from_the_phone(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, app: list[ServiceCall]
) -> None:
    shown = await reminder_home(home, freezer, f"notify.{PHONE_APP}")
    home.set(CONTACT, "on")
    await advance(hass, freezer, 21)
    (reminder,) = [c.data for c in app]
    assert reminder["data"]["tag"] == TAG
    assert TAG in shown.current
    home.set(CONTACT, "off")
    await advance(hass, freezer, 1)
    assert [c.data for c in app][1:] == [CLEAR]
    assert TAG not in shown.current


async def test_a_window_closed_before_its_reminder_sends_the_phone_nothing(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, app: list[ServiceCall]
) -> None:
    await reminder_home(home, freezer, f"notify.{PHONE_APP}")
    home.set(CONTACT, "on")
    await advance(hass, freezer, 5)
    home.set(CONTACT, "off")
    await advance(hass, freezer, 1)
    assert app == []


async def test_closing_the_window_sends_another_notify_action_no_clear(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, other: list[ServiceCall]
) -> None:
    shown = await reminder_home(home, freezer, "notify.test_phone")
    home.set(CONTACT, "on")
    await advance(hass, freezer, 21)
    assert [c.data["title"] for c in other] == ["Window open"]
    assert "data" not in other[0].data
    home.set(CONTACT, "off")
    await advance(hass, freezer, 1)
    assert len(other) == 1, "no clear_notification as text"
    assert TAG not in shown.current, "removed from the UI"


async def test_a_repeat_replaces_the_last_reminder_on_the_phone(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, app: list[ServiceCall]
) -> None:
    """The same tag on each reminder of an opening: the phone app shows the latest only."""
    await reminder_home(home, freezer, f"notify.{PHONE_APP}")
    home.set(CONTACT, "on")
    await advance(hass, freezer, 51)
    assert [c.data["data"]["tag"] for c in app] == [TAG, TAG]
