"""The heating insights in the home with FRITZ! thermostats only (concept section 5.8).

A FRITZ!Smart Thermo 302 reports neither whether its valve is open nor a temperature away from the
radiator, so a room calls for heat while its thermostat's own reading is below its target (I1),
and its windows are open while the thermostat's own window detection says so, read through
``window_detection`` (I2), which pauses nothing. The home is the pairing guide's (``heating.yaml``)
with ``insights: {}`` and the bathroom's "Open window detected" sensor under ``window_detection``,
as ``docs/pairing.md`` suggests for such a home.
"""

from __future__ import annotations

from typing import Any

from tests.devices.rig import MIN, SEC
from tests.fritz_home.rig import BATHROOM, BEDROOM, ECO, LIVING, ROOMS, FritzHome, heating


def with_insights() -> dict[str, Any]:
    config = heating()
    config["insights"] = {}
    for room in config["rooms"]:
        if room["id"] == BATHROOM.id:
            room["window_detection"] = [BATHROOM.open_window_detected]
    return config


def heat_call(home: FritzHome, room_id: str) -> tuple[str, dict[str, Any]]:
    state = home.state(f"sensor.cave_{room_id}_heat_call_time")
    return state.state, dict(state.attributes)


def window_open(home: FritzHome, room_id: str) -> str:
    return str(home.state(f"sensor.cave_{room_id}_window_open_time").state)


async def test_a_rooms_own_reading_below_its_target_calls_for_heat_and_above_it_does_not(
    home: FritzHome,
) -> None:
    await home.start_home(config=with_insights())
    await home.settle()
    await home.device(lambda: home.sim.home.set_room_temperature(BEDROOM.id, 15.0))
    await home.device(lambda: home.sim.home.set_room_temperature(LIVING.id, 22.0))
    home.mark_sent()
    before = {room.id: heat_call(home, room.id)[0] for room in (BEDROOM, LIVING)}

    await home.advance(30 * 60)

    assert home.at(BEDROOM) == (ECO, "eco", "eco")
    assert home.state(BEDROOM.climate).attributes["current_temperature"] < ECO
    bedroom, attributes = heat_call(home, BEDROOM.id)
    assert float(bedroom) - float(before[BEDROOM.id]) == 0.5
    assert attributes["basis"] == "temperature", "a FRITZ! thermostat reports no action"
    assert heat_call(home, LIVING.id)[0] == before[LIVING.id]
    assert home.sent_everywhere() == {room.id: [] for room in ROOMS}, "the insights send nothing"


async def test_the_thermostats_own_window_detection_counts_as_windows_open(
    home: FritzHome,
) -> None:
    await home.start_home(config=with_insights())
    await home.settle()
    home.mark_sent()
    for room in (LIVING, BEDROOM):
        assert home.hass.states.get(f"sensor.cave_{room.id}_window_open_time") is None
    assert window_open(home, BATHROOM.id) == "0.0"

    await home.device(lambda: home.sim.home.detect_open_window(BATHROOM.device, 15))
    await home.advance(5 * SEC)
    assert home.state(BATHROOM.open_window_detected).state == "on"
    await home.advance(16 * MIN)

    assert home.state(BATHROOM.open_window_detected).state == "off"
    # The box's window mode of 15 minutes, as Home Assistant polled it: a quarter of an hour.
    assert window_open(home, BATHROOM.id) in {"0.2", "0.3"}
    assert home.state(BATHROOM.window_pause).state == "off", "it pauses nothing"
    assert home.sent_everywhere() == {room.id: [] for room in ROOMS}
