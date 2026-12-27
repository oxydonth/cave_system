"""The room-sensor correction (concept section 5.13) against the fake FRITZ!Box, with Home
Assistant's real FRITZ!SmartHome integration.

The living room of ``home_with_sensors.yaml`` without the box's automatic offset: its FRITZ!Smart
Thermo 302 regulates on its own sensor, which the simulator's room model puts next to the
radiator, so that it reads up to 2 K above the room while the valve is open
(``cave_sim.room.RADIATOR_BIAS``). Its FRITZ!Smart Control 440 stands in for a room sensor the box
cannot use, such as a Bluetooth one: Home Assistant reads it, the box does not regulate on it.
The room has no schedule, so its target is the comfort temperature all day. Every test starts at
10:00 local time with the room at 19 °C and 5 °C outside.
"""

from __future__ import annotations

from datetime import timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any, Final

import pytest
import yaml
from homeassistant.util import dt as dt_util

from tests.devices.rig import HOUR, MIN
from tests.fritz_home.rig import (
    AWAY,
    COMFORT,
    HEATING_WITH_SENSORS,
    HOME_WITH_SENSORS,
    LIVING,
    FritzHome,
    description,
    heating,
)

SENSOR: Final = "sensor.wohnzimmer_temperature"
LIVING_SENSOR: Final = "wohnzimmer"  # the 440's control-API ID
TOLERANCE: Final = 0.3  # K: the acceptance of work package 13


def no_box_offset(tmp_path: Path, **living: float) -> Path:
    """The home with sensors, but the living room's thermostat not linked to the 440 and with
    no bias of its own besides the radiator's warmth; ``living`` are fields of the living room."""
    raw = description(HOME_WITH_SENSORS)
    for room in raw["rooms"]:
        if room["id"] == LIVING.id:
            room.update(living)
        for device in room["devices"]:
            if device["name"] == "Wohnzimmer Heizung":
                device.pop("external_sensor", None)
                device.pop("sensor_bias", None)
    written = tmp_path / "home_without_box_offset.yaml"
    written.write_text(yaml.safe_dump(raw), encoding="utf-8")
    return written


def living_heating(**fields: Any) -> dict[str, Any]:
    """The pairing guide's heating with sensors; the living room without a schedule and with
    ``fields``."""
    config = heating(HEATING_WITH_SENSORS)
    for entry in config["rooms"]:
        if entry["id"] == LIVING.id:
            entry.pop("schedule", None)
            entry.update(fields)
    return config


def room_temperature(home: FritzHome) -> float:
    """What the 440 shows in Home Assistant."""
    return float(home.state(SENSOR).state)


def targets(home: FritzHome) -> list[float]:
    """The targets the box received for the living room's thermostat since the last mark."""
    return [float(value) for kind, value in home.sent(LIVING) if kind == "target"]  # type: ignore[arg-type]


async def start(home: FritzHome, tmp_path: Path, **fields: Any) -> None:
    await home.start_home(home=no_box_offset(tmp_path), config=living_heating(**fields))
    await home.settle()


async def readings(home: FritzHome, hours: float) -> list[float]:
    """The room's temperature each ten minutes for ``hours``."""
    seen = []
    for _ in range(round(hours * 6)):
        await home.advance(10 * MIN)
        seen.append(room_temperature(home))
    return seen


async def test_without_the_correction_the_room_misses_its_target(
    home: FritzHome, tmp_path: Path
) -> None:
    """The thermostat is satisfied by its own reading next to the warm radiator: the room settles
    about 2 K below its target, and the thermostat is sent the comfort temperature once."""
    await start(home, tmp_path)
    assert targets(home) == [COMFORT]
    seen = await readings(home, 8)
    assert max(seen[-12:]) < COMFORT - 1.5
    assert targets(home) == [COMFORT]
    assert "sensor_correction" not in home.state(LIVING.climate).attributes


