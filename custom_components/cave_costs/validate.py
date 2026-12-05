"""Validate a costs.yaml without a running Home Assistant (concept sections 4.5 and 15.9).

Usage, with Home Assistant's configuration directory as the working directory::

    python -m custom_components.cave_costs.validate cave/costs.yaml \\
        [--heating cave/.applied/heating.yaml]

The rooms a radiator may belong to are those of the heating's file named by ``--heating``, by
default the applied copy ``cave/.applied/heating.yaml``; ``./cave apply`` names the file it is
about to apply. Exit status 0 means the file is valid; one line on standard output says so,
and a second one starting ``Received by radio:`` when the file has a ``radio`` block (work
package 30). Exit status 1 means it is not valid or cannot be read: standard error gets one
line saying so, followed by every problem found, one complete sentence per line, each naming the
radiator, room or bill and the field. Exit status 2 means the command was called wrongly. The
rules are the ones the integration applies when it loads the applied copy.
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
    "Usage: python -m custom_components.cave_costs.validate <costs.yaml> "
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
