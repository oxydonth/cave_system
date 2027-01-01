"""The table of the page "Extras" (work package 102, ``/cave-extras``): every optional part of
the system, where it is set, what it needs first and how the page can tell that it runs; and, for
every key a home file, a helper or ``.env`` can hold, the row it belongs to or why it is none.

``render_dashboard.py`` makes the page from ``ROWS`` and the applied copies. The page is an
overview: it shows states and names places, and offers no switch, no action and no line to paste
beyond ``key: {}``. ``tests/tools/test_extras.py`` holds the classification below against the
validators' key sets and classes, the packages' helpers and ``.env``'s variables: a new one fails
there until it is in a row or in the list of what is no option.

This module imports nothing but the standard library.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final

# The heating's entity that exists in every home with the integration running (concept 5.2).
HEATING_RUNS: Final = "select.cave_home_mode"

Files = Mapping[str, Mapping[str, Any]]
"""The applied files of a home by name (``heating`` and any optional one), as parsed."""


@dataclass(frozen=True)
class Row:
    """One optional part of the system."""

    id: str
    """The key of its texts: ``extras_<id>_name`` and ``extras_<id>_what``."""
    guide: str
    """The guide that says how to set it up."""
    file: str | None = None
    """The home file it is set in, without ``.yaml``; ``None``: not in a home file."""
    key: str = ""
    """The key shown to the owner, ``window_reminder.guess``; empty for a whole file."""
    group: str = "heating"
    """``heating``, ``files``, ``people``, ``ha`` or ``elsewhere``."""
    needs: tuple[str, ...] = ()
    """What has to be there first (``NEEDS``)."""
    block: bool = False
    """Whether ``key: {}`` is enough, so the page may show that line."""
    default_on: bool = False
    """A key that is on unless it says ``false``, while the block that holds it is there."""
    path: tuple[str, ...] = ()
    """Where the file holds it, if not the dotted ``key``; ``*`` is every item of a list."""
    also: tuple[str, ...] = ()
    """Another file and a path in it that set the row up too."""
    wanted: object = None
    """The value that counts as set up; ``None``: anything but nothing, ``false`` or empty."""
    off_value: str = ""
    """A value that counts as not set up, such as ``none``."""
    switch: str | None = None
    """Its own switch, whose state the page shows."""
    off: str = "switched_off"
    """The word for the switch off: ``switched_off``, ``learns_only`` or ``warns_only``."""
    runs: str | None = None
    """An entity its integration always has while it runs; ``None``: nothing to ask."""
    helper: str | None = None
    """The helper that sets it, for a row of the group ``ha``."""
    setting: str = ""
    """What is set on the server or on a device, for a row of the group ``elsewhere``."""
    more: str = ""
    """A further sentence shown while it is set up (a key of the text table)."""


def _heating(row_id: str, key: str, guide: str, **more: Any) -> Row:
    # One line per integration (rule B2): a block's row asks whether the heating runs, or its own
    # entity; an option inside a block leaves that to the block's row.
    if more.get("block"):
        more.setdefault("runs", HEATING_RUNS)
    return Row(row_id, guide, file="heating", key=key, **more)


def _file(row_id: str, guide: str, **more: Any) -> Row:
    return Row(row_id, guide, file=row_id, group="files", **more)


def _in_file(row_id: str, file: str, key: str, guide: str, **more: Any) -> Row:
    return Row(row_id, guide, file=file, key=key, group="files", **more)


def _person(row_id: str, key: str, guide: str, file: str = "") -> Row:
    """A row about a person (rule S1): name, sentence and guide, never a state."""
    return Row(row_id, guide, file=file or None, key=key, group="people")


def _elsewhere(row_id: str, setting: str, guide: str) -> Row:
    return Row(row_id, guide, group="elsewhere", setting=setting)


_HEATING_GUIDE: Final = "docs/dashboard-and-notifications.md"
_OPERATIONS: Final = "docs/operations.md"
_SHOPPING_GUIDE: Final = "docs/shopping-list.md"

ROWS: Final[tuple[Row, ...]] = (
    # --- heating.yaml -----------------------------------------------------------------------
    _heating("insights", "insights", _HEATING_GUIDE, block=True),
    _heating("insights_summary", "insights.summary", _HEATING_GUIDE, needs=("insights",),
             default_on=True),
    _heating("preheat", "preheat", _HEATING_GUIDE, block=True, switch="switch.cave_preheat",
             off="learns_only", runs=None),
    _heating("holiday", "holiday", _HEATING_GUIDE, block=True, runs="sensor.cave_holiday"),
    _heating("holiday_calendar", "holiday.calendar", _HEATING_GUIDE, needs=("holiday",)),
    _heating("days_off", "days_off", _HEATING_GUIDE, block=True,
             runs="switch.cave_day_off_tomorrow"),
    _heating("public_holidays", "days_off.public_holidays", _HEATING_GUIDE,
             needs=("days_off",)),
    _heating("guest_mode", "guest_mode", "docs/phone-and-remote.md"),
    _heating("guest_new_device", "guest_mode.ask_new_devices", "docs/phone-and-remote.md",
             needs=("guest_mode",)),
    _heating("mould", "mould", _HEATING_GUIDE, block=True,
             switch="switch.cave_mould_protection", off="warns_only", runs=None),
    _heating("window_reminder", "window_reminder", _HEATING_GUIDE, block=True,
             switch="switch.cave_window_reminder", runs=None, more="extras_window_off"),
    _heating("window_on_leaving", "window_reminder.on_leaving", _HEATING_GUIDE,
             needs=("window_reminder",), default_on=True),
    _heating("window_detection_reminder", "window_reminder.detection", _HEATING_GUIDE,
             needs=("window_reminder",)),
    _heating("window_guess", "window_reminder.guess", _HEATING_GUIDE,
             needs=("window_reminder",)),
    _heating("window_guess_shared", "window_reminder.guess_shared", _HEATING_GUIDE,
             needs=("window_guess",)),
    _heating("window_other_rooms", "window_reminder.other_rooms", _HEATING_GUIDE,
             needs=("window_reminder",)),
    _heating("summer", "summer", _HEATING_GUIDE, block=True, needs=("outdoor_temperature",),
             runs="sensor.cave_season"),
    _heating("summer_hints", "summer_hints", _HEATING_GUIDE, block=True,
             needs=("outdoor_temperature",), switch="switch.cave_summer_hints", runs=None),
    _heating("summer_hints_weather", "summer_hints.weather", _HEATING_GUIDE,
             needs=("summer_hints",)),
    _heating("dry_air", "dry_air", _HEATING_GUIDE, block=True,
             needs=("outdoor_temperature", "mould"), switch="switch.cave_dry_air", runs=None),
    _heating("airing_reminder", "airing_reminder", _HEATING_GUIDE, block=True,
             needs=("outdoor_temperature", "outdoor_humidity", "mould"),
             switch="switch.cave_airing_reminder", runs=None),
    _heating("radiator_check", "radiator_check", _HEATING_GUIDE, block=True,
             needs=("preheat", "insights", "outdoor_temperature")),
    _heating("leaving_note", "leaving_note", _HEATING_GUIDE, block=True, needs=("presence",),
             switch="switch.cave_leaving_note", runs=None, more="extras_leaving_off"),
    _heating("leaving_machines", "leaving_note.machines", _HEATING_GUIDE,
             needs=("leaving_note", "laundry"), default_on=True),
    _heating("leaving_also", "leaving_note.also", _HEATING_GUIDE, needs=("leaving_note",)),
    _heating("presence", "presence", "docs/install.md"),
    _heating("outdoor_temperature", "outdoor_temperature", "docs/install.md"),
    _heating("outdoor_humidity", "outdoor_humidity", _HEATING_GUIDE,
             needs=("outdoor_temperature",)),
    _heating("watched_rooms", "watched_rooms", _HEATING_GUIDE),
    _heating("window_detection", "rooms: window_detection", _HEATING_GUIDE,
             needs=("window_detection_reader",), path=("rooms", "*", "window_detection")),
    _heating("sensor_correction", "rooms: sensor_correction", _HEATING_GUIDE,
             needs=("correctable_room",), path=("rooms", "*", "sensor_correction"),
             wanted=True),
    _heating("full_warmup", "rooms: full_warmup", _HEATING_GUIDE,
             needs=("sensor_correction",), path=("rooms", "*", "full_warmup"), wanted=True),
    _heating("damp_in_summer", "rooms: damp_in_summer", _HEATING_GUIDE,
             needs=("summer_hints", "outdoor_humidity", "room_sensors"),
             path=("*rooms", "*", "damp_in_summer"), wanted=True),
    _heating("follows_away", "rooms: follows_away: false", _HEATING_GUIDE,
             path=("rooms", "*", "follows_away"), wanted=False),
    _heating("guest_rooms", "rooms: guest_mode: false", "docs/phone-and-remote.md",
             needs=("guest_mode",), path=("rooms", "*", "guest_mode"), wanted=False),
    # --- the other files --------------------------------------------------------------------
    _file("costs", "docs/costs.md", runs="sensor.cave_costs_home_units_last_month"),
    _in_file("costs_cooling", "costs", "cooling", "docs/costs.md"),
    _in_file("costs_electricity", "costs", "electricity", "docs/costs.md"),
    _in_file("costs_radio", "costs", "radio", "docs/costs.md"),
    _in_file("costs_changes", "costs", "changes", "docs/costs.md"),
    _file("garage", "docs/garage-door.md", runs="cover.cave_garage_door"),
    _in_file("garage_arrival", "garage", "arrival", "docs/garage-door.md"),
    _file("cooling", "docs/cooling.md", runs="climate.cave_cooling_{rooms}"),
    _in_file("cooling_care", "cooling", "rooms: care", "docs/cooling.md",
             path=("rooms", "*", "care")),
    _file("lamps", "docs/lamps.md"),
    _in_file("good_night", "lamps", "good_night", "docs/lamps.md", block=True,
             needs=("lamp",)),
    _in_file("stays_on", "lamps", "good_night.stays_on", "docs/lamps.md",
             needs=("good_night",)),
    _in_file("remote", "lamps", "remote", "docs/lamps.md"),
    _in_file("dusk", "lamps", "lamps: dusk", "docs/lamps.md", path=("lamps", "*", "dusk")),
    _in_file("lived_in", "lamps", "lamps: lived_in", "docs/lamps.md",
             path=("lamps", "*", "lived_in")),
    _in_file("off_when_away", "lamps", "lamps: off_when_away", "docs/lamps.md",
             path=("lamps", "*", "off_when_away"), default_on=True),
    _file("laundry", "docs/laundry.md", runs="sensor.cave_laundry_{machines}"),
    _in_file("laundry_care", "laundry", "machines: care", "docs/laundry.md",
             path=("machines", "*", "care")),
    _in_file("short_run", "laundry", "machines: tell_short_run", "docs/laundry.md",
             path=("machines", "*", "tell_short_run"), wanted=True),
    _in_file("remind_after", "laundry", "machines: remind_after", "docs/laundry.md",
             path=("machines", "*", "remind_after")),
    _in_file("run_cost", "laundry", "price_entity", "docs/laundry.md"),
    _file("parcels", "docs/parcels.md", runs="sensor.cave_parcels"),
    _file("cameras", "docs/cameras.md"),
    _in_file("camera_live", "cameras", "cameras: live", "docs/cameras.md",
             path=("cameras", "*", "live")),
    _in_file("camera_offline", "cameras", "cameras: network", "docs/cameras.md",
             path=("cameras", "*", "network")),
    _file("bins", "docs/bins.md", runs="sensor.cave_bins"),
    _in_file("bins_form", "bins", "form", "docs/bins.md"),
    _file("dwd", "docs/weather-warnings.md", runs="sensor.cave_weather_warnings"),
    _file("batteries", _HEATING_GUIDE, runs="sensor.cave_batteries"),
    _in_file("battery_types", "batteries", "types", _HEATING_GUIDE),
    _file("tv", "docs/tv.md"),
    _in_file("tv_room", "tv", "room", "docs/tv.md", also=("plan", "floors", "*", "tv")),
    _in_file("tv_messages", "tv", "notify", "docs/tv.md"),
    _in_file("tv_welcome", "tv", "welcome", "docs/tv.md", switch="input_boolean.cave_tv_welcome"),
    _in_file("tv_playlist", "tv", "welcome.playlist", "docs/tv.md", needs=("welcome",)),
    _in_file("tv_receiver", "tv", "receiver", "docs/tv.md"),
    _in_file("tv_film_lamp", "tv", "film_lamp", "docs/tv.md", needs=("lamp",)),
    _in_file("tv_off_leaving", "tv", "off_when_leaving", "docs/tv.md"),
    _file("plan", _HEATING_GUIDE),
    _file("household", _SHOPPING_GUIDE),
    _in_file("shopping", "household", "shopping", _SHOPPING_GUIDE),
    _in_file("shopping_wall", "household", "shopping_on_wall", _SHOPPING_GUIDE,
             needs=("shopping",), default_on=True),
    _in_file("appointments", "household", "calendars", _SHOPPING_GUIDE),
    _in_file("appointments_wall", "household", "appointments_on_wall", _SHOPPING_GUIDE,
             needs=("appointments",), off_value="none"),
    # --- about persons: never a state ---------------------------------------------------------
    _person("recipients", "recipients", _HEATING_GUIDE),
    _person("pollen", "pollen", "docs/weather-warnings.md", file="dwd"),
    _person("details_for", "details_for", "docs/parcels.md", file="parcels"),
    # --- set in Home Assistant ----------------------------------------------------------------
    Row("phone_messages", "docs/phone-and-remote.md", group="ha",
        helper="input_text.cave_notify_service"),
    Row("daily_summary", _HEATING_GUIDE, group="ha",
        helper="input_text.cave_notify_summary_at"),
    # --- set up on the server or on a device: never a state -----------------------------------
    _elsewhere("alerts", "CAVE_ALERT_URL", _OPERATIONS),
    _elsewhere("silence", "CAVE_SILENCE_URL", "docs/server-silent.md"),
    _elsewhere("plug", "shelly/server-silent.js", "docs/server-silent.md"),
    _elsewhere("auto_update", "CAVE_AUTO_UPDATE", _OPERATIONS),
    _elsewhere("backup_copy", "CAVE_BACKUP_COPY_TO", _OPERATIONS),
    _elsewhere("offsite", "CAVE_OFFSITE_TO", "docs/offsite.md"),
    _elsewhere("weather_location", "CAVE_WEATHER_LOCATION", "docs/install.md"),
    _elsewhere("fritz", "CAVE_FRITZ_HOST", "docs/install.md"),
    _elsewhere("zigbee", "COMPOSE_PROFILES", "docs/pairing.md"),
    _elsewhere("radio_receiver", "CAVE_WMBUS_RECEIVER", "docs/costs.md"),
    _elsewhere("bluetooth", "compose.bluetooth.yaml", "docs/bluetooth-sensors.md"),
)  # fmt: skip

BY_ID: Final = {row.id: row for row in ROWS}

# ---------------------------------------------------------------------------------------------
# What a row needs first: whether it is there. A row's id may be a need too (its own key).
# ---------------------------------------------------------------------------------------------


def _rooms(files: Files, watched: bool = False) -> list[Mapping[str, Any]]:
    heating = files.get("heating", {})
    keys = ("rooms", "watched_rooms") if watched else ("rooms",)
    return [room for key in keys for room in heating.get(key) or [] if isinstance(room, Mapping)]


def _block(name: str) -> Callable[[Files], bool]:
    return lambda files: files.get("heating", {}).get(name) is not None


def _correctable(files: Files) -> bool:
    return any(
        room.get("temperature_sensor")
        and not any(trv.get("external_temperature") for trv in room.get("trvs") or [])
        for room in _rooms(files)
    )


NEEDS: Final[Mapping[str, tuple[str, Callable[[Files], bool]]]] = {
    **{
        name: (f"`{name}`", _block(name))
        for name in (
            "insights", "preheat", "holiday", "mould", "window_reminder", "summer_hints",
            "leaving_note", "guest_mode", "days_off", "outdoor_temperature", "outdoor_humidity",
        )
    },
    "presence": ("`presence`", lambda files: bool(files.get("heating", {}).get("presence"))),
    "window_guess": (
        "`window_reminder.guess`",
        lambda files: (files.get("heating", {}).get("window_reminder") or {}).get("guess") is True,
    ),
    "window_detection_reader": (
        "`insights` / `preheat` / `window_reminder`",
        lambda files: any(_block(n)(files) for n in ("insights", "preheat", "window_reminder")),
    ),
    "correctable_room": ("", _correctable),
    "sensor_correction": (
        "`rooms: sensor_correction`",
        lambda files: any(room.get("sensor_correction") is True for room in _rooms(files)),
    ),
    "room_sensors": (
        "",
        lambda files: any(
            room.get("temperature_sensor") and room.get("humidity_sensor")
            for room in _rooms(files, watched=True)
        ),
    ),
    "laundry": (
        "`cave/laundry.yaml`",
        lambda files: bool(files.get("laundry", {}).get("machines")),
    ),
    "lamp": ("", lambda files: bool(files.get("lamps", {}).get("lamps"))),
    "good_night": (
        "`good_night`",
        lambda files: files.get("lamps", {}).get("good_night") is not None,
    ),
    "welcome": ("`welcome`", lambda files: files.get("tv", {}).get("welcome") is not None),
    "shopping": ("`shopping`", lambda files: bool(files.get("household", {}).get("shopping"))),
    "appointments": (
        "`calendars`",
        lambda files: bool(files.get("household", {}).get("calendars")),
    ),
}  # fmt: skip
"""Per need, how the page names it (empty: a sentence of the text table, ``extras_need_<need>``)
and whether it is met. The names are those of the validators' own messages."""


