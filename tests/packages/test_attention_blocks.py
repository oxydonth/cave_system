"""Each of the five "Cave attention" sensors is updated on its own.

One of them is broken, with a template that raises in its own computation, and something for
every one of the five to report is then set up in the home.
"""

from datetime import timedelta
from typing import Any
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util.yaml import load_yaml_dict
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from tests.packages.helpers import (
    PACKAGE,
    Shown,
    advance,
    idle,
    load_package,
    room,
    set_helper,
)

# The sensor's name to the variable that holds what it lists.
ENTRIES = {
    "battery": "battery_entries",
    "unavailable": "unavailable_entries",
    "windows": "window_entries",
    "humidity": "humidity_entries",
    "problems": "problem_entries",
}
TITLES = {
    "battery": "Low battery",
    "unavailable": "Device unavailable",
    "windows": "Window left open",
    "humidity": "High humidity",
    "problems": "Heating problem",
}
BATTERY = {"device_class": "battery", "unit_of_measurement": "%", "friendly_name": "Hall contact"}


@pytest.fixture
def phone(hass: HomeAssistant) -> list[ServiceCall]:
    return async_mock_service(hass, "notify", "test_phone")


def _something_for_each(hass: HomeAssistant) -> None:
    """One thing for every sensor to report."""
    hass.states.async_set("sensor.hall_contact_battery", "5", BATTERY)
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test", "contact")}, name="Contact"
    )
    er.async_get(hass).async_get_or_create(
        "sensor", "test", "contact", device_id=device.id, suggested_object_id="contact"
    )
    hass.states.async_set("sensor.contact", "unavailable")
    hass.states.async_set("binary_sensor.cave_hall_window_open", "on")
    room(hass, "Bathroom", "bathroom", 85)
    hass.states.async_set("binary_sensor.cave_hall_problem", "on", {"messages": ["valve"]})


async def _load(hass: HomeAssistant, freezer: FrozenDateTimeFactory, **kwargs: Any) -> Shown:
    shown = await load_package(hass, freezer, **kwargs)
    await set_helper(hass, "cave_notify_service", "notify.test_phone")
    for helper in ("unavailable_minutes", "window_open_minutes", "problem_minutes"):
        await set_helper(hass, f"cave_notify_{helper}", "1")
    return shown


def _checks(shown: Shown) -> list[str]:
    return sorted(key for key in shown.current if key.startswith("cave_check_"))


@pytest.mark.parametrize("broken", list(ENTRIES))
async def test_one_broken_sensor_leaves_the_other_four_working_and_is_named(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    phone: list[ServiceCall],
    expected_errors: list[str],
    broken: str,
) -> None:
    def break_it(package: dict[str, Any]) -> None:
        computed = [block["variables"] for block in package["template"]]
        (variables,) = [v for v in computed if ENTRIES[broken] in v]
        variables[ENTRIES[broken]] = "{{ 1 / 0 }}"

    expected_errors.append("(?s).*division by zero.*")
    shown = await _load(hass, freezer, change=break_it)
    _something_for_each(hass)
    await advance(hass, freezer, 4)

    others = {kind for kind in ENTRIES if kind != broken}
    for kind in others:
        assert hass.states.get(f"sensor.cave_attention_{kind}").state == "1", kind
    assert sorted(call.data["title"] for call in phone) == sorted(TITLES[k] for k in others)
    assert shown.titles == sorted([*(TITLES[k] for k in others), "Check not working"])
    assert _checks(shown) == [f"cave_check_{broken}"]
    assert TITLES[broken] in shown.current[f"cave_check_{broken}"]["message"]


async def test_a_sensor_that_starts_to_fail_keeps_what_it_listed_and_is_named(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    phone: list[ServiceCall],
    expected_errors: list[str],
) -> None:
    """A heating problem whose messages are not a list cannot be worded."""
    expected_errors.append("(?s).*'int' object is not iterable.*")
    shown = await _load(hass, freezer)
    _something_for_each(hass)
    await advance(hass, freezer, 3)
    sensor = "sensor.cave_attention_problems"
    before = hass.states.get(sensor)
    assert list(before.attributes["entries"]) == ["binary_sensor.cave_hall_problem"]
    told = len(phone)

    hass.states.async_set("binary_sensor.cave_hall_problem", "on", {"messages": 5})
    hass.states.async_set("sensor.hall_contact_battery", "80", BATTERY)
    await advance(hass, freezer, 4)

    assert hass.states.get(sensor).attributes == before.attributes
    assert "Heating problem" in shown.titles  # not dismissed
    assert "Low battery" not in shown.titles  # and the others still follow the home
    assert _checks(shown) == ["cave_check_problems"]
    assert len(phone) == told  # the note is for the UI only


async def test_a_jump_of_the_clock_names_no_check(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, phone: list[ServiceCall]
) -> None:
    shown = await _load(hass, freezer)
    freezer.tick(timedelta(hours=3))
    async_fire_time_changed(hass)
    await idle(hass)
    await advance(hass, freezer, 4)

    assert _checks(shown) == []


async def test_all_five_stopping_together_is_told(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, expected_errors: list[str]
) -> None:
    def break_all(package: dict[str, Any]) -> None:
        for block in package["template"]:
            (name,) = [key for key in block["variables"] if key in ENTRIES.values()]
            block["variables"][name] = "{{ 1 / 0 }}"

    expected_errors.append("(?s).*division by zero.*")
    shown = await _load(hass, freezer, change=break_all)
    await advance(hass, freezer, 4)

    assert _checks(shown) == sorted(f"cave_check_{kind}" for kind in ENTRIES)


async def test_the_automation_turned_on_after_a_pause_names_no_check(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, phone: list[ServiceCall]
) -> None:
    shown = await _load(hass, freezer)
    target = {"entity_id": "automation.cave_notify_about_what_needs_attention"}
    await hass.services.async_call("automation", "turn_off", target, blocking=True)
    await advance(hass, freezer, 10)
    await hass.services.async_call("automation", "turn_on", target, blocking=True)
    await advance(hass, freezer, 4)

    assert _checks(shown) == []


async def test_a_reload_of_the_templates_names_no_check(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, phone: list[ServiceCall]
) -> None:
    shown = await _load(hass, freezer)
    await advance(hass, freezer, 3)
    package = load_yaml_dict(str(PACKAGE))
    with patch(
        "homeassistant.config.load_yaml_config_file",
        return_value={"template": package["template"]},
    ):
        await hass.services.async_call("template", "reload", blocking=True)
    await advance(hass, freezer, 4)

    assert hass.states.get("sensor.cave_attention_problems").state == "0"
    assert _checks(shown) == []


async def test_the_checks_go_on_when_the_notice_cannot_be_sent(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, expected_errors: list[str]
) -> None:
    def no_script(package: dict[str, Any]) -> None:
        del package["script"]["cave_notify"]
        computed = [block["variables"] for block in package["template"]]
        (variables,) = [v for v in computed if "problem_entries" in v]
        variables["problem_entries"] = "{{ 1 / 0 }}"

    expected_errors.append("(?s).*(division by zero|cave_notify).*")
    await _load(hass, freezer, change=no_script)
    await advance(hass, freezer, 5)  # the notice now fails at every check
    hass.states.async_set("sensor.hall_contact_battery", "5", BATTERY)
    await advance(hass, freezer, 2)

    assert hass.states.get("sensor.cave_attention_battery").state == "1"
