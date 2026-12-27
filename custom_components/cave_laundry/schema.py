"""The format of laundry.yaml: loading and validation (concept section 17.4).

This module imports nothing from Home Assistant, so the validator (``validate.py``) can use it in
a container where Home Assistant is not running, and the integration uses exactly the same
rules. Every message names the field it is about.

The file names any Home Assistant sensor that gives a plug's power (W or kW) and, optionally, its
energy counter and its switch: a FRITZ! plug's, a Shelly plug's, or another make's. Which unit a
sensor reports, and whether it exists, only the running system can tell.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any, Final

import yaml

from .care import CareEntry, parse_care

CURRENT_VERSION: Final = 1

# Home Assistant's own rule for entity IDs (homeassistant.core.valid_entity_id).
_ENTITY_ID: Final = re.compile(r"^(?!.+__)(?!_)[\da-z_]+(?<!_)\.(?!_)[\da-z_]+(?<!_)$")
_DURATION: Final = re.compile(r"^(\d+):([0-5]?\d)(?::([0-5]?\d))?$")
# A machine's id: the end of its entity IDs (sensor.cave_laundry_<id>).
_ID: Final = re.compile(r"^[a-z][a-z0-9_]{0,39}$")

KINDS: Final = ("washing_machine", "dryer")

# How often the plug's power reading changes at most: a FRITZ!Box refreshes a FRITZ! plug's power
# about every two minutes (concept section 17.2); a plug on Wi-Fi reports within seconds. L6's
# "longer than a refresh" (and at least two minutes) and L8's "two refreshes" count it, and the
# defaults below that depend on how long a reading is held are derived from it.
DEFAULT_REFRESH: Final = timedelta(minutes=2)
MIN_REFRESH: Final = timedelta(seconds=5)
MAX_REFRESH: Final = timedelta(minutes=10)
# A plug for a socket of 16 A at 230 V carries at most this much (concept section 17.1).
MAX_PLUG_POWER: Final = 3680.0
MIN_PLUG_POWER: Final = 100.0


@dataclass(frozen=True, slots=True)
class Thresholds:
    """L2 and L3's thresholds of one machine, and L4's reminder."""

    start_power: float  # W
    start_after: timedelta
    stop_power: float  # W
    stop_after: timedelta
    min_run: timedelta
    ignore_short: timedelta
    remind_after: timedelta | None = None
    off_power: float | None = None  # W


# The defaults, set from the simulated cycles (sim/cave_sim/fritz/cycles.py), to be adjusted from
# the first real cycle (docs/laundry.md). Those that depend on how long a reading is held are
# derived from ``refresh``, so that they hold for a plug that refreshes every two minutes (a
# FRITZ!Box) and for one that reports within seconds (a Shelly plug, ``refresh`` about 10 s):
#
# * A washing machine draws about 1 W in standby, also with a delayed start set, 100 to 300 W
#   while it washes, often in drum turns of 10 to 20 seconds with stops below 5 W between them,
#   and about 2 W in its pauses of up to four minutes. ignore_short is half a refresh: shorter than
#   one held reading, so that every turn the plug shows ends L3's waiting (a washing machine has no
#   crease protection, and a rise after a stop is its program), and with a fast plug shorter than a
#   turn. stop_after is longer than the longest pause as seen (four minutes, one refresh, Home
#   Assistant's poll of up to 30 seconds) plus ignore_short, and at least ten minutes.
# * A dryer draws hundreds of watts until its program ends, then its crease protection turns the
#   drum at about 150 W for 20 seconds every five minutes: start_power lies above that (L2), and
#   ignore_short covers one turn held for a refresh, with a turn's length and a poll on top (one
#   refresh and a minute). stop_after is two minutes longer than that, and at least five minutes.
PAUSE_SEEN: Final = timedelta(minutes=4, seconds=30)  # a washing machine's longest pause and a poll


def defaults(kind: str, refresh: timedelta = timedelta(minutes=2)) -> Thresholds:
    """The defaults of a machine of ``kind`` behind a plug that refreshes every ``refresh``."""
    if kind == "dryer":
        ignore = refresh + timedelta(minutes=1)
        return Thresholds(
            start_power=300.0,
            start_after=timedelta(minutes=1),
            stop_power=5.0,
            stop_after=max(timedelta(minutes=5), ignore + timedelta(minutes=2)),
            min_run=timedelta(minutes=10),
            ignore_short=ignore,
        )
    ignore = max(refresh / 2, timedelta(seconds=1))
    return Thresholds(
        start_power=10.0,
        start_after=timedelta(minutes=1),
        stop_power=5.0,
        stop_after=max(timedelta(minutes=10), PAUSE_SEEN + refresh + ignore),
        min_run=timedelta(minutes=10),
        ignore_short=ignore,
    )


# The defaults with the default refresh of two minutes.
DEFAULTS: Final[dict[str, Thresholds]] = {
    kind: defaults(kind) for kind in ("washing_machine", "dryer")
}

# The bounds of each duration: (least, most).
_BOUNDS: Final[dict[str, tuple[timedelta, timedelta]]] = {
    "start_after": (timedelta(seconds=1), timedelta(minutes=30)),
    "stop_after": (timedelta(minutes=1), timedelta(hours=2)),
    "min_run": (timedelta(minutes=1), timedelta(hours=6)),
    "ignore_short": (timedelta(seconds=1), timedelta(minutes=30)),
    "remind_after": (timedelta(minutes=5), timedelta(hours=12)),
}


@dataclass(frozen=True, slots=True)
class MachineConfig:
    """One machine and its plug, with the defaults applied."""

    id: str
    name: str
    kind: str
    power: str
    max_power: float
    thresholds: Thresholds
    energy: str | None = None
    switch: str | None = None
    care: tuple[CareEntry, ...] = ()
    tell_short_run: bool = False
    """L15, a dryer's only."""

    def entities(self) -> Iterator[tuple[str, str]]:
        """Yield every entity the machine names, with the key that names it."""
        yield self.power, "power"
        if self.energy is not None:
            yield self.energy, "energy"
        if self.switch is not None:
            yield self.switch, "switch"


