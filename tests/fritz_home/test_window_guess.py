"""The open window guessed from the room sensor on the home with FRITZ! thermostats only (concept
section 5.10, W13 to W20; work package 56, acceptance in Home Assistant).

The owner's room sensors are Bluetooth thermometers with humidity (work package 36). Their
stand-ins here are two sensors per room that the test sets: in the guest bathroom, which has a
FRITZ!Smart Thermo 302 and no contact, and in the main bathroom, a room of ``watched_rooms``
without a thermostat; the hallway, watched too, is left out with ``window_reminder: false`` as the
owner decided. The room's dew point is moved through its humidity at 20 °C: from 50 % (9.3 °C) to
44 % (7.4 °C) is a fall of 1.9 K, back to 46 % (8.0 °C) a rise of 0.7 K. The notifications go to a
stand-in for ``script.cave_notify`` that records them; what the thermostats receive is what the
fake FRITZ!Box received. Every test starts at 10:00 local time.
"""

from __future__ import annotations

from typing import Any, Final

import pytest
from homeassistant.core import ServiceCall
from homeassistant.setup import async_setup_component

from tests.devices.rig import MIN
from tests.fritz_home.rig import BATHROOM, ROOMS, FritzHome, heating

SWITCH: Final = "switch.cave_window_reminder"
OUTDOOR: Final = "sensor.balkon_temperature"
NOTHING: dict[str, list[tuple[str, object]]] = {room.id: [] for room in ROOMS}
SENSORS: Final = {
    "bathroom": ("sensor.bad_temperature", "sensor.bad_humidity"),
    "main_bathroom": ("sensor.badezimmer_temperature", "sensor.badezimmer_humidity"),
    "hallway": ("sensor.flur_temperature", "sensor.flur_humidity"),
}
ASK: Final = (
    "This is a guess from the room sensor: if a window is open, close it once the room is aired."
)


def config(reminder: dict[str, Any] | None = None, **top: Any) -> dict[str, Any]:
    """The home's heating.yaml with the guest bathroom's room sensor, the two watched rooms and
    the reminder with ``guess: true``."""
    result = heating()
    temperature, humidity = SENSORS["bathroom"]
    for room in result["rooms"]:
        if room["id"] == BATHROOM.id:
            room.update(temperature_sensor=temperature, humidity_sensor=humidity)
    result["window_reminder"] = {"guess": True} if reminder is None else reminder
    result["watched_rooms"] = [
        {
            "id": "main_bathroom",
            "name": "Badezimmer",
            "temperature_sensor": SENSORS["main_bathroom"][0],
            "humidity_sensor": SENSORS["main_bathroom"][1],
        },
        {
            "id": "hallway",
            "name": "Flur",
            "temperature_sensor": SENSORS["hallway"][0],
            "humidity_sensor": SENSORS["hallway"][1],
            "window_reminder": False,
        },
    ]
    result.update(top)
    return result


class Notified:
    """``script.cave_notify``, recording what the heating sends through it."""

    def __init__(self, home: FritzHome) -> None:
        self.home = home
        self.calls: list[dict[str, Any]] = []

        async def notify(call: ServiceCall) -> None:
            self.calls.append(dict(call.data))

        home.hass.services.async_register("script", "cave_notify", notify)

    def pushed(self, room_id: str = BATHROOM.id) -> list[str]:
        notification_id = f"cave_heating_window_{room_id}"
        return [
            call["message"]
            for call in self.calls
            if call["notification_id"] == notification_id and call.get("copy", True)
        ]

    def dismissed(self) -> list[str]:
        return [
            data["notification_id"]
            for domain, service, data in self.home.service_calls
            if (domain, service) == ("persistent_notification", "dismiss")
        ]


def air(home: FritzHome, room_id: str, humidity: float, temperature: float = 20.0) -> None:
    """The room sensor's stand-ins report."""
    temperature_sensor, humidity_sensor = SENSORS[room_id]
    home.hass.states.async_set(
        temperature_sensor, str(temperature), {"unit_of_measurement": "°C"}, force_update=True
    )
    home.hass.states.async_set(
        humidity_sensor, str(humidity), {"unit_of_measurement": "%"}, force_update=True
    )


async def start(rig: FritzHome, heating_yaml: dict[str, Any]) -> Notified:
    """The home with the heating of ``heating_yaml``, every room's air at 50 %, settled."""
    notified: list[Notified] = []

    async def before(home: FritzHome) -> None:
        assert await async_setup_component(home.hass, "persistent_notification", {})
        notified.append(Notified(home))
        for room_id in SENSORS:
            air(home, room_id, 50.0)
        home.hass.states.async_set(OUTDOOR, "3.0", {"unit_of_measurement": "°C"})

    await rig.start_home(config=heating_yaml, before_heating=before)
    await rig.settle()
    rig.mark_sent()
    return notified[0]