def unmet(row: Row, files: Files) -> list[str]:
    """The needs of ``row`` that are not met, in its order."""
    return [need for need in row.needs if not NEEDS[need][1](files)]


def _values(node: Any, path: tuple[str, ...]) -> list[Any]:
    """Every value at ``path``; ``*`` is every item of a list, a missing key gives ``None``."""
    if not path:
        return [node]
    step, rest = path[0], path[1:]
    if step == "*":
        return [found for item in node or [] for found in _values(item, rest)]
    return _values(node.get(step) if isinstance(node, Mapping) else None, rest)


def path_of(row: Row) -> tuple[str, ...]:
    return row.path or tuple(row.key.split("."))


def of_a_room(row: Row) -> bool:
    """Whether ``row`` is set per room of ``heating.yaml``."""
    return row.file == "heating" and bool(row.path) and row.path[0] in ("rooms", "*rooms")


def places(row: Row, files: Files) -> list[Mapping[str, Any]]:
    """For a row of a room: the rooms that have it, in the order of the file."""
    keys = ("rooms", "watched_rooms") if row.path and row.path[0] == "*rooms" else ("rooms",)
    heating = files.get("heating", {})
    key = row.path[-1]
    return [
        room
        for name in keys
        for room in heating.get(name) or []
        if isinstance(room, Mapping) and _counts(row, room.get(key))
    ]


