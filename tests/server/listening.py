"""The sockets that listen on the rehearsal's machine, against tests/server/listening.txt.

Usage: ``ss -Hlntup | python3 listening.py listening.txt``. Prints one line per difference,
``unexpected: …`` for a socket that listens and is not in the list, ``missing: …`` for one in
the list that does not listen, and nothing when both agree (part install, after ``cave up``;
work package 53).

A socket is ``<tcp|udp> <address>:<port> <process>``: the protocol, the local address as ``ss``
writes it (``0.0.0.0``, ``[::]``, ``127.0.0.1``, an interface after ``%``), the port and the name
of the process that holds it. A UDP port in Linux's range for ephemeral ports (32768 to 60999)
is written ``ephemeral``: Home Assistant's discovery opens such sockets on ports the kernel
chooses at every start. Standard library only: it runs on the runner's own Python.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

EPHEMERAL = range(32768, 61000)
_PROCESS = re.compile(r'users:\(\("([^"]+)"')


def sockets(ss_output: str) -> set[str]:
    """The sockets of ``ss -Hlntup`` output, normalised as the module says."""
    found: set[str] = set()
    for line in ss_output.splitlines():
        fields = line.split()
        if len(fields) < 5 or fields[0] not in ("tcp", "udp"):
            continue
        address, _, port = fields[4].rpartition(":")
        if fields[0] == "udp" and port.isdigit() and int(port) in EPHEMERAL:
            port = "ephemeral"
        process = _PROCESS.search(line)
        found.add(f"{fields[0]} {address}:{port} {process.group(1) if process else '?'}")
    return found


def expected(text: str) -> set[str]:
    """The list's sockets: one per line, blank lines and ``#`` comments aside."""
    lines = (line.split("#", 1)[0].strip() for line in text.splitlines())
    return {" ".join(line.split()) for line in lines if line}


def differences(actual: set[str], wanted: set[str]) -> list[str]:
    return [f"unexpected: {s}" for s in sorted(actual - wanted)] + [
        f"missing: {s}" for s in sorted(wanted - actual)
    ]


def main() -> int:
    wanted = expected(Path(sys.argv[1]).read_text(encoding="utf-8"))
    for line in differences(sockets(sys.stdin.read()), wanted):
        print(line)  # noqa: T201 - the script's output
    return 0


if __name__ == "__main__":
    sys.exit(main())
