"""The format of cooling.yaml: loading and validation (concept section 14.5).

This module imports nothing from Home Assistant, so the validator (``validate.py``) can use it in
a container where Home Assistant is not running, and the integration uses exactly the same
rules. Every message names the room and the field it is about.

A cooled room may name the heating room it belongs to, which must be a room of the
``heating.yaml`` it is applied with. Of that file only the rooms' ids, names and thermostats are
read (concept section 14.4): ``heating.yaml`` itself is validated by ``cave_heating``'s
validator, which ``./cave apply`` runs first.

What a file cannot say, and is therefore judged by the running system: whether the unit's
climate entity offers the mode ``cool`` (concept section 14.5), whether the unit has the outdoor
unit's silent switch, and whether a room sensor is stale.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, fields, replace
from datetime import timedelta
from pathlib import Path
from typing import Any, Final

import yaml

from .care import CareEntry, parse_care

CURRENT_VERSION: Final = 1
# The newest heating.yaml this release reads, as cave_heating's own validator does (tested).
HEATING_VERSION: Final = 1

# Home Assistant's own rule for entity IDs (homeassistant.core.valid_entity_id).
_ENTITY_ID: Final = re.compile(r"^(?!.+__)(?!_)[\da-z_]+(?<!_)\.(?!_)[\da-z_]+(?<!_)$")
# A room id, as in heating.yaml: it fixes the entity IDs.
_ROOM_ID: Final = re.compile(r"^(?!.*__)[a-z0-9](?:[a-z0-9_]*[a-z0-9])?$")
_DURATION: Final = re.compile(r"^(\d+):([0-5]?\d)(?::([0-5]?\d))?$")

# The cooling target a room gets the first time it appears (concept section 14.3, C4), and the
# range of the room's own target: the PortaSplit's (14.1), in the UI's half degrees.
DEFAULT_TARGET: Final = 25.0
MIN_TARGET: Final = 16.0
MAX_TARGET: Final = 30.0
TARGET_STEP: Final = 0.5
# The steps a unit target may be rounded down to (C4): whole degrees until the hardware
# acceptance checklist shows that the real unit keeps a half degree.
UNIT_STEPS: Final = (0.5, 1.0)

SENSOR_DOMAINS: Final = ("sensor",)
SCHEDULE_DOMAINS: Final = ("schedule", "input_boolean", "binary_sensor")


@dataclass(frozen=True, slots=True)
class Timing:
    """The values of concept section 14.3 in code font, with their defaults (C4 to C10).

    ``command_spacing`` and ``sensor_stale`` are this package's: the first keeps two commands
    from following each other within the seconds in which a PortaSplit loses the second (core
    issue 195799, rule C10), the second is the room sensor's age of concept section 5.4 (C3).
    """

    start_above: float = 0.5
    start_delay: timedelta = timedelta(minutes=5)
    stop_below: float = 0.5
    setpoint_offset: float = 1.0
    unit_step: float = 1.0
    min_run: timedelta = timedelta(minutes=10)
    min_off: timedelta = timedelta(minutes=5)
    max_starts_per_hour: int = 4
    override_max: timedelta = timedelta(hours=6)
    confirm_timeout: timedelta = timedelta(minutes=2)
    unreachable_grace: timedelta = timedelta(minutes=15)
    resend_attempts: int = 2
    retry_interval: timedelta = timedelta(minutes=30)
    command_budget_per_hour: int = 20
    command_spacing: timedelta = timedelta(seconds=5)
    sensor_stale: timedelta = timedelta(hours=3)


# Each value's kind and range: (kind, minimum, maximum). Durations in seconds.
_TIMING_RANGES: Final[dict[str, tuple[str, float, float]]] = {
    "start_above": ("kelvin", 0.0, 5.0),
    "start_delay": ("duration", 1.0, 7200.0),
    "stop_below": ("kelvin", 0.0, 5.0),
    "setpoint_offset": ("kelvin", 0.0, 5.0),
    "unit_step": ("step", 0.5, 1.0),
    "min_run": ("duration", 1.0, 7200.0),
    "min_off": ("duration", 60.0, 7200.0),
    "max_starts_per_hour": ("count", 1, 12),
    "override_max": ("duration", 1.0, 86400.0),
    "confirm_timeout": ("duration", 1.0, 1800.0),
    "unreachable_grace": ("duration", 1.0, 86400.0),
    "resend_attempts": ("count", 0, 5),
    "retry_interval": ("duration", 1.0, 86400.0),
    "command_budget_per_hour": ("count", 1, 60),
    "command_spacing": ("duration", 1.0, 60.0),
    "sensor_stale": ("duration", 1.0, 86400.0),
}
TIMING_KEYS: Final = frozenset(item.name for item in fields(Timing))


@dataclass(frozen=True, slots=True)
class RoomConfig:
    """One cooled room, with its timing resolved."""

    id: str
    name: str
    unit: str
    target: float = DEFAULT_TARGET
    silent_switch: str | None = None
    temperature_sensor: str | None = None
    heating_room: str | None = None
    schedule: str | None = None
    quiet_schedule: str | None = None
    timing: Timing = field(default_factory=Timing)
    care: tuple[CareEntry, ...] = ()

    def entities(self) -> Iterator[tuple[str, str]]:
        """Yield every entity the room names, with the field that names it."""
        yield self.unit, "unit"
        for key in ("silent_switch", "temperature_sensor", "schedule", "quiet_schedule"):
            value = getattr(self, key)
            if value:
                yield value, key


@dataclass(frozen=True, slots=True)
class HeatingRoom:
    """What cooling reads of a room of heating.yaml: its name and its thermostats (14.4)."""

    id: str
    name: str
    thermostats: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CoolingConfig:
    """The whole cooling configuration, with the heating's rooms it was validated against."""

    version: int = CURRENT_VERSION
    rooms: tuple[RoomConfig, ...] = ()
    heating: tuple[HeatingRoom, ...] = ()

    def heating_room(self, room_id: str) -> HeatingRoom | None:
        """The heating room of this id, if heating.yaml has it."""
        return next((room for room in self.heating if room.id == room_id), None)

    def thermostats(self, room: RoomConfig) -> tuple[str, ...]:
        """The radiator thermostats that could warm ``room`` (rule C1): those of its heating
        room, or, for a room that names none, every thermostat of every heating room."""
        if room.heating_room is not None:
            heating = self.heating_room(room.heating_room)
            return heating.thermostats if heating is not None else ()
        seen: dict[str, None] = {}
        for heating in self.heating:
            for thermostat in heating.thermostats:
                seen.setdefault(thermostat)
        return tuple(seen)


