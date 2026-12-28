"""The demo runs every optional block of ``heating.yaml`` and every optional file, or says why
not (``tests.docs.contracts.LEFT_OUT``), and what it has of them is valid and fits together."""

from collections.abc import Collection
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml
from homeassistant.util import slugify

from cave_ops import integrations
from cave_ops.commands.demo import (
    CALENDAR,
    CAMERA_DETECTION,
    CAMERA_MOTION,
    DEMO_TV,
    GUEST_SWITCH,
    TEMPLATES,
    TODO_LIST,
    demo_calendar,
)
from custom_components.cave_batteries.schema import load_file as load_batteries
from custom_components.cave_heating import schema
from tests.docs import contracts
from tests.e2e import demo_optional
from tools import cameras, household, render_dashboard, tv

REPO = Path(__file__).resolve().parents[2]
DEMO = REPO / "sim" / "demo"


def missing_blocks(keys: Collection[str], demo: Collection[str]) -> list[str]:
    """The keys of heating.yaml that are neither in the demo's file nor listed as left out."""
    return sorted(set(keys) - set(demo) - set(contracts.LEFT_OUT))


def missing_files(rows: Collection[integrations.Integration]) -> list[str]:
    """The optional files that are neither in the demo nor listed as left out."""
    return sorted(
        row.name
        for row in rows
        if not (REPO / row.demo_source).is_file() and row.name not in contracts.LEFT_OUT
    )


def demo_heating() -> dict[str, object]:
    loaded: dict[str, object] = yaml.safe_load((DEMO / "heating.yaml").read_text())
    return loaded


def test_every_block_of_heating_yaml_is_in_the_demo_or_left_out_with_a_reason() -> None:
    assert missing_blocks(schema._TOP_KEYS, demo_heating()) == []


def test_every_optional_file_is_in_the_demo_or_left_out_with_a_reason() -> None:
    assert missing_files(integrations.ROWS) == []


def test_a_new_block_or_file_would_be_named() -> None:
    assert missing_blocks({*schema._TOP_KEYS, "new_block"}, demo_heating()) == ["new_block"]
    new = integrations.Integration(
        **{
            **{f: getattr(integrations.TV, f) for f in integrations.TV.__dataclass_fields__},
            "name": "new.yaml",
            "demo_source": Path("sim") / "demo" / "new.yaml",
        }
    )
    assert missing_files([*integrations.ROWS, new]) == ["new.yaml"]


def test_the_list_of_what_is_left_out_holds_nothing_stale() -> None:
    files = {row.name: row for row in integrations.ROWS}
    for name, (reason, _) in contracts.LEFT_OUT.items():
        assert reason
        if name.endswith(".yaml"):
            assert not (REPO / files[name].demo_source).is_file(), f"the demo has {name}"
        else:
            assert name in schema._TOP_KEYS
            assert name not in demo_heating(), f"the demo has {name}"


def test_the_new_files_are_valid_for_the_demo_home(capsys: pytest.CaptureFixture[str]) -> None:
    def arguments(name: str, *others: str) -> list[str]:
        files = [str(DEMO / f"{name}.yaml"), "--heating", str(DEMO / "heating.yaml")]
        return [*files, *(arg for o in others for arg in (f"--{o}", str(DEMO / f"{o}.yaml")))]

    assert load_batteries(DEMO / "batteries.yaml").types
    # The validators that `cave demo` runs, with the files it gives them.
    assert cameras.main(arguments("cameras", "garage", "lamps", "laundry")) == 0
    assert tv.main(arguments("tv", "lamps")) == 0
    assert household.main(arguments("household")) == 0, capsys.readouterr().err


def test_the_files_name_the_entities_that_cave_demo_creates() -> None:
    def read(name: str) -> Any:
        return yaml.safe_load((DEMO / f"{name}.yaml").read_text())

    (camera,) = read("cameras")["cameras"]
    assert camera["motion"] == f"event.{slugify(CAMERA_MOTION)}"
    assert camera["detection"] == f"switch.{slugify(CAMERA_DETECTION)}"
    assert read("tv")["tv"] == f"media_player.{slugify(DEMO_TV)}"
    assert read("household")["shopping"] == f"todo.{slugify(TODO_LIST)}"
    assert read("household")["calendars"] == [f"calendar.{slugify(CALENDAR)}"]
    assert {template["options"]["name"] for template in TEMPLATES} == {
        CAMERA_MOTION,
        CAMERA_DETECTION,
        DEMO_TV,
    }


def test_guest_modes_helper_is_the_one_cave_demo_creates_off() -> None:
    assert demo_heating()["guest_mode"] == {"entity": GUEST_SWITCH[0]}


@pytest.mark.parametrize("block", ["mould", "holiday", "days_off"])
def test_the_blocks_that_can_move_a_target_are_on_with_their_switches_left_as_they_start(
    block: str,
) -> None:
    # Their switches are off when they first appear, and the demo sets no calendar that would
    # turn one on by itself, so no target changes at a time of day.
    assert demo_heating()[block] == {}


def test_the_generator_makes_the_demos_dashboards_of_all_its_files(tmp_path: Path) -> None:
    """As ``cave demo`` runs it: every file the demo has that the generator takes."""
    arguments = [str(DEMO / "heating.yaml"), str(tmp_path / "heating.yaml")]
    for row in integrations.ROWS:
        if row.generator_flag is not None and (REPO / row.demo_source).is_file():
            arguments += [row.generator_flag, str(REPO / row.demo_source)]
    # The bins' dates are taken from the calendar beside the file, which `cave demo` writes.
    calendar = tmp_path / "bins.ics"
    calendar.write_bytes(demo_calendar(date(2026, 1, 1)))

    assert render_dashboard.main([*arguments, "--automations", str(tmp_path / "automations")]) == 0

    dashboard = (tmp_path / "heating.yaml").read_text()
    for entity in (
        "switch.cave_holiday",
        "sensor.wintergarten_temperature",
        "input_boolean.demo_guest_mode",
        "switch.cave_day_off_tomorrow",
        "sensor.cave_batteries",
        "switch.demo_camera_motion_detection",
        "media_player.demo_tv",
        "todo.demo_shopping",
        "calendar.demo_home",
    ):
        assert entity in dashboard, entity
    made = sorted(path.name for path in (tmp_path / "automations").iterdir())
    assert {"cameras.yaml", "household.yaml", "tv.yaml"} <= set(made)


# What every heating.yaml has: the rest of the demo's keys are optional blocks.
REQUIRED_KEYS = {
    "version",
    "presence",
    "away_delay",
    "away_temperature",
    "defaults",
    "rooms",
    "timing",
}


def test_the_running_demo_is_looked_at_for_every_block_and_file_it_has() -> None:
    blocks = set(demo_heating()) - REQUIRED_KEYS
    files = {row.name for row in integrations.ROWS if (REPO / row.demo_source).is_file()}
    looked_at = [*demo_optional.SHOWN, *demo_optional.COVERED_ELSEWHERE]
    assert sorted(looked_at) == sorted(blocks | files), "tests/e2e/demo_optional.py"
