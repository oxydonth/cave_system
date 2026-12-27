"""The day's appointments on the generated dashboards, and the automation that asks the calendars
(concept sections 6 and 24.3).

Golden files in ``tests/tools/golden_appointments/``. Rewrite them after a deliberate change with
``UPDATE_GOLDEN=1 uv run pytest tests/tools/test_appointments_card.py`` and review the diff. The
templates are rendered by Home Assistant's own engine. Invented home; no calendar is asked.
"""

import os
from datetime import timedelta
from functools import partial
from pathlib import Path
from typing import Any

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers.template import Template
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import async_fire_time_changed

from tools import household as household_file
from tools.render_dashboard import (
    NEON,
    appointments_template,
    automation_files,
    check_dashboard,
    main,
    render_file,
    render_wall_file,
    speaking,
)

HOME = Path(__file__).parent / "golden_appointments"
HEATING, HOUSEHOLD = HOME / "heating.yaml", HOME / "household.yaml"
CALENDARS = ["calendar.home", "calendar.visitors"]


def view(dashboard: dict[str, Any], path: str) -> list[dict[str, Any]]:
    (found,) = (item for item in dashboard["views"] if item["path"] == path)
    return [card for section in found["sections"] for card in section["cards"]]


def written(folder: Path, text: str, name: str = "household.yaml") -> Path:
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def wall(household: Path) -> dict[str, Any]:
    text = render_wall_file(HEATING, household=household)
    found: dict[str, Any] = yaml.safe_load(text)["views"][0]["cards"][0]
    return found


def made(household: Path | None) -> dict[str, str]:
    return automation_files(HEATING, None, household=household)


@pytest.mark.parametrize(
    ("name", "render"),
    [
        ("dashboard.yaml", render_file),
        ("wall.yaml", render_wall_file),
        ("neon.yaml", partial(render_wall_file, look=NEON)),
        ("automations.yaml", lambda _, household: made(household)["household.yaml"]),
    ],
)
def test_output_matches_the_golden_file(name: str, render: Any) -> None:
    actual = render(HEATING, household=HOUSEHOLD)
    golden = HOME / name
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")
    assert actual == golden.read_text(encoding="utf-8")


def test_the_tile_and_the_page() -> None:
    dashboard = yaml.safe_load(render_file(HEATING, household=HOUSEHOLD))
    assert check_dashboard(dashboard) == []
    (tile,) = [c for c in view(dashboard, "rooms") if "calendar.home" in str(c)]
    assert tile["tap_action"] == {
        "action": "navigate",
        "navigation_path": "/cave-heating/appointments",
    }
    assert view(dashboard, "appointments") == [
        {
            "type": "calendar",
            "entities": CALENDARS,
            "initial_view": "listWeek",
            "grid_options": {"columns": "full", "rows": 12},
        }
    ]
    # No list was named: nothing of it.
    assert "todo" not in str(dashboard)


def test_only_the_calendar_card_is_given_a_height() -> None:
    dashboard = yaml.safe_load(render_file(HEATING, household=HOUSEHOLD))
    other = next(
        card
        for shown in dashboard["views"]
        for section in shown["sections"]
        for card in section["cards"]
        if card["type"] != "calendar" and "grid_options" in card
    )
    other["grid_options"] = {**other["grid_options"], "rows": 12}

    (problem,) = check_dashboard(dashboard)

    assert "grid option `rows` is not allowed" in problem


def test_the_wall_is_given_only_the_entities_and_the_mode() -> None:
    card = wall(HOUSEHOLD)
    assert card["appointments"] == {
        "entities": CALENDARS,
        "show": "title",
        "path": "/cave-heating/appointments",
    }
    assert "shopping" not in card


@pytest.mark.parametrize("mode", ["", "appointments_on_wall: none\n"])
def test_with_none_the_wall_knows_no_calendar(tmp_path: Path, mode: str) -> None:
    household = written(tmp_path, f"version: 1\ncalendars: [calendar.home]\n{mode}")
    for text in (
        render_wall_file(HEATING, household=household),
        render_wall_file(HEATING, household=household, look=NEON),
    ):
        assert "calendar" not in text
        assert "appointments" not in text


def test_the_automation_asks_17_times_a_day_and_never_at_a_start() -> None:
    (automation,) = yaml.safe_load(made(HOUSEHOLD)["household.yaml"])
    (trigger,) = automation["triggers"]
    assert trigger["trigger"] == "time"
    assert trigger["at"][0] == "06:00:00"
    assert trigger["at"][-1] == "22:00:00"
    assert len(set(trigger["at"])) == 17
    assert automation["actions"] == [
        {"action": "homeassistant.update_entity", "target": {"entity_id": CALENDARS}}
    ]


