"""The floor plan's file ``cave/plan.yaml`` (concept sections 4.4, 4.5 and 6): its validator.

Usage as the validator, inside the Home Assistant container (where PyYAML is installed), as
``./cave apply``, the update's check of a new release and ``cave restore`` run it::

    python /cave/tools/plan.py /config/cave/plan.yaml --heating /config/cave/heating.yaml \
        [--lamps /config/cave/lamps.yaml]

The file is optional. With it, the dashboard generator writes one more view, "Plan": the owner's
picture with a label per room (its temperature and its target) and a toggle per lamp, each at the
position the file gives, with the names and tap actions of the start view. The rooms it may name
are those of ``rooms`` and ``watched_rooms`` of the ``heating.yaml`` given with ``--heating``, and
the lamps those of the ``lamps.yaml`` given with ``--lamps``, the ones it is applied with. Exit
status 0 means the file is valid; one line on standard output says so. Exit status 1 means it is
not valid or cannot be read: standard error gets one line saying so, followed by every problem
found, one complete sentence per line, each naming the room or lamp and the field. Exit status 2
means the command was called wrongly.

The file, version 1::

    version: 1
    picture: floor-plan.png        # a file in /config/www, shown at /local/floor-plan.png
    rooms:                         # optional: a label per room
      - id: living_room            # a room of rooms or watched_rooms in heating.yaml
        x: 30                      # from the left edge, in percent of the picture's width
        y: 40                      # from the top edge, in percent of the picture's height
    lamps:                         # optional: a toggle per lamp
      - id: reading_lamp           # a lamp of lamps.yaml
        x: 55
        y: 20

The picture is the owner's and never in the repository: how it reaches ``/config/www`` is
described in ``docs/dashboard-and-notifications.md``. Nothing here imports Home Assistant.
"""

import argparse
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

# The lamps' validator reads YAML with the same strict loader, and knows the heating's rooms.
# Imported from the repository's root it is tools.lamps; run as /cave/tools/plan.py, also with
# `python -I`, it is the file beside this one.
if __package__:
    from tools import lamps as lamp_file
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import lamps as lamp_file  # type: ignore[import-not-found, no-redef]

CURRENT_VERSION: Final = 1
EXIT_VALID: Final = 0
EXIT_INVALID: Final = 1
EXIT_USAGE: Final = 2

TOP_KEYS: Final = frozenset({"version", "picture", "rooms", "lamps"})
PLACE_KEYS: Final = frozenset({"id", "x", "y"})
PICTURE_EXTENSIONS: Final = (".png", ".jpg", ".jpeg", ".svg", ".webp")
PICTURE: Final = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9._-]*(/[A-Za-z0-9_-][A-Za-z0-9._-]*)*$")
"""A path under ``/config/www``: segments of letters, digits, ``.``, ``_`` and ``-``, none
beginning with a dot, so that it stays inside the directory and needs no escaping in a URL."""


class PlanError(Exception):
    """The file cannot be used. ``errors`` lists every problem found, one sentence each."""

    def __init__(self, errors: Sequence[str]) -> None:
        self.errors = [lamp_file._sentence(error) for error in errors]
        super().__init__(" ".join(self.errors))


@dataclass(frozen=True)
class Place:
    """Where a room's label or a lamp's toggle stands on the picture, in percent."""

    id: str
    x: float
    y: float


@dataclass(frozen=True)
class Plan:
    """The whole file, in the order of the file."""

    version: int
    picture: str
    rooms: tuple[Place, ...] = ()
    lamps: tuple[Place, ...] = ()

    @property
    def image(self) -> str:
        """The picture's address as the frontend loads it."""
        return f"/local/{self.picture}"


def lamp_ids(data: object) -> tuple[str, ...]:
    """The ids of the lamps of a parsed ``lamps.yaml``; the lamps' own validator judges the rest
    of that file, which ``cave apply`` runs on it before this one."""
    if not isinstance(data, Mapping) or not isinstance(data.get("lamps"), list):
        return ()
    return tuple(
        lamp["id"]
        for lamp in data["lamps"]
        if isinstance(lamp, Mapping) and isinstance(lamp.get("id"), str)
    )


def _read(path: Path) -> object:
    try:
        return lamp_file.read_file(path)
    except lamp_file.LampsError as err:
        raise PlanError(err.errors) from None


def _number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _places(
    errors: list[str], raw: object, kind: str, known: Sequence[str], missing: str
) -> tuple[Place, ...]:
    """The entries of ``rooms`` or ``lamps``: each an id of ``known``, once, with ``x`` and ``y``
    from 0 to 100."""
    if raw is None:
        return ()
    if not isinstance(raw, list):
        errors.append(
            f'field "{kind}s": must be a list of {kind}s, but is {lamp_file._describe(raw)}'
        )
        return ()
    places: list[Place] = []
    seen: dict[str, int] = {}
    for index, entry in enumerate(raw):
        if not isinstance(entry, Mapping):
            errors.append(
                f"{kind}s[{index}]: must be a mapping with id, x and y, but is "
                f"{lamp_file._describe(entry)}"
            )
            continue
        entry_id = entry.get("id")
        where = (
            f'{kind} "{entry_id}" ({kind}s[{index}])'
            if isinstance(entry_id, str)
            else (f"{kind}s[{index}]")
        )
        count = len(errors)
        errors.extend(
            f'{where}, field "{key}": is not a known field; the known fields are: id, x, y'
            for key in entry
            if key not in PLACE_KEYS
        )
        if not isinstance(entry_id, str):
            errors.append(
                f'{where}, field "id": must be the id of a {kind}, but is '
                f"{lamp_file._describe(entry_id)}"
            )
        elif entry_id not in known:
            names = ", ".join(f'"{item}"' for item in known) or "none"
            errors.append(f'{where}, field "id": "{entry_id}" is not {missing}: {names}')
        elif entry_id in seen:
            errors.append(f'{where}, field "id": is already placed by {kind}s[{seen[entry_id]}]')
        for axis in ("x", "y"):
            value = entry.get(axis)
            if not _number(value) or not 0 <= value <= 100:  # type: ignore[operator]
                errors.append(
                    f'{where}, field "{axis}": must be a number from 0 to 100 (percent of the '
                    f"picture's {'width' if axis == 'x' else 'height'}), but is "
                    f"{lamp_file._describe(value)}"
                )
        if len(errors) == count and isinstance(entry_id, str):
            seen[entry_id] = index
            places.append(Place(entry_id, float(entry["x"]), float(entry["y"])))
    return tuple(places)


