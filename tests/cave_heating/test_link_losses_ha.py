"""Work package 49: ``sensor.cave_<room>_link_losses`` in Home Assistant.

The thermostats are fake FRITZ! thermostats (``fakes.py``) that go unavailable as Home Assistant's
FRITZ!Box integration marks one the box reports not connected, or plain states whose registry
entries belong to a config entry, for the rules about the integration's config entry. Restarts
are made as in ``test_holiday_ha.py``: the integration is unloaded and set up again, with Home
Assistant's state moved through stopping and starting. The tests run from the wall clock's time
at their start, moved on by the freezer; no rule here depends on the date.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    EVENT_HOMEASSISTANT_FINAL_WRITE,
    EVENT_HOMEASSISTANT_STARTED,
    EVENT_STATE_CHANGED,
    STATE_UNAVAILABLE,
)
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)

from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from custom_components.cave_heating.link_watch import LINKS_STORAGE_KEY, LinkWatch
from tests.cave_heating.fakes import FRITZ, FakeHome, FakeThermostat, config, room

SEC = timedelta(seconds=1)
MIN = timedelta(minutes=1)
DAY = timedelta(days=1)
BED = "climate.bedroom"
LIVING = "climate.living_room"
KITCHEN = "climate.kitchen"
SENSOR = "sensor.cave_bedroom_link_losses"
CLIMATE = {
    "hvac_modes": ["heat", "off"],
    "min_temp": 8.0,
    "max_temp": 28.0,
    "temperature": 21.0,
    "current_temperature": 20.0,
}


async def fritz(home: FakeHome, entity_id: str) -> FakeThermostat:
    """A FRITZ! thermostat with a unique ID, so that the registry knows its integration."""
    return await home.thermostat(
        entity_id,
        integration=FRITZ,
        unique_id=entity_id,
        target=21.0,
        min_temp=8.0,
        max_temp=28.0,
        step=None,
        precision=0.5,
    )


async def started(home: FakeHome, *entities: str) -> list[FakeThermostat]:
    """One room per thermostat, named after it."""
    trvs = [await fritz(home, entity) for entity in entities]
    await home.start(config(*(room(entity.split(".", 1)[1], entity) for entity in entities)))
    return trvs


def shown(home: FakeHome, sensor: str = SENSOR) -> tuple[str, dict[str, Any]]:
    state = home.state(sensor)
    return state.state, dict(state.attributes)


async def lose(
    home: FakeHome, freezer: FrozenDateTimeFactory, *trvs: FakeThermostat, length: timedelta
) -> None:
    for trv in trvs:
        trv.set_available(False)
    await home.advance(freezer, length)
    for trv in trvs:
        trv.set_available(True)
    await home.advance(freezer, MIN)


async def restart(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    stopped: timedelta,
    *unavailable: str,
) -> None:
    """Stop and start again; ``unavailable`` are restored unavailable, as at a real start.

    Home Assistant holds every write of a ``Store`` while it stops and makes them at its final
    write, so that is fired too.
    """
    hass.set_state(CoreState.stopping)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.set_state(CoreState.final_write)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_FINAL_WRITE)
    await hass.async_block_till_done()
    hass.set_state(CoreState.not_running)
    freezer.tick(stopped)
    for entity_id in unavailable:
        hass.states.async_set(entity_id, STATE_UNAVAILABLE, {"restored": True})
    hass.set_state(CoreState.starting)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def running(hass: HomeAssistant) -> None:
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()


# --- One loss -------------------------------------------------------------------------------


async def test_a_loss_is_counted_with_its_length(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    bed, _living = await started(home, BED, LIVING)
    assert shown(home) == (
        "0",
        {
            "state_class": "measurement",
            "friendly_name": "Bedroom Link losses",
            "losses_30_days": 0,
            "hub_losses": 0,
            "minutes_7_days": 0.0,
            "last_start": None,
            "last_minutes": None,
        },
    )
    start = home.now()
    bed.set_available(False)
    await home.advance(freezer, 2 * MIN)
    state, attributes = shown(home)
    assert (state, attributes["last_start"], attributes["last_minutes"]) == (
        "1",
        start.isoformat(),
        None,
    ), "counted while it lasts, its length once it has ended"
    await home.advance(freezer, 10 * MIN)
    bed.set_available(True)
    await home.settle()
    state, attributes = shown(home)
    assert state == "1"
    assert attributes["last_minutes"] == 12.0
    assert attributes["minutes_7_days"] == 12.0
    assert attributes["losses_30_days"] == 1
    assert attributes["hub_losses"] == 0
    assert "thermostats" not in attributes
    assert shown(home, "sensor.cave_living_room_link_losses")[0] == "0"


async def test_a_loss_under_45_seconds_is_not_counted(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """45 seconds: more than one FRITZ!SmartHome poll of 30 seconds."""
    bed, _living = await started(home, BED, LIVING)
    await lose(home, freezer, bed, length=44 * SEC)
    await home.advance(freezer, 5 * MIN)
    assert shown(home)[0] == "0"
    await lose(home, freezer, bed, length=46 * SEC)
    assert shown(home)[0] == "1"


async def test_the_sensor_is_on_the_rooms_device_and_shows_each_thermostat(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    bed = await fritz(home, BED)
    second = await fritz(home, "climate.bedroom_window")
    await home.start(config(room("bedroom", BED, "climate.bedroom_window")))
    await lose(home, freezer, bed, length=3 * MIN)
    await lose(home, freezer, second, length=5 * MIN)
    state, attributes = shown(home)
    assert state == "2"
    assert attributes["minutes_7_days"] == 8.0
    assert attributes["last_minutes"] == 5.0
    assert attributes["thermostats"][BED]["losses_7_days"] == 1
    assert attributes["thermostats"][BED]["last_minutes"] == 3.0
    assert attributes["thermostats"]["climate.bedroom_window"]["minutes_7_days"] == 5.0
    registry = er.async_get(hass)
    entry = registry.async_get(SENSOR)
    assert entry is not None
    assert entry.unique_id == "bedroom_link_losses"
    assert entry.entity_category is er.EntityCategory.DIAGNOSTIC
    assert entry.device_id == registry.async_get("climate.cave_bedroom").device_id  # type: ignore[union-attr]


# --- What is not a loss ---------------------------------------------------------------------


async def test_a_restart_is_not_counted(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    bed, living = await started(home, BED, LIVING)
    hass.set_state(CoreState.stopping)
    bed.set_available(False)  # what an integration's unloading writes as Home Assistant stops
    await home.settle()
    await restart(hass, home, freezer, 3 * MIN, BED, LIVING)
    # The thermostats are unavailable until their integration has read them, then available.
    bed.set_available(True)
    living.set_available(True)
    await running(hass)
    await home.advance(freezer, 5 * MIN)
    assert shown(home)[0] == "0"
    assert shown(home, "sensor.cave_living_room_link_losses")[0] == "0"


async def test_while_home_assistant_starts_nothing_is_counted(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    bed = await fritz(home, BED)
    await fritz(home, LIVING)
    hass.set_state(CoreState.starting)
    await home.start(config(room("bedroom", BED), room("living_room", LIVING)))
    bed.set_available(False)
    await home.advance(freezer, 2 * MIN)
    bed.set_available(True)
    await running(hass)
    await home.advance(freezer, 2 * MIN)
    assert shown(home)[0] == "0"


async def test_unknown_is_no_loss(home: FakeHome, freezer: FrozenDateTimeFactory) -> None:
    """Neither ``unknown`` nor ``unavailable`` after it: the thermostat was not seen available."""
    await started(home, BED, LIVING)
    home.set(BED, "unknown", **CLIMATE)
    await home.advance(freezer, 5 * MIN)
    home.set(BED, STATE_UNAVAILABLE)
    await home.advance(freezer, 5 * MIN)
    assert shown(home)[0] == "0"


async def plain_thermostats(hass: HomeAssistant, entry: MockConfigEntry, *entities: str) -> None:
    """Thermostats known to the registry as entities of ``entry``, shown as plain states."""
    registry = er.async_get(hass)
    for entity_id in entities:
        object_id = entity_id.split(".", 1)[1]
        created = registry.async_get_or_create(
            "climate", "fritzbox", object_id, config_entry=entry, suggested_object_id=object_id
        )
        assert created.entity_id == entity_id
        hass.states.async_set(entity_id, "heat", CLIMATE)


async def test_while_the_thermostats_integration_is_not_loaded_nothing_is_counted(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    box = MockConfigEntry(domain="fritzbox")
    box.add_to_hass(hass)
    box.mock_state(hass, ConfigEntryState.LOADED)
    await plain_thermostats(hass, box, BED, LIVING)
    await home.start(config(room("bedroom", BED), room("living_room", LIVING)))
    for not_loaded in (ConfigEntryState.SETUP_IN_PROGRESS, ConfigEntryState.NOT_LOADED):
        box.mock_state(hass, not_loaded)
        home.set(BED, STATE_UNAVAILABLE)
        await home.advance(freezer, 2 * MIN)
        home.set(BED, "heat", **CLIMATE)
        await home.advance(freezer, MIN)
    box.mock_state(hass, ConfigEntryState.LOADED)
    await home.advance(freezer, MIN)
    assert (shown(home)[0], shown(home)[1]["hub_losses"]) == ("0", 0)
    home.set(BED, STATE_UNAVAILABLE)
    await home.advance(freezer, 2 * MIN)
    assert shown(home)[0] == "1", "the same, with the integration loaded"


async def test_the_integration_stopping_is_the_hubs_loss_and_a_quick_reload_nothing(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """FRITZ!SmartHome unloads its entry when the box does not answer: the hub's loss, also
    for a thermostat alone in its entry. A reload by hand is over in seconds: nothing."""
    box = MockConfigEntry(domain="fritzbox")
    box.add_to_hass(hass)
    box.mock_state(hass, ConfigEntryState.LOADED)
    await plain_thermostats(hass, box, BED)
    await home.start(config(room("bedroom", BED)))
    changes = async_capture_events(hass, EVENT_STATE_CHANGED)
    box.mock_state(hass, ConfigEntryState.UNLOAD_IN_PROGRESS)
    home.set(BED, STATE_UNAVAILABLE)
    box.mock_state(hass, ConfigEntryState.SETUP_RETRY)
    await home.advance(freezer, 2 * SEC)
    assert shown(home)[1]["hub_losses"] == 0, "not while it is shorter than a loss"
    await home.advance(freezer, 3 * SEC)
    box.mock_state(hass, ConfigEntryState.LOADED)
    home.set(BED, "heat", **CLIMATE)
    await home.advance(freezer, 2 * MIN)
    assert (shown(home)[0], shown(home)[1]["hub_losses"]) == ("0", 0)
    assert [event for event in changes if event.data["entity_id"] == SENSOR] == [], (
        "the sensor did not change at all, so the recorder wrote no row for it"
    )
    box.mock_state(hass, ConfigEntryState.UNLOAD_IN_PROGRESS)
    home.set(BED, STATE_UNAVAILABLE)
    box.mock_state(hass, ConfigEntryState.SETUP_RETRY)
    await home.advance(freezer, 44 * SEC)
    assert shown(home)[1]["hub_losses"] == 0
    await home.advance(freezer, SEC)
    assert shown(home)[1]["hub_losses"] == 1, "once it has lasted 45 seconds"
    await home.advance(freezer, 12 * MIN)
    box.mock_state(hass, ConfigEntryState.LOADED)
    home.set(BED, "heat", **CLIMATE)
    await home.advance(freezer, MIN)
    assert (shown(home)[0], shown(home)[1]["hub_losses"]) == ("0", 1)


# --- The hub's losses -----------------------------------------------------------------------


async def test_all_thermostats_of_one_hub_dropping_together_are_the_hubs(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trvs = await started(home, BED, LIVING, KITCHEN)
    await lose(home, freezer, *trvs, length=4 * MIN)
    for entity in (BED, LIVING, KITCHEN):
        state, attributes = shown(home, f"sensor.cave_{entity.split('.')[1]}_link_losses")
        assert (state, attributes["hub_losses"], attributes["last_start"]) == ("0", 1, None)
    bed = trvs[0]
    await lose(home, freezer, bed, length=4 * MIN)
    assert (shown(home)[0], shown(home)[1]["hub_losses"]) == ("1", 1)


async def test_the_hub_is_the_config_entry(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """Two thermostats of one FRITZ!Box drop together: the hub's; two of different boxes do the
    same: each its own."""
    one, two = MockConfigEntry(domain="fritzbox"), MockConfigEntry(domain="fritzbox")
    for box in (one, two):
        box.add_to_hass(hass)
        box.mock_state(hass, ConfigEntryState.LOADED)
    await plain_thermostats(hass, one, BED, LIVING)
    await plain_thermostats(hass, two, KITCHEN)
    rooms = (room("bedroom", BED), room("living_room", LIVING), room("kitchen", KITCHEN))
    await home.start(config(*rooms))
    for entity in (BED, LIVING):
        home.set(entity, STATE_UNAVAILABLE)
    await home.advance(freezer, 2 * MIN)
    assert (shown(home)[0], shown(home)[1]["hub_losses"]) == ("0", 1)
    for entity in (BED, LIVING):
        home.set(entity, "heat", **CLIMATE)
    await home.advance(freezer, MIN)
    for entity in (BED, KITCHEN):
        home.set(entity, STATE_UNAVAILABLE)
    await home.advance(freezer, 2 * MIN)
    assert (shown(home)[0], shown(home)[1]["hub_losses"]) == ("1", 1)
    assert shown(home, "sensor.cave_kitchen_link_losses")[0] == "1"


async def test_a_thermostat_down_on_its_own_before_the_box_fails_is_left_out(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """One thermostat drops on its own, and the box fails 90 seconds later: the others' losses
    are the hub's, the first one's its own."""
    trvs = await started(home, BED, LIVING, KITCHEN)
    bed, living, kitchen = trvs
    bed.set_available(False)
    await home.advance(freezer, 90 * SEC)
    living.set_available(False)
    kitchen.set_available(False)
    await home.advance(freezer, 5 * MIN)
    for trv in trvs:
        trv.set_available(True)
    await home.advance(freezer, MIN)
    assert [
        (shown(home, sensor)[0], shown(home, sensor)[1]["hub_losses"])
        for sensor in (
            SENSOR,
            "sensor.cave_living_room_link_losses",
            "sensor.cave_kitchen_link_losses",
        )
    ] == [("1", 0), ("0", 1), ("0", 1)]


@pytest.mark.parametrize("how", ["missing", "disabled", "removed"])
async def test_a_thermostat_without_a_state_is_left_out_of_the_hubs_comparison(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, how: str
) -> None:
    """A thermostat of the same box that has no state, at the start (not set up yet, or
    disabled) or later (removed), cannot drop with the others: they are the hub's losses."""
    box = MockConfigEntry(domain="fritzbox")
    box.add_to_hass(hass)
    box.mock_state(hass, ConfigEntryState.LOADED)
    await plain_thermostats(hass, box, BED, LIVING)
    if how == "disabled":
        er.async_get(hass).async_get_or_create(
            "climate",
            "fritzbox",
            "kitchen",
            config_entry=box,
            suggested_object_id="kitchen",
            disabled_by=er.RegistryEntryDisabler.USER,
        )
    else:
        await plain_thermostats(hass, box, KITCHEN)
        if how == "missing":
            hass.states.async_remove(KITCHEN)
    rooms = (room("bedroom", BED), room("living_room", LIVING), room("kitchen", KITCHEN))
    await home.start(config(*rooms))
    if how == "removed":
        hass.states.async_remove(KITCHEN)
    await home.advance(freezer, 5 * MIN)
    for entity in (BED, LIVING):
        home.set(entity, STATE_UNAVAILABLE)
    await home.advance(freezer, 2 * MIN)
    assert (shown(home)[0], shown(home)[1]["hub_losses"]) == ("0", 1)


