"""Where the parts of the generated dashboard are, for the generator's tests.

The rooms view begins with the banner, the flat at a glance and the rooms' lines, then the quick
actions, then the home's section (its heading "Home"), the garage door, the cooled rooms and the
week plan; each room's full card is the first section of its own page, a subview after the tabs.
"""

from typing import Any


def rooms_view(dashboard: dict[str, Any]) -> dict[str, Any]:
    view: dict[str, Any] = dashboard["views"][0]
    assert view["path"] == "rooms"
    return view


def tabs(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """The views that are tabs: every view but the rooms' pages."""
    return [view for view in dashboard["views"] if not view.get("subview")]


def room_pages(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    return [view for view in dashboard["views"] if view.get("subview")]


def home_section_index(dashboard: dict[str, Any]) -> int:
    sections = rooms_view(dashboard)["sections"]
    return next(
        index
        for index, section in enumerate(sections)
        if section["cards"][0].get("heading") == "Home"
    )


def home_cards(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """The cards of the home's section, its heading first."""
    cards: list[dict[str, Any]] = rooms_view(dashboard)["sections"][home_section_index(dashboard)][
        "cards"
    ]
    return cards


def after_home(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """The sections of the rooms view after the home's: garage door, cooled rooms, week plan."""
    sections: list[dict[str, Any]] = rooms_view(dashboard)["sections"]
    return sections[home_section_index(dashboard) + 1 :]


def room_sections(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """Each room's card (the first section of its page), in the order of the file."""
    return [page["sections"][0] for page in room_pages(dashboard)]


def other_sections(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """The sections of the rooms view but the home's."""
    sections: list[dict[str, Any]] = rooms_view(dashboard)["sections"]
    index = home_section_index(dashboard)
    return sections[:index] + sections[index + 1 :]
