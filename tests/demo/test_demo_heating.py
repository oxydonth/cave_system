"""``sim/demo/heating.yaml`` fits the simulated demo home.

Every entity the file names must be one the simulators produce in Home Assistant, with the
settings values the devices offer, or one that ``cave demo`` creates through the bootstrap (the
rooms' schedules and the presence switch). The file must be valid, cover both device families,
and its timings must leave the end-to-end scenarios room to work.
"""

from datetime import timedelta
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant

from cave_ops.commands.demo import HEATING, PRESENCE_SWITCH
from cave_sim.home import load_home
from cave_sim.testing import DEMO_HOME
from custom_components.cave_heating.schema import load_file

REPO = Path(__file__).resolve().parents[2]


def test_the_demo_command_applies_this_file() -> None:
    assert REPO / HEATING == REPO / "sim" / "demo" / "heating.yaml"
    assert (REPO / HEATING).is_file()


def test_the_file_is_valid_and_covers_both_device_families() -> None:
    config = load_file(REPO / HEATING)

    thermostats = {trv.entity for room in config.rooms for trv in room.trvs}
    assert thermostats == {
        "climate.wohnzimmer_heizung_fenster",  # TRV-ZBT
        "climate.wohnzimmer_heizung_tuer",  # TRVZB
        "climate.schlafzimmer_heizung",  # BTH-RA
        "climate.bad_heizung",  # FRITZ!Smart Thermo 302
        "climate.flur_heizung",  # FRITZ!Smart Thermo 302, a room with nothing else
    }
    (hall,) = (room for room in config.rooms if room.id == "hall")
    assert (hall.temperature_sensor, hall.humidity_sensor, hall.windows, hall.schedule) == (
        None,
        None,
        (),
        None,
    )
    assert config.presence == (PRESENCE_SWITCH[0],)


def test_the_timings_suit_the_scenarios() -> None:
    timing = load_file(REPO / HEATING).timing

    # Seconds, not minutes: the end-to-end scenarios wait for them.
    assert timing.confirm_timeout <= timedelta(seconds=30)
    assert timing.manual_settle <= timedelta(seconds=10)
    # A slow FRITZ! thermostat is confirmed by the box's next poll (every 30 s) at the latest.
    assert timing.confirm_timeout_slow > timedelta(seconds=30) + timing.confirm_timeout


async def test_every_entity_it_names_is_produced_by_the_simulators(
    hass: HomeAssistant, simulated_home: Any
) -> None:
    config = load_file(REPO / HEATING)
    await simulated_home(DEMO_HOME)

    created_by_bootstrap = {room.schedule for room in config.rooms if room.schedule}
    created_by_bootstrap.add(PRESENCE_SWITCH[0])
    named = {entity for room in config.rooms for entity, _ in room.entities()}
    named |= set(config.presence)
    for watched in config.watched_rooms:
        named |= {watched.temperature_sensor, watched.humidity_sensor}
    assert config.outdoor_humidity is not None
    named.add(config.outdoor_humidity)
    assert config.outdoor_temperature is not None, "the demo shows the summer mode"
    named.add(config.outdoor_temperature)

    missing = sorted(
        entity for entity in named - created_by_bootstrap if hass.states.get(entity) is None
    )
    assert missing == []
    assert all(
        entity.startswith(("schedule.", "input_boolean.")) for entity in created_by_bootstrap
    )


async def test_every_setting_is_a_value_the_device_offers(
    hass: HomeAssistant, simulated_home: Any
) -> None:
    config = load_file(REPO / HEATING)
    await simulated_home(DEMO_HOME)

    checked = 0
    for room in config.rooms:
        for trv in room.trvs:
            for entity_id, value in trv.settings.items():
                state = hass.states.get(entity_id)
                assert state is not None, entity_id
                if entity_id.startswith("select."):
                    assert value in state.attributes["options"], (entity_id, value)
                else:
                    assert entity_id.startswith("switch.")
                    assert value in ("on", "off"), (entity_id, value)
                checked += 1
    assert checked == 5


def test_the_summer_mode_runs_on_the_simulators_outdoor_sensor_in_days_of_seconds() -> None:
    """Concept section 5.7: the demo never asks Met.no; its outdoor temperature is the
    simulator's sensor, and its days are short enough for the end-to-end scenarios, but longer
    than twice a restart of Home Assistant, so that a restart within a day keeps the day."""
    config = load_file(REPO / HEATING)
    sensor = load_home(DEMO_HOME).outdoor_sensor
    assert sensor is not None
    assert config.outdoor_temperature == f"sensor.{sensor.object_id}_temperature"
    assert config.outdoor_temperature == "sensor.balkon_temperature"
    assert config.summer is not None
    timing = config.timing
    assert timedelta(seconds=60) <= timing.summer_day <= timedelta(minutes=2)
    assert timing.summer_day * (1 - config.summer.min_coverage) >= timedelta(seconds=45)
    # The sensor reports every 60 seconds: it is stale only when it has stopped.
    assert timing.outdoor_stale > timedelta(seconds=60)


def test_the_insights_count_the_fritz_window_detection_in_days_that_end_while_it_runs() -> None:
    """Concept section 5.8: the FRITZ! rooms' thermostats' own window detection counts as
    windows, and days end while the demo runs but are long enough for a window opened for a
    few minutes to reach a tenth of an hour (tests/e2e)."""
    config = load_file(REPO / HEATING)
    assert config.insights is not None
    assert {room.id: room.window_detection for room in config.rooms} == {
        "living_room": (),
        "bedroom": (),
        "bathroom": ("binary_sensor.bad_heizung_open_window_detected",),
        "hall": ("binary_sensor.flur_heizung_open_window_detected",),
    }
    assert timedelta(minutes=30) <= config.timing.insights_day <= timedelta(hours=2)


def test_the_pre_heat_learns_in_every_room_with_a_schedule_entity() -> None:
    """Concept section 5.9: the demo shows the pre-heat's switch and sensors; the hall, without
    a schedule, takes no part."""
    config = load_file(REPO / HEATING)
    assert config.preheat is not None
    assert {room.id: room.takes_part for room in config.rooms} == {
        "living_room": True,
        "bedroom": True,
        "bathroom": True,
        "hall": False,
    }
