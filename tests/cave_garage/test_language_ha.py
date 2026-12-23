"""The garage door's messages in the household's language (WP73, concept section 13.3): what a
change of language, a restart and an older release's stored problem do."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant.common import async_capture_events

from custom_components.cave_garage import binary_sensor, logic
from custom_components.cave_garage import texts as garage_texts
from custom_components.cave_garage.const import DOMAIN
from custom_components.cave_garage.language import written
from tests.cave_garage.fakes import BASE, Garage
from tests.cave_garage.test_integration import (
    BUTTON,
    COVER,
    PROBLEM,
    garage,  # noqa: F401  (fixture)
    state,
)

SETTING = "input_select.cave_message_language"
STATE = "cave_garage.state"


def shown(hass: HomeAssistant) -> list[str]:
    found = hass.states.get(PROBLEM)
    assert found is not None
    return list(found.attributes["messages"])


async def restart(hass: HomeAssistant, garage: Garage) -> None:  # noqa: F811
    """A reload with a changed file is a start of the door."""
    garage.write({**BASE, "open_alert_after": 300})
    await hass.services.async_call(DOMAIN, "reload", blocking=True)
    await garage.advance(21)


async def test_a_problem_in_german_stays_one_problem_over_a_change_and_a_restart(
    hass: HomeAssistant,
    garage: Garage,  # noqa: F811
) -> None:
    hass.states.async_set(SETTING, "Deutsch")
    await garage.async_start(BASE)
    await garage.open()  # the fake door does not move
    await garage.advance(10)
    (german,) = shown(hass)
    (message,) = garage.messages("cave_garage_problem")
    assert german in message
    assert " the " not in message
    assert "G2" in message
    titles = {
        call.data["title"]
        for call in garage.notified
        if call.data.get("notification_id") == "cave_garage_problem"
    }
    assert titles == {"Garagentor"}
    # A refused command quotes the problem that stands, in the language of the setting.
    with pytest.raises(ServiceValidationError) as caught:
        await garage.open()
    assert german in caught.value.translation_placeholders["messages"]
    # What an older release reads: the English sentences, as texts.
    stored: dict[str, Any] = garage.stored(STATE)
    (english,) = stored["problem"]
    assert isinstance(english, str)
    assert " the " in english
    hass.states.async_set(SETTING, "English")
    await hass.async_block_till_done()
    assert shown(hass) == [english]
    pushed = [call for call in garage.notified if call.data.get("copy") is not False]
    hass.states.async_set(SETTING, "Deutsch")
    await restart(hass, garage)
    assert shown(hass) == [german]
    assert [c for c in garage.notified if c.data.get("copy") is not False] == pushed
    assert garage.stored(STATE)["problem"] == [english]


async def test_a_problem_an_older_release_stored_blocks_stays_single_and_clears(
    hass: HomeAssistant,
    garage: Garage,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # This problem is a text no table made any more: it is shown as it is.
    monkeypatch.setattr(binary_sensor, "written", written)
    await garage.async_start(BASE)
    await garage.open()
    await garage.advance(10)
    stored: dict[str, Any] = garage.stored(STATE)
    english = stored["problem"]
    # As the release before the language wrote it: the sentence alone.
    stored.pop("problem_said")
    (component,) = hass.config_entries.async_entries(DOMAIN)
    assert await hass.config_entries.async_unload(component.entry_id)
    garage.store(STATE, stored)
    hass.states.async_set(SETTING, "Deutsch")
    garage.notified.clear()
    assert await hass.config_entries.async_setup(component.entry_id)
    await garage.advance(21)
    assert state(hass, PROBLEM) == "on"
    assert shown(hass) == english
    assert garage.stored(STATE)["problem"] == english
    assert all(call.data["copy"] is False for call in garage.notified)
    await hass.services.async_call("button", "press", {"entity_id": BUTTON}, blocking=True)
    await hass.async_block_till_done()
    assert state(hass, PROBLEM) == "off"
    assert garage.stored(STATE)["problem"] == []


async def test_the_last_refusal_follows_the_setting(
    hass: HomeAssistant,
    garage: Garage,  # noqa: F811
) -> None:
    """Work package 79, step 3: the cover's sentence, written once, with nothing else."""
    await garage.async_start(BASE)
    garage.contact(closed=False)
    await hass.async_block_till_done()
    with pytest.raises(ServiceValidationError):
        await garage.open()
    english = dict(hass.states.get(COVER).attributes)
    assert english["last_refusal"] == (
        "The contact says the door is not closed, so opening is not carried out (rule G2)."
    )
    events = async_capture_events(hass, "state_changed")
    pushed, relay = list(garage.notified), garage.relay.on_commands

    hass.states.async_set(SETTING, "Deutsch")
    await hass.async_block_till_done()

    assert dict(hass.states.get(COVER).attributes) == english | {
        "last_refusal": "Der Kontakt meldet, dass das Tor nicht geschlossen ist, deshalb wird "
        "nicht geöffnet (Regel G2)."
    }
    assert [e.data["entity_id"] for e in events].count(COVER) == 1
    assert (garage.notified, garage.relay.on_commands) == (pushed, relay)
    hass.states.async_set(SETTING, "English")
    await hass.async_block_till_done()
    assert dict(hass.states.get(COVER).attributes) == english


@pytest.mark.parametrize("key", [key for key in garage_texts.TEXTS if key.startswith("refusal_")])
def test_every_refusal_has_a_sentence_of_its_own_key(key: str) -> None:
    """The reason a command is refused is one of the table, under the translations' key."""
    source = Path(logic.__file__).read_text(encoding="utf-8")
    name = key.removeprefix("refusal_")
    assert re.search(rf'Refusal\(\s*"{name}",\s*say\("{key}"', source), name
