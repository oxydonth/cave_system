"""The costs view's section "What did it bring?" (work package 89, concept section 15.8), its
template rendered by Home Assistant's own engine."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from custom_components.cave_costs import report
from custom_components.cave_costs.effect import Outcome, RadiatorFigure, Reason, Result
from custom_components.cave_costs.entity import attributes
from tests.cave_costs import changes_results
from tests.cave_costs.synthetic import config_data, load
from tests.tools.test_render_dashboard import GOLDEN, render_file, tabs
from tools.render_dashboard import changes_template

HOSTILE = "<b>bold</b> {{ 6 * 7 }} {% if true %}x{% endif %} **b** [a](b) `c` |d|"


def card(hass: HomeAssistant, *results: Result, language: str = "en") -> str:
    found = report.changes_shown(load(config_data()), results)
    hass.states.async_set(
        "sensor.cave_costs_changes", str(found.state), attributes(found.attributes, language)
    )
    return str(Template(changes_template(), hass).async_render(parse_result=False))


def test_a_paragraph_per_change_newest_first(hass: HomeAssistant) -> None:
    older = changes_results.result(days=(date(2024, 11, 4),), what=("New schedule",))
    text = card(hass, changes_results.result(), older)
    assert text.index("2025-02-03: Thermostat on the second radiator") < text.index("New schedule")
    paragraph = [line for line in text.splitlines() if "Rooms: Wohnzimmer." in line]
    assert len(paragraph) == 2
    assert "34 to 56 % fewer units at equal weather." in paragraph[0]
    assert "- Wohnzimmer Fenster: 512 units before, 140 after, 45 % fewer." in text


def test_a_text_with_html_and_template_marks_shows_as_typed(hass: HomeAssistant) -> None:
    text = card(hass, changes_results.result(what=(HOSTILE,)))
    title = next(line for line in text.splitlines() if "bold" in line)
    assert "<b>" not in text
    assert r"\<b\>bold\</b\>" in title
    assert "{{ 6 \\* 7 }}" in title  # not computed
    assert "{% if true %}x{% endif %}" in title
    assert r"\*\*b\*\* \[a\](b) \`c\` \|d\|" in title


def test_a_radiator_and_a_room_name_are_escaped_in_the_sentences(hass: HomeAssistant) -> None:
    figure = changes_results.result().radiators[0]
    named = RadiatorFigure(figure.radiator, "<i>x</i>", figure.room, 1.0, 1.0, None)
    text = card(hass, changes_results.result(radiators=(named,)))
    assert "<i>" not in text
    assert r"\<i\>x\</i\>" in text


def test_the_card_of_a_change_without_an_answer_has_no_percentage(hass: HomeAssistant) -> None:
    one = changes_results.unanswered(Outcome.CANNOT_TELL, Reason.OTHER_ROOMS_TOO)
    two = changes_results.unanswered(Outcome.WAITING, Reason.NOT_YET)
    for language in ("en", "de"):
        assert "%" not in card(hass, one, two, language=language)


def test_the_section_stands_below_the_calculator_only_with_changes(tmp_path: Path) -> None:
    source = GOLDEN / "costs"
    data = yaml.safe_load((source / "costs.yaml").read_text(encoding="utf-8"))
    data["changes"] = [{"date": date(2025, 2, 3), "what": "x", "rooms": ["living_room"]}]
    with_changes = tmp_path / "costs.yaml"
    with_changes.write_text(yaml.safe_dump(data), encoding="utf-8")

    def headings(costs: Path, language: str = "en") -> list[str]:
        view: dict[str, Any] = tabs(
            yaml.safe_load(render_file(source / "heating.yaml", costs, language=language))
        )[1]
        return [section["cards"][0]["heading"] for section in view["sections"]]

    found = headings(with_changes)
    assert found[found.index("Calculator") + 1] == "What did it bring?"
    assert "What did it bring?" not in headings(source / "costs.yaml")
    assert "Was hat es gebracht?" in headings(with_changes, "de")
