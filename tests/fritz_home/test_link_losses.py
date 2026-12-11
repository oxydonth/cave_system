"""Work package 49 with Home Assistant's own FRITZ!SmartHome integration and the fake FRITZ!Box.

The box loses one thermostat's DECT link, as the owner's bedroom thermostat did, and later the
box itself restarts. The integration marks a thermostat the box reports not present as
unavailable, and every one of them while the box does not answer.
"""

from __future__ import annotations

from tests.devices.rig import MIN
from tests.fritz_home.rig import BATHROOM, BEDROOM, LIVING, ROOMS, FritzHome


def losses(home: FritzHome, room_id: str) -> tuple[str, int, float | None]:
    """The room's link losses of 7 days, the hub's, and the last loss's minutes."""
    state = home.state(f"sensor.cave_{room_id}_link_losses")
    return state.state, state.attributes["hub_losses"], state.attributes["last_minutes"]


async def test_a_thermostat_the_box_loses_and_the_box_restarting(home: FritzHome) -> None:
    await home.start_home()
    await home.settle()
    box = home.sim.home.fritzbox
    bedroom = box.thermostats[BEDROOM.ain]

    box.set_present(bedroom, False)
    await home.advance(12 * MIN)
    assert home.state(BEDROOM.thermostat).state == "unavailable"
    assert home.state(LIVING.thermostat).state == "heat"
    box.set_present(bedroom, True)
    await home.advance(2 * MIN)
    state, hub, minutes = losses(home, BEDROOM.id)
    assert (state, hub) == ("1", 0)
    assert minutes is not None
    assert 11.0 <= minutes <= 13.0, "within a poll of the 12 minutes"
    for room in (LIVING, BATHROOM):
        assert losses(home, room.id) == ("0", 0, None)

    home.sim.home.configure_fritzbox(down=True)
    await home.advance(12 * MIN)
    home.sim.home.configure_fritzbox(down=False)
    await home.advance(11 * MIN)
    for room in ROOMS:
        assert home.state(room.thermostat).state == "heat"
    assert losses(home, BEDROOM.id)[:2] == ("1", 1)
    for room in (LIVING, BATHROOM):
        assert losses(home, room.id) == ("0", 1, None)
