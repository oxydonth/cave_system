"""Buttons on the phone (work package 41): ``script.cave_notify``'s field ``actions``.

The buttons go to the notify action of ``input_text.cave_notify_service`` only when that is the
Home Assistant phone app's (``notify.mobile_app_...``), in the format both its Android and its iOS
version read; any other notify action gets the title and the message alone, exactly as without
buttons, and the persistent notification never shows them. The package's own "Low battery",
"Device unavailable" and "Heating problem" offer "Open dashboard", a link to the heating
dashboard's maintenance view; the others offer none. The last tests run the window-open
reminder of the real ``cave_heating`` through the real package to the phone and back.
"""

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from tests.cave_heating.fakes import FakeHome, config, room
from tests.packages.helpers import (
    Shown,
    advance,
    idle,
    in_area,
    load_package,
    set_helper,
    set_humidity,
)
from tools.render_dashboard import render_file

PHONE_APP = "mobile_app_test_phone"
OPEN_DASHBOARD = {"action": "URI", "title": "Open dashboard", "uri": "/cave-heating/maintenance"}
SNOOZE = {"action": "CAVE_HEATING_WINDOW_SNOOZE:bathroom|1", "title": "Remind me in 15 min"}
STOP = {"action": "CAVE_HEATING_WINDOW_STOP:bathroom|1", "title": "Stop reminding"}
BATTERY = {"device_class": "battery", "unit_of_measurement": "%"}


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


async def notify(hass: HomeAssistant, **data: Any) -> None:
    await hass.services.async_call("script", "cave_notify", data, blocking=True)
    await idle(hass)


# --- the script -------------------------------------------------------------------------------


@pytest.mark.parametrize("helper", [f"notify.{PHONE_APP}", PHONE_APP])
async def test_the_phone_app_gets_the_buttons_and_the_ui_the_plain_notification(
    hass: HomeAssistant, shown: Shown, app: list[ServiceCall], helper: str
) -> None:
    await set_helper(hass, "cave_notify_service", helper)
    await notify(hass, title="Window open", message="Bad: open", actions=[SNOOZE, STOP])
    assert [call.data for call in app] == [
        {"title": "Window open", "message": "Bad: open", "data": {"actions": [SNOOZE, STOP]}}
    ]
    (notification,) = shown.current.values()
    assert (notification["title"], notification["message"]) == ("Window open", "Bad: open")


async def test_another_notify_action_gets_the_plain_message_as_without_buttons(
    hass: HomeAssistant, shown: Shown, other: list[ServiceCall], app: list[ServiceCall]
) -> None:
    await set_helper(hass, "cave_notify_service", "notify.test_phone")
    await notify(hass, title="Window open", message="Bad: open", actions=[SNOOZE, OPEN_DASHBOARD])
    await notify(hass, title="Window open", message="Bad: open")
    assert [call.data for call in other] == [{"title": "Window open", "message": "Bad: open"}] * 2
    assert app == []


async def test_without_buttons_the_phone_app_gets_the_plain_message(
    hass: HomeAssistant, shown: Shown, app: list[ServiceCall]
) -> None:
    await set_helper(hass, "cave_notify_service", f"notify.{PHONE_APP}")
    await notify(hass, title="Backup", message="Done")
    await notify(hass, title="Backup", message="Done", actions=[])
    assert [call.data for call in app] == [{"title": "Backup", "message": "Done"}] * 2


async def test_copy_false_sends_nothing_also_with_buttons(
    hass: HomeAssistant, shown: Shown, app: list[ServiceCall]
) -> None:
    await set_helper(hass, "cave_notify_service", f"notify.{PHONE_APP}")
    await notify(hass, title="Window open", message="Bad: open", copy=False, actions=[SNOOZE])
    assert app == []
    assert shown.messages == ["Bad: open"]


