"""The format of heating.yaml: loading, version conversion and validation (concept section 5.1).

This module imports nothing from Home Assistant, so the validator (``validate.py``) can use it
in a container where Home Assistant is not running, and the integration uses exactly the same
rules. Every message names the room and the field it is about.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, fields
from datetime import time, timedelta
from pathlib import Path
from typing import Any, Final

import yaml

from .airing import DEFAULT_CATCH_UP, DEFAULT_TIME, AiringConfig
from .const import MAX_TEMPERATURE, MIN_TEMPERATURE, TEMPERATURE_STEP
from .days_off import DaysOffConfig
from .dry_air import DryAirConfig
from .guest_mode import REMIND_MOST, GuestConfig
from .holiday import WAIT_MOST, HolidayConfig
from .insights import InsightsConfig
from .leaving import (
    DEFAULT_AFTER,
    MOST_ALSO,
    NAME_LENGTH,
    SHORTEST_AFTER,
    Also,
    LeavingConfig,
)
from .mould import MouldConfig
from .preheat import PreheatConfig, parse_heat_hours
from .radiator_check import SLOWER_RANGE, RadiatorConfig
from .summer import DAYS_SHOWN, FORECAST_DAYS_MOST, SummerConfig
from .summer_hints import SummerHintsConfig
from .window_reminder import OtherRoom, WindowReminderConfig

CURRENT_VERSION: Final = 1

# Home Assistant's own rule for entity IDs (homeassistant.core.valid_entity_id).
_ENTITY_ID: Final = re.compile(r"^(?!.+__)(?!_)[\da-z_]+(?<!_)\.(?!_)[\da-z_]+(?<!_)$")
# A room id becomes part of entity IDs, so it follows the same rule as their object part.
_ROOM_ID: Final = re.compile(r"^(?!.*__)[a-z0-9](?:[a-z0-9_]*[a-z0-9])?$")
# A room's temperature sensor, ``sensor.cave_<room>_temperature`` with the unique ID
# ``<room>_temperature`` (concept section 5.2), would be the home's outdoor temperature sensor
# for these ids: its entity ID for ``outdoor``, its unique ID ``home_outdoor_temperature`` for
# ``home_outdoor``.
_RESERVED_ROOM_IDS: Final = frozenset({"outdoor", "home_outdoor"})
_DURATION: Final = re.compile(r"^(\d+):([0-5]?\d)(?::([0-5]?\d))?$")
# A time of day, HH:MM (concept section 5.8, summary_time).
_TIME_OF_DAY: Final = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

type SettingValue = str | float


@dataclass(frozen=True, slots=True)
class Timing:
    """The ``timing:`` block: every timing value of concept sections 5.4 and 5.5."""

    debounce: timedelta = timedelta(seconds=2)
    confirm_timeout: timedelta = timedelta(minutes=5)
    confirm_timeout_slow: timedelta = timedelta(minutes=20)
    resend_attempts: int = 3
    retry_interval: timedelta = timedelta(minutes=30)
    manual_settle: timedelta = timedelta(seconds=45)
    command_budget_per_hour: int = 20
    budget_exhausted_hours: int = 3
    feed_threshold: float = 0.2
    feed_min_interval: timedelta = timedelta(minutes=10)
    feed_max_interval: timedelta = timedelta(minutes=25)
    sensor_stale: timedelta = timedelta(hours=3)
    window_unavailable_grace: timedelta = timedelta(minutes=30)
    presence_unavailable_grace: timedelta = timedelta(minutes=30)
    # Concept section 5.7: the length of the summer mode's day, and when the outdoor
    # temperature's source counts as stale.
    summer_day: timedelta = timedelta(hours=24)
    outdoor_stale: timedelta = timedelta(hours=3)
    # Concept section 5.8: the length of the insights' day.
    insights_day: timedelta = timedelta(hours=24)
    # Concept section 5.9: how often the controller evaluates while a comfort start lies within
    # max_lead (P2).
    preheat_check: timedelta = timedelta(minutes=5)
    # Concept section 5.13: how often a room's sensor correction moves.
    sensor_correction_interval: timedelta = timedelta(minutes=15)


@dataclass(frozen=True, slots=True)
class ThermostatConfig:
    """One radiator thermostat of a room."""

    entity: str
    external_temperature: str | None = None
    settings: Mapping[str, SettingValue] = field(default_factory=dict)
    # None: decided at run time (thermostats of the FRITZ!Box integration are slow).
    slow: bool | None = None


@dataclass(frozen=True, slots=True)
class RoomConfig:
    """One room, with the defaults already applied."""

    id: str
    name: str
    trvs: tuple[ThermostatConfig, ...]
    temperature_sensor: str | None = None
    humidity_sensor: str | None = None
    windows: tuple[str, ...] = ()
    schedule: str | None = None
    # Concept section 5.8: entities that say a window is open and pause nothing.
    window_detection: tuple[str, ...] = ()
    comfort_temperature: float = 21.0
    eco_temperature: float = 17.5
    boost_temperature: float = 25.0
    boost_duration: timedelta = timedelta(minutes=30)
    override_max: timedelta = timedelta(hours=6)
    window_open_delay: timedelta = timedelta(minutes=1)
    window_close_delay: timedelta = timedelta(minutes=2)
    # Concept section 5.9, P10: False leaves the room out of the pre-heat, True pre-heats one
    # without a room sensor; None (unset) takes part when its schedule is a schedule entity.
    preheat: bool | None = None
    # Concept section 5.10: false leaves the room out of the window-open reminder.
    window_reminder: bool = True
    # Concept section 5.12, M1: false leaves the room out of the mould guard.
    mould: bool = True
    # Concept section 5.13: true corrects the target sent to the room's thermostats from its
    # temperature_sensor, by at most sensor_correction_max either way.
    sensor_correction: bool = False
    sensor_correction_max: float = 3.0
    # Concept section 5.13: true sends a room far below its target the target plus
    # sensor_correction_max at once, and begins a warm-up with the correction that last held it.
    full_warmup: bool = False
    # Concept section 5.1 and 5.3, row 5: false keeps the room on its schedule while the home is
    # away; the away temperature never applies to it.
    follows_away: bool = True
    # Concept section 5.19, G12: false sets the room back once the residents have been gone for
    # the away delay, also while guest mode keeps the rest of the home as it is.
    guest_mode: bool = True
    # Concept section 5.15, E8: a room where airing in summer can bring damp in.
    damp_in_summer: bool = False

    @property
    def takes_part(self) -> bool:
        """Whether the room takes part in the pre-heat, once ``preheat:`` is configured (P10):
        not left out, and with a ``schedule`` entity, which has a comfort start to look ahead
        to."""
        return self.preheat is not False and (self.schedule or "").startswith("schedule.")

    @property
    def mould_guarded(self) -> bool:
        """Whether the room takes part in the mould guard, once ``mould:`` is configured (M1):
        not left out, and with a room sensor and a humidity sensor."""
        return self.mould and bool(self.temperature_sensor) and bool(self.humidity_sensor)

    def entities(self) -> Iterator[tuple[str, str]]:
        """Yield every entity the room names, with the field that names it."""
        for index, trv in enumerate(self.trvs):
            yield trv.entity, f"trvs[{index}].entity"
            if trv.external_temperature:
                yield trv.external_temperature, f"trvs[{index}].external_temperature"
            for setting in trv.settings:
                yield setting, f"trvs[{index}].settings"
        if self.temperature_sensor:
            yield self.temperature_sensor, "temperature_sensor"
        if self.humidity_sensor:
            yield self.humidity_sensor, "humidity_sensor"
        for index, window in enumerate(self.windows):
            yield window, f"windows[{index}]"
        for index, window in enumerate(self.window_detection):
            yield window, f"window_detection[{index}]"
        if self.schedule:
            yield self.schedule, "schedule"


@dataclass(frozen=True, slots=True)
class WatchedRoomConfig:
    """A room without a thermostat, watched and never heated (``watched_rooms``, concept section
    5.1): its readings are shown, and its humidity and mould risk are told."""

    id: str
    name: str
    temperature_sensor: str
    humidity_sensor: str | None = None
    # Concept section 5.12, M1: false leaves the room out of the mould guard.
    mould: bool = True
    # Concept section 5.10, W13: false leaves the room out of the window guess.
    window_reminder: bool = True
    # Concept section 5.15, E8: a room where airing in summer can bring damp in.
    damp_in_summer: bool = False

    @property
    def mould_guarded(self) -> bool:
        """Whether the room takes part in the mould guard, once ``mould:`` is configured (M1):
        not left out, and with a humidity sensor beside its temperature sensor."""
        return self.mould and self.humidity_sensor is not None


@dataclass(frozen=True, slots=True)
class HeatingConfig:
    """The whole home description."""

    version: int = CURRENT_VERSION
    presence: tuple[str, ...] = ()
    away_delay: timedelta = timedelta(minutes=30)
    away_temperature: float = 16.0
    # Concept section 5.3: the hours, as minutes after midnight, in which a room of an empty home
    # follows its schedule.
    heat_while_away: tuple[int, int] | None = None
    rooms: tuple[RoomConfig, ...] = ()
    timing: Timing = field(default_factory=Timing)
    # Concept section 5.7: a weather entity or a temperature sensor, and the summer mode.
    outdoor_temperature: str | None = None
    # Concept sections 5.1 and 5.14: the outdoor humidity, for the airing reminder.
    outdoor_humidity: str | None = None
    summer: SummerConfig | None = None
    # Concept section 5.8: the heating insights.
    insights: InsightsConfig | None = None
    # Concept section 5.9: the learning pre-heat.
    preheat: PreheatConfig | None = None
    # Concept section 5.10: the window-open reminder.
    window_reminder: WindowReminderConfig | None = None
    # Concept section 5.11: holiday mode.
    holiday: HolidayConfig | None = None
    # Concept section 5.12: the mould guard.
    mould: MouldConfig | None = None
    # Concept section 5.1: rooms without a thermostat, watched and never heated.
    watched_rooms: tuple[WatchedRoomConfig, ...] = ()
    # Concept section 5.14: the airing reminder.
    airing_reminder: AiringConfig | None = None
    # Concept section 5.18: the note of what is open or on.
    leaving_note: LeavingConfig | None = None
    # Concept section 5.19: guest mode.
    guest_mode: GuestConfig | None = None
    # Concept section 5.20: public holidays and days off.
    days_off: DaysOffConfig | None = None
    # Concept section 5.16: the weak radiator check.
    radiator_check: RadiatorConfig | None = None

    # Concept section 5.15: the summer hints.
    summer_hints: SummerHintsConfig | None = None
    # Concept section 5.17: the "Dry air" hint.
    dry_air: DryAirConfig | None = None

    @property
    def all_rooms(self) -> tuple[RoomConfig | WatchedRoomConfig, ...]:
        """The heated rooms, then the watched ones."""
        return (*self.rooms, *self.watched_rooms)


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
    """YAML 1.1 as PyYAML reads it, with two traps removed.

    Duplicate keys are an error instead of the last one silently winning. And values such as
    ``12:00`` stay strings: YAML 1.1 reads them as base-60 numbers (720), which would turn a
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
        # For example an integer with more digits than Python converts.
        raise ConfigError([f"the file contains a value that cannot be read: {err}"]) from err
    except yaml.MarkedYAMLError as err:
        where = ""
        if err.problem_mark is not None:
            where = f" (line {err.problem_mark.line + 1}, column {err.problem_mark.column + 1})"
        problem = " ".join(part for part in (err.context, err.problem) if part)
        raise ConfigError([f"the file is not valid YAML: {problem}{where}"]) from err
    except yaml.YAMLError as err:
        raise ConfigError([f"the file is not valid YAML: {err}"]) from err


