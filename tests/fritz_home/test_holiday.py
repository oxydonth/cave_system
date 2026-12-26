"""Holiday mode on the home with FRITZ! thermostats only (concept section 5.11).

What the three FRITZ!Smart Thermo 302 receive is what the fake FRITZ!Box received: the holiday
temperature at the holiday's start, each room's comfort temperature at the warm-up's start, and
the schedule's again once someone is home. The holiday is set on the dashboard's entities through
Home Assistant's services, as the dashboard sets it; the notification goes to a stand-in for
``script.cave_notify``. The test starts at 10:00 local time, with the schedules off (eco).
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import yaml
from homeassistant.core import ServiceCall
from homeassistant.util import dt as dt_util

from tests.devices.rig import MIN
from tests.fritz_home.preheat_rig import (
    learnt,
    local,
    seeded,
    sensor,
    still_home,
    until,
    with_preheat,
)
from tests.fritz_home.rig import (
    BATHROOM,
    BEDROOM,
    COMFORT,
    ECO,
    LIVING,
    ROOMS,
    FritzHome,
    heating,
)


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

    config = {**heating(), "holiday": {}}
    next(room for room in config["rooms"] if room["id"] == BEDROOM.id)["comfort_temperature"] = 18.5
    comfort = {LIVING: COMFORT, BEDROOM: 18.5, BATHROOM: COMFORT}
    await home.start_home(config=config, before_heating=before)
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
    assert {room: home.at(room) for room in ROOMS} == {
        room: (comfort[room], "comfort", "warmup") for room in ROOMS
    }
    assert home.sent_everywhere() == {room.id: [("target", comfort[room])] for room in ROOMS}
    assert {room: home.device_target(room) for room in ROOMS} == comfort
    assert [note["notification_id"] for note in told] == ["cave_heating_holiday"]
    home.mark_sent()

    await home.set_presence("home")
    await home.advance(5 * MIN)
    assert home.sent_everywhere() == {room.id: [("target", ECO)] for room in ROOMS}
    assert home.state("switch.cave_holiday").state == "off"
    assert len(told) == 1


async def test_cold_rooms_that_have_learnt_begin_the_warmup_before_its_lead(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    """The living room is at 12 °C and has learnt 60 minutes per kelvin on its thermostat's
    reading, which counts here also without ``preheat: true`` and with the pre-heat switched off:
    8.8 K, the dead time and the margin are 9 h 15 min. The other rooms have learnt nothing."""
    cold = still_home(tmp_path)
    raw = yaml.safe_load(cold.read_text(encoding="utf-8"))
    for room in raw["rooms"]:
        room["temperature"] = 12.0
    cold.write_text(yaml.safe_dump(raw), encoding="utf-8")
    await home.start_home(
        home=cold,
        config={**with_preheat(), "holiday": {}},
        before_heating=seeded(
            hass_storage, {LIVING: learnt(LIVING, rates=[60.0] * 8)}, switch=False
        ),
    )
    await home.settle()
    start = dt_util.now() + timedelta(minutes=10)
    end = start + timedelta(hours=11)
    await call(home, "datetime", "set_value", "datetime.cave_holiday_start", datetime=start)
    await call(home, "datetime", "set_value", "datetime.cave_holiday_end", datetime=end)
    await call(home, "switch", "turn_on", "switch.cave_holiday")
    await home.set_presence("not_home")
    begins = end - timedelta(hours=9, minutes=15)
    await until(home, begins - timedelta(minutes=1))
    assert {home.at(room) for room in ROOMS} == {(8.0, "away", "holiday")}
    await until(home, begins + timedelta(seconds=5))
    assert {home.at(room) for room in ROOMS} == {(COMFORT, "comfort", "warmup")}
    await home.advance(5 * MIN)
    assert {home.device_target(room) for room in ROOMS} == {COMFORT}


async def test_a_holiday_holds_the_pre_heat_back_as_away_does(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    """The living room has learnt and would start its pre-heat at 06:59 for its comfort period at
    08:00 (``test_preheat.py``). With someone home but a holiday in effect the pre-heat waits,
    "away", and the room stays at the holiday temperature (concept section 5.11)."""
    await home.start_home(
        home=still_home(tmp_path),
        config={**with_preheat(living_room={"preheat": True}), "holiday": {}},
        before_heating=seeded(hass_storage, {LIVING: learnt(LIVING)}),
        at=(6, 0),
    )
    await home.settle()
    home.mark_sent()
    start = dt_util.now() + timedelta(minutes=10)
    end = start + timedelta(days=2)
    await call(home, "datetime", "set_value", "datetime.cave_holiday_start", datetime=start)
    await call(home, "datetime", "set_value", "datetime.cave_holiday_end", datetime=end)
    await call(home, "switch", "turn_on", "switch.cave_holiday")

    await until(home, local(7, 59) + timedelta(seconds=55))
    assert home.at(LIVING) == (8.0, "away", "holiday")
    assert home.sent(LIVING) == [("target", 8.0)]
    shown = home.state(sensor(LIVING))
    assert shown.state == "waiting"
    assert shown.attributes["because"] == "away"
