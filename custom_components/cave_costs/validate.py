"""Validate a costs.yaml without a running Home Assistant (concept sections 4.5 and 15.9).

Usage, with Home Assistant's configuration directory as the working directory::

    python -m custom_components.cave_costs.validate cave/costs.yaml \\
        [--heating cave/.applied/heating.yaml] \\
        [--cooling cave/.applied/cooling.yaml | --no-cooling]

The rooms a radiator may belong to are those of the heating's file named by ``--heating``, by
default the applied copy ``cave/.applied/heating.yaml``; ``./cave apply`` names the file it is
about to apply. Each room of ``cooling.rooms`` must be a cooled room of the cooling's file named
by ``--cooling``, by default the applied copy ``cave/.applied/cooling.yaml``, and without that
copy no room is cooled; ``--no-cooling`` says that the costs are applied without a cooling, as
``./cave apply`` says when there is no ``cave/cooling.yaml``. Only the cooled rooms' ``id`` and
``name`` are read from it, and only when the costs have a ``cooling`` block: whether it is a
valid cooling configuration is for ``cave_cooling``'s validator to say.

Exit status 0 means the file is valid; one line on standard output says so, and a second one
starting ``Received by radio:`` when the file has a ``radio`` block (work package 30). Exit
status 1 means it is not valid or cannot be read: standard error gets one line saying so,
followed by every problem found, one complete sentence per line, each naming the radiator, room
or bill and the field. Exit status 2 means the command was called wrongly. The rules are the
ones the integration applies when it loads the applied copy, and the cooled rooms besides.
"""

from __future__ import annotations

import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from .schema import ConfigError, cooling_rooms, load_heating_rooms, parse_data, read_file

EXIT_VALID = 0
EXIT_INVALID = 1
EXIT_USAGE = 2
DEFAULT_HEATING = Path("cave/.applied/heating.yaml")
DEFAULT_COOLING = Path("cave/.applied/cooling.yaml")

USAGE = (
    "Usage: python -m custom_components.cave_costs.validate <costs.yaml> "
    "[--heating <heating.yaml>] [--cooling <cooling.yaml> | --no-cooling]\n"
)


class _Usage(Exception):
    """The command was called wrongly."""


def _arguments(argv: Sequence[str]) -> tuple[Path, Path, Path | None, bool]:
    """The costs file, the heating's file, the cooling's file (``None`` for the default) and
    whether ``--no-cooling`` was given."""
    arguments = list(argv)
    if not arguments or arguments[0].startswith("-"):
        raise _Usage
    path = Path(arguments.pop(0))
    heating = DEFAULT_HEATING
    cooling: Path | None = None
    no_cooling = False
    seen: set[str] = set()
    while arguments:
        option = arguments.pop(0)
        if option in seen:
            raise _Usage
        seen.add(option)
        if option == "--no-cooling":
            no_cooling = True
        elif option in ("--heating", "--cooling") and arguments:
            value = Path(arguments.pop(0))
            if option == "--heating":
                heating = value
            else:
                cooling = value
        else:
            raise _Usage
    if no_cooling and cooling is not None:
        raise _Usage
    return path, heating, cooling, no_cooling


def _cooled(cooling: Path | None, no_cooling: bool) -> Mapping[str, str]:
    """The cooled rooms the costs' ``cooling.rooms`` may name, id to name."""
    if no_cooling or (cooling is None and not DEFAULT_COOLING.is_file()):
        return {}
    source = cooling or DEFAULT_COOLING
    try:
        return cooling_rooms(read_file(source))
    except ConfigError as err:
        raise ConfigError(
            [
                f"the cooled rooms cannot be checked against {source}: "
                f"{error[:1].lower()}{error[1:]}"
                for error in err.errors
            ]
        ) from err


def main(argv: Sequence[str]) -> int:
    """Validate the file named in ``argv`` and return the exit status."""
    try:
        path, heating, cooling, no_cooling = _arguments(argv)
    except _Usage:
        sys.stderr.write(USAGE)
        return EXIT_USAGE
    try:
        rooms = load_heating_rooms(heating)
        data = read_file(path)
        costed = isinstance(data, dict) and data.get("cooling") is not None
        cooled = _cooled(cooling, no_cooling) if costed else None
        config = parse_data(data, rooms, cooled)
    except ConfigError as err:
        count = len(err.errors)
        sys.stderr.write(f"{path} is not valid ({count} problem{'s' if count != 1 else ''}):\n")
        for error in err.errors:
            sys.stderr.write(f"{error}\n")
        return EXIT_INVALID
    devices = sum(len(radiator.devices) for radiator in config.radiators)
    sys.stdout.write(
        f"{path} is valid: version {config.version}, {len(config.radiators)} radiators, "
        f"{devices} allocators, {len(config.bills)} bills.\n"
    )
    if config.radio is not None:
        # ./cave apply writes wmbusmeters' meter files when it reads this line (ops radio.py).
        keys = sum(1 for radiator in config.radiators if radiator.devices[-1].key is not None)
        sys.stdout.write(
            f"Received by radio: {len(config.radiators)} allocators in service, {keys} with a "
            f"key (driver {config.radio.driver}).\n"
        )
    return EXIT_VALID


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
