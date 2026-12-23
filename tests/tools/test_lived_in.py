"""The lived-in look during a holiday (work package 80, concept section 18.3, rules B17 to B22):
the key ``lived_in``, the automations made of it and the lines on the dashboard. What the
automations do in a running Home Assistant: tests/packages/test_lived_in_ha.py. These tests do not
use Home Assistant.

After changing the generator on purpose, rewrite the golden file and review the diff in Git::

    UPDATE_GOLDEN=1 uv run pytest tests/tools/test_lived_in.py
"""

import os
from pathlib import Path
from typing import Any

import pytest
import yaml

from tools import cameras, lamps
from tools.render_dashboard import automation_files, render_file, render_wall_file

GOLDEN = Path(__file__).parent / "golden" / "lived_in"
HEATING = {
    "version": 1,
    "presence": "person.someone",
    "holiday": {},
    "rooms": [
        {"id": "living_room", "name": "Living room"},
        {"id": "guest_room", "name": "Guest room", "follows_away": False},
    ],
}
LAMP = {"id": "desk", "name": "Desk lamp", "entity": "switch.desk_lamp"}
LIVED = {"off_at": "22:30"}


def heating(**changes: Any) -> lamps.Heating:
    return lamps.heating_of(
        {key: value for key, value in {**HEATING, **changes}.items() if value is not None}
    )


def one(**fields: Any) -> dict[str, Any]:
    return {"version": 1, "lamps": [{**LAMP, "lived_in": LIVED, **fields}]}


def problems(data: Any, home: lamps.Heating | None = None) -> list[str]:
    try:
        lamps.parse(data, home or heating())
    except lamps.LampsError as err:
        return err.errors
    return []


# ------------------------------------------------------------------------------ the validator
def test_the_key_is_read_with_its_default() -> None:
    parsed = lamps.parse(one(), heating())

    assert parsed.lamps[0].lived_in == lamps.Dusk(minutes=0, off_at="22:30")
    assert parsed.lived_in == parsed.lamps


@pytest.mark.parametrize(
    "lived_in",
    [
        {"off_at": "18:00"},
        {"off_at": "23:59"},
        {"off_at": "22:00", "minutes_from_sunset": -60},
        {"off_at": "22:00", "minutes_from_sunset": 180},
    ],
)
def test_the_ends_of_both_ranges_are_accepted(lived_in: dict[str, Any]) -> None:
    assert problems(one(lived_in=lived_in)) == []


@pytest.mark.parametrize(
    ("lived_in", "field"),
    [
        (None, "lived_in"),
        ("22:00", "lived_in"),
        ({}, "lived_in.off_at"),
        ({"off_at": "17:59"}, "lived_in.off_at"),
        ({"off_at": "00:00"}, "lived_in.off_at"),
        ({"off_at": "24:00"}, "lived_in.off_at"),
        ({"off_at": 2200}, "lived_in.off_at"),
        ({**LIVED, "minutes_from_sunset": -61}, "lived_in.minutes_from_sunset"),
        ({**LIVED, "minutes_from_sunset": 181}, "lived_in.minutes_from_sunset"),
        ({**LIVED, "minutes_from_sunset": 1.5}, "lived_in.minutes_from_sunset"),
        ({**LIVED, "minutes_from_sunset": True}, "lived_in.minutes_from_sunset"),
        ({**LIVED, "on_at": "19:00"}, "lived_in.on_at"),
    ],
)
def test_each_wrong_value_is_refused_and_named_by_its_field(lived_in: object, field: str) -> None:
    [problem] = problems(one(lived_in=lived_in))

    assert problem.startswith(f'Lamp "desk" (lamps[0]), field "{field}": ')