@pytest.mark.parametrize("how", ["at_the_start", "after_unknown"])
async def test_a_thermostat_unavailable_without_a_loss_is_left_out_of_the_hubs_comparison(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, how: str
) -> None:
    """Unavailable at the start, or after ``unknown``: no loss, but down, as with an empty
    battery, so the other two dropping together are the hub's."""
    box = MockConfigEntry(domain="fritzbox")
    box.add_to_hass(hass)
    box.mock_state(hass, ConfigEntryState.LOADED)
    await plain_thermostats(hass, box, BED, LIVING, KITCHEN)
    if how == "at_the_start":
        home.set(KITCHEN, STATE_UNAVAILABLE)
    rooms = (room("bedroom", BED), room("living_room", LIVING), room("kitchen", KITCHEN))
    await home.start(config(*rooms))
    if how == "after_unknown":
        home.set(KITCHEN, "unknown", **CLIMATE)
        await home.settle()
        home.set(KITCHEN, STATE_UNAVAILABLE)
    await home.advance(freezer, 5 * MIN)
    for entity in (BED, LIVING):
        home.set(entity, STATE_UNAVAILABLE)
    await home.advance(freezer, 2 * MIN)
    assert (shown(home)[0], shown(home)[1]["hub_losses"]) == ("0", 1)
    assert shown(home, "sensor.cave_kitchen_link_losses")[1]["hub_losses"] == 0