@dataclass(frozen=True, slots=True)
class LaundryConfig:
    """The whole laundry configuration."""

    machines: tuple[MachineConfig, ...]
    version: int = CURRENT_VERSION
    refresh: timedelta = DEFAULT_REFRESH
    recipients: tuple[str, ...] = ()
    price_entity: str | None = None

    @property
    def switches(self) -> tuple[str, ...]:
        """The plugs' switches, which are hidden in Home Assistant's own dashboards (L1)."""
        return tuple(machine.switch for machine in self.machines if machine.switch is not None)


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


def load_file(path: Path) -> LaundryConfig:
    """Read and validate a laundry.yaml. Raises ConfigError listing every problem."""
    data = read_file(path)
    try:
        return parse(data)
    except (OverflowError, RecursionError, ValueError) as err:
        raise ConfigError([f"the file contains a value that cannot be used: {err}"]) from err


# --- Validation -------------------------------------------------------------------------------


class _Collector:
    """Collects problems, each prefixed with the field it belongs to."""

    def __init__(self) -> None:
        self.errors: list[str] = []

    def add(self, path: str, message: str) -> None:
        self.errors.append(f'field "{path}": {message}' if path else message)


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


def _duration(
    err: _Collector, path: str, value: object, minimum: timedelta, maximum: timedelta
) -> timedelta | None:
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
            f'must be a duration such as "00:10:00" (hours:minutes:seconds) or a number of '
            f"seconds, but is {_describe(value)}",
        )
        return None
    if not minimum <= result <= maximum:
        err.add(
            path,
            f"must be between {minimum.total_seconds():g} and {maximum.total_seconds():g} "
            f"seconds, but is {result.total_seconds():g} seconds",
        )
        return None
    return result


