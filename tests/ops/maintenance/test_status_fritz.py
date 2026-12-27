"""``cave status`` and the FRITZ!Box: the line ``FRITZ!Box`` appears only when an entry of the
FRITZ! integrations in Home Assistant has another address than ``CAVE_FRITZ_HOST``."""

from __future__ import annotations

import json
import socket
import threading
import time
from types import SimpleNamespace

import pytest

from cave_ops.commands import status


def box_line(output: str) -> str | None:
    found = [line for line in output.splitlines() if line.startswith("FRITZ!Box:")]
    return found[0].split(":", 1)[1].strip() if found else None


class Names(dict):
    """The numbers of each name, and the names that were asked for."""

    def __init__(self):
        super().__init__()
        self.asked = []


@pytest.fixture(autouse=True)
def names(monkeypatch):
    """What the server's resolver knows, instead of the real one."""
    known = Names()

    def getaddrinfo(name, _port):
        known.asked.append(name)
        if name not in known:
            raise socket.gaierror(name)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (number, 0)) for number in known[name]]

    monkeypatch.setattr(status, "socket", SimpleNamespace(getaddrinfo=getaddrinfo))
    return known


@pytest.fixture
def entries(server):
    """Writes Home Assistant's entries: ``(domain, host[, source])``."""
    path = server.data / "homeassistant/.storage/core.config_entries"
    path.parent.mkdir(parents=True, exist_ok=True)

    def write(*rows):
        listed = [
            {"domain": domain, "source": (*rest, "user")[0], "data": {"host": host}}
            for domain, host, *rest in rows
        ]
        listed.append({"domain": "sun", "source": "import", "data": {}})
        path.write_text(json.dumps({"version": 1, "data": {"entries": listed}}))
        return path

    return write


@pytest.mark.parametrize("host", ["fritz.box", "http://fritz.box", "http://FRITZ.box:80"])
def test_the_same_address_written_in_another_way_is_not_mentioned(
    run_cave, ctx, fake_ha, entries, host
):
    ctx.env["CAVE_FRITZ_HOST"] = host
    entries(("fritz", "fritz.box"), ("fritzbox", "http://fritz.box"))

    assert box_line(run_cave("status").out) is None


def test_another_address_is_named_with_the_way_to_change_it(run_cave, ctx, fake_ha, entries):
    ctx.env["CAVE_FRITZ_HOST"] = "fritz.box"
    entries(("fritz", "192.0.2.7"), ("fritzbox", "http://fritz.box"))
    before = run_cave("status")

    line = box_line(before.out)
    assert line.startswith("FRITZ!Box Tools uses 192.0.2.7 in Home Assistant")
    assert "CAVE_FRITZ_HOST=fritz.box" in line
    assert "Reconfigure" in line
    assert "FRITZ!SmartHome" not in line

    entries(("fritz", "192.0.2.7"), ("fritzbox", "http://user:secret@192.0.2.8"))
    after = run_cave("status")
    assert "FRITZ!Box Tools uses 192.0.2.7 and FRITZ!SmartHome uses 192.0.2.8 in" in after.out
    assert "secret" not in after.out
    assert after.code == before.code == 0


def test_without_the_box_in_env_or_without_its_entries_there_is_no_line(
    run_cave, ctx, fake_ha, entries
):
    entries(("fritz", "192.0.2.7"))
    ctx.env["CAVE_FRITZ_HOST"] = ""
    assert box_line(run_cave("status").out) is None

    ctx.env["CAVE_FRITZ_HOST"] = "fritz.box"
    entries(("fritz", "192.0.2.7", "ignore"))
    assert box_line(run_cave("status").out) is None

    entries().unlink()
    assert box_line(run_cave("status").out) is None


@pytest.mark.parametrize("text", ["{", '{"data": {"entries": [{"domain": "fritz"}]}}'])
def test_entries_that_cannot_be_read_are_said_and_change_nothing_else(
    run_cave, ctx, fake_ha, entries, text
):
    ctx.env["CAVE_FRITZ_HOST"] = "fritz.box"
    entries().write_text(text)

    result = run_cave("status")

    assert box_line(result.out).startswith("its entries in Home Assistant could not be read: ")
    assert result.code == 0


@pytest.mark.parametrize(
    ("configured", "entry"), [("fritz.box", "192.0.2.1"), ("192.0.2.1", "http://fritz.box")]
)
def test_a_name_and_its_number_are_the_same_address(
    run_cave, ctx, fake_ha, entries, names, configured, entry
):
    names["fritz.box"] = ["2001:db8::1", "192.0.2.1"]
    ctx.env["CAVE_FRITZ_HOST"] = configured
    entries(("fritz", entry), ("fritzbox", configured))
    assert box_line(run_cave("status").out) is None

    entries(("fritz", entry), ("fritzbox", "192.0.2.8"))
    line = box_line(run_cave("status").out)
    assert line.startswith("FRITZ!SmartHome uses 192.0.2.8 in Home Assistant")


SAME = "A name and a number can be the same box; the name is better."


def test_a_name_that_does_not_give_the_number_says_that_they_can_be_the_same(
    run_cave, ctx, fake_ha, entries, names, monkeypatch
):
    errors = []
    monkeypatch.setattr(threading, "excepthook", errors.append)
    ctx.env["CAVE_FRITZ_HOST"] = "fritz.box"
    entries(("fritz", "192.0.2.7"))
    assert SAME in box_line(run_cave("status").out), "the name is unknown"
    assert errors == []
    names["fritz.box"] = ["192.0.2.1"]
    assert SAME in box_line(run_cave("status").out), "the name gives another number"


@pytest.mark.parametrize(
    ("configured", "entry"), [("192.0.2.1", "192.0.2.7"), ("fritz.box", "box.example")]
)
def test_two_names_or_two_numbers_are_not_looked_up(
    run_cave, ctx, fake_ha, entries, names, configured, entry
):
    names.update({"fritz.box": ["192.0.2.1"], "box.example": ["192.0.2.1"]})
    ctx.env["CAVE_FRITZ_HOST"] = configured
    entries(("fritz", entry))
    line = box_line(run_cave("status").out)
    assert f"FRITZ!Box Tools uses {entry} " in line
    assert SAME not in line
    assert names.asked == []


def test_a_resolver_that_does_not_answer_holds_the_status_up_for_a_moment_only(
    run_cave, ctx, fake_ha, entries, monkeypatch
):
    release = threading.Event()
    asked = []

    def hangs(name, _port):
        asked.append(name)
        release.wait(30)
        return []

    monkeypatch.setattr(status, "socket", SimpleNamespace(getaddrinfo=hangs))
    monkeypatch.setattr(status, "RESOLVED_WITHIN", 0.05)
    ctx.env["CAVE_FRITZ_HOST"] = "fritz.box"
    entries(("fritz", "192.0.2.1"))
    try:
        before = time.monotonic()
        result = run_cave("status")
        assert time.monotonic() - before < 15
    finally:
        release.set()
        # The look-up goes on without the command, and Home Assistant's test plugin fails a test
        # that leaves a thread behind.
        for thread in threading.enumerate():
            if thread.name == "cave-status-name":
                thread.join(30)
    assert asked == ["fritz.box"]
    assert SAME in box_line(result.out)
    assert result.code == 0