def load_file(path: Path) -> HeatingConfig:
    """Read, convert and validate a heating.yaml. Raises ConfigError listing every problem."""
    data = read_file(path)
    try:
        return parse(data)
    except (OverflowError, RecursionError, ValueError) as err:
        # The validators guard against these; this keeps a file that slips past them a
        # validation error rather than a crash.
        raise ConfigError([f"the file contains a value that cannot be used: {err}"]) from err


# --- Versions ---------------------------------------------------------------------------------

# Converters from version N to N + 1, applied in turn until CURRENT_VERSION is reached. A release
# that changes the format adds one here and a stored example under
# tests/cave_heating/fixtures/versions/; older versions stay accepted forever (concept section
# 5.1). Version 1 is the first format, so there is nothing to convert yet.
MIGRATIONS: Final[dict[int, Callable[[dict[str, Any]], dict[str, Any]]]] = {}


def migrate(data: dict[str, Any]) -> dict[str, Any]:
    """Convert a file of any supported version to the current one."""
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
    while version < CURRENT_VERSION:
        data = MIGRATIONS[version](data)
        version += 1
        data["version"] = version
    return data


# --- Validation -------------------------------------------------------------------------------


class _Collector:
    """Collects problems, each prefixed with the room and field it belongs to."""

    def __init__(self) -> None:
        self.errors: list[str] = []
        self._room: str | None = None

    @contextmanager
    def room(self, label: str) -> Iterator[None]:
        previous, self._room = self._room, label
        try:
            yield
        finally:
            self._room = previous

    def add(self, path: str, message: str) -> None:
        parts = [self._room] if self._room is not None else []
        if path:
            parts.append(f'field "{path}"')
        self.errors.append(f"{', '.join(parts)}: {message}")


def _describe(value: object) -> str:
    """A value as a message shows it: a text in double quotes, and one with a line break or
    another character that does not print as Python writes it, so that ``\\n`` is seen."""
    return f'"{value}"' if isinstance(value, str) and value.isprintable() else repr(value)


