"""The garage door's card on the generated dashboard (concept sections 6 and 13).

Golden files in ``tests/tools/golden/garage_*/``: ``heating.yaml`` and ``garage.yaml`` are the
input, ``dashboard.yaml`` the expected output. Rewrite them after a deliberate change with
``UPDATE_GOLDEN=1 uv run pytest tests/tools/test_garage_card.py`` and review the diff.
These tests do not use Home Assistant; ``tests/e2e`` opens the card in a browser.
"""

import os
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.parts import after_home, room_sections
from tools import dashboard_texts
from tools.render_dashboard import (
    DashboardError,
    check_dashboard,
    main,
    render_file,
)

GOLDEN = Path(__file__).parent / "golden"
GARAGE_HOMES = ["garage_no_barrier", "garage_barrier"]

CLEAR_CONFIRMATION = dashboard_texts.text("clear_confirmation", "en")
CLOSE_CONFIRMATION = dashboard_texts.text("close_confirmation", "en")
GARAGE_SIGHT = dashboard_texts.text("garage_sight", "en")
OPEN_CONFIRMATION = dashboard_texts.text("open_confirmation", "en")
SWITCH_CONFIRMATION = dashboard_texts.text("switch_confirmation", "en")


def build(home: str) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(
        render_file(GOLDEN / home / "heating.yaml", garage=GOLDEN / home / "garage.yaml")
    )
    return data


def garage_cards(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """The garage door's card, on "More" (work package 68)."""
    (more,) = (view for view in dashboard["views"] if view["path"] == "more")
    for section in more["sections"]:
        heading = section["cards"][0]
        if heading.get("heading") == "Garage door":
            cards: list[dict[str, Any]] = section["cards"]
            return cards
    return []


def tiles(cards: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        f"{card['entity']}:{card.get('name')}": card for card in cards if card["type"] == "tile"
    }


@pytest.mark.parametrize("home", GARAGE_HOMES)
def test_output_matches_the_golden_file(home: str) -> None:
    actual = render_file(GOLDEN / home / "heating.yaml", garage=GOLDEN / home / "garage.yaml")
    golden = GOLDEN / home / "dashboard.yaml"
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")
    assert actual == golden.read_text(encoding="utf-8")


@pytest.mark.parametrize("home", GARAGE_HOMES)
def test_the_card_passes_the_allow_list(home: str) -> None:
    assert check_dashboard(build(home)) == []


def test_no_card_without_a_configured_door() -> None:
    dashboard = yaml.safe_load(render_file(GOLDEN / "garage_no_barrier" / "heating.yaml"))
    assert garage_cards(dashboard) == []
    assert "cave_garage" not in yaml.safe_dump(dashboard)


def test_the_card_comes_right_after_the_homes_controls() -> None:
    dashboard = build("garage_no_barrier")
    assert [section["cards"][0].get("heading") for section in after_home(dashboard)] == [
        "Garage door",
        None,  # the 24-hour graph
    ]
    assert [section["cards"][0]["heading"] for section in room_sections(dashboard)] == ["Office"]


def test_opening_is_behind_a_confirmation_for_a_person_who_sees_the_door() -> None:
    cards = garage_cards(build("garage_no_barrier"))
    markdown = [card["content"] for card in cards if card["type"] == "markdown"]
    assert any("a person who sees the door" in text for text in markdown)
    assert "a person who sees the door" in GARAGE_SIGHT
    opening = tiles(cards)["cover.cave_garage_door:Open"]
    for key in ("tap_action", "icon_tap_action"):
        action = opening[key]
        assert action["perform_action"] == "cover.open_cover"
        assert action["target"] == {"entity_id": "cover.cave_garage_door"}
        assert action["confirmation"] == {"text": OPEN_CONFIRMATION}
    assert opening["hold_action"] == {"action": "none"}
    # The door's state is shown, and its dialog (with an open button that does not ask) is not
    # reachable from the card.
    badge = cards[0]["badges"][0]
    assert badge["entity"] == "cover.cave_garage_door"
    assert badge["tap_action"] == {"action": "none"}


def test_closing_only_with_a_light_barrier() -> None:
    without = garage_cards(build("garage_no_barrier"))
    assert all(card.get("name") != "Close" for card in without)
    assert "cover.close_cover" not in yaml.safe_dump(without)
    closing = tiles(garage_cards(build("garage_barrier")))["cover.cave_garage_door:Close"]
    assert closing["tap_action"]["perform_action"] == "cover.close_cover"
    assert closing["tap_action"]["confirmation"] == {"text": CLOSE_CONFIRMATION}


def test_the_switch_only_with_an_arrival_rule_and_behind_a_confirmation() -> None:
    cards = garage_cards(build("garage_no_barrier"))
    with_rule = yaml.safe_dump(cards)
    assert "switch.cave_garage_arrival_opening" in with_rule
    switch = tiles(cards)["switch.cave_garage_arrival_opening:{'type': 'entity'}"]
    for key in ("tap_action", "icon_tap_action"):
        assert switch[key] == {"action": "toggle", "confirmation": {"text": SWITCH_CONFIRMATION}}
    assert switch["hold_action"] == {"action": "none"}
    without = yaml.safe_dump(garage_cards(build("garage_barrier")))
    assert "switch.cave_garage_arrival_opening" not in without


def test_the_problem_and_how_to_clear_it() -> None:
    cards = garage_cards(build("garage_no_barrier"))
    assert cards[0]["badges"][1]["entity"] == "binary_sensor.cave_garage_problem"
    clear = tiles(cards)["button.cave_garage_clear_problem:{'type': 'entity'}"]
    assert clear["tap_action"]["perform_action"] == "button.press"
    assert clear["tap_action"]["confirmation"] == {"text": CLEAR_CONFIRMATION}
    template = next(
        card["content"]
        for card in cards
        if card["type"] == "markdown" and "last_refusal" in card["content"]
    )
    assert "binary_sensor.cave_garage_problem" in template
    assert "Clear problem" in template
    assert "No problem." in template  # never empty: the browser check waits for every card


def test_a_garage_file_the_generator_cannot_use_is_refused_in_one_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    garage = tmp_path / "garage.yaml"
    garage.write_text("version: 2\n")
    output = tmp_path / "dashboard.yaml"
    status = main(
        [str(GOLDEN / "garage_no_barrier" / "heating.yaml"), str(output), "--garage", str(garage)]
    )
    assert status == 1
    assert "version 2 is not supported" in capsys.readouterr().err
    assert not output.exists()
    with pytest.raises(DashboardError):
        render_file(GOLDEN / "garage_no_barrier" / "heating.yaml", garage=tmp_path / "missing.yaml")


def test_the_command_line_takes_the_garage_file(tmp_path: Path) -> None:
    output = tmp_path / "dashboard.yaml"
    home = GOLDEN / "garage_barrier"
    assert (
        main([str(home / "heating.yaml"), str(output), "--garage", str(home / "garage.yaml")]) == 0
    )
    assert output.read_text() == (home / "dashboard.yaml").read_text()