def _watts(
    err: _Collector, path: str, value: object, minimum: float, maximum: float
) -> float | None:
    """A power in watts within its bounds, the lower one excluded."""
    if not _finite(value):
        err.add(path, f"must be a power in watts (a number), but is {_describe(value)}")
        return None
    watts = float(value)  # type: ignore[arg-type]
    if not minimum < watts <= maximum:
        err.add(path, f"must be above {minimum:g} W and at most {maximum:g} W, but is {watts:g} W")
        return None
    return watts


def _entity(err: _Collector, path: str, value: object, domain: str, example: str) -> str | None:
    if not isinstance(value, str) or not _ENTITY_ID.fullmatch(value):
        err.add(path, f"must be an entity ID such as {example}, but is {_describe(value)}")
        return None
    if value.split(".", 1)[0] != domain:
        err.add(path, f'must be an entity of the domain {domain}, but is "{value}"')
        return None
    if value.split(".", 1)[1].startswith("cave_"):
        err.add(path, f'"{value}" is an entity of the system itself, not of a plug')
        return None
    return value


def _unknown_keys(err: _Collector, prefix: str, data: Mapping[str, Any], known: set[str]) -> None:
    for key in data:
        if key not in known:
            hint = ", ".join(sorted(known))
            err.add(f"{prefix}{key}", f"is not a known field; the known fields are: {hint}")


_TOP_KEYS: Final = {"version", "refresh", "machines", "recipients", "price_entity"}
# The one entity of the system itself that may be named, and only as price_entity (17.4): the
# price the cost integration publishes for its measured devices.
OWN_PRICE_ENTITY: Final = "sensor.cave_costs_electricity_price"
_PRICE_DOMAINS: Final = ("sensor", "number", "input_number")
# The fields of an entry of `care`, the count's last (care.parse_care).
_CARE_KEYS: Final = ("id", "task", "every_runs")
_MACHINE_KEYS: Final = {
    "id",
    "name",
    "kind",
    "power",
    "energy",
    "switch",
    "max_power",
    "start_power",
    "start_after",
    "stop_power",
    "stop_after",
    "min_run",
    "ignore_short",
    "remind_after",
    "off_power",
    "care",
    "tell_short_run",
}


