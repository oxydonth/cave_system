"""The allocators wmbusmeters is to listen for, from a cost configuration (work package 30).

Usage, with Home Assistant's configuration directory as the working directory::

    python -m custom_components.cave_costs.meters cave/.applied/costs.yaml \\
        [--heating cave/.applied/heating.yaml]

``./cave apply`` runs it in a one-off Home Assistant container after storing the applied copies,
because only Home Assistant's image can read the YAML file (the ``cave`` command uses the standard
library only), and writes wmbusmeters' meter files from its answer (``ops/cave_ops/radio.py``).
It prints one JSON object on standard output::

    {"radio": "qcaloric", "meters": [{"radiator": "living_window", "serial": "12345678",
                                     "key": "00112233445566778899AABBCCDDEEFF"}]}

``radio`` is the driver, or ``null`` when the configuration has no ``radio`` block; then
``meters`` is empty. One meter per radiator: its newest allocator, the one in service since the
last exchange (an exchange is entered with the old device's final value, so after it happened),
with its key or ``null``. The output contains the keys, so it is never shown: ``apply`` reads it
and says only how many meters it wrote. Exit status 1, with the reason on standard error, means
the file is not valid; ``apply`` has validated it before, so that happens only when it changed in
between. Exit status 2 means the command was called wrongly.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .schema import ConfigError, CostsConfig, load_file, load_heating_rooms

EXIT_OK = 0
EXIT_INVALID = 1
EXIT_USAGE = 2
DEFAULT_HEATING = Path("cave/.applied/heating.yaml")

USAGE = (
    "Usage: python -m custom_components.cave_costs.meters <costs.yaml> [--heating <heating.yaml>]\n"
)


def meters(config: CostsConfig) -> dict[str, Any]:
    """What wmbusmeters listens for: the driver and, per radiator, its allocator in service."""
    if config.radio is None:
        return {"radio": None, "meters": []}
    listed = []
    for radiator in config.radiators:
        device = radiator.devices[-1]
        listed.append({"radiator": radiator.id, "serial": device.serial, "key": device.key})
    return {"radio": config.radio.driver, "meters": listed}


def main(argv: Sequence[str]) -> int:
    """Print the meters of the file named in ``argv`` and return the exit status."""
    arguments = list(argv)
    heating = DEFAULT_HEATING
    if len(arguments) == 3 and arguments[1] == "--heating":
        heating = Path(arguments.pop(2))
        arguments.pop(1)
    if len(arguments) != 1 or arguments[0].startswith("-"):
        sys.stderr.write(USAGE)
        return EXIT_USAGE
    path = Path(arguments[0])
    try:
        config = load_file(path, load_heating_rooms(heating))
    except ConfigError:
        sys.stderr.write(f"{path} is not valid; run ./cave apply to see why.\n")
        return EXIT_INVALID
    sys.stdout.write(json.dumps(meters(config)) + "\n")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
