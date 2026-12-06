"""Validate a cooling.yaml without a running Home Assistant (concept sections 4.5 and 14.5).

Usage, with Home Assistant's configuration directory as the working directory::

    python -m custom_components.cave_cooling.validate cave/cooling.yaml \\
        [--heating cave/.applied/heating.yaml]

The heating rooms a cooled room may name are those of the heating's file named by
``--heating``, by default the applied copy ``cave/.applied/heating.yaml``; ``./cave apply``
names the file it is about to apply. Exit status 0 means the file is valid; one line on standard
output says so. Exit status 1 means it is not valid or cannot be read: standard error gets one
line saying so, followed by every problem found, one complete sentence per line, each naming
the room and the field. Exit status 2 means the command was called wrongly. The rules are the
ones the integration applies when it loads the applied copy.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

from .schema import ConfigError, load_file, load_heating_rooms

EXIT_VALID = 0
EXIT_INVALID = 1
EXIT_USAGE = 2
DEFAULT_HEATING = Path("cave/.applied/heating.yaml")

USAGE = (
    "Usage: python -m custom_components.cave_cooling.validate <cooling.yaml> "
    "[--heating <heating.yaml>]\n"
)


def main(argv: Sequence[str]) -> int:
    """Validate the file named in ``argv`` and return the exit status."""
    arguments = list(argv)
    heating = DEFAULT_HEATING
    if len(arguments) == 3 and arguments[1] == "--heating":
        heating = Path(arguments.pop(2))
        arguments.pop(1)
    if len(arguments) != 1 or arguments[0] in ("-h", "--help") or arguments[0].startswith("--"):
        sys.stderr.write(USAGE)
        return EXIT_USAGE
    path = Path(arguments[0])
    try:
        rooms = load_heating_rooms(heating)
        config = load_file(path, rooms)
    except ConfigError as err:
        count = len(err.errors)
        sys.stderr.write(f"{path} is not valid ({count} problem{'s' if count != 1 else ''}):\n")
        for error in err.errors:
            sys.stderr.write(f"{error}\n")
        return EXIT_INVALID
    count = len(config.rooms)
    names = ", ".join(room.id for room in config.rooms) or "none"
    sys.stdout.write(
        f"{path} is valid: version {config.version}, {count} cooled "
        f"room{'s' if count != 1 else ''} ({names}).\n"
    )
    return EXIT_VALID


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