def _finite(value: object) -> bool:
    """A number that is neither infinite, nor NaN, nor too large for a float."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _duration(err: _Collector, path: str, value: object, *, positive: bool) -> timedelta | None:
    """A duration: "HH:MM:SS" or "HH:MM" as a string, or a number of seconds."""
    result: timedelta | None = None
    try:
        if _finite(value) and value >= 0:  # type: ignore[operator]
            result = timedelta(seconds=value)  # type: ignore[arg-type]
        elif isinstance(value, str) and (match := _DURATION.fullmatch(value.strip())):
            hours, minutes, seconds = match.groups()
            result = timedelta(hours=int(hours), minutes=int(minutes), seconds=int(seconds or 0))
    except OverflowError:
        err.add(path, f"is too long to be a duration: {_describe(value)}")
        return None
    if result is None:
        err.add(
            path,
            f'must be a duration such as "00:05:00" (hours:minutes:seconds) or a number of '
            f"seconds, but is {_describe(value)}",
        )
        return None
    if positive and result <= timedelta(0):
        err.add(path, "must be longer than zero")
        return None
    return result


def _temperature(err: _Collector, path: str, value: object) -> float | None:
    if not _finite(value):
        err.add(path, f"must be a temperature in °C, but is {_describe(value)}")
        return None
    assert isinstance(value, int | float)  # noqa: S101  (checked by _finite)
    if not MIN_TEMPERATURE <= value <= MAX_TEMPERATURE:
        err.add(
            path,
            f"must be between {MIN_TEMPERATURE:g} and {MAX_TEMPERATURE:g} °C, but is {value:g}",
        )
        return None
    if not math.isclose(value / TEMPERATURE_STEP, round(value / TEMPERATURE_STEP)):
        err.add(path, f"must be a multiple of {TEMPERATURE_STEP:g} °C, but is {value:g}")
        return None
    return float(value)


def _entity(
    err: _Collector, path: str, value: object, domains: tuple[str, ...] | None
) -> str | None:
    if not isinstance(value, str) or not _ENTITY_ID.fullmatch(value):
        err.add(
            path, f"must be an entity ID such as climate.living_room, but is {_describe(value)}"
        )
        return None
    domain = value.split(".", 1)[0]
    if domains is not None and domain not in domains:
        allowed = " or ".join(domains)
        err.add(path, f'must be an entity of the domain {allowed}, but is "{value}"')
        return None
    return value


def _entity_list(
    err: _Collector, path: str, value: object, domains: tuple[str, ...] | None
) -> tuple[str, ...]:
    """One entity, or a list of entities."""
    items: list[object]
    if isinstance(value, str):
        items = [value]
    elif isinstance(value, list):
        items = value
    else:
        err.add(path, f"must be an entity ID or a list of them, but is {_describe(value)}")
        return ()
    result: list[str] = []
    for index, item in enumerate(items):
        entity = _entity(err, f"{path}[{index}]", item, domains)
        if entity is not None:
            if entity in result:
                err.add(f"{path}[{index}]", f'"{entity}" is listed twice')
            else:
                result.append(entity)
    return tuple(result)


def _mapping(err: _Collector, path: str, value: object) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        err.add(path, f"must be a mapping of keys to values, but is {_describe(value)}")
        return None
    return value


def _unknown_keys(err: _Collector, prefix: str, data: Mapping[str, Any], known: set[str]) -> None:
    for key in data:
        if key not in known:
            path = f"{prefix}{key}" if prefix else str(key)
            hint = ", ".join(sorted(known))
            err.add(path, f"is not a known field; the known fields are: {hint}")


_TIMING_DEFAULTS: Final = Timing()
# The shortest summer_day (concept section 5.7): days of seconds are for the demo and the tests;
# shorter ones would wake the controller more often than it has anything to count.
_SUMMER_DAY_MIN: Final = timedelta(seconds=30)
# The timing values that are the length of a day (concept sections 5.7 and 5.8).
_DAY_LENGTHS: Final = ("summer_day", "insights_day")
# The shortest preheat_check (concept section 5.9, P2).
_PREHEAT_CHECK_MIN: Final = timedelta(seconds=10)
_TIMING_COUNTS: Final = {
    "resend_attempts": 0,
    "command_budget_per_hour": 1,
    "budget_exhausted_hours": 1,
}


def _timing(err: _Collector, value: object) -> Timing:
    data = _mapping(err, "timing", value)
    if data is None:
        return _TIMING_DEFAULTS
    known = {f.name for f in fields(Timing)}
    _unknown_keys(err, "timing.", data, known)
    values: dict[str, Any] = {}
    for name in known & data.keys():
        raw = data[name]
        path = f"timing.{name}"
        if name in _TIMING_COUNTS:
            minimum = _TIMING_COUNTS[name]
            if isinstance(raw, bool) or not isinstance(raw, int) or raw < minimum:
                err.add(
                    path, f"must be a whole number of at least {minimum}, but is {_describe(raw)}"
                )
            else:
                values[name] = raw
        elif name == "feed_threshold":
            if not _finite(raw) or raw <= 0:
                err.add(
                    path, f"must be a temperature difference above 0 K, but is {_describe(raw)}"
                )
            else:
                values[name] = float(raw)
        else:
            positive = name not in {
                "debounce",
                "manual_settle",
                "window_unavailable_grace",
                "presence_unavailable_grace",
            }
            duration = _duration(err, path, raw, positive=positive)
            if name in _DAY_LENGTHS and duration is not None and duration < _SUMMER_DAY_MIN:
                err.add(
                    path,
                    f"must be at least {_SUMMER_DAY_MIN.seconds} seconds, but is {_describe(raw)}",
                )
            elif (
                name in ("preheat_check", "sensor_correction_interval")
                and duration is not None
                and duration < _PREHEAT_CHECK_MIN
            ):
                err.add(
                    path,
                    f"must be at least {_PREHEAT_CHECK_MIN.seconds} seconds, but is "
                    f"{_describe(raw)}",
                )
            elif duration is not None:
                values[name] = duration
    timing = Timing(**values)
    if timing.feed_min_interval > timing.feed_max_interval:
        err.add("timing.feed_min_interval", "must not be longer than timing.feed_max_interval")
    return timing


_ROOM_DEFAULT_KEYS: Final = {
    "comfort_temperature",
    "eco_temperature",
    "boost_temperature",
    "boost_duration",
    "override_max",
    "window_open_delay",
    "window_close_delay",
}
_ROOM_KEYS: Final = _ROOM_DEFAULT_KEYS | {
    "id",
    "name",
    "trvs",
    "temperature_sensor",
    "humidity_sensor",
    "windows",
    "schedule",
    "window_detection",
    "preheat",
    "window_reminder",
    "mould",
    "sensor_correction",
    "sensor_correction_max",
    "full_warmup",
    "follows_away",
    "guest_mode",
    "damp_in_summer",
}
_TRV_KEYS: Final = {"entity", "external_temperature", "settings", "slow"}
_TOP_KEYS: Final = {
    "version",
    "presence",
    "away_delay",
    "away_temperature",
    "heat_while_away",
    "defaults",
    "rooms",
    "timing",
    "outdoor_temperature",
    "outdoor_humidity",
    "summer",
    "insights",
    "preheat",
    "window_reminder",
    "holiday",
    "mould",
    "watched_rooms",
    "airing_reminder",
    "leaving_note",
    "guest_mode",
    "radiator_check",
    "summer_hints",
    "dry_air",
    "days_off",
}
_SETTING_DOMAINS: Final = ("select", "switch", "number")
_WINDOW_DOMAINS: Final = ("binary_sensor", "input_boolean")


def _room_defaults(err: _Collector, path: str, data: Mapping[str, Any]) -> dict[str, Any]:
    """Validate the per-room values that the ``defaults`` block may also set."""
    values: dict[str, Any] = {}
    for key in _ROOM_DEFAULT_KEYS & data.keys():
        raw = data[key]
        full = f"{path}{key}"
        if key.endswith("_temperature"):
            temperature = _temperature(err, full, raw)
            if temperature is not None:
                values[key] = temperature
        else:
            positive = key in {"boost_duration", "override_max"}
            duration = _duration(err, full, raw, positive=positive)
            if duration is not None:
                values[key] = duration
    return values


def _setting(err: _Collector, path: str, entity: str, value: object) -> SettingValue | None:
    domain = entity.split(".", 1)[0]
    if domain == "number":
        if not _finite(value):
            err.add(path, f"must be a number for a number entity, but is {_describe(value)}")
            return None
        return float(value)  # type: ignore[arg-type]
    if isinstance(value, bool):
        # YAML 1.1 reads an unquoted on/off as true/false.
        return "on" if value else "off"
    if domain == "switch":
        if value not in ("on", "off"):
            err.add(path, f'must be "on" or "off" for a switch, but is {_describe(value)}')
            return None
        return str(value)
    if isinstance(value, int | float):
        return str(value)
    if not isinstance(value, str) or not value:
        err.add(path, f"must be one of the options the entity offers, but is {_describe(value)}")
        return None
    return value


def _thermostat(err: _Collector, path: str, value: object) -> ThermostatConfig | None:
    data = _mapping(err, path, value)
    if data is None:
        return None
    _unknown_keys(err, f"{path}.", data, _TRV_KEYS)
    if "entity" not in data:
        err.add(f"{path}.entity", "is required")
        return None
    entity = _entity(err, f"{path}.entity", data["entity"], ("climate",))
    external: str | None = None
    if data.get("external_temperature") is not None:
        external = _entity(
            err,
            f"{path}.external_temperature",
            data["external_temperature"],
            ("number", "input_number"),
        )
    settings: dict[str, SettingValue] = {}
    if data.get("settings") is not None:
        raw_settings = _mapping(err, f"{path}.settings", data["settings"])
        for key, raw in (raw_settings or {}).items():
            setting_path = f"{path}.settings.{key}"
            setting_entity = _entity(err, setting_path, key, _SETTING_DOMAINS)
            if setting_entity is None:
                continue
            setting = _setting(err, setting_path, setting_entity, raw)
            if setting is not None:
                settings[setting_entity] = setting
    slow: bool | None = None
    if "slow" in data:
        if not isinstance(data["slow"], bool):
            err.add(f"{path}.slow", f"must be true or false, but is {_describe(data['slow'])}")
        else:
            slow = data["slow"]
    if entity is None:
        return None
    return ThermostatConfig(
        entity=entity, external_temperature=external, settings=settings, slow=slow
    )


def _room(
    err: _Collector, index: int, value: object, defaults: Mapping[str, Any]
) -> RoomConfig | None:
    path = f"rooms[{index}]"
    raw_id = value.get("id") if isinstance(value, dict) else None
    label = f'room "{raw_id}" ({path})' if isinstance(raw_id, str) else f"room {index + 1} ({path})"
    with err.room(label):
        data = _mapping(err, "", value)
        if data is None:
            return None
        _unknown_keys(err, "", data, _ROOM_KEYS)
        room_id: str | None = None
        if "id" not in data:
            err.add("id", "is required")
        elif not isinstance(data["id"], str) or not _ROOM_ID.fullmatch(data["id"]):
            err.add(
                "id",
                "must be lower-case ASCII letters, digits and single underscores, starting and "
                f"ending with a letter or digit, but is {_describe(data['id'])}",
            )
        elif data["id"] in _RESERVED_ROOM_IDS:
            err.add(
                "id",
                f'must not be "{data["id"]}": the room\'s temperature sensor would take the '
                "place of the home's sensor.cave_outdoor_temperature",
            )
        else:
            room_id = data["id"]
        name: str | None = None
        if "name" not in data:
            err.add("name", "is required")
        elif not isinstance(data["name"], str) or not data["name"].strip():
            err.add("name", f"must be a non-empty text, but is {_describe(data['name'])}")
        else:
            name = data["name"].strip()
        trvs: list[ThermostatConfig] = []
        raw_trvs = data.get("trvs")
        if not isinstance(raw_trvs, list) or not raw_trvs:
            err.add("trvs", "must list at least one thermostat")
        else:
            for trv_index, raw in enumerate(raw_trvs):
                trv = _thermostat(err, f"trvs[{trv_index}]", raw)
                if trv is not None:
                    trvs.append(trv)
        optional: dict[str, Any] = {}
        for key, domains in (
            ("temperature_sensor", ("sensor",)),
            ("humidity_sensor", ("sensor",)),
            ("schedule", ("schedule", "input_boolean", "binary_sensor")),
        ):
            if data.get(key) is not None:
                optional[key] = _entity(err, key, data[key], domains)
        if data.get("windows") is not None:
            optional["windows"] = _entity_list(err, "windows", data["windows"], _WINDOW_DOMAINS)
        if data.get("window_detection") is not None:
            detection = _entity_list(
                err, "window_detection", data["window_detection"], _WINDOW_DOMAINS
            )
            for index, entity in enumerate(detection):
                if entity in optional.get("windows", ()):
                    err.add(
                        f"window_detection[{index}]",
                        f'"{entity}" is listed under windows already: an entity under windows '
                        "pauses the heating, one under window_detection only counts for the "
                        "insights, so name it in one of the two",
                    )
            optional["window_detection"] = detection
        if "preheat" in data:
            if not isinstance(data["preheat"], bool):
                err.add("preheat", f"must be true or false, but is {_describe(data['preheat'])}")
            else:
                optional["preheat"] = data["preheat"]
                schedule = data.get("schedule")
                if data["preheat"] and not (
                    isinstance(schedule, str) and schedule.startswith("schedule.")
                ):
                    err.add(
                        "preheat",
                        "true needs a schedule that is a schedule entity: pre-heat looks ahead "
                        "to its next comfort start, which an input_boolean or binary_sensor does "
                        "not have"
                        if schedule is not None
                        else "true needs a schedule: pre-heat looks ahead to the next comfort "
                        "start of the room's schedule entity",
                    )
        if "window_reminder" in data:
            if not isinstance(data["window_reminder"], bool):
                err.add(
                    "window_reminder",
                    f"must be true or false, but is {_describe(data['window_reminder'])}",
                )
            else:
                optional["window_reminder"] = data["window_reminder"]
        if "follows_away" in data:
            if not isinstance(data["follows_away"], bool):
                err.add(
                    "follows_away",
                    f"must be true or false, but is {_describe(data['follows_away'])}",
                )
            else:
                optional["follows_away"] = data["follows_away"]
        if "guest_mode" in data:
            if not isinstance(data["guest_mode"], bool):
                err.add(
                    "guest_mode",
                    f"must be true or false, but is {_describe(data['guest_mode'])}",
                )
            else:
                optional["guest_mode"] = data["guest_mode"]
                if not data["guest_mode"] and optional.get("follows_away") is False:
                    err.add(
                        "guest_mode",
                        "false does not go with follows_away: false, which already says that the "
                        "room never follows the residents: remove one of the two",
                    )
        if "mould" in data:
            _room_mould(err, data, optional)
        if "damp_in_summer" in data:
            _room_damp(err, data, optional)
        _room_correction(err, data, raw_trvs, optional)
        values = {**defaults, **_room_defaults(err, "", data)}
        if room_id is None or name is None or not trvs or len(trvs) != len(raw_trvs or []):
            return None
        return RoomConfig(id=room_id, name=name, trvs=tuple(trvs), **optional, **values)


def _check_unique(err: _Collector, rooms: list[tuple[int, RoomConfig]]) -> None:
    room_ids: dict[str, int] = {}
    thermostats: dict[str, str] = {}
    inputs: dict[str, str] = {}
    # The room thermostats this file creates; none of them can be a radiator thermostat.
    room_climates = {f"climate.cave_{room.id}": room.id for _, room in rooms}
    # The rooms' temperature sensors this file creates (concept section 5.2); none of them can be
    # a room sensor: each shows a room's temperature, so a room reading one would read itself,
    # or a room that reads it, in a loop that never goes stale.
    room_temperatures = {f"sensor.cave_{room.id}_temperature": room.id for _, room in rooms}
    for index, room in rooms:
        if room.id in room_ids:
            with err.room(f'room "{room.id}" (rooms[{index}])'):
                err.add("id", f"is already used by rooms[{room_ids[room.id]}]")
        room_ids.setdefault(room.id, index)
        if room.temperature_sensor in room_temperatures:
            with err.room(f'room "{room.id}" (rooms[{index}])'):
                err.add(
                    "temperature_sensor",
                    f'"{room.temperature_sensor}" is the temperature sensor of room '
                    f'"{room_temperatures[room.temperature_sensor]}" that cave_heating creates, '
                    "not a room sensor",
                )
        for trv_index, trv in enumerate(room.trvs):
            with err.room(f'room "{room.id}" (rooms[{index}])'):
                if trv.entity in room_climates:
                    err.add(
                        f"trvs[{trv_index}].entity",
                        f'"{trv.entity}" is the room thermostat of room '
                        f'"{room_climates[trv.entity]}" that cave_heating creates, not a radiator '
                        "thermostat",
                    )
                if trv.entity in thermostats:
                    err.add(
                        f"trvs[{trv_index}].entity",
                        f'"{trv.entity}" is already a thermostat of {thermostats[trv.entity]}',
                    )
                thermostats.setdefault(trv.entity, f'room "{room.id}"')
                if trv.external_temperature:
                    if trv.external_temperature in inputs:
                        err.add(
                            f"trvs[{trv_index}].external_temperature",
                            f'"{trv.external_temperature}" is already the input of '
                            f"{inputs[trv.external_temperature]}",
                        )
                    inputs.setdefault(trv.external_temperature, trv.entity)


# The summer mode's thresholds (concept section 5.7): a plausible daily mean outdoor temperature.
_SUMMER_TEMPERATURES: Final = (-30.0, 40.0)
_SUMMER_DAYS: Final = ("summer_days", "heating_days", "missing_days")
# A streak's days are kept for its notification (S9) with the last DAYS_SHOWN days, so a streak
# may not be longer; missing_days only counts.
_STREAK_DAYS: Final = ("summer_days", "heating_days")
_SUMMER_KEYS: Final = {f.name for f in fields(SummerConfig)}


def _summer(err: _Collector, value: object) -> SummerConfig | None:
    """The ``summer:`` block; an empty mapping means every default."""
    data = _mapping(err, "summer", value)
    if data is None:
        return None
    _unknown_keys(err, "summer.", data, _SUMMER_KEYS)
    values: dict[str, Any] = {}
    low, high = _SUMMER_TEMPERATURES
    for name in sorted(_SUMMER_KEYS & data.keys()):
        raw = data[name]
        path = f"summer.{name}"
        if name in _SUMMER_DAYS:
            most = DAYS_SHOWN if name in _STREAK_DAYS else None
            if (
                isinstance(raw, bool)
                or not isinstance(raw, int)
                or raw < 1
                or (most is not None and raw > most)
            ):
                span = "at least 1" if most is None else f"from 1 to {most}"
                err.add(path, f"must be a whole number of days {span}, but is {_describe(raw)}")
            else:
                values[name] = raw
        elif name == "forecast_days":
            # S10: Met.no's hourly forecast reaches the running day and the next.
            if (
                isinstance(raw, bool)
                or not isinstance(raw, int)
                or not 0 <= raw <= FORECAST_DAYS_MOST
            ):
                err.add(
                    path,
                    f"must be a whole number of days from 0 to {FORECAST_DAYS_MOST} (0 uses no "
                    f"forecast), but is {_describe(raw)}",
                )
            else:
                values[name] = raw
        elif name == "min_coverage":
            if not _finite(raw) or not 0.5 <= raw <= 1:
                err.add(
                    path,
                    "must be a share of the day from 0.5 to 1, such as 0.75 for 18 of 24 hours, "
                    f"but is {_describe(raw)}",
                )
            else:
                values[name] = float(raw)
        elif not _finite(raw) or not low <= raw <= high:
            err.add(
                path,
                f"must be a daily mean outdoor temperature in °C from {low:g} to {high:g}, but is "
                f"{_describe(raw)}",
            )
        else:
            values[name] = float(raw)
    summer = SummerConfig(**values)
    # Compared only where both are valid: a refused one has its own message already.
    both = all(name in values or name not in data for name in ("summer_from", "heating_below"))
    if both and summer.heating_below >= summer.summer_from:
        err.add(
            "summer.heating_below",
            f"must be lower than summer.summer_from ({summer.summer_from:g} °C), but is "
            f"{summer.heating_below:g} °C",
        )
    return summer


_INSIGHTS_KEYS: Final = {"summary", "summary_time"}


def _insights(err: _Collector, value: object) -> InsightsConfig | None:
    """The ``insights:`` block (concept section 5.8); an empty mapping means every default."""
    data = _mapping(err, "insights", value)
    if data is None:
        return None
    _unknown_keys(err, "insights.", data, _INSIGHTS_KEYS)
    values: dict[str, Any] = {}
    if "summary" in data:
        if not isinstance(data["summary"], bool):
            err.add(
                "insights.summary", f"must be true or false, but is {_describe(data['summary'])}"
            )
        else:
            values["summary"] = data["summary"]
    if "summary_time" in data:
        raw = data["summary_time"]
        match = _TIME_OF_DAY.fullmatch(raw.strip()) if isinstance(raw, str) else None
        if match is None:
            err.add(
                "insights.summary_time",
                f'must be a time of day such as "08:00" (hours:minutes, from 00:00 to 23:59), but '
                f"is {_describe(raw)}",
            )
        else:
            values["summary_time"] = time(int(match.group(1)), int(match.group(2)))
    return InsightsConfig(**values)


_PREHEAT_DURATIONS: Final = {
    # key: (shortest, longest), concept section 5.9
    "max_lead": (timedelta(minutes=15), timedelta(hours=4)),
    "dead_time": (timedelta(0), timedelta(hours=1)),
    "margin": (timedelta(0), timedelta(hours=1)),
}
_PREHEAT_KEYS: Final = {*_PREHEAT_DURATIONS, "min_rise", "min_samples", "heat_hours"}


def _span(value: timedelta) -> str:
    minutes = int(value.total_seconds() // 60)
    if minutes and minutes % 60 == 0:
        return f"{minutes // 60} hour{'s' if minutes != 60 else ''}"
    return f"{minutes} minutes"


def _preheat(err: _Collector, value: object) -> PreheatConfig | None:
    """The ``preheat:`` block (concept section 5.9); an empty mapping means every default."""
    data = _mapping(err, "preheat", value)
    if data is None:
        return None
    _unknown_keys(err, "preheat.", data, _PREHEAT_KEYS)
    values: dict[str, Any] = {}
    for name in sorted(_PREHEAT_DURATIONS.keys() & data.keys()):
        path = f"preheat.{name}"
        duration = _duration(err, path, data[name], positive=False)
        if duration is None:
            continue
        low, high = _PREHEAT_DURATIONS[name]
        if not low <= duration <= high:
            span = f"up to {_span(high)}" if not low else f"from {_span(low)} to {_span(high)}"
            err.add(path, f"must be {span}, but is {_describe(data[name])}")
        else:
            values[name] = duration
    if "min_rise" in data:
        raw = data["min_rise"]
        if not _finite(raw) or not 0.5 <= raw <= 5:
            err.add(
                "preheat.min_rise",
                f"must be a temperature difference from 0.5 to 5 K, but is {_describe(raw)}",
            )
        else:
            values["min_rise"] = float(raw)
    if "min_samples" in data:
        raw = data["min_samples"]
        if isinstance(raw, bool) or not isinstance(raw, int) or not 3 <= raw <= 30:
            err.add(
                "preheat.min_samples",
                f"must be a whole number from 3 to 30, but is {_describe(raw)}",
            )
        else:
            values["min_samples"] = raw
    if data.get("heat_hours") is not None:
        raw = data["heat_hours"]
        hours = parse_heat_hours(raw) if isinstance(raw, str) else None
        if hours is None:
            err.add(
                "preheat.heat_hours",
                'must be the local hours the boiler heats, such as "05:00-23:00" (HH:MM-HH:MM, '
                f"the start before the end), but is {_describe(raw)}",
            )
        else:
            values["heat_hours"] = hours
    return PreheatConfig(**values)


# Concept section 5.10: the window-open reminder's times, from seconds for the demo to 4 hours.
_REMINDER_TIMES: Final = (timedelta(seconds=10), timedelta(hours=4))
_REMINDER_REPEATS: Final = (0, 5)
_REMINDER_KEYS: Final = {f.name for f in fields(WindowReminderConfig)}
# W14a and W15: the guess's keys, each only with ``guess: true``, and their ranges.
_GUESS_FALLS: Final = (0.3, 5.0)
_GUESS_WITHIN: Final = (timedelta(minutes=10), timedelta(hours=4))
_GUESS_RECOVERS: Final = (0.1, 3.0)
# W14b: how far back the room's level before a rise is looked for, how far below it and how far
# below the highest the median must be.
_GUESS_BASELINES: Final = (timedelta(minutes=10), timedelta(hours=4))
_GUESS_BELOWS: Final = (0.1, 3.0)
_GUESS_DEEPS: Final = (1.0, 10.0)
# W16a: how long after a notified opening the other rooms of a group are held back.
_GUESS_SHARED_HOLDS: Final = (timedelta(minutes=1), timedelta(hours=2))
_GUESS_KEYS: Final = (
    "guess_shared",
    "guess_shared_hold",
    "guess_fall",
    "guess_within",
    "guess_recover",
    "guess_baseline",
    "guess_below",
    "guess_deep",
)
_OTHER_ROOM_KEYS: Final = {"id", "name", "windows"}


@dataclass(frozen=True, slots=True)
class _OtherRoomAt:
    """An entry of ``other_rooms`` and where it is, for the checks against the whole file."""

    index: int
    room: OtherRoom


def _other_room(err: _Collector, index: int, value: object) -> _OtherRoomAt | None:
    path = f"window_reminder.other_rooms[{index}]"
    data = _mapping(err, path, value)
    if data is None:
        return None
    _unknown_keys(err, f"{path}.", data, _OTHER_ROOM_KEYS)
    room_id: str | None = None
    if "id" not in data:
        err.add(f"{path}.id", "is required")
    elif not isinstance(data["id"], str) or not _ROOM_ID.fullmatch(data["id"]):
        err.add(
            f"{path}.id",
            "must be lower-case ASCII letters, digits and single underscores, starting and ending "
            f"with a letter or digit, but is {_describe(data['id'])}",
        )
    else:
        room_id = data["id"]
    name: str | None = None
    if "name" not in data:
        err.add(f"{path}.name", "is required")
    elif not isinstance(data["name"], str) or not data["name"].strip():
        err.add(f"{path}.name", f"must be a non-empty text, but is {_describe(data['name'])}")
    else:
        name = data["name"].strip()
    windows: tuple[str, ...] = ()
    if data.get("windows") is None:
        err.add(
            f"{path}.windows",
            "is required: a room without a thermostat is in the reminder only for its windows",
        )
    else:
        windows = _entity_list(err, f"{path}.windows", data["windows"], _WINDOW_DOMAINS)
        if not windows and isinstance(data["windows"], list) and not data["windows"]:
            err.add(f"{path}.windows", "must list at least one window contact")
    if room_id is None or name is None or not windows:
        return None
    return _OtherRoomAt(index, OtherRoom(id=room_id, name=name, windows=windows))


def _guess(err: _Collector, data: Mapping[str, Any], values: dict[str, Any]) -> None:
    """The guess's keys of the ``window_reminder:`` block (concept section 5.10, W13 to W15):
    each only with ``guess: true``, each within its range."""
    for name in _GUESS_KEYS:
        if name in data and data.get("guess") is not True:
            err.add(
                f"window_reminder.{name}",
                "is a setting of the guess from the room sensor, which is off: add "
                f'"guess: true" or remove {name}',
            )
    if data.get("guess") is not True:
        return
    for name, (low, high) in (
        ("guess_fall", _GUESS_FALLS),
        ("guess_recover", _GUESS_RECOVERS),
        ("guess_below", _GUESS_BELOWS),
        ("guess_deep", _GUESS_DEEPS),
    ):
        if name not in data:
            continue
        raw = data[name]
        if not _finite(raw) or not low <= raw <= high:
            err.add(
                f"window_reminder.{name}",
                f"must be a change of the dew point in K from {low:g} to {high:g}, but is "
                f"{_describe(raw)}",
            )
        else:
            values[name] = float(raw)
    for name, (shortest, longest), text in (
        ("guess_within", _GUESS_WITHIN, "10 minutes to 4 hours"),
        ("guess_baseline", _GUESS_BASELINES, "10 minutes to 4 hours"),
        ("guess_shared_hold", _GUESS_SHARED_HOLDS, "1 minute to 2 hours"),
    ):
        if name not in data:
            continue
        path = f"window_reminder.{name}"
        if name == "guess_shared_hold" and not data.get("guess_shared"):
            err.add(path, 'is a setting of "guess_shared", which is not set: add it or remove this')
            continue
        duration = _duration(err, path, data[name], positive=True)
        if duration is not None and not shortest <= duration <= longest:
            err.add(
                path,
                f'must be from {text} ("{_clock(shortest)}" to "{_clock(longest)}"), but is '
                f"{_describe(data[name])}",
            )
        elif duration is not None:
            values[name] = duration
    if "guess_shared" in data:
        groups = _shared_groups(err, data["guess_shared"])
        if groups is not None:
            values["guess_shared"] = groups


def _clock(value: timedelta) -> str:
    """A duration as the file writes it: ``HH:MM:SS``."""
    seconds = int(value.total_seconds())
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def _shared_groups(err: _Collector, raw: object) -> tuple[tuple[str, ...], ...] | None:
    """``guess_shared`` (W16a): a list of groups, each a list of at least two room ids, no id
    twice in a group or in two groups. That each id is a room of the file is checked by
    ``_check_shared`` once the rooms are known."""
    path = "window_reminder.guess_shared"
    if not isinstance(raw, list):
        err.add(path, f"must be a list of groups of room ids, but is {_describe(raw)}")
        return None
    groups: list[tuple[str, ...]] = []
    seen: dict[str, int] = {}
    for index, group in enumerate(raw):
        where = f"{path}[{index}]"
        if not isinstance(group, list):
            err.add(where, f"must be a list of at least two room ids, but is {_describe(group)}")
            continue
        if len(group) < 2:
            err.add(where, f"must list at least two room ids, but has {len(group)}")
        ids: list[str] = []
        for position, room_id in enumerate(group):
            if not isinstance(room_id, str):
                err.add(f"{where}[{position}]", f"must be a room id, but is {_describe(room_id)}")
            elif room_id in ids:
                err.add(f"{where}[{position}]", f'"{room_id}" is already in this group')
            elif room_id in seen:
                err.add(
                    f"{where}[{position}]",
                    f'"{room_id}" is already in guess_shared[{seen[room_id]}]: a room is in one '
                    "group only",
                )
            else:
                ids.append(room_id)
        for room_id in ids:
            seen[room_id] = index
        groups.append(tuple(ids))
    return tuple(groups)


def _check_damp(err: _Collector, data: Mapping[str, Any]) -> None:
    """A marked room (``damp_in_summer: true``) needs the block that reads the mark, and the
    outdoor humidity."""
    for key in ("rooms", "watched_rooms"):
        entries = data.get(key)
        for index, room in enumerate(entries if isinstance(entries, list) else []):
            if not isinstance(room, Mapping) or room.get("damp_in_summer") is not True:
                continue
            path = f"{key}[{index}].damp_in_summer"
            if data.get("summer_hints") is None:
                err.add(
                    path,
                    "is read by the summer hints, which are not configured: add "
                    '"summer_hints: {}" or remove it',
                )
            if data.get("outdoor_humidity") is None:
                err.add(path, "needs outdoor_humidity: name the outdoor humidity sensor there")


def _check_shared(err: _Collector, data: Mapping[str, Any]) -> None:
    """Every id of ``guess_shared`` is the id of an entry of ``rooms`` or ``watched_rooms`` (W16a),
    read from the file as it is, so that the index in a message is the file's even where an
    earlier group or id was refused, and a room refused for another reason is not reported again
    as unknown. An id already refused as a repeat is not looked at again."""
    block = data.get("window_reminder")
    groups = block.get("guess_shared") if isinstance(block, dict) else None
    if not isinstance(groups, list):
        return
    known: set[str] = set()
    for key in ("rooms", "watched_rooms"):
        entries = data.get(key)
        for entry in entries if isinstance(entries, list) else []:
            if isinstance(entry, dict) and isinstance(entry.get("id"), str):
                known.add(entry["id"])
    seen: set[str] = set()
    for index, group in enumerate(groups):
        for position, room_id in enumerate(group if isinstance(group, list) else []):
            if not isinstance(room_id, str) or room_id in seen:
                continue
            seen.add(room_id)
            if room_id not in known:
                err.add(
                    f"window_reminder.guess_shared[{index}][{position}]",
                    f'"{room_id}" is no room of rooms or watched_rooms',
                )


def _window_reminder(
    err: _Collector, value: object
) -> tuple[WindowReminderConfig | None, list[_OtherRoomAt]]:
    """The ``window_reminder:`` block (concept section 5.10); an empty mapping means every
    default. The entries of ``other_rooms`` are checked against the rest of the file by
    ``_check_other_rooms``."""
    data = _mapping(err, "window_reminder", value)
    if data is None:
        return None, []
    _unknown_keys(err, "window_reminder.", data, _REMINDER_KEYS)
    values: dict[str, Any] = {}
    shortest, longest = _REMINDER_TIMES
    for name in ("delay", "repeat_every"):
        if name not in data:
            continue
        path = f"window_reminder.{name}"
        duration = _duration(err, path, data[name], positive=True)
        if duration is not None and not shortest <= duration <= longest:
            err.add(
                path,
                f'must be from 10 seconds to 4 hours ("00:00:10" to "04:00:00"), but is '
                f"{_describe(data[name])}",
            )
        elif duration is not None:
            values[name] = duration
    if "repeats" in data:
        raw = data["repeats"]
        low, high = _REMINDER_REPEATS
        if isinstance(raw, bool) or not isinstance(raw, int) or not low <= raw <= high:
            err.add(
                "window_reminder.repeats",
                f"must be a whole number from {low} to {high}, but is {_describe(raw)}",
            )
        else:
            values["repeats"] = raw
    if "colder_than" in data:
        raw = data["colder_than"]
        low_t, high_t = _SUMMER_TEMPERATURES
        if not _finite(raw) or not low_t <= raw <= high_t:
            err.add(
                "window_reminder.colder_than",
                f"must be an outdoor temperature in °C from {low_t:g} to {high_t:g}, but is "
                f"{_describe(raw)}",
            )
        else:
            values["colder_than"] = float(raw)
    for name in ("detection", "on_leaving", "guess"):
        if name in data and not isinstance(data[name], bool):
            err.add(
                f"window_reminder.{name}", f"must be true or false, but is {_describe(data[name])}"
            )
        elif name in data:
            values[name] = data[name]
    _guess(err, data, values)
    others: list[_OtherRoomAt] = []
    raw_others = data.get("other_rooms")
    if raw_others is not None and not isinstance(raw_others, list):
        err.add(
            "window_reminder.other_rooms",
            f"must be a list of rooms, but is {_describe(raw_others)}",
        )
    for index, raw in enumerate(raw_others if isinstance(raw_others, list) else []):
        other = _other_room(err, index, raw)
        if other is not None:
            others.append(other)
    values["other_rooms"] = tuple(other.room for other in others)
    return WindowReminderConfig(**values), others


# Concept section 5.12: the temperature factor's range, and the time a room's risk must stay high
# before it is told, from seconds for the demo to a day.
_SURFACE_FACTORS: Final = (0.3, 0.95)
_HIGH_FOR: Final = (timedelta(seconds=10), timedelta(hours=24))
_MOULD_KEYS: Final = {f.name for f in fields(MouldConfig)}


def _mould(err: _Collector, value: object) -> MouldConfig | None:
    """The ``mould:`` block (concept section 5.12); an empty mapping means every default."""
    data = _mapping(err, "mould", value)
    if data is None:
        return None
    _unknown_keys(err, "mould.", data, _MOULD_KEYS)
    values: dict[str, Any] = {}
    if "surface_factor" in data:
        raw = data["surface_factor"]
        low, high = _SURFACE_FACTORS
        if not _finite(raw) or not low <= raw <= high:
            err.add(
                "mould.surface_factor",
                f"must be a number from {low:g} to {high:g}, but is {_describe(raw)}",
            )
        else:
            values["surface_factor"] = float(raw)
    if "high_for" in data:
        duration = _duration(err, "mould.high_for", data["high_for"], positive=True)
        shortest, longest = _HIGH_FOR
        if duration is not None and not shortest <= duration <= longest:
            err.add(
                "mould.high_for",
                'must be from 10 seconds to 24 hours ("00:00:10" to "24:00:00"), but is '
                f"{_describe(data['high_for'])}",
            )
        elif duration is not None:
            values["high_for"] = duration
    return MouldConfig(**values)


# Concept section 5.14: what the airing reminder's keys may be.
_AIRING_KEYS: Final = {f.name for f in fields(AiringConfig)}
_AIRING_GAP: Final = (0.5, 15.0)
_AIRING_SURFACE: Final = (50.0, 95.0)
_AIRING_ROOMS: Final = (1, 10)


def _clock_time(err: _Collector, path: str, raw: object) -> time | None:
    match = _TIME_OF_DAY.fullmatch(raw.strip()) if isinstance(raw, str) else None
    if match is None:
        err.add(
            path,
            f'must be a time of day such as "08:00" (hours:minutes, from 00:00 to 23:59), but is '
            f"{_describe(raw)}",
        )
        return None
    return time(int(match.group(1)), int(match.group(2)))


def _number_in(
    err: _Collector, path: str, raw: object, bounds: tuple[float, float], unit: str
) -> float | None:
    low, high = bounds
    if not _finite(raw):
        err.add(path, f"must be a number from {low:g} to {high:g}{unit}, but is {_describe(raw)}")
        return None
    value = float(raw)  # type: ignore[arg-type]  # _finite: an int or a float
    if not low <= value <= high:
        err.add(path, f"must be a number from {low:g} to {high:g}{unit}, but is {_describe(raw)}")
        return None
    return value


def _airing(err: _Collector, value: object) -> AiringConfig | None:
    """The ``airing_reminder:`` block (concept section 5.14); an empty mapping means every
    default. That it needs ``outdoor_humidity`` and ``mould`` is checked by ``parse``."""
    data = _mapping(err, "airing_reminder", value)
    if data is None:
        return None
    _unknown_keys(err, "airing_reminder.", data, _AIRING_KEYS)
    values: dict[str, Any] = {}
    clocks: dict[str, time] = {}
    for name in ("time", "catch_up_until"):
        if name in data and (clock := _clock_time(err, f"airing_reminder.{name}", data[name])):
            clocks[name] = clock
    values.update(clocks)
    if {"time", "catch_up_until"} <= clocks.keys() and clocks["catch_up_until"] < clocks["time"]:
        err.add(
            "airing_reminder.catch_up_until",
            f"must not be before time ({clocks['time']:%H:%M}), but is "
            f'"{clocks["catch_up_until"]:%H:%M}"',
        )
    elif "catch_up_until" in clocks and "time" not in data:
        default = DEFAULT_TIME
        if clocks["catch_up_until"] < default:
            err.add(
                "airing_reminder.catch_up_until",
                f'must not be before time ({default:%H:%M}, its default), but is "'
                f'{clocks["catch_up_until"]:%H:%M}"',
            )
    elif "time" in clocks and "catch_up_until" not in data:
        default = DEFAULT_CATCH_UP
        if default < clocks["time"]:
            err.add(
                "airing_reminder.time",
                f"must not be after catch_up_until ({default:%H:%M}, its default), but is "
                f'"{clocks["time"]:%H:%M}"',
            )
    for name, bounds, unit in (
        ("dew_point_gap", _AIRING_GAP, " K"),
        ("surface_from", _AIRING_SURFACE, " %"),
    ):
        if (
            name in data
            and (number := _number_in(err, f"airing_reminder.{name}", data[name], bounds, unit))
            is not None
        ):
            values[name] = number
    if "max_rooms" in data:
        raw = data["max_rooms"]
        low, high = _AIRING_ROOMS
        if isinstance(raw, bool) or not isinstance(raw, int) or not low <= raw <= high:
            err.add(
                "airing_reminder.max_rooms",
                f"must be a whole number from {low} to {high}, but is {_describe(raw)}",
            )
        else:
            values["max_rooms"] = raw
    if "recipients" in data:
        values["recipients"] = _recipients(err, data["recipients"], "airing_reminder")
    return AiringConfig(**values)


# Concept section 5.17: what the "Dry air" hint's keys may be.
_DRY_KEYS: Final = {f.name for f in fields(DryAirConfig)}
_DRY_BELOW: Final = (20.0, 40.0)
_DRY_DAYS: Final = (2, 7)


def _dry_air(err: _Collector, value: object) -> DryAirConfig | None:
    """The ``dry_air:`` block (concept section 5.17); an empty mapping means every default. That
    it needs ``mould`` and ``outdoor_temperature`` is checked by ``parse``."""
    data = _mapping(err, "dry_air", value)
    if data is None:
        return None
    _unknown_keys(err, "dry_air.", data, _DRY_KEYS)
    values: dict[str, Any] = {}
    if "below" in data:
        number = _number_in(err, "dry_air.below", data["below"], _DRY_BELOW, " %")
        if number is not None:
            values["below"] = number
    if "days" in data:
        raw = data["days"]
        low, high = _DRY_DAYS
        if isinstance(raw, bool) or not isinstance(raw, int) or not low <= raw <= high:
            err.add(
                "dry_air.days",
                f"must be a whole number from {low} to {high}, but is {_describe(raw)}",
            )
        else:
            values["days"] = raw
    if "recipients" in data:
        values["recipients"] = _recipients(err, data["recipients"], "dry_air")
    return DryAirConfig(**values)


def _radiator(err: _Collector, value: object) -> RadiatorConfig | None:
    """The ``radiator_check:`` block (concept section 5.16); an empty mapping means every
    default."""
    data = _mapping(err, "radiator_check", value)
    if data is None:
        return None
    _unknown_keys(err, "radiator_check.", data, {f.name for f in fields(RadiatorConfig)})
    values: dict[str, Any] = {}
    if "slower" in data:
        number = _number_in(err, "radiator_check.slower", data["slower"], SLOWER_RANGE, "")
        if number is not None:
            values["slower"] = number
    if "recipients" in data:
        values["recipients"] = _recipients(err, data["recipients"], "radiator_check")
    return RadiatorConfig(**values)


def _recipients(err: _Collector, raw: object, block: str) -> tuple[str, ...]:
    """A list of Home Assistant notify actions such as ``notify.mobile_app_<phone>``."""
    if not isinstance(raw, list):
        err.add(
            f"{block}.recipients",
            f"must be a list of notify actions such as notify.mobile_app_pixel_8, but is "
            f"{_describe(raw)}",
        )
        return ()
    result: list[str] = []
    for index, item in enumerate(raw):
        path = f"{block}.recipients[{index}]"
        action = _entity(err, path, item, ("notify",))
        if action is None:
            continue
        if action in result:
            err.add(path, f'"{action}" is listed twice')
        else:
            result.append(action)
    return tuple(result)


# Concept section 5.18: what the leaving note's keys and the entries of ``also`` may be.
_LEAVING_KEYS: Final = {f.name for f in fields(LeavingConfig)}
_ALSO_KEYS: Final = {f.name for f in fields(Also)}
_ALSO_DOMAINS: Final = ("switch", "binary_sensor", "input_boolean", "media_player")


def _also(err: _Collector, raw: object) -> tuple[Also, ...]:
    path = "leaving_note.also"
    if not isinstance(raw, list) or len(raw) > MOST_ALSO:
        err.add(path, f"must be a list of at most {MOST_ALSO} entries of entity and name")
        return ()
    result: list[Also] = []
    for index, item in enumerate(raw):
        where = f"{path}[{index}]"
        data = _mapping(err, where, item)
        if data is None:
            continue
        _unknown_keys(err, f"{where}.", data, _ALSO_KEYS)
        entity = _entity(err, f"{where}.entity", data.get("entity"), _ALSO_DOMAINS)
        name = data.get("name")
        if not isinstance(name, str) or not name.strip() or len(name) > NAME_LENGTH:
            err.add(
                f"{where}.name",
                f"must be a text of 1 to {NAME_LENGTH} characters, but is {_describe(name)}",
            )
            name = None
        if entity is None or name is None:
            continue
        if entity.split(".", 1)[1].startswith("cave_"):
            err.add(f"{where}.entity", f'"{entity}" is an entity of the system itself')
        elif any(other.entity == entity for other in result):
            err.add(f"{where}.entity", f'"{entity}" is listed twice')
        else:
            result.append(Also(entity, name.strip()))
    return tuple(result)


def _leaving(err: _Collector, value: object, away_delay: timedelta) -> LeavingConfig | None:
    """The ``leaving_note:`` block (concept section 5.18); an empty mapping means every default,
    ``after`` at most the ``away_delay``."""
    data = _mapping(err, "leaving_note", value)
    if data is None:
        return None
    _unknown_keys(err, "leaving_note.", data, _LEAVING_KEYS)
    values: dict[str, Any] = {"after": min(DEFAULT_AFTER, away_delay)}
    if "after" in data:
        after = _duration(err, "leaving_note.after", data["after"], positive=True)
        if after is not None:
            if after < SHORTEST_AFTER:
                err.add("leaving_note.after", "must be at least 10 seconds")
            elif after > away_delay:
                err.add("leaving_note.after", "must not be longer than away_delay")
            else:
                values["after"] = after
    for name in ("only_when_cold", "machines"):
        if name in data:
            if isinstance(data[name], bool):
                values[name] = data[name]
            else:
                err.add(
                    f"leaving_note.{name}", f"must be true or false, but is {_describe(data[name])}"
                )
    if "also" in data:
        values["also"] = _also(err, data["also"])
    if "recipients" in data:
        values["recipients"] = _recipients(err, data["recipients"], "leaving_note")
    return LeavingConfig(**values)


# Concept section 5.19: what guest mode's keys may be.
_GUEST_KEYS: Final = {f.name for f in fields(GuestConfig)}


def _guest(err: _Collector, value: object, presence: tuple[str, ...]) -> GuestConfig | None:
    """The ``guest_mode:`` block (concept section 5.19)."""
    data = _mapping(err, "guest_mode", value)
    if data is None:
        return None
    _unknown_keys(err, "guest_mode.", data, _GUEST_KEYS)
    entity: str | None = None
    if "entity" not in data:
        err.add("guest_mode.entity", "is needed: the input_boolean that switches guest mode")
    else:
        entity = _entity(err, "guest_mode.entity", data["entity"], ("input_boolean",))
    if entity is not None and entity.startswith("input_boolean.cave_"):
        err.add(
            "guest_mode.entity", f'"{entity}" is a helper of the system\'s own; name one of yours'
        )
    elif entity is not None and entity in presence:
        err.add(
            "guest_mode.entity",
            f'"{entity}" is listed in presence as well: take it out there, guest mode counts as '
            "presence by itself",
        )
    values: dict[str, Any] = {}
    if "remind_after" in data:
        days = data["remind_after"]
        if isinstance(days, int) and not isinstance(days, bool) and 1 <= days <= REMIND_MOST:
            values["remind_after"] = days
        else:
            err.add(
                "guest_mode.remind_after",
                f"must be a number of days from 1 to {REMIND_MOST}, but is {_describe(days)}",
            )
    if "recipients" in data:
        values["recipients"] = _recipients(err, data["recipients"], "guest_mode")
    if "ask_new_devices" in data:
        ask = data["ask_new_devices"]
        if isinstance(ask, bool):
            values["ask_new_devices"] = ask
        else:
            err.add("guest_mode.ask_new_devices", f"must be true or false, but is {_describe(ask)}")
    return None if entity is None else GuestConfig(entity, **values)


# Concept section 5.15: what the summer hints' keys may be.
_HINTS_KEYS: Final = {f.name for f in fields(SummerHintsConfig)}
_HINTS_NUMBERS: Final = (
    ("room_from", (15.0, 35.0), " °C"),
    ("cooler_by", (0.5, 10.0), " K"),
    ("day_from", (5.0, 30.0), " °C"),
    ("wall_below", (0.0, 6.0), " K"),
)


def _hours(err: _Collector, path: str, raw: object) -> tuple[time, time] | None:
    """ "HH:MM-HH:MM", the start before the end."""
    parts = raw.split("-") if isinstance(raw, str) else []
    matches = [_TIME_OF_DAY.fullmatch(part.strip()) for part in parts]
    found = [time(int(m.group(1)), int(m.group(2))) for m in matches if m is not None]
    if len(parts) != 2 or len(found) != 2 or found[0] >= found[1]:
        err.add(
            path,
            f'must be two times of day such as "18:00-22:30", the first before the second, but '
            f"is {_describe(raw)}",
        )
        return None
    return found[0], found[1]


def _summer_hints(err: _Collector, value: object) -> SummerHintsConfig | None:
    """The ``summer_hints:`` block (concept section 5.15); an empty mapping means every
    default."""
    data = _mapping(err, "summer_hints", value)
    if data is None:
        return None
    _unknown_keys(err, "summer_hints.", data, _HINTS_KEYS)
    values: dict[str, Any] = {}
    for name, bounds, unit in _HINTS_NUMBERS:
        if (
            name in data
            and (number := _number_in(err, f"summer_hints.{name}", data[name], bounds, unit))
            is not None
        ):
            values[name] = number
    for name in ("evening", "morning"):
        if name in data and (hours := _hours(err, f"summer_hints.{name}", data[name])):
            values[name] = hours
    if data.get("weather") is not None:
        values["weather"] = _entity(
            err, "summer_hints.weather", data["weather"], ("weather", "sensor")
        )
    if "recipients" in data:
        values["recipients"] = _recipients(err, data["recipients"], "summer_hints")
    return SummerHintsConfig(**values)


def _room_damp(err: _Collector, data: Mapping[str, Any], optional: dict[str, Any]) -> None:
    """A room's ``damp_in_summer``: true needs both of its sensors (E8)."""
    raw = data["damp_in_summer"]
    if not isinstance(raw, bool):
        err.add("damp_in_summer", f"must be true or false, but is {_describe(raw)}")
        return
    optional["damp_in_summer"] = raw
    if raw and not (data.get("temperature_sensor") and data.get("humidity_sensor")):
        err.add(
            "damp_in_summer",
            "true needs a temperature_sensor and a humidity_sensor: the dew point of the room is "
            "compared with the outdoor air's",
        )