def _counts(row: Row, value: Any) -> bool:
    if row.wanted is not None:
        return value is row.wanted
    return value not in (None, False) and value not in ([], "", row.off_value)


def configured(row: Row, files: Files) -> bool:
    """Whether the applied files set ``row`` up (never asked of a row without a state)."""
    if row.file is None or row.file not in files:
        return False
    data = files[row.file]
    if row.also and any(_counts(row, v) for v in _values(files.get(row.also[0]), row.also[1:])):
        return True
    if not row.key:
        return True
    if of_a_room(row):
        return bool(places(row, files))
    path = path_of(row)
    if row.default_on:
        # On unless it says false, while what holds it and what it needs are there.
        if unmet(row, files):
            return False
        holders = _values(data, path[:-1])
        return any(
            isinstance(holder, Mapping) and holder.get(path[-1]) is not False for holder in holders
        )
    if row.block:
        return _values(data, path)[0] is not None
    return any(_counts(row, value) for value in _values(data, path))


def empty_key(row: Row, files: Files) -> bool:
    """Whether a block's key is written without a value (``mould:``), which a second line of the
    same key would be refused for."""
    data = files.get(row.file or "", {})
    return row.block and row.key in data and data[row.key] is None


def listed(row: Row, files: Files) -> bool:
    """FE8: an option of a file that is not there is not listed, but the file itself is, and a
    row about persons only with its file."""
    if row.group == "files" and row.key:
        return row.file in files
    if row.group == "people" and row.file is not None:
        return row.file in files
    return True


