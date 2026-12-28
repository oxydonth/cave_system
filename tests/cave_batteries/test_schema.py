"""batteries.yaml: what is taken and what is refused, by field. Invented entities."""

from __future__ import annotations

from datetime import time

import pytest

from custom_components.cave_batteries.schema import BatteryType, ConfigError, load_text
from custom_components.cave_batteries.validate import main


def test_the_version_alone_is_enough() -> None:
    config = load_text("version: 1\n")

    assert (config.time, config.ahead_weeks, config.types) == (time(10, 0), 3, ())


def test_every_key() -> None:
    config = load_text(
        "version: 1\ntime: '18:30'\nahead_weeks: 4\ntypes:\n"
        "  - sensor: sensor.hallway_motion_battery\n    type: CR2032\n"
        "  - sensor: binary_sensor.shed_leak_battery\n    type: AA\n    count: 2\n"
    )

    assert (config.time, config.ahead_weeks) == (time(18, 30), 4)
    assert dict(config.types) == {
        "sensor.hallway_motion_battery": BatteryType("CR2032", 1),
        "binary_sensor.shed_leak_battery": BatteryType("AA", 2),
    }


ENTRY = "version: 1\ntypes:\n  - sensor: sensor.a_battery\n    type: AA\n"


@pytest.mark.parametrize(
    ("text", "field"),
    [
        ("types: []\n", '"version"'),
        ("version: 2\n", '"version"'),
        ("- 1\n", "mapping"),
        ("version: 1\ncolour: red\n", '"colour"'),
        ("version: 1\ntime: '07:59'\n", '"time"'),
        ("version: 1\ntime: '20:01'\n", '"time"'),
        ("version: 1\nahead_weeks: 0\n", '"ahead_weeks"'),
        ("version: 1\nahead_weeks: 9\n", '"ahead_weeks"'),
        ("version: 1\nahead_weeks: true\n", '"ahead_weeks"'),
        ("version: 1\ntypes: yes\n", '"types"'),
        ("version: 1\ntypes: [AA]\n", '"types[0]"'),
        ("version: 1\ntypes:\n  - type: AA\n", '"types[0].sensor"'),
        (ENTRY.replace("sensor.a_battery", "switch.a"), '"types[0].sensor"'),
        (ENTRY + "  - sensor: sensor.a_battery\n    type: AA\n", '"types[1].sensor"'),
        (ENTRY.replace("type: AA", "type: ''"), '"types[0].type"'),
        (ENTRY.replace("type: AA", "type: " + "A" * 21), '"types[0].type"'),
        (ENTRY + "    count: 0\n", '"types[0].count"'),
        (ENTRY + "    count: 21\n", '"types[0].count"'),
        (ENTRY + "    size: big\n", '"types[0].size"'),
        ("version: 1\nversion: 1\n", "line 2"),
        ("version: [\n", "not valid YAML"),
    ],
)
def test_what_is_wrong_is_named(text: str, field: str) -> None:
    with pytest.raises(ConfigError) as raised:
        load_text(text)

    assert field in str(raised.value)


def test_a_time_needs_no_quotes() -> None:
    assert load_text("version: 1\ntime: 18:30\n").time == time(18, 30)


def test_a_number_as_type_is_asked_in_quotes() -> None:
    with pytest.raises(ConfigError) as raised:
        load_text(ENTRY.replace("type: AA", "type: 18650"))

    assert 'put a number in quotes, such as "18650"' in str(raised.value)
    assert load_text(ENTRY.replace("type: AA", 'type: "18650"')).types[0][1].type == "18650"


def test_the_validator(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "batteries.yaml"
    path.write_text(ENTRY)
    assert main([str(path)]) == 0
    assert "1 battery types" in capsys.readouterr().out
    path.write_text("version: 1\nahead_weeks: secret\n")
    assert main([str(path)]) == 1
    assert "secret" not in capsys.readouterr().err
    assert main([]) == 2
