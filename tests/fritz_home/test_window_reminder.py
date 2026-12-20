"""The window-open reminder on the home with FRITZ! thermostats only (concept section 5.10).

The owner's choice: a Shelly BLU Door/Window per bathroom window, which Home Assistant's BTHome
integration shows as a binary sensor of the class ``window``. Its stand-in here is such a binary
sensor that the test sets to ``on``, ``off`` and unavailable: under the guest bathroom's
``windows:``, and as the main bathroom, which has no thermostat, in an entry of ``other_rooms``. A
FRITZ!Smart Control 350 of work package 19 is the second kind of contact, and with ``detection:
true`` the thermostat's own window mode, started through the fake box, the third source. The
notifications go to a stand-in for ``script.cave_notify`` that records them; what the thermostats
receive is what the fake FRITZ!Box received. Every test starts at 10:00 local time.
"""

from __future__ import annotations

from typing import Any, Final

from homeassistant.core import ServiceCall
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from tests.devices.rig import MIN, SEC
from tests.fritz_home.rig import (
    BATHROOM,
    BEDROOM,
    ECO,
    HEATING_WITH_SENSORS,
    HOME_WITH_SENSORS,
    ROOMS,
    FritzHome,
    heating,
)

CONTACT: Final = "binary_sensor.bad_fenster_window"  # the Shelly BLU Door/Window's stand-in
MAIN: Final = "binary_sensor.badezimmer_fenster_window"
SWITCH: Final = "switch.cave_window_reminder"
BEDROOM_CONTACT: Final = "schlafzimmer_fenster"  # the 350's control-API ID
OUTDOOR: Final = "sensor.balkon_temperature"
NOTHING: dict[str, list[tuple[str, object]]] = {room.id: [] for room in ROOMS}
OTHER: Final = {"id": "main_bathroom", "name": "Badezimmer", "windows": [MAIN]}
CLOSE: Final = "Close it once the room is aired."
LAST: Final = "This is the last reminder until it has been closed."


def config(
    reminder: dict[str, Any] | None = None, *, base: dict[str, Any] | None = None, **bathroom: Any
) -> dict[str, Any]:
    """The home's heating.yaml with the reminder, and ``bathroom``'s keys on the guest bathroom."""
    result = base if base is not None else heating()
    result["window_reminder"] = {} if reminder is None else reminder
    for room in result["rooms"]:
        if room["id"] == BATHROOM.id:
            room.update(bathroom)
    return result


class Notified:
    """``script.cave_notify``, recording what the heating sends through it."""

    def __init__(self, home: FritzHome) -> None:
        self.home = home
        self.calls: list[dict[str, Any]] = []

        async def notify(call: ServiceCall) -> None:
            self.calls.append(dict(call.data))

        home.hass.services.async_register("script", "cave_notify", notify)

    def sent(self, room_id: str = BATHROOM.id) -> list[dict[str, Any]]:
        notification_id = f"cave_heating_window_{room_id}"
        return [call for call in self.calls if call["notification_id"] == notification_id]

    def pushed(self, room_id: str = BATHROOM.id) -> list[str]:
        return [call["message"] for call in self.sent(room_id) if call.get("copy", True)]

    def dismissed(self) -> list[str]:
        return [
            data["notification_id"]
            for domain, service, data in self.home.service_calls
            if (domain, service) == ("persistent_notification", "dismiss")
        ]


async def start(
    rig: FritzHome,
    heating_yaml: dict[str, Any],
    *,
    contacts: tuple[str, ...] = (CONTACT,),
    **kw: Any,
) -> Notified:
    """The home with the heating of ``heating_yaml``, its stand-in contacts closed, settled."""
    notified: list[Notified] = []

    async def before(home: FritzHome) -> None:
        assert await async_setup_component(home.hass, "persistent_notification", {})
        notified.append(Notified(home))
        for contact in contacts:
            home.hass.states.async_set(contact, "off", {"device_class": "window"})
        home.hass.states.async_set(OUTDOOR, "3.0", {"unit_of_measurement": "°C"})

    await rig.start_home(config=heating_yaml, before_heating=before, **kw)
    await rig.settle()
    rig.mark_sent()
    return notified[0]


