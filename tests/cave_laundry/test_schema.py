"""laundry.yaml: what it may say, its defaults, and that every error names its field (concept
section 17.4); and the validator ``./cave apply`` runs."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from custom_components.cave_laundry import validate
from custom_components.cave_laundry.schema import DEFAULTS, ConfigError, load_file, parse

WASHER: dict[str, Any] = {
    "id": "washing_machine",
    "name": "Waschmaschine",
    "power": "sensor.waschmaschine_power",
    "energy": "sensor.waschmaschine_energy",
    "switch": "switch.waschmaschine",
    "max_power": 3680,
}
DRYER: dict[str, Any] = {
    "id": "dryer",
    "name": "Trockner",
    "power": "sensor.trockner_power",
    "max_power": 2300,
}


def errors(data: object) -> list[str]:
    with pytest.raises(ConfigError) as caught:
        parse(data)
    return caught.value.errors


def file(machines: list[dict[str, Any]], **top: Any) -> dict[str, Any]:
    return {"version": 1, "machines": machines, **top}


def test_a_minimal_file_takes_each_kinds_defaults() -> None:
    config = parse(file([WASHER, DRYER]))
    washer, dryer = config.machines
    assert config.refresh == timedelta(minutes=2)
    assert washer.kind == "washing_machine"
    assert washer.thresholds == DEFAULTS["washing_machine"]
    assert dryer.thresholds == DEFAULTS["dryer"]
    assert dryer.energy is None
    assert dryer.switch is None
    assert config.switches == ("switch.waschmaschine",)
    # The dryer's start lies above what its crease protection draws (L2).
    assert dryer.thresholds.start_power > 150


def test_the_defaults_that_depend_on_the_hold_follow_refresh() -> None:
    """A fast plug (refresh 10 s, as a Shelly reports) gets the washing machine's ignore_short of
    half a refresh, shorter than a drum turn, and the dryer's of a crease turn held for a refresh;
    a slow one (10 minutes) gets a stop_after longer than a pause as it is seen. Every default
    passes the file's own rule that ignore_short is shorter than stop_after."""
    fast = parse(file([WASHER, DRYER], refresh=10))
    washer, dryer = (machine.thresholds for machine in fast.machines)
    assert washer.ignore_short == timedelta(seconds=5)
    assert washer.stop_after == timedelta(minutes=10)
    assert dryer.ignore_short == timedelta(seconds=70)
    assert dryer.stop_after == timedelta(minutes=5)
    slow = parse(file([WASHER, DRYER], refresh="00:10:00"))
    washer, dryer = (machine.thresholds for machine in slow.machines)
    assert washer.ignore_short == timedelta(minutes=5)
    assert washer.stop_after == timedelta(minutes=19, seconds=30)
    assert dryer.ignore_short == timedelta(minutes=11)
    assert dryer.stop_after == timedelta(minutes=13)
    assert parse(file([WASHER, DRYER])).machines[0].thresholds == DEFAULTS["washing_machine"]
    problems = errors(file([{**DRYER, "stop_after": "00:05:00"}], refresh="00:10:00"))
    assert problems == [
        'Field "machines[0].ignore_short": must be shorter than stop_after (300 seconds), but is '
        "660 seconds (its default for this refresh)."
    ]


def test_any_power_sensor_and_every_key_can_be_given() -> None:
    """A Shelly plug's entities, or any other make's: only the domain is checked."""
    machine = {
        "id": "keller",
        "name": "Keller",
        "kind": "dryer",
        "power": "sensor.shelly_plug_m_gen3_power",
        "energy": "sensor.shelly_plug_m_gen3_energy",
        "switch": "switch.shelly_plug_m_gen3",
        "max_power": 2990,
        "start_power": 250,
        "start_after": "00:02:00",
        "stop_power": 3.5,
        "stop_after": 420,
        "min_run": "00:20",
        "ignore_short": "00:02:30",
        "remind_after": "01:00:00",
        "off_power": 1.5,
    }
    config = parse(file([machine], refresh=10))
    (only,) = config.machines
    assert config.refresh == timedelta(seconds=10)
    assert only.kind == "dryer"
    assert only.max_power == 2990
    limits = only.thresholds
    assert limits.start_power == 250
    assert limits.start_after == timedelta(minutes=2)
    assert limits.stop_power == 3.5
    assert limits.stop_after == timedelta(minutes=7)
    assert limits.min_run == timedelta(minutes=20)
    assert limits.ignore_short == timedelta(seconds=150)
    assert limits.remind_after == timedelta(hours=1)
    assert limits.off_power == 1.5


