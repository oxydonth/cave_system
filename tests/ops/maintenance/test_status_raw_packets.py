"""``cave status`` and integrations that send raw packets: the line ``Raw packets`` appears only
when Home Assistant has an entry of one and its container, as Compose merges it, has no
``NET_RAW``."""

from __future__ import annotations

import json

import pytest

from cave_ops.commands import status


def raw_line(output: str) -> str | None:
    found = [line for line in output.splitlines() if line.startswith("Raw packets:")]
    return found[0].split(":", 1)[1].strip() if found else None


@pytest.fixture(autouse=True)
def ping_groups(tmp_path, monkeypatch):
    """The kernel's setting: its default, which lets no group send pings."""
    path = tmp_path / "ping_group_range"
    path.write_text("1\t0\n")
    monkeypatch.setattr(status, "PING_GROUPS", path)
    return path


@pytest.fixture
def entries(server):
    path = server.data / "homeassistant/.storage/core.config_entries"
    path.parent.mkdir(parents=True, exist_ok=True)

    def write(*domains, **more):
        listed = [{"domain": domain, "source": "user", "data": {}, **more} for domain in domains]
        listed.append({"domain": "sun", "source": "import", "data": {}})
        path.write_text(json.dumps({"version": 1, "data": {"entries": listed}}))
        return path

    return write


@pytest.fixture
def capabilities(server):
    """What the merged Compose files give Home Assistant."""

    def write(*names):
        path = server.root / "compose.yaml"
        with path.open("a", encoding="utf-8") as file:
            file.write(f"\n# set homeassistant cap_add {json.dumps(names)}\n")

    return write


def test_the_integrations_are_named_and_the_exit_status_stays(
    run_cave, ctx, fake_ha, entries, capabilities
):
    capabilities("CHOWN", "DAC_OVERRIDE", "FOWNER")
    entries("ping", "ping", "nmap_tracker")

    result = run_cave("status")

    line = raw_line(result.out)
    assert line.startswith("Home Assistant uses Ping (ICMP) and Nmap Tracker, but its container ")
    assert "NET_RAW" in line
    assert result.code == 0


@pytest.mark.parametrize("name", ["NET_RAW", "CAP_NET_RAW", "ALL"])
def test_with_the_right_there_is_no_line(run_cave, ctx, fake_ha, entries, capabilities, name):
    capabilities("CHOWN", name)
    entries("ping", "nmap_tracker")

    assert raw_line(run_cave("status").out) is None


def test_a_privileged_container_has_the_right(run_cave, ctx, fake_ha, server, entries):
    entries("nmap_tracker")
    assert raw_line(run_cave("status").out) is not None
    with (server.root / "compose.yaml").open("a", encoding="utf-8") as file:
        file.write("\n# set homeassistant privileged true\n")
    assert raw_line(run_cave("status").out) is None


def test_ping_needs_no_right_where_the_kernel_lets_every_group_ping(
    run_cave, ctx, fake_ha, entries, ping_groups
):
    ping_groups.write_text("0\t2147483647\n")
    entries("ping")
    assert raw_line(run_cave("status").out) is None

    entries("ping", "nmap_tracker")
    assert raw_line(run_cave("status").out).startswith("Home Assistant uses Nmap Tracker, but")

    ping_groups.unlink()
    entries("ping")
    assert raw_line(run_cave("status").out).startswith("Home Assistant uses Ping (ICMP), but")


def test_without_an_entry_in_use_there_is_no_line(run_cave, ctx, fake_ha, entries):
    entries("wake_on_lan")
    assert raw_line(run_cave("status").out) is None
    entries("ping", source="ignore")
    assert raw_line(run_cave("status").out) is None
    entries("nmap_tracker", disabled_by="user")
    assert raw_line(run_cave("status").out) is None
    entries().unlink()
    assert raw_line(run_cave("status").out) is None


@pytest.mark.parametrize("text", ["{", '{"data": {"entries": [{"source": "user"}]}}'])
def test_entries_that_cannot_be_read_are_said_and_change_nothing_else(
    run_cave, ctx, fake_ha, entries, text
):
    entries().write_text(text)

    result = run_cave("status")

    assert raw_line(result.out).startswith("could not be looked at: ")
    assert result.code == 0