def parse(data: object, heating: lamp_file.Heating, lamps: Sequence[str] | None) -> Plan:
    """Validate a parsed ``plan.yaml`` against the heating's rooms and the ids of the lamps it is
    applied with (``None``: there is no ``lamps.yaml``). Raises ``PlanError`` with every
    problem found."""
    if data is None:
        raise PlanError(['the file is empty; it needs at least "version: 1" and "picture"'])
    if not isinstance(data, Mapping):
        raise PlanError([f"the file must be a mapping of keys to values, but is {data!r}"])
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise PlanError([f'field "version": must be a whole number, but is {version!r}'])
    if version != CURRENT_VERSION:
        raise PlanError(
            [
                f'field "version": version {version} is not supported; this release reads '
                f"version {CURRENT_VERSION}"
            ]
        )
    errors: list[str] = [
        f'field "{key}": is not a known field; the known fields are: {", ".join(sorted(TOP_KEYS))}'
        for key in data
        if key not in TOP_KEYS
    ]
    picture = data.get("picture")
    if picture is None:
        errors.append(
            'field "picture": is required: the name of the picture in /config/www, such as '
            "floor-plan.png"
        )
    elif (
        not isinstance(picture, str)
        or not PICTURE.fullmatch(picture)
        or not picture.lower().endswith(PICTURE_EXTENSIONS)
    ):
        errors.append(
            'field "picture": must be the name of a picture in /config/www (letters, digits, '
            f"., _, - and /, ending in {', '.join(PICTURE_EXTENSIONS)}), but is "
            f"{lamp_file._describe(picture)}"
        )
    rooms = [*heating.rooms, *sorted(heating.watched_rooms)]
    placed_rooms = _places(
        errors, data.get("rooms"), "room", rooms, "a room of heating.yaml; its rooms are"
    )
    if lamps is None and data.get("lamps"):
        errors.append(
            'field "lamps": the home has no lamps.yaml, so there is no lamp to place; leave '
            "lamps out"
        )
        placed_lamps: tuple[Place, ...] = ()
    else:
        placed_lamps = _places(
            errors, data.get("lamps"), "lamp", lamps or (), "a lamp of lamps.yaml; its lamps are"
        )
    if errors:
        raise PlanError(errors)
    return Plan(version, str(picture), placed_rooms, placed_lamps)


def load(path: Path, heating: lamp_file.Heating, lamps: Sequence[str] | None) -> Plan:
    """Read and validate a ``plan.yaml``."""
    data = _read(path)
    try:
        return parse(data, heating, lamps)
    except PlanError as err:
        raise PlanError([f"{path}: {error}" for error in err.errors]) from None


def load_lamp_ids(path: Path) -> tuple[str, ...]:
    """The ids of the lamps of the ``lamps.yaml`` at ``path``."""
    return lamp_ids(_read(path))


def load_heating(path: Path) -> lamp_file.Heating:
    """The rooms of the ``heating.yaml`` at ``path``."""
    return lamp_file.heating_of(_read(path))


def main(argv: Sequence[str] | None = None) -> int:
    """Validate the file named in ``argv`` against ``--heating``; return the exit status."""
    parser = argparse.ArgumentParser(
        prog="plan.py",
        description="Validate a plan.yaml against the heating.yaml and lamps.yaml it is "
        "applied with.",
    )
    parser.add_argument("file", type=Path, help="the plan.yaml to validate")
    parser.add_argument(
        "--heating", type=Path, required=True, help="the heating.yaml it is applied with"
    )
    parser.add_argument(
        "--lamps", type=Path, help="the lamps.yaml it is applied with, in a home with lamps"
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return EXIT_USAGE if stop.code else EXIT_VALID
    path: Path = args.file
    try:
        lamps = load_lamp_ids(args.lamps) if args.lamps is not None else None
        plan = parse(_read(path), load_heating(args.heating), lamps)
    except PlanError as err:
        count = len(err.errors)
        sys.stderr.write(f"{path} is not valid ({count} problem{'s' if count != 1 else ''}):\n")
        for error in err.errors:
            sys.stderr.write(f"{error}\n")
        return EXIT_INVALID
    rooms, lit = len(plan.rooms), len(plan.lamps)
    sys.stdout.write(
        f"{path} is valid: version {plan.version}, the picture /local/{plan.picture}, "
        f"{rooms} room{'s' if rooms != 1 else ''} and {lit} lamp{'s' if lit != 1 else ''} "
        "placed.\n"
    )
    return EXIT_VALID


if __name__ == "__main__":
    sys.exit(main())
