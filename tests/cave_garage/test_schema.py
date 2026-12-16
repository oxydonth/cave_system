"""The format of garage.yaml and its validator (concept section 13.5): every error named by its
field, the defaults, and what rule G9 lets a file name without a light barrier."""

from __future__ import annotations

import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from custom_components.cave_garage import validate
from custom_components.cave_garage.schema import (
    DEFAULT_TRAVEL_TIME,
    ConfigError,
    GarageConfig,
    load_file,
    parse,
)

ROOT = Path(__file__).resolve().parents[2]

MINIMAL: dict[str, Any] = {
    "version": 1,
    "relay": "switch.garage",
    "contact": "binary_sensor.garage_input_0",
    "phones": "device_tracker.max_phone",
}

FULL: dict[str, Any] = {
    **MINIMAL,
    "travel_time": "00:00:20",
    "phones": ["device_tracker.max_phone", "binary_sensor.anna_phone_home_wifi"],
    "arrival": {
        "entity": "device_tracker.max_phone",
        "conditions": ["binary_sensor.max_phone_android_auto"],
        "accept_without_light_barrier": True,
        "settle_time": 45,
        "away_for": "00:15:00",
        "repeat_lock": "01:00:00",
    },
    "open_alert_after": "00:05:00",
    "unreachable_alert_after": 300,
    "open_check": 8,
    "relay_on_max": 4,
}


def errors(data: object) -> list[str]:
    with pytest.raises(ConfigError) as caught:
        parse(data)
    return caught.value.errors


def with_(**changes: Any) -> dict[str, Any]:
    data = {**MINIMAL, **changes}
    return {key: value for key, value in data.items() if value is not None}


def arrival(**changes: Any) -> dict[str, Any]:
    block = {**FULL["arrival"], **changes}
    return {key: value for key, value in block.items() if value is not None}


def test_the_minimal_file_and_its_defaults() -> None:
    config = parse(MINIMAL)
    assert config == GarageConfig(
        relay="switch.garage",
        contact="binary_sensor.garage_input_0",
        phones=("device_tracker.max_phone",),
    )
    assert config.travel_time == DEFAULT_TRAVEL_TIME == timedelta(seconds=60)
    assert config.light_barrier is False
    assert config.arrival is None
    assert config.open_alert_after == timedelta(minutes=10)
    assert config.unreachable_alert_after == timedelta(minutes=10)


def test_every_key() -> None:
    config = parse(FULL)
    assert config.travel_time == timedelta(seconds=20)
    assert config.phones == ("device_tracker.max_phone", "binary_sensor.anna_phone_home_wifi")
    assert config.arrival is not None
    assert config.arrival.entity == "device_tracker.max_phone"
    assert config.arrival.conditions == ("binary_sensor.max_phone_android_auto",)
    assert config.arrival.settle_time == timedelta(seconds=45)
    assert config.arrival.away_for == timedelta(minutes=15)
    assert config.arrival.repeat_lock == timedelta(hours=1)
    assert config.open_alert_after == timedelta(minutes=5)
    assert config.unreachable_alert_after == timedelta(minutes=5)
    assert config.open_check == timedelta(seconds=8)
    assert config.relay_on_max == timedelta(seconds=4)
    assert list(config.entities()) == [
        ("switch.garage", "relay"),
        ("binary_sensor.garage_input_0", "contact"),
        ("device_tracker.max_phone", "phones[0]"),
        ("binary_sensor.anna_phone_home_wifi", "phones[1]"),
        ("device_tracker.max_phone", "arrival.entity"),
        ("binary_sensor.max_phone_android_auto", "arrival.conditions[0]"),
    ]


def test_the_arrival_rule_needs_a_condition_entity() -> None:
    empties: tuple[list[str] | None, ...] = (None, [])
    for empty in empties:
        found = errors(with_(arrival=arrival(conditions=empty)))
        assert any('Field "arrival.conditions"' in e and "no condition entity" in e for e in found)