def running_entity(row: Row, files: Files) -> str | None:
    """``row.runs`` with the first cooled room or machine in it."""
    if row.runs is None or "{" not in row.runs:
        return row.runs
    key = row.runs[row.runs.index("{") + 1 : row.runs.index("}")]
    items = files.get(row.file or "", {}).get(key) or []
    return row.runs.format(**{key: items[0]["id"]}) if items else None


def code_words() -> frozenset[str]:
    """Every piece of code the page shows: the same in every language."""
    words = {row.guide for row in ROWS}
    words |= {row.key for row in ROWS if row.key}
    words |= {f"cave/{row.file}.yaml" for row in ROWS if row.file}
    words |= {row.helper for row in ROWS if row.helper}
    words |= {row.setting for row in ROWS if row.setting}
    words |= {f"{row.key}: {{}}" for row in ROWS if row.block}
    words |= {f"{row.key}:" for row in ROWS if row.block}
    for label, _check in NEEDS.values():
        words |= set(label.split("`")[1::2])
    words |= {"cave/heating.yaml", "cave/lamps.yaml", "cave/laundry.yaml", "cave/cameras.yaml"}
    words |= {"cave/dwd.yaml", "sudo -u cave ./cave apply", "/opt/cave", "./cave apply"}
    return frozenset(words)


