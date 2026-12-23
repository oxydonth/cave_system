"""Work package 48: every temperature set in cave_heating is one the room's thermostats accept.

The ranges and steps come from what the fake thermostats report (``min_temp``, ``max_temp``,
``target_temp_step`` or, without one, the precision), as they come from a FRITZ! thermostat
(8 to 28 °C, no step, half degrees) or a Zigbee one. Commands reach the fakes through Home
Assistant's real ``climate`` and ``number`` services.
"""

from __future__ import annotations

import json
import logging
import math
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError

from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from custom_components.cave_heating.diagnostics import async_get_config_entry_diagnostics
from custom_components.cave_heating.driver import round_target
from custom_components.cave_heating.logic import Preset
from tests.cave_heating.fakes import FRITZ, FakeHome, FakeThermostat, config, room

SEC = timedelta(seconds=1)
MIN = timedelta(minutes=1)
AWAY = "number.cave_away_temperature"
TRANSLATIONS = Path(__file__).parents[2] / "custom_components" / "cave_heating" / "translations"


async def fritz(home: FakeHome, entity_id: str, **kwargs: Any) -> FakeThermostat:
    """A FRITZ!Smart Thermo 302 as Home Assistant's FRITZ!Box integration shows it."""
    kwargs.setdefault("target", 21.0)
    return await home.thermostat(
        entity_id,
        integration=FRITZ,
        min_temp=8.0,
        max_temp=28.0,
        step=None,
        precision=0.5,
        **kwargs,
    )


def limits(home: FakeHome, entity_id: str) -> tuple[float, float, float]:
    """An entity's range and step as its state shows them."""
    attributes = home.state(entity_id).attributes
    if entity_id.startswith("climate."):
        return (attributes["min_temp"], attributes["max_temp"], attributes["target_temp_step"])
    return (attributes["min"], attributes["max"], attributes["step"])


async def set_value(hass: HomeAssistant, entity_id: str, value: float) -> None:
    await hass.services.async_call(
        "number", "set_value", {"entity_id": entity_id, "value": value}, blocking=True
    )


def stored(hass_storage: dict[str, Any]) -> dict[str, Any]:
    data: dict[str, Any] = hass_storage[STORAGE_KEY]["data"]
    return data


def state_file(data: dict[str, Any]) -> dict[str, Any]:
    return {"version": 1, "minor_version": 1, "key": STORAGE_KEY, "data": data}


def last_target(trv: FakeThermostat) -> float | None:
    """The target of the last command a thermostat received."""
    targets = [data["temperature"] for name, data in trv.commands if "temperature" in data]
    return targets[-1] if targets else None


# --- The entities follow the devices ------------------------------------------------------------


async def test_room_entities_follow_their_thermostats_range_and_step(
    hass: HomeAssistant, home: FakeHome
) -> None:
    """A FRITZ! room is 8 to 28 °C in 0.5 K steps (no step reported: half degrees, its
    precision); a room with a whole-degree thermostat from 4 to 35 °C is that; the away
    temperature, over every room, is the intersection with the coarser step."""
    await fritz(home, "climate.bath_trv")
    await home.thermostat("climate.living_trv", min_temp=4.0, max_temp=35.0, step=1.0)
    await home.start(
        config(room("bathroom", "climate.bath_trv"), room("living_room", "climate.living_trv"))
    )
    bathroom = (8.0, 28.0, 0.5)
    assert limits(home, "climate.cave_bathroom") == bathroom
    assert limits(home, "number.cave_bathroom_comfort_temperature") == bathroom
    assert limits(home, "number.cave_bathroom_eco_temperature") == bathroom
    living = (4.0, 35.0, 1.0)
    assert limits(home, "climate.cave_living_room") == living
    assert limits(home, "number.cave_living_room_comfort_temperature") == living
    assert limits(home, AWAY) == (8.0, 28.0, 1.0)


