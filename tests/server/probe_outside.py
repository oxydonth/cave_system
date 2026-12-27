"""Whether the internet can be reached from here, for the part "unplugged" (08-unplugged.sh).

It runs with the machine's Python and inside containers (``python3 - open|shut < probe_outside.py``)
and tries an IPv4 address, an IPv6 address and a name. The exit status is 0 when it found what was
asked:

    open   the IPv4 address answers and the name resolves (the runner has no IPv6 of its own)
    shut   the IPv4 connection is refused, not merely unanswered: the block's own mark, which an
           outage elsewhere does not leave. The IPv6 address is not reached and the name does not
           resolve
"""

from __future__ import annotations

import socket
import sys

IPV4 = "1.1.1.1"
IPV6 = "2606:4700:4700::1111"
NAME = "github.com"
PORT = 443
OPEN = "open"
REFUSED = "refused"


def connect(address: str) -> str:
    try:
        socket.create_connection((address, PORT), timeout=10).close()
    except ConnectionRefusedError:
        return REFUSED
    except OSError as error:
        return f"no connection: {error}"
    return OPEN


def resolve(name: str) -> str:
    try:
        socket.getaddrinfo(name, PORT)
    except OSError as error:
        return f"no address: {error}"
    return OPEN


def main(expected: str) -> int:
    ipv4, ipv6, name = connect(IPV4), connect(IPV6), resolve(NAME)
    for what, found in ((IPV4, ipv4), (IPV6, ipv6), (NAME, name)):
        sys.stdout.write(f"{what}: {found}\n")
    if expected == "open":
        good = ipv4 == OPEN and name == OPEN
    elif expected == "shut":
        good = ipv4 == REFUSED and ipv6 != OPEN and name != OPEN
    else:
        sys.stderr.write("usage: probe_outside.py open|shut\n")
        return 64
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