async def steady(home: FritzHome, minutes: int, **humidity: float) -> None:
    """The air stays as it is, at 50 % unless ``humidity`` names the room; the sensors report
    every 10 minutes, as a Bluetooth sensor does."""
    for _ in range(minutes // 10):
        for room_id in SENSORS:
            air(home, room_id, humidity.get(room_id, 50.0))
        await home.advance(10 * MIN)


async def test_a_fall_of_the_dew_point_notifies_once_and_its_rise_removes_it_with_no_command(
    home: FritzHome,
) -> None:
    """The guest bathroom: one notification with the guess's text through script.cave_notify, no
    command to its FRITZ! thermostat, no window pause; the rise ends it and removes the
    notification. The hallway, left out, says nothing though its air falls too."""
    notified = await start(home, config({"guess": True}, outdoor_temperature=OUTDOOR))
    assert home.state(SWITCH).attributes["rooms"] == [], "a guessed room is not added"
    await steady(home, 30)
    air(home, "bathroom", 44.0)
    air(home, "hallway", 44.0)
    await home.advance(2 * MIN)
    assert notified.calls == [], "the median holds the level for 2.5 minutes"
    await home.advance(2 * MIN)
    assert len(notified.calls) == 1
    (call,) = notified.calls
    assert call["title"] == "Window may be open"
    assert call["notification_id"] == "cave_heating_window_bathroom"
    assert "actions" not in call, "no buttons"
    # The level was last held at the evaluation a minute before the median fell.
    assert call["message"] == (
        "Bad: the air in the room has become drier, its dew point 1.9 K lower than 1 minute ago, "
        f"as when a window is open, and it is 3 °C outside. {ASK}"
    )
    assert home.state(BATHROOM.window_pause).state == "off"
    assert home.at(BATHROOM)[2] == "eco"
    await steady(home, 30, bathroom=44.0, hallway=44.0)
    assert len(notified.calls) == 1, "once per opening"
    air(home, "bathroom", 46.0)
    await home.advance(5 * MIN)
    assert notified.dismissed() == ["cave_heating_window_bathroom"]
    assert len(notified.calls) == 1, "the closing is not pushed"
    assert home.sent_everywhere() == NOTHING
    assert home.state(SWITCH).attributes["rooms"] == []


async def test_a_watched_room_without_a_thermostat_gets_the_same(home: FritzHome) -> None:
    notified = await start(home, config())
    await steady(home, 30)
    air(home, "main_bathroom", 44.0)
    await home.advance(5 * MIN)
    assert notified.pushed("main_bathroom") == [
        "Badezimmer: the air in the room has become drier, its dew point 1.9 K lower than 1 "
        f"minute ago, as when a window is open. {ASK}"  # no outdoor temperature configured
    ]
    air(home, "main_bathroom", 46.0)
    await home.advance(5 * MIN)
    assert notified.dismissed() == ["cave_heating_window_main_bathroom"]
    assert home.sent_everywhere() == NOTHING


async def test_nothing_at_20_degrees_outside_or_with_the_switch_off(home: FritzHome) -> None:
    notified = await start(home, config(outdoor_temperature=OUTDOOR))
    home.hass.states.async_set(OUTDOOR, "20.0", {"unit_of_measurement": "°C"})
    await steady(home, 30)
    air(home, "bathroom", 44.0)
    air(home, "main_bathroom", 44.0)
    await steady(home, 60, bathroom=44.0, main_bathroom=44.0)
    assert notified.calls == []
    # Back to cold: the openings guessed meanwhile send nothing later either.
    home.hass.states.async_set(OUTDOOR, "3.0", {"unit_of_measurement": "°C"})
    await steady(home, 20, bathroom=44.0, main_bathroom=44.0)
    assert notified.calls == []
    await steady(home, 30)  # closed: the rise ends both
    await home.call("switch", "turn_off", entity_id=SWITCH)
    air(home, "bathroom", 44.0)
    air(home, "main_bathroom", 44.0)
    await steady(home, 60, bathroom=44.0, main_bathroom=44.0)
    assert notified.calls == []
    assert notified.dismissed() == [], "nothing was shown"
    assert home.sent_everywhere() == NOTHING


async def test_nothing_while_the_home_mode_is_off_and_nothing_later(home: FritzHome) -> None:
    notified = await start(home, config())
    await steady(home, 30)
    await home.home_mode("off")
    air(home, "bathroom", 44.0)
    air(home, "main_bathroom", 44.0)
    await steady(home, 20, bathroom=44.0, main_bathroom=44.0)
    await home.home_mode("auto")
    await steady(home, 30, bathroom=44.0, main_bathroom=44.0)
    assert notified.calls == []


@pytest.mark.parametrize("reminder", [{}, {"guess": False}], ids=["no key", "guess false"])
async def test_without_guess_the_same_air_says_nothing(
    home: FritzHome, reminder: dict[str, Any]
) -> None:
    """A home without the key, and one with ``guess: false``: no notification, and no guess."""
    notified = await start(home, config(reminder))
    await steady(home, 30)
    air(home, "bathroom", 44.0)
    air(home, "main_bathroom", 44.0)
    await steady(home, 30, bathroom=44.0, main_bathroom=44.0)
    assert notified.calls == []
    entry = home.hass.config_entries.async_entries("cave_heating")[0]
    assert entry.runtime_data.window_guess is None