async def test_a_thermostat_that_joins_the_registry_later_gets_its_group(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The kitchen's thermostat is set up by its integration after cave_heating has started:
    from then on it belongs to its box, so the two others dropping without it are their own
    losses, not the hub's."""
    box = MockConfigEntry(domain="fritzbox")
    box.add_to_hass(hass)
    box.mock_state(hass, ConfigEntryState.LOADED)
    await plain_thermostats(hass, box, BED, LIVING)
    rooms = (room("bedroom", BED), room("living_room", LIVING), room("kitchen", KITCHEN))
    await home.start(config(*rooms))
    await home.advance(freezer, 5 * MIN)
    await plain_thermostats(hass, box, KITCHEN)
    await home.advance(freezer, 5 * MIN)
    for entity in (BED, LIVING):
        home.set(entity, STATE_UNAVAILABLE)
    await home.advance(freezer, 2 * MIN)
    assert (shown(home)[0], shown(home)[1]["hub_losses"]) == ("1", 0)


async def test_a_thermostat_renamed_away_from_the_name_the_file_uses_leaves_its_group(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The kitchen's registry entry is renamed to an ID the file does not name: the watched ID
    belongs to no config entry any more. Its plain state stays here (no integration removes it),
    so only its group tells: the two others dropping are the hub's."""
    box = MockConfigEntry(domain="fritzbox")
    box.add_to_hass(hass)
    box.mock_state(hass, ConfigEntryState.LOADED)
    await plain_thermostats(hass, box, BED, LIVING, KITCHEN)
    rooms = (room("bedroom", BED), room("living_room", LIVING), room("kitchen", KITCHEN))
    await home.start(config(*rooms))
    er.async_get(hass).async_update_entity(KITCHEN, new_entity_id="climate.kitchen_renamed")
    await home.advance(freezer, 5 * MIN)
    assert home.state(KITCHEN).state == "heat"
    for entity in (BED, LIVING):
        home.set(entity, STATE_UNAVAILABLE)
    await home.advance(freezer, 2 * MIN)
    assert (shown(home)[0], shown(home)[1]["hub_losses"]) == ("0", 1)


# --- Time and restarts ----------------------------------------------------------------------


async def test_the_7_and_30_day_windows(home: FakeHome, freezer: FrozenDateTimeFactory) -> None:
    bed, _living = await started(home, BED, LIVING)
    await lose(home, freezer, bed, length=3 * MIN)
    freezer.tick(7 * DAY)
    async_fire_time_changed(home.hass)
    await home.settle()
    state, attributes = shown(home)
    assert (state, attributes["losses_30_days"], attributes["minutes_7_days"]) == ("0", 1, 0.0)
    freezer.tick(23 * DAY)
    async_fire_time_changed(home.hass)
    await home.settle()
    state, attributes = shown(home)
    assert (state, attributes["losses_30_days"], attributes["last_start"]) == ("0", 0, None)


async def test_the_losses_are_kept_across_a_restart(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """The thermostats' own losses and the hub's, each as it was decided."""
    bed, living = await started(home, BED, LIVING)
    await lose(home, freezer, bed, living, length=3 * MIN)
    await lose(home, freezer, bed, length=3 * MIN)
    before = shown(home)
    before_living = shown(home, "sensor.cave_living_room_link_losses")
    assert (before[0], before[1]["hub_losses"]) == ("1", 1)
    await restart(hass, home, freezer, 2 * MIN)
    await running(hass)
    assert shown(home) == before
    assert shown(home, "sensor.cave_living_room_link_losses") == before_living
    assert hass_storage[LINKS_STORAGE_KEY]["data"]["losses"][0]["entity_id"] == BED


async def test_what_changed_just_before_the_integration_stops_is_kept(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The losses are written when the integration is unloaded while Home Assistant runs (a
    reload), not only a few seconds after a change: a loss that ended just before keeps its
    end, and is not taken as lasting."""
    bed, _living = await started(home, BED, LIVING)
    bed.set_available(False)
    await home.advance(freezer, 3 * MIN)
    bed.set_available(True)
    await home.settle()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(2 * MIN)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    state, attributes = shown(home)
    assert (state, attributes["last_minutes"]) == ("1", 3.0)


async def test_a_loss_that_spans_a_restart_counts_once(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    bed, _living = await started(home, BED, LIVING)
    start = home.now()
    bed.set_available(False)
    await home.advance(freezer, 2 * MIN)
    assert shown(home)[0] == "1"
    await restart(hass, home, freezer, 3 * MIN, BED)
    await running(hass)
    await home.advance(freezer, MIN)
    bed.set_available(True)
    await home.advance(freezer, MIN)
    state, attributes = shown(home)
    assert (state, attributes["last_start"], attributes["last_minutes"]) == (
        "1",
        start.isoformat(),
        6.0,
    )


async def test_a_loss_ends_at_a_start_when_its_thermostat_is_back(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The thermostat came back while cave_heating was not loaded: no change is seen, and the
    loss ends when the watch starts and finds it available."""
    bed, _living = await started(home, BED, LIVING)
    start = home.now()
    bed.set_available(False)
    await home.advance(freezer, 2 * MIN)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(3 * MIN)
    bed.set_available(True)
    await home.settle()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    state, attributes = shown(home)
    assert (state, attributes["last_start"], attributes["last_minutes"]) == (
        "1",
        start.isoformat(),
        5.0,
    )


async def test_a_file_that_cannot_be_read_at_a_start_forgets_no_loss(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """Without a valid file nothing is watched, and nothing forgotten: once the file is right
    again, the losses are there."""
    bed, _living = await started(home, BED, LIVING)
    await lose(home, freezer, bed, length=3 * MIN)
    await hass.async_add_executor_job(home.write_applied, "rooms: [")
    await restart(hass, home, freezer, 2 * MIN)
    await running(hass)
    await home.advance(freezer, MIN)
    await home.reload(config(room("bedroom", BED), room("living_room", LIVING)))
    state, attributes = shown(home)
    assert (state, attributes["last_minutes"]) == ("1", 3.0)


@pytest.mark.parametrize(
    "stored",
    [
        {"version": 2, "minor_version": 1, "data": {"losses": []}},
        {"version": 0, "minor_version": 1, "data": {"losses": []}},
        {"minor_version": 1, "data": {"losses": []}},
    ],
    ids=["newer_version", "older_version", "no_version"],
)
async def test_a_damaged_storage_file_starts_the_count_anew(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
    stored: dict[str, Any],
) -> None:
    """A file Home Assistant cannot read keeps neither the integration nor the count from
    starting."""
    hass_storage[LINKS_STORAGE_KEY] = {"key": LINKS_STORAGE_KEY, **stored}
    bed, _living = await started(home, BED, LIVING)
    assert shown(home)[0] == "0"
    assert "cannot read cave_heating.link_losses of its stored state" in caplog.text
    issue = ir.async_get(home.hass).async_get_issue(DOMAIN, "stored_state_unreadable")
    assert issue is not None
    assert "- cave_heating.link_losses (" in (issue.translation_placeholders or {})["parts"]
    await lose(home, freezer, bed, length=3 * MIN)
    assert shown(home)[0] == "1"


async def test_after_the_integration_stops_the_watch_follows_nothing(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """Neither the thermostats' states, nor its timer, nor the registry reach the stopped watch.

    The registry's listeners are counted between two runs of the integration: Home Assistant
    keeps one of its own once anything has followed the registry."""
    bed, living = await started(home, BED, LIVING)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    before = hass.bus.async_listeners().get(er.EVENT_ENTITY_REGISTRY_UPDATED, 0)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    links = home.runtime().links
    bed.set_available(False)
    await home.advance(freezer, 10 * SEC)  # a loss not decided yet: its timer is set
    assert await hass.config_entries.async_unload(entry.entry_id)
    losses = links.log.to_dict()
    assert [loss["hub"] for loss in losses["losses"]] == [None]
    bed.set_available(True)
    living.set_available(False)
    await home.advance(freezer, 5 * MIN)
    assert links.log.to_dict() == losses
    assert hass.bus.async_listeners().get(er.EVENT_ENTITY_REGISTRY_UPDATED, 0) == before


async def test_the_controllers_state_is_written_even_if_the_watch_cannot_stop(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The controller stops first, so a failure of the watch's stop loses none of its state."""
    await started(home, BED, LIVING)

    async def broken(_watch: LinkWatch) -> None:
        raise RuntimeError("the link watch cannot stop")

    monkeypatch.setattr(LinkWatch, "async_stop", broken)
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.cave_home_mode", "option": "away"},
        blocking=True,
    )
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert not await hass.config_entries.async_unload(entry.entry_id)
    assert hass_storage[STORAGE_KEY]["data"]["home"]["mode"] == "away"