def test_without_a_light_barrier_arrival_opening_needs_the_owners_acceptance() -> None:
    for value in (None, False, "yes"):
        found = errors(with_(arrival=arrival(accept_without_light_barrier=value)))
        assert any('Field "arrival.accept_without_light_barrier"' in e for e in found)


def test_without_a_light_barrier_a_phone_at_home_is_required() -> None:
    found = errors(with_(phones=None))
    assert any('Field "phones"' in e and "rule G9" in e for e in found)


@pytest.mark.parametrize(
    ("entity", "word"),
    [
        ("person.max", "person entity falls back"),
        ("zone.home", "can be the phone's location"),
        ("input_boolean.max_home", "can be the phone's location"),
        ("sensor.max_phone_wifi_connection", "can be the phone's location"),
    ],
)
@pytest.mark.parametrize("where", ["phones", "arrival.entity"])
def test_without_a_light_barrier_only_the_two_kinds_g9_allows(
    entity: str, word: str, where: str
) -> None:
    data = with_(phones=entity) if where == "phones" else with_(arrival=arrival(entity=entity))
    found = errors(data)
    assert any(f'Field "{where}' in e and word in e and "rule G9" in e for e in found), found


def test_with_a_light_barrier_the_location_and_a_plain_switch_are_allowed() -> None:
    config = parse(
        with_(
            light_barrier=True,
            phones=None,
            arrival={
                "entity": "person.max",
                "conditions": ["input_boolean.car"],
                "max_accuracy": 30,
            },
        )
    )
    assert config.light_barrier
    assert config.phones == ()
    assert config.arrival is not None
    assert config.arrival.max_accuracy == 30
    parse(with_(light_barrier=True, arrival=arrival(entity="input_boolean.demo_phone_home")))


def test_max_accuracy_only_with_a_light_barrier() -> None:
    found = errors(with_(arrival=arrival(max_accuracy=50)))
    assert any('Field "arrival.max_accuracy"' in e for e in found)
    found = errors(with_(light_barrier=True, arrival=arrival(max_accuracy=0)))
    assert any('Field "arrival.max_accuracy"' in e for e in found)


@pytest.mark.parametrize(
    ("data", "field"),
    [
        (with_(relay=None), "relay"),
        (with_(contact=None), "contact"),
        (with_(relay="binary_sensor.garage"), "relay"),
        (with_(contact="switch.garage"), "contact"),
        (with_(relay="switch.cave_garage_arrival_opening"), "relay"),
        (with_(relay="not an entity"), "relay"),
        (with_(travel_time=0), "travel_time"),
        (with_(travel_time=121), "travel_time"),
        (with_(travel_time="20 s"), "travel_time"),
        (with_(light_barrier="no"), "light_barrier"),
        (with_(open_alert_after=-1), "open_alert_after"),
        (with_(relay_on_max=1), "relay_on_max"),
        (with_(open_check=61), "open_check"),
        (with_(phones=["device_tracker.a", "device_tracker.a"]), "phones[1]"),
        (with_(phones=5), "phones"),
        (with_(arrival="device_tracker.max_phone"), "arrival"),
        (with_(arrival=arrival(entity=None)), "arrival.entity"),
        (with_(arrival=arrival(conditions=["sensor.car"])), "arrival.conditions[0]"),
        (
            with_(
                light_barrier=True,
                arrival={"entity": "input_boolean.car", "conditions": ["input_boolean.car"]},
            ),
            "arrival.conditions",
        ),
        (with_(arrival=arrival(settle_time=0)), "arrival.settle_time"),
        (with_(arrival=arrival(settle_time=601)), "arrival.settle_time"),
        (with_(arrival=arrival(away_for="ten minutes")), "arrival.away_for"),
        (with_(arrival=arrival(repeat_lock=None, typo=1)), "arrival.typo"),
        (with_(colour="red"), "colour"),
    ],
)
def test_each_error_names_its_field(data: dict[str, Any], field: str) -> None:
    found = errors(data)
    assert any(f'Field "{field}"' in e for e in found), found
    assert all(e.endswith(".") and "\n" not in e for e in found)


def test_every_error_at_once() -> None:
    found = errors({"version": 1, "relay": "light.x", "travel_time": 0, "colour": 1})
    assert len(found) >= 4


