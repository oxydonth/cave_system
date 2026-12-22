"""The cooling's messages in the household's language (WP73, concept section 14.3)."""

from __future__ import annotations

from homeassistant.core import HomeAssistant

from tests.cave_cooling.fakes import PROBLEM, Cooling
from tests.cave_cooling.test_integration import (
    attribute,
    cooling,  # noqa: F401  (fixture)
)

SETTING = "input_select.cave_message_language"


async def test_the_unreachable_unit_is_told_and_shown_in_german(
    hass: HomeAssistant,
    cooling: Cooling,  # noqa: F811
) -> None:
    hass.states.async_set(SETTING, "Deutsch")
    await cooling.async_start()
    cooling.unit.set_available(False)
    await cooling.advance(20 * 60)
    (problem,) = attribute(hass, PROBLEM, "messages")
    assert "nicht erreichbar" in problem
    cooling.unit.set_available(True)
    await hass.async_block_till_done()
    lost, back = cooling.messages("unreachable")
    assert "nicht erreichbar" in lost
    assert "wieder erreichbar" in back
    assert " the " not in lost + back + problem
    titles = {call.data["title"] for call in cooling.notified}
    assert titles == {"Kühlung"}


async def test_a_change_of_language_sends_nothing_and_renames_the_problem(
    hass: HomeAssistant,
    cooling: Cooling,  # noqa: F811
) -> None:
    await cooling.async_start()
    cooling.unit.set_available(False)
    await cooling.advance(20 * 60)
    (english,) = attribute(hass, PROBLEM, "messages")
    told = cooling.messages("unreachable")
    hass.states.async_set(SETTING, "Deutsch")
    await hass.async_block_till_done()
    (german,) = attribute(hass, PROBLEM, "messages")
    assert german != english
    assert cooling.messages("unreachable") == told
