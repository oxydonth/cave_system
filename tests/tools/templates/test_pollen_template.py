"""What the pollen cards say (concept section 22.7), rendered by a real Home Assistant in both
languages."""

from __future__ import annotations

from typing import Any

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from tools import render_dashboard

ENTITY = "sensor.cave_pollen"
SOURCE = {"en": "Source: Deutscher Wetterdienst", "de": "Quelle: Deutscher Wetterdienst"}


def levels(**given: float | None) -> list[dict[str, Any]]:
    return [{"kind": kind, "level": level} for kind, level in given.items()]


async def setup(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    today: list[dict[str, Any]],
    tomorrow: list[dict[str, Any]],
    *,
    service: str | None = "ok",
    as_of: str | None = "2030-03-03",
) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2030-03-03 12:00:00+01:00")
    hass.states.async_set(
        ENTITY,
        "1.0",
        {"today": today, "tomorrow": tomorrow, "service": service, "as_of": as_of},
    )


def render(hass: HomeAssistant, content: str) -> list[str]:
    content = yaml.safe_load(yaml.safe_dump({"content": content}))["content"]
    rendered = Template(content, hass).async_render(parse_result=False)
    return [line for line in rendered.split("\n") if line.strip()]


def summary(hass: HomeAssistant, language: str = "en") -> list[str]:
    with render_dashboard.speaking(language):
        return render(hass, render_dashboard.pollen_summary_template())


def listed(hass: HomeAssistant, language: str = "en") -> list[str]:
    with render_dashboard.speaking(language):
        return render(hass, render_dashboard.pollen_list_template())


async def test_today_and_tomorrow_without_the_kinds_at_zero(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    await setup(
        hass,
        freezer,
        levels(birch=3.0, ash=None, hazel=0.0),
        levels(birch=2.0, hazel=0.0, ash=0.0),
    )
    assert summary(hass) == ["Pollen today: birch high, ash not known. Tomorrow: birch medium."]
    assert summary(hass, "de") == [
        "Pollen heute: Birke hoch, Esche nicht bekannt. Morgen: Birke mittel."
    ]
    assert listed(hass) == [
        "Today: birch high, ash not known, hazel none",
        "Tomorrow: birch medium, hazel none, ash none",
        "Forecast of 3 March.",
        SOURCE["en"],
    ]
    assert listed(hass, "de") == [
        "Heute: Birke hoch, Esche nicht bekannt, Hasel keine",
        "Morgen: Birke mittel, Hasel keine, Esche keine",
        "Vorhersage vom 3. März.",
        SOURCE["de"],
    ]


async def test_every_word_of_the_scale_and_every_kind(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    given = levels(
        hazel=0.5, alder=1.0, ash=1.5, birch=2.0, grasses=2.5, rye=3.0, mugwort=None, ragweed=0.0
    )
    await setup(hass, freezer, given, given)
    assert listed(hass, "de")[0] == (
        "Heute: Hasel keine bis gering, Erle gering, Esche gering bis mittel, Birke mittel, "
        "Gräser mittel bis hoch, Roggen hoch, Beifuß nicht bekannt, Ambrosia keine"
    )
    assert listed(hass)[0] == (
        "Today: hazel none to low, alder low, ash low to medium, birch medium, "
        "grasses medium to high, rye high, mugwort not known, ragweed none"
    )


async def test_hidden_while_every_kind_is_known_to_be_zero(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    await setup(hass, freezer, levels(hazel=0.0), levels(hazel=0.0))
    assert summary(hass) == []
    assert listed(hass)[:2] == ["Today: hazel none", "Tomorrow: hazel none"]
    await setup(hass, freezer, levels(hazel=0.0), levels(hazel=None))
    assert summary(hass) == ["Pollen today: none. Tomorrow: hazel not known."]


@pytest.mark.parametrize(
    ("as_of", "line"),
    [
        (None, "Pollen: not known."),
        ("2030-03-03", "Pollen: not known."),
        ("2030-03-01", "Pollen: not known."),
        ("2030-02-28", "Pollen: not known. The last forecast is of 28 February."),
    ],
)
async def test_nothing_known_is_never_none(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, as_of: str | None, line: str
) -> None:
    await setup(hass, freezer, levels(hazel=None), levels(hazel=None), as_of=as_of)
    assert summary(hass) == [line]
    assert "none" not in " ".join(listed(hass))


async def test_without_a_file_and_without_the_entity(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    await setup(hass, freezer, levels(hazel=None), levels(hazel=None), as_of=None, service=None)
    assert listed(hass) == ["Pollen: not known.", SOURCE["en"]]
    assert summary(hass, "de") == ["Pollen: nicht bekannt."]
    hass.states.async_remove(ENTITY)
    assert summary(hass) == ["Pollen: not known."]


@pytest.mark.parametrize(
    ("service", "english", "german"),
    [
        (
            "unreachable",
            "The DWD's pollen forecast cannot be reached.",
            "Die Pollenvorhersage des DWD ist nicht erreichbar.",
        ),
        (
            "changed",
            "The DWD's pollen forecast cannot be read.",
            "Die Pollenvorhersage des DWD ist nicht lesbar.",
        ),
    ],
)
async def test_more_says_what_is_wrong_with_the_service(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    service: str,
    english: str,
    german: str,
) -> None:
    await setup(hass, freezer, levels(hazel=1.0), levels(hazel=1.0), service=service)
    assert listed(hass)[-2:] == [english, SOURCE["en"]]
    assert listed(hass, "de")[-2:] == [german, SOURCE["de"]]
    # The start view shows what is known, without the word of the service.
    assert summary(hass) == ["Pollen today: hazel low. Tomorrow: hazel low."]