def _sentence(text: str) -> str:
    """One complete sentence on one line: capitalised, single-spaced, ending with a full stop."""
    text = " ".join(line.strip() for line in text.splitlines() if line.strip())
    text = text[:1].upper() + text[1:]
    return text if text.endswith((".", "!", "?")) else f"{text}."


class ConfigError(Exception):
    """The file cannot be used. ``errors`` lists every problem found, one sentence each."""

    def __init__(self, errors: list[str]) -> None:
        """Keep the list of problems."""
        self.errors = [_sentence(error) for error in errors]
        super().__init__(" ".join(self.errors))


# --- Reading the file -------------------------------------------------------------------------

_INT_TAG: Final = "tag:yaml.org,2002:int"
_FLOAT_TAG: Final = "tag:yaml.org,2002:float"


class _StrictLoader(yaml.SafeLoader):
    """YAML 1.1 as PyYAML reads it, with two traps removed, as for heating.yaml.

    Duplicate keys are an error instead of the last one silently winning. And values such as
    ``10:00`` stay strings: YAML 1.1 reads them as base-60 numbers (600), which would turn a
    duration written without quotes into something else than what it says.
    """

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        """Build a mapping, refusing a key that appears twice."""
        self.flatten_mapping(node)
        seen: set[Any] = set()
        for key_node, _value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if isinstance(key, str | int | float | bool) and key in seen:
                raise yaml.constructor.ConstructorError(
                    "while reading a mapping",
                    node.start_mark,
                    f"found the key {key!r} twice",
                    key_node.start_mark,
                )
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