async def test_with_the_correction_the_room_reaches_its_target(
    home: FritzHome, tmp_path: Path
) -> None:
    """Within eight hours the room is at its target within 0.3 K on the room sensor, and stays
    there for the next two hours. The box is sent the correction in half degrees, at most one
    step of 0.5 K a quarter of an hour, never more than 3 K above the target; the room shows its
    own target throughout, nothing is taken for a change by hand, and no problem arises."""
    await start(home, tmp_path, sensor_correction=True)
    seen = await readings(home, 8)
    assert abs(seen[-1] - COMFORT) <= TOLERANCE
    seen = await readings(home, 2)
    assert all(abs(value - COMFORT) <= TOLERANCE for value in seen), seen
    sent = targets(home)
    assert sent[0] == COMFORT
    assert all(value - COMFORT <= 3.0 for value in sent)
    assert all(value * 2 == int(value * 2) for value in sent)
    assert all(abs(later - earlier) <= 0.5 for earlier, later in pairwise(sent))
    assert len(sent) <= 1 + 10 * 4, "at most one command an interval"
    attributes = home.state(LIVING.climate).attributes
    assert home.at(LIVING) == (COMFORT, "comfort", "comfort")
    assert attributes["override_until"] is None
    assert attributes["sensor_correction"] == home.device_target(LIVING) - COMFORT
    assert attributes["sensor_correction"] > 1.0
    assert home.problem_of(LIVING) == ("off", [])


async def test_away_the_room_cools_to_the_away_temperature_and_warms_up_as_fast_as_before(
    home: FritzHome, tmp_path: Path
) -> None:
    """Six hours at comfort teach the correction, which would open the valve about that much above
    the away temperature. The room cools to the away temperature within 0.5 K and stays there, and
    the return sends at once what was sent before."""
    await start(home, tmp_path, sensor_correction=True)
    await readings(home, 6)
    learnt = home.device_target(LIVING)
    assert learnt - COMFORT >= 1.5
    await home.home_mode("away")
    seen = await readings(home, 20)
    assert min(seen) >= AWAY - 0.5, seen
    assert max(seen[-24:]) <= AWAY + 0.5, seen
    await home.home_mode("auto")
    await home.settle()
    assert home.device_target(LIVING) == learnt
    assert home.problem_of(LIVING) == ("off", [])


async def test_a_long_warmup_overshoots_no_more_than_a_return_does(
    home: FritzHome, tmp_path: Path
) -> None:
    """The same room, as cold after 12 hours set back, warms up for 12 hours: first after being
    away, then in a holiday's warm-up. The correction moves in both; the warm-up neither warms the
    room further above its comfort temperature nor sends its thermostat more."""
    config = {**living_heating(sensor_correction=True), "holiday": {}}
    await home.start_home(home=no_box_offset(tmp_path), config=config)
    await home.settle()
    services = home.hass.services
    number = {"entity_id": "number.cave_holiday_temperature", "value": AWAY}
    await services.async_call("number", "set_value", number, blocking=True)
    number = {"entity_id": "number.cave_holiday_warmup_lead", "value": 12}
    await services.async_call("number", "set_value", number, blocking=True)
    await readings(home, 6)

    await home.home_mode("away")
    await readings(home, 12)
    home.mark_sent()
    await home.home_mode("auto")
    ordinary, ordinary_sent = await readings(home, 12), targets(home)

    end = dt_util.now() + timedelta(hours=12 + 12)
    for key, moment in (("start", dt_util.now()), ("end", end)):
        data = {"entity_id": f"datetime.cave_holiday_{key}", "datetime": moment}
        await services.async_call("datetime", "set_value", data, blocking=True)
    switch = {"entity_id": "switch.cave_holiday"}
    await home.set_presence("not_home")
    await services.async_call("switch", "turn_on", switch, blocking=True)
    await readings(home, 11.5)
    home.mark_sent()
    warmup, warmup_sent = await readings(home, 12.5), targets(home)

    assert home.at(LIVING) == (COMFORT, "comfort", "warmup")
    assert max(warmup) <= max(ordinary) + 0.1
    assert max(warmup_sent) <= max(ordinary_sent)


