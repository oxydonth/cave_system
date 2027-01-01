"""Generate the heating dashboard from a ``heating.yaml``.

Usage (inside the Home Assistant container, where PyYAML is installed)::

    python /cave/tools/render_dashboard.py /config/cave/.applied/heating.yaml \\
        /config/dashboards/heating.yaml [--costs /config/cave/.applied/costs.yaml] \\
        [--garage /config/cave/.applied/garage.yaml] \\
        [--cooling /config/cave/.applied/cooling.yaml] \\
        [--lamps /config/cave/.applied/lamps.yaml] [--automations /config/cave/.automations] \\
        [--cameras /config/cave/.applied/cameras.yaml] \\
        [--laundry /config/cave/.applied/laundry.yaml] \\
        [--parcels /config/cave/.applied/parcels.yaml] \\
        [--bins /config/cave/.applied/bins.yaml] \\
        [--dwd /config/cave/.applied/dwd.yaml] \\
        [--batteries /config/cave/.applied/batteries.yaml] \\
        [--tv /config/cave/.applied/tv.yaml] \\
        [--household /config/cave/.applied/household.yaml] \\
        [--plan /config/cave/.applied/plan.yaml] [--language en]

The output is a Home Assistant dashboard in YAML mode (concept section 6), laid out for a phone by
work package 68. Its first tab, the start view (path ``rooms``, title "Home"), shows only what
matters at a glance: a banner while something needs attention, who is home with the home mode and
"Leaving now" and "Back home", every room on one line (an open window shown on it), the lamps'
tiles with ``--lamps`` and under them, with a remote, what each of its buttons does (B7), the
garage door (``--garage``), each cooled room (``--cooling``), each machine (``--laundry``) and
the parcels (``--parcels``), the next bin day (``--bins``) and the official weather warnings
(``--dwd``, concept section 22) only while they have something to
say, the number of entries of the shopping list (``--household``, concept section 24), and one
entry to "More". The "More" view (``more``) has the rest,
each section as it was: the ways to maintenance and to the insights, the home's settings (the away
temperature, the outdoor temperature while ``outdoor_temperature`` is configured, the season while
``summer`` is, the switches of the window-open reminder and the pre-heat, the holiday's card), the
mould risk, the week plan of the rooms' schedule helpers, the garage door's card (concept section
13: its state, opening behind a confirmation, closing only with a light barrier, arrival opening
and the problem), a card per cooled room (concept section 14), the laundry's card (concept section
17; nothing on it switches a plug) and the 24-hour graph of the flat's temperatures. With
``--costs`` the Costs tab is the costs view of concept section 15.8; with ``--plan`` the Plan tab
is the floor plan card with the geometry of the applied ``plan.yaml`` (work package 70). Beside
the output the generator writes ``wall.yaml``, the wall dashboard: one card that fills the
screen, with the rooms, the lamps and the machines of the same files; ``neon.yaml``, the same
card in the neon look, with ``--plan`` also a second view with the floor plan in that look and tabs
between the two; ``floor_plan.yaml``,
the floor plan as a dashboard of its own in the sidebar: the plan card alone, or what is missing;
and ``month.yaml``, the month in numbers (work package 84): the month card alone, or what is
missing. Last it writes ``extras.yaml``, the page "Extras" (work package 102, the table of
``features.py``): every optional part, whether it is set up and whether it acts, read-only; an error
there leaves the other files as they are.
A programming error while the cards of one optional file are made leaves out those cards alone,
with a notice in their place and a line on stderr (``_cards``, ``_contained``); the exit status
stays 0. An error in the heating's own part, like a file that is refused, writes nothing.
Maintenance and, while ``insights`` is configured, the insights view of concept section
5.8 are subviews with their back arrow to "More"; each room has a page of its own (a subview whose
back arrow leads to the start view) with its full card, its warm-up buttons, its week and the lamps
that name it (concept section 18.4). While ``preheat`` is configured each room that takes part has
a line with ``sensor.cave_<room>_preheat`` under its reason (concept section 5.9). The same input
always gives the same bytes, with the rooms in the order of the file. With ``--automations`` the
generator also writes the automations of rule B3, of the remote and of rule B9 (a lamp with
``dusk``) from the lamps' file into that directory, which only it writes (``write_automations``):
the file ``lamps.yaml`` while a lamp is switched off when the home is away, a button is mapped or a
lamp has ``dusk``, and no file otherwise.

The generator assumes a file that ``./cave apply`` has validated, but it still refuses a file it
cannot use with one line naming the problem, never a traceback. It reads only the keys it needs
and ignores the rest, so a newer ``heating.yaml`` with more options still renders. It does not
import either integration: the entity IDs below are the contracts of concept sections 5.2 and
15.9.

Every text the generator writes comes from the table of ``tools/dashboard_texts.py``, as a whole
sentence, in the language of ``--language`` (English without it). A file that is not English
says its language in a header line of its own, ``# Language: de``, which ``cave`` reads back, and
the two cards of the system's own get it as their ``language``. Numbers, dates and durations in the
templates are written in that language too. In a template, whatever is
printed and is not a text of the table goes through one of seven helpers, Jinja macros that the
generator puts in front of the templates that use them: ``cave_word`` (a word for a state),
``cave_number``, ``cave_date``, ``cave_name`` (a name or identifier of the owner's files),
``cave_sentence`` (a sentence from an integration's attribute), both escaped for Markdown as
``markdown_text`` does, ``cave_stranger`` (a text from outside the owner's files, or a sentence
that can hold one: a device's name, an error), cleaned and escaped as ``cleaned`` and
``markdown_stranger`` of ``shown.py`` do, and ``cave_escaped`` (a text its maker has escaped
already: the TV's title, the weather service's text). So a list in a template holds the names as
they are.
``tests/tools/test_dashboard_texts.py`` finds a text that gets past the table.

Built-in cards, and the system's own three (concept sections 6 and 10).
``ALLOWED_CARD_OPTIONS`` and its companions list every card type, option, feature and badge the
generator may emit, taken from the Home Assistant 2026.10 frontend documentation (2026.11 for the
statistics cards) and from ``homeassistant/www``; ``check_dashboard`` verifies a dashboard
against them and the generator runs it before writing anything.
"""

import argparse
import html
import json
import os
import re
import sys
import tempfile
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Any, cast

import yaml

# The lamps' file is read, validated and turned into rule B3's automations by tools/lamps.py, its
# validator. Imported from the repository's root (the tests, the type check) it is tools.lamps; run
# as /cave/tools/render_dashboard.py, also with `python -I`, which puts no directory on the path,
# it is the file beside this one.
if __package__:
    from tools import cameras as camera_file
    from tools import dashboard_texts as texts
    from tools import features
    from tools import household as household_file
    from tools import lamps as lamp_file
    from tools import plan as plan_file
    from tools import tv as tv_file
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import cameras as camera_file  # type: ignore[import-not-found, no-redef]
    import dashboard_texts as texts  # type: ignore[import-not-found, no-redef]
    import features  # type: ignore[import-not-found, no-redef]
    import household as household_file  # type: ignore[import-not-found, no-redef]
    import lamps as lamp_file  # type: ignore[import-not-found, no-redef]
    import plan as plan_file  # type: ignore[import-not-found, no-redef]
    import tv as tv_file  # type: ignore[import-not-found, no-redef]

SUPPORTED_VERSION = 1

# The options of the generator that take an applied optional file.
_OPTIONAL_FILES = (
    "costs", "garage", "cooling", "lamps", "laundry", "parcels", "cameras", "bins", "dwd",
    "batteries", "tv", "household", "plan",
)  # fmt: skip

# A file that is not English says so after its header, and ``cave`` reads it back
# (ops/cave_ops/dashboard.py).
LANGUAGE_LINE = "# Language: "

WALL_HEADER = (
    "# Generated by tools/render_dashboard.py from the applied files by `./cave apply`.\n"
    "# Do not edit: the next `./cave apply` overwrites this file.\n"
)

HEADER = (
    "# Generated by tools/render_dashboard.py from the applied heating.yaml by `./cave apply`.\n"
    "# Do not edit: the next `./cave apply` overwrites this file.\n"
)

# ---------------------------------------------------------------------------------------------
# Allow-list. Home Assistant 2026.10 frontend documentation, https://www.home-assistant.io/dashboards/.
# A card type or option that is not listed here cannot be emitted; one that is listed but
# does not exist shows as an error card in the browser, so every entry was checked against the
# documentation of its card, not written from memory.
# ---------------------------------------------------------------------------------------------

_ACTION_OPTIONS = {"tap_action", "hold_action", "double_tap_action"}

# The plan card's configuration; the neon plan card's is the same, with `tabs`.
_PLAN_OPTIONS = frozenset(
    {"type", "language", "floors", "people", "outdoor_temperature", "outdoor_humidity"}
    | {"weather", "grid_options"}
)

# The wall card's configuration; the neon card's is the same, with `tabs`.
_WALL_OPTIONS = frozenset(
    {"type", "language", "rooms", "people", "machines", "weather", "outdoor_temperature"}
    | {"outdoor_humidity", "home_mode", "lamps", "alerts", "settings_path"}
    | {"maintenance_path", "everything_off", "good_night", "parcels"}
    | {"cameras", "occupied", "camera_pause", "bins", "warnings", "words", "tv", "shopping"}
    | {"appointments", "on_our_way"}
)

ALLOWED_CARD_OPTIONS: dict[str, frozenset[str]] = {
    "entities": frozenset(
        {"type", "entities", "title", "icon", "show_header_toggle", "theme", "color"}
        | {"header", "footer"}
    ),
    "heading": frozenset({"type", "heading", "heading_style", "icon", "badges", "tap_action"}),
    "history-graph": frozenset(
        {"type", "entities", "hours_to_show", "title", "show_names", "logarithmic_scale"}
        | {"min_y_axis", "max_y_axis", "fit_y_data", "expand_legend"}
    ),
    # https://www.home-assistant.io/dashboards/statistics-graph/ and /dashboards/statistic/, read
    # in the documentation's source (home-assistant.io, source/_dashboards/statistics-graph.markdown
    # and statistic.markdown) on 2 December 2026, for Home Assistant 2026.11. Both take an external
    # statistic ID such as cave_costs:<radiator>_units in place of an entity.
    "statistics-graph": frozenset(
        {"type", "entities", "days_to_show", "chart_type", "stat_types", "title", "period"}
        | {"hide_legend", "logarithmic_scale", "min_y_axis", "max_y_axis", "fit_y_data"}
        | {"expand_legend", "energy_date_selection", "collection_key"}
    ),
    "statistic": frozenset(
        {"type", "entity", "stat_type", "name", "icon", "unit", "period", "theme", "footer"}
        | {"collection_key"}
    ),
    "markdown": frozenset(
        {"type", "content", "title", "card_size", "entity_id", "theme", "show_empty", "text_only"}
        | _ACTION_OPTIONS
        | {"visibility"}
    ),
    "thermostat": frozenset(
        {"type", "entity", "name", "theme", "show_current_as_primary", "features"}
    ),
    # https://www.home-assistant.io/dashboards/vertical-stack/: only to put a notice above the
    # one card of a panel view (``_one``).
    "vertical-stack": frozenset({"type", "cards"}),
    "tile": frozenset(
        {"type", "entity", "name", "icon", "color", "show_entity_picture", "vertical"}
        | {"hide_state", "state_content", "time_format", "features", "features_position"}
        | _ACTION_OPTIONS
        | {"icon_tap_action", "icon_hold_action", "icon_double_tap_action"}
        | {"visibility", "grid_options"}
    ),
    # The system's own cards (work packages 70, 84 and 85, concept sections 6 and 10): their
    # configuration as this generator writes it, homeassistant/www.
    "custom:cave-month-card": frozenset(
        {"type", "language", "rooms", "costs", "laundry", "costs_page", "grid_options"}
    ),
    "custom:cave-parcels-card": frozenset({"type", "language", "grid_options"}),
    "custom:cave-wall-card": _WALL_OPTIONS,
    "custom:cave-neon-card": _WALL_OPTIONS | {"tabs"},
    "custom:cave-plan-card": _PLAN_OPTIONS,
    "custom:cave-neon-plan-card": _PLAN_OPTIONS | {"tabs"},
    # https://www.home-assistant.io/dashboards/todo-list/: the list's card, only with the entity.
    "todo-list": frozenset({"type", "entity", "grid_options"}),
    # https://www.home-assistant.io/dashboards/calendar/: as a list of the next 7 days.
    "calendar": frozenset({"type", "entities", "initial_view", "grid_options"}),
    # https://www.home-assistant.io/dashboards/map/: Home Assistant's own map card beside the
    # plan card, only with the options used here.
    "map": frozenset(
        {"type", "entities", "default_zoom", "hours_to_show", "theme_mode", "grid_options"}
    ),
}

# The size of a card in a section (`grid_options`): what the card editor's Layout tab writes
# (https://www.home-assistant.io/dashboards/cards/, "Layout", its "Full width" switch writes
# `columns: full`; read in the frontend of Home Assistant 2026.11.3, 20261028.8,
# hui-card-layout-editor.ts, on 9 December 2026, and again in 20261125.5 of 2026.12.2).
ALLOWED_GRID_OPTIONS = frozenset({"columns"})
# The calendar card alone also gets a height (same source): at its own it shows about five entries.
CALENDAR_GRID_OPTIONS = ALLOWED_GRID_OPTIONS | {"rows"}

ALLOWED_CARD_TYPES = frozenset(ALLOWED_CARD_OPTIONS)

# Features of tile and thermostat cards, https://www.home-assistant.io/dashboards/features/.
ALLOWED_FEATURE_OPTIONS: dict[str, frozenset[str]] = {
    "climate-hvac-modes": frozenset({"type", "style", "hvac_modes"}),
    "climate-preset-modes": frozenset({"type", "style", "preset_modes"}),
    "numeric-input": frozenset({"type", "style"}),
    # Only with the controls of TV_CONTROLS: the default has a power key (concept section 23.2).
    "media-player-playback": frozenset({"type", "controls"}),
}
TV_CONTROLS = ("volume_down", "media_play", "media_pause", "volume_up")

# Heading badges, https://www.home-assistant.io/dashboards/heading/#heading-badges.
ALLOWED_BADGE_OPTIONS: dict[str, frozenset[str]] = {
    "entity": frozenset(
        {"type", "entity", "name", "icon", "color", "show_icon", "show_state", "state_content"}
        | _ACTION_OPTIONS
    ),
}

# Options of an entity row given as a mapping (an entities card row without a `type`).
ALLOWED_ROW_OPTIONS = frozenset({"entity", "name", "icon", "secondary_info"})

# Special rows of the entities card (https://www.home-assistant.io/dashboards/entities/, "Special
# row elements", read in the documentation's source, source/_dashboards/entities.markdown, on
# 7 December 2026; both rows are years older than Home Assistant 2026.11).
ALLOWED_SPECIAL_ROW_OPTIONS: dict[str, frozenset[str]] = {
    "buttons": frozenset({"type", "entities"}),
    # An entity's attribute as a row of its own, the same page, "Attribute" (read in
    # source/_dashboards/entities.markdown on 10 December 2026; its `time_format` is left out).
    "attribute": frozenset({"type", "entity", "attribute", "prefix", "suffix", "name", "icon"}),
}
# One button of a `buttons` row (the same page). Its name shows only with `show_name: true`.
ALLOWED_BUTTON_OPTIONS = frozenset(
    {"entity", "name", "icon", "image", "show_name", "show_icon"} | _ACTION_OPTIONS
)

# The conditions of a card's `visibility` in a sections view, which are the conditional card's
# (https://www.home-assistant.io/dashboards/conditional/, "Card conditions", read in
# source/_dashboards/conditional.markdown on 7 December 2026). `entity` is the documented key.
ALLOWED_CONDITION_OPTIONS: dict[str, frozenset[str]] = {
    "state": frozenset({"condition", "entity", "state", "state_not"}),
    # `attribute` compares an attribute instead of the state (the frontend's condition check).
    "numeric_state": frozenset({"condition", "entity", "attribute", "above", "below"}),
    "or": frozenset({"condition", "conditions"}),
}

# The `name` of a card, row or badge is a text, or a name item (or a list of them) that the
# frontend fills in from Home Assistant's registries. The frontend of Home Assistant 2026.12.4
# (home-assistant-frontend 20261125.7, as 20261028.8 of 2026.11.3, `computeEntityNameDisplay`,
# used by entity rows, tiles
# and badges) knows the item types entity, device, parent_device, area, floor and text; `entity`
# is the entity's own name, without its device's.
ALLOWED_NAME_ITEM_OPTIONS: dict[str, frozenset[str]] = {
    "entity": frozenset({"type"}),
}

# `subview` and `back_path`: a view that is not a tab and has a back arrow
# (https://www.home-assistant.io/dashboards/views/, "Subview", read in
# source/dashboards/views.markdown on 7 December 2026).
# `max_columns` and a section's `column_span` give the plan card the view's whole width (the
# same page, "Sections view").
ALLOWED_VIEW_OPTIONS = frozenset(
    {"title", "path", "icon", "type", "sections"} | {"subview", "back_path", "max_columns"}
)
ALLOWED_SECTION_OPTIONS = frozenset({"type", "cards", "column_span"})
# The wall dashboard is one card that fills the screen.
ALLOWED_PANEL_VIEW_OPTIONS = frozenset({"title", "path", "type", "cards"})

ENTITY_ID = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")
COST_ID = re.compile(r"^[a-z0-9][a-z0-9_]*$")
ROOM_ID = re.compile(r"^[a-z0-9][a-z0-9_]*$")


class DashboardError(Exception):
    """The input cannot be turned into a dashboard; the message says why, in one line."""


# ---------------------------------------------------------------------------------------------
# Reading heating.yaml
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Room:
    """What the dashboard needs to know about one room."""

    id: str
    name: str
    temperature_sensor: str | None = None
    humidity_sensor: str | None = None
    windows: tuple[str, ...] = ()
    schedule: str | None = None
    window_detection: tuple[str, ...] = ()
    """Entities counted as windows by the insights only (concept section 5.8)."""
    preheat: bool | None = None
    """The room's ``preheat`` (concept section 5.9): ``False`` leaves it out of the pre-heat."""
    takes_part: bool = False
    """Whether the room has ``sensor.cave_<room>_preheat``: the pre-heat is configured, the room
    is not left out, and its schedule is a schedule entity (concept section 5.9, P10)."""
    mould: bool | None = None
    """The room's ``mould`` (concept section 5.12): ``False`` leaves it out of the mould guard."""
    mould_guarded: bool = False
    """Whether the room has ``sensor.cave_<room>_mould_risk``: the mould guard is configured, the
    room is not left out, and it has a temperature and a humidity sensor (M1)."""
    follows_away: bool = True
    """The room's ``follows_away`` (concept section 5.1): ``False`` keeps it on its schedule
    while the home is away."""
    damp_in_summer: bool = False
    """Whether the room has ``binary_sensor.cave_<room>_airing_damp``: the summer hints are
    configured and the room is marked ``damp_in_summer`` (concept section 5.15)."""

    @property
    def window_sources(self) -> bool:
        """Whether the insights count this room's windows (``sensor.cave_<room>_window_open_time``
        exists)."""
        return bool(self.windows or self.window_detection)


@dataclass(frozen=True)
class WatchedRoom:
    """A room without a thermostat (``watched_rooms``, concept section 5.1, work package 51):
    shown, never heated."""

    id: str
    name: str
    temperature_sensor: str
    humidity_sensor: str | None = None
    mould: bool | None = None
    """The room's ``mould``: ``False`` leaves it out of the mould guard."""
    mould_guarded: bool = False
    """Whether the room has ``sensor.cave_<room>_mould_risk``: the mould guard is configured, the
    room is not left out, and it has a humidity sensor (M1)."""
    damp_in_summer: bool = False
    """As a heated room's."""


@dataclass(frozen=True)
class Home:
    """What the dashboard needs to know about the home."""

    presence: tuple[str, ...] = ()
    rooms: tuple[Room, ...] = field(default_factory=tuple)
    outdoor_temperature: str | None = None
    """The source the heating reads the outdoor temperature from (concept section 5.7)."""
    outdoor_humidity: str | None = None
    """The outdoor humidity sensor beside it (concept section 5.1), for the cards."""
    summer: bool = False
    """Whether the summer mode is configured (``summer:``, possibly empty)."""
    insights: bool = False
    """Whether the heating insights are configured (``insights:``, possibly empty)."""
    preheat: bool = False
    """Whether the learning pre-heat is configured (``preheat:``, possibly empty)."""
    window_reminder: bool = False
    """Whether the window-open reminder is configured (``window_reminder:``, possibly empty)."""
    airing_reminder: bool = False
    """Whether the airing reminder is configured (``airing_reminder:``, possibly empty)."""
    summer_hints: bool = False
    """Whether the summer hints are configured (``summer_hints:``, possibly empty)."""
    dry_air: bool = False
    """Whether the "Dry air" hint is configured (``dry_air:``, possibly empty)."""
    leaving_note: bool = False
    """Whether the note at leaving is configured (``leaving_note:``, possibly empty)."""
    holiday: bool = False
    """Whether holiday mode is configured (``holiday:``, possibly empty)."""
    mould: bool = False
    """Whether the mould guard is configured (``mould:``, possibly empty)."""
    radiator_check: bool = False
    """Whether the weak radiator check is configured (``radiator_check:``, possibly empty)."""
    watched_rooms: tuple[WatchedRoom, ...] = field(default_factory=tuple)
    """The rooms without a thermostat, in the order of the file."""
    other_rooms: tuple[tuple[str, str], ...] = ()
    """The ``id`` and ``name`` of each entry of the window reminder's ``other_rooms``."""
    guest_mode: str | None = None
    """The helper of ``guest_mode`` (concept section 5.19)."""
    days_off: bool = False
    """Whether public holidays and days off are configured (``days_off:``, possibly empty)."""

    @property
    def room_names(self) -> dict[str, str]:
        """The name of every room of the file by its id: ``rooms``, ``watched_rooms`` and
        ``other_rooms``, one room of the home each id."""
        names = dict(self.other_rooms)
        names.update({room.id: room.name for room in self.watched_rooms})
        names.update({room.id: room.name for room in self.rooms})
        return names


def _entity_id(value: Any, where: str) -> str:
    if not isinstance(value, str) or not ENTITY_ID.fullmatch(value):
        raise DashboardError(f"{where}: {value!r} is not an entity ID such as sensor.living_room")
    return value


def _entity_list(value: Any, where: str) -> tuple[str, ...]:
    """One entity ID or a list of them; ``None`` means none."""
    if value is None:
        return ()
    items = [value] if isinstance(value, str) else value
    if not isinstance(items, list):
        raise DashboardError(f"{where}: expected an entity ID or a list of them")
    return tuple(_entity_id(item, where) for item in items)


def _optional_entity(value: Any, where: str) -> str | None:
    return None if value is None else _entity_id(value, where)


def _parse_room(raw: Any, index: int) -> Room:
    where = f"rooms[{index}]"
    if not isinstance(raw, Mapping):
        raise DashboardError(f"{where}: expected a mapping with id and name")
    room_id = raw.get("id")
    if not isinstance(room_id, str) or not ROOM_ID.fullmatch(room_id):
        raise DashboardError(f"{where}: id {room_id!r} must be a lower-case ASCII slug")
    where = f"room {room_id}"
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        raise DashboardError(f"{where}: name must be a non-empty text")
    return Room(
        id=room_id,
        name=name,
        temperature_sensor=_optional_entity(
            raw.get("temperature_sensor"), f"{where}, temperature_sensor"
        ),
        humidity_sensor=_optional_entity(raw.get("humidity_sensor"), f"{where}, humidity_sensor"),
        windows=_entity_list(raw.get("windows"), f"{where}, windows"),
        schedule=_optional_entity(raw.get("schedule"), f"{where}, schedule"),
        window_detection=_entity_list(raw.get("window_detection"), f"{where}, window_detection"),
        preheat=_optional_bool(raw.get("preheat"), f"{where}, preheat"),
        mould=_optional_bool(raw.get("mould"), f"{where}, mould"),
        follows_away=_follows_away(raw, where),
    )


def _parse_watched_room(raw: Any, index: int) -> WatchedRoom:
    where = f"watched_rooms[{index}]"
    if not isinstance(raw, Mapping):
        raise DashboardError(f"{where}: expected a mapping with id, name and temperature_sensor")
    room_id = raw.get("id")
    if not isinstance(room_id, str) or not ROOM_ID.fullmatch(room_id):
        raise DashboardError(f"{where}: id {room_id!r} must be a lower-case ASCII slug")
    where = f"watched room {room_id}"
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        raise DashboardError(f"{where}: name must be a non-empty text")
    return WatchedRoom(
        id=room_id,
        name=name.strip(),  # as cave_heating's schema does
        temperature_sensor=_entity_id(
            raw.get("temperature_sensor"), f"{where}, temperature_sensor"
        ),
        humidity_sensor=_optional_entity(raw.get("humidity_sensor"), f"{where}, humidity_sensor"),
        mould=_optional_bool(raw.get("mould"), f"{where}, mould"),
    )


def _follows_away(raw: Mapping[str, Any], where: str) -> bool:
    """The room's ``follows_away``: ``true`` when left out; anything but a boolean, ``null``
    included, is refused, as cave_heating's validator refuses it."""
    value = raw.get("follows_away", True)
    if not isinstance(value, bool):
        raise DashboardError(f"{where}, follows_away: expected true or false")
    return value


def _optional_bool(value: Any, where: str) -> bool | None:
    if value is not None and not isinstance(value, bool):
        raise DashboardError(f"{where}: expected true or false")
    return value


def _marked(raw: Mapping[str, Any]) -> bool:
    value = _optional_bool(raw.get("damp_in_summer"), f"room {raw.get('id')}, damp_in_summer")
    return value is True


def parse_home(data: Any) -> Home:
    """Read the keys the dashboard uses from a parsed ``heating.yaml``."""
    if not isinstance(data, Mapping):
        raise DashboardError("the file must be a mapping with a `rooms` list")
    version = data.get("version", SUPPORTED_VERSION)
    if version != SUPPORTED_VERSION:
        raise DashboardError(
            f"version {version!r} is not supported by this dashboard generator "
            f"(it reads version {SUPPORTED_VERSION})"
        )
    raw_rooms = data.get("rooms")
    if raw_rooms is None:
        raw_rooms = []
    if not isinstance(raw_rooms, list):
        raise DashboardError("`rooms` must be a list")
    rooms = tuple(_parse_room(raw, index) for index, raw in enumerate(raw_rooms))
    raw_watched = data.get("watched_rooms")
    if raw_watched is None:
        raw_watched = []
    if not isinstance(raw_watched, list):
        raise DashboardError("`watched_rooms` must be a list")
    watched = tuple(_parse_watched_room(raw, index) for index, raw in enumerate(raw_watched))
    seen: set[str] = set()
    for room_id in [room.id for room in rooms] + [room.id for room in watched]:
        if room_id in seen:
            raise DashboardError(f"room id {room_id} is used twice")
        seen.add(room_id)
    summer = data.get("summer")
    if summer is not None and not isinstance(summer, Mapping):
        raise DashboardError("summer: expected a mapping of the summer mode's settings, or {}")
    insights = data.get("insights")
    if insights is not None and not isinstance(insights, Mapping):
        raise DashboardError("insights: expected a mapping of the insights' settings, or {}")
    preheat = data.get("preheat")
    if preheat is not None and not isinstance(preheat, Mapping):
        raise DashboardError("preheat: expected a mapping of the pre-heat's settings, or {}")
    if preheat is not None:
        rooms = tuple(
            replace(
                room,
                takes_part=room.preheat is not False
                and (room.schedule or "").startswith("schedule."),
            )
            for room in rooms
        )
    reminder = data.get("window_reminder")
    if reminder is not None and not isinstance(reminder, Mapping):
        raise DashboardError(
            "window_reminder: expected a mapping of the window reminder's settings, or {}"
        )
    airing = data.get("airing_reminder")
    if airing is not None and not isinstance(airing, Mapping):
        raise DashboardError(
            "airing_reminder: expected a mapping of the airing reminder's settings, or {}"
        )
    hints = data.get("summer_hints")
    if hints is not None and not isinstance(hints, Mapping):
        raise DashboardError(
            "summer_hints: expected a mapping of the summer hints' settings, or {}"
        )
    dry_air = data.get("dry_air")
    if dry_air is not None and not isinstance(dry_air, Mapping):
        raise DashboardError('dry_air: expected a mapping of the "Dry air" hint\'s settings, or {}')
    if hints is not None:
        rooms = tuple(
            replace(room, damp_in_summer=_marked(raw_rooms[index]))
            for index, room in enumerate(rooms)
        )
        watched = tuple(
            replace(room, damp_in_summer=_marked(raw_watched[index]))
            for index, room in enumerate(watched)
        )
    leaving = data.get("leaving_note")
    if leaving is not None and not isinstance(leaving, Mapping):
        raise DashboardError(
            "leaving_note: expected a mapping of the settings of the note at leaving, or {}"
        )
    holiday = data.get("holiday")
    if holiday is not None and not isinstance(holiday, Mapping):
        raise DashboardError("holiday: expected a mapping of holiday mode's settings, or {}")
    guest = data.get("guest_mode")
    if guest is not None and not isinstance(guest, Mapping):
        raise DashboardError("guest_mode: expected a mapping of guest mode's settings")
    days_off = data.get("days_off")
    if days_off is not None and not isinstance(days_off, Mapping):
        raise DashboardError("days_off: expected a mapping of the settings of days off, or {}")
    mould = data.get("mould")
    if mould is not None and not isinstance(mould, Mapping):
        raise DashboardError("mould: expected a mapping of the mould guard's settings, or {}")
    radiator = data.get("radiator_check")
    if radiator is not None and not isinstance(radiator, Mapping):
        raise DashboardError(
            "radiator_check: expected a mapping of the radiator check's settings, or {}"
        )
    if mould is not None:
        rooms = tuple(
            replace(
                room,
                mould_guarded=room.mould is not False
                and room.temperature_sensor is not None
                and room.humidity_sensor is not None,
            )
            for room in rooms
        )
        watched = tuple(
            replace(
                room,
                mould_guarded=room.mould is not False and room.humidity_sensor is not None,
            )
            for room in watched
        )
    return Home(
        presence=_entity_list(data.get("presence"), "presence"),
        rooms=rooms,
        outdoor_temperature=_optional_entity(
            data.get("outdoor_temperature"), "outdoor_temperature"
        ),
        outdoor_humidity=_optional_entity(data.get("outdoor_humidity"), "outdoor_humidity"),
        summer=summer is not None,
        insights=insights is not None,
        preheat=preheat is not None,
        window_reminder=reminder is not None,
        airing_reminder=airing is not None,
        summer_hints=hints is not None,
        dry_air=dry_air is not None,
        leaving_note=leaving is not None,
        holiday=holiday is not None,
        mould=mould is not None,
        radiator_check=radiator is not None,
        watched_rooms=watched,
        other_rooms=_other_rooms(reminder),
        guest_mode=None if guest is None else _entity_id(guest.get("entity"), "guest_mode.entity"),
        days_off=days_off is not None,
    )


def _other_rooms(reminder: Mapping[str, Any] | None) -> tuple[tuple[str, str], ...]:
    """The ``id`` and ``name`` of the entries of ``other_rooms``; one without both is skipped,
    as the heating's validator judges them."""
    raw = reminder.get("other_rooms") if reminder is not None else None
    return tuple(
        (entry["id"], entry["name"])
        for entry in (raw if isinstance(raw, list) else [])
        if isinstance(entry, Mapping)
        and isinstance(entry.get("id"), str)
        and isinstance(entry.get("name"), str)
    )