_StrictLoader.yaml_implicit_resolvers = {
    first: [(tag, regexp) for tag, regexp in resolvers if tag not in (_INT_TAG, _FLOAT_TAG)]
    for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_StrictLoader.add_implicit_resolver(
    _INT_TAG,
    re.compile(r"^(?:[-+]?0b[0-1_]+|[-+]?0[0-7_]+|[-+]?(?:0|[1-9][0-9_]*)|[-+]?0x[0-9a-fA-F_]+)$"),
    list("-+0123456789"),
)
_StrictLoader.add_implicit_resolver(
    _FLOAT_TAG,
    re.compile(
        r"^(?:[-+]?(?:[0-9][0-9_]*)\.[0-9_]*(?:[eE][-+][0-9]+)?"
        r"|\.[0-9_]+(?:[eE][-+][0-9]+)?"
        r"|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))$"
    ),
    list("-+0123456789."),
)


def read_file(path: Path) -> object:
    """Parse the file as YAML. Raises ConfigError for a missing, unreadable or broken file."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as err:
        raise ConfigError([f"the file {path} does not exist"]) from err
    except (OSError, UnicodeDecodeError) as err:
        raise ConfigError([f"the file {path} cannot be read: {err}"]) from err
    try:
        return yaml.load(text, Loader=_StrictLoader)  # noqa: S506  (a SafeLoader subclass)
    except RecursionError as err:
        raise ConfigError(["the file is nested too deeply to be read"]) from err
    except ValueError as err:
        raise ConfigError([f"the file contains a value that cannot be read: {err}"]) from err
    except yaml.MarkedYAMLError as err:
        where = ""
        if err.problem_mark is not None:
            where = f" (line {err.problem_mark.line + 1}, column {err.problem_mark.column + 1})"
        problem = " ".join(part for part in (err.context, err.problem) if part)
        raise ConfigError([f"the file is not valid YAML: {problem}{where}"]) from err
    except yaml.YAMLError as err:
        raise ConfigError([f"the file is not valid YAML: {err}"]) from err


def heating_rooms(data: object) -> tuple[HeatingRoom, ...]:
    """The rooms of a parsed ``heating.yaml`` with their thermostats. Nothing else of it is
    read; what does not look like a room or a thermostat is skipped (the heating's own validator
    judges that file)."""
    rooms: list[HeatingRoom] = []
    raw = data.get("rooms") if isinstance(data, dict) else None
    for room in raw if isinstance(raw, list) else []:
        if not isinstance(room, dict) or not isinstance(room.get("id"), str):
            continue
        name = room.get("name")
        thermostats: list[str] = []
        trvs = room.get("trvs")
        for trv in trvs if isinstance(trvs, list) else []:
            entity = trv.get("entity") if isinstance(trv, dict) else None
            if isinstance(entity, str) and entity not in thermostats:
                thermostats.append(entity)
        rooms.append(
            HeatingRoom(
                id=room["id"],
                name=name.strip() if isinstance(name, str) and name.strip() else room["id"],
                thermostats=tuple(thermostats),
            )
        )
    return tuple(rooms)


def load_heating_rooms(path: Path) -> tuple[HeatingRoom, ...]:
    """The rooms of the ``heating.yaml`` at ``path``. A file that cannot be read raises
    ConfigError with the same words as for the cooling's own file, and so does one of a version
    this release does not know: its rooms might name their thermostats in another way, and rule C1
    would then have none to look at."""
    data = read_file(path)
    version = data.get("version") if isinstance(data, dict) else None
    if type(version) is not int or not 1 <= version <= HEATING_VERSION:
        raise ConfigError(
            [
                f'{path}, field "version": version {version!r} is not supported; this release '
                f"reads versions 1 to {HEATING_VERSION}"
            ]
        )
    return heating_rooms(data)


def load_file(path: Path, heating: tuple[HeatingRoom, ...]) -> CoolingConfig:
    """Read and validate a cooling.yaml against the heating's rooms. Raises ConfigError listing
    every problem."""
    data = read_file(path)
    try:
        return parse(data, heating)
    except (OverflowError, RecursionError, ValueError) as err:
        raise ConfigError([f"the file contains a value that cannot be used: {err}"]) from err


# --- Validation -------------------------------------------------------------------------------


class _Collector:
    """Collects problems, each prefixed with the room and field it belongs to."""

    def __init__(self) -> None:
        self.errors: list[str] = []
        self.prefix = ""

    def add(self, path: str, message: str) -> None:
        where = f'field "{path}"' if path else ""
        if self.prefix and where:
            self.errors.append(f"{self.prefix}, {where}: {message}")
        elif self.prefix or where:
            self.errors.append(f"{self.prefix or where}: {message}")
        else:
            self.errors.append(message)


def _describe(value: object) -> str:
    """A value as a message shows it: a text in double quotes, and one with a line break or
    another character that does not print as Python writes it, so that ``\\n`` is seen."""
    return f'"{value}"' if isinstance(value, str) and value.isprintable() else repr(value)


def _finite(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _seconds(value: object) -> float | None:
    """A duration in seconds: "HH:MM:SS" or "HH:MM" as a string, or a number of seconds."""
    if _finite(value) and value >= 0:  # type: ignore[operator]
        return float(value)  # type: ignore[arg-type]
    if isinstance(value, str) and (match := _DURATION.fullmatch(value.strip())):
        hours, minutes, seconds = match.groups()
        return int(hours) * 3600 + int(minutes) * 60 + int(seconds or 0)
    return None


def _timing_value(err: _Collector, path: str, key: str, value: object) -> Any:
    kind, low, high = _TIMING_RANGES[key]
    if kind == "duration":
        seconds = _seconds(value)
        if seconds is None:
            err.add(
                path,
                'must be a duration such as "00:05:00" (hours:minutes:seconds) or a number of '
                f"seconds, but is {_describe(value)}",
            )
            return None
        if not low <= seconds <= high or (low == 0 and seconds < 0):
            err.add(path, f"must be from {low:g} to {high:g} seconds, but is {seconds:g} seconds")
            return None
        return timedelta(seconds=seconds)
    if kind == "count":
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            err.add(path, f"must be a whole number from {low:g} to {high:g}, but is {value!r}")
            return None
        return value
    if kind == "step":
        if not _finite(value) or float(value) not in UNIT_STEPS:  # type: ignore[arg-type]
            err.add(path, f"must be 0.5 or 1, but is {_describe(value)}")
            return None
        return float(value)  # type: ignore[arg-type]
    if not _finite(value) or not low <= value <= high:  # type: ignore[operator]
        err.add(path, f"must be a number of kelvin from {low:g} to {high:g}, but is {value!r}")
        return None
    return float(value)  # type: ignore[arg-type]


def _timing(err: _Collector, path: str, value: object, base: Timing) -> Timing:
    if not isinstance(value, dict):
        err.add(path, f"must be a mapping of keys to values, but is {_describe(value)}")
        return base
    values: dict[str, Any] = {}
    for key, raw in value.items():
        if key not in TIMING_KEYS:
            known = ", ".join(sorted(TIMING_KEYS))
            err.add(f"{path}.{key}", f"is not a known field; the known fields are: {known}")
            continue
        parsed = _timing_value(err, f"{path}.{key}", key, raw)
        if parsed is not None:
            values[key] = parsed
    timing = replace(base, **values)
    if timing.start_above + timing.stop_below <= 0:
        err.add(
            path,
            "start_above and stop_below must not both be 0: the room would start and stop "
            "cooling at the same temperature",
        )
    return timing


def _entity(err: _Collector, path: str, value: object, domains: tuple[str, ...]) -> str | None:
    if not isinstance(value, str) or not _ENTITY_ID.fullmatch(value):
        err.add(
            path,
            f"must be an entity ID such as {domains[0]}.bedroom, but is {_describe(value)}",
        )
        return None
    domain, object_id = value.split(".", 1)
    if domain not in domains:
        allowed = " or ".join(domains)
        err.add(path, f'must be an entity of the domain {allowed}, but is "{value}"')
        return None
    if object_id.startswith("cave_cooling_"):
        err.add(path, f'"{value}" is an entity of cave_cooling itself')
        return None
    return value


def _unknown_keys(err: _Collector, prefix: str, data: Mapping[str, Any], known: set[str]) -> None:
    for key in data:
        if key not in known:
            hint = ", ".join(sorted(known))
            err.add(f"{prefix}{key}", f"is not a known field; the known fields are: {hint}")


_TOP_KEYS: Final = {"version", "rooms", "timing"}
# The fields of an entry of `care`, the count's last (care.parse_care).
_CARE_KEYS: Final = ("id", "task", "every_hours")
_ROOM_KEYS: Final = {
    "id",
    "name",
    "unit",
    "target",
    "silent_switch",
    "temperature_sensor",
    "heating_room",
    "schedule",
    "quiet_schedule",
    "timing",
    "care",
}


def _room(
    err: _Collector,
    index: int,
    value: object,
    timing: Timing,
    heating: Mapping[str, HeatingRoom],
) -> RoomConfig | None:
    path = f"rooms[{index}]"
    raw_id = value.get("id") if isinstance(value, dict) else None
    err.prefix = (
        f'room "{raw_id}" ({path})' if isinstance(raw_id, str) else f"room {index + 1} ({path})"
    )
    try:
        if not isinstance(value, dict):
            err.add("", f"must be a mapping of keys to values, but is {_describe(value)}")
            return None
        _unknown_keys(err, "", value, set(_ROOM_KEYS))
        ok = True
        room_id: str | None = None
        if "id" not in value:
            err.add("id", "is required")
        elif not isinstance(value["id"], str) or not _ROOM_ID.fullmatch(value["id"]):
            err.add(
                "id",
                "must be lower-case ASCII letters, digits and single underscores, starting and "
                f"ending with a letter or digit, but is {_describe(value['id'])}",
            )
        else:
            room_id = value["id"]
        name: str | None = None
        if "name" not in value:
            err.add("name", "is required")
        elif not isinstance(value["name"], str) or not value["name"].strip():
            err.add("name", f"must be a non-empty text, but is {_describe(value['name'])}")
        else:
            name = value["name"].strip()
        unit: str | None = None
        if "unit" not in value:
            err.add("unit", "is required: the air conditioner's climate entity")
        else:
            unit = _entity(err, "unit", value["unit"], ("climate",))
            if unit is not None and unit.startswith("climate.cave_"):
                err.add(
                    "unit",
                    f'"{unit}" is a room thermostat of cave_heating, not the air conditioner',
                )
                unit = None
            elif unit is not None:
                owner = next((h.id for h in heating.values() if unit in h.thermostats), None)
                if owner is not None:
                    err.add(
                        "unit",
                        f'"{unit}" is a radiator thermostat of the heating room "{owner}" in '
                        "heating.yaml, not the air conditioner",
                    )
                    unit = None
        target = DEFAULT_TARGET
        if "target" in value:
            raw = value["target"]
            if (
                not _finite(raw)
                or not MIN_TARGET <= raw <= MAX_TARGET
                or not float(raw / TARGET_STEP).is_integer()
            ):
                err.add(
                    "target",
                    f"must be a temperature from {MIN_TARGET:g} to {MAX_TARGET:g} °C in steps of "
                    f"{TARGET_STEP:g}, but is {_describe(raw)}",
                )
                ok = False
            else:
                target = float(raw)
        optional: dict[str, Any] = {}
        for key, domains in (
            ("silent_switch", ("switch",)),
            ("temperature_sensor", SENSOR_DOMAINS),
            ("schedule", SCHEDULE_DOMAINS),
            ("quiet_schedule", SCHEDULE_DOMAINS),
        ):
            if value.get(key) is not None:
                entity = _entity(err, key, value[key], domains)
                if entity is None:
                    ok = False
                optional[key] = entity
        if optional.get("schedule") and optional.get("schedule") == optional.get("quiet_schedule"):
            err.add("quiet_schedule", "must be another entity than schedule")
            ok = False
        if value.get("heating_room") is not None:
            raw_heating = value["heating_room"]
            if not isinstance(raw_heating, str) or raw_heating not in heating:
                known = ", ".join(f'"{room}"' for room in heating) or "none"
                err.add(
                    "heating_room",
                    f"{_describe(raw_heating)} is not a room of heating.yaml; its rooms are: "
                    f"{known}",
                )
                ok = False
            else:
                optional["heating_room"] = raw_heating
        room_timing = timing
        if value.get("timing") is not None:
            room_timing = _timing(err, "timing", value["timing"], timing)
        care: tuple[CareEntry, ...] = ()
        if "care" in value:
            before = len(err.errors)
            care = parse_care(value["care"], "care", _CARE_KEYS, 10, 10000, err.add)
            ok = ok and len(err.errors) == before
        if not ok or room_id is None or name is None or unit is None:
            return None
        return RoomConfig(
            id=room_id,
            name=name,
            unit=unit,
            target=target,
            timing=room_timing,
            care=care,
            **{key: entity for key, entity in optional.items() if entity is not None},
        )
    finally:
        err.prefix = ""


def parse(data: object, heating: tuple[HeatingRoom, ...]) -> CoolingConfig:
    """Validate parsed YAML against the heating's rooms and build the configuration. Raises
    ConfigError on any problem."""
    if data is None:
        raise ConfigError(['the file is empty; it needs at least "version: 1" and "rooms"'])
    if not isinstance(data, dict):
        raise ConfigError([f"the file must be a mapping of keys to values, but is {data!r}"])
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise ConfigError([f'field "version": must be a whole number, but is {version!r}'])
    if version < 1 or version > CURRENT_VERSION:
        raise ConfigError(
            [
                f'field "version": version {version} is not supported; this release reads '
                f"versions 1 to {CURRENT_VERSION}"
            ]
        )
    err = _Collector()
    _unknown_keys(err, "", data, set(_TOP_KEYS))
    timing = Timing()
    if data.get("timing") is not None:
        timing = _timing(err, "timing", data["timing"], timing)
    by_id = {room.id: room for room in heating}
    rooms: list[tuple[int, RoomConfig]] = []
    raw_rooms = data.get("rooms")
    if raw_rooms is None:
        err.add("rooms", "is required: the list of cooled rooms (it may be empty)")
    elif not isinstance(raw_rooms, list):
        err.add("rooms", f"must be a list of rooms, but is {_describe(raw_rooms)}")
    else:
        for index, raw in enumerate(raw_rooms):
            room = _room(err, index, raw, timing, by_id)
            if room is not None:
                rooms.append((index, room))
    ids: dict[str, int] = {}
    units: dict[str, str] = {}
    for index, room in rooms:
        err.prefix = f'room "{room.id}" (rooms[{index}])'
        if room.id in ids:
            err.add("id", f"is already used by rooms[{ids[room.id]}]")
        ids.setdefault(room.id, index)
        if room.unit in units:
            err.add("unit", f'"{room.unit}" is already the unit of room "{units[room.unit]}"')
        units.setdefault(room.unit, room.id)
        err.prefix = ""
    if err.errors:
        raise ConfigError(err.errors)
    return CoolingConfig(
        version=version, rooms=tuple(room for _, room in rooms), heating=tuple(heating)
    )
