"""The format of dwd.yaml: loading and validation (concept section 22.5).

This module imports nothing from Home Assistant, so the validator (``validate.py``) can use it in
a container where Home Assistant is not running. Every message names the field it is about and
never quotes a value.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import yaml

CURRENT_VERSION: Final = 1
MAX_RECIPIENTS: Final = 10

_KEYS: Final = ("recipients", "version")
_NOTIFY: Final = re.compile(r"notify\.(?!_)[\da-z_]+(?<!_)")
# A field's name is quoted in a message only when it looks like one.
_PLAIN_KEY: Final = re.compile(r"[a-z_]{1,30}")


class ConfigError(Exception):
    """The file is not valid; ``errors`` holds every problem, one sentence each."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("\n".join(errors))
        self.errors = errors


@dataclass(frozen=True, slots=True)
class DwdConfig:
    """The whole configuration of the weather warnings."""

    recipients: tuple[str, ...] = ()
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


def load_text(text: str) -> DwdConfig:
    """Read and validate the text of a dwd.yaml. Raises ConfigError listing every problem.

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


def load_file(path: Path) -> DwdConfig:
    """Read and validate a dwd.yaml. Raises ConfigError listing every problem."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as err:
        raise ConfigError([f"the file {path} does not exist"]) from err
    except (OSError, UnicodeDecodeError) as err:
        raise ConfigError([f"the file {path} cannot be read ({type(err).__name__})"]) from err
    return load_text(text)


def parse(data: object) -> DwdConfig:
    """Validate parsed YAML and build the configuration. Raises ConfigError on any problem."""
    if not isinstance(data, dict):
        raise ConfigError(['the file must be a mapping with at least "version: 1", but is not'])
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise ConfigError(['field "version": is required: the whole number 1'])
    if version != CURRENT_VERSION:
        raise ConfigError(['field "version": this release reads version 1 only'])
    errors = []
    for key in data:
        if key not in _KEYS:
            name = (
                f'field "{key}"'
                if isinstance(key, str) and _PLAIN_KEY.fullmatch(key)
                else ("a field with an unusual name")
            )
            errors.append(
                f"{name}: is not a known field; the known fields are: recipients, version"
            )
    listed = data.get("recipients")
    recipients: list[str] = []
    if listed is not None:
        if not isinstance(listed, list) or len(listed) > MAX_RECIPIENTS:
            errors.append(
                f'field "recipients": must be a list of at most {MAX_RECIPIENTS} notify actions '
                "such as notify.mobile_app_pixel_8"
            )
        else:
            for index, item in enumerate(listed):
                if not isinstance(item, str) or not _NOTIFY.fullmatch(item):
                    errors.append(
                        f'field "recipients[{index}]": must be a notify action such as '
                        "notify.mobile_app_pixel_8"
                    )
                elif item in recipients:
                    errors.append(f'field "recipients[{index}]": is listed twice')
                else:
                    recipients.append(item)
    if errors:
        raise ConfigError(errors)
    return DwdConfig(recipients=tuple(recipients), version=version)
