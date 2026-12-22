"""The language of the notification package's titles and texts (WP73, concept section 6)."""

from __future__ import annotations

import re
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import EVENT_HOMEASSISTANT_START, EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import HomeAssistant, State
from homeassistant.util.yaml.loader import load_yaml_dict
from pytest_homeassistant.common import async_mock_service, mock_restore_cache_with_extra_data

from tests.packages.helpers import (
    PACKAGE,
    advance,
    idle,
    in_area,
    load_package,
    room,
    set_helper,
)
from tests.packages.test_restarts_and_limits import add_device

ENGLISH_WORDS = re.compile(
    r"\b(the|is|are|not|and|has|have|been|cannot|with|for|of|to|than|since|until|open)\b",
    re.IGNORECASE,
)
PLACEHOLDER = re.compile(r"%\((\w+)\)s")


def table() -> dict[str, dict[str, str]]:
    return load_yaml_dict(str(PACKAGE))["template"][0]["variables"]["texts"]


def test_every_text_is_in_both_languages_with_the_same_values() -> None:
    wrong = [
        key
        for key, entry in table().items()
        if set(entry) != {"en", "de"}
        or sorted(PLACEHOLDER.findall(entry["en"])) != sorted(PLACEHOLDER.findall(entry["de"]))
    ]
    assert table()
    assert not wrong


def test_no_german_text_has_english_words_left() -> None:
    left = {
        key: entry["de"]
        for key, entry in table().items()
        if ENGLISH_WORDS.search(PLACEHOLDER.sub("", entry["de"]))
    }
    assert not left


SETTING = "input_select.cave_message_language"
BATTERY = {"device_class": "battery", "unit_of_measurement": "%", "friendly_name": "Hall 100% {x}"}
SENSOR = "sensor.hall_battery"


async def choose(hass: HomeAssistant, language: str) -> None:
    await hass.services.async_call(
        "input_select",
        "select_option",
        {"entity_id": SETTING, "option": language},
        blocking=True,
    )
    await idle(hass)


async def test_the_setting_exists_and_starts_as_english(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    await load_package(hass, freezer)
    setting = hass.states.get(SETTING)
    assert setting is not None
    assert setting.state == "English"
    assert setting.attributes["options"] == ["English", "Deutsch"]


async def test_a_battery_is_told_in_german_and_a_change_of_language_sends_nothing(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    phone = async_mock_service(hass, "notify", "test_phone")
    shown = await load_package(hass, freezer)
    await set_helper(hass, "cave_notify_service", "notify.test_phone")
    await choose(hass, "Deutsch")
    hass.states.async_set(SENSOR, "12.5", BATTERY)
    await advance(hass, freezer, 1)
    text = "Hall 100% {x}: nur noch 12,5 %"
    assert shown.titles == ["Batterie schwach"]
    assert shown.messages == [text]
    (call,) = phone
    assert (call.data["title"], call.data["message"]) == ("Batterie schwach", text)
    await choose(hass, "English")
    await advance(hass, freezer, 3)
    assert len(phone) == 1
    assert shown.messages == [text]


@pytest.mark.parametrize("sent", [True, False])
async def test_after_a_restart_an_entry_is_shown_as_it_was_sent(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, sent: bool
) -> None:
    """With the attribute ``sent`` of this release, and without it, as an older release left it,
    when the sentence of now is shown."""
    phone = async_mock_service(hass, "notify", "test_phone")
    hass.states.async_set(SENSOR, "12", BATTERY)
    entries = {SENSOR: "the entry as it stands"}
    attributes: dict[str, Any] = {"entries": entries}
    if sent:
        attributes["sent"] = {SENSOR: ["Batterie schwach", "wie gesendet"]}
    state = State("sensor.cave_attention_battery", "1", attributes)
    extra = {"native_value": "1", "native_unit_of_measurement": None}
    mock_restore_cache_with_extra_data(hass, [(state, extra)])
    shown = await load_package(hass)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_START)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await idle(hass)
    expected = (
        ("Batterie schwach", "wie gesendet")
        if sent
        else ("Low battery", "Hall 100% {x} is at 12 %")
    )
    assert (shown.titles, shown.messages) == ([expected[0]], [expected[1]])
    assert phone == []


async def test_many_at_once_are_one_german_summary_with_a_german_button(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    phone = async_mock_service(hass, "notify", "mobile_app_one")
    await load_package(hass, freezer)
    await set_helper(hass, "cave_notify_service", "notify.mobile_app_one")
    await choose(hass, "Deutsch")
    for number in range(4):
        hass.states.async_set(f"sensor.battery_{number}", "5", BATTERY)
    await advance(hass, freezer, 1)
    (call,) = phone
    assert call.data["title"] == "Batterie schwach"
    assert call.data["message"].startswith("4 neu: ")
    assert [button["title"] for button in call.data["data"]["actions"]] == ["Dashboard öffnen"]


async def test_every_kind_keeps_the_title_it_was_sent_with(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """The title kept in ``sent``, which a restart shows again; and the German numbers."""
    await load_package(hass, freezer)
    await choose(hass, "Deutsch")
    hass.states.async_set(SENSOR, "5", BATTERY)
    add_device(hass, "Lampe", {"sensor.lamp": "unavailable"})
    room(hass, "Wohnzimmer", "living_room", humidity=72.5)
    in_area(hass, "binary_sensor.cave_living_room_window_open", "Wohnzimmer")
    in_area(hass, "binary_sensor.cave_living_room_problem", "Wohnzimmer")
    hass.states.async_set("binary_sensor.cave_living_room_window_open", "on")
    hass.states.async_set("binary_sensor.cave_living_room_problem", "on")
    await advance(hass, freezer, 75)
    titles = {
        kind: sorted({title for title, _ in attribute(hass, kind, "sent").values()})
        for kind in ("battery", "unavailable", "windows", "humidity", "problems")
    }
    assert titles == {
        "battery": ["Batterie schwach"],
        "unavailable": ["Gerät nicht erreichbar"],
        "windows": ["Fenster noch offen"],
        "humidity": ["Hohe Luftfeuchte"],
        "problems": ["Heizungsproblem"],
    }
    (humid,) = attribute(hass, "humidity", "entries").values()
    assert humid == "Wohnzimmer: 72,5 % Luftfeuchte. Lüfte den Raum."
    (problem,) = attribute(hass, "problems", "entries").values()
    assert problem == "Wohnzimmer: etwas stimmt nicht, sieh nach"


def attribute(hass: HomeAssistant, kind: str, name: str) -> Any:
    found = hass.states.get(f"sensor.cave_attention_{kind}")
    assert found is not None
    return found.attributes[name]