# Concept section 5.13: what sensor_correction_max may be, in K.
_CORRECTION_MAX_RANGE: Final = (0.5, 6.0)


def _room_correction(
    err: _Collector, data: Mapping[str, Any], raw_trvs: object, optional: dict[str, Any]
) -> None:
    """A room's ``sensor_correction``, ``full_warmup`` and ``sensor_correction_max`` (section 5.13):
    ``sensor_correction: true`` needs a room sensor and thermostats that take no external
    temperature, the others need it."""
    on = data.get("sensor_correction", False)
    if not isinstance(on, bool):
        err.add("sensor_correction", f"must be true or false, but is {_describe(on)}")
        on = False
    elif "sensor_correction" in data:
        optional["sensor_correction"] = on
    if on and not data.get("temperature_sensor"):
        err.add(
            "sensor_correction",
            "true needs a temperature_sensor: the correction follows the room sensor's reading",
        )
    if on and isinstance(raw_trvs, list):
        for index, trv in enumerate(raw_trvs):
            if isinstance(trv, Mapping) and trv.get("external_temperature") is not None:
                err.add(
                    "sensor_correction",
                    f"true is for thermostats without an input for the room's temperature, but "
                    f"trvs[{index}] has external_temperature: that thermostat regulates on the "
                    "room sensor already",
                )
    if "full_warmup" in data:
        full = data["full_warmup"]
        if not isinstance(full, bool):
            err.add("full_warmup", f"must be true or false, but is {_describe(full)}")
        elif full and not on:
            err.add("full_warmup", "true needs sensor_correction: true")
        else:
            optional["full_warmup"] = full
    if "sensor_correction_max" not in data:
        return
    raw = data["sensor_correction_max"]
    low, high = _CORRECTION_MAX_RANGE
    if not on:
        err.add("sensor_correction_max", "needs sensor_correction: true")
    elif not _finite(raw) or not low <= raw <= high:
        err.add(
            "sensor_correction_max",
            f"must be a temperature difference from {low:g} to {high:g} K, but is {_describe(raw)}",
        )
    else:
        optional["sensor_correction_max"] = float(raw)