@pytest.mark.parametrize(
    ("data", "home", "said"),
    [
        (one(), {"presence": None}, 'needs "presence" and "holiday"'),
        (one(), {"holiday": None}, 'needs "presence" and "holiday"'),
        (one(off_when_away=False), {}, "off_when_away: false"),
        (one(room="guest_room"), {}, "follows_away: false"),
        (one(dusk={"off_at": "22:29"}), {}, "later than the off_at 22:29 of dusk"),
        (one(dusk={"off_at": "12:00"}), {}, "later than the off_at 12:00 of dusk"),
    ],
)
def test_the_key_is_refused_where_the_look_could_not_work(
    data: dict[str, Any], home: dict[str, Any], said: str
) -> None:
    [problem] = problems(data, heating(**home))

    assert problem.startswith('Lamp "desk" (lamps[0]), field "lived_in": ')
    assert said in problem


@pytest.mark.parametrize(
    "fields",
    [
        {"dusk": {"off_at": "22:30"}},
        {"dusk": {"off_at": "23:00"}},
        {"dusk": {"off_at": "00:30"}},
        {"dusk": {"off_at": "11:59"}},
        {"room": "living_room"},
    ],
)
def test_the_key_beside_what_does_not_cut_it_short_is_accepted(fields: dict[str, Any]) -> None:
    assert problems(one(**fields)) == []


def test_two_lamps_whose_automations_would_share_an_id_are_refused() -> None:
    data = {
        "version": 1,
        "lamps": [
            {**LAMP, "lived_in": LIVED},
            {"id": "end_desk", "name": "Other", "entity": "switch.other", "lived_in": LIVED},
        ],
    }

    [problem] = problems(data)

    assert problem.startswith('Lamp "desk" (lamps[0]), field "id": ')
    del data["lamps"][1]["lived_in"]  # type: ignore[attr-defined]
    assert problems(data) == []


def test_the_validator_counts_the_lamps_with_the_look(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "heating.yaml").write_text(yaml.safe_dump(HEATING))
    (tmp_path / "lamps.yaml").write_text(yaml.safe_dump(one()))

    status = lamps.main(
        [str(tmp_path / "lamps.yaml"), "--heating", str(tmp_path / "heating.yaml"), "--no-laundry"]
    )

    assert status == 0
    assert "1 with a lived-in look during a holiday." in capsys.readouterr().out


# ----------------------------------------------------------------------------- the automations
def generated(data: dict[str, Any]) -> list[dict[str, Any]]:
    text = lamps.render_automations(lamps.automations(lamps.parse(data, heating())))
    loaded: list[dict[str, Any]] = yaml.safe_load(text)
    return loaded


def test_the_automations_are_the_reviewed_ones() -> None:
    [(name, actual)] = automation_files(GOLDEN / "heating.yaml", GOLDEN / "lamps.yaml").items()
    golden = GOLDEN / "automations.yaml"
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")

    assert name == "lamps.yaml"
    assert actual == golden.read_text(encoding="utf-8")


def test_the_two_of_a_lamp_come_after_dusk_and_change_nothing_else() -> None:
    dusk = {"off_at": "23:00"}
    without = generated({"version": 1, "lamps": [{**LAMP, "dusk": dusk}]})
    with_key = generated(one(dusk=dusk))

    assert [item["id"] for item in with_key] == [
        "cave_lamps_off_when_away",
        "cave_lamps_off_when_back_while_away",
        "cave_lamp_dusk_desk",
        "cave_lamp_lived_in_desk",
        "cave_lamp_lived_in_end_desk",
        "cave_lamps_everything_off",
    ]
    assert [item for item in with_key if "lived_in" not in item["id"]] == without


def test_only_the_dice_switch_a_lamp_on() -> None:
    [dice, end] = [item for item in generated(one()) if "lived_in" in item["id"]]

    assert "turn_on" in str(dice["actions"])
    assert "turn_on" not in str(end)
    assert "toggle" not in str(end)
    assert dice["mode"] == "single"
    assert end["mode"] == "parallel"


# ------------------------------------------------------------------------------- the dashboard
def written(tmp_path: Path, data: dict[str, Any]) -> dict[str, Any]:
    (tmp_path / "heating.yaml").write_text(yaml.safe_dump(HEATING))
    (tmp_path / "lamps.yaml").write_text(yaml.safe_dump(data))
    found: dict[str, Any] = yaml.safe_load(
        render_file(tmp_path / "heating.yaml", lamps=tmp_path / "lamps.yaml")
    )
    return found


