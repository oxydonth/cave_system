"""Holiday mode on the home with FRITZ! thermostats only (concept section 5.11).

What the three FRITZ!Smart Thermo 302 receive is what the fake FRITZ!Box received: the holiday
temperature at the holiday's start, the warm-up's temperature at its start, and the schedule's
again once someone is home. The holiday is set on the dashboard's entities through Home
Assistant's services, as the dashboard sets it; the notification goes to a stand-in for
``script.cave_notify``. The test starts at 10:00 local time, with the schedules off (eco).
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.core import ServiceCall
from homeassistant.util import dt as dt_util

from tests.devices.rig import MIN
from tests.fritz_home.rig import ECO, ROOMS, FritzHome, heating


async def call(home: FritzHome, domain: str, service: str, entity: str, **data: Any) -> None:
    await home.hass.services.async_call(
        domain, service, {"entity_id": entity, **data}, blocking=True
    )
    await home.hass.async_block_till_done()


async def test_a_holiday_holds_every_fritz_thermostat_low_and_warms_up_before_the_return(
    home: FritzHome,
) -> None:
    told: list[dict[str, Any]] = []

    async def before(rig: FritzHome) -> None:
        async def notify(service_call: ServiceCall) -> None:
            told.append(dict(service_call.data))

        rig.hass.services.async_register("script", "cave_notify", notify)

    await home.start_home(config={**heating(), "holiday": {}}, before_heating=before)
    await home.settle()
    assert {home.at(room)[2] for room in ROOMS} == {"eco"}
    home.mark_sent()

    start = dt_util.now() + timedelta(minutes=30)
    end = start + timedelta(hours=8)
    await call(home, "datetime", "set_value", "datetime.cave_holiday_start", datetime=start)
    await call(home, "datetime", "set_value", "datetime.cave_holiday_end", datetime=end)
    await call(home, "switch", "turn_on", "switch.cave_holiday")
    await home.set_presence("not_home")

    await home.advance(35 * MIN)
    assert {room.id: home.at(room) for room in ROOMS} == {
        room.id: (8.0, "away", "holiday") for room in ROOMS
    }
    assert home.sent_everywhere() == {room.id: [("target", 8.0)] for room in ROOMS}
    assert {home.device_target(room) for room in ROOMS} == {8.0}
    home.mark_sent()

    await home.advance(60 * MIN)  # the warm-up from the end less 7 hours
    assert home.sent_everywhere() == {room.id: [("target", 26.0)] for room in ROOMS}
    assert {home.device_target(room) for room in ROOMS} == {26.0}
    assert [note["notification_id"] for note in told] == ["cave_heating_holiday"]
    home.mark_sent()

    await home.set_presence("home")
    await home.advance(5 * MIN)
    assert home.sent_everywhere() == {room.id: [("target", ECO)] for room in ROOMS}
    assert home.state("switch.cave_holiday").state == "off"
    assert len(told) == 1
