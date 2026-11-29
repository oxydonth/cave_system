"""Why the FRITZ!SmartHome integration's "Open window detected" sensor does not belong under
``windows:`` (docs/pairing.md, docs/hardware-acceptance.md point 1.2).

Listed there all the same, the sensor works as a window contact would: the room's window pause
starts after the open delay and the controller switches the thermostat off, although the
thermostat has closed its valve by itself already. When the thermostat's own window mode ends, the
pause ends only after the close delay, and the thermostat gets another command to heat again. That
is two commands more per airing, over a radio that takes minutes for each, for nothing the
thermostat does not do on its own, and the room heats again two minutes later than the thermostat
would.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.devices.rig import MIN
from tests.fritz_home.rig import BATHROOM, ECO, ROOMS, FritzHome, heating


def with_detection_as_window() -> dict[str, Any]:
    config = heating()
    for room in config["rooms"]:
        if room["id"] == BATHROOM.id:
            room["windows"] = [BATHROOM.open_window_detected]
    return config


# What the thermostat receives for one airing of 15 minutes, by what the box shows meanwhile
# (concept section 12): with the sensor under windows, and without it (the same airing in
# tests/fritz_home/test_home.py, test_one_thermostats_own_window_detection_leaves_the_others_alone).
LISTED = {
    "unchanged": [("mode", "off"), ("target", ECO)],
    "off": [("target", ECO), ("mode", "off"), ("target", ECO)],
}
NOT_LISTED = {"unchanged": [], "off": [("target", ECO)]}


@pytest.mark.parametrize("report", ["unchanged", "off"])
async def test_the_detection_listed_as_a_window_costs_more_commands_per_airing(
    home: FritzHome, report: str
) -> None:
    await home.start_home(config=with_detection_as_window(), fritzbox={"window_target": report})
    await home.settle()
    home.mark_sent()

    await home.device(lambda: home.sim.home.detect_open_window(BATHROOM.device, 15))
    await home.advance(2 * MIN)  # past the open delay of one minute

    assert home.state(BATHROOM.window_pause).state == "on"
    assert home.at(BATHROOM)[2] == "window"
    await home.advance(20 * MIN)  # the window mode ends after 15 minutes, the pause 2 later
    assert home.state(BATHROOM.window_pause).state == "off"
    assert home.at(BATHROOM) == (ECO, "eco", "eco")
    assert home.sent(BATHROOM) == LISTED[report]
    assert len(LISTED[report]) == len(NOT_LISTED[report]) + 2
    for room in ROOMS:
        if room is not BATHROOM:
            assert home.sent(room) == []
    await home.advance(30 * MIN)
    assert home.sent(BATHROOM) == LISTED[report]
    assert home.thermostat_status(BATHROOM) == "ok"