def load_home(path: Path) -> Home:
    """Read and parse a ``heating.yaml``."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise DashboardError(f"{path}: no such file") from None
    except (OSError, UnicodeDecodeError) as err:
        raise DashboardError(f"{path}: cannot be read: {err}") from None
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as err:
        mark = getattr(err, "problem_mark", None)
        where = f" at line {mark.line + 1}, column {mark.column + 1}" if mark is not None else ""
        problem = getattr(err, "problem", None) or "invalid YAML"
        raise DashboardError(f"{path}: not valid YAML{where}: {problem}") from None
    try:
        return parse_home(data)
    except DashboardError as err:
        raise DashboardError(f"{path}: {err}") from None


# ---------------------------------------------------------------------------------------------
# The texts (work package 79): every one from the table, put into the file by a helper that
# escapes it for its place, and in a template whatever else is printed through a macro
# ---------------------------------------------------------------------------------------------

_LANGUAGE: ContextVar[str] = ContextVar("dashboard_language", default=texts.ENGLISH)


@contextmanager
def speaking(language: str) -> Iterator[None]:
    """The language of every text made inside the block."""
    before = _LANGUAGE.set(language)
    try:
        yield
    finally:
        _LANGUAGE.reset(before)


def _t(key: str, /, **values: str) -> str:
    """A text as a plain YAML value."""
    return texts.fill(key, _LANGUAGE.get(), **values)


# The longest piece of one string in a template and of one line of raw text, so that the lines of
# the generated files stay within yamllint's 120 characters.
_STRING_WIDTH = 56
_RAW_WIDTH = 90


def _quoted(piece: str) -> str:
    """One Jinja string literal."""
    if any(char in piece for char in "'\\\n\r"):
        return json.dumps(piece, ensure_ascii=False)
    return f"'{piece}'"


def _string(text: str) -> str:
    """``text`` as a string of a Jinja expression, a long one in several pieces joined by ``~``."""
    pieces: list[str] = [""]
    for word in re.split(r"(?<= )", text):
        if pieces[-1] and len(pieces[-1]) + len(word) > _STRING_WIDTH:
            pieces.append("")
        pieces[-1] += word
    return " ~\n   ".join(_quoted(piece) for piece in pieces)


def _as_is(text: str) -> str:
    """``text`` as raw text of a template, which the markdown card renders whatever it holds: as
    it is, or as a string where Jinja would read something of it."""
    if any(opening in text for opening in ("{{", "{%", "{#")) or text.endswith("{"):
        return "{{ " + _string(text) + " }}"
    return text


def _raw(key: str, /, wrap: bool = False, **values: str) -> str:
    """A text as raw text of a template, each value a piece of template that prints it. With
    ``wrap`` a long one goes on in the next line inside a Jinja comment, ``{#`` at the end and
    ``#}`` at the start, which renders as nothing (the markdown card renders every line break)."""
    lines: list[list[tuple[bool, str]]] = [[]]
    width = 0
    for is_value, piece in texts.split(key, _LANGUAGE.get(), set(values)):
        atoms = [values[piece]] if is_value else re.split(r"(?<= )", piece) if wrap else [piece]
        for atom in atoms:
            if wrap and width and width + len(atom) > _RAW_WIDTH:
                lines.append([])
                width = 0
            lines[-1].append((is_value, atom))
            width += len(atom)
    written = []
    for line in lines:
        found, literal = "", ""
        for is_value, atom in line:
            if is_value:
                found += (_as_is(literal) if literal else "") + atom
                literal = ""
            else:
                literal += atom
        written.append(found + (_as_is(literal) if literal else ""))
    return "{#\n#}".join(written)


def _expr(key: str, /, **values: str) -> str:
    """A text as a Jinja expression, each value an expression that gives it."""
    return " ~ ".join(
        values[piece] if is_value else _string(piece)
        for is_value, piece in texts.split(key, _LANGUAGE.get(), set(values))
    )


def _words(words: Mapping[str, str]) -> str:
    """A Jinja mapping of each raw word of a state or attribute to the table's word for it."""
    return "{" + ",\n  ".join(f"{_quoted(raw)}: {_expr(key)}" for raw, key in words.items()) + "}"


# The words of a state that has no value (rule N5), for the helpers of numbers and dates.
_NO_VALUE = {"unknown": "state_unknown", "unavailable": "state_unavailable"}


def _date_bodies() -> tuple[str, str]:
    """The bodies of ``cave_number`` and ``cave_date``. English writes a number as it comes and a
    date with Python's own names; every other language writes a decimal comma, the day before the
    month, the names of months and weekdays from the table and a long duration in hours."""
    no_value = _words(_NO_VALUE)
    if _LANGUAGE.get() == texts.ENGLISH:
        return (
            f"{{{{ {no_value}.get(value | string, value) }}}}",
            "\n{%- if style == 'clock' %}{{ value.strftime('%H:%M') }}"
            "\n{%- elif style == 'long' %}{{ value.day ~ ' ' ~ value.strftime('%B %Y, %H:%M') }}"
            "\n{%- elif style == 'day_month' %}{{ value.day ~ ' ' ~ value.strftime('%B') }}"
            "\n{%- elif style == 'weekday' %}{{ value.strftime('%a %d.%m.') }}"
            f"\n{{%- else %}}{{{{ {no_value}.get(value | string, value) }}}}"
            "\n{%- endif -%}\n",
        )
    months = "[" + ",\n  ".join(_expr(f"month_{number}") for number in range(1, 13)) + "]"
    days = "[" + ", ".join(_expr(key) for key in _DAY_WORDS.values()) + "]"
    number = (
        "{%- set s = value | string -%}\n"
        f"{{{{ {no_value}.get(s,\n"
        "  s | regex_replace('^(-?\\\\d+)\\\\.(\\\\d+)$', '\\\\1,\\\\2')) }}"
    )
    # A date as ISO 8601 writes it, a month (YYYY-MM), a day of a month (MM-DD) and a span of two
    # days ("... to ..."), as the integrations give them; anything else as it comes.
    iso = "'(\\\\d{4})-(\\\\d{2})-(\\\\d{2})', '\\\\3.\\\\2.\\\\1'"
    month_day = "'^\\\\d{2}-\\\\d{2}$'"
    date = "".join(
        (
            "\n{%- if style == 'clock' %}{{ value.strftime('%H:%M') }}",
            "\n{%- elif style == 'long' %}{{ value.strftime('%d.%m.%Y, %H:%M') ~ ' Uhr' }}",
            "\n{%- elif style == 'day_month' %}",
            f"\n{{{{- value.day ~ '. ' ~ {months}[value.month - 1] }}}}",
            "\n{%- elif style == 'weekday' %}",
            f"\n{{{{- {days}[value.weekday()] ~ ' ' ~ value.strftime('%d.%m.') }}}}",
            "\n{%- elif style == 'duration' %}",
            "\n{%- set m = value | int(-1) -%}",
            "\n{%- if m >= 60 and m % 60 == 0 %}",
            _raw("duration_full_hours", hours="{{ m // 60 }}"),
            "\n{%- elif m >= 60 %}",
            _raw("duration_hours", hours="{{ m // 60 }}", minutes="{{ m % 60 }}"),
            "\n{%- elif m >= 0 %}",
            _raw("duration_minutes", minutes="{{ m }}"),
            f"\n{{%- else %}}{{{{ {no_value}.get(value | string, value) }}}}{{% endif -%}}",
            "\n{%- else %}",
            "\n{%- set s = value | string -%}",
            "\n{%- if s | regex_match('^\\\\d{4}-(0[1-9]|1[0-2])$') %}",
            f"\n{{{{- {months}[s[5:] | int - 1] ~ ' ' ~ s[:4] }}}}",
            f"\n{{%- elif s | regex_match({month_day}) %}}{{{{ s[3:] ~ '.' ~ s[:2] ~ '.' }}}}",
            "\n{%- else %}",
            f"\n{{%- set d = s | regex_replace({iso}) -%}}",
            "\n{%- set p = d.split(' to ') -%}",
            "\n{%- if p | count == 2 %}{{ ",
            _expr("period_from_to", start="p[0]", end="p[1]"),
            " }}",
            f"\n{{%- else %}}{{{{ {no_value}.get(d, d) }}}}",
            "\n{%- endif -%}",
            "\n{%- endif -%}",
            "\n{%- endif -%}\n",
        )
    )
    return number, date


def _plain_body() -> str:
    """The body of ``cave_name`` and ``cave_sentence``: what ``markdown_text`` does, in the
    template, for what is only known there."""
    special = _quoted(f"([{re.escape(_MARKDOWN_SPECIAL)}])")
    escaped = _quoted(r"\\\1")
    return (
        "{{ (value | string).split() | join(' ')\n"
        f"  | regex_replace({special},\n  {escaped}) }}}}"
    )


# What a stranger's text is escaped by: every ASCII punctuation character, which Markdown reads as
# itself after a backslash, so that nothing of it is markup, HTML or a link.
_PUNCTUATION = "([!-/:-@\\\\[-`{-~])"
# A backslash and the found character, as a string of Jinja, which reads its escapes once more.
_ESCAPED = r"\\\\\\1"
# The general blocks of combining marks, as a string of Jinja.
_MARK = r"[\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f]"
_SET_MARK = f"{{%- set mark = '{_MARK}' -%}}\n"
# ``cleaned`` of ``shown.py``: ``text`` from ``value``, with ``mark`` set. Only the combining marks
# of the general blocks are counted, since a template cannot ask what kind of character one is.
_CLEANED = (
    "{%- set seen = namespace(text='') -%}\n"
    "{%- for c in (value | string).split() | join(' ') if c.isprintable() -%}\n"
    "{%- set seen.text = seen.text ~ c -%}\n"
    "{%- endfor -%}\n"
    "{%- set text = (seen.text\n"
    "  | regex_replace('(' ~ mark ~ '{2})' ~ mark ~ '+', '\\\\1')).split() | join(' ') -%}\n"
)
# ``markdown_stranger`` of ``shown.py``, of ``text``.
_STRANGER = f"text | regex_replace('{_PUNCTUATION}', '{_ESCAPED}')"


def _macros() -> dict[str, str]:
    """The seven helpers by name. ``cave_word`` shows a word it does not have as it comes;
    ``cave_escaped`` prints what its maker has escaped already."""
    number, date = _date_bodies()
    plain = _plain_body()
    bodies = {
        "cave_word": ("value, words", "{{ words.get(value | string, value) }}"),
        "cave_number": ("value", number),
        "cave_date": ("value, style='as_is'", date),
        "cave_name": ("value", plain),
        "cave_sentence": ("value", plain),
        "cave_stranger": ("value", f"\n{_SET_MARK}{_CLEANED}{{{{ {_STRANGER} }}}}"),
        "cave_escaped": ("value", "{{ value }}"),
    }
    return {
        name: f"{{%- macro {name}({arguments}) -%}}{body}{{%- endmacro -%}}\n"
        for name, (arguments, body) in bodies.items()
    }


def _with_helpers(body: str) -> str:
    """A template with the helpers it calls in front of it."""
    return (
        "".join(macro for name, macro in _macros().items() if re.search(rf"\b{name}\(", body))
        + body
    )


# Where a template takes a text: ``@key@`` as raw text, ``@~key@`` as raw text that may go on in
# the next line, ``@=key@`` as a string of an expression, ``@NAME@`` as the caller gives it.
_SLOT = re.compile(r"@([=~]?)([A-Za-z0-9_]+)@")


def _slots(template: str, /, **values: str) -> str:
    """A template with its texts in its slots. One pass, so that nothing inside a value, such as
    a name, is read as a slot."""

    def found(match: re.Match[str]) -> str:
        flag, name = match[1], match[2]
        if name in values:
            return values[name]
        return _expr(name) if flag == "=" else _raw(name, wrap=flag == "~")

    return _SLOT.sub(found, template)


def _fill(template: str, /, **values: str) -> str:
    """A template with its texts and the helpers they need."""
    return _with_helpers(_slots(template, **values))


# ---------------------------------------------------------------------------------------------
# Building the dashboard
# ---------------------------------------------------------------------------------------------

Card = dict[str, Any]


def _section(cards: list[Card]) -> dict[str, Any]:
    return {"type": "grid", "cards": cards}


def _entity_badge(entity: str) -> Card:
    return {"type": "entity", "entity": entity, "show_state": True}


def _presence_badge(entity: str) -> Card:
    """A chip of who is home: the entity's own name, and its icon in the state's colour while the
    entity is at home (a `device_tracker` or `person` in any state but `not_home`), grey while it
    is away or has no state. `state_content: name` shows the name in place of the state, and
    `color: state` colours the icon from the entity's state, as the frontend does for
    `stateActive` (read in the frontend of Home Assistant 2026.12.4, 20261125.7)."""
    return {
        "type": "entity",
        "entity": entity,
        "show_icon": True,
        "show_state": True,
        "state_content": "name",
        "color": "state",
    }


# The name of an entity without the name of its device. The cave entities of a room belong to
# the room's device, so Home Assistant calls them "Wohnzimmer Comfort temperature"; under the
# room's heading the room is named already, and on a phone the prefix pushes the rest out of the
# row ("Wohnzimmer Comf..."). The frontend takes the entity's own name from the registry, so it
# stays in the language the integration names it in, and follows a name the owner gives it.
OWN_NAME: dict[str, str] = {"type": "entity"}


def _own_name(entity: str) -> Card:
    return {"entity": entity, "name": dict(OWN_NAME)}


def window_rows(windows: Sequence[str]) -> list[Card]:
    """The rows of a room's window contacts, each named as what it is to the heating.

    Home Assistant names a contact after its device and its device class: "Wohnzimmer Fenster
    Door" for a Zigbee contact on a window. The generator knows a contact only by its entity ID
    in heating.yaml. The frontend could show the device's name alone, but leaves the row empty
    for an entity without a device, such as a group helper or an input_boolean, which
    heating.yaml accepts as a window. So the row says what the file says the entity is: one of
    the room's window contacts, numbered in the order of the file when there are several. A
    contact on a balcony door is a window contact to the heating as well, and is shown as one.
    """
    if len(windows) == 1:
        return [{"entity": windows[0], "name": _t("window_contact")}]
    return [
        {"entity": window, "name": _t("window_contact_number", number=str(number))}
        for number, window in enumerate(windows, start=1)
    ]


def _room_section(room: Room) -> dict[str, Any]:
    """A room's card.

    The window pause (``binary_sensor.cave_<room>_window_open``) exists for every room, but only a
    window contact starts it (concept section 5.3). A room without contacts, such as one with a
    FRITZ! thermostat and nothing else, has a pause that can never change: its row and its badge
    are left out, so that the card shows nothing the room does not have. A FRITZ! thermostat's
    own window detection is not this pause; the thermostat closes its valve by itself.

    A room that takes part in the pre-heat has its line under the reason: where the pre-heat
    stands for it (concept section 5.9, P9).
    """
    prefix = f"cave_{room.id}"
    window_pause = f"binary_sensor.{prefix}_window_open"
    rows: list[Card | str] = [_own_name(f"sensor.{prefix}_reason")]
    if room.takes_part:
        rows.append(_own_name(f"sensor.{prefix}_preheat"))
    if room.windows:
        rows.append(_own_name(window_pause))
    rows += [
        _own_name(f"number.{prefix}_comfort_temperature"),
        _own_name(f"number.{prefix}_eco_temperature"),
        _own_name(f"button.{prefix}_resume_schedule"),
    ]
    # The schedule is the owner's helper, not the room's device, and keeps the owner's name.
    if room.schedule is not None:
        rows.append(room.schedule)
    rows.extend(window_rows(room.windows))
    history = [f"climate.{prefix}"]
    history.extend(
        sensor for sensor in (room.temperature_sensor, room.humidity_sensor) if sensor is not None
    )
    return _section(
        [
            {
                "type": "heading",
                "heading": room.name,
                "icon": "mdi:radiator",
                "badges": [
                    *([_entity_badge(window_pause)] if room.windows else []),
                    _entity_badge(f"binary_sensor.{prefix}_problem"),
                ],
            },
            {
                "type": "thermostat",
                "entity": f"climate.{prefix}",
                "features": [
                    {"type": "climate-hvac-modes", "style": "icons"},
                    {"type": "climate-preset-modes", "style": "dropdown"},
                ],
            },
            {"type": "entities", "show_header_toggle": False, "entities": rows},
            {"type": "history-graph", "hours_to_show": 24, "entities": history},
        ]
    )


# The entities of concept section 5.7: each exists only while its key is in heating.yaml.
OUTDOOR_TEMPERATURE = "sensor.cave_outdoor_temperature"
SEASON = "sensor.cave_season"
# Concept section 5.9: exists only while ``preheat`` is in heating.yaml.
PREHEAT_SWITCH = "switch.cave_preheat"

# Since when the season is what it is, and what the summer mode leaves alone: an off set by hand,
# which it never switches to auto, away, which it never changes, and a hand change that holds
# until the season changes (rules S5 and S6). Rendered in Home Assistant; tests/tools/templates
# renders it against a real one. The tile above it shows the season itself, in the language of
# the integration's translations.
# Each line is a paragraph of its own: the markdown card turns a single line break into <br>
# inside one paragraph, whose text the browser check (tests/e2e/dashboard_browser.py), which
# reads the text of the card's innermost elements, would not see.
SEASON_TEMPLATE = """\
{% set s = 'sensor.cave_season' -%}
{% set season = states.sensor.cave_season.state if states.sensor.cave_season else 'missing' -%}
{% set ns = namespace(lines=[]) -%}
{% if season in ['heating', 'summer', 'unknown'] -%}
{% set since = as_datetime(state_attr(s, 'since'), none) -%}
{% if since -%}
{% set since = since | as_local -%}
{% set ns.lines = ns.lines + [@SINCE@] -%}
{% else -%}
{% set ns.lines = ns.lines + [@=season_not_judged@] -%}
{% endif -%}
{% if season == 'unknown' -%}
{% set ns.lines = ns.lines + [@=season_changes_nothing@] -%}
{% endif -%}
{% set mode = states('select.cave_home_mode') -%}
{% if mode == 'off' and state_attr('select.cave_home_mode', 'set_by') == 'hand' -%}
{% set ns.lines = ns.lines + [@=season_off_by_hand@] -%}
{% elif mode == 'away' -%}
{% set ns.lines = ns.lines + [@=season_away@] -%}
{% elif state_attr(s, 'held') -%}
{% set held = @=season_held@ -%}
{% set ns.lines = ns.lines + [held] -%}
{% else -%}
{% set ns.lines = ns.lines + [@=season_nothing_held@] -%}
{% endif -%}
{% else -%}
{% set ns.lines = [@=season_not_available@] -%}
{% endif -%}
{{ ns.lines | join('\\n\\n') }}
"""


def season_template() -> str:
    """The season's card."""
    return _fill(SEASON_TEMPLATE, SINCE=_expr("season_since", since="cave_date(since, 'long')"))


def _weather_cards(home: Home) -> list[Card]:
    """The outdoor temperature and the season, each only while its key is configured."""
    cards: list[Card] = []
    if home.outdoor_temperature is not None:
        cards.append({"type": "tile", "entity": OUTDOOR_TEMPERATURE, "name": dict(OWN_NAME)})
    if home.summer:
        cards += [
            {"type": "tile", "entity": SEASON, "name": dict(OWN_NAME)},
            {"type": "markdown", "content": season_template(), "entity_id": [SEASON]},
        ]
    return cards


WINDOW_REMINDER = "switch.cave_window_reminder"
AIRING_REMINDER = "switch.cave_airing_reminder"
SUMMER_HINTS = "switch.cave_summer_hints"
DRY_AIR = "switch.cave_dry_air"
LEAVING_NOTE = "switch.cave_leaving_note"


def _reminder_cards(home: Home) -> list[Card]:
    """The reminders' switches, each only while its block is configured: the window-open
    reminder's, the airing reminder's, the summer hints', the "Dry air" hint's and the note at
    leaving's (concept sections 5.10, 5.14, 5.15, 5.17 and 5.18)."""
    cards: list[Card] = []
    if home.window_reminder:
        cards.append({"type": "tile", "entity": WINDOW_REMINDER, "name": dict(OWN_NAME)})
    if home.airing_reminder:
        cards.append({"type": "tile", "entity": AIRING_REMINDER, "name": dict(OWN_NAME)})
    if home.summer_hints:
        cards.append({"type": "tile", "entity": SUMMER_HINTS, "name": dict(OWN_NAME)})
    if home.dry_air:
        cards.append({"type": "tile", "entity": DRY_AIR, "name": dict(OWN_NAME)})
    if home.leaving_note:
        cards.append({"type": "tile", "entity": LEAVING_NOTE, "name": dict(OWN_NAME)})
    return cards


# Concept section 5.11: exist only while ``holiday`` is in heating.yaml.
HOLIDAY_SENSOR = "sensor.cave_holiday"
HOLIDAY_ROWS = (
    "switch.cave_holiday",
    "datetime.cave_holiday_start",
    "datetime.cave_holiday_end",
    "number.cave_holiday_temperature",
    "switch.cave_holiday_warmup",
    "number.cave_holiday_warmup_lead",
    "button.cave_end_holiday",
)
# The holiday in words: in effect or planned, from where, until when, and when the warm-up for
# the return begins, or with ``preheat`` begins at the latest, because rooms that have cooled far
# begin earlier (rules H2 to H6). Rendered in Home Assistant; tests/tools/templates renders it
# against a real one. How a warm-up ends depends on whether the home has presence (H5): when
# someone comes home, which only presence can tell, or at the end plus ``wait_after_end``. Each
# line is a paragraph of its own, as in SEASON_TEMPLATE.
HOLIDAY_TEMPLATE = """\
{% set s = 'sensor.cave_holiday' -%}
{% set phase = states(s) -%}
{% macro at(name) -%}
{% set t = as_datetime(state_attr(s, name), none) -%}
{% if t %}{% set t = t | as_local %}@TIME_ON_DAY@{% else %}@holiday_unknown_time@{% endif -%}
{% endmacro -%}
{% set ns = namespace(lines=[]) -%}
{% if phase == 'off' -%}
{% set ns.lines = [@=holiday_none@] -%}
{% elif phase in ['planned', 'holiday', 'warmup'] -%}
{% if phase == 'planned' -%}
{% set ns.lines = [@PLANNED@] -%}
@WAITS@{% elif phase == 'holiday' -%}
{% set ns.lines = [@ON_HOLIDAY@] -%}
{% else -%}
{% set ns.lines = [@WARMING@] -%}
{% endif -%}
{% if phase != 'warmup' -%}
{% if state_attr(s, 'warmup_from') -%}
{% set ns.lines = ns.lines + [@WARMUP_FROM@] -%}
{% else -%}
{% set ns.lines = ns.lines + [@=holiday_no_warmup@] -%}
{% endif -%}
{% endif -%}
{% if state_attr(s, 'source') == 'calendar' -%}
{% set ns.lines = ns.lines + [@=holiday_from_calendar@] -%}
{% else -%}
{% set ns.lines = ns.lines + [@=holiday_from_dashboard@] -%}
{% endif -%}
{% else -%}
{% set ns.lines = [@=holiday_not_available@] -%}
{% endif -%}
{{ ns.lines | join('\\n\\n') }}
"""


# Guest mode (concept section 5.19, G6): a holiday that has begun and waits says so.
HOLIDAY_WAITS = """\
{% set start = as_datetime(state_attr(s, 'start'), none) -%}
{% if is_state(@GUEST@, 'on') and start and start <= now() -%}
{% set ns.lines = ns.lines + [@=holiday_waits@] -%}
{% endif -%}
"""


def holiday_template(presence: bool, guest: str | None = None, *, preheat: bool = False) -> str:
    """The holiday's card, for a home with or without presence and ``preheat``, and with
    ``guest``'s helper."""
    warming = "holiday_warming_presence" if presence else "holiday_warming"
    waits = "" if guest is None else _fill(HOLIDAY_WAITS, GUEST=json.dumps(guest))
    return _fill(
        HOLIDAY_TEMPLATE,
        WAITS=waits,
        TIME_ON_DAY=_raw(
            "holiday_time_on_day",
            time="{{ cave_date(t, 'clock') }}",
            day="{{ cave_date(t, 'day_month') }}",
        ),
        PLANNED=_expr("holiday_planned", start="at('start')", end="at('end')"),
        ON_HOLIDAY=_expr("holiday_on", end="at('end')"),
        WARMING=_expr(warming, until="at('warmup_until')"),
        WARMUP_FROM=_expr(
            "holiday_warmup_latest" if preheat else "holiday_warmup_from",
            begins="at('warmup_from')",
        ),
    )


def _holiday_cards(home: Home) -> list[Card]:
    """Holiday mode's card (concept section 5.11), only while ``holiday`` is configured: its
    phase, the holiday in words, and the switch, dates, numbers and button that set it."""
    if not home.holiday:
        return []
    return [
        {"type": "heading", "heading": _t("holiday"), "icon": "mdi:bag-suitcase"},
        {"type": "tile", "entity": HOLIDAY_SENSOR, "name": dict(OWN_NAME)},
        {
            "type": "markdown",
            "content": holiday_template(bool(home.presence), home.guest_mode, preheat=home.preheat),
            "entity_id": [HOLIDAY_SENSOR, *([home.guest_mode] if home.guest_mode else [])],
        },
        {
            "type": "entities",
            "show_header_toggle": False,
            "entities": [_own_name(entity) for entity in HOLIDAY_ROWS],
        },
    ]


def _lived_words(evening: lamp_file.Dusk) -> str:
    """When a lamp of the lived-in look goes on and off, in words."""
    count = abs(evening.minutes)
    if count == 0:
        return _t("lived_at_sunset", off_at=evening.off_at)
    side = "after" if evening.minutes > 0 else "before"
    many = "one" if count == 1 else "many"
    return _t(f"lived_{side}_{many}", number=str(count), off_at=evening.off_at)


def _lived_in_cards(lamps: lamp_file.Lamps | None) -> list[Card]:
    """The lamps with a lived-in look during a holiday (concept section 18.3, B17), with the
    holiday's card: a line per lamp, and the pause's tile; nothing without such a lamp."""
    if lamps is None or not lamps.lived_in:
        return []
    rows = []
    for lamp in lamps.lived_in:
        name = json.dumps(markdown_text(lamp.name), ensure_ascii=False)
        when = _as_is(_lived_words(cast(lamp_file.Dusk, lamp.lived_in)))
        rows.append(f"- {{{{ {name} }}}}:\n  {when}")
    content = _raw("lived_title") + "\n\n" + "\n".join(rows) + "\n"
    tile: Card = {
        "type": "tile",
        "entity": lamp_file.LIVED_IN_PAUSE,
        "name": _t("lived_pause"),
        "icon": "mdi:lightbulb-off-outline",
        "tap_action": {"action": "toggle"},
        "icon_tap_action": {"action": "toggle"},
        "hold_action": {"action": "more-info"},
        "double_tap_action": dict(NO_ACTION),
        "grid_options": {"columns": "full"},
    }
    return [{"type": "markdown", "content": content}, tile]


def _home_section(
    home: Home, lamps: lamp_file.Lamps | None = None, tv: tv_file.Tv | None = None
) -> dict[str, Any]:
    """The home's settings on the "More" view: the away temperature, the outdoor temperature and
    the season while configured, the switches of the reminder and the pre-heat, and the holiday's
    card. The home mode, whether the home is occupied and who is home are on the start view."""
    cards: list[Card] = [
        {"type": "heading", "heading": _t("title_home"), "icon": "mdi:home-thermometer"},
        {
            "type": "tile",
            "entity": "number.cave_away_temperature",
            "name": dict(OWN_NAME),
            "features": [{"type": "numeric-input", "style": "buttons"}],
        },
        *_weather_cards(home),
        *_reminder_cards(home),
    ]
    if home.preheat:
        cards.append({"type": "tile", "entity": PREHEAT_SWITCH, "name": dict(OWN_NAME)})
    cards += _holiday_cards(home)
    cards += _cards("lamps", lambda: _lived_in_cards(lamps))
    cards += _cards("tv", lambda: tv_welcome_cards(tv))
    return _section(cards)


# ---------------------------------------------------------------------------------------------
# The rooms view on a phone: what needs attention, the rooms at a glance, quick actions and the
# week plan; each room's full card on a page of its own (a subview)
# ---------------------------------------------------------------------------------------------

# The dashboard's URL, concept section 4.5 (registered in homeassistant/configuration.yaml).
DASHBOARD_URL = "/cave-heating"
# The start view keeps the path of the rooms view it replaced (work package 68), so that the
# notifications' buttons and bookmarks that open /cave-heating/rooms keep their target.
ROOMS_PATH = "rooms"
MORE_PATH = "more"
PLAN_PATH = "plan"
MAINTENANCE_PATH = "maintenance"
INSIGHTS_PATH = "insights"
PARCELS_PATH = "parcels"
SHOPPING_PATH = "shopping"
APPOINTMENTS_PATH = "appointments"
OCCUPIED = "binary_sensor.cave_home_occupied"
HOME_MODE = "select.cave_home_mode"
ON_OUR_WAY = "switch.cave_on_our_way"
# The notification package's judgement of batteries and silent devices, with the thresholds
# the owner sets in its helpers (homeassistant/packages/cave_notifications.yaml): the banner
# shows what was, or is about to be, pushed to the phone, not a threshold of its own.
ATTENTION_BATTERY = "sensor.cave_attention_battery"
ATTENTION_UNAVAILABLE = "sensor.cave_attention_unavailable"
# The two sensors are evaluated only while this automation is on, and keep what they last found
# while it is off; so the banner reads them only while it is on.
ATTENTION_AUTOMATION = "automation.cave_notify_about_what_needs_attention"

# The warm-up buttons: a boost of the room for this long (cave_heating.boost). Without a
# temperature the boost heats to the room's boost_temperature (25 °C unless heating.yaml sets
# another), as the preset "Boost" does: the dashboard cannot put the room's comfort temperature,
# which is set in the UI, into an action, and a fixed number would ignore the owner's setting.
WARM_UP: tuple[tuple[str, str], ...] = (
    ("warm_up_30_min", "00:30:00"),
    ("warm_up_1_h", "01:00:00"),
    ("warm_up_2_h", "02:00:00"),
)
NO_ACTION: Card = {"action": "none"}


def room_climate(room: Room) -> str:
    """``climate.cave_<room>``, concept section 5.2."""
    return f"climate.cave_{room.id}"


def room_path(room: Room) -> str:
    """The path of the room's own page, a subview of the dashboard."""
    return f"room-{room.id}"


def has_week(room: Room) -> bool:
    """Whether the room's reason sensor shows a week: its schedule is a schedule helper."""
    return (room.schedule or "").startswith("schedule.")


def _perform(action: str, entity: str, data: Mapping[str, Any], confirmation: str = "") -> Card:
    card: Card = {
        "action": "perform-action",
        "perform_action": action,
        "target": {"entity_id": entity},
        "data": dict(data),
    }
    if confirmation:
        card["confirmation"] = {"text": confirmation}
    return card


def banner_template(rooms: Sequence[Room]) -> str:
    """What needs attention, in a warning box, or nothing at all (so the card is hidden).

    The rooms' problem sensors as the maintenance view judges them (anything but ``off``, with
    the sensor's messages), and the low batteries and silent devices as the notifications judge
    them (the entries of the notification package's attention sensors, only while their
    automation is on, since they keep stale entries while it is off). An entity ID in a room's
    message is shown by its friendly name.
    """
    lines = ["{% set rooms = ["]
    for room in rooms:
        entity = json.dumps(f"binary_sensor.cave_{room.id}_problem")
        name = json.dumps(room.name, ensure_ascii=False)
        lines.append(f"  [{entity}, {name}],")
    attention = json.dumps([ATTENTION_BATTERY, ATTENTION_UNAVAILABLE])
    lines += [
        "] -%}",
        "{% set ns = namespace(lines=[]) -%}",
        "{% for entity, name in rooms -%}",
        "{% set s = states(entity) -%}",
        "{% if s == 'on' -%}",
        "{% set said = namespace(texts=[]) -%}",
        "{% for message in state_attr(entity, 'messages') or [] -%}",
        "{% set m = namespace(text=message | string) -%}",
        # Longer IDs first (a reverse sort puts climate.a_2 before climate.a).
        "{% for id in m.text | regex_findall('[a-z_]+\\\\.[a-z0-9_]+') | unique"
        " | sort(reverse=true) -%}",
        "{% set m.text = m.text | replace(id, state_attr(id, 'friendly_name') or id) -%}",
        "{% endfor -%}",
        "{% set said.texts = said.texts + [cave_stranger(m.text)] -%}",
        "{% endfor -%}",
        "{% set ns.lines = ns.lines + [\n   "
        + _expr(
            "room_line",
            room="cave_name(name)",
            what="(said.texts | join('; ')\n   if said.texts else "
            + _expr("needs_attention")
            + ")",
        )
        + "] -%}",
        "{% elif s != 'off' -%}",
        "{% set ns.lines = ns.lines + ["
        + _expr("room_line", room="cave_name(name)", what=f"cave_word(s, {_words(_NO_VALUE)})")
        + "] -%}",
        "{% endif -%}",
        "{% endfor -%}",
        f"{{% if is_state({json.dumps(ATTENTION_AUTOMATION)}, 'on') -%}}",
        f"{{% for sensor in {attention} -%}}",
        "{% set entries = state_attr(sensor, 'entries') -%}",
        "{% if entries is mapping -%}",
        "{% for entry in entries.values() | map('string') | sort -%}",
        "{% set ns.lines = ns.lines + [cave_stranger(entry)] -%}",
        "{% endfor -%}",
        "{% endif -%}",
        "{% endfor -%}",
        "{% endif -%}",
        "{% if ns.lines -%}",
        '<ha-alert alert-type="warning" title="'
        + _as_is(html.escape(_t("needs_attention_title")))
        + '">',
        "",
        "{% for line in ns.lines -%}",
        "- {{ line }}",
        "{% endfor %}",
        _raw("banner_tap"),
        "",
        "</ha-alert>",
        "{%- endif %}",
    ]
    return _with_helpers("\n".join(lines) + "\n")


def _banner(rooms: Sequence[Room]) -> Card:
    """Shown only while something needs attention; a tap opens the maintenance view."""
    problems = [f"binary_sensor.cave_{room.id}_problem" for room in rooms]
    conditions: list[Card] = [
        {"condition": "state", "entity": entity, "state_not": "off"} for entity in problems
    ]
    conditions += [
        {"condition": "numeric_state", "entity": entity, "above": 0}
        for entity in (ATTENTION_BATTERY, ATTENTION_UNAVAILABLE)
    ]
    return {
        "type": "markdown",
        "content": banner_template(rooms),
        "entity_id": [*problems, ATTENTION_BATTERY, ATTENTION_UNAVAILABLE, ATTENTION_AUTOMATION],
        "show_empty": False,
        "tap_action": {
            "action": "navigate",
            "navigation_path": f"{DASHBOARD_URL}/{MAINTENANCE_PATH}",
        },
        "visibility": [{"condition": "or", "conditions": conditions}],
    }


def _room_tile(room: Room) -> Card:
    """One line per room: its temperature, why it is at its target, and the target. A tap opens
    the room's page; a tap on the icon the thermostat's dialog."""
    return {
        "type": "tile",
        "entity": room_climate(room),
        "name": room.name,
        "state_content": ["current_temperature", "reason", "temperature"],
        "tap_action": {
            "action": "navigate",
            "navigation_path": f"{DASHBOARD_URL}/{room_path(room)}",
        },
        "icon_tap_action": {"action": "more-info"},
        "hold_action": {"action": "more-info"},
        # The whole width of the section: at half of a phone's width the target is cut off.
        "grid_options": {"columns": "full"},
    }


def room_temperature(room: Room) -> str:
    """``sensor.cave_<room>_temperature``, concept section 5.2: the number the room's thermostat
    shows as its current temperature, as a state."""
    return f"sensor.cave_{room.id}_temperature"


def temperature_graph(home: Home) -> list[Card]:
    """Every room's temperature and the outdoor temperature over the last 24 hours, on the "More"
    view (the owner's decision on work package 68: the graph stays, there only).

    A room's temperature is its sensor ``sensor.cave_<room>_temperature`` (concept section 5.2):
    the number its thermostat shows as its current temperature, the number its line on the start
    view shows. One line per room and one for outdoor on one temperature axis, and nothing else.
    A room without a thermostat (``watched_rooms``, work package 51) comes after the heated rooms,
    with its own ``temperature_sensor``. The outdoor temperature only while it is configured
    (concept section 5.7). A home without rooms and without watched rooms has no graph.
    """
    history = [room_temperature(room) for room in home.rooms]
    history += [room.temperature_sensor for room in home.watched_rooms]
    if not history:
        return []
    if home.outdoor_temperature is not None:
        history.append(OUTDOOR_TEMPERATURE)
    return [
        {
            "type": "history-graph",
            "title": _t("graph_title"),
            "hours_to_show": 24,
            "entities": history,
        }
    ]


def damp_line(room: Room | WatchedRoom) -> Card:
    """A marked room's sentence about airing (concept section 5.15); "not known" while a reading
    is missing."""
    entity = f"binary_sensor.cave_{room.id}_airing_damp"
    content = _slots(
        "{%- set s = states('@ENTITY@') -%}\n"
        "{% if s == 'on' %}@airing_damp_on@\n"
        "{%- elif s == 'off' %}@airing_damp_off@\n"
        "{%- else %}@airing_damp_unknown@{% endif %}\n",
        ENTITY=entity,
    )
    return {"type": "markdown", "content": content, "entity_id": [entity]}


def watched_tiles(room: WatchedRoom) -> list[Card]:
    """A room without a thermostat, read-only: its temperature sensor named by the room, and its
    humidity sensor beside it, each half the width of the section, so that both fit on one line;
    a tap opens the sensor's dialog. Without a humidity sensor the temperature takes the line."""
    temperature: Card = {"type": "tile", "entity": room.temperature_sensor, "name": room.name}
    if room.humidity_sensor is None:
        return [temperature | {"grid_options": {"columns": "full"}}]
    cards = [temperature, {"type": "tile", "entity": room.humidity_sensor, "name": _t("humidity")}]
    return [*cards, damp_line(room)] if room.damp_in_summer else cards


def lamp_tile(lamp: lamp_file.Lamp) -> Card:
    """A lamp's tile (concept section 18.4): its plug's switch, or light, named as the file names
    the lamp. A tap, on the tile or its icon, switches it; holding it opens its dialog, with the
    plug's power. Half the width of a section, so that two lamps share a line."""
    return {
        "type": "tile",
        "entity": lamp.entity,
        "name": lamp.name,
        "icon": "mdi:lamp",
        "tap_action": {"action": "toggle"},
        "icon_tap_action": {"action": "toggle"},
        "hold_action": {"action": "more-info"},
        "double_tap_action": dict(NO_ACTION),
    }


def lamp_cards(lamps: Sequence[lamp_file.Lamp]) -> list[Card]:
    """A heading and a tile per lamp; nothing for no lamp."""
    if not lamps:
        return []
    return [
        {"type": "heading", "heading": _t("lamps"), "icon": "mdi:lamp"},
        *(lamp_tile(lamp) for lamp in lamps),
    ]


def _remote_words(mapping: lamp_file.ButtonMapping) -> str:
    """A mapping in words (rule B7): "Button 1: Living room lamp" for a press, "Button 2, long
    press: Winter garden lamp" for another kind. A renamed button is called by its entity ID."""
    number = lamp_file.button_number(mapping.event)
    button = mapping.event if number is None else _t("remote_button", number=str(number))
    if mapping.press == "press":
        return _t("remote_line", button=button, lamp=mapping.lamp.name)
    press = _t(f"press_{mapping.press}")
    return _t("remote_line_press", button=button, press=press, lamp=mapping.lamp.name)


def remote_template(mappings: Sequence[lamp_file.ButtonMapping]) -> str:
    """What the remote's buttons do, one line each (concept section 18.3, B7). A markdown card
    renders its content as a template, so each line is a Jinja string literal of the text escaped
    for Markdown, as the problem list does with room names, and nothing a lamp's name holds is
    read as a template."""
    lines = [
        "- {{ " + json.dumps(markdown_text(_remote_words(mapping)), ensure_ascii=False) + " }}"
        for mapping in mappings
    ]
    return _raw("remote") + "\n\n" + "\n".join(lines) + "\n"


def remote_cards(lamps: lamp_file.Lamps | None) -> list[Card]:
    """The remote's mapping in words under the lamps' tiles, only while ``remote`` maps a
    button."""
    if lamps is None or not lamps.remote:
        return []
    return [{"type": "markdown", "content": remote_template(lamps.remote)}]


# The indoor camera (work package 74, concept section 20). A tile cannot say "watching", so each
# camera is a markdown card that does; a tap opens Home Assistant's own live view. Nothing here
# names a picture: no card asks for one before the tap.
CameraState = tuple[str, tuple[tuple[str, str], ...]]
CAMERA_STATES: tuple[CameraState, ...] = (
    # A camera off the network is not reachable whatever its switch still says.
    ("not_reachable", (("network", "not_home"),)),
    # Set to watch, but its movements cannot arrive (rule C11): at once, without the 15 minutes.
    ("reports_nothing", (("detection", "on"), ("motion", "unavailable"))),
    ("watching", (("detection", "on"),)),
    ("paused", (("detection", "off"), ("pause", "on"))),
    ("not_watching", (("detection", "off"),)),
    ("not_reachable", ()),
)
"""What a camera is and when: the first of these whose every condition holds, each a part of the
camera and its state. The camera's card and its button on the floor plan are both made from this
table; the wall card has the rule in its own code, and a test compares the two."""
CAMERA_WORDS = {
    "not_reachable": "camera_not_reachable",
    "reports_nothing": "camera_reports_nothing",
    "watching": "camera_watching",
    "paused": "camera_paused_state",
    "not_watching": "camera_not_watching",
}
"""The text of each."""


def camera_states(camera: camera_file.Camera) -> list[CameraState]:
    """``CAMERA_STATES`` with this camera's entities, without what it has no entity for."""
    entities = {
        "network": camera.network,
        "detection": camera.detection,
        "motion": camera.motion,
        "pause": camera_file.PAUSE,
    }
    return [
        (kind, tuple((str(entities[part]), state) for part, state in when))
        for kind, when in CAMERA_STATES
        if all(entities[part] is not None for part, _ in when)
    ]


def _camera_words(camera: camera_file.Camera) -> str:
    """The template that says what the camera is."""

    def holds(entity: str, state: str) -> str:
        name = f"'{entity}'" if entity == camera_file.PAUSE else json.dumps(entity)
        return f"is_state({name}, '{state}')"

    words = ""
    for kind, when in camera_states(camera):
        test = " and\n".join(holds(*one) for one in when)  # a line each, or too long a line
        opening = ("{%- elif " if words else "{% if ") + test if when else "{%- else"
        words += f"{opening} -%}}\n@{CAMERA_WORDS[kind]}@\n"
    return words + "{%- endif %}\n"


def _away_or_watching(camera: camera_file.Camera) -> tuple[tuple[str, str], ...]:
    """When the start view shows a camera: while one of these holds. Nobody is home, or its
    detection is on although somebody is, so that a camera that could not be switched off is not
    hidden (rules C3 and C8)."""
    return ((OCCUPIED, "off"), (camera.detection, "on"))


def camera_card(camera: camera_file.Camera) -> Card:
    """One camera: its name, whether its detection is watching, and, with ``live``, a tap to Home
    Assistant's own view of the live picture."""
    content = _fill(
        "**{{ @NAME@ }}**: " + _camera_words(camera),
        NAME=json.dumps(markdown_text(camera.name), ensure_ascii=False),
    )
    card: Card = {"type": "markdown", "content": content}
    if camera.live is None:
        return card
    card["content"] = content + "\n" + _raw("camera_tap_line") + "\n"
    card["tap_action"] = {"action": "more-info", "entity": camera.live}
    return card


def pause_tile() -> Card:
    """The helper "Camera paused": a tap switches it."""
    return {
        "type": "tile",
        "entity": camera_file.PAUSE,
        "name": _t("camera_paused"),
        "icon": "mdi:cctv-off",
        "tap_action": {"action": "toggle"},
        "icon_tap_action": {"action": "toggle"},
        "hold_action": {"action": "more-info"},
        "double_tap_action": dict(NO_ACTION),
        "grid_options": {"columns": "full"},
    }


def camera_cards(cameras: Sequence[camera_file.Camera]) -> list[Card]:
    """The heading, a card per camera, the pause and what the camera is not; nothing for none."""
    if not cameras:
        return []
    return [
        {"type": "heading", "heading": _t("cameras"), "icon": "mdi:cctv"},
        *(camera_card(camera) for camera in cameras),
        pause_tile(),
        {"type": "markdown", "content": _raw("cameras_note", wrap=True), "text_only": True},
    ]


def away_camera_cards(cameras: Sequence[camera_file.Camera]) -> list[Card]:
    """The cameras on the start view, each only while ``_away_or_watching``."""
    return [
        camera_card(camera)
        | {
            "visibility": [
                {
                    "condition": "or",
                    "conditions": [
                        {"condition": "state", "entity": entity, "state": state}
                        for entity, state in _away_or_watching(camera)
                    ],
                }
            ]
        }
        for camera in cameras
    ]


# "Everything off" and "Good night" (work package 76, concept section 18.3, B10 to B16).
OPEN_WINDOWS = "sensor.cave_open_windows"
BUTTONS: tuple[tuple[str, str, str], ...] = (
    (lamp_file.EVERYTHING_OFF_BUTTON, "everything_off", "mdi:lightbulb-group-off"),
    (lamp_file.GOOD_NIGHT_BUTTON, "good_night", "mdi:weather-night"),
)

LAMPS_LINE = """\
{% set ns = namespace(on=[], lost=[]) -%}
{%- for entity, name, stays in @LAMPS@ -%}
{%- if is_state(entity, 'on') -%}
{%- set ns.on = ns.on + [@STAYS@ if stays else cave_name(name)] -%}
{%- elif not is_state(entity, 'off') -%}
{%- set ns.lost = ns.lost + [cave_name(name)] -%}
{%- endif -%}
{%- endfor -%}
{%- if ns.on %}@ON@
{%- elif ns.lost -%}
@lamps_none_reachable@
{%- else %}@lamps_none@{% endif -%}
{%- if ns.lost %} @LOST@{% endif %}
"""

WINDOWS_LINE = """\
{% set names = @NAMES@ -%}
{%- set ns = namespace(open=[], maybe=[]) -%}
{%- for room in state_attr('sensor.cave_open_windows', 'rooms') or [] -%}
{%- set name = names.get(room.id, room.id | replace('_', ' ')) -%}
{%- if room.source == 'contact' %}{% set ns.open = ns.open + [cave_name(name)] -%}
{%- else %}{% set ns.maybe = ns.maybe + [cave_name(name)] %}{% endif -%}
{%- endfor -%}
{%- set watched = (state_attr('sensor.cave_open_windows', 'watched') or []) | count -%}
{%- if ns.open %}@OPEN@ {% endif -%}
{%- if ns.maybe %}@MAYBE@ {% endif -%}
{%- if not ns.open and not ns.maybe -%}
@windows_none@ {% endif -%}
{%- if watched < @ROOMS@ -%}
@WATCHED@
{%- endif %}
"""


def _press_tile(button: str, name: str, icon: str, *, full: bool) -> Card:
    """One of the two buttons: a press at once, without a question (B12)."""
    press = _perform("input_button.press", button, {})
    card: Card = {
        "type": "tile",
        "entity": button,
        "name": name,
        "icon": icon,
        "hide_state": True,
        "tap_action": press,
        "icon_tap_action": dict(press),
        "hold_action": dict(NO_ACTION),
    }
    if full:
        card["grid_options"] = {"columns": "full"}
    return card


def lamps_line_template(lamps: lamp_file.Lamps) -> str:
    """The lamps that are on, those of ``stays_on`` marked, and those that cannot be reached
    (B13). Each name is a Jinja string literal, escaped where it is printed."""
    stays = lamps.stays_on or frozenset()
    rows = ",\n  ".join(
        "["
        + ", ".join(
            (
                json.dumps(lamp.entity),
                json.dumps(lamp.name, ensure_ascii=False),
                "true" if lamp.id in stays else "false",
            )
        )
        + "]"
        for lamp in lamps.lamps
    )
    return _slots(
        LAMPS_LINE,
        LAMPS=f"[{rows}]",
        STAYS=_expr("lamp_stays_on", name="cave_name(name)"),
        ON=_raw("lamps_on", names="{{ ns.on | join(', ') }}"),
        LOST=_raw("lamps_lost", names="{{\n  ns.lost | join(', ') }}"),
    )


def windows_line_template(home: Home) -> str:
    """The open windows as known (B14): by contact "open", else "maybe open", and how many of the
    home's rooms are watched when not every one is. It never says that all are closed. The names
    are the file's, not the sensor's."""
    names = home.room_names
    rows = ",\n  ".join(
        f"{json.dumps(room_id)}: {json.dumps(name, ensure_ascii=False)}"
        for room_id, name in names.items()
    )
    return _slots(
        WINDOWS_LINE,
        NAMES=f"{{{rows}}}",
        ROOMS=str(len(names)),
        OPEN=_raw("windows_open_line", names="{{\n  ns.open | join(', ') }}"),
        MAYBE=_raw("windows_maybe", names="{{\n  ns.maybe | join(', ') }}"),
        WATCHED=_raw(
            "windows_watched", watched="{{ cave_number(watched) }}", rooms=str(len(names))
        ),
    )


def good_night_cards(lamps: lamp_file.Lamps | None, windows: str) -> list[Card]:
    """ "Everything off", "Good night" (with ``good_night``) and the lines under them; nothing
    for a home without a lamp."""
    if lamps is None or not lamps.lamps:
        return []
    night = lamps.stays_on is not None
    cards = [
        _press_tile(button, _t(name), icon, full=not night)
        for button, name, icon in BUTTONS[: 2 if night else 1]
    ]
    text = lamps_line_template(lamps)
    if night:
        text += "\n" + windows  # a paragraph of its own
    # One set of helpers in front of both lines: a macro's `{%-` would eat the paragraph break.
    return [*cards, {"type": "markdown", "content": _with_helpers(text), "text_only": True}]


def _home_mode_action(name: str, icon: str, shown_in: str, option: str, text: str) -> Card:
    """A home-wide action behind a confirmation, shown only in the home mode it leaves."""
    action = _perform("select.select_option", HOME_MODE, {"option": option}, text)
    return {
        "type": "tile",
        "entity": HOME_MODE,
        "name": name,
        "icon": icon,
        "hide_state": True,
        "tap_action": action,
        "icon_tap_action": dict(action),
        "hold_action": dict(NO_ACTION),
        "visibility": [{"condition": "state", "entity": HOME_MODE, "state": shown_in}],
        "grid_options": {"columns": "full"},
    }


def _warm_up_row(room: Room) -> Card:
    """The room's warm-up buttons: a boost for each duration, at once, without a question."""
    climate = room_climate(room)
    return {
        "type": "buttons",
        "entities": [
            {
                "entity": climate,
                "name": _t(name),
                "icon": "mdi:fire",
                "show_name": True,
                "show_icon": True,
                "tap_action": _perform("cave_heating.boost", climate, {"duration": duration}),
                "hold_action": dict(NO_ACTION),
                "double_tap_action": dict(NO_ACTION),
            }
            for name, duration in WARM_UP
        ],
    }


def _names(names: Sequence[str]) -> str:
    """``A``, ``A and B``, ``A, B and C``."""
    if len(names) == 1:
        return names[0]
    return _t("list_and", items=", ".join(names[:-1]), last=names[-1])


def leaving_confirmation(rooms: Sequence[Room]) -> str:
    """What Leaving now asks: a room with ``follows_away: false`` keeps its schedule while the
    home is away (concept section 5.3, row 5), and the question names it."""
    kept = [room.name for room in rooms if not room.follows_away]
    if not kept:
        return _t("leaving_confirmation")
    who = "all" if len(kept) == len(rooms) else "some"
    how_many = "one" if len(kept) == 1 else "many"
    return _t(f"leaving_{who}_keep_{how_many}", names=_names(kept))


# The week of each room with a schedule helper, from its reason sensor's attribute `week`
# (concept section 5.2), consecutive days with the same times on one line. Rendered in Home
# Assistant; tests/tools/templates renders it against a real one.
WEEK_TEMPLATE = """\
{% set names = @DAY_NAMES@ -%}
{% set days = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'] -%}
{% set rooms = @ROOMS@ -%}
{% for entity, name in rooms -%}
**{{ cave_name(name) }}**
{% set week = state_attr(entity, 'week') -%}
{% if week is mapping -%}
{% set ns = namespace(groups=[]) -%}
{% for key in days -%}
{% set periods = week.get(key) or [] -%}
{% set text = periods | map('replace', '-', '\u2013') | join(', ') if periods else '' -%}
{% if ns.groups and ns.groups[-1][2] == text -%}
{% set ns.groups = ns.groups[:-1] + [[ns.groups[-1][0], key, text]] -%}
{% else -%}
{% set ns.groups = ns.groups + [[key, key, text]] -%}
{% endif -%}
{% endfor -%}
{% for first, last, text in ns.groups -%}
- {{ cave_word(first, names) if first == last
  else cave_word(first, names) ~ '\u2013' ~ cave_word(last, names) }}: {#
#}{{ cave_date(text) if text else @=week_eco_all_day@ }}
{% endfor %}
{% else -%}
@week_not_known@

{% endif -%}
{% endfor -%}
"""

_DAY_WORDS = {
    day: f"day_{day}"
    for day in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
}


def week_template(rooms: Sequence[Room]) -> str:
    """The week plan of ``rooms``, each with its schedule helper."""
    pairs = [(f"sensor.cave_{room.id}_reason", room.name) for room in rooms]
    return _fill(WEEK_TEMPLATE, DAY_NAMES=_words(_DAY_WORDS), ROOMS=_jinja_rows(pairs))


# Concept section 5.20: exist only while ``days_off`` is in heating.yaml. Above the week: whether
# the rooms follow their Sunday today or tomorrow, and why; nothing on an ordinary day.
DAYS_OFF = ("switch.cave_day_off_today", "switch.cave_day_off_tomorrow")
DAY_OFF_TEMPLATE = """\
{% if state_attr('switch.cave_day_off_today', 'follows_sunday') -%}
{% if state_attr('switch.cave_day_off_today', 'public_holiday') -%}
@day_off_today_public@
{% else -%}
@day_off_today_chosen@
{% endif %}
{% endif -%}
{% if state_attr('switch.cave_day_off_tomorrow', 'follows_sunday') -%}
{% if state_attr('switch.cave_day_off_tomorrow', 'public_holiday') -%}
@day_off_tomorrow_public@
{% else -%}
@day_off_tomorrow_chosen@
{% endif %}
{% endif -%}
"""


def _week_cards(
    rooms: Sequence[Room], preheat: bool, *, days_off: bool = False, switches: bool = False
) -> list[Card]:
    """The week plan's heading and card, or nothing when no room has a schedule helper. With
    ``days_off`` the card says above the week which day follows the Sunday, and with ``switches``
    the two switches of a day off stand before it."""
    shown = [room for room in rooms if has_week(room)]
    if not shown:
        return []
    # Paragraphs of the note, each short enough for a line of the generated file (the markdown
    # card breaks a paragraph where its text has a line break).
    note = _raw("week_text")
    if preheat:
        note += "\n\n" + _raw("week_preheat_text")
    chosen = DAYS_OFF if days_off else ()
    told = _fill(DAY_OFF_TEMPLATE) if days_off else ""
    return [
        {"type": "heading", "heading": _t("week_plan"), "icon": "mdi:calendar-clock"},
        *(
            {"type": "tile", "entity": entity, "name": dict(OWN_NAME)}
            for entity in (chosen if switches else ())
        ),
        {
            "type": "markdown",
            "content": told + week_template(shown) + "\n" + note + "\n",
            "entity_id": [*(f"sensor.cave_{room.id}_reason" for room in shown), *chosen],
        },
    ]


# Concept section 5.12: the mould guard's entities, each only while ``mould`` is in heating.yaml.
MOULD_PROTECTION = "switch.cave_mould_protection"
MOULD_PROTECTION_TEMPERATURE = "number.cave_mould_protection_temperature"


def mould_risk(room: Room | WatchedRoom) -> str:
    """``sensor.cave_<room>_mould_risk``, concept section 5.12."""
    return f"sensor.cave_{room.id}_mould_risk"


def _mould_sections(home: Home) -> list[dict[str, Any]]:
    """The rooms view's section of the mould guard, only while ``mould`` is configured: each
    guarded room's risk, named by the room (the rooms without a thermostat after the heated
    ones), the protection's switch and its temperature."""
    if not home.mould:
        return []
    guarded: list[Room | WatchedRoom] = [room for room in home.rooms if room.mould_guarded]
    guarded += [room for room in home.watched_rooms if room.mould_guarded]
    cards: list[Card] = [
        {"type": "heading", "heading": _t("mould_risk"), "icon": "mdi:water-percent"},
        *({"type": "tile", "entity": mould_risk(room), "name": room.name} for room in guarded),
        {"type": "tile", "entity": MOULD_PROTECTION, "name": dict(OWN_NAME)},
        {
            "type": "tile",
            "entity": MOULD_PROTECTION_TEMPERATURE,
            "name": dict(OWN_NAME),
            "features": [{"type": "numeric-input", "style": "buttons"}],
        },
    ]
    return [_section(cards)]


def _mould_room_sections(room: Room) -> list[dict[str, Any]]:
    """On a guarded room's page: its risk, the humidity at the coldest wall and the dew point."""
    if not room.mould_guarded:
        return []
    risk = mould_risk(room)
    rows: list[Card] = [
        _own_name(risk),
        {
            "type": "attribute",
            "entity": risk,
            "attribute": "surface_humidity",
            "name": _t("mould_wall_humidity"),
            "suffix": " %",
        },
        {
            "type": "attribute",
            "entity": risk,
            "attribute": "dew_point",
            "name": _t("mould_dew_point"),
            "suffix": " °C",
        },
    ]
    return [
        _section(
            [
                {"type": "heading", "heading": _t("mould_risk"), "icon": "mdi:water-percent"},
                {"type": "entities", "show_header_toggle": False, "entities": rows},
            ]
        )
    ]


def radiator_sensor(room: Room) -> str:
    """``sensor.cave_<room>_radiator``, concept section 5.16."""
    return f"sensor.cave_{room.id}_radiator"


def _radiator_rooms(home: Home) -> list[Room]:
    """The rooms with the radiator check's entities: those the pre-heat records."""
    return [room for room in home.rooms if room.takes_part] if home.radiator_check else []


def _radiator_cards(room: Room) -> list[Card]:
    """On the room's page, only while it is ``slow``: its radiator and the button."""
    sensor = radiator_sensor(room)
    button = f"button.cave_{room.id}_radiator_reset"
    visibility = [{"condition": "state", "entity": sensor, "state": "slow"}]
    press = _confirmed("button.press", button, _t("radiator_confirmation"))
    return [
        {"type": "tile", "entity": sensor, "name": dict(OWN_NAME), "visibility": visibility},
        {
            "type": "tile",
            "entity": button,
            "name": dict(OWN_NAME),
            "hide_state": True,
            "tap_action": press,
            "icon_tap_action": dict(press),
            "hold_action": dict(NO_ACTION),
            "visibility": visibility,
        },
    ]


def _radiators_section(rooms: Sequence[Room]) -> dict[str, Any]:
    """The maintenance view's line per room."""
    return _section(
        [
            {"type": "heading", "heading": _t("radiators"), "icon": "mdi:radiator"},
            {
                "type": "entities",
                "entities": [
                    {"entity": radiator_sensor(room), "name": room.name} for room in rooms
                ],
            },
        ]
    )


def _room_view(
    room: Room,
    preheat: bool,
    lamps: Sequence[lamp_file.Lamp] = (),
    cameras: Sequence[camera_file.Camera] = (),
    radiator: bool = False,
    tv: tv_file.Tv | None = None,
    days_off: bool = False,
) -> dict[str, Any]:
    """The room's own page: its full card, its warm-up buttons and its week, and the tiles of the
    lamps that name the room."""
    more: list[Card] = [
        {"type": "heading", "heading": _t("warm_up_now"), "icon": "mdi:fire"},
        {"type": "entities", "show_header_toggle": False, "entities": [_warm_up_row(room)]},
        *_week_cards([room], preheat, days_off=days_off),
        *(_radiator_cards(room) if radiator else []),
    ]
    lit = _sections("lamps", lambda: [_section(lamp_cards(lamps))]) if lamps else []
    if tv is not None and tv.room == room.id:
        lit += _sections("tv", lambda: [_section(tv_room_cards(tv))])
    if cameras:
        lit += _sections("cameras", lambda: [_section(camera_cards(cameras))])
    return {
        "title": room.name,
        "path": room_path(room),
        "subview": True,
        "back_path": f"{DASHBOARD_URL}/{ROOMS_PATH}",
        "type": "sections",
        "sections": [
            _room_section(room),
            *([_section([damp_line(room)])] if room.damp_in_summer else []),
            *lit,
            _section(more),
            *_mould_room_sections(room),
        ],
    }


# The two templates below run in Home Assistant, not here, so the generator needs no device
# names: they ask Home Assistant which sensors exist. tests/tools/templates renders both against
# a real Home Assistant.

BATTERY_TEMPLATE = """\
{% set ns = namespace(rows=[]) %}
{% for s in states.sensor
   | selectattr('attributes.device_class', 'defined')
   | selectattr('attributes.device_class', 'eq', 'battery') %}
{% if is_number(s.state) %}
{% set unit = s.attributes.unit_of_measurement | default('%', true) %}
{% set ns.rows = ns.rows + [[s.state | float(0), s.name, s.state, unit]] %}
{% else %}
{% set ns.rows = ns.rows + [[101, s.name, s.state, '']] %}
{% endif %}
{% endfor %}
{% for s in states.binary_sensor
   | selectattr('attributes.device_class', 'defined')
   | selectattr('attributes.device_class', 'eq', 'battery') %}
{% set ns.rows = ns.rows + [[0 if s.state == 'on' else 102, s.name, s.state, none]] %}
{% endfor %}
{% if ns.rows %}
{% for row in ns.rows | sort(attribute='0') -%}
- {{ cave_stranger(row[1]) }}: **{% if row[3] is none %}{{ cave_word(row[2], @BINARY@) }}{#
#}{% elif row[3] %}{{ cave_number(row[2]) }} {{ cave_stranger(row[3]) }}{#
#}{% else %}{{ cave_stranger(cave_word(row[2], @STATES@)) }}{% endif %}**
{% endfor %}
{% else %}
@no_battery_sensors@
{% endif %}
"""

UNAVAILABLE_TEMPLATE = """\
{% set ns = namespace(names=[]) %}
{% for s in states | selectattr('state', 'eq', 'unavailable') %}
{% set d = device_id(s.entity_id) %}
{% if d %}
{% set own = expand(device_entities(d)) %}
{% set name = device_attr(d, 'name_by_user') or device_attr(d, 'name') %}
{% if name and name not in ns.names and own | rejectattr('state', 'eq', 'unavailable')
   | list | count == 0 %}
{% set ns.names = ns.names + [name] %}
{% endif %}
{% endif %}
{% endfor %}
{% if ns.names %}
{% for name in ns.names | sort -%}
- {{ cave_stranger(name) }}
{% endfor %}
{% else %}
@all_devices_available@
{% endif %}
"""


def battery_template() -> str:
    """Every battery sensor, the lowest first."""
    binary = {"on": "battery_low", "off": "battery_ok", **_NO_VALUE}
    return _fill(BATTERY_TEMPLATE, BINARY=_words(binary), STATES=_words(_NO_VALUE))


BATTERIES = "sensor.cave_batteries"
# The version of batteries.yaml this generator reads; the cards show nothing of the file.
BATTERIES_VERSION = 1

_OUTLOOK_TEMPLATE = """\
{% set b = state_attr('@ENTITY@', 'batteries') %}
{% set buy = state_attr('@ENTITY@', 'to_buy') or [] %}
{% set bare = state_attr('@ENTITY@', 'without_type') or [] %}
{% if buy %}
**@battery_to_buy@** {% for p in buy %}@battery_piece_to_buy@{#
#}{% if not loop.last %}, {% endif %}{% endfor %}

{% endif %}
{% if bare %}
@battery_without_type@ {% for n in bare %}{{ cave_stranger(n) }}{#
#}{% if not loop.last %}, {% endif %}{% endfor %}

{% endif %}
{% if b is none %}
@battery_not_known@
{% else %}
{% for i in b -%}
- {{ cave_stranger(i.name) }}: **{% if i.outlook == 'weeks' and i.weeks == 1 %}@battery_in_week@{#
#}{% elif i.outlook == 'weeks' %}@battery_in_weeks@{#
#}{% else %}{{ cave_word(i.outlook, @OUTLOOKS@) }}{% endif %}**{#
#}{% if i.type %} (@battery_piece_of_one@){% endif %}

{% else %}
@no_battery_sensors@
{% endfor %}
{% endif %}
"""


def _battery_piece(item: str) -> str:
    """The cells of one of the card's loop variables: how many of which type."""
    return _raw(
        "battery_piece",
        count=f"{{{{ cave_number({item}.count) }}}}",
        type=f"{{{{ cave_name({item}.type) }}}}",
    )


def battery_outlook_template() -> str:
    """What to buy, and how long each battery still lasts."""
    words = {
        "low": "battery_low",
        "months": "battery_months",
        "unknown": "battery_not_known",
        "flag": "battery_flag_only",
    }
    return _fill(
        _OUTLOOK_TEMPLATE,
        ENTITY=BATTERIES,
        OUTLOOKS=_words(words),
        battery_in_weeks=_raw("battery_in_weeks", weeks="{{ cave_number(i.weeks) }}"),
        battery_piece_to_buy=_battery_piece("p"),
        battery_piece_of_one=_battery_piece("i"),
    )


def load_batteries(path: Path) -> bool:
    """Read a ``batteries.yaml``: a home with the battery forecast."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise DashboardError(f"{path}: no such file") from None
    except (OSError, UnicodeDecodeError) as err:
        raise DashboardError(f"{path}: cannot be read: {type(err).__name__}") from None
    except yaml.YAMLError:
        raise DashboardError(f"{path}: not valid YAML") from None
    if not isinstance(data, Mapping) or data.get("version") != BATTERIES_VERSION:
        raise DashboardError(f"{path}: not a batteries.yaml of version {BATTERIES_VERSION}")
    return True


def unavailable_template() -> str:
    """The devices of which every entity is unavailable."""
    return _fill(UNAVAILABLE_TEMPLATE)


_MARKDOWN_SPECIAL = "\\*_[]<>&`~#|"


# ---------------------------------------------------------------------------------------------
# The garage door (concept section 13)
# ---------------------------------------------------------------------------------------------

# The entity IDs of concept section 13.5.
GARAGE_COVER = "cover.cave_garage_door"
GARAGE_SWITCH = "switch.cave_garage_arrival_opening"
GARAGE_PROBLEM = "binary_sensor.cave_garage_problem"
GARAGE_CLEAR = "button.cave_garage_clear_problem"


@dataclass(frozen=True)
class Garage:
    """What the card needs to know about the garage door."""

    light_barrier: bool = False
    arrival: bool = False


def parse_garage(data: Any) -> Garage:
    """Read the keys the card uses from a parsed ``garage.yaml``."""
    if not isinstance(data, Mapping):
        raise DashboardError("the garage door's file must be a mapping")
    version = data.get("version", SUPPORTED_VERSION)
    if version != SUPPORTED_VERSION:
        raise DashboardError(
            f"garage.yaml version {version!r} is not supported by this dashboard generator "
            f"(it reads version {SUPPORTED_VERSION})"
        )
    light_barrier = data.get("light_barrier", False)
    if not isinstance(light_barrier, bool):
        raise DashboardError("light_barrier must be true or false")
    return Garage(light_barrier=light_barrier, arrival=data.get("arrival") is not None)


def load_garage(path: Path) -> Garage:
    """Read and parse a ``garage.yaml``."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise DashboardError(f"{path}: no such file") from None
    except (OSError, UnicodeDecodeError) as err:
        raise DashboardError(f"{path}: cannot be read: {err}") from None
    except yaml.YAMLError:
        raise DashboardError(f"{path}: not valid YAML") from None
    try:
        return parse_garage(data)
    except DashboardError as err:
        raise DashboardError(f"{path}: {err}") from None


def _confirmed(action: str, entity: str, text: str) -> Card:
    return {
        "action": "perform-action",
        "perform_action": action,
        "target": {"entity_id": entity},
        "confirmation": {"text": text},
    }


def garage_template() -> str:
    """The problem with how to clear it, or that there is none; and why the last command was
    refused. Never empty, so that the card is always shown."""
    cover = json.dumps(GARAGE_COVER)
    problem = json.dumps(GARAGE_PROBLEM)
    return _with_helpers(
        "\n".join(
            [
                f"{{% if is_state({problem}, 'on') -%}}",
                _raw("problem"),
                f"{{% for message in state_attr({problem}, 'messages') or [] -%}}",
                "- {{ cave_sentence(message) }}",
                "{% endfor %}",
                _raw("garage_how_to_clear"),
                "{% else -%}",
                _raw("no_problem"),
                "{% endif %}",
                f"{{% set refusal = state_attr({cover}, 'last_refusal') -%}}",
                "{% if refusal -%}",
                _raw("garage_refused", why="{{ cave_sentence(refusal) }}"),
                "{% endif -%}",
            ]
        )
        + "\n"
    )


def _garage_section(garage: Garage) -> dict[str, Any]:
    """The garage door's card. Opening (and closing) only behind a confirmation; the tile's
    tap does that, so that it never opens the more-info dialog with buttons that do not ask."""
    no_action: Card = {"action": "none"}
    cards: list[Card] = [
        {
            "type": "heading",
            "heading": _t("garage_door"),
            "icon": "mdi:garage",
            # The door's state; a tap does nothing, because the dialog it would open has an
            # open button that does not ask.
            "badges": [
                {**_entity_badge(GARAGE_COVER), "tap_action": dict(no_action)},
                _entity_badge(GARAGE_PROBLEM),
            ],
        },
        {"type": "markdown", "content": _as_is(markdown_text(_t("garage_sight")))},
        {
            "type": "tile",
            "entity": GARAGE_COVER,
            "name": _t("garage_open"),
            "icon": "mdi:garage-open",
            "hide_state": True,
            "tap_action": _confirmed("cover.open_cover", GARAGE_COVER, _t("open_confirmation")),
            "icon_tap_action": _confirmed(
                "cover.open_cover", GARAGE_COVER, _t("open_confirmation")
            ),
            "hold_action": dict(no_action),
        },
    ]
    if garage.light_barrier:
        cards.append(
            {
                "type": "tile",
                "entity": GARAGE_COVER,
                "name": _t("garage_close"),
                "icon": "mdi:garage",
                "hide_state": True,
                "tap_action": _confirmed(
                    "cover.close_cover", GARAGE_COVER, _t("close_confirmation")
                ),
                "icon_tap_action": _confirmed(
                    "cover.close_cover", GARAGE_COVER, _t("close_confirmation")
                ),
                "hold_action": dict(no_action),
            }
        )
    if garage.arrival:
        toggle: Card = {"action": "toggle", "confirmation": {"text": _t("switch_confirmation")}}
        cards.append(
            {
                "type": "tile",
                "entity": GARAGE_SWITCH,
                "name": dict(OWN_NAME),
                "tap_action": dict(toggle),
                "icon_tap_action": dict(toggle),
                "hold_action": dict(no_action),
            }
        )
    cards += [
        {
            "type": "tile",
            "entity": GARAGE_CLEAR,
            "name": dict(OWN_NAME),
            "tap_action": _confirmed("button.press", GARAGE_CLEAR, _t("clear_confirmation")),
            "icon_tap_action": _confirmed("button.press", GARAGE_CLEAR, _t("clear_confirmation")),
            "hold_action": dict(no_action),
        },
        {"type": "markdown", "content": garage_template()},
    ]
    return _section(cards)


# ---------------------------------------------------------------------------------------------
# The laundry (concept section 17)
# ---------------------------------------------------------------------------------------------

LAUNDRY_ID = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


# ---------------------------------------------------------------------------------------------
# Care by use (work package 93, concept section 17.3, L9 to L14)
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Care:
    """One entry of ``care``: what the cards need of it."""

    id: str
    task: str


def _parse_care(raw: Any, where: str) -> tuple[Care, ...]:
    """The entries of a machine's or room's ``care``; the integration's validator judges the
    rest of them."""
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise DashboardError(f"{where}: care must be a list")
    found: list[Care] = []
    for index, item in enumerate(raw):
        entry = item.get("id") if isinstance(item, Mapping) else None
        task = item.get("task") if isinstance(item, Mapping) else None
        if not isinstance(entry, str) or not ROOM_ID.fullmatch(entry):
            raise DashboardError(f"{where}: care[{index}]: id must be a lower-case ASCII slug")
        if not isinstance(task, str) or not task.strip().removesuffix(".").strip():
            raise DashboardError(f"{where}: care[{index}]: task must be a non-empty text")
        found.append(Care(entry, task.strip().removesuffix(".").rstrip()))
    return tuple(found)


def _care_text(task: str) -> str:
    """A task as a person typed it, in Markdown: also no list is begun by how it begins."""
    text = markdown_text(task)
    return _as_is(re.sub(r"^(\d*)([-+.)])(?=\s|$)", r"\1\\\2", text))


def care_template(entity: str, care: Care, key: str) -> str:
    """ "Clean the filter: 12 of 30 runs since 3 May", marked while it is due."""
    day = "{{ cave_date(as_datetime(s.attributes.since) | as_local, 'day_month') }}"
    line = _raw(
        key,
        wrap=True,
        task=_care_text(care.task),
        count="{{ cave_number(s.attributes.count) }}",
        every="{{ cave_number(s.attributes.every) }}",
        day=day,
    )
    return _with_helpers(
        "\n".join(
            [
                f"{{% set s = states[{json.dumps(entity)}] -%}}",
                "{% if s and s.attributes.count is number -%}",
                "- " + line + "{#",
                "#}{% if s.state == 'on' %}, **" + _raw("care_due") + "**{% endif %}",
                "{% else -%}",
                "- " + _care_text(care.task) + ": " + _raw("laundry_not_loaded"),
                "{% endif -%}",
            ]
        )
        + "\n"
    )


def _care_cards(entity: str, done: str, care: Care, key: str) -> list[Card]:
    """A care's line and its button "Done", which asks before it is pressed (L13)."""
    press = _confirmed("button.press", done, _t("care_confirmation"))
    return [
        {"type": "markdown", "content": care_template(entity, care, key)},
        {
            "type": "tile",
            "entity": done,
            "name": dict(OWN_NAME),
            "icon": "mdi:wrench-check",
            "hide_state": True,
            "tap_action": dict(press),
            "icon_tap_action": dict(press),
            "hold_action": dict(NO_ACTION),
        },
    ]


def _care_status(name: str, care: Care, entity: str) -> Card:
    """A care on the start view, only while it is due; a tap opens "More"."""
    more = _navigate(MORE_PATH)
    return {
        "type": "tile",
        "entity": entity,
        "name": f"{name}: {care.task}",
        "icon": "mdi:wrench-clock",
        "hide_state": True,
        "tap_action": more,
        "icon_tap_action": dict(more),
        "hold_action": dict(NO_ACTION),
        "visibility": [{"condition": "state", "entity": entity, "state": "on"}],
        "grid_options": {"columns": "full"},
    }


def laundry_care(machine: str, entry: str) -> tuple[str, str]:
    """A machine's care sensor and its button "Done"."""
    prefix = f"cave_laundry_{machine}_care_{entry}"
    return f"binary_sensor.{prefix}", f"button.{prefix}_done"


def cooling_care(room: str, entry: str) -> tuple[str, str]:
    """A room's care sensor and its button "Done"."""
    prefix = f"cave_cooling_{room}_care_{entry}"
    return f"binary_sensor.{prefix}", f"button.{prefix}_done"


@dataclass(frozen=True)
class LaundryMachine:
    """What the laundry's card needs to know about one machine."""

    id: str
    name: str
    kind: str
    care: tuple[Care, ...] = ()


@dataclass(frozen=True)
class Laundry:
    """The machines, in the order of the file."""

    machines: tuple[LaundryMachine, ...] = ()
    priced: bool = False
    """Whether the file names a price entity, so that the card names what a run cost."""


def laundry_entities(machine: str) -> dict[str, str]:
    """A machine's state sensor and its button "Emptied" (the entity IDs of concept 17.4)."""
    return {
        "state": f"sensor.cave_laundry_{machine}",
        "emptied": f"button.cave_laundry_{machine}_emptied",
        "problem": f"binary_sensor.cave_laundry_{machine}_problem",
    }


def parse_laundry(data: Any) -> Laundry:
    """Read the keys the laundry's card uses from a parsed ``laundry.yaml``."""
    if not isinstance(data, Mapping):
        raise DashboardError("the laundry's file must be a mapping with a `machines` list")
    version = data.get("version", SUPPORTED_VERSION)
    if version != SUPPORTED_VERSION:
        raise DashboardError(
            f"laundry.yaml version {version!r} is not supported by this dashboard generator "
            f"(it reads version {SUPPORTED_VERSION})"
        )
    raw = data.get("machines")
    if not isinstance(raw, list):
        raise DashboardError("`machines` must be a list")
    machines: list[LaundryMachine] = []
    for index, item in enumerate(raw):
        where = f"machines[{index}]"
        if not isinstance(item, Mapping):
            raise DashboardError(f"{where}: expected a mapping with id and name")
        machine_id = item.get("id")
        if not isinstance(machine_id, str) or not LAUNDRY_ID.fullmatch(machine_id):
            raise DashboardError(f"{where}: id {machine_id!r} must be a lower-case ASCII slug")
        if any(machine.id == machine_id for machine in machines):
            raise DashboardError(f"machine id {machine_id} is used twice")
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            raise DashboardError(f"machine {machine_id}: name must be a non-empty text")
        kind = item.get("kind", machine_id)
        care = _parse_care(item.get("care"), f"machine {machine_id}")
        machines.append(LaundryMachine(machine_id, name.strip(), str(kind), care))
    return Laundry(tuple(machines), data.get("price_entity") is not None)


def load_laundry(path: Path) -> Laundry:
    """Read and parse a ``laundry.yaml``."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise DashboardError(f"{path}: no such file") from None
    except (OSError, UnicodeDecodeError) as err:
        raise DashboardError(f"{path}: cannot be read: {err}") from None
    except yaml.YAMLError:
        raise DashboardError(f"{path}: not valid YAML") from None
    try:
        return parse_laundry(data)
    except DashboardError as err:
        raise DashboardError(f"{path}: {err}") from None


_LAUNDRY_PHASES = {phase: f"laundry_{phase}" for phase in ("idle", "running", "done", "stopped")}


def laundry_template(laundry: Laundry) -> str:
    """Each machine's state and since when, and for a run that ended how long it ran and the
    energy it used. Never empty, so that the card is always shown. No time of day goes into
    anything but the page: the attribute ``since`` is read where it is shown."""
    states = _words(_LAUNDRY_PHASES | _NO_VALUE)
    lines: list[str] = [f"{{% set words = {states} -%}}"]
    duration = (
        _expr("duration_minutes", minutes="cave_number(s.attributes.duration)")
        if _LANGUAGE.get() == texts.ENGLISH
        else "cave_date(s.attributes.duration, 'duration')"
    )
    for machine in laundry.machines:
        entity = json.dumps(laundry_entities(machine.id)["state"])
        euros = (
            [
                "  {%- if s.attributes.euros is number %}",
                "  {{- ', ' ~ cave_number('%.2f' | format(s.attributes.euros)) ~ ' €' }}",
                "  {%- endif %}",
            ]
            if laundry.priced
            else []
        )
        since = "cave_date(as_timestamp(s.attributes.since) | timestamp_custom('%H:%M'))"
        lines += [
            f"{{% set s = states[{entity}] -%}}",
            "- "
            + _raw(
                "laundry_line",
                machine=_as_is(markdown_text(machine.name)),
                state="{{ cave_word(s.state, words) if s else "
                + _expr("laundry_not_loaded")
                + " }}",
            ),
            "  {%- if s and s.attributes.since %} "
            + _raw("laundry_since", time="{#\n  #}{{ " + since + " }}"),
            "  {%- endif %}",
            "  {%- if s and s.state in ['done', 'stopped'] and s.attributes.duration is number %}",
            "  {{- ' (' ~ " + duration + " }}",
            "  {%- if s.attributes.energy is number %}{#",
            "  #}{{ ', ' ~ cave_number(s.attributes.energy) ~ ' kWh' }}",
            *(["  {%- endif %}", *euros, "  {{- ')' }}"] if euros else ["  {%- endif %})"]),
            "  {%- endif %}",
        ]
    return _with_helpers("\n".join(lines) + "\n")


def _laundry_section(laundry: Laundry) -> dict[str, Any]:
    """The laundry's card: each machine's state, its problem, and "Emptied". Nothing on it
    switches a plug (rule L1): the only action is the press of the integration's own button."""
    no_action: Card = {"action": "none"}
    badges = [
        _entity_badge(laundry_entities(machine.id)["problem"]) for machine in laundry.machines
    ]
    cards: list[Card] = [
        {
            "type": "heading",
            "heading": _t("laundry"),
            "icon": "mdi:washing-machine",
            "badges": badges,
        }
    ]
    for machine in laundry.machines:
        entities = laundry_entities(machine.id)
        press: Card = {
            "action": "perform-action",
            "perform_action": "button.press",
            "target": {"entity_id": entities["emptied"]},
        }
        cards += [
            {
                "type": "tile",
                "entity": entities["state"],
                "name": machine.name,
                "icon": "mdi:tumble-dryer" if machine.kind == "dryer" else "mdi:washing-machine",
                "hold_action": dict(no_action),
            },
            {
                "type": "tile",
                "entity": entities["emptied"],
                "name": dict(OWN_NAME),
                "icon": "mdi:basket-check",
                "hide_state": True,
                "tap_action": dict(press),
                "icon_tap_action": dict(press),
                "hold_action": dict(no_action),
            },
        ]
        for care in machine.care:
            cards += _care_cards(*laundry_care(machine.id, care.id), care, "care_runs")
    cards.append({"type": "markdown", "content": laundry_template(laundry)})
    return _section(cards)


# ---------------------------------------------------------------------------------------------
# Expected parcels (concept section 19)
# ---------------------------------------------------------------------------------------------

PARCELS = "sensor.cave_parcels"
# The version of parcels.yaml this generator reads; the file holds nothing the cards show.
PARCELS_VERSION = 1


def load_parcels(path: Path) -> Mapping[str, Any]:
    """Read a ``parcels.yaml``: a home with parcels. The mailbox it names is not read, and of
    ``details_for`` only whether it is there."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise DashboardError(f"{path}: no such file") from None
    except (OSError, UnicodeDecodeError) as err:
        raise DashboardError(f"{path}: cannot be read: {type(err).__name__}") from None
    except yaml.YAMLError:
        raise DashboardError(f"{path}: not valid YAML") from None
    if not isinstance(data, Mapping) or data.get("version") != PARCELS_VERSION:
        raise DashboardError(f"{path}: not a parcels.yaml of version {PARCELS_VERSION}")
    return data


# The words of one parcel: its day and window, or its status.
# A day with a `day_latest` ("1-2 Werktage") is said as "by" the last one.
_PARCEL_MACROS = """\
{%- set carriers = {'dhl': 'DHL', 'hermes': 'Hermes', 'dpd': 'DPD', 'ups': 'UPS',
                    'amazon': 'Amazon'} -%}
{%- macro day_said(p, last) -%}
{%- if last == now().date().isoformat() -%}
{%- if p.day_latest %}@parcel_by_today@{% else %}@parcel_today@{% endif -%}
{%- elif last == (now() + timedelta(days=1)).date().isoformat() -%}
{%- if p.day_latest %}@parcel_by_tomorrow@{% else %}@parcel_tomorrow@{% endif -%}
{%- else -%}
{%- set date = cave_date(last | as_datetime, 'weekday') -%}
{%- if p.day_latest %}@BY_DATE@{% else %}{{ date }}{% endif -%}
{%- endif -%}
{%- endmacro -%}
{%- macro dated(p) -%}
{%- set d = p.day_latest or p.day -%}
{%- if d is string and d | as_datetime(none) is not none %}1{% endif -%}
{%- endmacro -%}
{%- macro when(p) -%}
{%- set last = (p.day_latest or p.day) if dated(p) else '' -%}
{%- if p.status == 'ready_for_pickup' %}@parcel_ready@
{%- elif p.status == 'not_delivered' %}@parcel_not_delivered@
{%- elif p.status == 'delivered' %}@parcel_delivered@
{%- elif p.overdue %}@parcel_overdue@
{%- elif not last and p.status == 'out_for_delivery' %}@parcel_out@
{%- elif not last %}@parcel_on_its_way@
{%- else -%}
{%- if p['from'] and p.until %}@BETWEEN@
{%- elif p.until %}@UNTIL@
{%- else %}{{ day_said(p, last) }}
{%- endif -%}
{%- endif -%}
{%- endmacro -%}
"""


def _parcel_macros() -> str:
    """The macros of the start view's card and of the parcels' page, with their texts."""
    day = "{{ day_said(p, last) }}"
    return _slots(
        _PARCEL_MACROS,
        BY_DATE=_raw("parcel_by_date", date="{{ date }}"),
        BETWEEN=_raw(
            "parcel_between",
            day=day,
            start="{{ cave_date(p['from']) }}",
            end="{{ cave_date(p.until) }}",
        ),
        UNTIL=_raw("parcel_until", day=day, end="{{ cave_date(p.until) }}"),
    )


# Where a parcel stands, what comes next first, for the page and for the start view's "next": due
# today with a window (0), without (1), "by" a day with its first day come (2), out for delivery
# without a day (3), waiting in a shop (4), later (5), no day known (6), not delivered (7),
# overdue (8), delivered (9). Within a place the entity's order (by day and time) stays.
_PARCEL_RANK = """\
{%- macro rank(p) -%}
{%- set last = (p.day_latest or p.day) if dated(p) else '' -%}
{%- set today = now().date().isoformat() -%}
{%- if p.status == 'delivered' %}9
{%- elif p.status == 'not_delivered' %}7
{%- elif p.status == 'ready_for_pickup' %}4
{%- elif p.overdue %}8
{%- elif not last and p.status == 'out_for_delivery' %}3
{%- elif not last or last < today %}6
{%- elif (p.day if p.day is string else last) > today %}5
{%- elif p.day_latest %}2
{%- elif p['from'] or p.until %}0
{%- else %}1
{%- endif -%}
{%- endmacro -%}
"""


def parcels_summary_template() -> str:
    """The start view's card: the number of parcels and the next arrival."""
    return _with_helpers(
        _parcel_macros()
        + _PARCEL_RANK
        + "{%- set list = state_attr('sensor.cave_parcels', 'parcels') or [] -%}\n"
        "{%- set n = states('sensor.cave_parcels') | int(0) -%}\n"
        "{%- set found = namespace(next=none) -%}\n"
        "{%- for place in '012345' -%}\n"
        "{%- for p in list if rank(p) == place -%}\n"
        "{%- set found.next = found.next or p -%}\n"
        "{%- endfor -%}\n"
        "{%- endfor -%}\n"
        "{%- set next = found.next -%}\n"
        "**{% if n > 1 %}"
        + _raw("parcels_many", number="{{ cave_number(n) }}")
        + "{% elif n %}{#\n#}"
        + _raw("parcels_one", number="{{ cave_number(n) }}")
        + "{% else %}"
        + _raw("parcels_delivered_title")
        + "{% endif %}**"
        " \u203a\n"
        "\n"
        "{% if next %}{{ cave_name(carriers[next.carrier]) }} {{ when(next) }}"
        "{% elif n %}" + _raw("parcels_none_next") + "{% endif %}\n"
    )


def parcels_page_template() -> str:
    """The parcels' page: a block per parcel, what comes next first, and the mailbox unreachable
    for a day. A block says the carrier, then when (or what became of it), then how it stands."""
    return _with_helpers(
        _parcel_macros()
        + _PARCEL_RANK
        + "{%- set list = state_attr('sensor.cave_parcels', 'parcels') -%}\n"
        "{%- set since = state_attr('sensor.cave_parcels', 'mailbox_since') -%}\n"
        "{%- set shown = namespace(any=false) -%}\n"
        "{%- set missing = list is none\n"
        "      or states('sensor.cave_parcels') in ['unknown', 'unavailable'] -%}\n"
        "{%- for place in '0123456789' if not missing %}\n"
        "{%- for p in list if rank(p) == place %}\n"
        "{%- if shown.any %}\n"
        "\n"
        "---\n"
        "{%- endif %}\n"
        "{%- set shown.any = true %}\n"
        "\n"
        "### {{ cave_name(carriers[p.carrier]) }}\n"
        "\n"
        "{%- if place == '9' %}\n"
        "**" + _raw("parcel_delivered_today") + "**\n"
        "{%- elif place in '3478' %}\n"
        "**{{ when(p) }}**\n"
        "{%- if place == '8' and dated(p) %}\n"
        "{% set date = cave_date((p.day_latest or p.day) | as_datetime, 'weekday') %}{#\n#}"
        + _raw("parcel_was_expected", date="{{ date }}")
        + "\n"
        "{%- endif %}\n"
        "{%- else %}\n"
        "**{% if dated(p) %}{{ when(p) }}{% else %}{#\n#}"
        + _raw("parcel_no_day")
        + "{% endif %}**\n"
        "{% if p.status == 'out_for_delivery' %}{#\n#}"
        + _raw("parcel_out")
        + "{% else %}{#\n#}"
        + _raw("parcel_announced")
        + "{% endif %}\n"
        "{%- endif %}\n"
        "{%- if p.unread is string and p.unread in carriers %}\n"
        "\n"
        "{% set sender = cave_name(carriers[p.unread]) %}{#\n#}"
        + _raw("parcel_unread", carrier="{{ sender }}")
        + "\n"
        "{%- endif %}\n"
        "{%- endfor %}\n"
        "{%- endfor %}\n"
        "{%- if missing %}\n" + _raw("parcels_unknown") + "\n"
        "{%- elif not shown.any %}\n" + _raw("parcels_none") + "\n"
        "{%- endif %}\n"
        "{%- if since and as_timestamp(now()) - as_timestamp(since) > 86400 %}\n"
        "\n" + _raw("parcels_mailbox") + "\n"
        "{%- endif %}\n"
    )


def parcels_status() -> Card:
    """The start view's card, only while a parcel is expected or was delivered today."""
    return {
        "type": "markdown",
        "content": parcels_summary_template(),
        "tap_action": _navigate(PARCELS_PATH),
        "visibility": [
            {"condition": "numeric_state", "entity": PARCELS, "attribute": "listed", "above": 0}
        ],
    }


def _parcels_view(details: bool) -> dict[str, Any]:
    """The parcels' page, a subview without a ``back_path``: the back arrow then leads where the
    tap came from (the start view, "More" or the wall dashboard), and to the start view when the
    page was opened by its address. With ``details`` (``details_for``) the card that shows the
    named people what is in the parcels stands under the list; this page only (concept 19.3,
    P11)."""
    cards: list[Card] = [{"type": "markdown", "content": parcels_page_template()}]
    if details:
        cards.append({"type": "custom:cave-parcels-card", "language": _LANGUAGE.get()})
    return {
        "title": _t("parcels"),
        "path": PARCELS_PATH,
        "icon": "mdi:package-variant-closed",
        "subview": True,
        "type": "sections",
        "sections": [_section(cards)],
    }


# ---------------------------------------------------------------------------------------------
# The shopping list (concept section 24)
# ---------------------------------------------------------------------------------------------

# The number of open entries, or that the list cannot be reached; never an entry (rule X4).
_SHOPPING_SUMMARY = """\
**@shopping_list@**

{% set n = states('@ENTITY@') | int(-1) -%}
{%- if n > 0 %}@TO_BUY@
{%- elif n == 0 %}@shopping_nothing@
{%- else %}@~shopping_unreachable@
{%- endif %}
"""


def shopping_template(entity: str) -> str:
    return _fill(
        _SHOPPING_SUMMARY,
        ENTITY=entity,
        TO_BUY=_raw("shopping_to_buy", count="{{ cave_number(n) }}"),
    )


def shopping_status(entity: str) -> Card:
    """The start view's tile: always there, and it opens the list's page."""
    return {
        "type": "markdown",
        "content": shopping_template(entity),
        "tap_action": _navigate(SHOPPING_PATH),
    }


def _shopping_view(entity: str) -> dict[str, Any]:
    """The list's page, a subview without a ``back_path``, as the parcels'. The card is Home
    Assistant's own, so an entry is shown by the frontend, never by the system (rule X4)."""
    card = {
        "type": "todo-list",
        "entity": entity,
        "grid_options": {"columns": "full"},
    }
    return {
        "title": _t("shopping_list"),
        "path": SHOPPING_PATH,
        "icon": "mdi:cart",
        "subview": True,
        "type": "sections",
        "sections": [_section([card])],
    }


# ---------------------------------------------------------------------------------------------
# The day's appointments (concept section 24.3)
# ---------------------------------------------------------------------------------------------

# Only whether the calendars can be reached: no title, place or description (rules X12, X16).
_APPOINTMENTS_SUMMARY = """\
**@appointments@**

{% for e in [@ENTITIES@] if states(e) not in ['on', 'off'] %}
{%- if loop.first %}@~appointments_unreachable@{% endif %}
{%- endfor %}
"""


def appointments_template(calendars: Sequence[str]) -> str:
    return _fill(_APPOINTMENTS_SUMMARY, ENTITIES=", ".join(f"'{e}'" for e in calendars))


def appointments_status(calendars: Sequence[str]) -> Card:
    """The start view's tile, which opens the page."""
    return {
        "type": "markdown",
        "content": appointments_template(calendars),
        "tap_action": _navigate(APPOINTMENTS_PATH),
    }


def _appointments_view(calendars: Sequence[str]) -> dict[str, Any]:
    """The page: Home Assistant's own ``calendar`` card, a list of the next 7 days."""
    card = {
        "type": "calendar",
        "entities": list(calendars),
        "initial_view": "listWeek",
        # About five entries without it.
        "grid_options": {"columns": "full", "rows": 12},
    }
    return {
        "title": _t("appointments"),
        "path": APPOINTMENTS_PATH,
        "icon": "mdi:calendar",
        "subview": True,
        "type": "sections",
        "sections": [_section([card])],
    }


def load_household(path: Path, source: Path) -> household_file.Household:
    """Read and validate a ``household.yaml`` against the ``heating.yaml`` at ``source`` with the
    validator's own rules (``tools/household.py``). A problem is one line."""
    try:
        return household_file.load(path, source)
    except household_file.HouseholdError as err:
        raise DashboardError(" ".join(err.errors)) from None


# ---------------------------------------------------------------------------------------------
# The TV (concept section 23)
# ---------------------------------------------------------------------------------------------

# The apps the tiles know by name; another one in front reads "On" (rule F3).
TV_APPS = {
    "com.google.android.youtube.tv": "YouTube",
    "com.netflix.ninja": "Netflix",
    "com.amazon.amazonvideo.livingroom": "Prime Video",
    "com.disney.disneyplus": "Disney+",
    "com.spotify.tv.android": "Spotify",
    "com.plexapp.android": "Plex",
    "org.xbmc.kodi": "Kodi",
    "tv.twitch.android.app": "Twitch",
}
TV_TITLE_LIMIT = 80


def tv_template(tv: tv_file.Tv) -> str:
    """The lines of rule F3 under the TV's name: what is on, or that it is off. A title and an
    app's name are a stranger's text (rule F4): cleaned, cut and escaped as ``shown.py`` does it,
    but that only the combining marks of the general blocks are counted."""
    apps = ",\n".join(f"  '{app}': '{name}'" for app, name in TV_APPS.items())
    name = json.dumps(markdown_text(tv.name), ensure_ascii=False)
    playing = ""
    if tv.cast is not None:
        playing = (
            f"{{%- if states('{tv.cast}') in ['playing', 'paused', 'buffering'] -%}}\n"
            f"{{%- set title = said(state_attr('{tv.cast}', 'media_title') or '') -%}}\n"
            f"{{%- set app = said(state_attr('{tv.cast}', 'app_name') or '') -%}}\n"
            "{%- if title %}{% set ns.said = title ~ (' \u00b7 ' ~ app if app else '') %}"
            "{% endif -%}\n"
            "{%- endif -%}\n"
        )
    return _with_helpers(
        _SET_MARK
        + "{%- macro said(value) -%}\n"
        + _CLEANED
        + f"{{%- if text | length > {TV_TITLE_LIMIT} %}}"
        f"{{% set text = text[:{TV_TITLE_LIMIT - 1}].rstrip() ~ '\u2026' %}}{{% endif -%}}\n"
        f"{{{{ cave_escaped({_STRANGER}) }}}}\n"
        "{%- endmacro -%}\n"
        "{%- set ns = namespace(said='') -%}\n"
        f"{{%- if is_state('{tv.tv}', 'on') -%}}\n" + playing + "{%- if not ns.said -%}\n"
        f"{{%- set apps = {{\n{apps}}} -%}}\n"
        f"{{%- set ns.said = cave_name(apps.get(state_attr('{tv.tv}', 'app_id'), "
        f"{_expr('tv_on')})) -%}}\n"
        "{%- endif -%}\n"
        f"{{%- elif is_state('{tv.tv}', 'off') -%}}\n"
        f"{{%- set ns.said = {_expr('tv_off')} -%}}\n"
        "{%- else -%}\n"
        f"{{%- set ns.said = {_expr('tv_off')} ~ '\\n\\n' ~\n"
        f"   {_expr('tv_unreachable')} -%}}\n"
        "{%- endif -%}\n"
        f"**{{{{ {name} }}}}**\n\n"
        "{{ ns.said }}\n"
    )


def tv_controls(tv: tv_file.Tv) -> tuple[str, ...]:
    """The tile's keys: behind a receiver (``receiver: true``) "louder" and "quieter" would do
    nothing, so they are not there."""
    if tv.receiver:
        return tuple(c for c in TV_CONTROLS if not c.startswith("volume"))
    return TV_CONTROLS


def tv_welcome_cards(tv: tv_file.Tv | None) -> list[Card]:
    """The switch "Music when coming home" for "More", only with ``welcome``."""
    if tv is None or tv.welcome is None:
        return []
    return [
        {
            "type": "tile",
            "entity": tv_file.WELCOME_SWITCH,
            "name": _t("tv_welcome"),
            "icon": "mdi:music",
            "tap_action": {"action": "toggle"},
            "icon_tap_action": {"action": "toggle"},
            "hold_action": {"action": "more-info"},
            "double_tap_action": dict(NO_ACTION),
            "grid_options": {"columns": "full"},
        }
    ]


def tv_room_cards(tv: tv_file.Tv) -> list[Card]:
    """The TV on its room's page (concept section 23, F16), as a lamp is there: one tile that says
    on or off in words and icon, and a tap switches it, through the button of F1 or of F16. While
    it cannot be reached there is nothing to tap, only the words."""

    def tile(state: str, button: str, name: str, icon: str) -> Card:
        card = _press_tile(button, _t(name, name=tv.name), icon, full=True)
        card["visibility"] = [{"condition": "state", "entity": tv.tv, "state": state}]
        return card

    on = tile("on", tv_file.OFF_BUTTON, "tv_room_on", "mdi:television-play")
    on["color"] = "amber"
    off = tile("off", tv_file.ON_BUTTON, "tv_room_off", "mdi:television")
    lost = {
        "type": "markdown",
        "content": _as_is(
            f"**{markdown_text(_t('tv_room_off', name=tv.name))}**\n\n{_t('tv_cannot')}"
        ),
        "visibility": [{"condition": "state", "entity": tv.tv, "state_not": ["on", "off"]}],
    }
    return [{"type": "heading", "heading": tv.name, "icon": "mdi:television"}, on, off, lost]


def tv_cards(tv: tv_file.Tv) -> list[Card]:
    """The TV on the start view: what it does, and while it is on, its play, pause and volume
    keys and "Switch off". No tap, hold or double tap: the dialog behind them has a power key
    (rule F1)."""
    on = {"condition": "state", "entity": tv.tv, "state": "on"}
    remote: Card = {
        "type": "tile",
        "entity": tv.tv,
        "name": tv.name,
        "icon": "mdi:television",
        "hide_state": True,
        "show_entity_picture": False,
        "tap_action": dict(NO_ACTION),
        "icon_tap_action": dict(NO_ACTION),
        "hold_action": dict(NO_ACTION),
        "double_tap_action": dict(NO_ACTION),
        "features": [{"type": "media-player-playback", "controls": list(tv_controls(tv))}],
        "visibility": [on],
        "grid_options": {"columns": "full"},
    }
    switch_off = _press_tile(tv_file.OFF_BUTTON, _t("tv_switch_off"), "mdi:power", full=True)
    switch_off["visibility"] = [on]
    cards = [{"type": "markdown", "content": tv_template(tv)}, remote, switch_off]
    if tv.switchable:
        switch_on = _press_tile(tv_file.ON_BUTTON, _t("tv_switch_on"), "mdi:power", full=True)
        switch_on["visibility"] = [{"condition": "state", "entity": tv.tv, "state": "off"}]
        cards.append(switch_on)
    return cards


def tv_wall(tv: tv_file.Tv) -> Card:
    """What the wall card needs of the TV; its words are in ``words``."""
    found: Card = {"entity": tv.tv, "name": tv.name, "off": tv_file.OFF_BUTTON}
    if tv.cast is not None:
        found["cast"] = tv.cast
    if tv.receiver:
        found["receiver"] = True
    if tv.switchable:
        found["on"] = tv_file.ON_BUTTON
    found["apps"] = [[app, name] for app, name in TV_APPS.items()]
    return found


def load_tv(
    path: Path, source: Path, plan: plan_file.Plan | None = None, lamps: Path | None = None
) -> tv_file.Tv:
    """Read and validate a ``tv.yaml`` against the ``heating.yaml`` at ``source`` and the
    ``lamps.yaml`` at ``lamps``, if any, with the validator's own rules
    (``tools/tv.py``). A problem is one line."""
    placed = plan is not None and any(floor.tv is not None for floor in plan.floors)
    try:
        return replace(tv_file.load(path, source, lamps), placed=placed)
    except tv_file.TvError as err:
        raise DashboardError(" ".join(err.errors)) from None


# ---------------------------------------------------------------------------------------------
# Bin days (concept section 21)
# ---------------------------------------------------------------------------------------------

BINS = "sensor.cave_bins"
# The version of bins.yaml this generator reads; the names come from the entity.
BINS_VERSION = 1

# What asking the city's form came to (rule T11).
_PROBLEMS = {
    problem: f"bins_problem_{problem}"
    for problem in (
        "unreachable",
        "refused",
        "form_changed",
        "street_unknown",
        "not_a_calendar",
        "bin_missing",
        "ends_earlier",
    )
}

# A day of the entity as a person reads it: "Tue 5 Mar", or "Di 05.03."; today and tomorrow.
_BIN_DAY = """\
{%- set days = @DAYS@ -%}
{%- set soon = (now() + timedelta(days=1)).date().isoformat() -%}
{%- macro day(d) -%}
{%- set at = as_datetime(d) -%}
{%- if d == now().date().isoformat() %}@bins_today@
{%- elif d == soon %}@bins_tomorrow@
{%- else %}{{ cave_name(days[at.weekday()]) }} @DATE@
{%- endif -%}
{%- endmacro -%}
"""


def _bin_day() -> str:
    days = "[" + ", ".join(_expr(key) for key in _DAY_WORDS.values()) + "]"
    if _LANGUAGE.get() == texts.ENGLISH:
        date = "{{ cave_date(at.day ~ ' ' ~ at.strftime('%b')) }}"
    else:
        date = "{{ cave_date(at.strftime('%d.%m.')) }}"
    return _slots(_BIN_DAY, DAYS=days, DATE=date)


def load_bins(path: Path) -> bool:
    """Read a ``bins.yaml``: a home with bin days."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise DashboardError(f"{path}: no such file") from None
    except (OSError, UnicodeDecodeError) as err:
        raise DashboardError(f"{path}: cannot be read: {type(err).__name__}") from None
    except yaml.YAMLError:
        raise DashboardError(f"{path}: not valid YAML") from None
    if not isinstance(data, Mapping) or data.get("version") != BINS_VERSION:
        raise DashboardError(f"{path}: not a bins.yaml of version {BINS_VERSION}")
    return True


def bins_summary_template() -> str:
    """The start view's line: the bins of today or tomorrow, or that no date is left."""
    return _with_helpers(
        _bin_day() + f"{{%- set next = states('{BINS}') -%}}\n"
        f"{{%- set bins = state_attr('{BINS}', 'bins') or [] -%}}\n"
        "{%- if next in ['unknown', 'unavailable'] -%}\n"
        "**" + _raw("bins_none_left") + "** \u203a\n"
        "{%- else -%}\n"
        "**{{ day(next) }}: {{ cave_name(bins | selectattr('date', 'eq', next)\n"
        "  | map(attribute='name') | join(', ')) }}** \u203a\n"
        "{%- endif %}\n"
    )


def bins_list_template() -> str:
    """The list on "More": every bin's next date, and until when the dates reach."""
    if _LANGUAGE.get() == texts.ENGLISH:
        until = "{{ cave_date(at.day ~ ' ' ~ at.strftime('%b %Y')) }}"
    else:
        until = "{{ cave_date(last) }}"
    return _with_helpers(
        _bin_day() + f"{{%- set bins = state_attr('{BINS}', 'bins') or [] -%}}\n"
        f"{{%- set last = state_attr('{BINS}', 'last_date') -%}}\n"
        "{%- for b in bins %}\n"
        "- **{{ cave_name(b.name) }}**: {% if b.date\n"
        "  %}{{ day(b.date) }}{% else %}" + _raw("bins_no_date") + "{% endif %}\n"
        "{%- endfor %}\n"
        "\n"
        f"{{% if states('{BINS}') == 'unknown' -%}}\n" + _raw("bins_none_left") + ".\n"
        "{%- else -%}\n"
        "{%- set at = as_datetime(last) -%}\n" + _raw("bins_until", date="{#\n#}" + until) + "\n"
        "{%- endif %}\n" + _bin_form_lines()
    )


def _bin_form_lines() -> str:
    """With the city's form: how asking it went, and the entries that fit no bin (T11)."""
    return (
        f"{{%- set problem = state_attr('{BINS}', 'problem') %}}\n"
        "{%- if problem %}\n"
        "{%- set problems = " + _words(_PROBLEMS) + " %}\n"
        "\n" + _raw("bins_form", problem="{{ cave_word(problem, problems) }}") + "\n"
        "{%- endif %}\n"
        f"{{%- set unfit = state_attr('{BINS}', 'unknown_entries') %}}\n"
        "{%- if unfit %}\n"
        "\n" + _raw("bins_unknown_entries", number="{{ cave_number(unfit) }}") + "\n"
        "{%- endif %}\n"
    )


def bins_status() -> Card:
    """The start view's card, only while a collection is today or tomorrow, or no date is
    left."""
    return {
        "type": "markdown",
        "content": bins_summary_template(),
        "tap_action": _navigate(MORE_PATH),
        "visibility": [
            {
                "condition": "or",
                "conditions": [
                    {
                        "condition": "numeric_state",
                        "entity": BINS,
                        "attribute": "days_until",
                        "below": 2,
                    },
                    {"condition": "state", "entity": BINS, "state": "unknown"},
                ],
            }
        ],
    }


def _bins_section() -> dict[str, Any]:
    return _section(
        [
            {"type": "heading", "heading": _t("bins"), "icon": "mdi:trash-can-outline"},
            {"type": "markdown", "content": bins_list_template()},
        ]
    )


# ---------------------------------------------------------------------------------------------
# Official weather warnings (concept section 22)
# ---------------------------------------------------------------------------------------------

WARNINGS = "sensor.cave_weather_warnings"
# The version of dwd.yaml this generator reads; the cards show nothing of the file.
DWD_VERSION = 1

# The kinds the integration names, each with its word.
_WARNING_KINDS = {
    kind: f"warnings_{kind}"
    for kind in (
        "storm", "thunderstorm", "rain", "ice", "frost", "heat", "snow", "thaw", "other",
    )
}  # fmt: skip


def _warning_head() -> str:
    """The words of the kinds, a moment and a span as a person reads them, and what is said while
    nothing is known (``stale``)."""
    return (
        f"{{%- set kinds = {_words(_WARNING_KINDS)} -%}}\n"
        "{%- macro day(at) -%}\n"
        "{%- if at.date() == now().date() %}{{ " + _expr("warnings_today") + " }}\n"
        "{%- elif at.date() == (now() + timedelta(days=1)).date() %}{{ "
        + _expr("warnings_tomorrow")
        + " }}\n"
        "{%- else %}{{ cave_date(at, 'weekday') }}{% endif -%}\n"
        "{%- endmacro -%}\n"
        "{%- macro moment(at) -%}\n"
        + _raw("warnings_moment", day="{{ day(at) }}", time="{{ cave_date(at, 'clock') }}")
        + "\n{%- endmacro -%}\n"
        "{%- macro span(first, last) -%}\n"
        "{%- if last.date() == first.date() -%}\n"
        + _raw(
            "warnings_same_day",
            day="{{ day(first) }}",
            start="{{ cave_date(first, 'clock') }}",
            end="{{ cave_date(last, 'clock') }}",
        )
        + "\n{%- else -%}\n"
        + _raw("warnings_over_days", first="{{ moment(first) }}", last="{{\n  moment(last) }}")
        + "\n{%- endif -%}\n"
        "{%- endmacro -%}\n"
        f"{{%- set state = states('{WARNINGS}') -%}}\n"
        f"{{%- set all = state_attr('{WARNINGS}', 'warnings') or [] -%}}\n"
        f"{{%- set as_of = state_attr('{WARNINGS}', 'as_of') -%}}\n"
        "{%- set stale = state in ['unknown', 'unavailable']\n"
        "  or (as_of and now() - as_datetime(as_of) > timedelta(hours=3)) -%}\n"
        "{%- set ns = namespace(lines=[], windows=false) -%}\n"
        "{%- if stale -%}\n"
        f"{{%- if state_attr('{WARNINGS}', 'service') == 'missing' -%}}\n"
        "{%- set ns.lines = [" + _expr("warnings_missing") + "] -%}\n"
        "{%- elif as_of -%}\n"
        "{%- set at = as_datetime(as_of) | as_local -%}\n"
        "{%- set ns.lines = [" + _expr("warnings_since", when="moment(at)") + "] -%}\n"
        "{%- else -%}\n"
        "{%- set ns.lines = [" + _expr("warnings_unknown") + "] -%}\n"
        "{%- endif -%}\n"
        "{%- endif -%}\n"
    )


def _warning_line(item: str) -> str:
    """One warning of ``item``: its kind, level or "advance", and span, as a Jinja expression."""
    level = _expr("warnings_level", level=f"cave_number({item}.level)")
    return (
        f"'**' ~ cave_word({item}.kind, kinds) ~ '**, '\n"
        f"  ~ ({_expr('warnings_advance')} if {item}.advance\n"
        f"    else {level}) ~ ', '\n"
        f"  ~ span(as_datetime({item}.start), as_datetime({item}.end))"
    )


def warnings_summary_template(home: Home) -> str:
    """The start view's card: the integration's lines (one per event, concept section 22.6), and
    once the open windows when a line has a kind they belong to. Empty, and so hidden, while
    there is nothing to say."""
    return _with_helpers(
        "{%- macro windows() -%}\n"
        f"{{%- if states('{OPEN_WINDOWS}') in ['unknown', 'unavailable'] -%}}\n"
        + _raw("warnings_check")
        + "\n{%- else -%}\n"
        + windows_line_template(home).rstrip("\n")
        + "\n{%- endif -%}\n"
        "{%- endmacro -%}\n"
        + _warning_head()
        + f"{{%- set lines = state_attr('{WARNINGS}', 'lines') or [] -%}}\n"
        "{%- for l in lines if as_datetime(l.end) > now() -%}\n"
        f"{{%- set ns.lines = ns.lines + [{_warning_line('l')}] -%}}\n"
        "{%- if l.windows %}{% set ns.windows = true %}{% endif -%}\n"
        "{%- endfor -%}\n"
        "{%- if ns.windows %}{% set ns.lines = ns.lines + [windows() | trim] %}{% endif -%}\n"
        "{{ ns.lines | join('\\n\\n') }}\n"
    )


def warnings_list_template() -> str:
    """The list on "More": every warning with the weather service's text, and the source."""
    german_text = _expr("warnings_german", text="cave_escaped(w.text)")
    return _with_helpers(
        _warning_head() + "{%- for w in all if as_datetime(w.end) > now() -%}\n"
        f"{{%- set line = {_warning_line('w')} -%}}\n"
        "{%- if w.text %}{% set line = line ~ '  \\n'\n"
        f"  ~ {german_text} %}}{{% endif -%}}\n"
        "{%- set ns.lines = ns.lines + [line] -%}\n"
        "{%- endfor -%}\n"
        "{%- if not ns.lines -%}\n"
        f"{{%- if state_attr('{WARNINGS}', 'service') == 'ok' -%}}\n"
        "{%- set ns.lines = [" + _expr("warnings_none") + "] -%}\n"
        "{%- elif as_of -%}\n"
        "{%- set at = as_datetime(as_of) | as_local -%}\n"
        "{%- set ns.lines = [" + _expr("warnings_none_at", when="moment(at)") + "] -%}\n"
        "{%- else -%}\n"
        "{%- set ns.lines = [" + _expr("warnings_unknown") + "] -%}\n"
        "{%- endif -%}\n"
        "{%- endif -%}\n"
        "{{ (ns.lines + [" + _expr("warnings_source") + "]) | join('\\n\\n') }}\n"
    )


# ---------------------------------------------------------------------------------------------
# The pollen forecast (concept section 22.7), where dwd.yaml has ``pollen:``
# ---------------------------------------------------------------------------------------------

POLLEN = "sensor.cave_pollen"

# The kinds the integration names, each with its word.
_POLLEN_KINDS = {
    kind: f"pollen_{kind}"
    for kind in ("hazel", "alder", "ash", "birch", "grasses", "rye", "mugwort", "ragweed")
}
# The words of the scale, by twice the level.
_POLLEN_LEVELS = {str(number): f"pollen_level_{number}" for number in range(7)}


def _pollen_head() -> str:
    """The words, a day's list (``every`` kind, or without those at 0) and what the entity
    holds. ``any_value`` is false while no chosen kind has a value for either day."""
    return (
        f"{{%- set kinds = {_words(_POLLEN_KINDS)} -%}}\n"
        f"{{%- set levels = {_words(_POLLEN_LEVELS)} -%}}\n"
        "{%- macro listed(found, every) -%}\n"
        "{%- set day = namespace(items=[]) -%}\n"
        "{%- for p in found if every or p.level is none or p.level > 0 -%}\n"
        "{%- set word = " + _expr("pollen_not_known_level") + " if p.level is none\n"
        "  else cave_word((p.level * 2) | int, levels) -%}\n"
        "{%- set day.items = day.items + [cave_word(p.kind, kinds) ~ ' ' ~ word] -%}\n"
        "{%- endfor -%}\n"
        "{%- if not day.items %}"
        "{% set day.items = [" + _expr("pollen_level_0") + "] %}{% endif -%}\n"
        "{{ day.items | join(', ') }}\n"
        "{%- endmacro -%}\n"
        f"{{%- set today = state_attr('{POLLEN}', 'today') or [] -%}}\n"
        f"{{%- set tomorrow = state_attr('{POLLEN}', 'tomorrow') or [] -%}}\n"
        f"{{%- set as_of = state_attr('{POLLEN}', 'as_of') -%}}\n"
        "{%- set both = today + tomorrow -%}\n"
        "{%- set any_value = both | rejectattr('level', 'none') | list | count > 0 -%}\n"
        "{%- set nothing = " + _expr("pollen_not_known") + " -%}\n"
        "{%- if as_of and (now().date() - as_datetime(as_of).date()).days > 2 -%}\n"
        "{%- set last = cave_date(as_datetime(as_of), 'day_month') -%}\n"
        "{%- set nothing = nothing ~ ' ' ~ " + _expr("pollen_last", date="last") + " -%}\n"
        "{%- endif -%}\n"
    )


def pollen_summary_template() -> str:
    """The start view's card: today and tomorrow by kind, without the kinds at 0. Empty, and so
    hidden, while every chosen kind is known to be 0 on both days."""
    days = _expr("pollen_summary", today="listed(today, false)", tomorrow="listed(tomorrow, false)")
    return _with_helpers(
        _pollen_head() + "{%- if not any_value -%}\n"
        "{{ nothing }}\n"
        "{%- elif both | rejectattr('level', 'eq', 0) | list -%}\n"
        "{{ " + days + " }}\n"
        "{%- endif -%}\n"
    )


def pollen_list_template() -> str:
    """The list on "More": every chosen kind for both days, the file's date, what is wrong with
    the service, and the source."""
    return _with_helpers(
        _pollen_head() + "{%- set ns = namespace(lines=[]) -%}\n"
        "{%- if as_of -%}\n"
        "{%- set ns.lines = ["
        + _expr("pollen_today", items="listed(today, true)")
        + ",\n  "
        + _expr("pollen_tomorrow", items="listed(tomorrow, true)")
        + ",\n  "
        + _expr("pollen_date", date="cave_date(as_datetime(as_of), 'day_month')")
        + "] -%}\n"
        "{%- else -%}\n"
        "{%- set ns.lines = [nothing] -%}\n"
        "{%- endif -%}\n"
        f"{{%- set service = state_attr('{POLLEN}', 'service') -%}}\n"
        "{%- if service == 'unreachable' -%}\n"
        "{%- set ns.lines = ns.lines + [" + _expr("pollen_unreachable") + "] -%}\n"
        "{%- elif service == 'changed' -%}\n"
        "{%- set ns.lines = ns.lines + [" + _expr("pollen_changed") + "] -%}\n"
        "{%- endif -%}\n"
        "{{ (ns.lines + [" + _expr("warnings_source") + "]) | join('\\n\\n') }}\n"
    )


def pollen_status() -> Card:
    """The start view's card, hidden while it has nothing to say."""
    return {
        "type": "markdown",
        "content": pollen_summary_template(),
        "show_empty": False,
        "tap_action": _navigate(MORE_PATH),
    }


def _pollen_section() -> dict[str, Any]:
    return _section(
        [
            {"type": "heading", "heading": _t("pollen_heading"), "icon": "mdi:flower-pollen"},
            {"type": "markdown", "content": pollen_list_template()},
        ]
    )


def load_pollen(path: Path) -> bool:
    """Whether a ``dwd.yaml`` that ``load_dwd`` took has ``pollen:``. Nothing of the block is
    read: the cards show what the entity holds, and the region is in no dashboard."""
    load_dwd(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return "pollen" in data


def load_dwd(path: Path) -> bool:
    """Read a ``dwd.yaml``: a home with weather warnings."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise DashboardError(f"{path}: no such file") from None
    except (OSError, UnicodeDecodeError) as err:
        raise DashboardError(f"{path}: cannot be read: {type(err).__name__}") from None
    except yaml.YAMLError:
        raise DashboardError(f"{path}: not valid YAML") from None
    if not isinstance(data, Mapping) or data.get("version") != DWD_VERSION:
        raise DashboardError(f"{path}: not a dwd.yaml of version {DWD_VERSION}")
    return True


def warnings_status(home: Home) -> Card:
    """The start view's card, hidden while it has nothing to say."""
    return {
        "type": "markdown",
        "content": warnings_summary_template(home),
        "show_empty": False,
        "tap_action": _navigate(MORE_PATH),
    }


def _warnings_section() -> dict[str, Any]:
    return _section(
        [
            {"type": "heading", "heading": _t("warnings_heading"), "icon": "mdi:alert"},
            {"type": "markdown", "content": warnings_list_template()},
        ]
    )


# ---------------------------------------------------------------------------------------------
# Cooling (concept section 14)
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class CooledRoom:
    """What the cooling card needs to know about one cooled room."""

    id: str
    name: str
    unit: str
    """The air conditioner's climate entity: when it is the source, its own reading decides."""
    care: tuple[Care, ...] = ()


@dataclass(frozen=True)
class Cooling:
    """The cooled rooms, in the order of the file."""

    rooms: tuple[CooledRoom, ...] = ()


def _parse_cooled_room(raw: Any, index: int) -> CooledRoom:
    where = f"rooms[{index}]"
    if not isinstance(raw, Mapping):
        raise DashboardError(f"{where}: expected a mapping with id, name and unit")
    room_id = raw.get("id")
    if not isinstance(room_id, str) or not ROOM_ID.fullmatch(room_id):
        raise DashboardError(f"{where}: id {room_id!r} must be a lower-case ASCII slug")
    where = f"cooled room {room_id}"
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        raise DashboardError(f"{where}: name must be a non-empty text")
    unit = _entity_id(raw.get("unit"), f"{where}, unit")
    return CooledRoom(room_id, name, unit, _parse_care(raw.get("care"), where))


def parse_cooling(data: Any) -> Cooling:
    """Read the keys the cooling card uses from a parsed ``cooling.yaml``."""
    if not isinstance(data, Mapping):
        raise DashboardError("the cooling's file must be a mapping with a `rooms` list")
    version = data.get("version", SUPPORTED_VERSION)
    if version != SUPPORTED_VERSION:
        raise DashboardError(
            f"cooling.yaml version {version!r} is not supported by this dashboard generator "
            f"(it reads version {SUPPORTED_VERSION})"
        )
    raw_rooms = data.get("rooms")
    if raw_rooms is None:
        raw_rooms = []
    if not isinstance(raw_rooms, list):
        raise DashboardError("`rooms` must be a list")
    rooms = tuple(_parse_cooled_room(raw, index) for index, raw in enumerate(raw_rooms))
    seen: set[str] = set()
    for room in rooms:
        if room.id in seen:
            raise DashboardError(f"cooled room id {room.id} is used twice")
        seen.add(room.id)
    return Cooling(rooms)


def load_cooling(path: Path) -> Cooling:
    """Read and parse a ``cooling.yaml``."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise DashboardError(f"{path}: no such file") from None
    except (OSError, UnicodeDecodeError) as err:
        raise DashboardError(f"{path}: cannot be read: {err}") from None
    except yaml.YAMLError:
        raise DashboardError(f"{path}: not valid YAML") from None
    try:
        return parse_cooling(data)
    except DashboardError as err:
        raise DashboardError(f"{path}: {err}") from None


# The entity IDs of concept section 14.5.
def cooling_entities(room: str) -> dict[str, str]:
    """A cooled room's climate, reason, problem and resume entities."""
    prefix = f"cave_cooling_{room}"
    return {
        "climate": f"climate.{prefix}",
        "reason": f"sensor.{prefix}_reason",
        "problem": f"binary_sensor.{prefix}_problem",
        "resume": f"button.{prefix}_resume",
    }


def cooling_template(room: CooledRoom) -> str:
    """The deciding temperature and its source, whether the unit cools and at which target,
    how long a change at the unit or the compressor's protection holds, and the problem with its
    messages, or that there is none. Never empty, so that the card is always shown."""
    entities = cooling_entities(room.id)
    climate, problem = json.dumps(entities["climate"]), json.dumps(entities["problem"])
    temperature_said = _raw(
        "cooling_temperature",
        temperature="{% if temperature is number %}{{ cave_number(temperature) }} °C{#\n#}"
        "{% else %}" + _raw("cooling_no_temperature") + "{% endif %}",
    )
    target = "{{ cave_number(sent) }}"
    shown = "{{ cave_number(shown) }}"
    return _with_helpers(
        "\n".join(
            [
                f"{{% set climate = {climate} -%}}",
                f"{{% set problem = {problem} -%}}",
                "{% if states(climate) in ['unknown', 'unavailable'] -%}",
                _raw("cooling_not_known"),
                "{% else -%}",
                "{% set temperature = state_attr(climate, 'current_temperature') -%}",
                "{% set source = state_attr(climate, 'source') -%}",
                # Each bullet spans several lines of the template, so that the dashboard's
                # lines stay short; "{%-" joins a line to the one before.
                temperature_said,
                f"{{%- if source == {json.dumps(room.unit)} %}}, " + _raw("cooling_own_reading"),
                "{%- elif source %}, "
                "{{ cave_stranger(state_attr(source, 'friendly_name') or source) }}",
                "{%- endif %}",
                "{% set sent = state_attr(climate, 'unit_target') -%}",
                "{% set shown = state_attr(climate, 'unit_reported_target') -%}",
                "{% if state_attr(climate, 'cooling') -%}",
                "{%- if sent is number and shown is number and shown != sent %}{#",
                "#}" + _raw("cooling_cools_at_shows", target=target, shown=shown),
                "{%- elif sent is number %}" + _raw("cooling_cools_at", target=target),
                "{%- elif shown is number and shown != sent %}{#",
                "#}" + _raw("cooling_cools_shows", shown=shown),
                "{%- else %}" + _raw("cooling_cools"),
                "{%- endif %}",
                "{% else -%}",
                _raw("cooling_does_not_cool"),
                "{% endif -%}",
                # Times as the heating gives them: ISO 8601 texts (as_datetime takes a datetime
                # and a timestamp as well).
                "{% set until = as_datetime(state_attr(climate, 'override_until'), none) -%}",
                "{% if until -%}",
                _raw("cooling_holds", time="{{ cave_date(until | as_local, 'clock') }}"),
                "{% endif -%}",
                "{% set until = as_datetime(state_attr(climate, 'protection_until'), none) -%}",
                "{% if until -%}",
                _raw("cooling_rests", time="{{ cave_date(until | as_local, 'clock') }}"),
                "{% endif %}",
                # A blank line ends the list; without it Markdown reads the problem as a
                # continuation of the last bullet.
                "{% endif %}",
                "{% if is_state(problem, 'on') -%}",
                _raw("problem"),
                "{% for message in state_attr(problem, 'messages') or [] -%}",
                "- {{ cave_stranger(message) }}",
                "{% endfor %}",
                "{% else -%}",
                _raw("no_problem"),
                "{% endif -%}",
            ]
        )
        + "\n"
    )


def _cooling_section(room: CooledRoom) -> dict[str, Any]:
    """A cooled room's card: the cooling target, the deciding temperature and the switch to
    turn the room's cooling off (the thermostat card on the room's climate entity), the reason
    and the resume button, and the rest in a template."""
    entities = cooling_entities(room.id)
    return _section(
        [
            {
                "type": "heading",
                "heading": _t("cooling_room", room=room.name),
                "icon": "mdi:snowflake",
                "badges": [_entity_badge(entities["problem"])],
            },
            {
                "type": "thermostat",
                "entity": entities["climate"],
                "features": [{"type": "climate-hvac-modes", "style": "icons"}],
            },
            {"type": "markdown", "content": cooling_template(room)},
            {
                "type": "entities",
                "show_header_toggle": False,
                "entities": [_own_name(entities["reason"]), _own_name(entities["resume"])],
            },
            *(
                card
                for care in room.care
                for card in _care_cards(*cooling_care(room.id, care.id), care, "care_hours")
            ),
        ]
    )


def markdown_text(text: str) -> str:
    """``text`` as plain Markdown text: whitespace folded, every formatting character escaped. It is
    ``markdown_own`` of the integrations' ``shown.py``, which ``tools/`` does not import; a test
    compares them (``tests/tools/templates/test_shown_rules.py``)."""
    folded = " ".join(text.split())
    return "".join(f"\\{char}" if char in _MARKDOWN_SPECIAL else char for char in folded)


# The words of a thermostat's status, the problem sensor's attribute `thermostats`.
_THERMOSTAT_WORDS = {
    status: f"thermostat_{status}"
    for status in (
        "ok",
        "pending",
        "unresponsive",
        "blocked",
        "held",
        "unavailable",
        "missing",
    )
}


def problem_template(rooms: Sequence[Room]) -> str:
    """The template that lists the rooms that need attention, with their two attributes.

    A room whose problem sensor is off is left out, so with twenty rooms the person reads the
    one that matters. Names are Jinja string literals, escaped where they are printed.
    """
    lines = ["{% set rooms = ["]
    for room in rooms:
        entity = json.dumps(f"binary_sensor.cave_{room.id}_problem")
        name = json.dumps(room.name, ensure_ascii=False)
        lines.append(f"  [{entity}, {name}],")
    lines += [
        "] -%}",
        "{% set words = " + _words(_THERMOSTAT_WORDS) + " -%}",
        "{% set ns = namespace(shown=0) -%}",
        "{% for entity, name in rooms -%}",
        "{% set s = states(entity) -%}",
        "{% if s != 'off' -%}",
        "{% set ns.shown = ns.shown + 1 -%}",
        "{% if s == 'on' -%}",
        _raw("problem_room", room="{{ cave_name(name) }}"),
        "{% for message in state_attr(entity, 'messages') or [] -%}",
        "- {{ cave_stranger(message) }}",
        "{% endfor -%}",
        "{% for thermostat, status in (state_attr(entity, 'thermostats') or {}).items() -%}",
        "- {{ cave_name(thermostat) }}: {{ cave_word(status, words) }}",
        "{% endfor -%}",
        "{% else -%}",
        _raw(
            "room_line",
            room="{{ cave_name(name) }}",
            what="{{ cave_word(s, " + _words(_NO_VALUE) + ") }}",
        ),
        "{% endif -%}",
        # A blank line ends the room's list; without it Markdown reads the next room's name as
        # a continuation of the last bullet.
        '{{ "\\n" }}{% endif -%}',
        "{% endfor -%}",
        "{% if ns.shown == 0 -%}",
        _raw("all_rooms_ok"),
        "{% endif -%}",
    ]
    return _with_helpers("\n".join(lines) + "\n")


def _maintenance_view(home: Home, batteries: bool = False) -> dict[str, Any]:
    problems: list[Card] = [
        {
            "type": "heading",
            "heading": _t("rooms_needing_attention"),
            "icon": "mdi:alert-circle",
        },
    ]
    if home.rooms:
        problems.append(
            {
                "type": "markdown",
                "content": problem_template(home.rooms),
                "entity_id": [f"binary_sensor.cave_{room.id}_problem" for room in home.rooms],
            }
        )
    elif home.watched_rooms:
        problems.append({"type": "markdown", "content": _as_is(_t("no_room_with_thermostat"))})
    else:
        problems.append({"type": "markdown", "content": _as_is(_t("no_rooms"))})
    sections = [
        _section(
            [
                {"type": "heading", "heading": _t("batteries"), "icon": "mdi:battery-heart"},
                {"type": "markdown", "content": battery_template()},
                *(
                    _cards(
                        "batteries",
                        lambda: [{"type": "markdown", "content": battery_outlook_template()}],
                    )
                    if batteries
                    else []
                ),
            ]
        ),
        _section(
            [
                {
                    "type": "heading",
                    "heading": _t("unavailable_devices"),
                    "icon": "mdi:lan-disconnect",
                },
                {"type": "markdown", "content": unavailable_template()},
            ]
        ),
        _section(problems),
    ]
    if home.rooms:
        sections.append(_link_losses_section(home.rooms))
    if radiators := _radiator_rooms(home):
        sections.append(_radiators_section(radiators))
    return {
        "title": _t("title_maintenance"),
        "path": "maintenance",
        "icon": "mdi:wrench",
        "type": "sections",
        "sections": sections,
    }


def link_losses_sensor(room: Room) -> str:
    """The room's ``sensor.cave_<room>_link_losses`` (work package 49)."""
    return f"sensor.cave_{room.id}_link_losses"


def _link_losses_section(rooms: Sequence[Room]) -> dict[str, Any]:
    """How often each room's thermostats lost their link in the last 7 days; a tap shows the
    30 days, the hub's losses, the minutes and the last loss."""
    return _section(
        [
            {
                "type": "heading",
                "heading": _t("link_losses"),
                "icon": "mdi:lan-disconnect",
            },
            {
                "type": "entities",
                "entities": [
                    {"entity": link_losses_sensor(room), "name": room.name} for room in rooms
                ],
            },
        ]
    )


# ---------------------------------------------------------------------------------------------
# The costs view (concept section 15.8), from the applied costs.yaml
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class CostRadiator:
    """What the costs view needs to know about a radiator."""

    id: str
    name: str
    room: str
    exchanges: tuple[tuple[str, str], ...] = ()
    """``(date, serial of the new allocator)``, in the order of the file."""


@dataclass(frozen=True)
class Costs:
    """What the costs view needs to know about the cost configuration."""

    radiators: tuple[CostRadiator, ...]
    rooms: tuple[tuple[str, str], ...]
    """``(id, name)`` of every room with a radiator or declared in costs.yaml."""
    advance: bool = False
    cooling: tuple[str, ...] = ()
    """The rooms whose cooling is costed (``cooling.rooms``), in the order of the file."""
    devices: tuple[tuple[str, str], ...] = ()
    """``(id, name)`` of the measured devices (``electricity.devices``), in the order of the
    file."""
    changes: bool = False
    """Whether the file has ``changes``: the section "What did it bring?" (work package 89)."""


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def parse_costs(data: Any, home: Home) -> Costs:
    """Read the keys the costs view uses from a parsed ``costs.yaml``."""
    if not isinstance(data, Mapping):
        raise DashboardError("the cost configuration must be a mapping with a `radiators` list")
    version = data.get("version", SUPPORTED_VERSION)
    if version != SUPPORTED_VERSION:
        raise DashboardError(
            f"costs.yaml version {version!r} is not supported by this dashboard generator "
            f"(it reads version {SUPPORTED_VERSION})"
        )
    raw = data.get("radiators")
    if not isinstance(raw, list) or not raw:
        raise DashboardError("the cost configuration has no `radiators` list")
    names = {room.id: room.name for room in home.rooms}
    for room in data.get("rooms") or []:
        if isinstance(room, Mapping) and isinstance(room.get("id"), str):
            names.setdefault(room["id"], _text(room.get("name")) or room["id"])
    radiators: list[CostRadiator] = []
    for index, item in enumerate(raw):
        if not isinstance(item, Mapping):
            raise DashboardError(f"radiators[{index}]: expected a mapping with id and room")
        radiator_id, room = item.get("id"), item.get("room")
        if not isinstance(radiator_id, str) or not COST_ID.fullmatch(radiator_id):
            raise DashboardError(f"radiators[{index}]: id {radiator_id!r} must be a slug")
        if not isinstance(room, str) or not COST_ID.fullmatch(room):
            raise DashboardError(f"radiator {radiator_id}: room {room!r} must be a slug")
        exchanges = tuple(
            (_text(exchange.get("date")), _text(exchange.get("serial")))
            for exchange in item.get("exchanges") or []
            if isinstance(exchange, Mapping)
        )
        name = _text(item.get("name")) or radiator_id
        radiators.append(CostRadiator(radiator_id, name, room, exchanges))
        names.setdefault(room, room)
    used = [room for room in names if room in {r.room for r in radiators}]
    declared = [
        room["id"]
        for room in data.get("rooms") or []
        if isinstance(room, Mapping) and room.get("id") in names and room["id"] not in used
    ]
    order = [room.id for room in home.rooms if room.id in used] + [
        room for room in used + declared if room not in [r.id for r in home.rooms]
    ]
    rooms = tuple((room, names[room]) for room in dict.fromkeys(order))
    return Costs(
        tuple(radiators),
        rooms,
        data.get("advance_payment") is not None,
        _costed_rooms(data),
        _measured_devices(data),
        bool(data.get("changes")),
    )


def _measured_devices(data: Mapping[str, Any]) -> tuple[tuple[str, str], ...]:
    electricity = data.get("electricity")
    if electricity is None:
        return ()
    if not isinstance(electricity, Mapping) or not isinstance(electricity.get("devices"), list):
        raise DashboardError("electricity: expected a mapping with a `devices` list")
    found: dict[str, str] = {}
    for index, item in enumerate(electricity["devices"]):
        device = item.get("id") if isinstance(item, Mapping) else None
        if not isinstance(device, str) or not COST_ID.fullmatch(device):
            raise DashboardError(f"electricity.devices[{index}]: id {device!r} must be a slug")
        found[device] = _text(item.get("name")) or device
    return tuple(found.items())


def _costed_rooms(data: Mapping[str, Any]) -> tuple[str, ...]:
    cooling = data.get("cooling")
    if cooling is None:
        return ()
    if not isinstance(cooling, Mapping) or not isinstance(cooling.get("rooms"), list):
        raise DashboardError("cooling: expected a mapping with a `rooms` list")
    found: list[str] = []
    for index, item in enumerate(cooling["rooms"]):
        room = item.get("room") if isinstance(item, Mapping) else None
        if not isinstance(room, str) or not COST_ID.fullmatch(room):
            raise DashboardError(f"cooling.rooms[{index}]: room {room!r} must be a slug")
        found.append(room)
    return tuple(dict.fromkeys(found))


def load_costs(path: Path, home: Home) -> Costs:
    """Read and parse a ``costs.yaml``."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise DashboardError(f"{path}: no such file") from None
    except (OSError, UnicodeDecodeError) as err:
        raise DashboardError(f"{path}: cannot be read: {err}") from None
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as err:
        raise DashboardError(f"{path}: not valid YAML: {err}") from None
    try:
        return parse_costs(data, home)
    except DashboardError as err:
        raise DashboardError(f"{path}: {err}") from None


def _jinja_rows(rows: Sequence[tuple[str, str]]) -> str:
    """A Jinja list of ``[id, name]`` pairs, one per line. The names are as the file has them,
    white space folded; what prints them escapes them for its place."""
    items = ",\n".join(
        f"  [{json.dumps(key)}, {json.dumps(' '.join(name.split()), ensure_ascii=False)}]"
        for key, name in rows
    )
    return f"[\n{items}\n]"


# The markdown card renders every line break (`breaks`), and a table row must be one line. So a
# line that would be too long continues on the next one inside a Jinja comment, `{#` at the end
# and `#}` at the start, which renders as nothing; the markdown card renders every content as a
# template.
FORM_TEXT = "@~form_text@\n"

# The words of a figure's `kind` (rule K2).
_KINDS = {
    "billed": "kind_billed",
    "read": "kind_read",
    "provisional": "kind_provisional",
    "estimated": "kind_estimated",
    "rough": "kind_rough",
    "unverified": "kind_unverified",
    "not priced": "kind_not_priced",
}

READINGS_TEMPLATE = """\
{% set rows = @ROWS@ %}
| @head_radiator@ | @head_last_reading@ | @head_read_on@ | @head_units_this_period@ |
|:--|--:|:--|--:|
{% for id, name in rows -%}
{% set s = 'sensor.cave_costs_' ~ id ~ '_reading' -%}
{% set u = state_attr(s, 'units_this_period') -%}
| {{ cave_name(name) }} | {{ cave_number(states(s)) }} | {#
#}{{ cave_date((state_attr(s, 'time') or '-')[:16] | replace('T', ' ')) }} | {#
#}{{ cave_number(u) if u is not none else '-' }} |
{% endfor %}
{% for id, name in rows -%}
{% set s = 'sensor.cave_costs_' ~ id ~ '_reading' -%}
{% if state_attr(s, 'held') %}
@HELD@
{% endif -%}
{% if state_attr(s, 'reference_value_needed') %}
@REFERENCE@
{% endif -%}
{% if (state_attr(s, 'age_days') or 0) > 31 %}
@AGE@
{% endif -%}
{% endfor %}
"""

UNITS_TEMPLATE = """\
{% set scopes = @SCOPES@ %}
{% set home = 'sensor.cave_costs_home_units_last_month' -%}
{% if state_attr(home, 'period') %}{#
#}@INTRO@{% else %}{#
#}@~units_intro_none@{% endif %}

| @head_room@ | @head_units@ | @head_share@ | @head_month_before@ | @head_change@ |
|:--|--:|--:|--:|--:|
{% for id, name in scopes -%}
{% set s = 'sensor.cave_costs_' ~ id ~ '_units_last_month' -%}
{% set share, before = state_attr(s, 'share_percent'), state_attr(s, 'previous_month') -%}
{% set c = state_attr(s, 'change_percent') -%}
| {{ cave_name(name) }} | {{ cave_number(states(s)) }} | {#
#}{{ (cave_number(share) ~ ' %') if share is not none else '-' }} | {#
#}{{ cave_number(before) if before is not none else '-' }} | {#
#}{{ (cave_number(c) ~ ' %') if c is not none else '-' }} |
{% endfor %}
{% if state_attr(home, 'basis') == 'raw' %}
{{ cave_sentence(state_attr(home, 'note')) }}
{% endif %}
"""

EUROS_TEMPLATE = """\
{% set kinds = @KINDS@ -%}
{% set scopes = @SCOPES@ %}
| | @head_last_month@ | @head_this_period@ | @head_previous_period@ |
|:--|--:|--:|--:|
{% for id, name in scopes -%}
| {{ cave_name(name) }} |
{%- for period in ['last_month', 'this_period', 'previous_period'] %} {#
#}{% set s = 'sensor.cave_costs_' ~ id ~ '_cost_' ~ period -%}
{% set kind = state_attr(s, 'kind') -%}
{{ (cave_number('%.2f' | format(states(s) | float)) ~ ' € ' ~ cave_word(kind, kinds))
  if is_number(states(s)) else (cave_word(kind, kinds) if kind else '-') }} |
{%- endfor %}
{% endfor -%}
{% set periods = ['last_month', 'this_period', 'previous_period'] -%}
{% set home = 'sensor.cave_costs_home_cost_' -%}
{% set ns = namespace(base=false) -%}
{% for period in periods -%}
{% set b = state_attr(home ~ period, 'base_share_euros') -%}
{% if b is not none %}{% set ns.base = true %}{% endif -%}
{% endfor -%}
{% if ns.base -%}
| @base_share_flat_only@ |
{%- for period in periods %} {#
#}{% set b = state_attr(home ~ period, 'base_share_euros') -%}
{{ (cave_number('%.2f' | format(b | float)) ~ ' €') if b is not none else '-' }} |
{%- endfor %}
{% endif %}

{% set titles = @TITLES@ -%}
{% for period in periods -%}
{% set parts = state_attr(home ~ period, 'parts') or [] -%}
{% if parts and is_number(states(home ~ period)) -%}
{{ cave_word(period, titles) }} {% for p in parts -%}
{{ cave_number('%.2f' | format(p.euros | float)) }} € {{ cave_word(p.kind, kinds) }} {#
#}({{ cave_sentence(p.source) }}){#
#}{{ '; ' if not loop.last else '.' }}
{%- endfor %}
{% endif -%}
{% endfor %}
{% set notes = namespace(seen=[]) -%}
{% for period in periods -%}
{% set s = 'sensor.cave_costs_home_cost_' ~ period -%}
{% if state_attr(s, 'note') and state_attr(s, 'note') not in notes.seen -%}
{% set notes.seen = notes.seen + [state_attr(s, 'note')] %}
*{{ cave_sentence(state_attr(s, 'note')) }}*
{% endif -%}
{% endfor %}
@~legend_billed_read@
@legend_provisional@
@legend_rough@
@legend_not_priced@
"""

# What did it bring? (work package 89): a paragraph per change, newest first. The sentences are the
# integration's, in the message language; names and the owner's words are escaped.
CHANGES_TEMPLATE = """\
{% set s = 'sensor.cave_costs_changes' -%}
{% for change in state_attr(s, 'changes') or [] -%}
**{{ cave_date(change.date) }}: {{ cave_name(change.what | join('; ')) }}**

{% for line in change.lines %}{{ cave_sentence(line) }} {% endfor %}

{% for line in change.details -%}
- {{ cave_sentence(line) }}
{% endfor %}
{% else -%}
@no_changes@
{%- endfor %}
"""


def changes_template() -> str:
    """The owner's changes and what they brought."""
    return _fill(CHANGES_TEMPLATE)


WEEKS_TEMPLATE = """\
{% set s = 'sensor.cave_costs_week_comparison' -%}
{% if state_attr(s, 'week_a') and state_attr(s, 'week_b') -%}
{% set a, b = state_attr(s, 'units_a'), state_attr(s, 'units_b') -%}
@WEEK_A@
@WEEK_B@
{% if is_number(states(s)) %}@B_AGAINST_A@{% endif %}
{% for letter in ['a', 'b'] -%}
{% set dd = state_attr(s, 'degree_days_' ~ letter) -%}
{% if dd is not none %}
{% if letter == 'a' %}{#
#}@DEGREE_DAYS_A@{% else %}{#
#}@DEGREE_DAYS_B@{% endif %}
{% endif -%}
{% endfor %}
{% for key in ['missing_a', 'missing_b'] -%}
{% if state_attr(s, key) %}
{% if key == 'missing_a' %}{#
#}@MISSING_A@{% else %}{#
#}@MISSING_B@{% endif %}
{% endif -%}
{% endfor %}
{{ cave_sentence(state_attr(s, 'note')) }}
{%- else -%}
@~week_choose@
{%- endif %}
"""

BILLS_TEMPLATE = """\
{% set s = 'sensor.cave_costs_bill_check' -%}
{% set bills = state_attr(s, 'bills') or [] -%}
{% if not bills %}@no_bill@{% endif %}
{% for bill in bills -%}
{% set readings = (cave_number(bill.from_readings) ~ ' €') if bill.from_readings
  else (cave_sentence(bill.note) if bill.note else @=not_known@) -%}
{% if bill.difference and bill.difference != '0.00' %}{#
#}@BILL_DIFFERENCE@{#
#}{% else %}@BILL@{% endif %}
{% for line in bill.allocators -%}
{% set read = cave_number(line.read) if line.read is not none
  else (cave_sentence(line.note) if line.note else '-') -%}
{% if line.counts %}{#
#}@DIFFERS@{% else %}{#
#}@ALLOCATOR@{% endif %}
{% endfor %}
{% endfor %}
{% set months = state_attr('sensor.cave_costs_monthly_information', 'months') or [] -%}
{% if months %}
@monthly_information@

| @head_month@ | @head_provider@ | @head_radiators_rated@ | @head_difference@ |
|:--|--:|--:|--:|
{% for m in months -%}
{% set rated, difference = m.radiators_rated_units, m.difference -%}
| {{ cave_date(m.month) }} | {#
#}{{ (@MONTH_UNITS@) if m.units is not none else (cave_number(m.kwh) ~ ' kWh') }} | {#
#}{{ cave_number(rated) if rated is not none else '-' }} | {#
#}{{ cave_number(difference) if difference is not none else '-' }} |
{% endfor %}
{% endif %}
"""


ESTIMATE_TEMPLATE = """\
{% set kinds = @KINDS@ -%}
{% set scopes = @SCOPES@ %}
| | @head_today@ | @head_yesterday@ | @head_this_week@ | @head_last_week@ |
|:--|--:|--:|--:|--:|
{% for id, name in scopes -%}
| {{ cave_name(name) }} |
{%- for period in ['today', 'yesterday', 'this_week', 'last_week'] %} {#
#}{% set u = 'sensor.cave_costs_' ~ id ~ '_units_' ~ period -%}
{% set c = 'sensor.cave_costs_' ~ id ~ '_cost_' ~ period -%}
{{ (@UNITS@) if is_number(states(u)) else '-' }}{#
#}{{ (', ' ~ cave_number('%.2f' | format(states(c) | float)) ~ ' € '
    ~ cave_word(state_attr(c, 'kind'), kinds))
  if is_number(states(c)) else '' }} |
{%- endfor %}
{% endfor %}
{% set today = 'sensor.cave_costs_home_units_today' -%}
{% set days = state_attr(today, 'days') or [] -%}
{% if days %}
@flat_day_by_day@ {% for d in days[:7] -%}
{{ cave_date(d.day[5:]) }}: {#
#}{{ cave_number(d.units) if d.units is not none else '-' }}{{ '; ' if not loop.last else '.' }}
{%- endfor %}
{% endif %}
{% set missing = state_attr('sensor.cave_costs_home_units_yesterday', 'missing') or [] -%}
{% if missing %}
@NOT_ESTIMATED@
{% endif %}
{% for how in state_attr('sensor.cave_costs_home_units_this_week', 'how') or [] -%}
- {{ cave_sentence(@HOW@) }}.
{% endfor %}
*{{ cave_sentence(state_attr('sensor.cave_costs_home_units_yesterday', 'note') or '') }}*
"""

CALCULATOR_TEXT = "@~calculator_text@\n"

CALCULATOR_TEMPLATE = """\
{% set kinds = @KINDS@ -%}
{% set changes = @CHANGES@ -%}
{% set units = @UNITS_OF_CHANGE@ -%}
{% set bases = @BASES@ -%}
{% set names = @NAMES@ -%}
{% set s = 'sensor.cave_costs_calculator' -%}
{% set status = state_attr(s, 'status') -%}
{% if status == 'answered' -%}
{% set r, p = state_attr(s, 'units_range'), state_attr(s, 'percent_range') -%}
{% set rooms = @=calculator_all_rooms@ if state_attr(s, 'room') == 'all'
  else @ONE_ROOM@ -%}
{% set period = @PERIOD@ -%}
@HEADING@
{% set basis = cave_word(state_attr(s, 'basis'), bases) -%}
{% if p %}@RESULT_PERCENT@{% else %}{#
#}@RESULT@{% endif %}
{% set e = state_attr(s, 'euros_range') -%}
{% if state_attr(s, 'euros') is not none -%}
@EUROS@
{% else -%}
@NO_EUROS@
{% endif %}
@calculator_range@
{% for c in state_attr(s, 'caveats') or [] -%}
- {{ cave_sentence(c) }}
{% endfor %}
{% elif status == 'refused' -%}
{% set cooling = state_attr(s, 'change') == 'cooling_target' -%}
{% if cooling %}@calculator_no_answer_counter@{% else %}{#
#}@calculator_no_answer_readings@{% endif %}
{% for m in state_attr(s, 'missing') or [] -%}
- {{ cave_sentence(m) }}
{% endfor %}
{% else -%}
@calculator_none@
{% endif %}
"""


COOLING_PERIODS = (
    ("today", "head_today"),
    ("yesterday", "head_yesterday"),
    ("this_month", "head_this_month"),
    ("last_month", "head_last_month"),
    ("this_year", "head_this_year"),
    ("last_year", "head_last_year"),
)

COOLING_COSTS_TEMPLATE = """\
{% set scopes = @SCOPES@ %}
| | @head_today@ | @head_yesterday@ | @head_this_month@ | @head_last_month@ | {#
#}@head_this_year@ | @head_last_year@ |
|:--|--:|--:|--:|--:|--:|--:|
{% for id, name in scopes -%}
| {{ cave_name(name) }} |
{%- for period in @PERIODS@ %} {#
#}{% set s = 'sensor.cave_costs_' ~ id ~ '_cooling_' ~ period -%}
{{ (cave_number(states(s)) ~ ' kWh') if is_number(states(s)) else '-' }}{#
#}{% set euros = state_attr(s, 'euros') -%}
{{ (', ' ~ cave_number('%.2f' | format(euros)) ~ ' €') if euros is not none else '' }} |
{%- endfor %}
{% endfor %}
{% set s = 'sensor.cave_costs_home_cooling_this_year' -%}
{% set held = state_attr(s, 'held') or [] -%}
{% if held %}
@HELD@
{% endif -%}
{% if state_attr(s, 'not_priced') %}
@NO_EUROS@
{% endif %}
*{{ cave_sentence(state_attr(s, 'note') or '') }}*
"""


# The devices dearest first, by this year: by euros where every one has them, else by kWh.
ELECTRICITY_TEMPLATE = """\
{% set titles = @TITLES@ -%}
{% set devices = @DEVICES@ %}
{% set ns = namespace(rows=[], euros=true) -%}
{% for id, name in devices -%}
{% set s = 'sensor.cave_costs_' ~ id ~ '_electricity_this_year' -%}
{% set e = state_attr(s, 'euros') -%}
{% if e is none and is_number(states(s)) %}{% set ns.euros = false %}{% endif -%}
{% set ns.rows = ns.rows + [[id, name, e if e is not none else 0, states(s) | float(0)]] -%}
{% endfor -%}
{% set ordered = ns.rows | sort(attribute='2' if ns.euros else '3', reverse=true) -%}
{% set scopes = ordered + [['home', @=measured_devices@]] %}
{% for periods in [
  @EARLIER@,
  @LATER@] %}
<table width="100%">
<tr>{% for period in periods %}{#
#}<th width="33%" align="right">{{ cave_word(period, titles) }}</th>{% endfor %}</tr>
{%- for row in scopes %}
<tr><th colspan="3" align="left">{{ cave_escaped(row[1] | e) }}</th></tr>
<tr>{% for period in periods %}{#
#}{% set s = 'sensor.cave_costs_' ~ row[0] ~ '_electricity_' ~ period -%}
<td align="right">{{ (cave_number(states(s)) ~ '\u00a0kWh') if is_number(states(s)) else '-' }}{#
#}{% set euros = state_attr(s, 'euros') -%}
{{ ('<br>' ~ cave_number('%.2f' | format(euros)) ~ '\u00a0€') if euros is not none else '' }}{#
#}</td>{% endfor %}</tr>
{%- endfor %}
</table>

{% endfor %}
{% set s = 'sensor.cave_costs_home_electricity_this_year' -%}
{% set held = state_attr(s, 'held') or [] -%}
{% if held %}
@HELD@
{% endif -%}
{% if state_attr(s, 'not_priced') %}
@NO_EUROS@
{% endif %}
@~electricity_footer@
*{{ cave_sentence(state_attr(s, 'note') or '') }}*
"""


def readings_template(rows: str) -> str:
    """The allocators' last readings and what is wrong with them."""
    name = "{{ cave_name(name) }}"
    return _fill(
        READINGS_TEMPLATE,
        ROWS=rows,
        HELD=_raw(
            "reading_held",
            wrap=True,
            name=name,
            value="{{ cave_number(state_attr(s, 'held')) }}",
        ),
        REFERENCE=_raw(
            "reading_reference",
            wrap=True,
            name=name,
            days="{{ cave_date(state_attr(s, 'reference_value_needed') | join(', ')) }}",
        ),
        AGE=_raw("reading_age", name=name, days="{{ cave_number(state_attr(s, 'age_days')) }}"),
    )


def _period(expression: str) -> str:
    """A period as an integration gives it ("2029-01-01 to 2029-12-31"), printed."""
    helper = "cave_name" if _LANGUAGE.get() == texts.ENGLISH else "cave_date"
    return f"{{{{ {helper}({expression}) }}}}"


def units_template(scopes: str) -> str:
    """The units of last month."""
    return _fill(
        UNITS_TEMPLATE,
        SCOPES=scopes,
        INTRO=_raw("units_intro", wrap=True, period=_period("state_attr(home, 'period')")),
    )


def euros_template(scopes: str) -> str:
    """What each room costs."""
    titles = {
        "last_month": "flat_last_month",
        "this_period": "flat_this_period",
        "previous_period": "flat_previous_period",
    }
    return _fill(EUROS_TEMPLATE, KINDS=_words(_KINDS), SCOPES=scopes, TITLES=_words(titles))


def weeks_template() -> str:
    """The comparison of two weeks."""

    def week(letter: str) -> str:
        return _raw(
            f"week_{letter}",
            day=f"{{{{ cave_date(state_attr(s, 'week_{letter}')) }}}}",
            units=f"{{{{ cave_number({letter}) if {letter} is not none else '-' }}}}",
            # The German line with its values is longer than a line of the file may be.
            wrap=_LANGUAGE.get() != texts.ENGLISH,
        )

    def missing(letter: str) -> str:
        names = f"{{{{ cave_name(state_attr(s, 'missing_{letter}') | join(', ')) }}}}"
        return _raw(f"week_{letter}_missing", wrap=True, names=names)

    return _fill(
        WEEKS_TEMPLATE,
        WEEK_A=week("a"),
        WEEK_B=week("b"),
        B_AGAINST_A=_raw("week_b_against_a", percent="{{ cave_number(states(s)) }}"),
        MISSING_A=missing("a"),
        MISSING_B=missing("b"),
        DEGREE_DAYS_A=_raw("week_a_degree_days", degree_days="{{ cave_number(dd) }}"),
        DEGREE_DAYS_B=_raw("week_b_degree_days", degree_days="{{ cave_number(dd) }}"),
    )


def bills_template() -> str:
    """The bills beside the readings, and the monthly information."""
    period = _period("bill.period")
    total = "{{ cave_number(bill.heating_total) }}"
    readings = "{{ readings }}"
    line = {
        "radiator": "{{ cave_name(line.radiator) }}",
        "serial": "{{ cave_name(line.serial) }}",
        "billed": "{{ cave_number(line.billed) }}",
        "read": "{{ read }}",
    }
    return _fill(
        BILLS_TEMPLATE,
        BILL_DIFFERENCE=_raw(
            "bill_line_difference",
            wrap=True,
            period=period,
            total=total,
            readings=readings,
            difference="{{ cave_number(bill.difference) }}",
        ),
        BILL=_raw("bill_line", wrap=True, period=period, total=total, readings=readings),
        DIFFERS=_raw("allocator_line_differs", wrap=True, **line),
        ALLOCATOR=_raw("allocator_line", wrap=True, **line),
        MONTH_UNITS=_expr("number_of_units", number="cave_number(m.units)"),
    )


def estimate_template(scopes: str) -> str:
    """The estimate of days and weeks."""
    return _fill(
        ESTIMATE_TEMPLATE,
        KINDS=_words(_KINDS),
        SCOPES=scopes,
        UNITS=_expr("number_of_units", number="cave_number(states(u))"),
        NOT_ESTIMATED=_raw("not_estimated", what="{{ cave_sentence(missing | join('; ')) }}"),
        # A capital first letter and nothing else: a German sentence keeps its nouns, also while
        # an English dashboard still shows it after the setting changed.
        HOW="(how[:1] | upper) ~ how[1:]",
    )


_CHANGES = {
    change: f"change_{change}"
    for change in (
        "comfort_temperature",
        "eco_temperature",
        "away_temperature",
        "comfort_hours",
        "away_days",
        "cooling_target",
    )
}
_UNITS_OF_CHANGE = {"K": "unit_kelvin", "h a day": "unit_hours_a_day", "days": "unit_days"}
_BASES = {"kWh": "units_kwh", "raw": "units_raw", "rated": "units_rated"}


def calculator_template(rooms: Sequence[tuple[str, str]] = ()) -> str:
    """The calculator's answer; ``rooms`` is ``(id, name)``, a room without a name is shown by
    its ID."""
    names = ",\n  ".join(
        f"{json.dumps(room_id)}: {json.dumps(name, ensure_ascii=False)}"
        for room_id, name in dict(rooms).items()
        if name != room_id
    )
    result = {
        "units": "{{ cave_number(state_attr(s, 'units')) }}",
        "basis": "{{ basis }}",
        "low": "{{ cave_number(r[0]) }}",
        "high": "{{ cave_number(r[1]) }}",
        "read": "{{ cave_number(state_attr(s, 'read_units')) }}",
    }
    start, end = (f"cave_date(state_attr(s, 'period')[{index}])" for index in (0, 1))
    return _fill(
        CALCULATOR_TEMPLATE,
        KINDS=_words(_KINDS),
        CHANGES=_words(_CHANGES),
        UNITS_OF_CHANGE=_words(_UNITS_OF_CHANGE),
        BASES=_words(_BASES),
        NAMES=f"{{{names}}}",
        ONE_ROOM=_expr(
            "calculator_one_room",
            room="cave_name(names.get(state_attr(s, 'room'), state_attr(s, 'room')))",
        ),
        PERIOD=_expr("period_from_to", start=start, end=end),
        HEADING=_raw(
            "calculator_change",
            change="{{ cave_word(state_attr(s, 'change'), changes) }}",
            amount="{{ cave_number(state_attr(s, 'amount')) }}",
            unit="{#\n#}{{ cave_word(state_attr(s, 'unit_of_change'), units) }}",
            rooms="{{ rooms }}",
            period="{#\n#}{{ period }}",
        ),
        RESULT_PERCENT=_raw(
            "calculator_result_percent",
            wrap=True,
            percent="{{ cave_number(states(s)) }}",
            low_percent="{{ cave_number(p[0]) }}",
            high_percent="{{ cave_number(p[1]) }}",
            **result,
        ),
        RESULT=_raw("calculator_result", wrap=True, **result),
        EUROS=_raw(
            "calculator_euros",
            wrap=True,
            euros="{{ cave_number('%.2f' | format(state_attr(s, 'euros') | float)) }}",
            kind="{{ cave_word(state_attr(s, 'euros_kind'), kinds) }}",
            low="{{ cave_number('%.2f' | format(e[0] | float)) }}",
            high="{{ cave_number('%.2f' | format(e[1] | float)) }}",
        ),
        NO_EUROS=_raw(
            "no_euros",
            why="{#\n#}{{ cave_sentence(state_attr(s, 'not_priced'))\n"
            "  if state_attr(s, 'not_priced')\n"
            "  else " + _expr("kind_not_priced") + " }}",
        ),
    )


def _no_euros() -> str:
    return _raw("no_euros", why="{{ cave_sentence(state_attr(s, 'not_priced')) }}")


def cooling_costs_template(scopes: str) -> str:
    """The cooling's electricity per period."""
    return _fill(
        COOLING_COSTS_TEMPLATE,
        SCOPES=scopes,
        PERIODS=json.dumps([period for period, _key in COOLING_PERIODS]),
        HELD=_raw("held_hours", hours="{{ cave_date(held | join(', ')) }}"),
        NO_EUROS=_no_euros(),
    )


def electricity_template(devices: str) -> str:
    """What each measured device used and cost, a table of three periods, and another."""
    half = len(COOLING_PERIODS) // 2
    earlier, later = (
        json.dumps([period for period, _key in periods])
        for periods in (COOLING_PERIODS[:half], COOLING_PERIODS[half:])
    )
    hours = (
        "{% for hour in held %}{% set t = as_datetime(hour) %}{#\n"
        "#}{{ cave_date(t, 'long') }}{{ '; ' if not loop.last else '.' }}{% endfor %}"
    )
    return _fill(
        ELECTRICITY_TEMPLATE,
        TITLES=_words(dict(COOLING_PERIODS)),
        DEVICES=devices,
        EARLIER=earlier,
        LATER=later,
        HELD=_raw("held_hours_listed", hours="{#\n#}" + hours),
        NO_EUROS=_no_euros(),
    )


def _exchanges_text(costs: Costs) -> str:
    lines = [
        "- "
        + _raw(
            "exchange_line",
            radiator=_as_is(markdown_text(radiator.name)),
            serial=_as_is(markdown_text(serial)),
            day=_as_is(markdown_text(day)),
        )
        for radiator in costs.radiators
        for day, serial in radiator.exchanges
    ]
    if not lines:
        return _raw("no_exchanges") + "\n"
    return "\n".join(lines) + "\n"


CALCULATOR_COOLING_TEXT = "@~calculator_cooling_text@\n"


def _cooling_costs_section(cooled: Sequence[tuple[str, str]]) -> dict[str, Any]:
    """The cooling's electricity (rule K8): kWh per period, euros where a price is configured,
    and the energy per day from the integration's own statistic."""
    scopes = _jinja_rows([("home", _t("flat")), *cooled])
    return _section(
        [
            {"type": "heading", "heading": _t("cooling_electricity"), "icon": "mdi:snowflake"},
            {
                "type": "markdown",
                "content": cooling_costs_template(scopes),
                "entity_id": [
                    f"sensor.cave_costs_{scope}_cooling_{period}"
                    for scope in ["home", *(room for room, _name in cooled)]
                    for period, _title in COOLING_PERIODS
                ],
            },
            {
                "type": "statistics-graph",
                "title": _t("cooling_per_day"),
                "entities": [f"cave_costs:{room}_cooling_energy" for room, _name in cooled],
                "period": "day",
                "stat_types": ["change"],
                "chart_type": "bar",
                "days_to_show": 31,
            },
        ]
    )


def _electricity_section(devices: Sequence[tuple[str, str]]) -> dict[str, Any]:
    """What each measured device used and cost (rules K12 to K16): a line per device, dearest
    first, and their sum, for the cooling's periods."""
    # A device's name has a row of its own above its figures, and three periods make a table: so
    # the tables fit a phone's width whatever the devices are called.
    return _section(
        [
            {"type": "heading", "heading": _t("electricity"), "icon": "mdi:flash"},
            {
                "type": "markdown",
                "content": electricity_template(_jinja_rows(devices)),
                "entity_id": [
                    f"sensor.cave_costs_{scope}_electricity_{period}"
                    for scope in ["home", *(device for device, _name in devices)]
                    for period, _title in COOLING_PERIODS
                ],
            },
        ]
    )


def _costs_view(costs: Costs, cooling: Cooling | None = None) -> dict[str, Any]:
    radiator_rows = _jinja_rows([(r.id, r.name) for r in costs.radiators])
    cooled_names = {room.id: room.name for room in (cooling.rooms if cooling else ())}
    cooled = [(room, cooled_names[room]) for room in costs.cooling if room in cooled_names]
    scopes = _jinja_rows([("home", _t("flat")), *costs.rooms])
    form = _section(
        [
            {
                "type": "heading",
                "heading": _t("enter_reading"),
                "icon": "mdi:counter",
                "badges": [_entity_badge("binary_sensor.cave_costs_problem")],
            },
            {"type": "markdown", "content": _fill(FORM_TEXT)},
            {
                "type": "entities",
                "show_header_toggle": False,
                "entities": [
                    _own_name("select.cave_costs_reading_radiator"),
                    _own_name("number.cave_costs_reading_value"),
                    _own_name("number.cave_costs_reading_reference_value"),
                    _own_name("button.cave_costs_record_reading"),
                    _own_name("button.cave_costs_correct_reading"),
                    _own_name("button.cave_costs_confirm_reading"),
                ],
            },
        ]
    )
    readings = _section(
        [
            {"type": "heading", "heading": _t("allocators"), "icon": "mdi:radiator"},
            {
                "type": "markdown",
                "content": readings_template(radiator_rows),
                "entity_id": [f"sensor.cave_costs_{r.id}_reading" for r in costs.radiators],
            },
            {
                "type": "markdown",
                "content": _raw("exchanges") + "\n\n" + _exchanges_text(costs),
            },
        ]
    )
    units = _section(
        [
            {"type": "heading", "heading": _t("units"), "icon": "mdi:chart-bar"},
            {
                "type": "markdown",
                "content": units_template(scopes),
                "entity_id": [
                    f"sensor.cave_costs_{scope}_units_last_month"
                    for scope in ["home", *(room for room, _name in costs.rooms)]
                ],
            },
            {
                "type": "statistics-graph",
                "title": _t("units_per_month"),
                "entities": [f"cave_costs:{r.id}_units" for r in costs.radiators],
                "period": "month",
                "stat_types": ["change"],
                "chart_type": "bar",
                "days_to_show": 400,
            },
            *(
                {
                    "type": "statistic",
                    "entity": f"cave_costs:{r.id}_units",
                    "name": _t("statistic_last_month", radiator=r.name),
                    "stat_type": "change",
                    "period": {"calendar": {"period": "month", "offset": -1}},
                }
                for r in costs.radiators
            ),
        ]
    )
    weeks = _section(
        [
            {"type": "heading", "heading": _t("two_weeks"), "icon": "mdi:calendar-week"},
            {
                "type": "entities",
                "show_header_toggle": False,
                "entities": [
                    _own_name("date.cave_costs_week_a"),
                    _own_name("date.cave_costs_week_b"),
                ],
            },
            {
                "type": "markdown",
                "content": weeks_template(),
                "entity_id": ["sensor.cave_costs_week_comparison"],
            },
        ]
    )
    euros = _section(
        [
            {"type": "heading", "heading": _t("euros"), "icon": "mdi:currency-eur"},
            {
                "type": "markdown",
                "content": euros_template(scopes),
                "entity_id": [
                    f"sensor.cave_costs_{scope}_cost_{period}"
                    for scope in ["home", *(room for room, _name in costs.rooms)]
                    for period in ("last_month", "this_period", "previous_period")
                ],
            },
        ]
    )
    estimate = _section(
        [
            {
                "type": "heading",
                "heading": _t("days_and_weeks"),
                "icon": "mdi:calendar-today",
            },
            {
                "type": "markdown",
                "content": estimate_template(scopes),
                "entity_id": [
                    f"sensor.cave_costs_{scope}_{what}_{period}"
                    for scope in ["home", *(room for room, _name in costs.rooms)]
                    for what in ("units", "cost")
                    for period in ("today", "yesterday", "this_week", "last_week")
                ],
            },
        ]
    )
    calculator = _section(
        [
            {
                "type": "heading",
                "heading": _t("calculator"),
                "icon": "mdi:calculator-variant",
            },
            {
                "type": "markdown",
                "content": _fill(CALCULATOR_TEXT)
                + (_fill(CALCULATOR_COOLING_TEXT) if cooled else ""),
            },
            {
                "type": "entities",
                "show_header_toggle": False,
                "entities": [
                    _own_name("select.cave_costs_calculator_room"),
                    _own_name("select.cave_costs_calculator_change"),
                    _own_name("number.cave_costs_calculator_amount"),
                    _own_name("date.cave_costs_calculator_from"),
                    _own_name("date.cave_costs_calculator_to"),
                    _own_name("button.cave_costs_calculate"),
                ],
            },
            {
                "type": "markdown",
                "content": calculator_template((*cooled, *costs.rooms)),
                "entity_id": ["sensor.cave_costs_calculator"],
            },
        ]
    )
    bills = _section(
        [
            {"type": "heading", "heading": _t("bills"), "icon": "mdi:file-document-check"},
            {
                "type": "markdown",
                "content": bills_template(),
                "entity_id": [
                    "sensor.cave_costs_bill_check",
                    "sensor.cave_costs_monthly_information",
                ],
            },
        ]
    )
    changes = _section(
        [
            {"type": "heading", "heading": _t("changes"), "icon": "mdi:compare-horizontal"},
            {
                "type": "markdown",
                "content": changes_template(),
                "entity_id": ["sensor.cave_costs_changes"],
            },
        ]
    )
    return {
        "title": _t("title_costs"),
        "path": "costs",
        "icon": "mdi:currency-eur",
        "type": "sections",
        "sections": [
            form,
            readings,
            units,
            weeks,
            euros,
            estimate,
            *([_cooling_costs_section(cooled)] if cooled else []),
            *([_electricity_section(costs.devices)] if costs.devices else []),
            calculator,
            *([changes] if costs.changes else []),
            bills,
        ],
    }


# ---------------------------------------------------------------------------------------------
# The insights view (concept section 5.8), from the applied heating.yaml
# ---------------------------------------------------------------------------------------------


def heat_call_sensor(room: Room) -> str:
    """``sensor.cave_<room>_heat_call_time`` (concept section 5.2)."""
    return f"sensor.cave_{room.id}_heat_call_time"


def window_open_sensor(room: Room) -> str:
    """``sensor.cave_<room>_window_open_time``, which exists only for a room with a window
    source (concept section 5.2)."""
    return f"sensor.cave_{room.id}_window_open_time"


# The table of the last days, rendered in Home Assistant: per room today so far, yesterday, the
# last seven completed days and the windows' last seven days, from the sensors' state and their
# attribute ``days``. A figure that is not known says so, never 0 (rule I4); one with hours not
# known has a star. tests/tools/templates renders it against a real Home Assistant.
INSIGHTS_MACROS = """\
{% macro mark(unknown) -%}{{ '\\\\*' if unknown >= 0.1 else '' }}{%- endmacro -%}
{% macro today(e) -%}
{%- set s = states(e) -%}
{%- if is_number(s) -%}
@TODAY@{{ mark(state_attr(e, 'unknown_hours') or 0) }}
{%- else -%}@hours_not_known@{%- endif -%}
{%- endmacro -%}
{% macro yesterday(e) -%}
{%- set days = state_attr(e, 'days') or [] -%}
{%- if days and days[-1].hours is not none -%}
@YESTERDAY@{{ mark(days[-1].unknown_hours) }}
{%- else -%}@hours_not_known@{%- endif -%}
{%- endmacro -%}
{% macro week(e) -%}
{%- set days = (state_attr(e, 'days') or [])[-7:] -%}
{%- set known = days | rejectattr('hours', 'none') | list -%}
{%- if known -%}
{%- set unknown = (7 - days | count) * 24 + days | sum(attribute='unknown_hours') -%}
@WEEK@{{ mark(unknown) }}
{%- else -%}@hours_not_known@{%- endif -%}
{%- endmacro -%}
"""


def insights_template(rooms: Sequence[Room]) -> str:
    """The table of the last days, one row per room in the order of the file."""
    values = {
        "TODAY": "s | float | round(1)",
        "YESTERDAY": "days[-1].hours",
        "WEEK": "known | sum(attribute='hours') | round(1)",
    }
    macros = _slots(
        INSIGHTS_MACROS,
        **{
            slot: _raw("hours_value", hours=f"{{{{ cave_number({value}) }}}}")
            for slot, value in values.items()
        },
    )
    lines = [macros.rstrip("\n"), "{% set rooms = ["]
    for room in rooms:
        windows = "true" if room.window_sources else "false"
        name = json.dumps(room.name, ensure_ascii=False)
        lines.append(f"  [{json.dumps(room.id)}, {windows}, {name}],")
    lines += [
        "] -%}",
        "| "
        + " | ".join(
            _raw(key)
            for key in (
                "head_room",
                "head_today",
                "head_yesterday",
                "head_last_7_days",
                "head_windows_7_days",
            )
        )
        + " |",
        "|---|---|---|---|---|",
        "{% for id, windows, name in rooms -%}",
        "{%- set heat = 'sensor.cave_' ~ id ~ '_heat_call_time' -%}",
        "{%- set window = 'sensor.cave_' ~ id ~ '_window_open_time' -%}",
        "| {{ cave_name(name) }} | {{ today(heat) }} | {{ yesterday(heat) }} | {{ week(heat) }} |",
        "{{- ' ' ~ (week(window) if windows else " + _expr("no_source") + ") }} |",
        "{% endfor %}",
    ]
    return _with_helpers("\n".join(lines) + "\n")


def _insights_view(home: Home) -> dict[str, Any]:
    """The hours each room called for heat and had its windows open (concept section 5.8)."""
    if not home.rooms:
        sections = [
            _section(
                [
                    {
                        "type": "heading",
                        "heading": _t("title_insights"),
                        "icon": "mdi:chart-timeline",
                    },
                    {"type": "markdown", "content": _as_is(_t("no_rooms"))},
                ]
            )
        ]
    else:
        heat = [heat_call_sensor(room) for room in home.rooms]
        windowed = [window_open_sensor(room) for room in home.rooms if room.window_sources]
        sections = [
            _section(
                [
                    {"type": "heading", "heading": _t("called_for_heat"), "icon": "mdi:radiator"},
                    _daily_hours(_t("hours_per_day"), heat),
                ]
            )
        ]
        if windowed:
            sections.append(
                _section(
                    [
                        {
                            "type": "heading",
                            "heading": _t("windows_open"),
                            "icon": "mdi:window-open-variant",
                        },
                        _daily_hours(_t("hours_per_day"), windowed),
                    ]
                )
            )
        sections.append(
            _section(
                [
                    {"type": "heading", "heading": _t("last_days"), "icon": "mdi:table"},
                    {
                        "type": "markdown",
                        "content": insights_template(home.rooms),
                        "entity_id": [*heat, *windowed],
                    },
                    {"type": "markdown", "content": _as_is(_t("insights_text"))},
                ]
            )
        )
    return {
        "title": _t("title_insights"),
        "path": "insights",
        "icon": "mdi:chart-timeline",
        "type": "sections",
        "sections": sections,
    }


def _daily_hours(title: str, entities: list[str]) -> Card:
    """A bar per day and sensor from Home Assistant's long-term statistics: the day's change."""
    return {
        "type": "statistics-graph",
        "title": title,
        "entities": entities,
        "period": "day",
        "stat_types": ["change"],
        "chart_type": "bar",
        "days_to_show": 14,
    }


# ---------------------------------------------------------------------------------------------
# The start view (work package 68): what needs attention, who is home, the rooms, the lamps, what
# has something to say, and "More"
# ---------------------------------------------------------------------------------------------

WINDOW_OPEN_ICON = "mdi:window-open-variant"


def _navigate(path: str) -> Card:
    return {"action": "navigate", "navigation_path": f"{DASHBOARD_URL}/{path}"}


def _who_is_home(home: Home) -> list[Card]:
    """One chip row: whether the home is occupied and each ``presence`` entity, as the badges of
    a heading (a chip is lower than 44 px, so the home mode is a tile and not a chip); then the
    home mode's tile, whose tap opens its dialog and sets ``off`` as the home's section's selector
    did, and Leaving now and Back home, each behind its confirmation and shown only in the home
    mode it leaves; then On our way."""
    badges = [
        {**_entity_badge(OCCUPIED), "name": dict(OWN_NAME)},
        *(_presence_badge(entity) for entity in home.presence),
    ]
    leaving = _home_mode_action(
        _t("leaving_now"),
        "mdi:home-export-outline",
        "auto",
        "away",
        leaving_confirmation(home.rooms),
    )
    if home.guest_mode is not None:  # G5: refused while guest mode is on, so hidden
        leaving["visibility"].append(
            {"condition": "state", "entity": home.guest_mode, "state_not": "on"}
        )
    return [
        {
            "type": "heading",
            "heading": _t("who_is_home"),
            "icon": "mdi:home-account",
            "badges": badges,
        },
        {
            "type": "tile",
            "entity": HOME_MODE,
            "name": _t("home_mode"),
            "grid_options": {"columns": "full"},
        },
        leaving,
        _home_mode_action(
            _t("back_home"),
            "mdi:home-import-outline",
            "away",
            "auto",
            _t("back_confirmation"),
        ),
        *_on_our_way_cards(home),
        *_guest_cards(home),
    ]


def on_our_way_template() -> str:
    """Until when the rooms are warmed for whoever is on the way."""
    return _with_helpers(
        f"{{%- set until = as_datetime(state_attr('{ON_OUR_WAY}', 'until'), none) -%}}\n"
        "{%- if until %}"
        + _raw("on_our_way_runs", wrap=True, time="{{ cave_date(until | as_local, 'clock') }}")
        + "{% endif %}"
    )


def offers_on_our_way(home: Home) -> bool:
    """Z2: whether the home has the switch: with ``presence`` and a room that follows away."""
    return bool(home.presence) and any(room.follows_away for room in home.rooms)


def _on_our_way_cards(home: Home) -> list[Card]:
    """On our way (concept section 5.21): the tile while the home is set back, and while it runs
    until when, with a tap that takes it back. Never both, and neither while the home is lived in.
    At once, without a question: a tap by mistake is taken back at the same place. The wall card's
    button (``_acts`` in its file) follows the same conditions."""
    if not offers_on_our_way(home):
        return []
    set_back: list[Card] = [
        {"condition": "state", "entity": OCCUPIED, "state": "off"},
        {"condition": "state", "entity": HOME_MODE, "state": "away"},
    ]
    if home.holiday:
        set_back.append({"condition": "state", "entity": HOLIDAY_SENSOR, "state": "holiday"})
    visibility: list[Card] = [
        {"condition": "state", "entity": ON_OUR_WAY, "state": "off"},
        {"condition": "state", "entity": HOME_MODE, "state_not": "off"},
        {"condition": "or", "conditions": set_back},
    ]
    if home.guest_mode is not None:  # Z2: refused while guest mode is on, so hidden
        visibility.append({"condition": "state", "entity": home.guest_mode, "state_not": "on"})
    press = _perform("switch.turn_on", ON_OUR_WAY, {})
    return [
        {
            "type": "tile",
            "entity": ON_OUR_WAY,
            "name": _t("on_our_way"),
            "icon": "mdi:home-clock-outline",
            "hide_state": True,
            "tap_action": press,
            "icon_tap_action": dict(press),
            "hold_action": dict(NO_ACTION),
            "visibility": visibility,
            "grid_options": {"columns": "full"},
        },
        {
            "type": "markdown",
            "content": on_our_way_template(),
            "tap_action": _perform("switch.turn_off", ON_OUR_WAY, {}),
            "visibility": [{"condition": "state", "entity": ON_OUR_WAY, "state": "on"}],
        },
    ]


def _guest_cards(home: Home) -> list[Card]:
    """Guest mode's tile, and while it is on what it does (concept section 5.19)."""
    if home.guest_mode is None:
        return []
    tile: Card = {
        "type": "tile",
        "entity": home.guest_mode,
        "name": _t("guest_mode"),
        "icon": "mdi:account-plus",
        "tap_action": {"action": "toggle"},
        "icon_tap_action": {"action": "toggle"},
        "hold_action": {"action": "more-info"},
        "double_tap_action": dict(NO_ACTION),
        "grid_options": {"columns": "full"},
    }
    sentence: Card = {
        "type": "markdown",
        "content": _as_is(_t("guest_mode_on")),
        "text_only": True,
        "visibility": [{"condition": "state", "entity": home.guest_mode, "state": "on"}],
    }
    return [tile, sentence]


def window_open_conditions(room: Room) -> list[Card]:
    """While any of the room's window contacts is open: the condition of its line's open form."""
    return [
        {
            "condition": "or",
            "conditions": [
                {"condition": "state", "entity": window, "state": "on"} for window in room.windows
            ],
        }
    ]


def room_line(room: Room) -> list[Card]:
    """A room's line on the start view, with its open window on it.

    A tile cannot show a second entity, so a room with window contacts has its line in two forms
    that are never shown together: as before while every contact is closed, and with the icon of
    an open window while one is open, from the contacts themselves (not the window pause, which
    waits for its delay). Both are the same line with the same name, content and taps; the open
    form is the mark, not a card of its own, and the count of the start view counts the line
    once (``tests/tools/test_start_view.py``)."""
    line = _room_tile(room)
    if not room.windows:
        return [line]
    closed = [
        {"condition": "state", "entity": window, "state_not": "on"} for window in room.windows
    ]
    return [
        {**line, "visibility": closed},
        {**line, "icon": WINDOW_OPEN_ICON, "visibility": window_open_conditions(room)},
    ]


def _rooms_cards(home: Home) -> list[Card]:
    """The heading and every room on one line, the rooms without a thermostat after the heated
    ones; for a home without rooms, the sentence that says how to describe them."""
    if not home.rooms and not home.watched_rooms:
        return [
            {
                "type": "markdown",
                "content": _as_is(_t("no_rooms_start")),
            }
        ]
    cards: list[Card] = [{"type": "heading", "heading": _t("rooms"), "icon": "mdi:radiator"}]
    for room in home.rooms:
        cards.extend(room_line(room))
        if room.damp_in_summer:
            cards.append(damp_line(room))
    for watched in home.watched_rooms:
        cards.extend(watched_tiles(watched))
    return cards


def garage_status(garage: Garage) -> Card:
    """The garage door on the start view, only while it has something to say: the door is not
    closed, or there is a problem. A tap opens "More", where its card is complete; never the
    door's dialog, whose open button does not ask."""
    del garage  # The same line for a door with or without a light barrier.
    more = _navigate(MORE_PATH)
    return {
        "type": "tile",
        "entity": GARAGE_COVER,
        "name": _t("garage_door"),
        "icon": "mdi:garage",
        "tap_action": more,
        "icon_tap_action": dict(more),
        "hold_action": dict(NO_ACTION),
        "visibility": [
            {
                "condition": "or",
                "conditions": [
                    {"condition": "state", "entity": GARAGE_COVER, "state_not": "closed"},
                    {"condition": "state", "entity": GARAGE_PROBLEM, "state": "on"},
                ],
            }
        ],
        "grid_options": {"columns": "full"},
    }


def cooling_status(room: CooledRoom) -> Card:
    """A cooled room on the start view, only while it cools (its reason ``cooling``) or has a
    problem; a tap opens "More", where its card is complete."""
    entities = cooling_entities(room.id)
    more = _navigate(MORE_PATH)
    return {
        "type": "tile",
        "entity": entities["climate"],
        "name": _t("cooling_room", room=room.name),
        "icon": "mdi:snowflake",
        "tap_action": more,
        "icon_tap_action": {"action": "more-info"},
        "hold_action": {"action": "more-info"},
        "visibility": [
            {
                "condition": "or",
                "conditions": [
                    {"condition": "state", "entity": entities["reason"], "state": "cooling"},
                    {"condition": "state", "entity": entities["problem"], "state": "on"},
                ],
            }
        ],
        "grid_options": {"columns": "full"},
    }


LAUNDRY_TO_SAY = ["running", "done", "stopped"]


def laundry_status(machine: LaundryMachine) -> Card:
    """A machine on the start view, only while it runs, is done or stopped (until "Emptied"), or
    has a problem; a tap opens "More", where the laundry's card is complete."""
    entities = laundry_entities(machine.id)
    more = _navigate(MORE_PATH)
    return {
        "type": "tile",
        "entity": entities["state"],
        "name": machine.name,
        "icon": "mdi:tumble-dryer" if machine.kind == "dryer" else "mdi:washing-machine",
        "tap_action": more,
        "icon_tap_action": dict(more),
        "hold_action": dict(NO_ACTION),
        "visibility": [
            {
                "condition": "or",
                "conditions": [
                    {"condition": "state", "entity": entities["state"], "state": LAUNDRY_TO_SAY},
                    {"condition": "state", "entity": entities["problem"], "state": "on"},
                ],
            }
        ],
        "grid_options": {"columns": "full"},
    }


def _link(title: str, text: str, path: str) -> Card:
    """A card that opens another view at a tap: its whole height is the tap target."""
    return {
        "type": "markdown",
        "content": _as_is(f"**{title}** \u203a\n\n{markdown_text(text)}\n"),
        "tap_action": _navigate(path),
    }


@dataclass(frozen=True, kw_only=True)
class Loaded:
    """The optional files of a home, loaded and checked (``load_files``); ``None`` or ``False``:
    the home does not have it."""

    costs: Costs | None = None
    garage: Garage | None = None
    cooling: Cooling | None = None
    lamps: lamp_file.Lamps | None = None
    laundry: Laundry | None = None
    plan: plan_file.Plan | None = None
    parcels: bool = False
    parcel_details: bool = False
    """``details_for`` in ``parcels.yaml``."""
    cameras: camera_file.Cameras | None = None
    bins: bool = False
    warnings: bool = False
    """A ``dwd.yaml``."""
    pollen: bool = False
    """``pollen:`` in it."""
    tv: tv_file.Tv | None = None
    batteries: bool = False
    household: household_file.Household | None = None


# The lines already printed in this run (``main``); ``None`` outside one.
_SAID: ContextVar[set[str] | None] = ContextVar("said", default=None)


def _notice(file: str, error: Exception) -> Card:
    """What stands where the cards of ``file`` would, after a programming error in making them.
    Only the error's type is printed, since its words may quote the home's files."""
    line = (
        f"render_dashboard: the cards for {file}.yaml could not be made: {type(error).__name__}\n"
    )
    said = _SAID.get()
    if said is None or line not in said:
        sys.stderr.write(line)
    if said is not None:
        said.add(line)
    return {"type": "markdown", "content": _as_is(_t("cards_failed", file=f"{file}.yaml"))}


# Not programming errors: a file that is refused and a lack of memory write nothing, as anywhere.
_NOT_CONTAINED = (DashboardError, MemoryError)


def _cards(file: str, make: Callable[[], list[Card]]) -> list[Card]:
    """The cards of one optional file, or the notice if making them fails: an error here holds
    back none of the others, and none of the heating's own."""
    try:
        return make()
    except _NOT_CONTAINED:
        raise
    except Exception as error:
        return [_notice(file, error)]


def _sections(file: str, make: Callable[[], list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """``_cards``, for whole sections."""
    try:
        return make()
    except _NOT_CONTAINED:
        raise
    except Exception as error:
        return [_section([_notice(file, error)])]


def _view(
    file: str, title: str, path: str, make: Callable[[], dict[str, Any]], tab: bool = False
) -> dict[str, Any]:
    """``_cards``, for a view of its own: it stays at its address, so that no link breaks."""
    try:
        return make()
    except _NOT_CONTAINED:
        raise
    except Exception as error:
        view: dict[str, Any] = {"title": _t(title), "path": path, "type": "sections"}
        view |= {"sections": [_section([_notice(file, error)])]}
        return (
            view | {"icon": "mdi:alert"} if tab else _subview_of_more(view | {"icon": "mdi:alert"})
        )


# The file a field of ``Loaded`` comes from, where its name is not the file's.
_FILE_OF = {"parcel_details": "parcels", "warnings": "dwd", "pollen": "dwd"}


def _contained(
    make: Callable[[Loaded], Card], files: Loaded, file: str | None = None
) -> list[Card]:
    """``make(files)``, for a card that draws several files at once. After an error it is made
    of every file that does not raise, with a notice before it for each that does. An error
    without any of them is the card's own: ``file``'s, or the heating's (``None``), which is not
    contained."""
    try:
        return [make(files)]
    except _NOT_CONTAINED:
        raise
    except Exception:
        kept = Loaded()
        try:
            make(kept)
        except _NOT_CONTAINED:
            raise
        except Exception as error:
            if file is None:
                raise
            return [_notice(file, error)]
        notices: list[Card] = []
        for name in (one.name for one in fields(Loaded)):
            trial = replace(kept, **{name: getattr(files, name)})
            try:
                make(trial)
            except _NOT_CONTAINED:
                raise
            except Exception as error:
                notices.append(_notice(_FILE_OF.get(name, name), error))
            else:
                kept = trial
        return [*notices, make(kept)]


def _one(cards: list[Card]) -> Card:
    """The one card of a panel view: ``cards`` themselves, stacked if a notice is among them."""
    return cards[0] if len(cards) == 1 else {"type": "vertical-stack", "cards": cards}


def more_words(home: Home, files: Loaded) -> str:
    """What the "More" view holds, in the order it shows it, for the entry that opens it."""
    garage, cooling, cameras = files.garage, files.cooling, files.cameras
    # Short words: the card's line stays within the generated file's lines (yamllint, 120).
    parts = [_t("more_settings")]
    if files.warnings:
        parts.append(_t("more_warnings"))
    if files.pollen:
        parts.append(_t("more_pollen"))
    if home.mould:
        parts.append(_t("more_mould_risk"))
    if any(has_week(room) for room in home.rooms):
        parts.append(_t("more_week_plan"))
    if garage is not None:
        parts.append(_t("more_garage_door"))
    if cooling is not None and cooling.rooms:
        parts.append(_t("more_cooling"))
    if files.laundry is not None:
        parts.append(_t("more_laundry"))
    if files.parcels:
        parts.append(_t("more_parcels"))
    if cameras is not None and cameras.cameras:
        parts.append(_t("more_cameras"))
    if files.bins:
        parts.append(_t("more_bins"))
    if home.rooms or home.watched_rooms:
        parts.append(_t("more_temperatures"))
    parts.append(_t("more_maintenance"))
    if home.insights:
        parts.append(_t("more_insights"))
    text = _names(parts)
    return _t("more_sentence", parts=text[0].upper() + text[1:])


def _cooling_to_say(cooling: Cooling) -> list[Card]:
    to_say: list[Card] = []
    for room in cooling.rooms:
        to_say.append(cooling_status(room))
        to_say.extend(
            _care_status(
                _t("cooling_room", room=room.name), care, cooling_care(room.id, care.id)[0]
            )
            for care in room.care
        )
    return to_say


def _laundry_to_say(laundry: Laundry) -> list[Card]:
    to_say: list[Card] = []
    for machine in laundry.machines:
        to_say.append(laundry_status(machine))
        to_say.extend(
            _care_status(machine.name, care, laundry_care(machine.id, care.id)[0])
            for care in machine.care
        )
    return to_say


def _household_to_say(household: household_file.Household) -> list[Card]:
    to_say: list[Card] = []
    if household.shopping is not None:
        to_say.append(shopping_status(household.shopping))
    if household.calendars:
        to_say.append(appointments_status(household.calendars))
    return to_say


def _start_view(home: Home, files: Loaded) -> dict[str, Any]:
    """The first tab, made for a phone: the banner, who is home with Leaving now and Back home,
    every room on one line with its open window, the lamps, what has something to say now (the
    garage door, a cooled room, a machine), and one entry to "More". No costs."""
    garage, cooling, laundry = files.garage, files.cooling, files.laundry
    lamps, cameras, tv, household = files.lamps, files.cameras, files.tv, files.household
    to_say: list[Card] = []
    if files.warnings:  # ``pollen:`` is a part of the same file
        to_say += _cards(
            "dwd",
            lambda: [warnings_status(home), *([pollen_status()] if files.pollen else [])],
        )
    if garage is not None:
        to_say += _cards("garage", lambda: [garage_status(garage)])
    if cooling is not None:
        to_say += _cards("cooling", lambda: _cooling_to_say(cooling))
    if laundry is not None:
        to_say += _cards("laundry", lambda: _laundry_to_say(laundry))
    if files.parcels:
        to_say += _cards("parcels", lambda: [parcels_status()])
    if files.bins:
        to_say += _cards("bins", lambda: [bins_status()])
    if household is not None:
        to_say += _cards("household", lambda: _household_to_say(household))
    more = _link(_t("title_more"), more_words(home, files), MORE_PATH)
    watching = _cards(
        "cameras", lambda: away_camera_cards(cameras.cameras if cameras is not None else ())
    )
    # Under the lamps' tiles the two buttons with their lines (B13, B14), and what the remote's
    # buttons do (B7).
    # The open windows are the heating's line: made here, an error in it is not the lamps'.
    night = lamps is not None and lamps.stays_on is not None
    windows = windows_line_template(home) if night else ""
    lit = _cards(
        "lamps",
        lambda: [
            *lamp_cards(lamps.lamps if lamps is not None else ()),
            *good_night_cards(lamps, windows),
            *remote_cards(lamps),
        ],
    )
    return {
        "title": _t("title_home"),
        "path": ROOMS_PATH,
        "icon": "mdi:home",
        "type": "sections",
        "sections": [
            _section([_banner(home.rooms), *_who_is_home(home)]),
            _section(_rooms_cards(home)),
            *([_section(lit)] if lit else []),
            *([_section(_cards("tv", lambda: tv_cards(tv)))] if tv is not None else []),
            *([_section(watching)] if watching else []),
            _section([*to_say, more]),
        ],
    }


def _more_view(home: Home, files: Loaded) -> dict[str, Any]:
    """What moved off the start view, each section as it was: the ways to maintenance and the
    insights, the home's settings, the mould risk, the week plan, the garage door, the cooled
    rooms, the laundry and the 24-hour graph."""
    garage, cooling, laundry = files.garage, files.cooling, files.laundry
    lamps, cameras, tv = files.lamps, files.cameras, files.tv
    links = [_link(_t("title_maintenance"), _t("maintenance_link"), MAINTENANCE_PATH)]
    if home.insights:
        links.append(_link(_t("title_insights"), _t("insights_link"), INSIGHTS_PATH))
    if files.parcels:
        links.append(_link(_t("parcels"), _t("parcels_link"), PARCELS_PATH))
    week = _week_cards(home.rooms, home.preheat, days_off=home.days_off, switches=True)
    graph = temperature_graph(home)
    seen = _cards("cameras", lambda: camera_cards(cameras.cameras if cameras is not None else ()))
    return {
        "title": _t("title_more"),
        "path": MORE_PATH,
        "icon": "mdi:dots-horizontal",
        "type": "sections",
        "sections": [
            _section(links),
            *(
                _sections(
                    "dwd",
                    lambda: [
                        _warnings_section(),
                        *([_pollen_section()] if files.pollen else []),
                    ],
                )
                if files.warnings
                else []
            ),
            _home_section(home, lamps, tv),
            *_mould_sections(home),
            *([_section(week)] if week else []),
            *(_sections("garage", lambda: [_garage_section(garage)]) if garage is not None else []),
            *_sections(
                "cooling",
                lambda: [_cooling_section(room) for room in (cooling.rooms if cooling else ())],
            ),
            *(
                _sections("laundry", lambda: [_laundry_section(laundry)])
                if laundry is not None
                else []
            ),
            *([_section(seen)] if seen else []),
            *(_sections("bins", lambda: [_bins_section()]) if files.bins else []),
            *([_section(graph)] if graph else []),
        ],
    }


# ---------------------------------------------------------------------------------------------
# The plan view (work package 68), from the applied plan.yaml
# ---------------------------------------------------------------------------------------------

# ---------------------------------------------------------------------------------------------
# The system's own cards (work package 70): the wall dashboard and the floor plan
# ---------------------------------------------------------------------------------------------

WALL_URL = "/cave-wall"
"""The wall dashboard's address (``configuration.yaml``)."""
MONTH_FILE = "month.yaml"
"""The file of the month's dashboard (work package 84), written beside the others."""
FLOOR_PLAN_FILE = "floor_plan.yaml"
"""The file of the floor plan's own dashboard, written beside the others. Not ``plan.yaml``, the
name of the owner's file."""


@dataclass(frozen=True)
class Look:
    """A dashboard of the wall card: its file beside the heating dashboard's, the key of its
    title's text, its view's path and the card that draws it."""

    file: str
    title: str
    path: str
    card: str
    plan_card: str = ""
    """The card of a second view, the floor plan; empty: a look with one view only."""


WALL = Look("wall.yaml", "title_wall", "wall", "custom:cave-wall-card")
NEON = Look(
    "neon.yaml", "title_neon", "neon", "custom:cave-neon-card", "custom:cave-neon-plan-card"
)
"""The same card in another look (``/cave-neon``), with the floor plan as a second view: the
wall's configuration differs in the type and, with a plan, the key ``tabs``."""
# The attention sensors of packages/cave_notifications.yaml, by the kind the card words.
ATTENTION_KINDS = ("problems", "windows", "humidity", "battery", "unavailable")
# Met.no's entity, which `cave bootstrap` sets up: the weather chip where heating.yaml takes the
# outdoor temperature from a sensor. The card shows none while the entity is not there.
DEFAULT_WEATHER = "weather.cave_outdoor"
# A tile's colour by its place in the file, so that nothing is stored.
ROOM_COLOURS = (
    "#d9582b",
    "#c23b52",
    "#c77a1e",
    "#a8482f",
    "#5b55d6",
    "#b04bc9",
    "#2583b8",
    "#2b9468",
    "#56708f",
)
# A tile's icon from a word of the room's id or name, English or German; the first that fits.
ROOM_ICONS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("guest_bath", "gaeste_bad", "guest_toilet", "wc", "toilet"), "mdi:toilet"),
    (("bath", "bad", "shower"), "mdi:shower"),
    (("living", "wohn"), "mdi:sofa"),
    (("guest", "gast", "gaeste"), "mdi:bed-outline"),
    (("bed", "schlaf", "child", "kind"), "mdi:bed"),
    (("kitchen", "kueche"), "mdi:pot-steam"),
    (("study", "office", "arbeit", "buero"), "mdi:desk"),
    (("hall", "flur", "corridor", "diele"), "mdi:door"),
    (("garden", "garten", "conservatory", "balcony", "balkon"), "mdi:flower"),
    (("cellar", "basement", "keller"), "mdi:stairs-down"),
    (("dining", "ess"), "mdi:silverware-fork-knife"),
)
DEFAULT_ROOM_ICON = "mdi:home-thermometer"
MACHINE_ICONS = {"washing_machine": "mdi:washing-machine", "dryer": "mdi:tumble-dryer"}
_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def room_icon(room_id: str, name: str) -> str:
    """The icon of a room's tile."""
    words = re.split(r"[^a-z]+", f"{room_id}_{name}".lower().translate(_UMLAUTS))
    text = "_".join(word for word in words if word)
    for keys, icon in ROOM_ICONS:
        for key in keys:
            # A short key is a whole word ("bad" is not in "badminton"), a longer one a part.
            if (key in words) if len(key) <= 3 else (key in text):
                return icon
    return DEFAULT_ROOM_ICON


def room_temperature_entity(room: Room) -> str:
    """The room's temperature for the cards: its sensor, else the heating's own reading."""
    return room.temperature_sensor or f"sensor.cave_{room.id}_temperature"


def _card_room(room: Room) -> Card:
    """What both cards know of a heated room."""
    card: Card = {"name": room.name, "temperature": room_temperature_entity(room)}
    if room.humidity_sensor:
        card["humidity"] = room.humidity_sensor
    card["climate"] = room_climate(room)
    card["page"] = f"{DASHBOARD_URL}/{room_path(room)}"
    return card


def _card_watched(room: WatchedRoom) -> Card:
    card: Card = {"name": room.name, "temperature": room.temperature_sensor}
    if room.humidity_sensor:
        card["humidity"] = room.humidity_sensor
    return card


def _outdoor(home: Home) -> dict[str, str]:
    """The outdoor values the cards show: the temperature as the heating sees it (the entity
    heating.yaml names, in °C, unavailable while stale) with the humidity sensor beside it, and
    the weather."""
    source = home.outdoor_temperature
    found = {
        "weather": source if source and source.startswith("weather.") else DEFAULT_WEATHER,
    }
    if source is not None:
        found["outdoor_temperature"] = OUTDOOR_TEMPERATURE
        if home.outdoor_humidity is not None:
            found["outdoor_humidity"] = home.outdoor_humidity
    return found


# The words of the wall card's optional parts (chips, buttons, lines) and of the TV card, in the
# file's language, which the card's ``language`` names: the keys of each, each in the table as
# ``wall_<key>``. Only what is configured is written.
WALL_WORDS: dict[str, tuple[str, ...]] = {
    "parcels": (
        "parcel", "parcels", "parcelDone", "onWay", "today", "tomorrow", "by", "pickup",
        "dhl", "hermes", "dpd", "ups", "amazon",
    ),
    "bins": ("noBins", "today", "tomorrow"),
    "warnings": (
        "today", "tomorrow", "storm", "thunderstorm", "rain", "ice", "frost", "heat", "snow",
        "thaw", "other", "level", "advance", "stale", "checkWindows",
        "winOpen", "winMaybe", "winNone",
    ),
    "tv": (
        "tvOn", "tvOff", "tvLost", "tvDown", "tvPlay", "tvPause", "tvUp", "tvStop", "tvFailed",
    ),
    "tv_switch": ("tvStart", "tvStarting"),
    "shopping": ("shopBuy", "shopNone", "shopLost"),
    "appointments": ("apptAt", "apptAllDay"),
    "cameras": ("watching", "reportsNothing", "notWatching", "paused"),
    "everything_off": ("allOff", "lampsOn", "noLamp", "noneReached", "lampsLost"),
    "good_night": ("goodNight", "stays", "winOpen", "winMaybe", "winNone", "winSeen"),
    "on_our_way": ("way", "wayWarm", "wayRuns"),
}  # fmt: skip


def _wall_words(chips: Collection[str]) -> list[list[str]]:
    """The card's ``words``: pairs of ``<language>.<key>`` and the word, of the configured
    chips."""
    language = _LANGUAGE.get()
    found = {
        f"{language}.{key}": _t(f"wall_{key}")
        for chip, keys in WALL_WORDS.items()
        if chip in chips
        for key in keys
    }
    return [[key, word] for key, word in found.items()]


def wall_card(home: Home, files: Loaded) -> Card:
    """The wall card's configuration: the rooms in the file's order, then the watched ones."""
    lamps, laundry, cameras = files.lamps, files.laundry, files.cameras
    tv, household = files.tv, files.household
    rooms: list[Card] = []
    for room in home.rooms:
        card = {"id": room.id, **_card_room(room)}
        card["resume"] = f"button.cave_{room.id}_resume_schedule"
        if room.mould_guarded:
            card["mould"] = mould_risk(room)
        if room.windows:
            card["windows"] = list(room.windows)
        rooms.append(card)
    for watched in home.watched_rooms:
        card = {"id": watched.id, **_card_watched(watched)}
        if watched.mould_guarded:
            card["mould"] = mould_risk(watched)
        rooms.append(card)
    for index, card in enumerate(rooms):
        card["icon"] = room_icon(card["id"], card["name"])
        card["color"] = ROOM_COLOURS[index % len(ROOM_COLOURS)]
    stays_on = (lamps.stays_on if lamps is not None else None) or frozenset[str]()
    found: Card = {
        "type": "custom:cave-wall-card",
        "language": _LANGUAGE.get(),
        "settings_path": f"{DASHBOARD_URL}/{ROOMS_PATH}",
        "maintenance_path": f"{DASHBOARD_URL}/{MAINTENANCE_PATH}",
        "rooms": rooms,
        "people": [{"entity": entity} for entity in home.presence],
        "machines": [
            {
                "entity": laundry_entities(machine.id)["state"],
                "name": machine.name,
                "icon": MACHINE_ICONS.get(machine.kind, "mdi:washing-machine"),
            }
            for machine in (laundry.machines if laundry is not None else ())
        ],
        **_outdoor(home),
        "lamps": [
            {"entity": lamp.entity, "name": lamp.name}
            | ({"stays_on": True} if lamp.id in stays_on else {})
            for lamp in (lamps.lamps if lamps is not None else ())
        ],
        "alerts": [
            {"entity": f"sensor.cave_attention_{kind}", "kind": kind} for kind in ATTENTION_KINDS
        ],
    }
    if cameras is not None and cameras.cameras:
        # Always shown; a tap opens the live view, nothing else.
        found["camera_pause"] = camera_file.PAUSE
        found["cameras"] = [
            {"name": camera.name, "detection": camera.detection, "motion": camera.motion}
            | ({"live": camera.live} if camera.live else {})
            | ({"network": camera.network} if camera.network else {})
            for camera in cameras.cameras
        ]
    if home.rooms:
        found["home_mode"] = HOME_MODE
    if offers_on_our_way(home):
        # For a phone that opens this page; on the wall it is hidden, as somebody is home there.
        found["on_our_way"] = (
            {"entity": ON_OUR_WAY, "occupied": OCCUPIED}
            | ({"holiday": HOLIDAY_SENSOR} if home.holiday else {})
            | ({"guest": home.guest_mode} if home.guest_mode is not None else {})
        )
    if lamps is not None and lamps.lamps:
        found["everything_off"] = lamp_file.EVERYTHING_OFF_BUTTON
        if lamps.stays_on is not None:
            found["good_night"] = {
                "button": lamp_file.GOOD_NIGHT_BUTTON,
                "windows": OPEN_WINDOWS,
                "rooms": len(home.room_names),
            }
    if files.parcels:
        found["parcels"] = {"entity": PARCELS, "path": f"{DASHBOARD_URL}/{PARCELS_PATH}"}
    if files.bins:
        found["bins"] = {"entity": BINS, "path": f"{DASHBOARD_URL}/{MORE_PATH}"}
    if household is not None and household.shopping and household.shopping_on_wall:
        # A number and a way to the list's page; the card calls nothing for it (rule X3).
        found["shopping"] = {
            "entity": household.shopping,
            "path": f"{DASHBOARD_URL}/{SHOPPING_PATH}",
        }
    if household is not None and household.calendars and household.appointments_on_wall != "none":
        # With "none" the card knows nothing of the calendars (rule X11).
        found["appointments"] = {
            "entities": list(household.calendars),
            "show": household.appointments_on_wall,
            "path": f"{DASHBOARD_URL}/{APPOINTMENTS_PATH}",
        }
    if tv is not None:
        found["tv"] = tv_wall(tv)
    if files.warnings:
        found["warnings"] = {
            "entity": WARNINGS,
            "path": f"{DASHBOARD_URL}/{MORE_PATH}",
            "windows": OPEN_WINDOWS,
        }
    switch = ["tv_switch"] if tv is not None and tv.switchable else []
    if words := _wall_words([*found, *switch]):
        found["words"] = words
    return found


def wall_dashboard(home: Home, files: Loaded | None = None, look: Look = WALL) -> dict[str, Any]:
    """The wall dashboard, or the same in another ``look``: one card that fills the screen, or a
    note in a home without rooms. A ``look`` with a plan card gets a second view for a plan
    of the current version, and both cards the tabs between the two."""
    files = files or Loaded()
    plan = files.plan
    if home.rooms or home.watched_rooms:
        shown = _contained(lambda loaded: wall_card(home, loaded) | {"type": look.card}, files)
    else:
        shown = [{"type": "markdown", "content": _as_is(_t("no_rooms_wall"))}]
    card = shown[-1]
    views: list[dict[str, Any]] = [{"title": _t(look.title), "path": look.path, "type": "panel"}]
    if look.plan_card and plan is not None and not plan.outdated and card["type"] == look.card:
        floors = _contained(
            lambda loaded: plan_card(plan, home, loaded) | {"type": look.plan_card},
            files,
            "plan",
        )
        if floors[-1]["type"] == look.plan_card:
            url = f"/cave-{look.path}"
            tabs = [
                {"kind": "rooms", "path": f"{url}/{look.path}"},
                {"kind": "plan", "path": f"{url}/{PLAN_PATH}"},
            ]
            card["tabs"] = floors[-1]["tabs"] = tabs
            views.append(
                {"title": _t("title_plan"), "path": PLAN_PATH, "type": "panel"}
                | {"cards": [_one(floors)]}
            )
        else:  # without the plan's card nothing on a wall would lead back from its view
            shown = [*floors, *shown]
    views[0]["cards"] = [_one(shown)]
    dashboard: dict[str, Any] = {"title": _t(look.title), "views": views}
    problems = check_dashboard(dashboard)
    if problems:
        raise DashboardError(
            "the generator produced a card that is not allowed: " + "; ".join(problems)
        )
    return dashboard


def _shape(shape: plan_file.Shape) -> Card:
    if shape.rect is not None:
        return {"rect": [_plain(value) for value in shape.rect]}
    return {"polygon": [[_plain(x), _plain(y)] for x, y in shape.polygon]}


def _plain(value: float) -> int | float:
    """A whole number as one, so that the file reads as the owner wrote it."""
    return int(value) if value.is_integer() else value


def _numbers(values: Sequence[float]) -> list[int | float]:
    return [_plain(value) for value in values]


def plan_camera(camera: camera_file.Camera, at: plan_file.Point) -> Card:
    """A camera's button on the floor plan: what it can be, in words and with the conditions of
    the camera's card, and what a tap opens (nothing without ``live``, as on that card)."""
    found: Card = {"name": camera.name, "at": _numbers(at)}
    if camera.live is not None:
        found["live"] = camera.live
    found["states"] = [
        {"state": kind, "word": _t(CAMERA_WORDS[kind])}
        | ({"when": [list(one) for one in when]} if when else {})
        for kind, when in camera_states(camera)
    ]
    return found


def plan_card(plan: plan_file.Plan, home: Home, files: Loaded) -> Card:
    """The plan card's configuration: the file's geometry with every entity derived from the ids
    it names."""
    lamps, laundry, cameras, tv = files.lamps, files.laundry, files.cameras, files.tv
    heated = {room.id: room for room in home.rooms}
    watched = {room.id: room for room in home.watched_rooms}
    lit = {lamp.id: lamp for lamp in (lamps.lamps if lamps is not None else ())}
    washed = {machine.id: machine for machine in (laundry.machines if laundry is not None else ())}
    seen = {camera.id: camera for camera in (cameras.cameras if cameras is not None else ())}
    floors: list[Card] = []
    for floor in plan.floors:
        rooms: list[Card] = []
        for place in floor.rooms:
            if place.id in heated:
                room = heated[place.id]
                card = _card_room(room)
                if (room.schedule or "").startswith("input_boolean."):
                    # The guest mode, derived (work package 70, decision 5): the switch that is
                    # this room's schedule, and no other input_boolean.
                    card["switch"] = {"entity": room.schedule}
                    if place.guest_switch_at is not None:
                        card["switch"]["at"] = _numbers(place.guest_switch_at)
            elif place.id in watched:
                card = _card_watched(watched[place.id])
            else:
                card = {"name": place.name or place.id}
            card["shape"] = _shape(place.shape)
            if place.label_box is not None:
                card["label_box"] = _numbers(place.label_box)
            rooms.append(card)
        entry: Card = {
            "name": floor.name,
            "view_box": _numbers(floor.view_box),
            "rooms": rooms,
        }
        if floor.outside:
            entry["outside"] = [
                {"shape": _shape(item.shape), **({"label": item.label} if item.label else {})}
                for item in floor.outside
            ]
        # Without their file's entries, only after an error in them (``_contained``).
        if floor.lamps and lit:
            entry["lamps"] = [
                {
                    "entity": lit[item.id].entity,
                    "name": lit[item.id].name,
                    "at": _numbers(item.at),
                }
                for item in floor.lamps
            ]
        if floor.machines and washed:
            entry["machines"] = [
                {
                    "entity": laundry_entities(item.id)["state"],
                    "emptied": laundry_entities(item.id)["emptied"],
                    "name": washed[item.id].name,
                    "icon": MACHINE_ICONS.get(washed[item.id].kind, "mdi:washing-machine"),
                    "at": _numbers(item.at),
                }
                for item in floor.machines
            ]
        if floor.tv is not None and tv is not None:
            entry["tv"] = {
                "entity": tv.tv,
                "name": tv.name,
                "at": _numbers(floor.tv),
                "on": tv_file.ON_BUTTON,
                "off": tv_file.OFF_BUTTON,
            }
        if floor.cameras and seen:
            entry["cameras"] = [plan_camera(seen[item.id], item.at) for item in floor.cameras]
        if floor.labels:
            entry["labels"] = [
                {"at": _numbers(item.at), "text": item.text} for item in floor.labels
            ]
        if floor.arrows:
            entry["arrows"] = [
                {"points": [_numbers(point) for point in points]} for points in floor.arrows
            ]
        for key, segments in (("walls_open", floor.walls_open), ("curtains", floor.curtains)):
            if segments:
                entry[key] = [[_numbers(start), _numbers(end)] for start, end in segments]
        floors.append(entry)
    return {
        "type": "custom:cave-plan-card",
        "language": _LANGUAGE.get(),
        "floors": floors,
        "people": [{"entity": entity} for entity in home.presence],
        **_outdoor(home),
        "grid_options": {"columns": "full"},
    }


def _plan_cards(plan: plan_file.Plan, home: Home, files: Loaded) -> list[Card]:
    """The floor plan card; for a file of an old version, what to do about it."""
    if not plan.outdated:
        return _contained(lambda loaded: plan_card(plan, home, loaded), files, "plan")
    return [{"type": "markdown", "content": _as_is(_t("plan_outdated"))}]


def plan_dashboard(home: Home, files: Loaded | None = None) -> dict[str, Any]:
    """The floor plan's own dashboard: the plan card alone, filling the view, or without a
    ``plan.yaml`` what is missing."""
    files = files or Loaded()
    card = (
        _one(_plan_cards(files.plan, home, files))
        if files.plan is not None
        else {"type": "markdown", "content": _as_is(_t("plan_missing"))}
    )
    dashboard: dict[str, Any] = {
        "title": _t("title_plan"),
        "views": [{"title": _t("title_plan"), "path": PLAN_PATH, "type": "panel", "cards": [card]}],
    }
    problems = check_dashboard(dashboard)
    if problems:
        raise DashboardError(
            "the generator produced a card that is not allowed: " + "; ".join(problems)
        )
    return dashboard


def _plan_view(plan: plan_file.Plan, home: Home, files: Loaded) -> dict[str, Any]:
    """The floor plan card, with Home Assistant's map card where someone can be on a map; for a
    file of an old version, what to do about it."""
    cards = _plan_cards(plan, home, files)
    if not plan.outdated:
        located = [
            entity
            for entity in home.presence
            if entity.split(".")[0] in ("device_tracker", "person")
        ]
        if located:
            # A trail is read from the history, which keeps a person's positions and none of a
            # device_tracker's (homeassistant/configuration.yaml).
            persons = any(entity.startswith("person.") for entity in located)
            trail: dict[str, Any] = {"hours_to_show": 6} if persons else {}
            cards.append(
                {
                    "type": "map",
                    "entities": [*located, "zone.home"],
                    "default_zoom": 14,
                    **trail,
                    "theme_mode": "auto",
                    "grid_options": {"columns": "full"},
                }
            )
    return {
        "title": _t("title_plan"),
        "path": PLAN_PATH,
        "icon": "mdi:floor-plan",
        "type": "sections",
        "max_columns": 4,
        "sections": [{"type": "grid", "column_span": 4, "cards": cards}],
    }


def _subview_of_more(view: dict[str, Any]) -> dict[str, Any]:
    """Maintenance and insights: no tab any more, with their back arrow to "More"; their
    addresses stay."""
    keys = ("title", "path", "icon")
    return {
        **{key: view[key] for key in keys},
        "subview": True,
        "back_path": f"{DASHBOARD_URL}/{MORE_PATH}",
        **{key: value for key, value in view.items() if key not in keys},
    }


def build_dashboard(home: Home, files: Loaded | None = None) -> dict[str, Any]:
    """The dashboard for a home, as plain data; with a ``costs.yaml`` also the costs view, with
    a ``garage.yaml`` the garage door's card, with a ``cooling.yaml`` a card per cooled room, with
    a ``lamps.yaml`` a tile per lamp on the start view and on the page of the room it names, with
    a ``laundry.yaml`` the laundry's card, with a ``plan.yaml`` the plan view, with a
    ``parcels.yaml`` the parcels' cards and page, with a ``cameras.yaml`` a card per camera on
    More and on the page of its room, and on the start view while nobody is home, with a
    ``bins.yaml`` the bin days', with a ``dwd.yaml`` the weather warnings' (and with ``pollen:``
    the pollen forecast's), with a ``batteries.yaml`` the battery forecast's on the maintenance
    view.

    The tabs are the start view (Home), Costs (with costs), Plan (with a plan) and More; after
    them, as subviews, maintenance and the insights, whose back arrow leads to More, the parcels'
    page, whose back arrow leads back to where it was opened, and each room's page, which its line
    opens and whose back arrow leads to the start view.
    """
    files = files or Loaded()
    lamps, cameras, household = files.lamps, files.cameras, files.household
    views: list[dict[str, Any]] = [_start_view(home, files)]
    if (costs := files.costs) is not None:
        views.append(
            _view(
                "costs",
                "title_costs",
                "costs",
                lambda: _costs_view(costs, files.cooling),
                tab=True,
            )
        )
    if files.plan is not None:
        views.append(_plan_view(files.plan, home, files))
    views.append(_more_view(home, files))
    views.append(_subview_of_more(_maintenance_view(home, files.batteries)))
    if home.insights:
        views.append(_subview_of_more(_insights_view(home)))
    if files.parcels:
        views.append(
            _view("parcels", "parcels", PARCELS_PATH, lambda: _parcels_view(files.parcel_details))
        )
    if household is not None and (shopping := household.shopping) is not None:
        views.append(
            _view("household", "shopping_list", SHOPPING_PATH, lambda: _shopping_view(shopping))
        )
    if household is not None and (calendars := household.calendars):
        views.append(
            _view(
                "household",
                "appointments",
                APPOINTMENTS_PATH,
                lambda: _appointments_view(calendars),
            )
        )
    views.extend(
        _room_view(
            room,
            home.preheat,
            lamps.in_room(room.id) if lamps is not None else (),
            cameras.in_room(room.id) if cameras is not None else (),
            room in _radiator_rooms(home),
            files.tv,
            home.days_off,
        )
        for room in home.rooms
    )
    dashboard: dict[str, Any] = {"title": _t("title_heating"), "views": views}
    problems = check_dashboard(dashboard)
    if problems:
        raise DashboardError(
            "the generator produced a card that is not allowed: " + "; ".join(problems)
        )
    return dashboard


# ---------------------------------------------------------------------------------------------
# The allow-list check
# ---------------------------------------------------------------------------------------------


def _check_options(
    kind: str, where: str, item: Mapping[str, Any], allowed: frozenset[str]
) -> list[str]:
    return [f"{where}: {kind} option `{key}` is not allowed" for key in item if key not in allowed]


def _check_name(where: str, item: Mapping[str, Any]) -> list[str]:
    """A `name` is a text, or name items listed in ``ALLOWED_NAME_ITEM_OPTIONS``."""
    name = item.get("name")
    if name is None or isinstance(name, str):
        return []
    parts = name if isinstance(name, list) else [name]
    problems: list[str] = []
    for index, part in enumerate(parts):
        here = f"{where}.name" + (f"[{index}]" if isinstance(name, list) else "")
        kind = part.get("type") if isinstance(part, Mapping) else part
        allowed = ALLOWED_NAME_ITEM_OPTIONS.get(kind) if isinstance(kind, str) else None
        if allowed is None:
            problems.append(f"{here}: name item `{kind}` is not allowed")
        else:
            problems.extend(_check_options("name item", here, part, allowed))
    return problems


def _check_features(where: str, card: Mapping[str, Any]) -> list[str]:
    problems: list[str] = []
    for index, feature in enumerate(card.get("features", [])):
        here = f"{where}.features[{index}]"
        allowed = ALLOWED_FEATURE_OPTIONS.get(feature.get("type", ""))
        if allowed is None:
            problems.append(f"{here}: feature type `{feature.get('type')}` is not allowed")
        else:
            problems.extend(_check_options("feature", here, feature, allowed))
        if feature.get("type") == "media-player-playback":
            controls = feature.get("controls")
            if not controls or not set(controls) <= set(TV_CONTROLS):
                problems.append(f"{here}: controls may only be {', '.join(TV_CONTROLS)}")
    return problems


def _check_tv_tile(where: str, card: Mapping[str, Any]) -> list[str]:
    """A card of a media player or remote has no action of its own: the dialog has a power key,
    and a toggle switches on. A tile with the TV's keys also shows only while the TV is ``on``,
    and no picture (concept section 23.2, F1 and F4)."""
    keys = any(f.get("type") == "media-player-playback" for f in card.get("features", []))
    if not keys and not str(card.get("entity", "")).startswith(("media_player.", "remote.")):
        return []
    problems = [
        f"{where}: `{key}` of the card of a media player or remote must be none"
        for key in ("tap_action", "icon_tap_action", "hold_action", "double_tap_action")
        if card.get(key) != NO_ACTION
    ]
    if not keys:
        return problems
    if card.get("show_entity_picture") is not False:
        problems.append(f"{where}: the TV's tile shows no picture")
    on = {"condition": "state", "entity": card.get("entity"), "state": "on"}
    if on not in card.get("visibility", []):
        problems.append(f"{where}: the TV's tile must be shown only while the TV is on")
    return problems


def _check_no_power(where: str, item: Any) -> list[str]:
    """No action anywhere switches a media player or remote on: nothing switches the TV on (F1)."""
    if isinstance(item, Mapping):
        called = [item.get("perform_action"), item.get("service")]
        found = [
            f"{where}: `{name}` is not allowed"
            for name in (
                "media_player.turn_on",
                "media_player.toggle",
                "remote.turn_on",
                "remote.toggle",
            )
            if name in called
        ]
        return found + [p for k, v in item.items() for p in _check_no_power(f"{where}.{k}", v)]
    if isinstance(item, list):
        return [p for i, v in enumerate(item) for p in _check_no_power(f"{where}[{i}]", v)]
    return []


def _check_card(where: str, card: Any) -> list[str]:
    if not isinstance(card, Mapping):
        return [f"{where}: a card must be a mapping"]
    card_type = card.get("type")
    allowed = ALLOWED_CARD_OPTIONS.get(card_type) if isinstance(card_type, str) else None
    if allowed is None:
        return [f"{where}: card type `{card_type}` is not allowed"]
    problems = _check_options("card", where, card, allowed)
    problems.extend(_check_name(where, card))
    problems.extend(_check_features(where, card))
    problems.extend(_check_tv_tile(where, card))
    grid = card.get("grid_options", {})
    if not isinstance(grid, Mapping):
        problems.append(f"{where}.grid_options: expected a mapping")
    else:
        allowed_grid = CALENDAR_GRID_OPTIONS if card_type == "calendar" else ALLOWED_GRID_OPTIONS
        problems.extend(_check_options("grid", f"{where}.grid_options", grid, allowed_grid))
    for index, badge in enumerate(card.get("badges", [])):
        here = f"{where}.badges[{index}]"
        allowed_badge = ALLOWED_BADGE_OPTIONS.get(badge.get("type", ""))
        if allowed_badge is None:
            problems.append(f"{here}: badge type `{badge.get('type')}` is not allowed")
        else:
            problems.extend(_check_options("badge", here, badge, allowed_badge))
            problems.extend(_check_name(here, badge))
    if card_type == "entities":
        for index, row in enumerate(card.get("entities", [])):
            if isinstance(row, Mapping):
                problems.extend(_check_row(f"{where}.entities[{index}]", row))
    if "visibility" in card:
        problems.extend(_check_conditions(f"{where}.visibility", card["visibility"]))
    if card_type == "vertical-stack":
        for index, inner in enumerate(card.get("cards", [])):
            problems.extend(_check_card(f"{where}.cards[{index}]", inner))
    return problems


def _check_row(where: str, row: Mapping[str, Any]) -> list[str]:
    """An entity row, or a special row on the list with the buttons of a `buttons` row."""
    if "type" not in row:
        return _check_options("row", where, row, ALLOWED_ROW_OPTIONS) + _check_name(where, row)
    allowed = ALLOWED_SPECIAL_ROW_OPTIONS.get(row["type"])
    if allowed is None:
        return [f"{where}: row type `{row['type']}` is not allowed"]
    problems = _check_options("row", where, row, allowed)
    for index, button in enumerate(row.get("entities", [])):
        if isinstance(button, Mapping):
            here = f"{where}.entities[{index}]"
            problems.extend(_check_options("button", here, button, ALLOWED_BUTTON_OPTIONS))
            problems.extend(_check_name(here, button))
    return problems


def _check_conditions(where: str, conditions: Any) -> list[str]:
    """The conditions of a `visibility` list, and those inside an `or`."""
    if not isinstance(conditions, list):
        return [f"{where}: expected a list of conditions"]
    problems: list[str] = []
    for index, condition in enumerate(conditions):
        here = f"{where}[{index}]"
        kind = condition.get("condition") if isinstance(condition, Mapping) else None
        allowed = ALLOWED_CONDITION_OPTIONS.get(kind) if isinstance(kind, str) else None
        if allowed is None:
            problems.append(f"{here}: condition `{kind}` is not allowed")
            continue
        problems.extend(_check_options("condition", here, condition, allowed))
        if "conditions" in condition:
            problems.extend(_check_conditions(f"{here}.conditions", condition["conditions"]))
    return problems


def check_dashboard(dashboard: Mapping[str, Any]) -> list[str]:
    """Everything in a dashboard that is not a built-in card, feature, badge or option.

    Returns one message per problem, so an empty list means the dashboard passes.
    """
    problems: list[str] = []
    unknown = set(dashboard) - {"title", "views"}
    problems.extend(f"dashboard: option `{key}` is not allowed" for key in sorted(unknown))
    problems.extend(_check_no_power("dashboard", dashboard))
    for v_index, view in enumerate(dashboard.get("views", [])):
        v_where = f"views[{v_index}]"
        if view.get("type") == "panel":
            problems.extend(_check_options("view", v_where, view, ALLOWED_PANEL_VIEW_OPTIONS))
            cards = view.get("cards", [])
            if len(cards) != 1:
                problems.append(f"{v_where}: a panel view holds exactly one card")
            for c_index, card in enumerate(cards):
                problems.extend(_check_card(f"{v_where}.cards[{c_index}]", card))
            continue
        problems.extend(_check_options("view", v_where, view, ALLOWED_VIEW_OPTIONS))
        if view.get("type") != "sections":
            problems.append(f"{v_where}: view type `{view.get('type')}` is not allowed")
        for s_index, section in enumerate(view.get("sections", [])):
            s_where = f"{v_where}.sections[{s_index}]"
            problems.extend(_check_options("section", s_where, section, ALLOWED_SECTION_OPTIONS))
            for c_index, card in enumerate(section.get("cards", [])):
                problems.extend(_check_card(f"{s_where}.cards[{c_index}]", card))
    return problems


# ---------------------------------------------------------------------------------------------
# Writing YAML
# ---------------------------------------------------------------------------------------------


class _Dumper(yaml.SafeDumper):
    """Block style, no aliases, multi-line text as literal blocks."""

    def ignore_aliases(self, data: Any) -> bool:
        return True


def _represent_str(dumper: yaml.SafeDumper, data: str) -> yaml.ScalarNode:
    style = "|" if "\n" in data else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


_Dumper.add_representer(str, _represent_str)


def render(dashboard: Mapping[str, Any], header: str = "") -> str:
    """The dashboard as the text of ``dashboards/heating.yaml``."""
    body = yaml.dump(
        dashboard,
        Dumper=_Dumper,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        indent=2,
        width=10_000,
    )
    language = _LANGUAGE.get()
    stated = "" if language == texts.ENGLISH else f"{LANGUAGE_LINE}{language}\n"
    return (header or HEADER) + stated + body


def load_lamps(
    path: Path, source: Path, garage: Path | None = None, laundry: Path | None = None
) -> lamp_file.Lamps:
    """Read and validate a ``lamps.yaml`` against the ``heating.yaml`` at ``source`` and the
    ``garage.yaml`` at ``garage`` and the ``laundry.yaml`` at ``laundry``, if any, with the
    validator's own rules (``tools/lamps.py``): neither the garage door's relay nor a machine's
    switch is ever a lamp's tile. A problem is one line."""
    try:
        door = lamp_file.load_garage(garage) if garage is not None else None
        washed = lamp_file.load_laundry(laundry) if laundry is not None else None
        return lamp_file.load(path, lamp_file.load_heating(source), door, washed)
    except lamp_file.LampsError as err:
        raise DashboardError(" ".join(err.errors)) from None


def load_cameras(
    path: Path,
    source: Path,
    garage: Path | None = None,
    lamps: Path | None = None,
    laundry: Path | None = None,
) -> camera_file.Cameras:
    """Read and validate a ``cameras.yaml`` against the ``heating.yaml`` at ``source`` and the
    other files, if any, with the validator's own rules (``tools/cameras.py``). A problem is one
    line."""
    try:
        return camera_file.load(path, source, garage, lamps, laundry)
    except camera_file.CamerasError as err:
        raise DashboardError(" ".join(err.errors)) from None


def load_plan(
    path: Path,
    source: Path,
    lamps: Path | None = None,
    laundry: Path | None = None,
    tv: Path | None = None,
    cameras: Path | None = None,
) -> plan_file.Plan:
    """Read and validate a ``plan.yaml`` against the ``heating.yaml`` at ``source`` and the
    ``lamps.yaml``, ``laundry.yaml``, ``tv.yaml`` and ``cameras.yaml``, if any, with the
    validator's own rules (``tools/plan.py``). A problem is one line."""
    try:
        lit = plan_file.load_lamp_ids(lamps) if lamps is not None else None
        washed = plan_file.load_machine_ids(laundry) if laundry is not None else None
        watching = plan_file.load_camera_ids(cameras) if cameras is not None else None
        heating = plan_file.load_heating(source)
        return plan_file.load(path, heating, lit, washed, has_tv=tv is not None, cameras=watching)
    except plan_file.PlanError as err:
        raise DashboardError(" ".join(err.errors)) from None


def load_files(source: Path, home: Home, paths: Mapping[str, Path | None]) -> Loaded:
    """Read and validate the optional files of ``paths``, by name (``_OPTIONAL_FILES``; ``None``
    or left out: the home does not have it), against the ``heating.yaml`` at ``source``."""
    if unknown := sorted(set(paths) - set(_OPTIONAL_FILES)):
        raise TypeError(f"no such file of a home: {', '.join(unknown)}")
    at = paths.get
    garage, lamps, laundry = at("garage"), at("lamps"), at("laundry")
    cameras, tv, dwd = at("cameras"), at("tv"), at("dwd")
    cost_view = load_costs(path, home) if (path := at("costs")) else None
    door = load_garage(garage) if garage else None
    cooled = load_cooling(path) if (path := at("cooling")) else None
    lit = load_lamps(lamps, source, garage, laundry) if lamps else None
    machines = load_laundry(laundry) if laundry else None
    plan = at("plan")
    placed = load_plan(plan, source, lamps, laundry, tv, cameras) if plan else None
    mail = load_parcels(path) if (path := at("parcels")) else None
    seen = load_cameras(cameras, source, garage, lamps, laundry) if cameras else None
    bins = at("bins")
    days = load_bins(bins) if bins else False
    screen = load_tv(tv, source, placed, lamps) if tv else None
    warned = load_dwd(dwd) if dwd else False
    forecast = load_pollen(dwd) if dwd else False
    batteries = at("batteries")
    lasting = load_batteries(batteries) if batteries else False
    household = at("household")
    shared = load_household(household, source) if household else None
    return Loaded(
        costs=cost_view,
        garage=door,
        cooling=cooled,
        lamps=lit,
        laundry=machines,
        plan=placed,
        parcels=mail is not None,
        parcel_details=bool(mail and mail.get("details_for")),
        cameras=seen,
        bins=days,
        warnings=warned,
        pollen=forecast,
        tv=screen,
        batteries=lasting,
        household=shared,
    )


def _load(source: Path, paths: Mapping[str, Path | None]) -> tuple[Home, Loaded]:
    home = load_home(source)
    return home, load_files(source, home, paths)


def render_file(
    source: Path,
    costs: Path | None = None,
    *,
    language: str = texts.ENGLISH,
    **paths: Path | None,
) -> str:
    """Read a ``heating.yaml`` and the optional files of ``paths`` and return the dashboard
    text."""
    home, files = _load(source, {"costs": costs, **paths})
    with speaking(language):
        return render(build_dashboard(home, files))


def render_wall_file(
    source: Path,
    *,
    language: str = texts.ENGLISH,
    look: Look = WALL,
    **paths: Path | None,
) -> str:
    """The text of ``dashboards/wall.yaml``, or of the ``look``'s file, for the same files;
    only a ``look`` with a plan card shows the plan."""
    home, files = _load(source, paths)
    with speaking(language):
        return render(wall_dashboard(home, files, look), WALL_HEADER)


def render_plan_file(source: Path, *, language: str = texts.ENGLISH, **paths: Path | None) -> str:
    """The text of ``dashboards/floor_plan.yaml`` for the same files."""
    home, files = _load(source, paths)
    with speaking(language):
        return render(plan_dashboard(home, files), WALL_HEADER)


def month_dashboard(home: Home, costs: bool = False, laundry: bool = False) -> dict[str, Any]:
    """The month in numbers (work package 84): the month card alone, filling the view, or without
    ``insights:`` what is missing. The card asks the integrations for the figures; its
    configuration holds only the rooms' pages and which parts exist."""
    card: Card
    if home.insights:
        card = {
            "type": "custom:cave-month-card",
            "language": _LANGUAGE.get(),
            "rooms": [
                {"id": room.id, "page": f"{DASHBOARD_URL}/{room_path(room)}"} for room in home.rooms
            ],
            "costs": costs,
            "laundry": laundry,
            "costs_page": f"{DASHBOARD_URL}/costs",
            "grid_options": {"columns": "full"},
        }
    else:
        card = {"type": "markdown", "content": _as_is(_t("month_no_insights"))}
    title = _t("title_month")
    view = {"title": title, "path": "month", "type": "panel", "cards": [card]}
    dashboard: dict[str, Any] = {"title": title, "views": [view]}
    problems = check_dashboard(dashboard)
    if problems:
        raise DashboardError(
            "the generator produced a card that is not allowed: " + "; ".join(problems)
        )
    return dashboard


def render_month_file(source: Path, *, language: str = texts.ENGLISH, **paths: Path | None) -> str:
    """The text of ``dashboards/month.yaml`` for the same files."""
    # Read and checked as for the other dashboards, so that a file they refuse is refused here.
    home, files = _load(source, paths)
    with speaking(language):
        dashboard = month_dashboard(home, files.costs is not None, files.laundry is not None)
        return render(dashboard, WALL_HEADER)


# ---------------------------------------------------------------------------------------------
# The page "Extras" (work package 102): what is on and where it is set
# ---------------------------------------------------------------------------------------------

EXTRAS_FILE = "extras.yaml"
EXTRAS_PATH = "extras"
# The room rows of the pre-heat and the mould guard, the two whose rooms the generator knows.
_REASONS_ROWS = ("preheat", "mould")


def _switch_state(switch: str, off: str) -> str:
    """The state of a row with a switch of its own. A switch that is neither ``on`` nor ``off``
    is one its integration does not provide."""
    return _fill(
        """\
{% set e = '@ENTITY@' %}{% if states(e) not in ['on', 'off']
%}@~extras_not_running@{%
elif is_state(e, 'on') %}@extras_set_up@ · @extras_acts@{%
else %}@extras_set_up@ · @OFF@{% endif %}""",
        ENTITY=switch,
        OFF=_raw(f"extras_{off}"),
    )


def _running_state(entity: str) -> str:
    """The state of a row whose integration is asked by one of its entities. Missing, or only
    restored from the registry, means that nothing provides it; a device that is out of reach
    leaves its entity unavailable and is no reason to say so."""
    return _fill(
        """\
{% set e = '@ENTITY@' %}{%
if states[e] is none or state_attr(e, 'restored')
%}@~extras_not_running@{%
else %}@extras_set_up@{% endif %}""",
        ENTITY=entity,
    )


def _helper_state(helper: str) -> str:
    """Set or empty, never the helper's value."""
    return _fill(
        """\
{% if states('@ENTITY@') | trim
in ['', 'unknown', 'unavailable'] %}@extras_not_set_up@{% else %}@extras_set_up@{% endif %}""",
        ENTITY=helper,
    )


def _code(text: str) -> str:
    return f"`{text}`"


def _extras_rooms(row_id: str, home: Home) -> list[str]:
    """Which rooms take part in the pre-heat or the mould guard, and why the others do not."""
    takes: list[str] = []
    others: list[str] = []
    rooms: Sequence[Room | WatchedRoom] = (
        home.rooms if row_id == "preheat" else (*home.rooms, *home.watched_rooms)
    )
    for room in rooms:
        if isinstance(room, Room) and row_id == "preheat":
            taking, reason = room.takes_part, "no_schedule"
            if room.preheat is False:
                reason = "left_out"
            elif room.schedule:
                reason = "other_schedule"
        else:
            taking, reason = room.mould_guarded, "no_humidity"
            if room.mould is False:
                reason = "left_out"
            elif room.temperature_sensor is None:
                reason = "no_temperature"
        name = _as_is(markdown_text(room.name))
        if taking:
            takes.append(name)
        else:
            others.append(
                _raw("extras_room_reason", room=name, reason=_raw(f"extras_reason_{reason}"))
            )
    lines = [] if takes else [_raw("extras_nothing_to_do")]
    if takes:
        lines.append(_raw("extras_takes_part", wrap=True, rooms=", ".join(takes)))
    if others:
        lines.append(_raw("extras_not_taking_part", wrap=True, rooms=", ".join(others)))
    return lines


def _extras_row(row: features.Row, files: features.Files, home: Home) -> str:
    """One option as a paragraph: name and state, sentence, what to do, where it is set."""
    name = f"**{_as_is(_t(f'extras_{row.id}_name'))}**"
    sentence = _raw(f"extras_{row.id}_what", wrap=True)
    guide = _raw("extras_guide", guide=_code(row.guide))
    if row.group == "elsewhere":
        return "\n".join([name, sentence, f"{_code(row.setting)} · {guide}"])
    if row.group == "people":
        where = [f"cave/{row.file}.yaml", row.key] if row.file else [row.key]
        return "\n".join([name, sentence, f"{', '.join(map(_code, where))} · {guide}"])
    if row.helper is not None:
        head = f"{name} · {_helper_state(row.helper)}"
        return "\n".join([head, sentence, f"{_code(row.helper)} · {guide}"])
    on = features.configured(row, files)
    entity = features.running_entity(row, files)
    if not on:
        state = _raw("extras_not_set_up")
    elif row.switch is not None:
        state = _switch_state(row.switch, row.off)
    elif entity is not None:
        state = _running_state(entity)
    else:
        state = _raw("extras_set_up")
    lines = [f"{name} · {state}", sentence]
    file = _code(f"cave/{row.file}.yaml")
    if not on:
        if missing := features.unmet(row, files):
            what = [
                features.NEEDS[need][0] or _raw(f"extras_need_{need}", wrap=True)
                for need in missing
            ]
            lines.append(_raw("extras_needs", what=", ".join(what)))
        elif row.block:
            line = _code(f"{row.key}: {{}}")
            if features.empty_key(row, files):
                lines.append(
                    _raw("extras_empty_key", wrap=True, key=_code(f"{row.key}:"), line=line)
                )
            else:
                lines.append(_raw("extras_line", line=line, file=file))
    else:
        if row.id in _REASONS_ROWS:
            lines += _extras_rooms(row.id, home)
        elif features.of_a_room(row):
            names = [
                _as_is(markdown_text(str(room.get("name", ""))))
                for room in features.places(row, files)
            ]
            lines.append(_raw("extras_rooms_in", wrap=True, rooms=", ".join(names)))
        if row.id == "window_on_leaving" and features.configured(
            features.BY_ID["leaving_note"], files
        ):
            lines.append(_raw("extras_replaced_by_note", wrap=True))
        if row.more:
            lines.append(_raw(row.more, wrap=True))
    where_is = f"{file}, {_code(row.key)}" if row.key else file
    return "\n".join([*lines, f"{where_is} · {guide}"])


def extras_dashboard(home: Home, files: features.Files) -> dict[str, Any]:
    """The page "Extras": markdown only, so that nothing on it can switch anything; the one tap
    it takes leads to "More", where the switches are."""
    intro = "\n\n".join(
        [
            f"## {_as_is(_t('extras_heading'))}",
            "\n".join(
                [
                    _raw("extras_as_of", wrap=True),
                    _raw("extras_how", wrap=True),
                    _raw("extras_overview", wrap=True),
                ]
            ),
        ]
    )
    sections = [
        _section(
            [
                {"type": "markdown", "content": intro},
                _link(_t("extras_switches"), _t("extras_switches_text"), MORE_PATH),
            ]
        )
    ]
    notes = {"people": "extras_people_note", "ha": "extras_ha_note"}
    notes["elsewhere"] = "extras_elsewhere_note"
    for group in ("heating", "files", "people", "ha", "elsewhere"):
        parts = [f"## {_as_is(_t(f'extras_group_{group}'))}"]
        if group in notes:
            parts.append(_raw(notes[group], wrap=True))
        parts += [
            _extras_row(row, files, home)
            for row in features.ROWS
            if row.group == group and features.listed(row, files)
        ]
        sections.append(_section([{"type": "markdown", "content": "\n\n".join(parts)}]))
    title = _t("title_extras")
    view = {"title": title, "path": EXTRAS_PATH, "type": "sections", "sections": sections}
    dashboard: dict[str, Any] = {"title": title, "views": [view]}
    problems = check_dashboard(dashboard)
    if problems:
        raise DashboardError(
            "the generator produced a card that is not allowed: " + "; ".join(problems)
        )
    return dashboard


def render_extras_file(
    source: Path, others: Mapping[str, Path], language: str = texts.ENGLISH
) -> str:
    """The text of ``dashboards/extras.yaml``; ``others`` are the applied optional files by
    name."""
    files = {
        name: cast(dict[str, Any], yaml.safe_load(path.read_text(encoding="utf-8")) or {})
        for name, path in {"heating": source, **others}.items()
    }
    home = load_home(source)
    with speaking(language):
        return render(extras_dashboard(home, files), WALL_HEADER)


def extras_failed(language: str) -> str:
    """The page when it cannot be made: written without the generator's own helpers, any of
    which may be what failed."""
    note = json.dumps(texts.TEXTS["extras_failed"][language], ensure_ascii=False)
    title = json.dumps(texts.TEXTS["title_extras"][language], ensure_ascii=False)
    return (
        f"title: {title}\nviews:\n- title: {title}\n  path: {EXTRAS_PATH}\n  cards:\n"
        f"  - type: markdown\n    content: {note}\n"
    )


def _write_extras(args: argparse.Namespace, output: Path) -> None:
    """Make and write the page. An error here holds back no other file (work package 102): the
    page then says that it could not be made. Only the error's type is printed, since its words
    may quote the home's files."""
    others = {name: path for name in _OPTIONAL_FILES if (path := getattr(args, name)) is not None}
    try:
        text = render_extras_file(args.source, others, args.language)
    except Exception as err:
        sys.stderr.write(
            f"render_dashboard: the page Extras could not be made: {type(err).__name__}\n"
        )
        text = extras_failed(args.language)
    try:
        _write_atomically(output.with_name(EXTRAS_FILE), text)
    except OSError as err:
        sys.stderr.write(f"render_dashboard: cannot write {EXTRAS_FILE}: {type(err).__name__}\n")


def automation_files(
    source: Path, lamps: Path | None = None, **paths: Path | None
) -> dict[str, str]:
    """The files of the directory of generated automations, by name, for a ``heating.yaml`` and
    the applied ``lamps.yaml``, if there is one: B3's automations, the remote's, the dusk rule's
    and the buttons' in ``lamps.yaml`` while the file has a lamp; the cameras' rules C1 to C5 in
    ``cameras.yaml`` while the applied ``cameras.yaml`` has a camera; the TV's (rules F1, F8 to
    F11 and F13 to F17) in ``tv.yaml`` with an applied ``tv.yaml``; the hourly asking of the
    calendars in ``household.yaml`` while the applied ``household.yaml`` names one."""
    _, loaded = _load(source, {"lamps": lamps, **paths})
    files: dict[str, str] = {}
    looked: tuple[str, ...] = ()
    switched: tuple[str, ...] = ()
    applied = loaded.lamps
    if applied is not None:
        looked = tuple(lamp.entity for lamp in applied.lived_in)
        switched = tuple(lamp.entity for lamp in applied.off_when_away)
        found = lamp_file.automations(applied)
        if found:
            files[lamp_file.AUTOMATIONS_FILE] = lamp_file.render_automations(found)
    if loaded.cameras is not None and (items := camera_file.automations(loaded.cameras, looked)):
        files[camera_file.AUTOMATIONS_FILE] = camera_file.render_automations(items)
    if loaded.tv is not None:
        at_home = tv_file.household_of(tv_file.read_file(source))
        screen = tv_file.automations(loaded.tv, at_home, switched, looked, applied)
        files[tv_file.AUTOMATIONS_FILE] = tv_file.render_automations(screen)
    if loaded.household is not None and (asking := household_file.automations(loaded.household)):
        files[household_file.AUTOMATIONS_FILE] = household_file.render_automations(asking)
    return files


def write_automations(directory: Path, files: Mapping[str, str]) -> None:
    """Make ``directory``, which only the generator writes, hold exactly ``files``.

    Each file is written in one step with mode 0644 unless it already holds exactly these bytes,
    so that Home Assistant never reads half a file. Every other ``*.yaml`` in it is removed, and so
    is a temporary file a cut-off write left (``.<name>.*``): Home Assistant's
    ``!include_dir_merge_list`` reads every ``*.yaml`` there, also one an earlier release named
    differently. A missing directory is made only when there is something to write: a home
    without lamps has none, which Home Assistant reads as no automation. A subdirectory is left
    as it is: the include reads the ``*.yaml`` in it too, so ``cave`` refuses to count the
    directory as what the generator made and says so (``ops/cave_ops/lamps.py``,
    ``generated_files``).
    """
    if files:
        directory.mkdir(parents=True, exist_ok=True)
    elif not directory.is_dir():
        return
    for name, text in files.items():
        _write_atomically(directory / name, text)
    for entry in sorted(directory.iterdir()):
        stale = (entry.suffix == ".yaml" and entry.name not in files) or any(
            entry.name.startswith(f".{name}.")
            for name in (
                *files,
                lamp_file.AUTOMATIONS_FILE,
                camera_file.AUTOMATIONS_FILE,
                tv_file.AUTOMATIONS_FILE,
                household_file.AUTOMATIONS_FILE,
            )
        )
        if stale and (entry.is_symlink() or entry.is_file()):
            entry.unlink()


def _write_atomically(target: Path, text: str) -> None:
    """Replace ``target`` in one step, so Home Assistant never reads half a file.

    A file that already holds exactly these bytes with mode 0644 is left alone: Home Assistant
    reads a dashboard in YAML mode again whenever its file is newer than what it read, and then
    reloads it in every open browser, which an unchanged dashboard must not cause.
    """
    try:
        unchanged = (
            target.read_bytes() == text.encode("utf-8") and target.stat().st_mode & 0o777 == 0o644
        )
    except OSError:
        unchanged = False
    if unchanged:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        Path(temporary).chmod(0o644)
        Path(temporary).replace(target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def main(argv: Sequence[str] | None = None) -> int:
    """Command-line entry point; returns the exit status."""
    parser = argparse.ArgumentParser(
        description="Generate the heating dashboard from a heating.yaml.",
    )
    parser.add_argument("source", type=Path, help="the heating.yaml to read")
    parser.add_argument(
        "output", type=Path, help="the dashboard file to write; `-` writes to standard output"
    )
    parser.add_argument(
        "--costs",
        type=Path,
        help="the applied costs.yaml: adds the costs view (concept section 15.8)",
    )
    parser.add_argument(
        "--garage", type=Path, help="the garage door's garage.yaml, for the door's card"
    )
    parser.add_argument(
        "--cooling",
        type=Path,
        help="the applied cooling.yaml: adds a card per cooled room (concept section 14)",
    )
    parser.add_argument(
        "--lamps",
        type=Path,
        help="the applied lamps.yaml: adds a tile per lamp and the remote's mapping, and with "
        "--automations the automations of rule B3, of the remote and of rule B9 for each lamp "
        "with dusk (concept section 18)",
    )
    parser.add_argument(
        "--cameras",
        type=Path,
        help="the applied cameras.yaml: adds a card per camera and the buttons of the plan's "
        "cameras, and with --automations the "
        "automations of concept section 20",
    )
    parser.add_argument(
        "--laundry",
        type=Path,
        help="the applied laundry.yaml: adds the laundry's card (concept section 17)",
    )
    parser.add_argument(
        "--parcels",
        type=Path,
        help="the applied parcels.yaml: adds the parcels' cards (concept section 19)",
    )
    parser.add_argument(
        "--bins",
        type=Path,
        help="the applied bins.yaml: adds the bin days' cards (concept section 21)",
    )
    parser.add_argument(
        "--batteries",
        type=Path,
        help="the applied batteries.yaml: adds the battery forecast's card (concept section 6)",
    )
    parser.add_argument(
        "--dwd",
        type=Path,
        help="the applied dwd.yaml: adds the weather warnings' cards (concept section 22)",
    )
    parser.add_argument(
        "--tv",
        type=Path,
        help="the applied tv.yaml: adds the TV's card, and with --automations the automations of "
        "concept section 23",
    )
    parser.add_argument(
        "--household",
        type=Path,
        help="the applied household.yaml: adds the shopping list and the appointments, and with "
        "--automations the hourly asking of the calendars (concept section 24)",
    )
    parser.add_argument(
        "--plan",
        type=Path,
        help="the applied plan.yaml: adds the plan view, the floor plan card",
    )
    parser.add_argument(
        "--automations",
        type=Path,
        help="the directory of generated automations, which only the generator writes: it "
        "holds the lamps' automations with --lamps, the cameras' with --cameras, the TV's with "
        "--tv, the calendars' with --household, and none of "
        "the generator's files without",
    )
    parser.add_argument(
        "--language",
        choices=texts.LANGUAGES,
        default=texts.ENGLISH,
        help="the language of the generator's texts, numbers and dates",
    )
    args = parser.parse_args(argv)
    source = cast(Path, args.source)
    language = cast(str, args.language)
    paths = {name: cast(Path | None, getattr(args, name)) for name in _OPTIONAL_FILES}
    try:
        _SAID.set(set())  # a left-out file is said once a run
        # Everything is made before anything is written: a lamps.yaml the generator refuses
        # leaves both the dashboard and the automations as they were.
        text = render_file(source, language=language, **paths)
        files = automation_files(source, **paths) if args.automations is not None else None
        if str(args.output) == "-":
            sys.stdout.write(text)
        else:
            # All are made before any is written; the wall card's lie beside the heating's.
            walls = {
                look.file: render_wall_file(source, language=language, look=look, **paths)
                for look in (WALL, NEON)
            }
            floor_plan = render_plan_file(source, language=language, **paths)
            month = render_month_file(source, language=language, **paths)
            for name, wall in walls.items():
                _write_atomically(args.output.with_name(name), wall)
            _write_atomically(args.output.with_name(MONTH_FILE), month)
            _write_atomically(args.output.with_name(FLOOR_PLAN_FILE), floor_plan)
            _write_atomically(args.output, text)
    except DashboardError as err:
        sys.stderr.write(f"render_dashboard: {err}\n")
        return 1
    except OSError as err:
        sys.stderr.write(f"render_dashboard: cannot write {args.output}: {err}\n")
        return 1
    if files is not None:
        try:
            write_automations(cast(Path, args.automations), files)
        except OSError as err:
            sys.stderr.write(f"render_dashboard: cannot write {args.automations}: {err}\n")
            return 1
    if str(args.output) != "-":
        _write_extras(args, args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
