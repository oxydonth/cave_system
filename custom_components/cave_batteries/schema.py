"""The format of batteries.yaml: loading and validation (concept section 6).

This module imports nothing from Home Assistant, so the validator (``validate.py``) can use it in
a container where Home Assistant is not running. Every message names the field it is about and
never quotes a value.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import time
from pathlib import Path
from typing import Any, Final

import yaml

CURRENT_VERSION: Final = 1
DEFAULT_TIME: Final = time(10, 0)
EARLIEST_TIME: Final = time(8, 0)
LATEST_TIME: Final = time(20, 0)
DEFAULT_AHEAD_WEEKS: Final = 3
MAX_AHEAD_WEEKS: Final = 8
MAX_TYPES: Final = 100
MAX_TYPE: Final = 20
MAX_COUNT: Final = 20

_KEYS: Final = ("ahead_weeks", "time", "types", "version")
_TYPE_KEYS: Final = ("count", "sensor", "type")
_SENSOR: Final = re.compile(r"(sensor|binary_sensor)\.[a-z0-9_]+")
_TIME: Final = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
# A field's name is quoted in a message only when it looks like one.
_PLAIN_KEY: Final = re.compile(r"[a-z_]{1,30}")


class ConfigError(Exception):
    """The file is not valid; ``errors`` holds every problem, one sentence each."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("\n".join(errors))
        self.errors = errors


@dataclass(frozen=True, slots=True)
class BatteryType:
    """What one battery sensor's device takes: ``count`` cells of ``type``."""

    type: str
    count: int = 1


@dataclass(frozen=True, slots=True)
class BatteriesConfig:
    """The whole configuration: when the message goes out, how far ahead, and the types by the
    battery sensor's entity ID."""

    time: time = DEFAULT_TIME
    ahead_weeks: int = DEFAULT_AHEAD_WEEKS
    types: tuple[tuple[str, BatteryType], ...] = ()
    version: int = CURRENT_VERSION


class _StrictLoader(yaml.SafeLoader):
    """Refuses a key written twice instead of keeping the last one."""


def _mapping(loader: _StrictLoader, node: yaml.MappingNode) -> dict[Any, Any]:
    seen: set[object] = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=True)
        if isinstance(key, str) and key in seen:
            raise yaml.MarkedYAMLError(
                problem="a field is written twice", problem_mark=key_node.start_mark
            )
        seen.add(key if isinstance(key, str) else id(key_node))
    loader.flatten_mapping(node)
    return loader.construct_mapping(node)


_StrictLoader.add_constructor("tag:yaml.org,2002:map", _mapping)


def load_text(text: str) -> BatteriesConfig:
    """Validate the text of a batteries.yaml. Raises ConfigError listing every problem.

    A YAML error names its line and column only: its words may quote the file.
    """
    try:
        data = yaml.load(text, Loader=_StrictLoader)  # noqa: S506  (a SafeLoader subclass)
    except yaml.MarkedYAMLError as err:
        mark = err.problem_mark
        where = "" if mark is None else f" (line {mark.line + 1}, column {mark.column + 1})"
        raise ConfigError([f"the file is not valid YAML{where}"]) from err
    except (yaml.YAMLError, RecursionError, ValueError) as err:
        raise ConfigError(["the file is not valid YAML"]) from err
    return parse(data)


def load_file(path: Path) -> BatteriesConfig:
    """Read and validate a batteries.yaml."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as err:
        raise ConfigError([f"the file {path} does not exist"]) from err
    except (OSError, UnicodeDecodeError) as err:
        raise ConfigError([f"the file {path} cannot be read ({type(err).__name__})"]) from err
    return load_text(text)


def _unknown(where: str, key: object, known: tuple[str, ...]) -> str:
    said = (
        f'field "{where}{key}": is not a known field'
        if isinstance(key, str) and _PLAIN_KEY.fullmatch(key)
        else f"{where or 'the file: '}a field with an unusual name is not known"
    )
    return f"{said}; the known fields are: {', '.join(known)}"


def _whole(value: object, low: int, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def _types(data: object, errors: list[str]) -> list[tuple[str, BatteryType]]:
    if not isinstance(data, list) or len(data) > MAX_TYPES:
        errors.append(f'field "types": must be a list of at most {MAX_TYPES} entries')
        return []
    found: list[tuple[str, BatteryType]] = []
    seen: set[str] = set()
    for index, item in enumerate(data):
        where = f"types[{index}]"
        if not isinstance(item, dict):
            errors.append(f'field "{where}": must have the fields sensor and type')
            continue
        before = len(errors)
        errors.extend(_unknown(f"{where}.", k, _TYPE_KEYS) for k in item if k not in _TYPE_KEYS)
        sensor = item.get("sensor")
        if not isinstance(sensor, str) or not _SENSOR.fullmatch(sensor):
            errors.append(
                f'field "{where}.sensor": is required: the entity ID of a battery sensor, '
                "sensor.* or binary_sensor.*"
            )
        elif sensor in seen:
            errors.append(f'field "{where}.sensor": another entry has this sensor')
        else:
            seen.add(sensor)
        kind = item.get("type")
        if isinstance(kind, int | float):
            errors.append(
                f'field "{where}.type": must be a text: put a number in quotes, such as "18650"'
            )
        elif (
            not isinstance(kind, str)
            or not kind.strip()
            or len(kind.strip()) > MAX_TYPE
            or not kind.isprintable()
        ):
            errors.append(
                f'field "{where}.type": is required: 1 to {MAX_TYPE} characters, such as CR2032'
            )
        count = item.get("count", 1)
        if not _whole(count, 1, MAX_COUNT):
            errors.append(f'field "{where}.count": must be a whole number from 1 to {MAX_COUNT}')
        if len(errors) == before:
            assert isinstance(sensor, str)  # noqa: S101  (narrowing only)
            assert isinstance(kind, str)  # noqa: S101
            assert isinstance(count, int)  # noqa: S101
            found.append((sensor, BatteryType(kind.strip(), count)))
    return found


def parse(data: object) -> BatteriesConfig:
    """Validate parsed YAML and build the configuration. Raises ConfigError on any problem."""
    if not isinstance(data, dict):
        raise ConfigError(['the file must be a mapping with at least "version: 1", but is not'])
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise ConfigError(['field "version": is required: the whole number 1'])
    if version != CURRENT_VERSION:
        raise ConfigError(['field "version": this release reads version 1 only'])
    errors = [_unknown("", key, _KEYS) for key in data if key not in _KEYS]
    at = DEFAULT_TIME
    if "time" in data:
        found = _TIME.fullmatch(data["time"]) if isinstance(data["time"], str) else None
        if found is not None:
            at = time(int(found[1]), int(found[2]))
        if found is None or not EARLIEST_TIME <= at <= LATEST_TIME:
            errors.append(
                'field "time": must be a time in quotes from "08:00" to "20:00", such as "10:00"'
            )
    ahead = data.get("ahead_weeks", DEFAULT_AHEAD_WEEKS)
    if not _whole(ahead, 1, MAX_AHEAD_WEEKS):
        errors.append(f'field "ahead_weeks": must be a whole number from 1 to {MAX_AHEAD_WEEKS}')
    types = _types(data["types"], errors) if "types" in data else []
    if errors:
        raise ConfigError(errors)
    assert isinstance(ahead, int)  # noqa: S101  (narrowing only)
    return BatteriesConfig(time=at, ahead_weeks=ahead, types=tuple(types))
