"""Public holidays and days off on the generated dashboard (work package 111, concept sections
5.20 and 6): the two switches with the week plan on "More", and the sentence above every week,
only while ``days_off`` is in ``heating.yaml``. Invented homes."""

from __future__ import annotations

from typing import Any

import pytest

from tools.render_dashboard import (
    DAYS_OFF,
    DashboardError,
    build_dashboard,
    parse_home,
    render,
    wall_dashboard,
)


def _room(room_id: str, schedule: str | None) -> dict[str, Any]:
    room: dict[str, Any] = {
        "id": room_id,
        "name": room_id.title(),
        "trvs": [{"entity": f"climate.{room_id}_trv"}],
    }
    return room | ({"schedule": schedule} if schedule else {})


HOME: dict[str, Any] = {
    "version": 1,
    "rooms": [_room("kitchen", "schedule.kitchen"), _room("study", "input_boolean.study")],
}


def _cards(data: dict[str, Any], path: str) -> list[dict[str, Any]]:
    (view,) = (v for v in build_dashboard(parse_home(data))["views"] if v.get("path") == path)
    return [card for section in view["sections"] for card in section["cards"]]


def test_the_switches_stand_with_the_week_plan_on_more_only() -> None:
    cards = _cards({**HOME, "days_off": {}}, "more")
    names = [card.get("entity") or card.get("heading") for card in cards]
    start = names.index("Week plan")
    assert names[start + 1 : start + 3] == list(DAYS_OFF)
    week = cards[start + 3]
    assert week["entity_id"] == ["sensor.cave_kitchen_reason", *DAYS_OFF]
    assert "follows_sunday" in week["content"]


def test_a_rooms_page_says_it_above_its_week_without_the_switches() -> None:
    kitchen = _cards({**HOME, "days_off": {}}, "room-kitchen")
    assert not [card for card in kitchen if card.get("entity") in DAYS_OFF]
    (week,) = (card for card in kitchen if "'week'" in str(card.get("content")))
    assert "follows_sunday" in week["content"]
    assert set(DAYS_OFF) <= set(week["entity_id"])
    assert "day_off" not in str(_cards({**HOME, "days_off": {}}, "room-study"))


def test_only_these_two_pages_change_and_nothing_without_the_block() -> None:
    without = build_dashboard(parse_home(HOME))
    with_it = build_dashboard(parse_home({**HOME, "days_off": {}}))
    assert "day_off" not in render(without)
    assert build_dashboard(parse_home({**HOME, "days_off": None})) == without
    changed = [
        old["path"]
        for old, new in zip(without["views"], with_it["views"], strict=True)
        if old != new
    ]
    assert changed == ["more", "room-kitchen"]
    assert "day_off" not in render(wall_dashboard(parse_home({**HOME, "days_off": {}})))


def test_without_a_schedule_helper_there_is_nothing_to_show() -> None:
    home = {"version": 1, "rooms": [_room("study", "input_boolean.study")], "days_off": {}}
    assert "day_off" not in render(build_dashboard(parse_home(home)))


def test_a_block_that_is_no_mapping_is_refused() -> None:
    with pytest.raises(DashboardError, match=r"^days_off: expected a mapping"):
        parse_home({**HOME, "days_off": True})