def _room_mould(err: _Collector, data: Mapping[str, Any], optional: dict[str, Any]) -> None:
    """A room's ``mould``: false leaves it out; true needs both of its sensors (M1)."""
    if not isinstance(data["mould"], bool):
        err.add("mould", f"must be true or false, but is {_describe(data['mould'])}")
        return
    optional["mould"] = data["mould"]
    if data["mould"] and not (data.get("temperature_sensor") and data.get("humidity_sensor")):
        err.add(
            "mould",
            "true needs a temperature_sensor and a humidity_sensor: the mould guard reads the "
            "room's temperature and humidity where they are measured, never the thermostats'",
        )


def _check_other_rooms(
    err: _Collector,
    others: list[_OtherRoomAt],
    rooms: list[tuple[int, RoomConfig]],
    elsewhere: Mapping[str, str],
) -> None:
    """An entry's id is none of the rooms' and no other entry's; its windows are named nowhere
    else in the file (concept section 5.10)."""
    ids = {room.id: f"rooms[{index}]" for index, room in rooms}
    named: dict[str, str] = {}
    for index, room in rooms:
        for entity_id, field_name in room.entities():
            named.setdefault(entity_id, f'room "{room.id}" (rooms[{index}]), {field_name}')
    named.update({key: value for key, value in elsewhere.items() if key not in named})
    for other in others:
        path = f"window_reminder.other_rooms[{other.index}]"
        if other.room.id in ids:
            err.add(f"{path}.id", f'"{other.room.id}" is already used by {ids[other.room.id]}')
        ids.setdefault(other.room.id, path)
        for window_index, entity_id in enumerate(other.room.windows):
            if entity_id in named:
                err.add(
                    f"{path}.windows[{window_index}]",
                    f'"{entity_id}" is already named in {named[entity_id]}; a room without a '
                    "thermostat has window contacts of its own",
                )
            named.setdefault(entity_id, f"{path}.windows")