# ---------------------------------------------------------------------------------------------
# What every key can be: a row, or no option, with the reason.
# ---------------------------------------------------------------------------------------------


def _is(row: str, *keys: str) -> dict[str, str]:
    return dict.fromkeys(keys, row)


def _no(reason: str, keys: str) -> dict[str, str]:
    return dict.fromkeys(keys.split(), f"no option: {reason}")


_THRESHOLD: Final = "a threshold or a timing"
_NAMING: Final = "a name or an entity of the home's equipment"
_FORMAT: Final = "the file's format"
_INSIDE: Final = "part of the entry it belongs to"
_EACH: Final = "it only leaves a room out, which the row of the feature names"
_PEOPLE: Final = "recipients"

KEY_SETS: Final[Mapping[str, str | Mapping[str, str]]] = {
    # --- cave_heating -------------------------------------------------------------------------
    "household.KEYS": {
        **_no(_FORMAT, "version"),
        "shopping": "shopping",
        "shopping_on_wall": "shopping_wall",
        "calendars": "appointments",
        "appointments_on_wall": "appointments_wall",
    },
    "household.Household": "read from KEYS",
    "cave_heating._TOP_KEYS": {
        **_no(_FORMAT, "version"),
        **_no(_THRESHOLD, "away_delay away_temperature heat_while_away defaults timing"),
        **_no(_NAMING, "rooms"),
        **{
            key: key
            for key in (
                "presence", "outdoor_temperature", "outdoor_humidity", "summer", "insights",
                "preheat", "window_reminder", "holiday", "mould", "watched_rooms",
                "airing_reminder", "leaving_note", "radiator_check", "summer_hints", "dry_air",
                "guest_mode", "days_off",
            )
        },
    },
    "cave_heating._DAYS_OFF_KEYS": _is("public_holidays", "public_holidays"),
    "cave_heating._ROOM_KEYS": {
        **_no(_NAMING, "id name trvs temperature_sensor humidity_sensor windows schedule"),
        **_no(
            _THRESHOLD,
            "comfort_temperature eco_temperature boost_temperature boost_duration override_max "
            "window_open_delay window_close_delay sensor_correction_max",
        ),
        **_no(_EACH, "preheat window_reminder mould"),
        **{
            key: key
            for key in (
                "window_detection", "sensor_correction", "full_warmup", "follows_away",
                "damp_in_summer",
            )
        },
        "guest_mode": "guest_rooms",
    },
    "cave_heating._ROOM_DEFAULT_KEYS": "defaults of the rooms' thresholds",
    "cave_heating._TRV_KEYS": _no(_NAMING, "entity external_temperature settings slow"),
    "cave_heating._SUMMER_KEYS": _no(
        _THRESHOLD,
        "heating_below summer_from heating_days summer_days forecast_days min_coverage "
        "missing_days",
    ),
    "cave_heating._GUEST_KEYS": {
        **_no(_NAMING, "entity"),
        **_no(_THRESHOLD, "remind_after"),
        **_no(_PEOPLE, "recipients"),
        "ask_new_devices": "guest_new_device",
    },
    "cave_heating._INSIGHTS_KEYS": {
        "summary": "insights_summary",
        **_no(_THRESHOLD, "summary_time"),
    },
    "cave_heating._PREHEAT_KEYS": _no(
        _THRESHOLD, "dead_time heat_hours margin max_lead min_rise min_samples"
    ),
    "cave_heating._REMINDER_KEYS": {
        **_no(
            _THRESHOLD,
            "colder_than delay repeat_every repeats guess_baseline guess_below guess_deep "
            "guess_fall guess_recover guess_shared_hold guess_within",
        ),
        "detection": "window_detection_reminder",
        "guess": "window_guess",
        "guess_shared": "window_guess_shared",
        "on_leaving": "window_on_leaving",
        "other_rooms": "window_other_rooms",
    },
    "cave_heating._GUESS_KEYS": "the guess's keys, classified with the reminder's",
    "cave_heating._OTHER_ROOM_KEYS": _no(_INSIDE, "id name windows"),
    "cave_heating._MOULD_KEYS": _no(_THRESHOLD, "high_for surface_factor"),
    "cave_heating._AIRING_KEYS": {
        **_no(_THRESHOLD, "catch_up_until dew_point_gap max_rooms surface_from time"),
        **_is(_PEOPLE, "recipients"),
    },
    "cave_heating._DRY_KEYS": {**_no(_THRESHOLD, "below days"), **_is(_PEOPLE, "recipients")},
    "cave_heating._LEAVING_KEYS": {
        **_no(_THRESHOLD, "after only_when_cold"),
        "machines": "leaving_machines",
        "also": "leaving_also",
        **_is(_PEOPLE, "recipients"),
    },
    "cave_heating._ALSO_KEYS": _no(_INSIDE, "entity name"),
    "cave_heating._HINTS_KEYS": {
        **_no(_THRESHOLD, "cooler_by day_from evening morning room_from wall_below"),
        "weather": "summer_hints_weather",
        **_is(_PEOPLE, "recipients"),
    },
    "cave_heating._WATCHED_ROOM_KEYS": {
        **_no(_NAMING, "id name temperature_sensor humidity_sensor"),
        **_no(_EACH, "mould window_reminder"),
        "damp_in_summer": "damp_in_summer",
    },
    "cave_heating._HOLIDAY_KEYS": {
        "calendar": "holiday_calendar",
        **_no(_INSIDE, "title"),
        **_no(_THRESHOLD, "wait_after_end"),
    },
    "cave_heating.Timing": "the timing block",
    "cave_heating.ThermostatConfig": "read from _TRV_KEYS",
    "cave_heating.RoomConfig": "read from _ROOM_KEYS",
    "cave_heating.WatchedRoomConfig": "read from _WATCHED_ROOM_KEYS",
    "cave_heating.HeatingConfig": "read from _TOP_KEYS",
    "cave_heating._OtherRoomAt": "an index of the validator",
    # --- cave_costs: every key is a value of the bill ------------------------------------------
    "cave_costs._TOP_KEYS": {
        **_no(_FORMAT, "version"),
        **_no(
            "part of the costs, which the file's own row is",
            "advance_payment bills display_restarts outdoor_temperatures prices radiators "
            "readings reference_date reminder rooms",
        ),
        "cooling": "costs_cooling",
        "electricity": "costs_electricity",
        "radio": "costs_radio",
        "changes": "costs_changes",
    },
    **{
        f"cave_costs.{name}": "a value of the costs"
        for name in (
            "_RADIATOR_KEYS", "_ALLOCATOR_KEYS", "_EXCHANGE_KEYS", "_RATING_KEYS", "_ROOM_KEYS",
            "_BILL_KEYS", "_BILL_ALLOCATOR_KEYS", "_PRICE_KEYS", "_ADVANCE_KEYS", "_OUTDOOR_KEYS",
            "_MONTH_VALUE_KEYS", "_REMINDER_KEYS", "_READINGS_KEYS", "_COOLING_KEYS",
            "_COOLING_ROOM_KEYS", "_ENERGY_PRICE_KEYS", "_ELECTRICITY_KEYS", "_DEVICE_KEYS",
            "_CHANGE_KEYS", "_RADIO_KEYS", "Room", "Device", "Exchange", "Rating", "Radiator",
            "BillAllocator", "Bill", "Price", "Advance", "MonthValue", "Outdoor", "CoolingRoom",
            "EnergyPrice", "Cooling", "ElectricDevice", "Electricity", "Reminder", "Radio",
            "Change", "CostsConfig",
        )
    },
    # --- cave_garage --------------------------------------------------------------------------
    "cave_garage._TOP_KEYS": {
        **_no(_FORMAT, "version"),
        **_no(_NAMING, "relay contact phones light_barrier"),
        **_no(
            _THRESHOLD,
            "travel_time open_alert_after unreachable_alert_after open_check relay_on_max",
        ),
        "arrival": "garage_arrival",
    },
    "cave_garage._ARRIVAL_KEYS": _no(
        "settings of the arrival opening",
        "accept_without_light_barrier away_for conditions entity max_accuracy repeat_lock "
        "settle_time",
    ),
    "cave_garage.ArrivalConfig": "read from _ARRIVAL_KEYS",
    "cave_garage.GarageConfig": "read from _TOP_KEYS",
    # --- cave_cooling -------------------------------------------------------------------------
    "cave_cooling._TOP_KEYS": {**_no(_FORMAT, "version"), **_no(_NAMING, "rooms timing")},
    "cave_cooling._ROOM_KEYS": {
        **_no(
            _NAMING,
            "id name unit target silent_switch temperature_sensor heating_room schedule "
            "quiet_schedule",
        ),
        **_no(_THRESHOLD, "timing"),
        "care": "cooling_care",
    },
    "cave_cooling._CARE_KEYS": _no(_INSIDE, "id task every_hours"),
    "cave_cooling.TIMING_KEYS": "the timing block",
    "cave_cooling.Timing": "the timing block",
    "cave_cooling.RoomConfig": "read from _ROOM_KEYS",
    "cave_cooling.HeatingRoom": "what the validator reads of heating.yaml",
    "cave_cooling.CoolingConfig": "read from _TOP_KEYS",
    # --- cave_laundry -------------------------------------------------------------------------
    "cave_laundry._TOP_KEYS": {
        **_no(_FORMAT, "version"),
        **_no(_NAMING, "machines"),
        **_no(_THRESHOLD, "refresh"),
        "price_entity": "run_cost",
        **_is(_PEOPLE, "recipients"),
    },
    "cave_laundry._MACHINE_KEYS": {
        **_no(_NAMING, "id name kind power energy switch"),
        **_no(
            _THRESHOLD,
            "max_power start_power start_after stop_power stop_after min_run ignore_short "
            "off_power",
        ),
        "care": "laundry_care",
        "tell_short_run": "short_run",
        "remind_after": "remind_after",
    },
    "cave_laundry._CARE_KEYS": _no(_INSIDE, "id task every_runs"),
    "cave_laundry.Thresholds": "read from _MACHINE_KEYS",
    "cave_laundry.MachineConfig": "read from _MACHINE_KEYS",
    "cave_laundry.LaundryConfig": "read from _TOP_KEYS",
    # --- the other integrations ----------------------------------------------------------------
    "cave_parcels._KEYS": {
        **_no(_FORMAT, "version"),
        **_no(_NAMING, "mailbox"),
        **_no(_THRESHOLD, "forget_after"),
        "details_for": "details_for",
    },
    "cave_parcels.ParcelsConfig": "read from _KEYS",
    "cave_bins._KEYS": {
        **_no(_FORMAT, "version"),
        **_no(_NAMING, "bins ignore"),
        **_no(_THRESHOLD, "time"),
        "form": "bins_form",
    },
    "cave_bins._FORM_KEYS": _no(_INSIDE, "addition house_number kind street url"),
    "cave_bins._BIN_KEYS": _no(_INSIDE, "id match name seasonal"),
    "cave_bins.Bin": "read from _BIN_KEYS",
    "cave_bins.Form": "read from _FORM_KEYS",
    "cave_bins.BinsConfig": "read from _KEYS",
    "cave_dwd._KEYS": {
        **_no(_FORMAT, "version"),
        "pollen": "pollen",
        **_is(_PEOPLE, "recipients"),
    },
    "cave_dwd._POLLEN_KEYS": _is("pollen", "from_level", "kinds", "message", "region"),
    "cave_dwd.PollenConfig": "read from _POLLEN_KEYS",
    "cave_dwd.DwdConfig": "read from _KEYS",
    "cave_batteries._KEYS": {
        **_no(_FORMAT, "version"),
        **_no(_THRESHOLD, "ahead_weeks time"),
        "types": "battery_types",
    },
    "cave_batteries._TYPE_KEYS": _no(_INSIDE, "count sensor type"),
    "cave_batteries.BatteryType": "read from _TYPE_KEYS",
    "cave_batteries.BatteriesConfig": "read from _KEYS",
    # --- the validators of tools/ -------------------------------------------------------------
    "lamps.TOP_KEYS": {
        **_no(_FORMAT, "version"),
        **_no(_NAMING, "lamps"),
        "remote": "remote",
        "good_night": "good_night",
    },
    "lamps.GOOD_NIGHT_KEYS": {"stays_on": "stays_on"},
    "lamps.LAMP_KEYS": {
        **_no(_NAMING, "id name entity room"),
        "off_when_away": "off_when_away",
        "dusk": "dusk",
        "lived_in": "lived_in",
    },
    "lamps.DUSK_KEYS": _no(_THRESHOLD, "minutes_from_sunset off_at"),
    "lamps.MAPPING_KEYS": _no(_INSIDE, "event lamp press"),
    "lamps.GARAGE_KEYS": "what the validator reads of garage.yaml",
    "lamps.Heating": "what the validator reads of heating.yaml",
    "lamps.Dusk": "read from DUSK_KEYS",
    "lamps.Lamp": "read from LAMP_KEYS",
    "lamps.ButtonMapping": "read from MAPPING_KEYS",
    "lamps.Lamps": "read from TOP_KEYS",
    "cameras.TOP_KEYS": {
        **_no(_FORMAT, "version"),
        **_no(_NAMING, "cameras"),
        **_no(_THRESHOLD, "quiet_for wait_for_arrival"),
        **_is(_PEOPLE, "recipients"),
    },
    "cameras.CAMERA_KEYS": {
        **_no(_NAMING, "id name motion motion_type detection room"),
        "live": "camera_live",
        "network": "camera_offline",
    },
    "cameras.Camera": "read from CAMERA_KEYS",
    "cameras.Cameras": "read from TOP_KEYS",
    "tv.TOP_KEYS": {
        **_no(_FORMAT, "version"),
        **_no(_NAMING, "name tv cast"),
        "room": "tv_room",
        "notify": "tv_messages",
        "receiver": "tv_receiver",
        "welcome": "tv_welcome",
        "film_lamp": "tv_film_lamp",
        "off_when_leaving": "tv_off_leaving",
    },
    "tv.FILM_KEYS": {**_no(_INSIDE, "lamp apps")},
    "tv.FilmLamp": "read from FILM_KEYS",
    "tv.WELCOME_KEYS": {
        **_no(_INSIDE, "video starts"),
        **_no(_THRESHOLD, "from until volume minutes"),
        "playlist": "tv_playlist",
    },
    "tv.Welcome": "read from WELCOME_KEYS",
    "tv.Household": "what the validator reads of heating.yaml",
    "tv.Tv": "read from TOP_KEYS",
    "plan.TOP_KEYS": "the plan's drawing, which the file's own row is",
    "plan.FLOOR_KEYS": "the plan's drawing, which the file's own row is",
    "plan.ROOM_KEYS": "the plan's drawing, which the file's own row is",
    "plan.Shape": "the plan's drawing",
    "plan.Room": "the plan's drawing",
    "plan.Outside": "the plan's drawing",
    "plan.Placed": "the plan's drawing",
    "plan.Label": "the plan's drawing",
    "plan.Floor": "the plan's drawing",
    "plan.Plan": "the plan's drawing",
    "plan._Known": "what the validator reads of the other files",
}  # fmt: skip