def test_the_lines_and_the_pause_are_with_the_holidays_card_and_nowhere_else(
    tmp_path: Path,
) -> None:
    dashboard = written(
        tmp_path, one(lived_in={"off_at": "21:45", "minutes_from_sunset": 1}, name="A *lamp*")
    )
    views = {view["path"]: view for view in dashboard["views"]}
    found = [path for path, view in views.items() if "cave_lived_in_pause" in str(view)]
    [section] = [s for s in views["more"]["sections"] if "cave_lived_in_pause" in str(s)]
    cards = section["cards"]
    heading = next(i for i, card in enumerate(cards) if card.get("heading") == "Holiday")
    tiles = [card for card in cards if card.get("entity") == lamps.LIVED_IN_PAUSE]

    assert found == ["more"]
    assert cards.index(tiles[0]) > heading
    assert [tile["name"] for tile in tiles] == ["Holiday lamps paused", "Urlaubslampen pausiert"]
    assert [tile["visibility"][0] for tile in tiles] == [
        {
            "condition": "state",
            "entity": "input_select.cave_message_language",
            key: "Deutsch",
        }
        for key in ("state_not", "state")
    ]
    [text] = [c["content"] for c in cards if "Lamps during a holiday" in c.get("content", "")]
    assert "ab 1 Minute nach Sonnenuntergang, spätestens um 21:45 aus" in text
    assert "from 1 minute after sunset, off by 21:45 at the latest" in text
    assert r"A \\*lamp\\*" in text  # the name escaped for Markdown


def test_without_the_key_the_dashboard_is_the_one_of_before(tmp_path: Path) -> None:
    without = {"version": 1, "lamps": [LAMP]}

    plain = written(tmp_path, without)

    assert "lived_in" not in str(plain)
    assert "holiday" in str(plain).lower()


def test_the_wall_dashboard_has_nothing_of_the_look(tmp_path: Path) -> None:
    written(tmp_path, one())

    wall = render_wall_file(tmp_path / "heating.yaml", lamps=tmp_path / "lamps.yaml")

    assert "lived_in" not in wall
    assert "during a holiday" not in wall


# -------------------------------------------------------------------------------- the camera
CAMERA = {
    "version": 1,
    "cameras": [
        {
            "id": "hall",
            "name": "Hall camera",
            "motion": "event.hall_motion",
            "detection": "switch.hall_detection",
        }
    ],
}


def files(tmp_path: Path, data: dict[str, Any], *, camera: bool) -> dict[str, str]:
    for name, content in (("heating", HEATING), ("lamps", data), ("cameras", CAMERA)):
        (tmp_path / f"{name}.yaml").write_text(yaml.safe_dump(content))
    return automation_files(
        tmp_path / "heating.yaml",
        tmp_path / "lamps.yaml",
        cameras=tmp_path / "cameras.yaml" if camera else None,
    )


def test_the_cameras_automations_get_the_lamps_with_the_look_and_no_other(tmp_path: Path) -> None:
    other = {"id": "hall", "name": "Hall lamp", "entity": "switch.hall_lamp"}
    data = {"version": 1, "lamps": [{**LAMP, "lived_in": LIVED}, other]}

    made = files(tmp_path, data, camera=True)

    assert "states['switch.desk_lamp']" in made["cameras.yaml"]
    assert "switch.hall_lamp" not in made["cameras.yaml"]
    assert made["lamps.yaml"] == files(tmp_path, data, camera=False)["lamps.yaml"]


def test_without_the_key_the_cameras_automations_are_those_of_before(tmp_path: Path) -> None:
    made = files(tmp_path, {"version": 1, "lamps": [LAMP]}, camera=True)

    found = cameras.parse(CAMERA, heating())
    assert made["cameras.yaml"] == cameras.render_automations(cameras.automations(found))
    assert "lamp" not in made["cameras.yaml"].replace("lamps.yaml", "")
