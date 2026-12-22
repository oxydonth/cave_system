"""The heating's messages in the household's language (WP73): a reminder shown again after a
restart keeps the title and text it was sent with."""

from __future__ import annotations

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant

from tests.cave_heating.fakes import FakeHome
from tests.cave_heating.test_window_reminder_ha import (
    CONTACT,
    MIN,
    Notes,
    berlin,  # noqa: F401  (fixture)
    notes,  # noqa: F401  (fixture)
    restart,
    started,
)

SETTING = "input_select.cave_message_language"


async def test_a_reminder_is_german_and_is_shown_again_as_it_was_sent(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,  # noqa: F811
) -> None:
    hass.states.async_set(SETTING, "Deutsch")
    await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 25 * MIN)
    (first,) = notes.sent()
    assert "Fenster" in first["message"]
    assert "Fenster" in first["title"]
    assert " the " not in first["message"]
    assert " " not in "".join(button["action"] for button in first["actions"])
    assert [button["title"] for button in first["actions"]] != [
        "Remind me in 15 min",
        "Stop reminding",
    ]
    hass.states.async_set(SETTING, "English")
    await hass.async_block_till_done()
    assert len(notes.sent()) == 1, "a change of language sends nothing"
    await restart(hass, freezer, 5 * MIN)
    again = notes.sent()[-1]
    assert (again["title"], again["message"]) == (first["title"], first["message"])
    assert again["copy"] is False
    # The next reminder, made now, is English.
    await home.advance(freezer, 30 * MIN)
    assert notes.sent()[-1]["title"] == "Window open"
    assert "a window has been open" in notes.sent()[-1]["message"]
