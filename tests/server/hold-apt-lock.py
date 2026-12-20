"""Hold apt's locks for a while, as Debian's daily apt run does (the part "provision").

Run as root inside the machine, detached from the SSH session (systemd-run):

    python3 hold-apt-lock.py SECONDS RECORD LOCK...

It takes each LOCK in turn, waiting while another process holds it, appends ``held <time>
<monotonic>`` to RECORD once it holds them all, holds them for SECONDS, lets them go, and appends
``released <time> <monotonic>``. The first time is seconds since the epoch, to compare with times
taken outside this process; the second is the monotonic clock's, in nanoseconds, to tell exactly
how long the locks were held: the machine's clock can be set while they are (systemd-timesyncd's
first synchronisation after the boot steps it), the monotonic clock does not jump, and the sleep
runs on it. apt and dpkg lock with ``fcntl`` (``F_SETLK``, the whole file), which ``flock(1)``
does not conflict with on Linux; ``fcntl.lockf`` takes the same kind of lock, so apt-get sees them
held and names this process as the holder, as it names ``apt-get`` or ``unattended-upgr`` on a
server. Standard library only: the machine's own Python runs it.
"""

from __future__ import annotations

import fcntl
import os
import sys
import time
from collections.abc import Sequence


def _note(record: str, word: str) -> None:
    with open(record, "a", encoding="utf-8") as out:
        out.write(f"{word} {time.time():.3f} {time.monotonic_ns()}\n")


def main(argv: Sequence[str]) -> int:
    if len(argv) < 3:
        sys.stderr.write("usage: hold-apt-lock.py SECONDS RECORD LOCK...\n")
        return 2
    seconds = float(argv[0])
    record = argv[1]
    descriptors = []
    for path in argv[2:]:
        descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o640)
        fcntl.lockf(descriptor, fcntl.LOCK_EX)
        descriptors.append(descriptor)
    _note(record, "held")
    time.sleep(seconds)
    for descriptor in descriptors:
        os.close(descriptor)
    _note(record, "released")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
