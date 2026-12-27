"""The part "unplugged" proves its block with probe_outside.py: what counts as shut and as open."""

from __future__ import annotations

import pytest

from tests.server import probe_outside

OPEN, REFUSED = probe_outside.OPEN, probe_outside.REFUSED
SILENT = "no connection: timed out"
UNKNOWN = "no address: temporary failure"


@pytest.mark.parametrize(
    ("expected", "ipv4", "ipv6", "name", "status"),
    [
        ("open", OPEN, SILENT, OPEN, 0),
        ("open", REFUSED, SILENT, OPEN, 1),
        ("open", OPEN, SILENT, UNKNOWN, 1),
        ("shut", REFUSED, SILENT, UNKNOWN, 0),
        ("shut", REFUSED, REFUSED, UNKNOWN, 0),
        # An address that merely does not answer is no proof of the block.
        ("shut", SILENT, SILENT, UNKNOWN, 1),
        ("shut", OPEN, SILENT, UNKNOWN, 1),
        ("shut", REFUSED, OPEN, UNKNOWN, 1),
        ("shut", REFUSED, SILENT, OPEN, 1),
        ("closed", REFUSED, REFUSED, UNKNOWN, 64),
    ],
)
def test_the_exit_status_says_whether_what_was_asked_was_found(
    monkeypatch, capsys, expected, ipv4, ipv6, name, status
):
    found = {probe_outside.IPV4: ipv4, probe_outside.IPV6: ipv6}
    monkeypatch.setattr(probe_outside, "connect", found.__getitem__)
    monkeypatch.setattr(probe_outside, "resolve", lambda _: name)

    assert probe_outside.main(expected) == status
    assert f"{probe_outside.IPV4}: {ipv4}" in capsys.readouterr().out
