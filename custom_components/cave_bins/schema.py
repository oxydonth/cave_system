"""The format of bins.yaml: loading and validation (concept section 21.3).

This module imports nothing from Home Assistant, so the validator (``validate.py``) can use it in
a container where Home Assistant is not running. Every message names the field it is about and
never quotes a value (rule T7).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import time
from pathlib import Path
from typing import Any, Final

import yaml

CURRENT_VERSION: Final = 1
DEFAULT_TIME: Final = time(17, 0)
EARLIEST_TIME: Final = time(12, 0)
LATEST_TIME: Final = time(21, 0)
MAX_BINS: Final = 10
MAX_NAME: Final = 40
MAX_MATCH: Final = 100

_KEYS: Final = ("bins", "ignore", "time", "version")
_BIN_KEYS: Final = ("id", "match", "name", "seasonal")
_ID: Final = re.compile(r"[a-z0-9][a-z0-9_]{0,31}")
_TIME: Final = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
# A field's name is quoted in a message only when it looks like one.
_PLAIN_KEY: Final = re.compile(r"[a-z_]{1,30}")


class ConfigError(Exception):
    """The file is not valid; ``errors`` holds every problem, one sentence each."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("\n".join(errors))
        self.errors = errors


@dataclass(frozen=True, slots=True)
class Bin:
    """One bin: the beginnings of its entries in the calendar (``match``, case folded)."""

    id: str
    name: str
    match: tuple[str, ...]
    seasonal: bool = False


@dataclass(frozen=True, slots=True)
class BinsConfig:
    """The whole configuration of the bins."""

    bins: tuple[Bin, ...]
    ignore: tuple[str, ...] = ()
    time: time = DEFAULT_TIME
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


def load_text(text: str) -> BinsConfig:
    """Validate the text of a bins.yaml. Raises ConfigError listing every problem.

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


def load_file(path: Path) -> BinsConfig:
    """Read and validate a bins.yaml."""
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


def _words(value: object, field: str, errors: list[str]) -> list[str]:
    """A beginning of entries, or a list of them: trimmed and case folded."""
    items = [value] if isinstance(value, str) else value
    if not isinstance(items, list) or not items:
        errors.append(f'field "{field}": must be a text, or a list of texts, and not empty')
        return []
    words: list[str] = []
    for item in items:
        if not isinstance(item, str) or not item.strip() or len(item) > MAX_MATCH:
            errors.append(f'field "{field}": each text must have 1 to {MAX_MATCH} characters')
            return []
        words.append(item.strip().casefold())
    return words


def _bin(
    data: object, where: str, ids: set[str], matches: set[str], errors: list[str]
) -> Bin | None:
    if not isinstance(data, dict):
        errors.append(f'field "{where}": must have the fields id, name and match')
        return None
    before = len(errors)
    errors.extend(_unknown(f"{where}.", key, _BIN_KEYS) for key in data if key not in _BIN_KEYS)
    bin_id = data.get("id")
    if not isinstance(bin_id, str) or not _ID.fullmatch(bin_id):
        errors.append(
            f'field "{where}.id": is required: up to 32 lower-case letters, digits and "_"'
        )
    elif bin_id in ids:
        errors.append(f'field "{where}.id": another bin has this id')
    else:
        ids.add(bin_id)
    name = data.get("name")
    if (
        not isinstance(name, str)
        or not name.strip()
        or len(name) > MAX_NAME
        or not name.isprintable()
    ):
        errors.append(f'field "{where}.name": is required: 1 to {MAX_NAME} characters on one line')
    words = _words(data.get("match"), f"{where}.match", errors)
    for word in words:
        if word in matches:
            errors.append(f'field "{where}.match": the same text is written twice')
        matches.add(word)
    seasonal = data.get("seasonal", False)
    if not isinstance(seasonal, bool):
        errors.append(f'field "{where}.seasonal": must be true or false')
    if len(errors) != before:
        return None
    assert isinstance(bin_id, str)  # noqa: S101  (narrowing only: an error was added otherwise)
    assert isinstance(name, str)  # noqa: S101
    assert isinstance(seasonal, bool)  # noqa: S101
    return Bin(bin_id, name.strip(), tuple(words), seasonal)


def parse(data: object) -> BinsConfig:
    """Validate parsed YAML and build the configuration. Raises ConfigError on any problem."""
    if not isinstance(data, dict):
        raise ConfigError(
            ['the file must be a mapping with at least "version: 1" and "bins", but is not']
        )
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise ConfigError(['field "version": is required: the whole number 1'])
    if version != CURRENT_VERSION:
        raise ConfigError(['field "version": this release reads version 1 only'])
    errors = [_unknown("", key, _KEYS) for key in data if key not in _KEYS]
    listed = data.get("bins")
    bins: list[Bin] = []
    if not isinstance(listed, list) or not 1 <= len(listed) <= MAX_BINS:
        errors.append(f'field "bins": is required: a list of 1 to {MAX_BINS} bins')
    else:
        ids: set[str] = set()
        matches: set[str] = set()
        for index, item in enumerate(listed):
            if (found := _bin(item, f"bins[{index}]", ids, matches, errors)) is not None:
                bins.append(found)
    ignore: list[str] = []
    if "ignore" in data and data["ignore"] != []:
        if not isinstance(data["ignore"], list):
            errors.append('field "ignore": must be a list of texts')
        else:
            ignore = _words(data["ignore"], "ignore", errors)
            if len(set(ignore)) != len(ignore):
                errors.append('field "ignore": the same text is written twice')
    at = DEFAULT_TIME
    if "time" in data:
        found_time = _TIME.fullmatch(data["time"]) if isinstance(data["time"], str) else None
        if found_time is not None:
            at = time(int(found_time[1]), int(found_time[2]))
        if found_time is None or not EARLIEST_TIME <= at <= LATEST_TIME:
            errors.append(
                'field "time": must be a time in quotes from "12:00" to "21:00", such as "17:00"'
            )
    if errors:
        raise ConfigError(errors)
    return BinsConfig(bins=tuple(bins), ignore=tuple(ignore), time=at)
