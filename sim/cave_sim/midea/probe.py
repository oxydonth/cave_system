"""``python -m cave_sim.midea.probe [host]``: look for a Midea unit as Home Assistant does.

Sends ``midea-local``'s discovery message to UDP port 6445 of ``host`` (default ``127.0.0.1``)
and waits up to five seconds for the reply, as ``midealocal.discover.discover`` does. The reply
must come from ``host`` itself: the integration takes the unit's address from the reply's sender
and compares it with the address it was given. Prints the appliance ID and the TCP port the
reply names, as JSON, and exits 0; exits 1 with a message otherwise.

The pipeline runs it from the simulator's image on the host network against the running
simulator, which proves that Docker's published UDP port carries the reply back from
``127.0.0.1``; the smoke test runs it inside the Compose network. Standard library and this
package only, as the rest of the simulator's run-time path.
"""

import json
import socket
import sys
import time

from cave_sim.midea.protocol import DISCOVERY_PORT, ProtocolError, ecb_decrypt

# The client's discovery message has 72 bytes and starts with a V2 header of type 0x1101
# (``discover.py``, ``BROADCAST_MSG``); the unit looks at nothing else.
DISCOVERY_REQUEST = bytes([0x5A, 0x5A, 0x01, 0x11, 0x48, 0x00, 0x92, 0x00]) + bytes(64)
TIMEOUT = 5.0


class ProbeError(Exception):
    """No unit answered as the integration expects."""


def read_reply(reply: bytes) -> dict[str, int]:
    """The appliance ID and the TCP port in a version 3 unit's reply, read as
    ``_parse_discover_response`` reads them."""
    if len(reply) < 104 or reply[:2] != b"\x83\x70" or reply[8:10] != b"\x5a\x5a":
        raise ProbeError("the reply is not a version 3 unit's discovery reply")
    packet = reply[8:-16]
    try:
        plain = ecb_decrypt(packet[40:-16])
    except ProtocolError as error:
        raise ProbeError(f"the reply cannot be decrypted: {error}") from None
    return {
        "device_id": int.from_bytes(packet[20:26], "little"),
        "port": int.from_bytes(plain[4:8], "little"),
    }


def accept_reply(reply: bytes, sender: str, address: str) -> dict[str, int]:
    """What :func:`read_reply` reads, if the reply came from ``address``, the address the request
    went to; the integration takes the unit's address from the sender, so a reply from anywhere
    else finds no unit at ``address``."""
    if sender != address:
        raise ProbeError(f"the reply came from {sender}, not from {address}")
    return read_reply(reply)


def probe(host: str, timeout: float = TIMEOUT) -> dict[str, int]:
    """Discover the unit at ``host``; raise :class:`ProbeError` unless it answers from there."""
    address = socket.gethostbyname(host)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.sendto(DISCOVERY_REQUEST, (address, DISCOVERY_PORT))
        deadline = time.monotonic() + timeout
        while (remaining := deadline - time.monotonic()) > 0:
            sock.settimeout(remaining)
            try:
                reply, (sender, _port) = sock.recvfrom(512)
            except TimeoutError:
                break
            return accept_reply(reply, sender, address)
    raise ProbeError(f"no discovery reply from {address} within {timeout:.0f} s")


def main(argv: list[str]) -> int:
    """Entry point."""
    host = argv[1] if len(argv) > 1 else "127.0.0.1"
    try:
        found = probe(host)
    except (ProbeError, OSError) as error:
        print(f"probe failed: {error}", file=sys.stderr)  # noqa: T201
        return 1
    print(json.dumps(found))  # noqa: T201
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
