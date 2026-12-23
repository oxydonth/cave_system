"""The format of parcels.yaml: loading and validation (concept section 19.4).

This module imports nothing from Home Assistant, so the validator (``validate.py``) can use it in
a container where Home Assistant is not running. Every message names the field it is about and
never quotes the value of ``mailbox``: the entity's default ID holds the mailbox's address.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import yaml

CURRENT_VERSION: Final = 1
DEFAULT_FORGET_AFTER: Final = 3
MIN_FORGET_AFTER: Final = 1
MAX_FORGET_AFTER: Final = 14

_KEYS: Final = ("details_for", "forget_after", "mailbox", "version")
MAX_PEOPLE: Final = 10
# Home Assistant's rule for entity IDs, of the domain sensor.
_SENSOR: Final = re.compile(r"sensor\.(?!_)[\da-z_]+(?<!_)")
_PERSON: Final = re.compile(r"person\.(?!_)[\da-z_]+(?<!_)")


class ConfigError(Exception):
    """The file is not valid; ``errors`` holds every problem, one sentence each."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("\n".join(errors))
        self.errors = errors


@dataclass(frozen=True, slots=True)
class ParcelsConfig:
    """The whole configuration of the parcels."""

    mailbox: str
    forget_after: int = DEFAULT_FORGET_AFTER
    version: int = CURRENT_VERSION
    details_for: tuple[str, ...] = ()  # who is told what is in a parcel (P11)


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


def load_file(path: Path) -> ParcelsConfig:
    """Read and validate a parcels.yaml. Raises ConfigError listing every problem.

    A YAML error names its line and column only: its words may quote the file.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as err:
        raise ConfigError([f"the file {path} does not exist"]) from err
    except (OSError, UnicodeDecodeError) as err:
        raise ConfigError([f"the file {path} cannot be read ({type(err).__name__})"]) from err
    try:
        data = yaml.load(text, Loader=_StrictLoader)  # noqa: S506  (a SafeLoader subclass)
    except yaml.MarkedYAMLError as err:
        mark = err.problem_mark
        where = "" if mark is None else f" (line {mark.line + 1}, column {mark.column + 1})"
        raise ConfigError([f"the file is not valid YAML{where}"]) from err
    except (yaml.YAMLError, RecursionError, ValueError) as err:
        raise ConfigError(["the file is not valid YAML"]) from err
    return parse(data)


def parse(data: object) -> ParcelsConfig:
    """Validate parsed YAML and build the configuration. Raises ConfigError on any problem."""
    if not isinstance(data, dict):
        raise ConfigError(
            ['the file must be a mapping with at least "version: 1" and "mailbox", but is not']
        )
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise ConfigError(['field "version": is required: the whole number 1'])
    if version != CURRENT_VERSION:
        raise ConfigError(
            [f'field "version": version {version} is not supported; this release reads version 1']
        )
    errors = [
        f'field "{key}": is not a known field; the known fields are: {", ".join(_KEYS)}'
        for key in data
        if key not in _KEYS
    ]
    mailbox = data.get("mailbox")
    if not isinstance(mailbox, str) or not _SENSOR.fullmatch(mailbox):
        errors.append(
            'field "mailbox": is required: the entity ID of the message sensor of the IMAP '
            "entry, such as sensor.parcel_mailbox"
        )
    forget = data.get("forget_after", DEFAULT_FORGET_AFTER)
    if (
        isinstance(forget, bool)
        or not isinstance(forget, int)
        or not MIN_FORGET_AFTER <= forget <= MAX_FORGET_AFTER
    ):
        errors.append(
            f'field "forget_after": must be a whole number of days from {MIN_FORGET_AFTER} to '
            f"{MAX_FORGET_AFTER}"
        )
    people = data.get("details_for")
    if "details_for" in data and not (
        isinstance(people, list)
        and 1 <= len(people) <= MAX_PEOPLE
        and all(isinstance(person, str) and _PERSON.fullmatch(person) for person in people)
        and len(set(people)) == len(people)
    ):
        errors.append(
            f'field "details_for": must be a list of 1 to {MAX_PEOPLE} person entities, none '
            "twice, such as person.alex"
        )
    if errors:
        raise ConfigError(errors)
    assert isinstance(mailbox, str)  # noqa: S101  (narrowing only: an error was added otherwise)
    assert isinstance(forget, int)  # noqa: S101
    return ParcelsConfig(
        mailbox=mailbox,
        forget_after=forget,
        version=version,
        details_for=tuple(people) if isinstance(people, list) else (),
    )
