"""The costs' messages in the household's language (WP73, concept section 15.3): what reaches
the phone, the persistent notifications and the problem sensor."""

from __future__ import annotations

from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from pytest_homeassistant.common import (
    async_capture_events,
    async_mock_service,
)

from custom_components.cave_costs import texts as costs_texts
from custom_components.cave_costs.const import DOMAIN
from custom_components.cave_costs.language import written
from tests.cave_costs.rig import call, start_costs
from tests.cave_costs.synthetic import at, config_data
from tests.cave_costs.test_notifications import (
    HELPER,
    REMINDER,
    answer,
    clock,  # noqa: F401  (fixture)
    move_to,
    shown,
    started,
)

SETTING = "input_select.cave_message_language"
PROBLEM = "binary_sensor.cave_costs_problem"
WHY = "„abc“ ist keine Zahl"


def problems(hass: HomeAssistant) -> list[str]:
    found = hass.states.get(PROBLEM)
    assert found is not None
    return list(found.attributes["messages"])


async def test_the_phone_and_the_problem_sensor_speak_german(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    sent: list[ServiceCall] = async_mock_service(hass, "notify", "mobile_app_pixel")
    hass.states.async_set(SETTING, "Deutsch")
    await started(hass, "notify.mobile_app_pixel")
    sent.clear()
    await move_to(hass, freezer, at(2026, 2, 1, 9, 5))
    first = sent[0].data
    request = (
        "Wohnzimmer Fenster: Lies den aktuellen Wert des Heizkostenverteilers 90000001 ab "
        "(den Wert ohne Buchstaben)."
    )
    assert (first["title"], first["message"]) == ("Heizkosten: Ablesung", request)
    action, later = first["data"]["actions"]
    assert [action["title"], action["textInputButtonTitle"], later["title"]] == [
        "Wert eingeben",
        "Speichern",
        "Später",
    ]
    assert action["textInputPlaceholder"] == "Aktueller Wert"

    await answer(hass, action["action"], "abc")
    assert sent[-1].data["message"] == f"Nicht gespeichert: {WHY}. {request}"
    sentence = f"Wohnzimmer Fenster: Ein am Handy eingegebener Wert wurde nicht gespeichert: {WHY}"
    assert problems(hass) == [sentence]

    # The setting changes what the sensor shows, at once.
    hass.states.async_set(SETTING, "English")
    await hass.async_block_till_done()
    assert "is not a number" in problems(hass)[0]
    hass.states.async_set(SETTING, "Deutsch")
    await hass.async_block_till_done()
    assert problems(hass) == [sentence]

    # And the refused value is read back with its words.
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert problems(hass) == [sentence]


async def test_the_persistent_reminder_is_german(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    hass.states.async_set(SETTING, "Deutsch")
    await started(hass, "")
    await move_to(hass, freezer, at(2026, 2, 1, 9, 5))
    message = shown(hass)[REMINDER]
    assert message.startswith("Lies den aktuellen Wert jedes Heizkostenverteilers ab")
    assert "[Werte eingeben](/cave-heating/costs)" in message


async def test_the_missing_reference_date_value_is_asked_for_in_german(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Without a phone: the persistent request, with the reference date written in German."""
    hass.states.async_set(SETTING, "Deutsch")
    hass.states.async_set(HELPER, "")
    freezer.move_to(at(2025, 12, 20, 12))
    await start_costs(hass, config_data())
    await call(
        hass,
        "record_reading",
        radiator="living_window",
        value=1380,
        time=at(2025, 12, 1).isoformat(),
    )
    await move_to(hass, freezer, at(2026, 1, 1, 9, 5))
    await call(hass, "record_reading", radiator="living_window", value=4)
    await move_to(hass, freezer, at(2026, 1, 1, 12))
    assert shown(hass)["cave_costs_reference_living_window"] == (
        "Wohnzimmer Fenster: Für die Ablesung nach dem Stichtag (31.12.2025) fehlt der "
        "Stichtagswert (den das Display nach „M“ zeigt). Gib ihn im Formular der "
        "Kostenansicht ein: [Eingeben](/cave-heating/costs)."
    )


@pytest.mark.parametrize(
    ("source", "word"), [("phone", "Handy"), ("dashboard", "Dashboard"), ("radio", "Funk")]
)
def test_where_a_reading_came_from_is_a_word_of_the_language(source: str, word: str) -> None:
    said = costs_texts.source(source)
    assert written(said, "de") == word
    assert str(said) == source


ROUGH = "sensor.cave_costs_home_cost_this_period"
CALCULATOR = "sensor.cave_costs_calculator"


def costs_states(hass: HomeAssistant) -> dict[str, tuple[str, dict[str, Any]]]:
    return {
        entity: (found.state, dict(found.attributes))
        for entity in hass.states.async_entity_ids()
        if "cave_costs" in entity and (found := hass.states.get(entity)) is not None
    }


async def test_the_cards_sentences_follow_the_setting_and_nothing_else_changes(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Work package 79, step 3: each attribute is written once, with no message, no new reading
    and no changed number."""
    hass.states.async_set(SETTING, "English")
    hass.states.async_set(HELPER, "")
    freezer.move_to(at(2025, 12, 20, 12))
    await start_costs(hass, config_data(advance_payment={"monthly": 85}))
    for radiator in ("living_window", "bedroom_wall", "bathroom_towel"):
        for day, value in ((at(2025, 2, 1), 100), (at(2025, 3, 1), 180)):
            await call(hass, "record_reading", radiator=radiator, value=value, time=day.isoformat())
    refused = await call(hass, "calculate", change="eco_temperature", amount=-1)
    await hass.async_block_till_done()
    english = costs_states(hass)
    assert "cannot foretell a refund" in english[ROUGH][1]["note"]
    assert english[CALCULATOR][1]["missing"] == refused["missing"]
    assert "reading interval(s)" in refused["missing"][0]

    events = async_capture_events(hass, "state_changed")
    services = async_capture_events(hass, "call_service")
    notes = shown(hass)
    hass.states.async_set(SETTING, "Deutsch")
    await hass.async_block_till_done()

    german = costs_states(hass)
    assert german[ROUGH][1]["note"].startswith("Grobe Euro verteilen die Vorauszahlung")
    assert german[ROUGH][1]["parts"][0]["source"] == "Vorauszahlung"
    assert "Ableseabschnitte mit Gradstunden" in german[CALCULATOR][1]["missing"][0]
    assert {key: state for key, (state, _) in german.items()} == {
        key: state for key, (state, _) in english.items()
    }
    written_again = [
        event.data["entity_id"] for event in events if "cave_costs" in event.data["entity_id"]
    ]
    assert sorted(written_again) == sorted(set(written_again))
    assert set(written_again) == {key for key in english if german[key] != english[key]}
    assert services == []
    assert shown(hass) == notes
    for key, (_state, attributes) in english.items():
        assert numbers(german[key][1]) == numbers(attributes), key

    # The service answers in the setting's language too.
    again = await call(hass, "calculate", change="eco_temperature", amount=-1)
    assert again["missing"] == german[CALCULATOR][1]["missing"]

    hass.states.async_set(SETTING, "English")
    await hass.async_block_till_done()
    assert costs_states(hass) == english


def numbers(value: object) -> list[object]:
    """Every number in ``value``, in order: sentences aside, a change of the language leaves
    them."""
    if isinstance(value, dict):
        return [found for item in value.values() for found in numbers(item)]
    if isinstance(value, list):
        return [found for item in value for found in numbers(item)]
    return [value] if isinstance(value, int | float) else []