@pytest.mark.parametrize(
    "data", [None, [], "garage", {"version": 2}, {"version": "1"}, {"version": True}]
)
def test_unusable_files(data: object) -> None:
    assert errors(data)


def test_reading_files(tmp_path: Path) -> None:
    path = tmp_path / "garage.yaml"
    assert "does not exist" in "".join(_load_errors(path))
    path.write_text("version: 1\nversion: 1\n")
    assert "twice" in "".join(_load_errors(path))
    path.write_text("version: 1\n  relay: [\n")
    assert "not valid YAML" in "".join(_load_errors(path))
    # A duration without quotes stays what it says, not a base-60 number.
    path.write_text(yaml.safe_dump({**MINIMAL, "open_alert_after": "00:12"}))
    path.write_text(path.read_text().replace("'00:12'", "00:12"))
    assert load_file(path).open_alert_after == timedelta(minutes=12)


def _load_errors(path: Path) -> list[str]:
    with pytest.raises(ConfigError) as caught:
        load_file(path)
    return caught.value.errors


def test_the_validator_exit_status_and_messages(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "garage.yaml"
    path.write_text(yaml.safe_dump(FULL))
    assert validate.main([str(path)]) == validate.EXIT_VALID
    out = capsys.readouterr().out
    assert "is valid" in out
    assert "no light barrier" in out
    path.write_text(yaml.safe_dump(with_(arrival=arrival(conditions=None))))
    assert validate.main([str(path)]) == validate.EXIT_INVALID
    err = capsys.readouterr().err.splitlines()
    assert err[0].endswith("is not valid (1 problem):")
    assert 'Field "arrival.conditions"' in err[1]
    assert validate.main([]) == validate.EXIT_USAGE


def test_the_validator_runs_as_a_module_from_the_configuration_directory(tmp_path: Path) -> None:
    """As ``cave apply`` runs it: ``python -m custom_components.cave_garage.validate``."""
    path = tmp_path / "garage.yaml"
    path.write_text(yaml.safe_dump(MINIMAL))
    result = subprocess.run(
        [sys.executable, "-m", "custom_components.cave_garage.validate", str(path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "is valid" in result.stdout


@pytest.mark.parametrize(
    ("data", "field"),
    [
        (with_(travel_time=4), "travel_time"),
        (with_(arrival=arrival(away_for=59)), "arrival.away_for"),
        (with_(arrival=arrival(repeat_lock=119)), "arrival.repeat_lock"),
        (with_(arrival=arrival(settle_time=121)), "arrival.settle_time"),
        (with_(relay_on_max=2), "relay_on_max"),
        (with_(travel_time=6, open_check=7), "open_check"),
    ],
)
def test_lower_and_upper_bounds(data: dict[str, Any], field: str) -> None:
    """Round 1 of the review: values that would empty a rule by configuration are refused."""
    assert any(f'Field "{field}"' in e for e in errors(data))


def test_the_open_check_default_is_held_to_a_short_travel_time() -> None:
    assert parse(with_(travel_time=5)).open_check == timedelta(seconds=5)
    assert parse(with_(travel_time=20)).open_check == timedelta(seconds=10)
    assert parse(with_(travel_time=20, open_check=3)).open_check == timedelta(seconds=3)


@pytest.mark.parametrize("field", ["relay", "contact", "phones"])
def test_an_id_with_a_trailing_newline_is_refused(field: str) -> None:
    """IDs are matched as a whole: a value with a trailing newline is refused."""
    value = MINIMAL[field]
    parse(with_(**{field: value}))
    found = errors(with_(**{field: f"{value}\n"}))
    assert any(f'Field "{field}' in e and repr(f"{value}\n") in e for e in found)


def test_an_arrival_entity_with_a_trailing_newline_is_refused() -> None:
    value = FULL["arrival"]["entity"]
    parse({**FULL, "arrival": arrival(entity=value)})
    found = errors({**FULL, "arrival": arrival(entity=f"{value}\n")})
    assert any('Field "arrival.entity"' in e and repr(f"{value}\n") in e for e in found)
