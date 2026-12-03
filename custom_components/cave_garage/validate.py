"""Validate a garage.yaml without a running Home Assistant (concept sections 4.5 and 13.5).

Usage, with Home Assistant's configuration directory as the working directory::

    python -m custom_components.cave_garage.validate cave/garage.yaml

Exit status 0 means the file is valid; one line on standard output says so. Exit status 1 means
it is not valid or cannot be read: standard error gets one line saying so, followed by every
problem found, one complete sentence per line, each naming the field. Exit status 2 means the
command was called wrongly. The rules are the ones the integration applies when it loads the
applied copy; what only the running system can judge (rule G9: a tracker's source, the Wi-Fi
helper) is checked there.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

from .schema import ConfigError, load_file

EXIT_VALID = 0
EXIT_INVALID = 1
EXIT_USAGE = 2

USAGE = "Usage: python -m custom_components.cave_garage.validate <garage.yaml>\n"


def main(argv: Sequence[str]) -> int:
    """Validate the file named in ``argv`` and return the exit status."""
    if len(argv) != 1 or argv[0] in ("-h", "--help"):
        sys.stderr.write(USAGE)
        return EXIT_USAGE
    path = Path(argv[0])
    try:
        config = load_file(path)
    except ConfigError as err:
        count = len(err.errors)
        sys.stderr.write(f"{path} is not valid ({count} problem{'s' if count != 1 else ''}):\n")
        for error in err.errors:
            sys.stderr.write(f"{error}\n")
        return EXIT_INVALID
    barrier = "a light barrier" if config.light_barrier else "no light barrier"
    arrival = "arrival opening configured" if config.arrival is not None else "no arrival opening"
    sys.stdout.write(
        f"{path} is valid: version {config.version}, {barrier}, "
        f"travel time {config.travel_time.total_seconds():g} s, {arrival}.\n"
    )
    return EXIT_VALID


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