_WATCHED_ROOM_KEYS: Final = {f.name for f in fields(WatchedRoomConfig)}


def _watched_room(
    err: _Collector, index: int, value: object, mould: bool, reminder: bool
) -> WatchedRoomConfig | None:
    """An entry of ``watched_rooms``: a room with a temperature sensor and no thermostat.
    ``mould`` says whether the mould guard is configured; without it the room's ``mould`` is
    refused, as a heated room's is. ``reminder`` says whether the window reminder is; without it
    the room's ``window_reminder`` is refused (concept section 5.10, W13)."""
    path = f"watched_rooms[{index}]"
    raw_id = value.get("id") if isinstance(value, dict) else None
    label = (
        f'watched room "{raw_id}" ({path})'
        if isinstance(raw_id, str)
        else f"watched room {index + 1} ({path})"
    )
    with err.room(label):
        data = _mapping(err, "", value)
        if data is None:
            return None
        _unknown_keys(err, "", data, _WATCHED_ROOM_KEYS)
        room_id: str | None = None
        if "id" not in data:
            err.add("id", "is required")
        elif not isinstance(data["id"], str) or not _ROOM_ID.fullmatch(data["id"]):
            err.add(
                "id",
                "must be lower-case ASCII letters, digits and single underscores, starting and "
                f"ending with a letter or digit, but is {_describe(data['id'])}",
            )
        else:
            room_id = data["id"]
        name: str | None = None
        if "name" not in data:
            err.add("name", "is required")
        elif not isinstance(data["name"], str) or not data["name"].strip():
            err.add("name", f"must be a non-empty text, but is {_describe(data['name'])}")
        else:
            name = data["name"].strip()
        temperature: str | None = None
        if data.get("temperature_sensor") is None:
            err.add(
                "temperature_sensor",
                "is required: a room without a thermostat is watched through its own sensor",
            )
        else:
            temperature = _entity(
                err, "temperature_sensor", data["temperature_sensor"], ("sensor",)
            )
        humidity: str | None = None
        humidity_refused = False
        if data.get("humidity_sensor") is not None:
            humidity = _entity(err, "humidity_sensor", data["humidity_sensor"], ("sensor",))
            if humidity is None:
                humidity_refused = True
            elif humidity == temperature:
                err.add(
                    "humidity_sensor",
                    "must not be the temperature_sensor: a sensor reports one of the two",
                )
                humidity_refused = True
        optional: dict[str, Any] = {}
        if "mould" in data:
            if not mould:
                err.add(
                    "mould",
                    'is a setting of the mould guard, which is not configured: add "mould: {}" '
                    "or remove the room's mould",
                )
            elif not isinstance(data["mould"], bool):
                err.add("mould", f"must be true or false, but is {_describe(data['mould'])}")
            elif data["mould"] and data.get("humidity_sensor") is None:
                err.add(
                    "mould",
                    "true needs a humidity_sensor: the mould guard reads the room's temperature "
                    "and humidity",
                )
            else:
                optional["mould"] = data["mould"]
        if "window_reminder" in data:
            if not reminder:
                err.add(
                    "window_reminder",
                    "is a setting of the window reminder, which is not configured: add "
                    '"window_reminder: {}" or remove the room\'s window_reminder',
                )
            elif not isinstance(data["window_reminder"], bool):
                err.add(
                    "window_reminder",
                    f"must be true or false, but is {_describe(data['window_reminder'])}",
                )
            else:
                optional["window_reminder"] = data["window_reminder"]
        if "damp_in_summer" in data:
            _room_damp(err, data, optional)
        if room_id is None or name is None or temperature is None or humidity_refused:
            return None
        return WatchedRoomConfig(
            id=room_id,
            name=name,
            temperature_sensor=temperature,
            humidity_sensor=humidity,
            **optional,
        )


