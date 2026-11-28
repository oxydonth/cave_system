"""The notification package (homeassistant/packages/cave_notifications.yaml) on the FRITZ!-only home.

The package finds batteries and silent devices by the entities Home Assistant has, not by a list:
here those are the entities the real FRITZ!SmartHome integration makes for a FRITZ!Smart Thermo
302, ``sensor.<name>_battery`` (a percentage) and ``binary_sensor.<name>_battery`` (the low flag).
The package is loaded as ``tests/packages`` loads it.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from tests.devices.rig import MIN, SEC
from tests.fritz_home.rig import BATHROOM, BEDROOM, FritzHome
from tests.packages.helpers import load_package


def attention(home: FritzHome, what: str) -> dict[str, str]:
    entries: Any = home.state(f"sensor.cave_attention_{what}").attributes.get("entries") or {}
    return dict(entries)


async def started(home: FritzHome) -> Any:
    await home.start_home()
    # The package's time pattern fires at second 0 of a minute; stay clear of it (check_clock).
    home.freezer.tick(timedelta(seconds=30))
    shown = await load_package(home.hass)
    await home.settle()
    return shown


async def test_nothing_needs_attention_while_all_is_well(home: FritzHome) -> None:
    shown = await started(home)
    await home.advance(2 * 60 * MIN)

    for what in ("battery", "unavailable", "windows", "humidity", "problems"):
        assert attention(home, what) == {}, what
    assert shown.titles == []


async def test_a_low_battery_of_a_fritz_thermostat_is_reported(home: FritzHome) -> None:
    shown = await started(home)
    # The percentage is what the package reads. The integration's low-battery flag exists, but
    # Home Assistant registers it disabled (fritzbox/binary_sensor.py, battery_low,
    # entity_registry_enabled_default=False), so it has no state unless the owner enables it.
    battery = f"sensor.{BATHROOM.device}_battery"
    assert home.state(battery).attributes["device_class"] == "battery"
    assert home.hass.states.get(f"binary_sensor.{BATHROOM.device}_battery") is None

    await home.device(lambda: home.sim.home.set_battery(BATHROOM.device, 15, low=True))
    await home.advance(2 * MIN)

    reported = attention(home, "battery")
    assert list(reported) == [battery]
    assert reported[battery] == "Bad Heizung Battery is at 15 %"
    assert any("battery" in title.lower() for title in shown.titles), shown.titles
    assert attention(home, "problems") == {}
    # A fresh battery clears it once the level is above 30 %.
    await home.device(lambda: home.sim.home.set_battery(BATHROOM.device, 100, low=False))
    await home.advance(2 * MIN)
    assert attention(home, "battery") == {}


async def test_a_thermostat_that_stays_unavailable_is_reported(home: FritzHome) -> None:
    shown = await started(home)

    await home.device(lambda: home.sim.home.set_online(BEDROOM.device, False))
    await home.advance(30 * SEC)
    assert home.state(BEDROOM.thermostat).state == "unavailable"
    await home.advance(30 * MIN)
    assert attention(home, "unavailable") == {}  # not yet: after an hour
    await home.advance(35 * MIN)

    (text,) = attention(home, "unavailable").values()
    assert "Schlafzimmer Heizung" in text
    assert "unavailable for more than 60 minutes" in text
    assert attention(home, "problems") != {}  # the room's problem sensor, about the same thermostat
    assert shown.titles != []