async def test_the_buttons_are_cut_to_what_both_apps_read(
    hass: HomeAssistant, shown: Shown, app: list[ServiceCall]
) -> None:
    """At most three (Android's limit), each with `action` and `title`, and `uri` only for the
    action URI; a button without them is left out, anything else in a button is dropped."""
    await set_helper(hass, "cave_notify_service", f"notify.{PHONE_APP}")
    offered = [
        "not a button",
        {"title": "No action"},
        {"action": "A", "title": ""},
        {"action": "URI", "title": "No address"},
        {**SNOOZE, "destructive": True, "uri": "/elsewhere", "behavior": "textInput"},
        {**OPEN_DASHBOARD, "icon": "sfsymbols:house"},
        STOP,
        {"action": "FOURTH", "title": "Fourth"},
    ]
    await notify(hass, title="T", message="M", actions=offered)
    assert [call.data["data"]["actions"] for call in app] == [[SNOOZE, OPEN_DASHBOARD, STOP]]


@pytest.mark.parametrize("actions", ["Open dashboard", {"action": "A", "title": "B"}, 3])
async def test_actions_that_are_not_a_list_send_the_plain_message(
    hass: HomeAssistant, shown: Shown, app: list[ServiceCall], actions: Any
) -> None:
    await set_helper(hass, "cave_notify_service", f"notify.{PHONE_APP}")
    await notify(hass, title="T", message="M", actions=actions)
    assert [call.data for call in app] == [{"title": "T", "message": "M"}]


# --- the package's own notifications ------------------------------------------------------------


def _device(hass: HomeAssistant, name: str, states: dict[str, str]) -> None:
    """A device with entities in the given states, registered the way an integration does."""
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test", name)}, name=name
    )
    for entity_id, state in states.items():
        domain, object_id = entity_id.split(".")
        er.async_get(hass).async_get_or_create(
            domain,
            "test",
            f"{name}_{object_id}",
            suggested_object_id=object_id,
            device_id=device.id,
        )
        hass.states.async_set(entity_id, state)


async def test_a_low_battery_offers_open_dashboard(
    hass: HomeAssistant, shown: Shown, app: list[ServiceCall], freezer: FrozenDateTimeFactory
) -> None:
    await set_helper(hass, "cave_notify_service", f"notify.{PHONE_APP}")
    hass.states.async_set("sensor.hall_battery", "12", {**BATTERY, "friendly_name": "Hall"})
    await advance(hass, freezer, 1)
    assert [call.data for call in app] == [
        {
            "title": "Low battery",
            "message": "Hall is at 12 %",
            "data": {"actions": [OPEN_DASHBOARD]},
        }
    ]


async def test_an_unavailable_device_offers_open_dashboard(
    hass: HomeAssistant, shown: Shown, app: list[ServiceCall], freezer: FrozenDateTimeFactory
) -> None:
    await set_helper(hass, "cave_notify_service", f"notify.{PHONE_APP}")
    _device(hass, "Bedroom contact", {"binary_sensor.bedroom_contact": "off"})
    await advance(hass, freezer, 1)
    hass.states.async_set("binary_sensor.bedroom_contact", "unavailable")
    await advance(hass, freezer, 61)
    assert [call.data["title"] for call in app] == ["Device unavailable"]
    assert app[0].data["data"] == {"actions": [OPEN_DASHBOARD]}


async def test_a_heating_problem_offers_open_dashboard(
    hass: HomeAssistant, shown: Shown, app: list[ServiceCall], freezer: FrozenDateTimeFactory
) -> None:
    await set_helper(hass, "cave_notify_service", f"notify.{PHONE_APP}")
    in_area(hass, "binary_sensor.cave_bedroom_problem", "Schlafzimmer")
    hass.states.async_set("binary_sensor.cave_bedroom_problem", "off")
    await advance(hass, freezer, 1)
    hass.states.async_set("binary_sensor.cave_bedroom_problem", "on", {"messages": ["Broken"]})
    await advance(hass, freezer, 11)
    assert [call.data for call in app] == [
        {
            "title": "Heating problem",
            "message": "Schlafzimmer: Broken",
            "data": {"actions": [OPEN_DASHBOARD]},
        }
    ]


async def test_a_window_left_open_and_high_humidity_offer_no_button(
    hass: HomeAssistant, shown: Shown, app: list[ServiceCall], freezer: FrozenDateTimeFactory
) -> None:
    await set_helper(hass, "cave_notify_service", f"notify.{PHONE_APP}")
    in_area(hass, "binary_sensor.cave_bad_window_open", "Bad")
    hass.states.async_set("binary_sensor.cave_bad_window_open", "off")
    in_area(hass, "climate.cave_bad", "Bad")
    set_humidity(hass, "bad", 50)
    await advance(hass, freezer, 1)
    hass.states.async_set("binary_sensor.cave_bad_window_open", "on")
    set_humidity(hass, "bad", 80)
    await advance(hass, freezer, 31)
    assert sorted(call.data["title"] for call in app) == ["High humidity", "Window left open"]
    assert all("data" not in call.data for call in app)