def _watched_rooms(
    err: _Collector,
    value: object,
    mould: bool,
    rooms: list[tuple[int, RoomConfig]],
    reminder: bool,
) -> tuple[WatchedRoomConfig, ...]:
    """The ``watched_rooms:`` list. Each id is distinct from every heated room's and every other
    watched room's: an id names one room of the home. It may be the id of an entry of the window
    reminder's ``other_rooms``, which is the same room's window contacts: neither makes an entity
    the other's would. Each humidity sensor belongs to one watched room: the notification
    package keys a room's "High humidity" by it."""
    if not isinstance(value, list):
        err.add("watched_rooms", f"must be a list of rooms, but is {_describe(value)}")
        return ()
    ids = {room.id: f"rooms[{index}]" for index, room in rooms}
    # The heated rooms' temperature sensors that cave_heating creates (work package 50) are not a
    # room's sensor, as for a heated room.
    room_temperatures = {f"sensor.cave_{room.id}_temperature": room.id for _, room in rooms}
    humidity_sensors: dict[str, str] = {}
    watched: list[WatchedRoomConfig] = []
    for index, raw in enumerate(value):
        room = _watched_room(err, index, raw, mould, reminder)
        if room is None:
            continue
        path = f"watched_rooms[{index}]"
        taken = room.id in ids
        shared = room.humidity_sensor is not None and room.humidity_sensor in humidity_sensors
        created = room.temperature_sensor in room_temperatures
        with err.room(f'watched room "{room.id}" ({path})'):
            if taken:
                err.add("id", f"is already used by {ids[room.id]}")
            if created:
                err.add(
                    "temperature_sensor",
                    f'"{room.temperature_sensor}" is the temperature sensor of room '
                    f'"{room_temperatures[room.temperature_sensor]}" that cave_heating creates, '
                    "not a room sensor",
                )
            if shared and room.humidity_sensor is not None:
                err.add(
                    "humidity_sensor",
                    f"is already the humidity_sensor of {humidity_sensors[room.humidity_sensor]}",
                )
        if taken or shared or created:
            continue
        ids[room.id] = path
        if room.humidity_sensor is not None:
            humidity_sensors[room.humidity_sensor] = path
        watched.append(room)
    return tuple(watched)


_HOLIDAY_KEYS: Final = {f.name for f in fields(HolidayConfig)}


def _holiday(err: _Collector, value: object) -> HolidayConfig | None:
    """The ``holiday:`` block (concept section 5.11); an empty mapping means every default."""
    data = _mapping(err, "holiday", value)
    if data is None:
        return None
    _unknown_keys(err, "holiday.", data, _HOLIDAY_KEYS)
    values: dict[str, Any] = {}
    if data.get("calendar") is not None:
        values["calendar"] = _entity(err, "holiday.calendar", data["calendar"], ("calendar",))
    if data.get("title") is not None:
        raw = data["title"]
        if not isinstance(raw, str) or not raw.strip():
            err.add("holiday.title", f"must be a non-empty text, but is {_describe(raw)}")
        elif data.get("calendar") is None:
            err.add(
                "holiday.title",
                "is the text a calendar event's title must contain, but no holiday.calendar is "
                "named: name the calendar, or remove the title",
            )
        else:
            values["title"] = raw.strip()
    elif data.get("calendar") is not None:
        err.add(
            "holiday.title",
            "is needed with holiday.calendar: the text an event's title must contain, such as "
            '"Holiday", so that not every event of the calendar is a holiday',
        )
    if "wait_after_end" in data:
        wait = _duration(err, "holiday.wait_after_end", data["wait_after_end"], positive=False)
        if wait is not None and wait > WAIT_MOST:
            err.add(
                "holiday.wait_after_end",
                f'must be from 0 to 24 hours ("00:00:00" to "24:00:00"), but is '
                f"{_describe(data['wait_after_end'])}",
            )
        elif wait is not None:
            values["wait_after_end"] = wait
    return HolidayConfig(**{key: item for key, item in values.items() if item is not None})