async def test_a_room_takes_the_intersection_of_its_thermostats_and_the_coarsest_step(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await home.thermostat("climate.a", min_temp=5.0, max_temp=30.0, step=0.5)
    await home.thermostat("climate.b", min_temp=7.0, max_temp=25.0, step=1.0)
    await home.start(config(room("living_room", "climate.a", "climate.b")))
    assert limits(home, "climate.cave_living_room") == (7.0, 25.0, 1.0)
    assert limits(home, "number.cave_living_room_eco_temperature") == (7.0, 25.0, 1.0)
    diagnostics = home.runtime().diagnostics()
    assert diagnostics["rooms"]["living_room"]["limits"] == {"min": 7.0, "max": 25.0, "step": 1.0}
    assert diagnostics["rooms"]["living_room"]["limits_conflict"] is False


async def test_ranges_without_a_common_temperature_use_the_widest_and_say_so_once(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """5 to 10 and 20 to 30 °C: no temperature suits both. The room takes the wider, a warning
    names the ranges once, the diagnostics show it, and each thermostat is still sent the
    nearest it accepts."""
    low = await home.thermostat("climate.low", min_temp=5.0, max_temp=10.0, target=10.0)
    high = await home.thermostat("climate.high", min_temp=20.0, max_temp=30.0, target=21.0)
    with caplog.at_level(logging.WARNING):
        await home.start(config(room("living_room", "climate.low", "climate.high")))
        await home.advance(freezer, 10 * MIN)
    assert limits(home, "climate.cave_living_room") == (20.0, 30.0, 0.5)
    warnings = [
        record.getMessage()
        for record in caplog.records
        if "no temperature in common" in record.getMessage()
    ]
    assert len(warnings) == 1, warnings
    assert "5 to 10 °C" in warnings[0]
    assert "20 to 30 °C" in warnings[0]
    room_diagnostics = home.runtime().diagnostics()["rooms"]["living_room"]
    assert room_diagnostics["limits_conflict"] is True
    assert room_diagnostics["limits"] == {"min": 20.0, "max": 30.0, "step": 0.5}
    assert home.state("climate.cave_living_room").attributes["temperature"] == 21.0
    assert low.commands == [], "each is at what it accepts already"
    assert high.commands == []


async def test_a_range_reported_later_narrows_the_entities_without_a_restart(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """Until the thermostat has reported, 5 to 30 °C; then its own range, and a comfort above
    it becomes its maximum."""
    trv = await home.thermostat("climate.trv", min_temp=10.0, max_temp=22.0, target=21.0)
    trv.set_available(False)
    await home.start(config(room("living_room", "climate.trv")))
    assert limits(home, "climate.cave_living_room") == (5.0, 30.0, 0.5)
    await set_value(hass, "number.cave_living_room_comfort_temperature", 24.0)
    trv.set_available(True)
    await home.settle()
    assert limits(home, "climate.cave_living_room") == (10.0, 22.0, 0.5)
    assert limits(home, "number.cave_living_room_comfort_temperature") == (10.0, 22.0, 0.5)
    assert home.state("number.cave_living_room_comfort_temperature").state == "22.0"
    await home.advance(freezer, 3 * SEC)
    assert last_target(trv) == 22.0


async def test_the_last_range_is_kept_across_a_restart(
    hass: HomeAssistant, home: FakeHome, hass_storage: dict[str, Any]
) -> None:
    """A thermostat that is unavailable after a restart still limits its room by the range it
    reported before; one never seen leaves 5 to 30 °C."""
    trv = await fritz(home, "climate.bath_trv")
    entry = await home.start(config(room("bathroom", "climate.bath_trv")))
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert stored(hass_storage)["thermostat_ranges"] == {
        "climate.bath_trv": {"min": 8.0, "max": 28.0, "step": 0.5}
    }
    trv.set_available(False)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.settle()
    assert limits(home, "climate.cave_bathroom") == (8.0, 28.0, 0.5)
    assert limits(home, AWAY) == (8.0, 28.0, 0.5)


async def test_a_stored_range_that_cannot_be_read_is_left_out(
    hass: HomeAssistant, home: FakeHome, hass_storage: dict[str, Any]
) -> None:
    hass_storage[STORAGE_KEY] = state_file(
        {
            "thermostat_ranges": {
                "climate.a": {"min": 8.0, "max": 28.0, "step": 0.5},
                "climate.b": {"min": "8", "max": 28.0, "step": 0.5},
                "climate.c": {"min": 20.0, "max": 10.0, "step": 0.5},
            }
        }
    )
    for entity in ("climate.a", "climate.b", "climate.c"):
        (await home.thermostat(entity)).set_available(False)
    await home.start(
        config(
            room("room_a", "climate.a"),
            room("room_b", "climate.b"),
            room("room_c", "climate.c"),
        )
    )
    assert limits(home, "climate.cave_room_a") == (8.0, 28.0, 0.5)
    assert limits(home, "climate.cave_room_b") == (5.0, 30.0, 0.5)
    assert limits(home, "climate.cave_room_c") == (5.0, 30.0, 0.5)


# --- Input outside the range is refused -----------------------------------------------------------


async def test_a_boost_outside_the_range_is_refused_with_the_range_in_the_message(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await fritz(home, "climate.bath_trv")
    await home.start(config(room("bathroom", "climate.bath_trv")))
    with pytest.raises(ServiceValidationError) as raised:
        await hass.services.async_call(
            DOMAIN,
            "boost",
            {"entity_id": "climate.cave_bathroom", "temperature": 30.0},
            blocking=True,
        )
    error = raised.value
    assert (error.translation_domain, error.translation_key) == (
        DOMAIN,
        "temperature_out_of_range",
    )
    assert error.translation_placeholders == {
        "temperature": "30",
        "min": "8",
        "max": "28",
        "step": "0.5",
    }
    assert home.state("climate.cave_bathroom").attributes["reason"] != "boost"
    for language in ("en", "de"):
        text = json.loads((TRANSLATIONS / f"{language}.json").read_text(encoding="utf-8"))
        message = text["exceptions"]["temperature_out_of_range"]["message"]
        shown = message.format(**error.translation_placeholders)
        for part in ("30", "8", "28", "0.5"):
            assert part in shown, shown
    await hass.services.async_call(
        DOMAIN, "boost", {"entity_id": "climate.cave_bathroom", "temperature": 27.3}, blocking=True
    )
    await home.advance(freezer, 3 * SEC)
    assert home.state("climate.cave_bathroom").attributes["temperature"] == 27.5
    assert last_target(trv) == 27.5


async def test_a_boost_refused_for_one_room_boosts_none(
    hass: HomeAssistant, home: FakeHome
) -> None:
    """The attic accepts 29 °C and comes first; the bathroom does not: neither is boosted."""
    await fritz(home, "climate.bath_trv")
    await home.thermostat("climate.attic_trv")
    await home.start(
        config(room("bathroom", "climate.bath_trv"), room("attic", "climate.attic_trv"))
    )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "boost",
            {"entity_id": ["climate.cave_attic", "climate.cave_bathroom"], "temperature": 29},
            blocking=True,
        )
    for room_id in ("attic", "bathroom"):
        assert home.state(f"climate.cave_{room_id}").attributes["reason"] != "boost"


@pytest.mark.parametrize(
    ("domain", "service", "entity_id", "data"),
    [
        ("climate", "set_temperature", "climate.cave_bathroom", {"temperature": 7.5}),
        ("number", "set_value", "number.cave_bathroom_comfort_temperature", {"value": 28.5}),
        ("number", "set_value", "number.cave_bathroom_eco_temperature", {"value": 6.0}),
        ("number", "set_value", AWAY, {"value": 6.0}),
    ],
)
async def test_the_ui_cannot_set_a_value_outside_the_range(
    hass: HomeAssistant,
    home: FakeHome,
    domain: str,
    service: str,
    entity_id: str,
    data: dict[str, Any],
) -> None:
    """Home Assistant's own services refuse a value outside the entity's range, which is now the
    thermostats'; nothing changes."""
    await fritz(home, "climate.bath_trv")
    await home.start(config(room("bathroom", "climate.bath_trv")))
    before = {
        entity: home.state(entity).state
        for entity in (AWAY, "number.cave_bathroom_comfort_temperature")
    }
    with pytest.raises(ServiceValidationError) as raised:
        await hass.services.async_call(
            domain, service, {"entity_id": entity_id, **data}, blocking=True
        )
    placeholders = raised.value.translation_placeholders or {}
    bounds = {key: placeholders.get(key) for key in ("min_temp", "max_temp")}
    if domain == "number":
        bounds = {key: placeholders.get(f"{key}_value") for key in ("min", "max")}
    assert sorted(bounds.values()) == ["28.0", "8.0"], placeholders
    assert home.state("climate.cave_bathroom").attributes["reason"] == "comfort"
    assert {entity: home.state(entity).state for entity in before} == before


@pytest.mark.parametrize(
    "setter",
    [
        lambda runtime, room: runtime.set_temperature(room, 29.0),
        lambda runtime, room: runtime.boost(room, None, 7.0),
        lambda runtime, room: runtime.set_schedule_temperature(room, Preset.ECO, 7.5),
        lambda runtime, room: runtime.set_away_temperature(6.0),
    ],
    ids=["override", "boost", "schedule", "away"],
)
async def test_the_controller_refuses_a_value_outside_the_range_itself(
    hass: HomeAssistant, home: FakeHome, setter: Any
) -> None:
    """Also a caller that does not go through the entities' services is refused."""
    await fritz(home, "climate.bath_trv")
    await home.start(config(room("bathroom", "climate.bath_trv")))
    runtime = home.runtime()
    with pytest.raises(ServiceValidationError) as raised:
        setter(runtime, runtime.rooms["bathroom"])
    assert raised.value.translation_key == "temperature_out_of_range"
    assert raised.value.translation_placeholders["min"] == "8"
    assert raised.value.translation_placeholders["max"] == "28"


async def test_a_value_within_the_range_is_rounded_to_the_step(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await home.thermostat("climate.whole", step=1.0, target=21.0)
    await home.start(config(room("living_room", "climate.whole")))
    await set_value(hass, "number.cave_living_room_comfort_temperature", 22.5)
    assert home.state("number.cave_living_room_comfort_temperature").state == "23.0"
    await home.advance(freezer, 3 * SEC)
    assert last_target(trv) == 23.0


# --- What was stored or configured outside the range ---------------------------------------------


@pytest.mark.parametrize("away", [6.0, 7.5, 8.0, 12.5, 16.0, 28.0, 29.5])
async def test_the_target_sent_for_away_is_what_it_was_before(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
    away: float,
) -> None:
    """The owner's case: away 6 °C stored, FRITZ! thermostats of 8 to 28 °C. Before work package
    48 the room showed 6 and the driver sent what the thermostat accepts, round_target(6, 0.5, 8,
    28) = 8. Now the setting itself is 8, which is sent: the same. In range, nothing changes."""
    sent_before = round_target(away, 0.5, 8.0, 28.0)
    hass_storage[STORAGE_KEY] = state_file(
        {"home": {"mode": "away", "away_temperature": away}, "rooms": {}}
    )
    bath = await fritz(home, "climate.bath_trv")
    hall = await fritz(home, "climate.hall_trv")
    with caplog.at_level(logging.INFO):
        await home.start(
            config(room("bathroom", "climate.bath_trv"), room("hall", "climate.hall_trv"))
        )
        await home.advance(freezer, 30 * MIN)
    assert last_target(bath) == sent_before
    assert last_target(hall) == sent_before
    assert home.state(AWAY).state == str(sent_before)
    assert home.state("climate.cave_bathroom").attributes["temperature"] == sent_before
    assert home.state("climate.cave_hall").attributes["reason"] == "away"
    await home.settle()
    await hass.config_entries.async_unload(hass.config_entries.async_entries(DOMAIN)[0].entry_id)
    assert stored(hass_storage)["home"]["away_temperature"] == sent_before
    corrected = [
        record
        for record in caplog.records
        if record.getMessage().startswith("The away temperature was")
    ]
    if sent_before == away:
        assert corrected == []
    else:
        assert len(corrected) == 1, "said once, not at every evaluation"
        assert corrected[0].levelno == logging.INFO
        assert f"it is now {sent_before:g} °C" in corrected[0].getMessage()


async def test_comfort_and_eco_outside_the_range_become_the_nearest_accepted(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The schedule temperatures of heating.yaml, 21 and 15 °C, on a thermostat of 16 to 20."""
    trv = await home.thermostat("climate.trv", min_temp=16.0, max_temp=20.0, target=20.0)
    await home.start(
        config(
            room(
                "living_room",
                "climate.trv",
                schedule="schedule.plan",
                comfort_temperature=21.0,
                eco_temperature=15.0,
            )
        )
    )
    home.set("schedule.plan", "on")
    await home.settle()
    assert home.state("number.cave_living_room_comfort_temperature").state == "20.0"
    assert home.state("number.cave_living_room_eco_temperature").state == "16.0"
    home.set("schedule.plan", "off")
    await home.advance(freezer, 3 * SEC)
    assert home.state("climate.cave_living_room").attributes["temperature"] == 16.0
    assert last_target(trv) == 16.0


async def test_a_boost_temperature_beyond_the_range_is_shown_as_what_the_room_gets(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """boost_temperature 25 from the file, on a thermostat of at most 22: the room shows 22,
    which the thermostat is sent, as it was sent before."""
    trv = await home.thermostat("climate.trv", min_temp=5.0, max_temp=22.0, target=20.0)
    await home.start(config(room("living_room", "climate.trv", boost_temperature=25.0)))
    await hass.services.async_call(
        "climate",
        "set_preset_mode",
        {"entity_id": "climate.cave_living_room", "preset_mode": "boost"},
        blocking=True,
    )
    await home.advance(freezer, 3 * SEC)
    assert home.state("climate.cave_living_room").attributes["temperature"] == 22.0
    assert last_target(trv) == 22.0


# --- The home's settings: away, holiday and mould protection -------------------------------------


async def test_the_holiday_temperatures_follow_every_room(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The holiday's 8 and 26 °C at first, in a home whose thermostats accept 10 to 24 °C:
    they are 10 and 24, the numbers offer only that, and a value outside is refused."""
    await home.thermostat("climate.a", min_temp=10.0, max_temp=24.0)
    await home.thermostat("climate.b", min_temp=5.0, max_temp=30.0)
    await home.start(config(room("room_a", "climate.a"), room("room_b", "climate.b"), holiday={}))
    for key, value in (("holiday_temperature", "10.0"), ("holiday_warmup_temperature", "24.0")):
        entity_id = f"number.cave_{key}"
        assert home.state(entity_id).state == value
        assert limits(home, entity_id) == (10.0, 24.0, 0.5)
        with pytest.raises(ServiceValidationError):
            await set_value(hass, entity_id, 25.0)
    runtime = home.runtime()
    for key, value in (("temperature", 9.0), ("warmup_temperature", 25.0)):
        with pytest.raises(ServiceValidationError) as raised:
            runtime.set_holiday_number(key, value)
        assert raised.value.translation_key == "temperature_out_of_range", key
        assert raised.value.translation_placeholders["max"] == "24", key
    await set_value(hass, "number.cave_holiday_temperature", 12.0)
    assert home.state("number.cave_holiday_temperature").state == "12.0"


async def test_the_mould_protection_follows_the_rooms_the_guard_covers(
    hass: HomeAssistant, home: FakeHome
) -> None:
    """The guarded bedroom's thermostat accepts 18 to 28 °C, the hall's (no humidity sensor, so
    not guarded) 5 to 30: the protection temperature, 16 at first, is 18; the away temperature,
    over both rooms, is limited by the bedroom too."""
    await home.thermostat("climate.bed", min_temp=18.0, max_temp=28.0)
    await home.thermostat("climate.hall", min_temp=5.0, max_temp=30.0)
    home.set("sensor.bed_temperature", "19.0", unit_of_measurement="°C")
    home.set("sensor.bed_humidity", "50", unit_of_measurement="%")
    await home.start(
        config(
            room(
                "bedroom",
                "climate.bed",
                temperature_sensor="sensor.bed_temperature",
                humidity_sensor="sensor.bed_humidity",
            ),
            room("hall", "climate.hall"),
            mould={},
        )
    )
    number = "number.cave_mould_protection_temperature"
    assert home.state(number).state == "18.0"
    assert limits(home, number) == (18.0, 28.0, 0.5)
    with pytest.raises(ServiceValidationError) as raised:
        home.runtime().set_mould_protection_temperature(17.0)
    assert raised.value.translation_key == "temperature_out_of_range"
    await set_value(hass, number, 20.0)
    assert home.state(number).state == "20.0"


async def test_the_mould_protection_ignores_rooms_the_guard_does_not_cover(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await home.thermostat("climate.bed", min_temp=5.0, max_temp=30.0)
    await home.thermostat("climate.hall", min_temp=18.0, max_temp=28.0)
    home.set("sensor.bed_temperature", "19.0", unit_of_measurement="°C")
    home.set("sensor.bed_humidity", "50", unit_of_measurement="%")
    await home.start(
        config(
            room(
                "bedroom",
                "climate.bed",
                temperature_sensor="sensor.bed_temperature",
                humidity_sensor="sensor.bed_humidity",
            ),
            room("hall", "climate.hall"),
            mould={},
        )
    )
    assert limits(home, "number.cave_mould_protection_temperature") == (5.0, 30.0, 0.5)
    assert home.state("number.cave_mould_protection_temperature").state == "16.0"
    assert limits(home, AWAY) == (18.0, 28.0, 0.5)


# --- Review 1: nothing is fitted to a range no thermostat reported -------------------------------


async def wide(home: FakeHome, entity_id: str, **kwargs: Any) -> FakeThermostat:
    """A thermostat of 4 to 35 °C in half degrees, wider than 5 to 30 °C."""
    kwargs.setdefault("target", 21.0)
    return await home.thermostat(entity_id, min_temp=4.0, max_temp=35.0, step=0.5, **kwargs)


def watch(hass: HomeAssistant, *entity_ids: str) -> list[Any]:
    """Every state the entities take from now on."""
    seen: list[Any] = []

    @callback
    def record(event: Any) -> None:
        if event.data["entity_id"] in entity_ids and event.data["new_state"] is not None:
            seen.append(event.data["new_state"])

    hass.bus.async_listen("state_changed", record)
    return seen


async def test_a_stored_value_waits_for_every_thermostat_of_its_room(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """A thermostat never seen does not count as 5 to 30 °C, nor is a room's stored comfort
    fitted to the one thermostat that has reported: it waits for both, then takes the range
    they share."""
    hass_storage[STORAGE_KEY] = state_file(
        {"rooms": {"attic": {"comfort_temperature": 26.0, "eco_temperature": 4.5}}}
    )
    await home.thermostat("climate.seen", min_temp=4.0, max_temp=24.0, step=0.5)
    late = await home.thermostat("climate.late", min_temp=4.0, max_temp=35.0, step=0.5)
    late.set_available(False)
    await home.start(config(room("attic", "climate.seen", "climate.late")))
    await home.advance(freezer, 5 * MIN)
    assert limits(home, "climate.cave_attic") == (4.0, 24.0, 0.5), "the one seen"
    assert home.state("number.cave_attic_comfort_temperature").state == "26.0"
    assert home.state("number.cave_attic_eco_temperature").state == "4.5"
    late.set_available(True)
    await home.settle()
    assert home.state("number.cave_attic_comfort_temperature").state == "24.0"
    assert home.state("number.cave_attic_eco_temperature").state == "4.5"


async def test_a_finer_thermostat_keeps_a_stored_value_until_it_reports(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """The first start after the update, with a thermostat of tenths that is not there yet:
    20.3 °C is not rounded to the default half degrees, and stays once the thermostat says it
    accepts tenths. An away of 4.5 °C is not raised to the default 5 °C either, but waits for
    the FRITZ! thermostat, and becomes its 8 °C."""
    hass_storage[STORAGE_KEY] = state_file(
        {
            "home": {"mode": "auto", "away_temperature": 4.5},
            "rooms": {"attic": {"comfort_temperature": 20.3}},
        }
    )
    fine = await home.thermostat("climate.fine", min_temp=4.0, max_temp=35.0, step=0.1)
    bath = await fritz(home, "climate.bath_trv")
    fine.set_available(False)
    bath.set_available(False)
    await home.start(config(room("attic", "climate.fine"), room("bathroom", "climate.bath_trv")))
    await home.advance(freezer, 5 * MIN)
    assert home.state("number.cave_attic_comfort_temperature").state == "20.3"
    assert home.state(AWAY).state == "4.5"
    fine.set_available(True)
    bath.set_available(True)
    await home.settle()
    assert home.state("number.cave_attic_comfort_temperature").state == "20.3"
    assert home.state(AWAY).state == "8.0"


async def test_a_thermostat_named_anew_is_read_before_anything_is_fitted(
    hass: HomeAssistant, home: FakeHome, hass_storage: dict[str, Any]
) -> None:
    """The file names another 4 to 35 °C thermostat for the room: its comfort of 32 °C and the
    away of 4 °C stay, the room never shows another range, and the old thermostat's range is
    forgotten."""
    await wide(home, "climate.old")
    await wide(home, "climate.new")
    entry = await home.start(config(room("attic", "climate.old")))
    await set_value(hass, "number.cave_attic_comfort_temperature", 32.0)
    await set_value(hass, AWAY, 4.0)
    seen = watch(hass, "climate.cave_attic", "number.cave_attic_comfort_temperature", AWAY)
    await home.reload(config(room("attic", "climate.new")))
    await home.settle()
    assert home.state("number.cave_attic_comfort_temperature").state == "32.0"
    assert home.state(AWAY).state == "4.0"
    assert all(
        state.attributes.get("max_temp", state.attributes.get("max")) == 35.0 for state in seen
    )
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert set(stored(hass_storage)["thermostat_ranges"]) == {"climate.new"}


async def test_a_room_added_by_a_reload_shows_its_range_from_its_first_state(
    hass: HomeAssistant, home: FakeHome
) -> None:
    """A second 4 to 35 °C room in a home whose away is 4 °C: the away stays, and the new room's
    entities never show 5 to 30 °C."""
    await wide(home, "climate.a")
    await wide(home, "climate.b")
    await home.start(config(room("attic", "climate.a")))
    await set_value(hass, AWAY, 4.0)
    seen = watch(hass, "climate.cave_hall", "number.cave_hall_comfort_temperature", AWAY)
    await home.reload(config(room("attic", "climate.a"), room("hall", "climate.b")))
    await home.settle()
    assert home.state(AWAY).state == "4.0"
    assert limits(home, "climate.cave_hall") == (4.0, 35.0, 0.5)
    assert seen
    assert all(
        state.attributes.get("max_temp", state.attributes.get("max")) == 35.0 for state in seen
    )


async def test_values_beyond_5_to_30_survive_a_restart(
    hass: HomeAssistant, home: FakeHome, hass_storage: dict[str, Any]
) -> None:
    """In a 4 to 35 °C home, every temperature the entities offer is kept as it was set."""
    await wide(home, "climate.a")
    home.set("sensor.t", "19.0", unit_of_measurement="°C")
    home.set("sensor.h", "50", unit_of_measurement="%")
    entry = await home.start(
        config(
            room("attic", "climate.a", temperature_sensor="sensor.t", humidity_sensor="sensor.h"),
            holiday={},
            mould={},
        )
    )
    numbers = {
        "number.cave_holiday_temperature": 4.0,
        "number.cave_holiday_warmup_temperature": 32.0,
        "number.cave_mould_protection_temperature": 31.0,
        "number.cave_attic_comfort_temperature": 33.0,
        AWAY: 4.5,
    }
    for entity_id, value in numbers.items():
        await set_value(hass, entity_id, value)
    await hass.services.async_call(
        DOMAIN, "boost", {"entity_id": "climate.cave_attic", "temperature": 34.0}, blocking=True
    )
    await home.settle()
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.settle()
    assert {entity_id: float(home.state(entity_id).state) for entity_id in numbers} == numbers
    assert home.state("climate.cave_attic").attributes["temperature"] == 34.0


async def test_a_stored_boost_is_fitted_once_the_thermostat_reports(
    hass: HomeAssistant, home: FakeHome, hass_storage: dict[str, Any]
) -> None:
    """A boost of 34 °C kept from a wider thermostat, now on a FRITZ! one: 28."""
    hass_storage[STORAGE_KEY] = state_file(
        {
            "rooms": {
                "bathroom": {
                    "hand": {
                        "kind": "boost",
                        "temperature": 34.0,
                        "until": "2099-01-01T00:00:00+00:00",
                    }
                }
            }
        }
    )
    await fritz(home, "climate.bath_trv")
    entry = await home.start(config(room("bathroom", "climate.bath_trv")))
    await home.settle()
    assert home.state("climate.cave_bathroom").attributes["temperature"] == 28.0
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert stored(hass_storage)["rooms"]["bathroom"]["hand"]["temperature"] == 28.0


async def test_a_dial_turned_beyond_the_room_range_becomes_the_rooms_maximum(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """Turned to 26 °C on a thermostat of 5 to 30 °C in a room whose other one goes to 24: the
    override is 24, the most both accept."""
    turned = await home.thermostat("climate.a", target=21.0)
    await home.thermostat("climate.b", target=21.0, min_temp=10.0, max_temp=24.0)
    entry = await home.start(config(room("living_room", "climate.a", "climate.b")))
    await home.advance(freezer, 5 * MIN)
    turned.turn_dial(26.0)
    await home.advance(freezer, 60 * SEC)
    assert home.state("climate.cave_living_room").attributes["reason"] == "override"
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert stored(hass_storage)["rooms"]["living_room"]["hand"]["target"] == 24.0


async def test_a_failure_working_out_the_ranges_stops_no_room(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The last ranges stand, the failure is logged, and the room is still driven."""
    trv = await fritz(home, "climate.bath_trv")
    await home.start(config(room("bathroom", "climate.bath_trv")))
    await home.advance(freezer, 5 * MIN)

    def broken(_ranges: Any) -> Any:
        raise RuntimeError("broken")

    monkeypatch.setattr("custom_components.cave_heating.runtime.combine", broken)
    await set_value(hass, "number.cave_bathroom_comfort_temperature", 23.0)
    await home.advance(freezer, 3 * SEC)
    assert last_target(trv) == 23.0
    assert limits(home, "climate.cave_bathroom") == (8.0, 28.0, 0.5)
    assert "Working out what the thermostats accept failed" in caplog.text


# --- Issue #133: a damaged state file never stops the setup --------------------------------------

DAMAGED: list[Any] = [1e30, 1e15, -1e30, math.nan, math.inf, "inf", "warm"]
UNTIL = "2099-01-01T00:00:00+00:00"


def damaged_file(setting: str, value: Any) -> dict[str, Any]:
    """A state file holding ``value`` for one setting of the room ``attic``, as only a file edited
    by hand can."""
    rooms: dict[str, Any] = {"attic": {}}
    data: dict[str, Any] = {"rooms": rooms}
    if setting in ("comfort", "eco"):
        rooms["attic"][f"{setting}_temperature"] = value
    elif setting == "boost":
        rooms["attic"]["hand"] = {"kind": "boost", "temperature": value, "until": UNTIL}
    elif setting == "away":
        data["home"] = {"mode": "auto", "away_temperature": value}
    elif setting in ("holiday", "warmup"):
        data["holiday"] = {"temperature" if setting == "holiday" else "warmup_temperature": value}
    else:
        data["mould"] = {"temperature": value}
    return data


# The setting, the entity that shows it, its default and the name the warning gives it.
RESTORES = [
    ("comfort", "number.cave_attic_comfort_temperature", 21.0, "room attic: comfort"),
    ("eco", "number.cave_attic_eco_temperature", 17.5, "room attic: eco"),
    ("away", AWAY, 16.0, "the away temperature"),
    ("holiday", "number.cave_holiday_temperature", 8.0, "the holiday temperature"),
    ("warmup", "number.cave_holiday_warmup_temperature", 26.0, "the holiday's warm-up"),
    ("mould", "number.cave_mould_protection_temperature", 16.0, "the mould protection"),
    ("boost", "climate.cave_attic", 25.0, "room attic: the boost"),
]


async def start_wide_attic(home: FakeHome) -> Any:
    """A 4 to 35 °C room with the holiday and the mould guard, so that every setting exists."""
    await wide(home, "climate.a")
    home.set("sensor.t", "19.0", unit_of_measurement="°C")
    home.set("sensor.h", "50", unit_of_measurement="%")
    return await home.start(
        config(
            room("attic", "climate.a", temperature_sensor="sensor.t", humidity_sensor="sensor.h"),
            holiday={},
            mould={},
        )
    )


def shown(home: FakeHome, entity_id: str) -> float:
    if entity_id.startswith("climate."):
        return float(home.state(entity_id).attributes["temperature"])
    return float(home.state(entity_id).state)


def state_file_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.levelno == logging.WARNING and "The state file holds" in record.getMessage()
    ]


@pytest.mark.parametrize("value", DAMAGED, ids=repr)
@pytest.mark.parametrize(("setting", "entity_id", "default", "name"), RESTORES, ids=str)
async def test_a_damaged_stored_temperature_takes_the_default_and_says_so(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
    setting: str,
    entity_id: str,
    default: float,
    name: str,
    value: Any,
) -> None:
    """Outside -50 to 100 °C, not a number or a string: the setup succeeds, the setting is its
    default (1e15 is not clamped to 35), and one warning names it. A boost keeps running at the
    room's boost temperature."""
    hass_storage[STORAGE_KEY] = state_file(damaged_file(setting, value))
    with caplog.at_level(logging.WARNING):
        entry = await start_wide_attic(home)
        await home.settle()
    assert entry.state is ConfigEntryState.LOADED
    assert shown(home, entity_id) == default
    if setting == "boost":
        assert home.state("climate.cave_attic").attributes["preset_mode"] == "boost"
    warnings = state_file_warnings(caplog)
    assert len(warnings) == 1, warnings
    assert name in warnings[0]


@pytest.mark.parametrize(("setting", "entity_id", "default", "name"), RESTORES, ids=str)
@pytest.mark.parametrize("value", [-50.0, 100.0], ids=repr)
async def test_a_stored_temperature_at_the_windows_ends_is_taken(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
    setting: str,
    entity_id: str,
    default: float,
    name: str,
    value: float,
) -> None:
    """-50 and 100 °C lie within the window: taken without a warning, and then fitted to the
    thermostat's 4 to 35 °C as the rules of work package 48 say."""
    hass_storage[STORAGE_KEY] = state_file(damaged_file(setting, value))
    with caplog.at_level(logging.WARNING):
        await start_wide_attic(home)
        await home.settle()
    assert shown(home, entity_id) == (4.0 if value < 0 else 35.0)
    assert state_file_warnings(caplog) == []


async def test_a_damaged_override_is_dropped(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An override has no default: one with a target of 1e30 °C is dropped, as one that cannot
    be read is, with a warning, and the room follows its schedule."""
    hand = {"kind": "override", "target": 1e30, "until": UNTIL}
    hass_storage[STORAGE_KEY] = state_file({"rooms": {"attic": {"hand": hand}}})
    with caplog.at_level(logging.WARNING):
        entry = await start_wide_attic(home)
        await home.settle()
    assert entry.state is ConfigEntryState.LOADED
    assert home.state("climate.cave_attic").attributes["reason"] != "override"
    warnings = state_file_warnings(caplog)
    assert len(warnings) == 1, warnings
    assert "room attic: the override" in warnings[0]


async def test_a_failure_working_out_the_ranges_stops_no_setup(
    hass: HomeAssistant,
    home: FakeHome,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The ranges worked out when the file is applied are guarded as those of every evaluation:
    the failure is logged, and the entry loads with the room's entities."""

    def broken(_ranges: Any) -> Any:
        raise RuntimeError("broken")

    await fritz(home, "climate.bath_trv")
    monkeypatch.setattr("custom_components.cave_heating.runtime.combine", broken)
    entry = await home.start(config(room("bathroom", "climate.bath_trv")))
    assert entry.state is ConfigEntryState.LOADED
    assert home.state("climate.cave_bathroom").state == "heat"
    assert "Working out what the thermostats accept failed" in caplog.text


# --- Issue #133: what waits for a thermostat never seen -----------------------------------------


async def guarded_pair(home: FakeHome, *, late_range: tuple[float, float]) -> FakeThermostat:
    """Two rooms the mould guard covers: the bedroom's thermostat accepts 18 to 28 °C and has
    reported; the attic's, which accepts ``late_range``, has never been seen. Started."""
    await home.thermostat("climate.bed", min_temp=18.0, max_temp=28.0)
    late = await home.thermostat("climate.late", min_temp=late_range[0], max_temp=late_range[1])
    late.set_available(False)
    for name in ("bed", "attic"):
        home.set(f"sensor.{name}_t", "19.0", unit_of_measurement="°C")
        home.set(f"sensor.{name}_h", "50", unit_of_measurement="%")
    await home.start(
        config(
            room(
                "bedroom",
                "climate.bed",
                temperature_sensor="sensor.bed_t",
                humidity_sensor="sensor.bed_h",
            ),
            room(
                "attic",
                "climate.late",
                temperature_sensor="sensor.attic_t",
                humidity_sensor="sensor.attic_h",
            ),
            holiday={},
            mould={},
        )
    )
    return late


async def test_the_mould_protection_waits_for_every_guarded_thermostat(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The protection temperature, 16 °C at first, is not raised to the bedroom's 18 while the
    attic's thermostat, also guarded, has never reported; once it has (5 to 30 °C), it is."""
    late = await guarded_pair(home, late_range=(5.0, 30.0))
    await home.advance(freezer, 5 * MIN)
    number = "number.cave_mould_protection_temperature"
    assert home.state(number).state == "16.0"
    late.set_available(True)
    await home.settle()
    assert home.state(number).state == "18.0"


async def test_a_room_never_seen_does_not_count_as_5_to_30(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """A room whose one thermostat accepts 4 to 35 °C and one never seen: the away, holiday and
    mould protection temperatures offer 4 to 35, not the 5 to 30 °C of a room nobody saw."""
    await wide(home, "climate.a")
    late = await home.thermostat("climate.late", min_temp=4.0, max_temp=35.0, step=0.5)
    late.set_available(False)
    for name in ("a", "late"):
        home.set(f"sensor.{name}_t", "19.0", unit_of_measurement="°C")
        home.set(f"sensor.{name}_h", "50", unit_of_measurement="%")
    await home.start(
        config(
            room(
                "attic", "climate.a", temperature_sensor="sensor.a_t", humidity_sensor="sensor.a_h"
            ),
            room(
                "hall",
                "climate.late",
                temperature_sensor="sensor.late_t",
                humidity_sensor="sensor.late_h",
            ),
            holiday={},
            mould={},
        )
    )
    await home.advance(freezer, 5 * MIN)
    for entity_id in (
        AWAY,
        "number.cave_holiday_temperature",
        "number.cave_mould_protection_temperature",
    ):
        assert limits(home, entity_id) == (4.0, 35.0, 0.5), entity_id


async def test_a_waiting_fit_is_named_in_the_diagnostics_and_the_log(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """While the attic's thermostat has never reported, the diagnostics name it for the away and
    holiday fit and for the mould fit, and one info line says each fit waits; once it has
    reported, neither waits, and one info line each says so."""
    with caplog.at_level(logging.INFO):
        late = await guarded_pair(home, late_range=(5.0, 30.0))
        await home.advance(freezer, 5 * MIN)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    found = (await async_get_config_entry_diagnostics(hass, entry))["limits"]
    assert found["home_fit_waits_for"] == ["climate.late"]
    assert found["mould_fit_waits_for"] == ["climate.late"]
    waits = [record for record in caplog.records if "waits for climate.late" in record.message]
    assert [record.levelno for record in waits] == [logging.INFO, logging.INFO]
    assert any("The away and holiday" in record.message for record in waits)
    assert any("The mould protection" in record.message for record in waits)
    caplog.clear()
    with caplog.at_level(logging.INFO):
        late.set_available(True)
        await home.settle()
        await home.advance(freezer, 5 * MIN)
    found = (await async_get_config_entry_diagnostics(hass, entry))["limits"]
    assert found["home_fit_waits_for"] == []
    assert found["mould_fit_waits_for"] == []
    done = [record for record in caplog.records if "no longer waits" in record.message]
    assert [record.levelno for record in done] == [logging.INFO, logging.INFO]
    assert not [record for record in caplog.records if "waits for" in record.message]


async def test_nothing_waits_where_every_thermostat_has_reported(
    hass: HomeAssistant, home: FakeHome, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO):
        await home.thermostat("climate.a", min_temp=5.0, max_temp=30.0)
        await home.start(config(room("attic", "climate.a"), mould={}))
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    found = (await async_get_config_entry_diagnostics(hass, entry))["limits"]
    assert found["home_fit_waits_for"] == []
    assert found["mould_fit_waits_for"] == []
    assert "waits for" not in caplog.text
    assert "no longer waits" not in caplog.text