def set_contact(home: FritzHome, entity_id: str, state: str) -> str:
    """The stand-in reports; returns the local time it did, as the texts show it."""
    home.hass.states.async_set(entity_id, state, {"device_class": "window"})
    return dt_util.now().strftime("%H:%M")


def told(name: str, minutes: str, since: str, *, last: bool = False) -> str:
    text = f"{name}: a window has been open for {minutes}, since {since}. {CLOSE}"
    return f"{text} {LAST}" if last else text


async def test_the_bluetooth_contact_reminds_and_pauses_the_room_and_sends_nothing_more(
    home: FritzHome,
) -> None:
    """Three reminders at 20, 50 and 80 minutes through script.cave_notify, removed when the
    window is closed; the window pause switches the FRITZ! thermostat off and back to eco, and the
    reminder adds no command to any thermostat."""
    notified = await start(home, config(windows=[CONTACT]))
    since = set_contact(home, CONTACT, "on")
    await home.advance(19 * MIN)
    assert notified.calls == []
    await home.advance(100 * MIN)
    assert notified.pushed() == [
        told("Bad", "20 minutes", since),
        told("Bad", "50 minutes", since),
        told("Bad", "1 hour and 20 minutes", since, last=True),
    ]
    assert {call["title"] for call in notified.calls} == {"Window open"}
    assert home.state(BATHROOM.window_pause).state == "on"
    assert home.at(BATHROOM)[2] == "window"
    set_contact(home, CONTACT, "off")
    await home.advance(5 * MIN)
    assert notified.dismissed() == ["cave_heating_window_bathroom"]
    assert len(notified.calls) == 3, "the closing is not pushed"
    assert home.sent_everywhere() == {**NOTHING, BATHROOM.id: [("mode", "off"), ("target", ECO)]}


async def test_the_main_bathroom_without_a_thermostat_gets_the_same_and_no_entity(
    home: FritzHome,
) -> None:
    notified = await start(home, config({"other_rooms": [OTHER]}), contacts=(MAIN,))
    assert not [
        entity for entity in home.hass.states.async_entity_ids() if "main_bathroom" in entity
    ]
    assert home.state(SWITCH).attributes["rooms"] == [], "no room of heating.yaml has a source"
    since = set_contact(home, MAIN, "on")
    await home.advance(85 * MIN)
    assert notified.pushed("main_bathroom") == [
        told("Badezimmer", "20 minutes", since),
        told("Badezimmer", "50 minutes", since),
        told("Badezimmer", "1 hour and 20 minutes", since, last=True),
    ]
    set_contact(home, MAIN, "off")
    await home.advance(1 * MIN)
    assert notified.dismissed() == ["cave_heating_window_main_bathroom"]
    assert home.sent_everywhere() == NOTHING


async def test_the_contact_unavailable_for_a_minute_keeps_one_opening(home: FritzHome) -> None:
    notified = await start(home, config(windows=[CONTACT]))
    since = set_contact(home, CONTACT, "on")
    await home.advance(10 * MIN)
    set_contact(home, CONTACT, "unavailable")
    await home.advance(1 * MIN)
    set_contact(home, CONTACT, "on")
    await home.advance(45 * MIN)
    assert notified.pushed() == [told("Bad", "20 minutes", since), told("Bad", "50 minutes", since)]
    assert notified.dismissed() == []


async def test_a_fritz_350_under_windows_gives_the_same(home: FritzHome) -> None:
    """The bedroom's FRITZ!Smart Control 350, polled every 30 seconds."""
    notified = await start(
        home, config(base=heating(HEATING_WITH_SENSORS)), contacts=(), home=HOME_WITH_SENSORS
    )
    assert home.state(SWITCH).attributes["rooms"] == ["living_room", "bedroom"]
    home.sim.home.set_window(BEDROOM_CONTACT, True)
    await home.advance(30 * SEC)
    assert home.state("binary_sensor.schlafzimmer_fenster_alarm").state == "on"
    since = dt_util.as_local(
        home.hass.states.get("binary_sensor.schlafzimmer_fenster_alarm").last_changed  # type: ignore[union-attr]
    ).strftime("%H:%M")
    await home.advance(85 * MIN)
    assert notified.pushed(BEDROOM.id) == [
        told("Schlafzimmer", "20 minutes", since),
        told("Schlafzimmer", "50 minutes", since),
        told("Schlafzimmer", "1 hour and 20 minutes", since, last=True),
    ]
    home.sim.home.set_window(BEDROOM_CONTACT, False)
    await home.advance(1 * MIN)
    assert notified.dismissed() == ["cave_heating_window_bedroom"]


