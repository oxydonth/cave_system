"""Where the parts of the generated dashboard are, for the generator's tests.

The start view (work package 68; path ``rooms``) begins with the banner, who is home with Leaving
now and Back home, then the rooms' lines, the lamps, what has something to say and the entry to
"More". The "More" view has the ways to maintenance and the insights, then the home's section (its
heading "Home"), the mould risk, the week plan, the garage door, the cooled rooms, the laundry, the
24-hour graph and the remote. Maintenance, the insights and each room's page are subviews after the
tabs; each room's full card is the first section of its page.
"""

from typing import Any


def rooms_view(dashboard: dict[str, Any]) -> dict[str, Any]:
    """The start view, which kept the rooms view's path."""
    view: dict[str, Any] = dashboard["views"][0]
    assert view["path"] == "rooms"
    return view


def start_cards(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """Every top-level card of the start view, in order."""
    return [card for section in rooms_view(dashboard)["sections"] for card in section["cards"]]


def view(dashboard: dict[str, Any], path: str) -> dict[str, Any]:
    found: dict[str, Any] = next(view for view in dashboard["views"] if view["path"] == path)
    return found


def more_view(dashboard: dict[str, Any]) -> dict[str, Any]:
    return view(dashboard, "more")


def tabs(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """The views that are tabs: not the subviews."""
    return [view for view in dashboard["views"] if not view.get("subview")]


def room_pages(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    return [view for view in dashboard["views"] if view["path"].startswith("room-")]


def home_section_index(dashboard: dict[str, Any]) -> int:
    sections = more_view(dashboard)["sections"]
    return next(
        index
        for index, section in enumerate(sections)
        if section["cards"][0].get("heading") == "Home"
    )


def home_cards(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """The cards of the home's section on "More", its heading first."""
    cards: list[dict[str, Any]] = more_view(dashboard)["sections"][home_section_index(dashboard)][
        "cards"
    ]
    return cards


def after_home(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """The sections of "More" after the home's: mould, week plan, garage door, cooled rooms,
    laundry, the graph and the remote."""
    sections: list[dict[str, Any]] = more_view(dashboard)["sections"]
    return sections[home_section_index(dashboard) + 1 :]


def room_sections(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """Each room's card (the first section of its page), in the order of the file."""
    return [page["sections"][0] for page in room_pages(dashboard)]


def other_sections(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """The sections of the start view and of "More" but the home's."""
    sections: list[dict[str, Any]] = more_view(dashboard)["sections"]
    index = home_section_index(dashboard)
    return [*rooms_view(dashboard)["sections"], *sections[:index], *sections[index + 1 :]]
