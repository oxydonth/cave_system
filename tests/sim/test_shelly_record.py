"""Recording a real Shelly 1 Gen4 for the simulator's fixture (``cave_sim.shelly.record``)."""

import json
from pathlib import Path

from cave_sim.clock import ManualClock
from cave_sim.shelly.device import ShellyOne, load_fixture
from cave_sim.shelly.door import GarageDoor
from cave_sim.shelly.record import record, scrub
from tests.sim.test_shelly import MAC, PASSWORD, SAFE, Rig, rig  # noqa: F401  (the fixture)


def test_a_recording_keeps_nothing_of_the_devices_identity() -> None:
    real_mac = "3C8A1FAB12CD"  # made up for this test, as a real device's would look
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
            },
            "wifi": {
                "sta": {"ssid": "Max WLAN", "ip": "192.168.178.50", "gw": "192.168.178.1"},
                "ap": {"ssid": f"shelly1g4-{real_mac.lower()}"},
            },
            "mqtt": {"server": "192.168.178.2:1883", "user": "max"},
        },
        "status": {"wifi": {"sta_ip": "192.168.178.50", "ssid": "Max WLAN"}},
        "methods": ["Shelly.GetStatus"],
    }

    scrubbed = scrub(recording)
    text = json.dumps(scrubbed)
    for private in (
        real_mac,
        real_mac.lower(),
        "Musterstrasse",
        "Max WLAN",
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
    assert scrubbed["config"]["sys"]["location"]["tz"] == "Europe/Berlin"  # not private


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