async def test_with_detection_the_thermostats_window_mode_gives_exactly_one_reminder(
    home: FritzHome,
) -> None:
    notified = await start(
        home,
        config({"detection": True}, window_detection=[BATHROOM.open_window_detected]),
        contacts=(),
    )
    await home.device(lambda: home.sim.home.detect_open_window(BATHROOM.device, 15))
    assert home.state(BATHROOM.open_window_detected).state == "on"
    since = dt_util.as_local(home.state(BATHROOM.open_window_detected).last_changed).strftime(
        "%H:%M"
    )
    await home.advance(120 * MIN)
    assert notified.pushed() == [
        f"Bad: the thermostat noticed an open window at {since}, 20 minutes ago. It cannot tell "
        "whether the window has been closed since: if it is still open, close it."
    ]
    assert home.state(BATHROOM.window_pause).state == "off", "the detection pauses nothing"
    assert home.sent_everywhere() == NOTHING


async def test_nothing_when_it_is_20_degrees_outside_or_in_summer(home: FritzHome) -> None:
    notified = await start(
        home, config(windows=[CONTACT], base={**heating(), "outdoor_temperature": OUTDOOR})
    )
    home.hass.states.async_set(OUTDOOR, "20.0", {"unit_of_measurement": "°C"})
    set_contact(home, CONTACT, "on")
    await home.advance(60 * MIN)
    assert notified.calls == []
    await home.home_mode("off")
    home.hass.states.async_set(OUTDOOR, "3.0", {"unit_of_measurement": "°C"})
    await home.advance(60 * MIN)
    assert notified.calls == []
    await home.home_mode("auto")
    await home.advance(1 * MIN)
    assert notified.pushed()[0].endswith(f", and it is 3 °C outside. {CLOSE}")


async def test_the_switch_off_sends_nothing_and_stays_off_after_a_restart(
    home: FritzHome,
) -> None:
    notified = await start(
        home, config({"other_rooms": [OTHER]}, windows=[CONTACT]), contacts=(CONTACT, MAIN)
    )
    assert home.state(SWITCH).attributes["rooms"] == [BATHROOM.id], "of heating.yaml only"
    await home.call("switch", "turn_off", entity_id=SWITCH)
    set_contact(home, CONTACT, "on")
    set_contact(home, MAIN, "on")
    await home.advance(60 * MIN)
    assert notified.calls == []
    await restart(home)
    assert home.state(SWITCH).state == "off"
    await home.advance(30 * MIN)
    assert notified.calls == []


async def restart(home: FritzHome) -> None:
    entry = home.hass.config_entries.async_entries("cave_heating")[0]
    assert await home.hass.config_entries.async_unload(entry.entry_id)
    await home.advance(2 * MIN)
    assert await home.hass.config_entries.async_setup(entry.entry_id)
    await home.hass.async_block_till_done()


async def test_a_restart_in_an_opening_sends_no_reminder_twice_and_shows_the_last_again(
    home: FritzHome,
) -> None:
    notified = await start(home, config(windows=[CONTACT]))
    since = set_contact(home, CONTACT, "on")
    await home.advance(25 * MIN)
    first = told("Bad", "20 minutes", since)
    assert notified.pushed() == [first]
    await restart(home)
    assert notified.sent()[-1] == {
        "title": "Window open",
        "message": first,
        "notification_id": "cave_heating_window_bathroom",
        "copy": False,
        "tag": "cave_heating_window_bathroom",
    }
    assert notified.pushed() == [first]
    await home.advance(25 * MIN)
    assert notified.pushed() == [first, told("Bad", "50 minutes", since)]