HELPERS: Final[Mapping[str, str]] = {
    "input_text.cave_notify_service": "phone_messages",
    "input_text.cave_notify_summary_at": "daily_summary",
    "input_boolean.cave_tv_welcome": "tv_welcome",
    **_no(
        "a threshold of a message",
        "input_text.cave_notify_battery_below input_text.cave_notify_battery_clear_above "
        "input_text.cave_notify_unavailable_minutes input_text.cave_notify_window_open_minutes "
        "input_text.cave_notify_humidity_above input_text.cave_notify_humidity_clear_below "
        "input_text.cave_notify_problem_minutes",
    ),
    **_no("a choice, always one of two", "input_select.cave_message_language"),
    **_no(
        "a button or a pause of the dashboards",
        "input_boolean.cave_camera_pause input_boolean.cave_lived_in_pause "
        "input_button.cave_everything_off input_button.cave_good_night input_button.cave_tv_off "
        "input_button.cave_tv_on",
    ),
    **_no(
        "what the system itself keeps",
        "input_text.cave_camera_silent_told input_text.cave_camera_told input_text.cave_tv_parcels",
    ),
}

VARIABLES: Final[Mapping[str, str]] = {
    "CAVE_ALERT_URL": "alerts",
    "CAVE_SILENCE_URL": "silence",
    "CAVE_AUTO_UPDATE": "auto_update",
    "CAVE_BACKUP_COPY_TO": "backup_copy",
    "CAVE_OFFSITE_TO": "offsite",
    "CAVE_WEATHER_LOCATION": "weather_location",
    **_is("fritz", "CAVE_FRITZ_HOST", "CAVE_FRITZ_USER", "CAVE_FRITZ_PASSWORD"),
    **_is(
        "zigbee",
        "COMPOSE_PROFILES",
        "CAVE_Z2M_SERIAL_PORT",
        "CAVE_Z2M_ADAPTER",
        "CAVE_Z2M_FRONTEND_TOKEN",
    ),
    **_is("radio_receiver", "CAVE_WMBUS_RECEIVER", "CAVE_WMBUS_DEVICE", "CAVE_WMBUS_PPM"),
    **_no("part of every installation", "CAVE_DATA TZ CAVE_BACKUP_DIR"),
    **_no("a login or a password", "CAVE_HA_OWNER_NAME CAVE_HA_OWNER_USER CAVE_HA_OWNER_PASSWORD"),
    **_no(
        "a login or a password",
        "CAVE_MQTT_USER CAVE_MQTT_PASSWORD CAVE_MQTT_Z2M_PASSWORD CAVE_MQTT_WMBUS_PASSWORD "
        "CAVE_MQTT_HEALTH_PASSWORD",
    ),
    **_no(
        "how long backups are kept",
        "CAVE_BACKUP_KEEP CAVE_BACKUP_KEEP_WEEKS CAVE_BACKUP_KEEP_MONTHS "
        "CAVE_OFFSITE_KEEP_DAYS CAVE_OFFSITE_KEEP_MONTHS",
    ),
    **_no("how an update restarts, not whether", "CAVE_UPDATE_RESTART"),
}