async def test_the_automation_asks_every_hour_of_the_day_in_home_assistant(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2027-03-10T00:00:30+01:00")
    asked: list[list[str]] = []

    async def ask(call: ServiceCall) -> None:
        asked.append(call.data["entity_id"])

    hass.services.async_register("homeassistant", "update_entity", ask)
    found = yaml.safe_load(made(HOUSEHOLD)["household.yaml"])
    assert await async_setup_component(hass, "automation", {"automation": found})
    await hass.async_start()
    await hass.async_block_till_done()
    assert asked == []  # not at a start

    for _ in range(24 * 60 - 1):
        freezer.tick(timedelta(minutes=1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    assert asked == [CALENDARS] * 17
    await hass.services.async_call("automation", "turn_off", {"entity_id": "all"}, blocking=True)


def test_a_home_without_calendars_has_no_automation(tmp_path: Path) -> None:
    assert made(None) == {}
    listed = written(tmp_path, "version: 1\nshopping: todo.shopping_list\n")
    assert made(listed) == {}


def test_the_command_line_writes_and_removes_the_automation(tmp_path: Path) -> None:
    output, automations = tmp_path / "heating.yaml", tmp_path / "automations"
    command = [str(HEATING), str(output), "--automations", str(automations)]
    assert main([*command, "--household", str(HOUSEHOLD)]) == 0
    assert (automations / "household.yaml").is_file()
    assert main(command) == 0
    assert not (automations / "household.yaml").exists()


@pytest.mark.parametrize(
    ("states", "lost"),
    [
        (["off", "off"], False),
        (["on", "off"], False),
        (["unavailable", "off"], True),
        (["off", "unknown"], True),
        ([None, "off"], True),
        (["unavailable", "unavailable"], True),
    ],
)
async def test_the_tile_says_when_a_calendar_cannot_be_reached(
    hass: HomeAssistant, states: list[str | None], lost: bool
) -> None:
    for entity, state in zip(CALENDARS, states, strict=True):
        if state is not None:
            hass.states.async_set(entity, state, {"message": "Zz secret", "location": "Zz"})
    for language, words in (
        ("en", "Calendar not reachable. Look under"),
        ("de", "Kalender nicht erreichbar. Sieh unter"),
    ):
        with speaking(language):
            source = appointments_template(CALENDARS)
        said = str(Template(source, hass).async_render(parse_result=False))
        assert said.count(words) == (1 if lost else 0)
        assert "Zz" not in said
        assert "no appointments" not in said.lower()


@pytest.mark.parametrize(
    ("text", "field"),
    [
        ("version: 1\n", "shopping"),
        ("version: 1\ncalendars: []\n", "calendars"),
        ("version: 1\ncalendars: calendar.home\n", "calendars"),
        ("version: 1\ncalendars: [sensor.home]\n", "calendars"),
        ("version: 1\ncalendars: [calendar.home, calendar.home]\n", "calendars"),
        ("version: 1\ncalendars: [" + ", ".join(f"calendar.c{n}" for n in range(7)) + "]\n",
         "calendars"),
        ("version: 1\ncalendars: [calendar.a]\nappointments_on_wall: all\n",
         "appointments_on_wall"),
        ("version: 1\ncalendars: [calendar.a]\nappointments_on_wall:\n", "appointments_on_wall"),
        ("version: 1\nshopping: todo.a\nappointments_on_wall: time\n", "appointments_on_wall"),
        ("version: 1\ncalendars: [calendar.a]\nshopping_on_wall: false\n", "shopping_on_wall"),
    ],
)  # fmt: skip
def test_the_validator_names_the_field(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str, field: str
) -> None:
    path = written(tmp_path, text)
    assert household_file.main([str(path), "--heating", str(HEATING)]) == 1
    assert f'"{field}"' in capsys.readouterr().err


@pytest.mark.parametrize(
    ("block", "key"),
    [
        ("holiday:\n  calendar: calendar.visitors\n  title: Holiday\n", "holiday.calendar"),
        ("days_off:\n  public_holidays: calendar.visitors\n", "days_off.public_holidays"),
    ],
)
def test_a_calendar_that_steers_the_home_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], block: str, key: str
) -> None:
    steering = written(tmp_path, HEATING.read_text("utf-8") + block, "heating.yaml")
    assert household_file.main([str(HOUSEHOLD), "--heating", str(steering)]) == 1
    error = capsys.readouterr().err
    assert '"calendars": calendar.visitors is ' + key in error
    # Another calendar of the same heating file is fine.
    other = written(tmp_path, "version: 1\ncalendars: [calendar.home]\n")
    assert household_file.main([str(other), "--heating", str(steering)]) == 0