def _machine(err: _Collector, where: str, raw: object, refresh: timedelta) -> MachineConfig | None:
    """One entry of ``machines``, or ``None`` after adding its problems."""
    if not isinstance(raw, dict):
        err.add(where, f"must be a mapping of keys to values, but is {_describe(raw)}")
        return None
    before = len(err.errors)
    _unknown_keys(err, f"{where}.", raw, set(_MACHINE_KEYS))
    machine_id = raw.get("id")
    if not isinstance(machine_id, str) or not _ID.fullmatch(machine_id):
        err.add(
            f"{where}.id",
            "is required: lower-case letters, digits and underscores, starting with a letter, at "
            f"most 40 characters, such as washing_machine, but is {_describe(machine_id)}",
        )
        machine_id = None
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip() or not name.isprintable():
        err.add(f"{where}.name", f"is required: the machine's name, but is {_describe(name)}")
        name = None
    kind = raw.get("kind", machine_id if machine_id in KINDS else None)
    if kind not in KINDS:
        if "kind" in raw:
            err.add(
                f"{where}.kind",
                f"must be washing_machine or dryer, but is {_describe(raw['kind'])}",
            )
        else:
            err.add(
                f"{where}.kind",
                "is required for a machine whose id is neither washing_machine nor dryer: "
                "washing_machine or dryer, which sets the defaults of its thresholds",
            )
        kind = None
    power = energy = switch = None
    if "power" not in raw:
        err.add(f"{where}.power", "is required: the plug's power sensor, in W or kW")
    else:
        power = _entity(err, f"{where}.power", raw["power"], "sensor", "sensor.washer_power")
    if raw.get("energy") is not None:
        energy = _entity(err, f"{where}.energy", raw["energy"], "sensor", "sensor.washer_energy")
    if raw.get("switch") is not None:
        switch = _entity(err, f"{where}.switch", raw["switch"], "switch", "switch.washer")
    max_power = None
    if "max_power" not in raw:
        err.add(
            f"{where}.max_power",
            "is required: the most the plug carries in watts, from its rating (2300 for a "
            "plug of 10 A, 3680 for one of 16 A)",
        )
    else:
        max_power = _watts(err, f"{where}.max_power", raw["max_power"], MIN_PLUG_POWER, 3680.0)
    base = defaults(kind or "washing_machine", refresh)
    values: dict[str, Any] = {
        "start_power": base.start_power,
        "stop_power": base.stop_power,
        "start_after": base.start_after,
        "stop_after": base.stop_after,
        "min_run": base.min_run,
        "ignore_short": base.ignore_short,
        "remind_after": None,
        "off_power": None,
    }
    for key in ("start_power", "stop_power"):
        if key in raw:
            values[key] = _watts(err, f"{where}.{key}", raw[key], 0.0, MAX_PLUG_POWER)
    if raw.get("off_power") is not None:
        values["off_power"] = _watts(
            err, f"{where}.off_power", raw["off_power"], 0.0, MAX_PLUG_POWER
        )
    for key, (least, most) in _BOUNDS.items():
        if raw.get(key) is not None:
            values[key] = _duration(err, f"{where}.{key}", raw[key], least, most)
    start, stop = values["start_power"], values["stop_power"]
    if start is not None and stop is not None and start <= stop:
        err.add(
            f"{where}.start_power",
            f"must be above stop_power ({stop:g} W), but is {start:g} W",
        )
    off = values["off_power"]
    if off is not None and stop is not None and off >= stop:
        err.add(
            f"{where}.off_power",
            f"must be below stop_power ({stop:g} W), but is {off:g} W",
        )
    if start is not None and max_power is not None and start >= max_power:
        err.add(
            f"{where}.start_power",
            f"must be below max_power ({max_power:g} W), but is {start:g} W",
        )
    ignore, wait = values["ignore_short"], values["stop_after"]
    if ignore is not None and wait is not None and ignore >= wait:
        given = "" if "ignore_short" in raw else " (its default for this refresh)"
        err.add(
            f"{where}.ignore_short",
            f"must be shorter than stop_after ({wait.total_seconds():g} seconds), but is "
            f"{ignore.total_seconds():g} seconds{given}",
        )
    tell_short_run = raw.get("tell_short_run", False)
    if "tell_short_run" in raw:
        if kind == "washing_machine":
            err.add(
                f"{where}.tell_short_run",
                "is for a dryer only: a washing machine has no crease protection, and its pauses "
                "can look like a stop; remove it",
            )
        elif not isinstance(tell_short_run, bool):
            err.add(
                f"{where}.tell_short_run",
                f"must be true or false, but is {_describe(tell_short_run)}",
            )
    after = values["start_after"]
    if tell_short_run is True and kind == "dryer" and after is not None and after <= refresh:
        default = "" if "start_after" in raw else " (its default)"
        err.add(
            f"{where}.tell_short_run",
            f"needs start_after longer than refresh ({refresh.total_seconds():g} seconds), but it "
            f"is {after.total_seconds():g} seconds{default}: one turn of the drum, held that long "
            "by a slow plug, would count as a short run; write for example "
            f'start_after: "{refresh + timedelta(minutes=1)!s:0>8}"',
        )
    care: tuple[CareEntry, ...] = ()
    if "care" in raw:
        care = parse_care(raw["care"], f"{where}.care", _CARE_KEYS, 2, 1000, err.add)
    if (
        len(err.errors) > before
        or machine_id is None
        or name is None
        or kind is None
        or power is None
        or max_power is None
    ):
        return None
    return MachineConfig(
        id=machine_id,
        name=name.strip(),
        kind=kind,
        power=power,
        energy=energy,
        switch=switch,
        max_power=max_power,
        thresholds=Thresholds(**values),
        care=care,
        tell_short_run=tell_short_run is True,
    )