async def test_a_turned_dial_counts_from_what_it_showed_and_the_room_sensor_gone_drops_it(
    home: FritzHome, tmp_path: Path
) -> None:
    """Turned 2 K down, the thermostat asks for a room 2 K cooler, whatever the correction had
    added, and keeps what was set at it: the correction goes on. After the override the room's
    target applies again; with the 440 gone, the box is sent it without the correction 30 minutes
    after its last reading."""
    await start(home, tmp_path, sensor_correction=True)
    await readings(home, 3)
    corrected = home.device_target(LIVING)
    assert isinstance(corrected, float)
    assert corrected > COMFORT
    home.mark_sent()
    await home.turn_dial(LIVING, corrected - 2)
    await home.advance(2 * MIN)
    assert home.at(LIVING) == (COMFORT - 2, "none", "override")
    shown = home.state(LIVING.climate).attributes
    assert shown["sensor_correction"] == corrected - COMFORT
    assert targets(home) == []
    assert home.device_target(LIVING) == corrected - 2

    await home.hass.services.async_call(
        "button", "press", {"entity_id": f"button.cave_{LIVING.id}_resume_schedule"}, blocking=True
    )
    await home.advance(5 * MIN)
    assert targets(home) == [corrected]
    assert home.at(LIVING) == (COMFORT, "comfort", "comfort")
    await readings(home, 1)

    home.mark_sent()
    await home.device(lambda: home.sim.home.set_online(LIVING_SENSOR, False))
    await home.advance(2 * MIN)
    # Unavailable: kept until 30 minutes after it last reported, then the room's target.
    assert targets(home) == []
    assert home.state(LIVING.climate).attributes["sensor_correction_state"] == "holding"
    await home.advance(30 * MIN)
    assert targets(home) == [COMFORT]
    assert home.state(LIVING.climate).attributes["sensor_correction_state"] == "no_sensor"
    await home.advance(1 * HOUR)
    assert targets(home) == [COMFORT]
    assert home.problem_of(LIVING) == ("off", [])


@pytest.mark.parametrize("full", [True, False])
async def test_a_room_whose_thermostat_reads_high_warms_up_with_the_full_target(
    home: FritzHome, tmp_path: Path, full: bool
) -> None:
    """Work package 108, through the real integration: beside a radiator that makes its
    thermostat read up to 7 K too much, a room that has cooled down is sent 26 °C at once, and
    then what the correction found; it is within half a kelvin of its target an hour earlier than
    without the key. The first eight hours, in which the correction learns, are the same with it
    and without it."""
    config = living_heating(sensor_correction=True, sensor_correction_max=5, full_warmup=full)
    warm = {"radiator_bias": 7.0, "heating_per_hour": 4.0}
    await home.start_home(home=no_box_offset(tmp_path, **warm), config=config)
    await home.settle()
    await readings(home, 8)
    assert targets(home) == [21.0, 21.5, 22.0, 22.5, 23.0, 23.5, 24.0, 24.5, 25.0, 24.5, 24.0]
    await home.home_mode("away")
    await readings(home, 12)
    home.mark_sent()
    await home.home_mode("auto")
    await home.settle()
    state = home.state(LIVING.climate).attributes["sensor_correction_state"]
    assert state == ("full" if full else "active")
    assert home.at(LIVING) == (COMFORT, "comfort", "comfort")
    seen = await readings(home, 6)
    warm_after = 10 * next(i for i, value in enumerate(seen, 1) if value >= COMFORT - 0.5)
    sent = targets(home)
    if full:
        assert warm_after <= 130
        assert sent == [26.0, 24.0, 24.5]
        assert max(seen) <= COMFORT + TOLERANCE
    else:
        assert warm_after >= 190
        assert sent == [24.0, 24.5, 25.0, 24.5]
    assert abs(seen[-1] - COMFORT) <= TOLERANCE + 0.05
    assert home.state(LIVING.climate).attributes["override_until"] is None
    assert home.problem_of(LIVING) == ("off", [])
