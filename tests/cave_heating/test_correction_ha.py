"""The room-sensor correction of concept section 5.13 in Home Assistant, with fake thermostats:
what is sent, what the room shows, a change at the dial, a stale sensor, a restart, the holds,
and a home that does not ask for it."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant

from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room

SEC = timedelta(seconds=1)
MIN = timedelta(minutes=1)
STEP = timedelta(minutes=15)
LIVING = "climate.cave_living_room"
TRV = "climate.wohnzimmer_heizung"
SENSOR = "sensor.wohnzimmer_temperature"


def targets(trv: FakeThermostat) -> list[float]:
    """Every target the thermostat was sent, in order."""
    return [data["temperature"] for _name, data in trv.commands if "temperature" in data]


def living(**fields: Any) -> dict[str, Any]:
    """The living room with one thermostat, its room sensor and ``fields``."""
    return room("living_room", TRV, temperature_sensor=SENSOR, **fields)


async def begin(
    home: FakeHome, freezer: FrozenDateTimeFactory, reading: float = 19.0, **fields: Any
) -> FakeThermostat:
    """The thermostat at the comfort temperature, the room sensor at ``reading``, the heating
    started with the correction (unless ``fields`` say otherwise)."""
    trv = await home.thermostat(TRV, target=21.0, current=22.0, min_temp=8.0, max_temp=28.0)
    home.set(SENSOR, str(reading), unit_of_measurement="°C")
    await home.start(config(living(**({"sensor_correction": True} | fields))))
    await home.advance(freezer, 3 * SEC)
    return trv


async def steps(
    home: FakeHome, freezer: FrozenDateTimeFactory, count: int, reading: float = 19.0
) -> None:
    """``count`` intervals, the room sensor reporting ``reading`` each minute."""
    for _ in range(count * 15):
        home.set(SENSOR, str(reading), unit_of_measurement="°C")
        await home.advance(freezer, MIN)


def attributes(home: FakeHome) -> dict[str, Any]:
    return dict(home.state(LIVING).attributes)


async def test_a_home_that_does_not_ask_for_it_sends_the_room_target(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer, sensor_correction=False)
    await steps(home, freezer, 8)
    assert targets(trv) == []
    assert trv.state == "heat"
    assert "sensor_correction" not in attributes(home)
    assert "sensor_correction_state" not in attributes(home)
    stored = home.runtime()._serialize()["rooms"]["living_room"]
    assert "sensor_correction" not in stored


async def test_a_cold_room_gets_a_higher_target_sent_and_shows_its_own(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    assert targets(trv) == []
    assert attributes(home)["sensor_correction"] == 0.0
    await steps(home, freezer, 4)
    assert targets(trv) == [21.5, 22.0, 22.5, 23.0]
    shown = attributes(home)
    # The room's own target is what the entity shows and the costs count.
    assert shown["temperature"] == 21.0
    assert shown["reason"] == "comfort"
    assert shown["override_until"] is None
    assert shown["sensor_correction"] == 2.0
    assert shown["sensor_correction_state"] == "active"
    assert home.state("binary_sensor.cave_living_room_problem").state == "off"
    room_diagnostics = home.runtime().diagnostics()["rooms"]["living_room"]
    assert room_diagnostics["sensor_correction"]["applied"] == 2.0
    assert room_diagnostics["sensor_correction"]["offset"] == 2.0
    # Up to its maximum, and no further.
    await steps(home, freezer, 4)
    assert targets(trv)[-1] == 24.0
    assert attributes(home)["sensor_correction"] == 3.0


async def test_the_maximum_is_the_rooms_key(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer, reading=17.0, sensor_correction_max=1.0)
    await steps(home, freezer, 4, reading=17.0)
    assert targets(trv) == [21.5, 22.0]


async def test_the_corrected_target_reported_back_is_never_a_hand_change(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """A slow thermostat reports each corrected target minutes later: no override arises, and
    no command is sent twice."""
    trv = await begin(home, freezer)
    trv.delay = timedelta(minutes=4)
    await steps(home, freezer, 3)
    await home.advance(freezer, 5 * MIN)
    assert targets(trv) == [21.5, 22.0, 22.5]
    assert trv.target_temperature == 22.5
    assert attributes(home)["reason"] == "comfort"
    assert attributes(home)["override_until"] is None


async def test_a_turned_dial_wins_and_the_correction_starts_again_after_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 3)
    assert targets(trv)[-1] == 22.5
    sent = len(trv.commands)
    trv.turn_dial(22.0)
    await home.advance(freezer, MIN)
    shown = attributes(home)
    assert shown["reason"] == "override"
    assert shown["temperature"] == 22.0
    assert shown["sensor_correction"] == 0.0
    assert shown["sensor_correction_state"] == "hand"
    # The thermostat keeps what was set at it, for as long as the override lasts.
    await steps(home, freezer, 4)
    assert len(trv.commands) == sent
    assert trv.target_temperature == 22.0
    assert home.runtime().rooms["living_room"].correction.offset == 0.0
    # The override ends: the room's target again, and the correction from zero.
    await hass.services.async_call(DOMAIN, "resume_schedule", {"entity_id": LIVING}, blocking=True)
    await home.advance(freezer, 3 * SEC)
    assert targets(trv)[sent:] == [21.0]
    await steps(home, freezer, 2)
    assert targets(trv)[sent:] == [21.0, 21.5, 22.0]


async def test_a_temperature_set_in_the_app_keeps_the_correction(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 2)
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": LIVING, "temperature": 22.0}, blocking=True
    )
    await home.advance(freezer, 3 * SEC)
    assert targets(trv)[-1] == 23.0
    assert attributes(home)["sensor_correction_state"] in ("active", "holding")


async def test_a_stale_room_sensor_drops_it_at_once(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 4)
    assert targets(trv)[-1] == 23.0
    # Silent from now: still fresh (and still cold) for three hours, then stale, and the room's
    # target is sent at once.
    await home.advance(freezer, timedelta(hours=3) - MIN)
    assert targets(trv)[-1] == 24.0
    await home.advance(freezer, 2 * MIN)
    assert targets(trv)[-1] == 21.0
    assert attributes(home)["sensor_correction"] == 0.0
    assert attributes(home)["sensor_correction_state"] == "no_sensor"
    # Back: it starts again from zero.
    await steps(home, freezer, 2)
    assert targets(trv)[-2:] == [21.0, 21.5]


async def test_an_unavailable_room_sensor_drops_it_at_once(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 2)
    home.set(SENSOR, "unavailable")
    await home.settle()
    await home.advance(freezer, 3 * SEC)
    assert targets(trv)[-1] == 21.0
    assert attributes(home)["sensor_correction_state"] == "no_sensor"


async def test_a_restart_keeps_it(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 4)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    stored = hass_storage[STORAGE_KEY]["data"]["rooms"]["living_room"]["sensor_correction"]
    assert stored["offset"] == 2.0
    sent = len(trv.commands)
    # The room sensor has not reported yet after the restart.
    home.set(SENSOR, "unknown")
    await home.advance(freezer, 2 * MIN)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.advance(freezer, MIN)
    assert len(trv.commands) == sent
    assert attributes(home)["sensor_correction"] == 2.0
    assert attributes(home)["sensor_correction_state"] == "holding"
    await steps(home, freezer, 2)
    assert targets(trv)[sent:] == [23.5]


async def test_a_restart_after_a_long_time_starts_from_zero(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 4)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(timedelta(hours=4))
    home.set(SENSOR, "19.0", unit_of_measurement="°C")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.advance(freezer, 3 * SEC)
    assert targets(trv)[-1] == 21.0
    assert attributes(home)["sensor_correction"] == 0.0


async def test_radiators_off_and_a_hold_keep_it_as_it_is(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 2)
    assert targets(trv)[-1] == 22.0
    await hass.services.async_call(
        "climate", "set_hvac_mode", {"entity_id": LIVING, "hvac_mode": "off"}, blocking=True
    )
    await steps(home, freezer, 4, reading=16.0)
    assert attributes(home)["sensor_correction_state"] == "holding"
    assert home.runtime().rooms["living_room"].correction.offset == 1.0
    await hass.services.async_call(
        "climate", "set_hvac_mode", {"entity_id": LIVING, "hvac_mode": "heat"}, blocking=True
    )
    await home.advance(freezer, 3 * SEC)
    assert trv.commands[-1] == ("set_temperature", {"temperature": 22.0, "hvac_mode": "heat"})
    await hass.services.async_call(
        DOMAIN, "hold", {"entity_id": TRV, "duration": "01:00:00"}, blocking=True
    )
    await steps(home, freezer, 3)
    assert home.runtime().rooms["living_room"].correction.offset == 1.0
    assert home.runtime().diagnostics()["rooms"]["living_room"]["sensor_correction"]["holding"] == (
        "thermostats"
    )


async def test_a_boost_and_away_keep_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 2)
    await hass.services.async_call(DOMAIN, "boost", {"entity_id": LIVING}, blocking=True)
    await home.advance(freezer, 3 * SEC)
    assert targets(trv)[-1] == 26.0
    await steps(home, freezer, 1)
    assert home.runtime().rooms["living_room"].correction.offset == 1.0
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.cave_home_mode", "option": "away"},
        blocking=True,
    )
    await steps(home, freezer, 3, reading=21.0)
    assert home.runtime().rooms["living_room"].correction.offset == 1.0
    assert targets(trv)[-1] == 17.0


async def test_a_reload_that_turns_it_off_sends_the_room_target(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await begin(home, freezer)
    await steps(home, freezer, 2)
    await home.reload(config(living()))
    await home.advance(freezer, 3 * SEC)
    assert targets(trv)[-1] == 21.0
    assert "sensor_correction" not in attributes(home)
