"""The demo home's cooling configuration (``sim/demo/cooling.yaml``): valid against the demo's
heating, naming the demo home's entities, with timings that suit the end-to-end scenarios."""

from datetime import timedelta
from pathlib import Path

from cave_ops.commands.demo import COOLING, COOLING_SWITCHES, HEATING
from cave_sim.home import load_home
from cave_sim.testing import DEMO_HOME
from custom_components.cave_cooling.schema import load_file, load_heating_rooms

REPO = Path(__file__).resolve().parents[2]


def test_the_demo_cooling_is_valid_against_the_demo_heating() -> None:
    config = load_file(REPO / COOLING, load_heating_rooms(REPO / HEATING))
    (room,) = config.rooms
    # The simulated PortaSplit stands in this room (sim/demo/home.yaml).
    home = load_home(DEMO_HOME)
    assert home.portasplit is not None
    assert room.id == home.portasplit.room
    assert room.heating_room == home.portasplit.room
    # The radiators C1 reads are the heating room's own.
    assert config.thermostats(room) == ("climate.schlafzimmer_heizung",)


def test_it_names_the_entities_of_the_midea_integration_and_the_demo_switches() -> None:
    (room,) = load_file(REPO / COOLING, load_heating_rooms(REPO / HEATING)).rooms
    # The Midea integration names its entities after the entry's title, "Air Conditioner", which
    # the demo's first run gives the simulated unit (cave_sim.testing.MIDEA_TITLE).
    assert room.unit == "climate.air_conditioner"
    assert room.silent_switch == "switch.air_conditioner_outdoor_silent_mode"
    assert room.temperature_sensor == "sensor.schlafzimmer_temperature"
    assert (room.schedule, room.quiet_schedule) == tuple(
        entity for entity, _name in COOLING_SWITCHES
    )


def test_the_timings_suit_the_scenarios() -> None:
    (room,) = load_file(REPO / COOLING, load_heating_rooms(REPO / HEATING)).rooms
    timing = room.timing
    # Seconds, not minutes: the end-to-end scenarios wait for them. `min_off` is the validator's
    # least, one minute.
    for value in (
        timing.start_delay,
        timing.min_run,
        timing.confirm_timeout,
        timing.command_spacing,
    ):
        assert value <= timedelta(seconds=30)
    assert timing.min_off == timedelta(minutes=1)
    assert timing.override_max <= timedelta(minutes=5)
    # The unit's report is confirmed within the confirm timeout, and the command spacing keeps
    # two commands apart by more than the simulated unit's window for lost commands (2 s).
    assert timing.command_spacing > timedelta(seconds=2)
