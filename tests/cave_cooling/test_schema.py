"""cooling.yaml: what is accepted, and every refusal naming its room and field (concept 14.5)."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from custom_components.cave_cooling import validate
from custom_components.cave_cooling.schema import (
    HEATING_VERSION,
    ConfigError,
    HeatingRoom,
    Timing,
    heating_rooms,
    load_file,
    load_heating_rooms,
    parse,
)
from custom_components.cave_heating.schema import CURRENT_VERSION

HEATING = (
    HeatingRoom("bedroom", "Schlafzimmer", ("climate.bedroom_radiator",)),
    HeatingRoom("living_room", "Wohnzimmer", ("climate.living_1", "climate.living_2")),
)
ROOM: dict[str, Any] = {"id": "bedroom", "name": "Schlafzimmer", "unit": "climate.air_conditioner"}


def errors(data: Any) -> list[str]:
    """Every problem, in lower case for the comparisons (each sentence starts capitalised)."""
    with pytest.raises(ConfigError) as caught:
        parse(data, HEATING)
    return [error.lower() for error in caught.value.errors]


def test_a_minimal_file_takes_every_default() -> None:
    config = parse({"version": 1, "rooms": [ROOM]}, HEATING)
    room = config.rooms[0]
    assert room.target == 25.0
    assert room.timing == Timing()
    assert room.heating_room is None
    # A room without a heating room is checked against every thermostat of the home (C1).
    assert config.thermostats(room) == (
        "climate.bedroom_radiator",
        "climate.living_1",
        "climate.living_2",
    )


def test_an_empty_room_list_is_valid() -> None:
    assert parse({"version": 1, "rooms": []}, HEATING).rooms == ()


def test_a_full_room_with_timing_at_both_levels() -> None:
    config = parse(
        {
            "version": 1,
            "timing": {"start_delay": "00:10:00", "min_run": 300},
            "rooms": [
                {
                    **ROOM,
                    "target": 24.5,
                    "silent_switch": "switch.air_conditioner_outdoor_silent_mode",
                    "temperature_sensor": "sensor.bedroom_temperature",
                    "heating_room": "bedroom",
                    "schedule": "schedule.bedroom_cooling",
                    "quiet_schedule": "schedule.bedroom_quiet",
                    "timing": {"min_run": "00:20:00", "unit_step": 0.5},
                }
            ],
        },
        HEATING,
    )
    room = config.rooms[0]
    assert room.timing.start_delay == timedelta(minutes=10)
    assert room.timing.min_run == timedelta(minutes=20)
    assert room.timing.unit_step == 0.5
    assert config.thermostats(room) == ("climate.bedroom_radiator",)


def test_a_unit_that_is_not_a_climate_entity_is_refused() -> None:
    (message,) = errors({"version": 1, "rooms": [{**ROOM, "unit": "switch.air_conditioner"}]})
    assert 'room "bedroom" (rooms[0]), field "unit"' in message
    assert "climate" in message


def test_a_heating_room_heating_yaml_does_not_have_is_refused() -> None:
    (message,) = errors({"version": 1, "rooms": [{**ROOM, "heating_room": "attic"}]})
    assert 'field "heating_room"' in message
    assert '"attic" is not a room of heating.yaml' in message
    assert '"bedroom", "living_room"' in message


def test_two_rooms_with_one_unit_are_refused() -> None:
    (message,) = errors({"version": 1, "rooms": [ROOM, {**ROOM, "id": "office", "name": "Büro"}]})
    assert 'room "office" (rooms[1]), field "unit"' in message
    assert 'already the unit of room "bedroom"' in message


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("start_above", 6),
        ("stop_below", -1),
        ("setpoint_offset", "x"),
        ("unit_step", 0.25),
        ("start_delay", 7201),
        ("start_delay", 0),
        ("min_run", 0),
        ("min_off", 59),
        ("command_spacing", 0),
        ("min_run", "03:00:00"),
        ("max_starts_per_hour", 0),
        ("max_starts_per_hour", 13),
        ("override_max", 0),
        ("confirm_timeout", "01:00:00"),
        ("resend_attempts", 6),
        ("command_budget_per_hour", 61),
        ("command_spacing", 61),
        ("sensor_stale", True),
    ],
)
def test_a_timing_value_out_of_range_is_refused(key: str, value: Any) -> None:
    (message,) = errors({"version": 1, "timing": {key: value}, "rooms": []})
    assert f'field "timing.{key}"' in message
    (message,) = errors({"version": 1, "rooms": [{**ROOM, "timing": {key: value}}]})
    assert f'room "bedroom" (rooms[0]), field "timing.{key}"' in message


def test_start_and_stop_thresholds_may_not_both_be_zero() -> None:
    (message,) = errors({"version": 1, "timing": {"start_above": 0, "stop_below": 0}, "rooms": []})
    assert "same temperature" in message


def test_every_problem_is_listed_at_once() -> None:
    found = errors(
        {
            "version": 1,
            "colour": "blue",
            "rooms": [
                {"id": "Bad Id", "unit": "light.x", "target": 40, "schedule": "x"},
                {**ROOM, "heating_room": "attic", "timing": {"nope": 1}},
            ],
        }
    )
    text = "\n".join(found)
    for part in (
        'field "colour"',
        'field "id"',
        'field "name": is required',
        'field "unit"',
        'field "target"',
        'field "schedule"',
        'field "heating_room"',
        'field "timing.nope"',
    ):
        assert part in text, part


@pytest.mark.parametrize(
    "unit",
    ["climate.cave_bedroom", "climate.cave_cooling_bedroom", "climate.bedroom_radiator"],
)
def test_the_unit_cannot_be_a_heating_or_cooling_entity_or_a_radiator(unit: str) -> None:
    (message,) = errors({"version": 1, "rooms": [{**ROOM, "unit": unit}]})
    assert 'field "unit"' in message


def test_a_target_outside_the_range_or_steps_is_refused() -> None:
    for target in (15.5, 30.5, 24.3, True, "25"):
        (message,) = errors({"version": 1, "rooms": [{**ROOM, "target": target}]})
        assert 'field "target"' in message


def test_quiet_schedule_must_differ_from_schedule() -> None:
    (message,) = errors(
        {
            "version": 1,
            "rooms": [{**ROOM, "schedule": "schedule.x", "quiet_schedule": "schedule.x"}],
        }
    )
    assert 'field "quiet_schedule"' in message


def test_versions() -> None:
    assert "version 2 is not supported" in errors({"version": 2, "rooms": []})[0]
    assert "whole number" in errors({"rooms": []})[0]
    assert "empty" in errors(None)[0]


def test_heating_rooms_reads_ids_names_and_thermostats_only() -> None:
    data = {
        "version": 1,
        "rooms": [
            {"id": "bedroom", "name": " Schlafzimmer ", "trvs": [{"entity": "climate.a"}]},
            {"id": "bath", "trvs": [{"entity": "climate.b"}, {"entity": "climate.b"}, "junk"]},
            "junk",
        ],
    }
    assert heating_rooms(data) == (
        HeatingRoom("bedroom", "Schlafzimmer", ("climate.a",)),
        HeatingRoom("bath", "bath", ("climate.b",)),
    )
    assert heating_rooms(None) == ()


def test_duplicate_keys_and_sexagesimal_durations(tmp_path: Path) -> None:
    path = tmp_path / "cooling.yaml"
    path.write_text("version: 1\nversion: 1\nrooms: []\n")
    with pytest.raises(ConfigError, match="twice"):
        load_file(path, HEATING)
    path.write_text("version: 1\ntiming:\n  start_delay: 00:10\nrooms: []\n")
    # 00:10 is ten minutes, not 600 read as a base-60 number of seconds.
    assert load_file(path, HEATING).rooms == ()
    path.write_text(
        "version: 1\ntiming:\n  start_delay: 00:10\nrooms:\n  - "
        + yaml.safe_dump(ROOM, default_flow_style=True)
        + "\n"
    )
    assert load_file(path, HEATING).rooms[0].timing.start_delay == timedelta(minutes=10)


def test_the_validator_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    heating = tmp_path / "heating.yaml"
    heating.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "rooms": [{"id": "bedroom", "name": "S", "trvs": [{"entity": "climate.r"}]}],
            }
        )
    )
    cooling = tmp_path / "cooling.yaml"
    cooling.write_text(
        yaml.safe_dump({"version": 1, "rooms": [{**ROOM, "heating_room": "bedroom"}]})
    )
    assert validate.main([str(cooling), "--heating", str(heating)]) == validate.EXIT_VALID
    assert "1 cooled room (bedroom)" in capsys.readouterr().out
    cooling.write_text(yaml.safe_dump({"version": 1, "rooms": [{**ROOM, "heating_room": "attic"}]}))
    assert validate.main([str(cooling), "--heating", str(heating)]) == validate.EXIT_INVALID
    err = capsys.readouterr().err
    assert "is not valid (1 problem)" in err
    assert 'field "heating_room"' in err
    assert validate.main([]) == validate.EXIT_USAGE
    assert validate.main([str(cooling), "--heating"]) == validate.EXIT_USAGE


@pytest.mark.parametrize(
    ("field", "value"), [("id", "bedroom"), ("unit", "climate.air_conditioner")]
)
def test_an_id_with_a_trailing_newline_is_refused(field: str, value: str) -> None:
    """IDs are matched as a whole: a value with a trailing newline is refused."""
    parse({"version": 1, "rooms": [{**ROOM, field: value}]}, HEATING)
    found = errors({"version": 1, "rooms": [{**ROOM, field: f"{value}\n"}]})
    assert any(repr(f"{value}\n") in error for error in found)


@pytest.mark.parametrize("version", ["version: 2\n", "version: true\n", ""])
def test_a_heating_yaml_of_an_unknown_version_is_refused(tmp_path: Path, version: str) -> None:
    """Its thermostats might be named another way, and rule C1 would have none to look at."""
    path = tmp_path / "heating.yaml"
    path.write_text(f"{version}rooms: [{{id: office, trvs: [{{entity: climate.a}}]}}]\n")

    with pytest.raises(ConfigError, match=r"version .* is not supported"):
        load_heating_rooms(path)


def test_the_known_heating_versions_are_the_heatings_own() -> None:
    assert HEATING_VERSION == CURRENT_VERSION