@pytest.mark.parametrize(
    ("change", "field", "says"),
    [
        ({"id": "Washer"}, "machines[0].id", "lower-case letters"),
        ({"id": None}, "machines[0].id", "is required"),
        ({"name": ""}, "machines[0].name", "is required"),
        ({"id": "keller"}, "machines[0].kind", "neither washing_machine nor dryer"),
        ({"kind": "oven"}, "machines[0].kind", "washing_machine or dryer"),
        ({"power": None}, "machines[0].power", "must be an entity ID"),
        ({"power": "switch.waschmaschine_power"}, "machines[0].power", "domain sensor"),
        ({"energy": "binary_sensor.x"}, "machines[0].energy", "domain sensor"),
        ({"switch": "light.waschmaschine"}, "machines[0].switch", "domain switch"),
        ({"power": "sensor.cave_laundry_washing_machine"}, "machines[0].power", "the system"),
        ({"max_power": None}, "machines[0].max_power", "a power in watts"),
        ({"max_power": 5000}, "machines[0].max_power", "at most 3680 W"),
        ({"max_power": True}, "machines[0].max_power", "a power in watts"),
        ({"start_power": 3}, "machines[0].start_power", "above stop_power"),
        ({"start_power": 3680}, "machines[0].start_power", "below max_power"),
        ({"stop_power": 0}, "machines[0].stop_power", "above 0 W"),
        ({"off_power": 0}, "machines[0].off_power", "above 0 W"),
        ({"off_power": -1}, "machines[0].off_power", "above 0 W"),
        ({"off_power": "low"}, "machines[0].off_power", "a power in watts"),
        ({"off_power": 5}, "machines[0].off_power", "below stop_power (5 W), but is 5 W"),
        ({"off_power": 3, "stop_power": 2}, "machines[0].off_power", "below stop_power (2 W)"),
        ({"stop_after": 30}, "machines[0].stop_after", "between 60 and 7200 seconds"),
        ({"min_run": "7:00:00"}, "machines[0].min_run", "between 60 and 21600 seconds"),
        ({"remind_after": "00:01:00"}, "machines[0].remind_after", "between 300 and"),
        ({"start_after": "soon"}, "machines[0].start_after", "must be a duration"),
        ({"ignore_short": "00:10:00"}, "machines[0].ignore_short", "shorter than stop_after"),
        ({"colour": "white"}, "machines[0].colour", "is not a known field"),
    ],
)
def test_each_error_names_its_field(change: dict[str, Any], field: str, says: str) -> None:
    problems = errors(file([{**WASHER, **change}]))
    named = [problem for problem in problems if f'Field "{field}"' in problem]
    assert named, problems
    assert says in named[0]


def test_errors_of_the_whole_file_name_their_field() -> None:
    assert errors(None) == ['The file is empty; it needs at least "version: 1" and "machines".']
    assert 'Field "version"' in errors({"machines": [WASHER]})[0]
    assert "version 2 is not supported" in errors(file([WASHER], version=2))[0]
    assert 'Field "machines"' in errors(file([]))[0]
    assert 'Field "refresh"' in errors(file([WASHER], refresh=1))[0]
    assert 'Field "dryers"' in errors(file([WASHER], dryers=[]))[0]
    twice = errors(file([WASHER, {**WASHER, "name": "Zweite"}]))
    assert any('Field "machines[1].id"' in problem for problem in twice)
    shared = errors(file([WASHER, {**DRYER, "power": WASHER["power"]}]))
    assert shared == [
        'Field "machines[1].power": "sensor.waschmaschine_power" is named by machines[0].power too.'
    ]


def test_every_problem_is_listed_at_once() -> None:
    problems = errors(file([{"id": "keller", "max_power": 9000}, "dryer"]))
    fields = {problem.split('"')[1] for problem in problems}
    assert fields == {
        "machines[0].name",
        "machines[0].kind",
        "machines[0].power",
        "machines[0].max_power",
        "machines[1]",
    }


def test_the_file_is_read_strictly(tmp_path: Path) -> None:
    path = tmp_path / "laundry.yaml"
    path.write_text("version: 1\nversion: 1\nmachines: []\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="found the key 'version' twice"):
        load_file(path)
    # A duration without quotes stays the duration it says, not a base-60 number.
    path.write_text(
        "version: 1\nmachines:\n  - id: dryer\n    name: T\n    power: sensor.t\n"
        "    max_power: 2300\n    stop_after: 0:20\n",
        encoding="utf-8",
    )
    assert load_file(path).machines[0].thresholds.stop_after == timedelta(minutes=20)
    with pytest.raises(ConfigError, match="does not exist"):
        load_file(tmp_path / "missing.yaml")


def test_the_validator_says_valid_or_lists_every_problem(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    good = tmp_path / "laundry.yaml"
    good.write_text(yaml.safe_dump(file([WASHER, DRYER])), encoding="utf-8")
    assert validate.main([str(good)]) == validate.EXIT_VALID
    out = capsys.readouterr().out
    assert (
        "is valid: version 1, 2 machines: Waschmaschine (washing_machine), Trockner (dryer)" in out
    )
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(file([{**WASHER, "max_power": 1}])), encoding="utf-8")
    assert validate.main([str(bad)]) == validate.EXIT_INVALID
    err = capsys.readouterr().err
    assert f"{bad} is not valid (1 problem):" in err
    assert 'Field "machines[0].max_power"' in err
    assert validate.main([]) == validate.EXIT_USAGE
