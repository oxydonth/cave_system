"""The floor plan's own dashboard, ``cave-plan``, and the wall's name in the sidebar."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from cave_ops.state import (
    PLACEHOLDER_EXTRAS,
    PLACEHOLDER_FLOOR_PLAN,
    PLACEHOLDER_MONTH,
    PLACEHOLDER_NEON,
    PLACEHOLDER_WALL,
)
from custom_components.cave_update import PLACEHOLDERS
from tools import dashboard_texts as texts
from tools.render_dashboard import (
    main,
    parse_home,
    render_file,
    render_plan_file,
    speaking,
    wall_dashboard,
)

REPO = Path(__file__).resolve().parents[2]
HOME = REPO / "tests" / "tools" / "golden" / "plan"


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_multi_constructor("!", lambda loader, suffix, node: None)


def _dashboards() -> dict[str, Any]:
    text = (REPO / "homeassistant" / "configuration.yaml").read_text(encoding="utf-8")
    dashboards: dict[str, Any] = yaml.load(text, _Loader)["lovelace"]["dashboards"]  # noqa: S506
    return dashboards


def _render(plan: Path | None) -> dict[str, Any]:
    text = render_plan_file(
        HOME / "heating.yaml",
        lamps=HOME / "lamps.yaml",
        laundry=HOME / "laundry.yaml",
        plan=plan,
        cameras=HOME / "cameras.yaml",
    )
    found: dict[str, Any] = yaml.safe_load(text)
    return found


def _only_card(dashboard: dict[str, Any]) -> dict[str, Any]:
    (view,) = dashboard["views"]
    assert view["type"] == "panel"
    (card,) = view["cards"]
    found: dict[str, Any] = card
    return found


def test_the_floor_plan_is_in_the_sidebar_under_a_path_of_its_own() -> None:
    """A dashboard made by hand gets its address from its title, for "Plan" `/dashboard-plan`;
    only one whose address is exactly `/cave-plan` would clash."""
    dashboards = _dashboards()
    plan = dashboards["cave-plan"]
    assert plan["filename"] == "dashboards/floor_plan.yaml"
    assert plan["show_in_sidebar"] is True
    assert plan["title"] == "Plan"
    assert not [path for path in dashboards if path.startswith("plan")]


def test_the_wall_is_called_dashboard_in_the_sidebar() -> None:
    assert _dashboards()["cave-wall"]["title"] == "Dashboard"


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_walls_page_is_headed_as_it_is_named(language: str) -> None:
    # The header of a page with one view shows the view's title (issue #253 renamed the wall).
    named = _dashboards()["cave-wall"]["title"]
    with speaking(language):
        made = wall_dashboard(parse_home(yaml.safe_load((HOME / "heating.yaml").read_text())))
    shipped = (PLACEHOLDERS["dashboards/wall.yaml"], PLACEHOLDER_WALL)
    for dashboard in (made, *map(yaml.safe_load, shipped)):
        assert [dashboard["title"], dashboard["views"][0]["title"]] == [named, named]


def test_the_dashboard_is_the_plan_tabs_card_alone() -> None:
    card = _only_card(_render(HOME / "plan.yaml"))
    heating = yaml.safe_load(
        render_file(
            HOME / "heating.yaml",
            lamps=HOME / "lamps.yaml",
            laundry=HOME / "laundry.yaml",
            plan=HOME / "plan.yaml",
            cameras=HOME / "cameras.yaml",
        )
    )
    (tab,) = [view for view in heating["views"] if view["path"] == "plan"]
    assert card == tab["sections"][0]["cards"][0]
    assert card["type"] == "custom:cave-plan-card"


def test_without_a_plan_it_says_what_is_missing() -> None:
    card = _only_card(_render(None))
    assert card == {"type": "markdown", "content": texts.fill("plan_missing", "en")}


def test_a_plan_of_version_1_says_what_to_do(tmp_path: Path) -> None:
    old = tmp_path / "plan.yaml"
    old.write_text("version: 1\npicture: plan.png\n")
    card = _only_card(_render(old))
    assert card["type"] == "markdown"
    assert "version 1" in card["content"]
    assert "./cave apply" in card["content"]


@pytest.mark.parametrize(
    ("name", "constant"),
    [
        ("dashboards/floor_plan.yaml", PLACEHOLDER_FLOOR_PLAN),
        ("dashboards/wall.yaml", PLACEHOLDER_WALL),
        ("dashboards/neon.yaml", PLACEHOLDER_NEON),
        ("dashboards/month.yaml", PLACEHOLDER_MONTH),
        ("dashboards/extras.yaml", PLACEHOLDER_EXTRAS),
    ],
)
def test_cave_updates_placeholders_are_those_of_init(name: str, constant: str) -> None:
    assert PLACEHOLDERS[name] == constant


def test_cave_update_has_no_placeholder_that_is_not_compared() -> None:
    assert sorted(PLACEHOLDERS) == [
        "dashboards/extras.yaml",
        "dashboards/floor_plan.yaml",
        "dashboards/month.yaml",
        "dashboards/neon.yaml",
        "dashboards/wall.yaml",
    ]
    assert {entry["filename"] for entry in _dashboards().values()} >= set(PLACEHOLDERS)


def test_the_floor_plans_placeholder_is_true_in_a_home_with_a_plan() -> None:
    (card,) = yaml.safe_load(PLACEHOLDER_FLOOR_PLAN)["views"][0]["cards"]
    assert card["content"] == (
        "This page is not made yet. With `cave/plan.yaml` (version 2), `./cave apply` makes it."
    )


def test_a_run_beside_an_owners_plan_yaml_leaves_it_alone(tmp_path: Path) -> None:
    owners = tmp_path / "plan.yaml"
    owners.write_text((HOME / "plan.yaml").read_text())
    arguments = [str(HOME / "heating.yaml"), str(tmp_path / "heating.dashboard.yaml")]
    arguments += ["--lamps", str(HOME / "lamps.yaml"), "--laundry", str(HOME / "laundry.yaml")]

    arguments += ["--cameras", str(HOME / "cameras.yaml")]

    assert main([*arguments, "--plan", str(owners)]) == 0

    assert owners.read_text() == (HOME / "plan.yaml").read_text()
    written = yaml.safe_load((tmp_path / "floor_plan.yaml").read_text())
    assert _only_card(written)["type"] == "custom:cave-plan-card"
