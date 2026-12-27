"""The household's file ``cave/household.yaml`` (concept section 24): its validator.

Usage as the validator, inside the Home Assistant container (where PyYAML is installed), as
``./cave apply``, the update's check of a new release and ``cave restore`` run it::

    python /cave/tools/household.py /config/cave/household.yaml

The file, version 1::

    version: 1
    shopping: todo.shopping_list   # the list of the household, a to-do entity
    shopping_on_wall: true         # optional: its number on the wall dashboard

With it the dashboard generator puts the number of open entries on the start view, with a page of
its own, and on the wall (rules X1 to X8). The system stores no entry, copies none and sends none,
and this file names the list and nothing of it. Exit status 0 means the file is valid; one line
on standard output says so. Exit status 1 means it is not valid or cannot be read: standard error
gets one line saying so, followed by every problem found, one complete sentence per line, each
naming the field. Exit status 2 means the command was called wrongly.

Nothing here imports Home Assistant.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

# The lamps' validator reads YAML with the same strict loader. Imported from the repository's root
# it is tools.lamps; run as /cave/tools/household.py, also with `python -I`, it is the file beside
# this one.
if __package__:
    from tools import lamps as lamp_file
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import lamps as lamp_file  # type: ignore[import-not-found, no-redef]

CURRENT_VERSION: Final = 1
EXIT_VALID: Final = 0
EXIT_INVALID: Final = 1
EXIT_USAGE: Final = 2

KEYS: Final = frozenset({"version", "shopping", "shopping_on_wall"})
TODO_ENTITY: Final = re.compile(r"^todo\.[a-z0-9_]+$")


class HouseholdError(Exception):
    """The file cannot be used. ``errors`` lists every problem found, one sentence each."""

    def __init__(self, errors: Sequence[str]) -> None:
        self.errors = [_sentence(error) for error in errors]
        super().__init__(" ".join(self.errors))


def _sentence(text: str) -> str:
    """One complete sentence on one line: capitalised, ending with a full stop."""
    text = " ".join(line.strip() for line in text.splitlines() if line.strip())
    text = text[:1].upper() + text[1:]
    return text if text.endswith((".", "!", "?")) else f"{text}."


def _describe(value: object) -> str:
    return f'"{value}"' if isinstance(value, str) and value.isprintable() else repr(value)


@dataclass(frozen=True)
class Household:
    """The whole file."""

    shopping: str
    shopping_on_wall: bool = True
    version: int = CURRENT_VERSION


def parse(data: object) -> Household:
    """Validate a parsed ``household.yaml``. Raises ``HouseholdError`` with every problem."""
    if data is None:
        raise HouseholdError(['the file is empty; it needs "version: 1" and "shopping"'])
    if not isinstance(data, Mapping):
        raise HouseholdError(
            [f"the file must be a mapping of keys to values, but is {_describe(data)}"]
        )
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise HouseholdError([f'field "version": must be a whole number, but is {version!r}'])
    if version != CURRENT_VERSION:
        raise HouseholdError(
            [
                f'field "version": version {version} is not supported; this release reads '
                f"version {CURRENT_VERSION}"
            ]
        )
    errors = [
        f'field "{key}": is not a known field; the known fields are: {", ".join(sorted(KEYS))}'
        for key in data
        if key not in KEYS
    ]
    shopping = data.get("shopping")
    if not isinstance(shopping, str) or not TODO_ENTITY.fullmatch(shopping):
        errors.append(
            'field "shopping": must be the entity of a to-do list such as todo.shopping_list, '
            f"but is {_describe(shopping)}"
        )
    on_wall = data.get("shopping_on_wall", True)
    if not isinstance(on_wall, bool):
        errors.append(
            f'field "shopping_on_wall": must be true or false, but is {_describe(on_wall)}'
        )
    if errors:
        raise HouseholdError(errors)
    return Household(shopping=str(shopping), shopping_on_wall=bool(on_wall))


def load(path: Path) -> Household:
    """Read and validate the file."""
    try:
        data = lamp_file.read_file(path)
    except lamp_file.LampsError as err:
        raise HouseholdError(err.errors) from None
    return parse(data)


def main(argv: Sequence[str] | None = None) -> int:
    """Validate the file named in ``argv``; return the exit status."""
    parser = argparse.ArgumentParser(prog="household.py", description="Validate a household.yaml.")
    parser.add_argument("file", type=Path, help="the household.yaml to validate")
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return EXIT_USAGE if stop.code else EXIT_VALID
    path: Path = args.file
    try:
        household = load(path)
    except HouseholdError as err:
        count = len(err.errors)
        sys.stderr.write(f"{path} is not valid ({count} problem{'s' if count != 1 else ''}):\n")
        for error in err.errors:
            sys.stderr.write(f"{error.removeprefix(f'{path}: ')}\n")
        return EXIT_INVALID
    wall = "with" if household.shopping_on_wall else "without"
    sys.stdout.write(
        f"{path} is valid: version {household.version}, a shopping list, {wall} its number on "
        "the wall.\n"
    )
    return EXIT_VALID


if __name__ == "__main__":
    sys.exit(main())
