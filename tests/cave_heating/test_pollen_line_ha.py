"""The line about pollen in "Airing" and in the evening summer hint (concept section 22.7, rules
U18 and U19). The entity is made up here: ``cave_dwd`` makes it in a home with ``pollen:``."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant

from custom_components.cave_heating.pollen_line import AIRING, pollen_line
from tests.cave_heating import test_airing_ha as airing
from tests.cave_heating import test_summer_hints_ha as hints
from tests.cave_heating.fakes import FakeHome

POLLEN = "sensor.cave_pollen"
LINE = "Pollen load today: {}. Shut the windows fully afterwards."
EVENING = (
    "The outdoor sensor reads 21.5 °C, cooler than in Room A (26.4 °C) and Room B (25.2 °C). "
    "Open the windows to let the warmth out."
)


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(airing.START)


# What the entity can hold that gives no line.
NOTHING: dict[str, tuple[str, dict[str, Any]] | None] = {
    "no entity": None,
    "unavailable": ("unavailable", {"high_today": True}),
    "unknown": ("unknown", {"high_today": True}),
    "no high day": ("3.0", {"high_today": False}),
    "no attribute": ("3.0", {}),
    "another type": ("3.0", {"high_today": "true"}),
    "a state that is no number": ("lots", {"high_today": True}),
    "a level no high day has": ("0.5", {"high_today": True}),
    "not a level": ("7", {"high_today": True}),
    "not a number": ("nan", {"high_today": True}),
}


def entity(hass: HomeAssistant, held: tuple[str, dict[str, Any]] | None) -> None:
    if held is not None:
        hass.states.async_set(POLLEN, held[0], held[1])


@pytest.mark.parametrize("name", NOTHING)
async def test_airing_is_letter_for_letter_as_before_without_a_high_day(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, name: str
) -> None:
    notes = airing.Notes(hass)
    entity(hass, NOTHING[name])
    await airing.started(home)
    await airing.to(home, freezer, 8, 1)
    (sent,) = notes.airing()
    assert sent["message"] == airing.TEXT


@pytest.mark.parametrize(
    ("level", "word"),
    [
        ("1.0", "low"),
        ("1.5", "low to medium"),
        ("2.0", "medium"),
        ("2.5", "medium to high"),
        ("3.0", "high"),
    ],
)
async def test_airing_ends_with_the_line_on_a_high_day(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    level: str,
    word: str,
) -> None:
    notes = airing.Notes(hass)
    entity(hass, (level, {"high_today": True}))
    await airing.started(home)
    # Sent when it always is (U19).
    await airing.to(home, freezer, 7, 59)
    assert notes.airing() == []
    await airing.to(home, freezer, 8, 1)
    (sent,) = notes.airing()
    assert sent["message"] == f"{airing.TEXT} {LINE.format(word)}"
    assert [call for call in notes.calls if call is not sent] == []


async def test_the_line_is_in_the_language_set_at_sending(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    notes = airing.Notes(hass)
    entity(hass, ("2.5", {"high_today": True}))
    await airing.started(home)
    hass.states.async_set("input_select.cave_message_language", "Deutsch")
    await airing.to(home, freezer, 8, 1)
    (sent,) = notes.airing()
    assert sent["message"].endswith(
        "Pollenbelastung heute: mittel bis hoch. Schließe die Fenster danach ganz."
    )
    assert "Pollen load" not in sent["message"]


@pytest.mark.parametrize(
    ("held", "line"),
    [
        (None, ""),
        (("unknown", {"high_today": True}), ""),
        (("3.0", {"high_today": False}), ""),
        (("3.0", {"high_today": True}), " Pollen load today: high."),
    ],
)
async def test_the_evening_hint_gives_the_fact_without_advice(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    held: tuple[str, dict[str, Any]] | None,
    line: str,
) -> None:
    freezer.move_to(hints.START)
    notes = hints.Notes(hass, hass_storage)
    entity(hass, held)
    simulated = await hints.started(home, freezer)
    await hints.cool_evening(simulated)
    assert [call["message"] for call in notes.of(hints.HINT_ID)] == [EVENING + line]
    # The morning hint has no line.
    await simulated.set(hints.OUTDOOR_T, "30.0")
    await simulated.to(13, 8)
    morning = notes.of(hints.HINT_ID)[1:]
    assert morning
    assert "Pollen" not in morning[0]["message"]
    assert simulated.fake.now() - hints.START > timedelta(days=2)


def test_a_failure_in_reading_costs_the_line_only() -> None:
    def broken(entity_id: str) -> None:
        raise RuntimeError(entity_id)

    hass: Any = SimpleNamespace(states=SimpleNamespace(get=broken))
    assert pollen_line(hass, AIRING) == ""