async def test_a_summary_of_many_carries_the_kinds_button(
    hass: HomeAssistant, shown: Shown, app: list[ServiceCall], freezer: FrozenDateTimeFactory
) -> None:
    await set_helper(hass, "cave_notify_service", f"notify.{PHONE_APP}")
    for number in range(4):
        hass.states.async_set(f"sensor.contact_{number}_battery", "5", BATTERY)
    await advance(hass, freezer, 1)
    assert len(shown.current) == 4
    (summary,) = [call.data for call in app]
    assert summary["message"].startswith("4 new: ")
    assert summary["data"] == {"actions": [OPEN_DASHBOARD]}


async def test_open_dashboard_leads_to_the_maintenance_view_of_the_heating_dashboard(
    tmp_path: Path,
) -> None:
    """The link's path is the dashboard's URL path (concept section 4.5) and the path of the
    generated view that lists batteries, unavailable devices and problems."""
    dashboard_path, view_path = OPEN_DASHBOARD["uri"].strip("/").split("/")
    configuration = (Path(__file__).parents[2] / "homeassistant" / "configuration.yaml").read_text(
        encoding="utf-8"
    )
    assert f"\n    {dashboard_path}:\n      mode: yaml\n" in configuration
    source = tmp_path / "heating.yaml"
    source.write_text(yaml.safe_dump(config(room("living_room", "climate.trv"))), encoding="utf-8")
    views = yaml.safe_load(render_file(source))["views"]
    (view,) = [view for view in views if view.get("path") == view_path]
    assert view["title"] == "Maintenance"


# --- the window-open reminder of the real cave_heating, to the phone and back ---------------------

CONTACT = "binary_sensor.bad_fenster_window"
MIN = timedelta(minutes=1)


async def reminder_home(home: FakeHome, freezer: FrozenDateTimeFactory) -> list[ServiceCall]:
    """The guest bathroom with a contact and the reminder, the package, the phone app named."""
    app = async_mock_service(home.hass, "notify", PHONE_APP)
    home.set(CONTACT, "off")
    await home.thermostat("climate.bad_heizung", target=21.0, current=20.0)
    await home.start(
        config(
            room("bathroom", "climate.bad_heizung", name="Bad", windows=[CONTACT]),
            window_reminder={},
            timing={"debounce": 0},
        )
    )
    await load_package(home.hass, freezer)
    await set_helper(home.hass, "cave_notify_service", f"notify.{PHONE_APP}")
    return app


def pressed(hass: HomeAssistant, action: str) -> None:
    """A button pressed on the phone, as the app reports it (Android adds the notification's
    own data, iOS does not; neither matters)."""
    hass.bus.async_fire("mobile_app_notification_action", {"action": action})


async def test_a_reminders_buttons_reach_the_phone_and_remind_me_in_15_min_works(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    app = await reminder_home(home, freezer)
    home.set(CONTACT, "on")
    await advance(hass, freezer, 21)
    (first,) = [call.data for call in app]
    assert first["title"] == "Window open"
    actions = first["data"]["actions"]
    assert [button["title"] for button in actions] == ["Remind me in 15 min", "Stop reminding"]
    assert actions[0]["action"].startswith("CAVE_HEATING_WINDOW_SNOOZE:bathroom|")
    pressed(hass, actions[0]["action"])
    await advance(hass, freezer, 14)
    assert len(app) == 1
    await advance(hass, freezer, 2)
    assert len(app) == 2, "15 minutes after the press, not 30 after the reminder"


async def test_stop_reminding_from_the_phone_ends_the_openings_reminders(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    app = await reminder_home(home, freezer)
    home.set(CONTACT, "on")
    await advance(hass, freezer, 21)
    pressed(hass, app[0].data["data"]["actions"][1]["action"])
    await advance(hass, freezer, 120)
    assert len(app) == 1