def _price_entity(err: _Collector, value: object) -> str | None:
    """The entity holding the electricity price, or ``None`` after adding its problem."""
    if value is None:
        return None
    if (
        not isinstance(value, str)
        or not _ENTITY_ID.fullmatch(value)
        or value.split(".", 1)[0] not in _PRICE_DOMAINS
    ):
        err.add(
            "price_entity",
            "must be a sensor, number or input_number entity holding the price in EUR/kWh, such "
            f"as sensor.electricity_price, but is {_describe(value)}",
        )
        return None
    if value.split(".", 1)[1].startswith("cave_") and value != OWN_PRICE_ENTITY:
        err.add(
            "price_entity",
            f'"{value}" is an entity of the system itself; of those only {OWN_PRICE_ENTITY} can '
            "be the price",
        )
        return None
    return value


def _recipients(err: _Collector, raw: object) -> tuple[str, ...]:
    """A list of Home Assistant notify actions such as ``notify.mobile_app_<phone>``; absent or
    empty, the message goes where every other one goes."""
    if raw is None:
        return ()
    if not isinstance(raw, list):
        err.add(
            "recipients",
            "must be a list of notify actions such as notify.mobile_app_pixel_8, but is "
            f"{_describe(raw)}",
        )
        return ()
    result: list[str] = []
    for index, item in enumerate(raw):
        path = f"recipients[{index}]"
        if (
            not isinstance(item, str)
            or not _ENTITY_ID.fullmatch(item)
            or item.split(".", 1)[0] != "notify"
        ):
            err.add(
                path,
                "must be a notify action such as notify.mobile_app_pixel_8, but is "
                f"{_describe(item)}",
            )
        elif item in result:
            err.add(path, f'"{item}" is listed twice')
        else:
            result.append(item)
    return tuple(result)


def parse(data: object) -> LaundryConfig:
    """Validate parsed YAML and build the configuration. Raises ConfigError on any problem."""
    if data is None:
        raise ConfigError(['the file is empty; it needs at least "version: 1" and "machines"'])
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
    refresh: timedelta | None = DEFAULT_REFRESH
    if data.get("refresh") is not None:
        refresh = _duration(err, "refresh", data["refresh"], MIN_REFRESH, MAX_REFRESH)
    recipients = _recipients(err, data.get("recipients"))
    price_entity = _price_entity(err, data.get("price_entity"))
    raw = data.get("machines")
    machines: list[MachineConfig] = []
    if not isinstance(raw, list) or not raw:
        err.add(
            "machines",
            "is required: a list of at least one machine, each with id, name, power and "
            f"max_power, but is {_describe(raw)}",
        )
    else:
        seen_ids: dict[str, int] = {}
        seen_entities: dict[str, str] = {}
        for index, item in enumerate(raw):
            where = f"machines[{index}]"
            machine = _machine(err, where, item, refresh or DEFAULT_REFRESH)
            if machine is None:
                continue
            if machine.id in seen_ids:
                err.add(
                    f"{where}.id",
                    f'"{machine.id}" is the id of machines[{seen_ids[machine.id]}] too',
                )
                continue
            seen_ids[machine.id] = index
            for entity, key in machine.entities():
                if entity in seen_entities:
                    err.add(f"{where}.{key}", f'"{entity}" is named by {seen_entities[entity]} too')
                else:
                    seen_entities[entity] = f"{where}.{key}"
            machines.append(machine)
    if err.errors or refresh is None:
        raise ConfigError(err.errors or ["refresh cannot be used"])
    return LaundryConfig(
        machines=tuple(machines),
        version=version,
        refresh=refresh,
        recipients=recipients,
        price_entity=price_entity,
    )
