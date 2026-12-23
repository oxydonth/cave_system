"""Care by use on the generated dashboard (work package 93, concept section 17.3).

Golden files in ``tests/tools/golden/care/``; rewrite ``dashboard.yaml`` after a deliberate change
with ``UPDATE_GOLDEN=1 uv run pytest tests/tools/test_care_card.py`` and review the diff.
"""

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from tools.render_dashboard import (
    DashboardError,
    check_dashboard,
    render_file,
    render_wall_file,
)

HOME = Path(__file__).parent / "golden" / "care"
DUE = "binary_sensor.cave_laundry_dryer_care_heat_exchanger"
# A task that holds Markdown, HTML and template characters.
TYPED = "<b>Clean</b> {{ 7 * 7 }} {% if %} *filter* # `x` [a](b) {# c #}"


def build(directory: Path = HOME, language: str = "en") -> str:
    return render_file(
        directory / "heating.yaml",
        laundry=directory / "laundry.yaml",
        cooling=directory / "cooling.yaml",
        language=language,
    )


def walk(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from walk(item)


def view(text: str, path: str) -> dict[str, Any]:
    (found,) = (v for v in yaml.safe_load(text)["views"] if v["path"] == path)
    result: dict[str, Any] = found
    return result


def test_output_matches_the_golden_file() -> None:
    actual = build()
    golden = HOME / "dashboard.yaml"
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")
    assert actual == golden.read_text(encoding="utf-8")
    check_dashboard(yaml.safe_load(actual))


def test_each_done_asks_first_on_tap_and_on_icon_tap() -> None:
    buttons = [
        card
        for card in walk(view(build(), "more"))
        if card.get("type") == "tile" and str(card.get("entity")).endswith("_done")
    ]
    assert [card["entity"] for card in buttons] == [
        "button.cave_cooling_bedroom_care_filter_done",
        "button.cave_laundry_dryer_care_heat_exchanger_done",
        "button.cave_laundry_dryer_care_lint_done",
    ]
    for card in buttons:
        for gesture in ("tap_action", "icon_tap_action"):
            assert card[gesture]["perform_action"] == "button.press"
            assert card[gesture]["target"] == {"entity_id": card["entity"]}
            assert card[gesture]["confirmation"] == {
                "text": "Is it done? The count begins at zero again."
            }
        assert card["hold_action"] == {"action": "none"}


def test_the_start_view_shows_a_care_only_while_it_is_due() -> None:
    tiles = [
        card
        for card in walk(view(build(), "rooms"))
        if card.get("type") == "tile" and "_care_" in str(card.get("entity"))
    ]
    assert [(card["entity"], card["name"]) for card in tiles] == [
        (
            "binary_sensor.cave_cooling_bedroom_care_filter",
            "Cooling: Schlafzimmer: Clean the filter",
        ),
        (DUE, "Trockner: Clean the heat exchanger"),
        ("binary_sensor.cave_laundry_dryer_care_lint", "Trockner: Empty the lint screen"),
    ]
    for card in tiles:
        assert card["visibility"] == [
            {"condition": "state", "entity": card["entity"], "state": "on"}
        ]
        assert card["tap_action"]["navigation_path"].endswith("/more")


def test_nothing_of_it_is_on_the_wall() -> None:
    wall = render_wall_file(HOME / "heating.yaml", laundry=HOME / "laundry.yaml")
    assert "_care_" not in wall
    assert "Clean the heat" not in wall


def lines(text: str) -> list[str]:
    return [
        card["content"]
        for card in walk(view(text, "more"))
        if card.get("type") == "markdown" and "_care_" in card["content"]
    ]


def rendered(hass: HomeAssistant, template: str) -> str:
    return " ".join(str(Template(template, hass).async_render(parse_result=False)).split())


def state(hass: HomeAssistant, entity: str, on: bool, count: int) -> None:
    hass.states.async_set(
        entity,
        "on" if on else "off",
        {"count": count, "every": 30, "since": "2026-05-03T10:00:00+00:00"},
    )


@pytest.mark.parametrize(
    ("language", "on", "count", "said"),
    [
        ("en", False, 12, "- Clean the heat exchanger: 12 of 30 runs since 3 May"),
        ("en", True, 31, "- Clean the heat exchanger: 31 of 30 runs since 3 May, **due now**"),
        (
            "de",
            True,
            31,
            "- Clean the heat exchanger: 31 von 30 Läufen seit 3. Mai, **jetzt fällig**",
        ),
    ],
)
async def test_the_line_says_the_count_and_marks_a_due_care(
    hass: HomeAssistant, language: str, on: bool, count: int, said: str
) -> None:
    await hass.config.async_set_time_zone("UTC")
    state(hass, DUE, on, count)
    template = lines(build(language=language))[1]
    assert rendered(hass, template) == said


async def test_a_care_whose_sensor_is_not_there_says_so(hass: HomeAssistant) -> None:
    assert rendered(hass, lines(build())[1]) == "- Clean the heat exchanger: not loaded"


async def test_a_task_is_shown_as_it_was_typed(hass: HomeAssistant, tmp_path: Path) -> None:
    for name in ("heating", "laundry", "cooling"):
        content = yaml.safe_load((HOME / f"{name}.yaml").read_text(encoding="utf-8"))
        if name == "laundry":
            content["machines"][0]["care"][0]["task"] = TYPED
            content["machines"][0]["care"][1]["task"] = "1. Do it"
        (tmp_path / f"{name}.yaml").write_text(yaml.safe_dump(content), encoding="utf-8")
    text = build(tmp_path)
    hass.states.async_set("sensor.x", "1")
    state(hass, DUE, False, 1)
    first = rendered(hass, lines(text)[1])
    escaped = r"\<b\>Clean\</b\> {{ 7 \* 7 }} {% if %} \*filter\* \# \`x\` \[a\](b) {\# c \#}"
    assert first.startswith(f"- {escaped}: 1 of 30 runs")
    assert rendered(hass, lines(text)[2]) == r"- 1\. Do it: not loaded"


def test_a_care_the_generator_cannot_use_fails_cleanly(tmp_path: Path) -> None:
    bad = tmp_path / "laundry.yaml"
    bad.write_text(
        "version: 1\nmachines:\n  - id: a\n    name: A\n    care:\n      - id: x\n",
        encoding="utf-8",
    )
    with pytest.raises(DashboardError, match="task"):
        render_file(HOME / "heating.yaml", laundry=bad)
