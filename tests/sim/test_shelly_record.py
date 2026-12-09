"""Recording a real Shelly 1 Gen4 for the simulator's fixture (``cave_sim.shelly.record``)."""

import json
from pathlib import Path

from cave_sim.clock import ManualClock
from cave_sim.shelly.device import ShellyOne, load_fixture
from cave_sim.shelly.door import GarageDoor
from cave_sim.shelly.record import record, scrub
from tests.sim.test_shelly import MAC, PASSWORD, SAFE, Rig, rig  # noqa: F401  (the fixture)


def test_a_recording_keeps_nothing_of_the_devices_identity() -> None:
    # Everything here is made up for this test, as a real device and home would show it.
    real_mac = "3C8A1FAB12CD"
    colons = "3c:8a:1f:ab:12:cd"
    bssid = "44:4E:6D:12:34:56"  # the router's MAC: public databases map it to an address
    recording = {
        "device_info": {
            "id": f"shelly1g4-{real_mac.lower()}",
            "mac": real_mac,
            "name": "Garage Musterstrasse 1",
            "model": "S4SW-001X16EU",
            "auth_domain": f"shelly1g4-{real_mac.lower()}",
        },
        "config": {
            "sys": {
                "device": {"name": "Garage Musterstrasse 1", "mac": real_mac},
                "location": {"tz": "Europe/Berlin", "lat": 52.52, "lon": 13.40},
                "sntp": {"server": "fritz.box.musterstrasse"},
                "ui_data": {"note": "Tor bei Familie Mustermann"},
                "debug": {"udp": {"addr": "192.168.178.9:514"}},
            },
            "wifi": {
                "sta": {"ssid": "Beispiel WLAN", "ip": "192.168.178.50", "gw": "192.168.178.1"},
                "sta1": {"ssid": "Beispiel Gast"},
                "ap": {"ssid": "Musterstrasse-Shelly"},
            },
            "mqtt": {
                "server": "192.168.178.2:1883",
                "user": "max",
                "client_id": "garage-musterstrasse",
                "topic_prefix": "musterstrasse/garage",
            },
            "ws": {"server": "ws://192.168.178.3:8123/api/shelly/ws"},
            "input:0": {"id": 0, "name": "Kontakt Musterstrasse", "type": "switch"},
            "switch:0": {"id": 0, "name": "Tor Mustermann"},
            "script:1": {"id": 1, "name": "mustermann-helper", "enable": False},
            "zigbee": {"note": f"some component that prints the MAC as {colons}"},
        },
        "status": {
            "wifi": {
                "sta_ip": "192.168.178.50",
                "ssid": "Beispiel WLAN",
                "bssid": bssid,
                "rssi": -61,
            },
            "sys": {"mac": real_mac, "backup": {"href": "http://192.168.178.50/backup"}},
        },
        "methods": ["Shelly.GetStatus"],
    }

    scrubbed = scrub(recording)
    text = json.dumps(scrubbed)
    for private in (
        real_mac,
        real_mac.lower(),
        colons,
        colons.upper(),
        bssid,
        bssid.lower(),
        "Musterstrasse",
        "musterstrasse",
        "Mustermann",
        "mustermann",
        "Beispiel WLAN",
        "Beispiel Gast",
        "192.168.178",
        "52.52",
        "13.4",
        '"max"',
    ):
        assert private not in text, private
    assert scrubbed["device_info"]["id"] == "@ID@"
    assert scrubbed["device_info"]["mac"] == "@MAC@"
    assert scrubbed["device_info"]["name"] == "@NAME@"
    assert scrubbed["config"]["wifi"]["ap"]["ssid"] == "@ID@"
    assert scrubbed["config"]["mqtt"]["client_id"] == "@ID@"
    assert scrubbed["config"]["input:0"]["name"] is None
    assert scrubbed["config"]["zigbee"]["note"].endswith("@MAC@")
    assert scrubbed["status"]["wifi"]["bssid"] == "02:00:00:00:00:01"
    # Not private, and kept: the time zone, the signal, the component's own fields.
    assert scrubbed["config"]["sys"]["location"]["tz"] == "Europe/Berlin"
    assert scrubbed["status"]["wifi"]["rssi"] == -61
    assert scrubbed["config"]["input:0"]["type"] == "switch"


async def test_a_recording_of_the_simulated_device_makes_a_fixture_it_can_run_on(
    rig: Rig,  # noqa: F811
    tmp_path: Path,
) -> None:
    """The recorder through the real client; the scrubbed recording is a working fixture."""
    await rig.start(password=PASSWORD)
    recording = await record("127.0.0.1", rig.port, PASSWORD)
    scrubbed = scrub(recording)
    assert MAC not in json.dumps(scrubbed)
    (tmp_path / "S4SW-001X16EU.json").write_text(
        json.dumps({"source": "recorded: test", **scrubbed}), encoding="utf-8"
    )

    clock = ManualClock()
    again = ShellyOne(
        clock,
        GarageDoor(clock),
        mac="02CA0E000055",
        name="Other",
        settings=SAFE,
        fixture=load_fixture(directory=tmp_path),
    )
    assert again.source == "recorded: test"
    assert again.device_info()["id"] == "shelly1g4-02ca0e000055"
    assert again.device_info()["name"] == "Other"
    assert again.status()["switch:0"]["output"] is False
    assert set(again.status()) == set(rig.device.status())
    assert again.methods == tuple(sorted(rig.device.methods))
