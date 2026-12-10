"""The mould guard on the home with FRITZ! devices only (concept section 5.12).

The living room's FRITZ!Smart Control 440 gives its temperature and humidity through the fake
FRITZ!Box, polled every 30 seconds; the simulator sets the room's humidity. The bedroom and the
bathroom have no humidity reading and take no part. The outdoor temperature is a stand-in sensor
at 3 °C, so that the guard does not assume one from the month the test runs in. The notifications
go to a stand-in for ``script.cave_notify`` that records them; what the thermostats receive is what
the fake FRITZ!Box received. Every test starts at 10:00 local time, when the schedule asks for eco.
"""

from __future__ import annotations

from typing import Any, Final

from homeassistant.core import ServiceCall
from homeassistant.setup import async_setup_component

from tests.devices.rig import MIN, SEC
from tests.fritz_home.rig import (
    ECO,
    HEATING_WITH_SENSORS,
    HOME_WITH_SENSORS,
    LIVING,
    ROOMS,
    FritzHome,
    heating,
)

OUTDOOR: Final = "sensor.balkon_temperature"
RISK: Final = "sensor.cave_living_room_mould_risk"
SWITCH: Final = "switch.cave_mould_protection"
NUMBER: Final = "number.cave_mould_protection_temperature"
KEY: Final = "cave_heating_mould_living_room"
WINDOW: Final = "wohnzimmer_fenster"  # the 350's control-API ID
NOTHING: dict[str, list[tuple[str, object]]] = {room.id: [] for room in ROOMS}


class Notified:
    """``script.cave_notify``, recording what the heating sends through it."""

    def __init__(self, home: FritzHome) -> None:
        self.calls: list[dict[str, Any]] = []

        async def notify(call: ServiceCall) -> None:
            self.calls.append(dict(call.data))

        home.hass.services.async_register("script", "cave_notify", notify)

    def pushed(self) -> list[str]:
        return [
            call["message"]
            for call in self.calls
            if call["notification_id"] == KEY and call.get("copy", True)
        ]


async def start(home: FritzHome) -> Notified:
    """The home with sensors, its heating.yaml with ``mould: {}`` and the outdoor stand-in."""
    config = heating(HEATING_WITH_SENSORS)
    config["outdoor_temperature"] = OUTDOOR
    config["mould"] = {}
    notified: list[Notified] = []

    async def before(rig: FritzHome) -> None:
        assert await async_setup_component(rig.hass, "persistent_notification", {})
        notified.append(Notified(rig))
        rig.hass.states.async_set(OUTDOOR, "3.0", {"unit_of_measurement": "°C"})

    await home.start_home(home=HOME_WITH_SENSORS, config=config, before_heating=before)
    await home.settle()
    home.mark_sent()
    return notified[0]


async def humidity(home: FritzHome, value: float) -> None:
    """The living room's air becomes this humid; the 440 tells at the box's next poll."""
    await home.device(lambda: home.sim.home.set_room_humidity(LIVING.id, value))
    await home.advance(30 * SEC)


async def test_only_the_room_with_a_440_takes_part_and_a_humid_day_is_told_and_ended(
    home: FritzHome,
) -> None:
    """At 50 % the coldest wall is below 70 %: low. At 65 % it is above 80 % for two hours: one
    message, then one more when the air is dry again. The thermostats receive nothing of it."""
    notified = await start(home)
    assert home.state(SWITCH).attributes["rooms"] == [LIVING.id]
    assert home.hass.states.get("sensor.cave_bedroom_mould_risk") is None
    risk = home.state(RISK)
    assert risk.state == "low"
    assert risk.attributes["outdoor"] == 3.0
    assert risk.attributes["outdoor_assumed"] is False
    assert risk.attributes["humidity"] == 50

    await humidity(home, 65)
    assert home.state(RISK).state == "high"
    await home.advance(119 * MIN)
    assert notified.pushed() == [], "not before two hours"
    await home.advance(2 * MIN)
    (alert,) = notified.pushed()
    assert alert.startswith("Wohnzimmer: risk of mould for 2 hours. ")
    assert "65 % in the room" in alert
    assert "3 °C outside" in alert
    assert alert.endswith(
        "Air the room briefly with the window wide open, and heat it to at least 16 °C."
    )
    assert {call["title"] for call in notified.calls} == {"Mould risk"}
    assert notified.calls[0]["actions"] == [
        {"action": "URI", "title": "Open dashboard", "uri": "/cave-heating/room-living_room"}
    ]

    await humidity(home, 40)
    assert home.state(RISK).state == "low"
    (_, over) = notified.pushed()
    assert over.startswith("Wohnzimmer: the risk of mould is over.")
    assert home.sent_everywhere() == NOTHING, "the switch is off: no command"


async def test_the_protection_raises_eco_and_the_window_pause_still_wins(home: FritzHome) -> None:
    """Switch on and 19 °C: once the risk has been high for two hours the room heats to 19 °C
    instead of eco, switches off for the 350's window pause, and goes back to eco once the risk
    is low."""
    await start(home)
    await home.hass.services.async_call(
        "number", "set_value", {"entity_id": NUMBER, "value": 19}, blocking=True
    )
    await home.hass.services.async_call("switch", "turn_on", {"entity_id": SWITCH}, blocking=True)
    await home.advance(1 * MIN)
    assert home.at(LIVING) == (ECO, "eco", "eco"), "low: nothing to protect"

    await humidity(home, 65)
    await home.advance(119 * MIN)
    assert home.at(LIVING) == (ECO, "eco", "eco"), "not before two hours of high"
    await home.advance(2 * MIN)
    assert home.at(LIVING) == (19.0, "eco", "mould")
    assert home.sent(LIVING) == [("target", 19.0)]

    home.mark_sent()
    await home.device(lambda: home.sim.home.set_window(WINDOW, True))
    await home.advance(5 * MIN)
    assert home.at(LIVING)[2] == "window"
    assert home.sent(LIVING) == [("mode", "off")]
    await home.device(lambda: home.sim.home.set_window(WINDOW, False))
    await home.advance(5 * MIN)
    assert home.at(LIVING) == (19.0, "eco", "mould")
    assert home.sent(LIVING) == [("mode", "off"), ("target", 19.0)]

    home.mark_sent()
    await humidity(home, 40)
    await home.advance(1 * MIN)
    assert home.at(LIVING) == (ECO, "eco", "eco")
    assert home.sent(LIVING) == [("target", ECO)]
