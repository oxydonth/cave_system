"""The format of garage.yaml: loading and validation (concept section 13.5).

This module imports nothing from Home Assistant, so the validator (``validate.py``) can use it in
a container where Home Assistant is not running, and the integration uses exactly the same
rules. Every message names the field it is about.

What a file cannot say, and is therefore checked by the running system instead: whether a
device tracker's source is the router, and whether a binary sensor is the helper for the phone
app's Wi-Fi connection (rule G9; ``kinds.py``). Here only the domain is checked: without a
light barrier the phones and the arrival entity must be device trackers or binary sensors.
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

CURRENT_VERSION: Final = 1

# Home Assistant's own rule for entity IDs (homeassistant.core.valid_entity_id).
_ENTITY_ID: Final = re.compile(r"^(?!.+__)(?!_)[\da-z_]+(?<!_)\.(?!_)[\da-z_]+(?<!_)$")
_DURATION: Final = re.compile(r"^(\d+):([0-5]?\d)(?::([0-5]?\d))?$")

# Rule G9: without a light barrier, only entities that cannot be the phone's location. A device
# tracker (whose source the running system checks to be the router) and a binary sensor (which
# the running system checks to be the helper for the phone app's Wi-Fi connection).
NO_BARRIER_PRESENCE_DOMAINS: Final = ("device_tracker", "binary_sensor")
# With a light barrier the phone's location may be the arrival entity (G9), and a plain switch
# may stand in for it, as in the demo.
BARRIER_PRESENCE_DOMAINS: Final = (
    "device_tracker",
    "person",
    "binary_sensor",
    "input_boolean",
    "switch",
)
CONDITION_DOMAINS: Final = ("binary_sensor", "input_boolean", "switch")

# The opener stops every travel after about 60 s by itself (Hörmann TR10A039-F, section 13.1),
# so no door travels longer. The default travel time is that limit: a longer value only makes
# the system wait longer (G1, G6), a shorter one than the door's real travel is unsafe.
DEFAULT_TRAVEL_TIME: Final = timedelta(seconds=60)
MAX_TRAVEL_TIME: Final = timedelta(seconds=120)
# No garage door travels in less; a smaller value would only shorten G1's and G6's waits.
MIN_TRAVEL_TIME: Final = timedelta(seconds=5)
# The relay closes the opener's input for one second (concept section 13.1): the Shelly's own
# auto-off. This system sends its own off a little later, so that it can see whether the
# Shelly's came (rule G7).
PULSE: Final = timedelta(seconds=1)
OFF_AFTER: Final = timedelta(seconds=2.5)
# The opening check's default, held to the travel time (13.5: at most ``travel_time``).
DEFAULT_OPEN_CHECK: Final = timedelta(seconds=10)
# Bounds of the arrival rule (13.4): an away time shorter than a minute would let a short drop
# count, a repeat lock shorter than two minutes would empty "not twice", and a settle time longer
# than two minutes would open the door long after the arrival.
MIN_AWAY_FOR: Final = timedelta(minutes=1)
MIN_REPEAT_LOCK: Final = timedelta(minutes=2)
MAX_SETTLE_TIME: Final = timedelta(minutes=2)


@dataclass(frozen=True, slots=True)
class ArrivalConfig:
    """The arrival rule of concept section 13.4."""

    entity: str
    conditions: tuple[str, ...]
    settle_time: timedelta = timedelta(seconds=30)
    away_for: timedelta = timedelta(minutes=10)
    repeat_lock: timedelta = timedelta(minutes=30)
    # Only with a light barrier, for an arrival entity from the phone's location (metres).
    max_accuracy: float = 50.0


@dataclass(frozen=True, slots=True)
class GarageConfig:
    """The whole garage door configuration, with the defaults applied."""

    relay: str
    contact: str
    version: int = CURRENT_VERSION
    travel_time: timedelta = DEFAULT_TRAVEL_TIME
    light_barrier: bool = False
    phones: tuple[str, ...] = ()
    arrival: ArrivalConfig | None = None
    open_alert_after: timedelta = timedelta(minutes=10)
    unreachable_alert_after: timedelta = timedelta(minutes=10)
    # Rule G2: after an opening impulse the contact has to leave closed within this time; at most
    # the travel time (the default is held to it).
    open_check: timedelta = DEFAULT_OPEN_CHECK
    # Rule G7: a relay on for longer than this raises the problem.
    relay_on_max: timedelta = timedelta(seconds=5)

    def entities(self) -> Iterator[tuple[str, str]]:
        """Yield every entity the file names, with the field that names it."""
        yield self.relay, "relay"
        yield self.contact, "contact"
        for index, phone in enumerate(self.phones):
            yield phone, f"phones[{index}]"
        if self.arrival is not None:
            yield self.arrival.entity, "arrival.entity"
            for index, condition in enumerate(self.arrival.conditions):
                yield condition, f"arrival.conditions[{index}]"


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


def load_file(path: Path) -> GarageConfig:
    """Read and validate a garage.yaml. Raises ConfigError listing every problem."""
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
    err: _Collector,
    path: str,
    value: object,
    *,
    minimum: timedelta = timedelta(0),
    maximum: timedelta | None = None,
) -> timedelta | None:
    """A duration: "HH:MM:SS" or "HH:MM" as a string, or a number of seconds, longer than zero."""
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
    if result <= timedelta(0) or result < minimum:
        least = f"at least {minimum.total_seconds():g} seconds" if minimum else "longer than zero"
        err.add(path, f"must be {least}, but is {result.total_seconds():g} seconds")
        return None
    if maximum is not None and result > maximum:
        err.add(
            path,
            f"must be at most {maximum.total_seconds():g} seconds, but is "
            f"{result.total_seconds():g} seconds",
        )
        return None
    return result


def _entity(err: _Collector, path: str, value: object, domains: tuple[str, ...]) -> str | None:
    if not isinstance(value, str) or not _ENTITY_ID.fullmatch(value):
        err.add(
            path, f"must be an entity ID such as {domains[0]}.garage, but is {_describe(value)}"
        )
        return None
    domain = value.split(".", 1)[0]
    if domain not in domains:
        allowed = " or ".join(domains)
        err.add(path, f'must be an entity of the domain {allowed}, but is "{value}"')
        return None
    if value.split(".", 1)[1].startswith("cave_garage"):
        err.add(path, f'"{value}" is an entity of cave_garage itself, not of the door')
        return None
    return value


def _presence(err: _Collector, path: str, value: object, light_barrier: bool) -> str | None:
    """A phone at home or the arrival entity: of the kinds rule G9 allows."""
    if light_barrier:
        return _entity(err, path, value, BARRIER_PRESENCE_DOMAINS)
    if isinstance(value, str) and _ENTITY_ID.fullmatch(value):
        domain = value.split(".", 1)[0]
        if domain not in NO_BARRIER_PRESENCE_DOMAINS:
            why = (
                "a person entity falls back to the phone's location when the router does not "
                "see the phone"
                if domain == "person"
                else "it can be the phone's location"
            )
            err.add(
                path,
                f'"{value}" is not allowed without a light barrier (rule G9): {why}. Name a '
                "device tracker whose source is the router (the FRITZ!Box's tracker of the "
                "phone) or the helper for the phone app's Wi-Fi connection (a binary sensor)",
            )
            return None
    return _entity(err, path, value, NO_BARRIER_PRESENCE_DOMAINS)


def _entity_list(err: _Collector, path: str, value: object, check: Any) -> tuple[str, ...]:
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
        entity = check(f"{path}[{index}]", item)
        if entity is not None:
            if entity in result:
                err.add(f"{path}[{index}]", f'"{entity}" is listed twice')
            else:
                result.append(entity)
    return tuple(result)


def _unknown_keys(err: _Collector, prefix: str, data: Mapping[str, Any], known: set[str]) -> None:
    for key in data:
        if key not in known:
            hint = ", ".join(sorted(known))
            err.add(f"{prefix}{key}", f"is not a known field; the known fields are: {hint}")


def _bool(err: _Collector, path: str, value: object) -> bool | None:
    if not isinstance(value, bool):
        err.add(path, f"must be true or false, but is {_describe(value)}")
        return None
    return value


_TOP_KEYS: Final = {
    "version",
    "relay",
    "contact",
    "travel_time",
    "light_barrier",
    "phones",
    "arrival",
    "open_alert_after",
    "unreachable_alert_after",
    "open_check",
    "relay_on_max",
}
_ARRIVAL_KEYS: Final = {
    "entity",
    "conditions",
    "accept_without_light_barrier",
    "settle_time",
    "away_for",
    "repeat_lock",
    "max_accuracy",
}


def _arrival(err: _Collector, value: object, light_barrier: bool) -> ArrivalConfig | None:
    if not isinstance(value, dict):
        err.add("arrival", f"must be a mapping of keys to values, but is {_describe(value)}")
        return None
    _unknown_keys(err, "arrival.", value, set(_ARRIVAL_KEYS))
    ok = True
    entity: str | None = None
    if "entity" not in value:
        err.add("arrival.entity", "is required: the entity whose change to home is the arrival")
        ok = False
    else:
        entity = _presence(err, "arrival.entity", value["entity"], light_barrier)
    conditions: tuple[str, ...] = ()
    raw = value.get("conditions")
    if raw is None or raw == []:
        err.add(
            "arrival.conditions",
            "names no condition entity; the arrival rule needs at least one, for example the "
            "phone app's sensor that says the phone is connected to the car (concept section 13.4)",
        )
        ok = False
    else:
        conditions = _entity_list(
            err,
            "arrival.conditions",
            raw,
            lambda path, item: _entity(err, path, item, CONDITION_DOMAINS),
        )
        if entity is not None and entity in conditions:
            err.add(
                "arrival.conditions",
                f'"{entity}" is the arrival entity itself; a condition must be something else',
            )
            ok = False
    if not light_barrier:
        accepted = value.get("accept_without_light_barrier")
        if accepted is not True:
            err.add(
                "arrival.accept_without_light_barrier",
                "must be true for arrival opening without a light barrier: the door then opens "
                "without anyone seeing it, which the owner has to accept by this key (rule G9 "
                "and concept section 13.3)",
            )
            ok = False
        if "max_accuracy" in value:
            err.add(
                "arrival.max_accuracy",
                "is only for an arrival from the phone's location, which needs a light barrier",
            )
            ok = False
    elif "accept_without_light_barrier" in value:
        _bool(err, "arrival.accept_without_light_barrier", value["accept_without_light_barrier"])
    values: dict[str, Any] = {}
    for key, bounds in (
        ("settle_time", (timedelta(0), MAX_SETTLE_TIME)),
        ("away_for", (MIN_AWAY_FOR, None)),
        ("repeat_lock", (MIN_REPEAT_LOCK, None)),
    ):
        if key in value:
            duration = _duration(
                err, f"arrival.{key}", value[key], minimum=bounds[0], maximum=bounds[1]
            )
            if duration is None:
                ok = False
            else:
                values[key] = duration
    if light_barrier and "max_accuracy" in value:
        raw_accuracy = value["max_accuracy"]
        if not _finite(raw_accuracy) or raw_accuracy <= 0:
            err.add(
                "arrival.max_accuracy",
                f"must be a distance in metres above zero, but is {_describe(raw_accuracy)}",
            )
            ok = False
        else:
            values["max_accuracy"] = float(raw_accuracy)
    if not ok or entity is None or not conditions:
        return None
    return ArrivalConfig(entity=entity, conditions=conditions, **values)


def parse(data: object) -> GarageConfig:
    """Validate parsed YAML and build the configuration. Raises ConfigError on any problem."""
    if data is None:
        raise ConfigError(
            ['the file is empty; it needs at least "version: 1", "relay" and "contact"']
        )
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

    light_barrier = False
    if "light_barrier" in data:
        light_barrier = bool(_bool(err, "light_barrier", data["light_barrier"]))

    relay = contact = None
    if "relay" not in data:
        err.add("relay", "is required: the Shelly's relay, for example switch.garage")
    else:
        relay = _entity(err, "relay", data["relay"], ("switch",))
    if "contact" not in data:
        err.add(
            "contact",
            "is required: the Shelly's input with the door's contact, for example "
            "binary_sensor.garage_input_0",
        )
    else:
        contact = _entity(err, "contact", data["contact"], ("binary_sensor",))

    values: dict[str, Any] = {}
    if "travel_time" in data:
        values["travel_time"] = _duration(
            err,
            "travel_time",
            data["travel_time"],
            minimum=MIN_TRAVEL_TIME,
            maximum=MAX_TRAVEL_TIME,
        )
    for key, minimum, maximum in (
        ("open_alert_after", timedelta(0), None),
        ("unreachable_alert_after", timedelta(0), None),
        ("open_check", timedelta(0), None),
        ("relay_on_max", timedelta(seconds=3), timedelta(minutes=1)),
    ):
        if key in data:
            values[key] = _duration(err, key, data[key], minimum=minimum, maximum=maximum)
    travel = values.get("travel_time") or DEFAULT_TRAVEL_TIME
    open_check = values.get("open_check")
    if open_check is not None and open_check > travel:
        err.add("open_check", "must not be longer than travel_time")
    elif "open_check" not in data:
        # The default, held to a shorter travel time: the check is then due no later than the
        # block of G1 ends, so that no second command comes before it (G2).
        values["open_check"] = min(DEFAULT_OPEN_CHECK, travel)

    phones: tuple[str, ...] = ()
    if data.get("phones") is not None:
        phones = _entity_list(
            err,
            "phones",
            data["phones"],
            lambda path, item: _presence(err, path, item, light_barrier),
        )
    elif not light_barrier:
        err.add(
            "phones",
            "is required without a light barrier: opening by command is carried out only while "
            "one of these phones is at home (rule G9). Name the FRITZ!Box's tracker of each "
            "phone of the household, or the helper for the phone app's Wi-Fi connection",
        )

    arrival = None
    if data.get("arrival") is not None:
        arrival = _arrival(err, data["arrival"], light_barrier)

    if err.errors:
        raise ConfigError(err.errors)
    if relay is None or contact is None:  # an error was added for each
        raise ConfigError(["relay and contact are required"])
    return GarageConfig(
        version=version,
        relay=relay,
        contact=contact,
        light_barrier=light_barrier,
        phones=phones,
        arrival=arrival,
        **{key: value for key, value in values.items() if value is not None},
    )