_DAYS_OFF_KEYS: Final = {f.name for f in fields(DaysOffConfig)}


def _days_off(err: _Collector, value: object, holiday: object) -> DaysOffConfig | None:
    """The ``days_off:`` block (concept section 5.20); an empty mapping means the two switches
    alone. ``holiday`` is the holiday mode's block as the file has it."""
    data = _mapping(err, "days_off", value)
    if data is None:
        return None
    _unknown_keys(err, "days_off.", data, _DAYS_OFF_KEYS)
    path, calendar = "days_off.public_holidays", None
    if data.get("public_holidays") is not None:
        calendar = _entity(err, path, data["public_holidays"], ("calendar",))
    if calendar is not None and isinstance(holiday, dict) and holiday.get("calendar") == calendar:
        err.add(
            path,
            f'"{calendar}" is the holiday mode\'s calendar (holiday.calendar), which says when the '
            "home is left: name the calendar of the public holidays",
        )
    return DaysOffConfig(calendar)


def parse(data: object) -> HeatingConfig:
    """Validate parsed YAML and build the configuration. Raises ConfigError on any problem."""
    if data is None:
        raise ConfigError(['the file is empty; it needs at least "version: 1"'])
    if not isinstance(data, dict):
        raise ConfigError([f"the file must be a mapping of keys to values, but is {data!r}"])
    data = migrate(dict(data))
    err = _Collector()
    _unknown_keys(err, "", data, _TOP_KEYS)

    presence: tuple[str, ...] = ()
    if data.get("presence") is not None:
        presence = _entity_list(err, "presence", data["presence"], None)
    top: dict[str, Any] = {}
    if "away_delay" in data:
        top["away_delay"] = _duration(err, "away_delay", data["away_delay"], positive=False)
    if "away_temperature" in data:
        top["away_temperature"] = _temperature(err, "away_temperature", data["away_temperature"])
    if data.get("heat_while_away") is not None:
        raw = data["heat_while_away"]
        hours = parse_heat_hours(raw) if isinstance(raw, str) else None
        if hours is None:
            err.add(
                "heat_while_away",
                'must be the local hours in which an empty home is heated, such as "17:00-22:00" '
                f"(HH:MM-HH:MM, the start before the end), but is {_describe(raw)}",
            )
        else:
            top["heat_while_away"] = hours
        if not presence:
            err.add("heat_while_away", "needs presence: without it the home is never empty")

    defaults: dict[str, Any] = {}
    if data.get("defaults") is not None:
        raw_defaults = _mapping(err, "defaults", data["defaults"])
        if raw_defaults is not None:
            _unknown_keys(err, "defaults.", raw_defaults, set(_ROOM_DEFAULT_KEYS))
            defaults = _room_defaults(err, "defaults.", raw_defaults)

    timing = _timing(err, data["timing"]) if data.get("timing") is not None else Timing()

    outdoor: str | None = None
    if data.get("outdoor_temperature") is not None:
        outdoor = _entity(
            err, "outdoor_temperature", data["outdoor_temperature"], ("weather", "sensor")
        )
    summer: SummerConfig | None = None
    if data.get("summer") is not None:
        summer = _summer(err, data["summer"])
        if data.get("outdoor_temperature") is None:
            err.add(
                "summer",
                "needs outdoor_temperature: the summer mode judges the days by the outdoor "
                "temperature, so name a weather entity or a temperature sensor there",
            )

    insights: InsightsConfig | None = None
    if data.get("insights") is not None:
        insights = _insights(err, data["insights"])

    preheat: PreheatConfig | None = None
    if data.get("preheat") is not None:
        preheat = _preheat(err, data["preheat"])
    window_reminder: WindowReminderConfig | None = None
    other_rooms: list[_OtherRoomAt] = []
    if data.get("window_reminder") is not None:
        window_reminder, other_rooms = _window_reminder(err, data["window_reminder"])
    mould: MouldConfig | None = None
    if data.get("mould") is not None:
        mould = _mould(err, data["mould"])
    outdoor_humidity: str | None = None
    if data.get("outdoor_humidity") is not None:
        outdoor_humidity = _entity(err, "outdoor_humidity", data["outdoor_humidity"], ("sensor",))
        if data.get("outdoor_temperature") is None:
            err.add(
                "outdoor_humidity",
                "needs outdoor_temperature: a dew point needs both, so name a weather entity or "
                "a temperature sensor there",
            )
    airing: AiringConfig | None = None
    if data.get("airing_reminder") is not None:
        airing = _airing(err, data["airing_reminder"])
        if data.get("outdoor_humidity") is None:
            err.add(
                "airing_reminder",
                "needs outdoor_humidity: the reminder compares the outdoor air's dew point with "
                "the rooms', so name the outdoor humidity sensor there",
            )
        if data.get("mould") is None:
            err.add(
                "airing_reminder",
                "needs the mould guard, which supplies the rooms and the humidity of their "
                'walls: add "mould: {}"',
            )

    leaving: LeavingConfig | None = None
    if data.get("leaving_note") is not None:
        away_delay = top.get("away_delay")
        leaving = _leaving(
            err,
            data["leaving_note"],
            HeatingConfig().away_delay if away_delay is None else away_delay,
        )
        if not presence:
            err.add("leaving_note", "needs presence: the note comes when everybody has left")

    guest: GuestConfig | None = None
    if data.get("guest_mode") is not None:
        guest = _guest(err, data["guest_mode"], presence)

    radiator_check: RadiatorConfig | None = None
    if data.get("radiator_check") is not None:
        radiator_check = _radiator(err, data["radiator_check"])
        for key, why in (
            ("preheat", "it reads the pre-heat's warm-ups"),
            ("insights", "it keeps its lines in the book of days"),
            ("outdoor_temperature", "it compares warm-ups at a like outdoor temperature"),
        ):
            if data.get(key) is None:
                add = key if key == "outdoor_temperature" else f"{key}: {{}}"
                err.add("radiator_check", f'needs {key}: {why}; add "{add}"')

    holiday: HolidayConfig | None = None
    if data.get("holiday") is not None:
        holiday = _holiday(err, data["holiday"])

    days_off: DaysOffConfig | None = None
    if data.get("days_off") is not None:
        days_off = _days_off(err, data["days_off"], data.get("holiday"))

    hints: SummerHintsConfig | None = None
    if data.get("summer_hints") is not None:
        hints = _summer_hints(err, data["summer_hints"])
        if data.get("outdoor_temperature") is None:
            err.add(
                "summer_hints",
                "needs outdoor_temperature: the hints compare the rooms with it",
            )
        elif hints is not None and hints.weather == outdoor:
            err.add(
                "summer_hints.weather",
                "must not be the outdoor_temperature: it is a second source",
            )

    dry_air: DryAirConfig | None = None
    if data.get("dry_air") is not None:
        dry_air = _dry_air(err, data["dry_air"])
        if data.get("mould") is None:
            err.add(
                "dry_air",
                "needs the mould guard, which supplies the rooms and says which are damp: add "
                '"mould: {}"',
            )
        if data.get("outdoor_temperature") is None:
            err.add("dry_air", "needs outdoor_temperature, to know the cold days")

    rooms: list[tuple[int, RoomConfig]] = []
    raw_rooms = data.get("rooms")
    if raw_rooms is not None and not isinstance(raw_rooms, list):
        err.add("rooms", f"must be a list of rooms, but is {_describe(raw_rooms)}")
    for index, raw in enumerate(raw_rooms if isinstance(raw_rooms, list) else []):
        room = _room(err, index, raw, defaults)
        if room is not None:
            rooms.append((index, room))
            label = f'room "{room.id}" (rooms[{index}])'
            if (
                room.window_detection
                and data.get("insights") is None
                and data.get("preheat") is None
                and data.get("window_reminder") is None
            ):
                with err.room(label):
                    err.add(
                        "window_detection",
                        "is read by the heating insights, the pre-heat and the window reminder "
                        'only, none of which is configured: add "insights: {}", "preheat: {}" or '
                        '"window_reminder: {}", or remove window_detection',
                    )
            if room.preheat is not None and data.get("preheat") is None:
                with err.room(label):
                    err.add(
                        "preheat",
                        'is a setting of the pre-heat, which is not configured: add "preheat: {}" '
                        "or remove the room's preheat",
                    )
            if isinstance(raw, dict) and "window_reminder" in raw and window_reminder is None:
                with err.room(label):
                    err.add(
                        "window_reminder",
                        "is a setting of the window reminder, which is not configured: add "
                        '"window_reminder: {}" or remove the room\'s window_reminder',
                    )
            if not room.guest_mode and data.get("guest_mode") is None:
                with err.room(label):
                    err.add(
                        "guest_mode",
                        "false is a setting of guest mode, which is not configured: add the block "
                        "guest_mode or remove the room's guest_mode",
                    )
            if not room.guest_mode and not presence:
                with err.room(label):
                    err.add(
                        "guest_mode",
                        "false needs presence: the room is set back when everybody listed there "
                        "has left",
                    )
            if isinstance(raw, dict) and "mould" in raw and mould is None:
                with err.room(label):
                    err.add(
                        "mould",
                        'is a setting of the mould guard, which is not configured: add "mould: {}" '
                        "or remove the room's mould",
                    )
    _check_unique(err, rooms)
    # Presence may name a binary sensor; outdoor_temperature is a weather entity or a sensor.
    _check_other_rooms(err, other_rooms, rooms, dict.fromkeys(presence, "presence"))
    watched: tuple[WatchedRoomConfig, ...] = ()
    if data.get("watched_rooms") is not None:
        watched = _watched_rooms(
            err, data["watched_rooms"], mould is not None, rooms, window_reminder is not None
        )
    _check_shared(err, data)
    _check_damp(err, data)

    if err.errors:
        raise ConfigError(err.errors)
    return HeatingConfig(
        version=data["version"],
        presence=presence,
        rooms=tuple(room for _, room in rooms),
        timing=timing,
        outdoor_temperature=outdoor,
        outdoor_humidity=outdoor_humidity,
        summer=summer,
        insights=insights,
        preheat=preheat,
        window_reminder=window_reminder,
        holiday=holiday,
        mould=mould,
        watched_rooms=watched,
        airing_reminder=airing,
        leaving_note=leaving,
        guest_mode=guest,
        days_off=days_off,
        radiator_check=radiator_check,
        summer_hints=hints,
        dry_air=dry_air,
        **{key: value for key, value in top.items() if value is not None},
    )
