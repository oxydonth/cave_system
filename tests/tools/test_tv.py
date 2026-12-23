"""The TV's file, cards and automations (concept section 23; work package 82, step 1).

Golden files in ``tests/tools/golden_tv/``. Rewrite them after a deliberate change with
``UPDATE_GOLDEN=1 uv run pytest tests/tools/test_tv.py`` and review the diff. What the
automations do is tested in a running Home Assistant (``tests/packages/test_tv_ha.py``), what
the card says in ``tests/packages/test_tv_card.py``.
"""

from __future__ import annotations

import os
from functools import partial
from pathlib import Path
from typing import Any

import pytest
import yaml

from tools import tv
from tools.render_dashboard import (
    NEON,
    check_dashboard,
    main,
    render_file,
    render_wall_file,
)

HOME = Path(__file__).parent / "golden_tv"
HEATING, TV_FILE = HOME / "heating.yaml", HOME / "tv.yaml"
TV = "media_player.living_room_tv"
FILE: dict[str, Any] = {"version": 1, "name": "Living room TV", "tv": TV}
FULL = {**FILE, "cast": "media_player.living_room_cast", "notify": "notify.living_room_tv"}


@pytest.mark.parametrize(
    ("name", "render"),
    [
        ("dashboard.yaml", render_file),
        ("wall.yaml", render_wall_file),
        ("neon.yaml", partial(render_wall_file, look=NEON)),
    ],
)
def test_output_matches_the_golden_file(name: str, render: Any) -> None:
    actual = render(HEATING, tv=TV_FILE)
    golden = HOME / name
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")
    assert actual == golden.read_text(encoding="utf-8")


@pytest.mark.parametrize("data", [FILE, FULL])
def test_a_file_with_and_without_the_optional_fields(data: dict[str, Any]) -> None:
    assert tv.parse(data).entities == tuple(
        v for k, v in data.items() if k in ("tv", "cast", "notify")
    )


@pytest.mark.parametrize(
    ("data", "said"),
    [
        (None, "empty"),
        ([1], "mapping"),
        ({**FILE, "version": 2}, 'field "version"'),
        ({**FILE, "version": True}, 'field "version"'),
        ({**FILE, "music": "x"}, 'field "music": is not a known field'),
        ({**FILE, "name": "  "}, 'field "name"'),
        ({"version": 1, "name": "TV"}, 'field "tv"'),
        ({**FILE, "tv": "switch.tv"}, 'field "tv": must be an entity of the domain media_player'),
        ({**FILE, "tv": "television"}, 'field "tv": must be an entity ID'),
        ({**FILE, "notify": "media_player.x"}, 'field "notify"'),
        ({**FILE, "cast": TV}, 'field "cast"'),
        ({**FILE, "tv": "media_player.cave_thing"}, "the system itself"),
    ],
)
def test_a_wrong_file_is_named_by_its_field(data: object, said: str) -> None:
    with pytest.raises(tv.TvError) as err:
        tv.parse(data)

    assert said.lower() in " ".join(err.value.errors).lower()


def test_the_validator_refuses_what_heating_yaml_names(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    heating = yaml.safe_load(HEATING.read_text(encoding="utf-8"))
    heating["presence"] = [TV.replace("media_player", "device_tracker")]
    heating["outdoor_temperature"] = "sensor.outdoor"
    source = tmp_path / "heating.yaml"
    source.write_text(yaml.safe_dump(heating), encoding="utf-8")
    file = tmp_path / "tv.yaml"
    file.write_text(yaml.safe_dump(FULL), encoding="utf-8")
    assert tv.main([str(file), "--heating", str(source)]) == 0
    assert "with messages" in capsys.readouterr().out

    heating["presence"] = [TV]
    source.write_text(yaml.safe_dump(heating), encoding="utf-8")
    assert tv.main([str(file), "--heating", str(source)]) == 1
    assert "heating.yaml" in capsys.readouterr().err
    assert tv.main([str(file)]) == 2


def files(directory: Path, data: dict[str, Any] | None) -> set[str]:
    """Generate the dashboard and the automations for a ``tv.yaml`` into ``directory``."""
    arguments = [str(HEATING), str(directory / "heating_dashboard.yaml")]
    if data is not None:
        source = directory / "tv.yaml"
        source.write_text(yaml.safe_dump(data), encoding="utf-8")
        arguments += ["--tv", str(source)]
    assert main([*arguments, "--automations", str(directory / "automations")]) == 0
    return {path.name for path in (directory / "automations").glob("*")}


def test_the_generator_writes_the_automations_and_removes_them_without_the_file(
    tmp_path: Path,
) -> None:
    assert files(tmp_path, FULL) == {"tv.yaml"}
    written = yaml.safe_load((tmp_path / "automations" / "tv.yaml").read_text(encoding="utf-8"))
    assert [item["id"] for item in written] == ["cave_tv_off", "cave_tv_message", "cave_tv_parcels"]

    assert files(tmp_path, FILE) == {"tv.yaml"}
    written = yaml.safe_load((tmp_path / "automations" / "tv.yaml").read_text(encoding="utf-8"))
    assert [item["id"] for item in written] == ["cave_tv_off"]

    assert files(tmp_path, None) == set()


def test_a_home_without_the_file_has_nothing_of_the_tv() -> None:
    for render in (render_file, render_wall_file):
        made = render(HEATING)
        assert "media_player" not in made
        assert "cave_tv" not in made


def _cards(text: str) -> list[dict[str, Any]]:
    start = yaml.safe_load(text)["views"][0]
    return [card for section in start["sections"] for card in section["cards"]]


def test_no_tap_or_key_of_the_tile_can_switch_the_tv_on() -> None:
    dashboard = yaml.safe_load(render_file(HEATING, tv=TV_FILE))
    assert check_dashboard(dashboard) == []
    (tile,) = [c for c in _cards(render_file(HEATING, tv=TV_FILE)) if c.get("entity") == TV]
    assert tile["features"] == [
        {
            "type": "media-player-playback",
            "controls": ["volume_down", "media_play", "media_pause", "volume_up"],
        }
    ]
    for action in ("tap_action", "icon_tap_action", "hold_action", "double_tap_action"):
        assert tile[action] == {"action": "none"}, action
    assert tile["visibility"] == [{"condition": "state", "entity": TV, "state": "on"}]


@pytest.mark.parametrize("controls", [None, [], ["turn_off"], ["volume_up", "turn_on"]])
def test_the_dashboards_check_refuses_other_keys(controls: list[str] | None) -> None:
    dashboard = yaml.safe_load(render_file(HEATING, tv=TV_FILE))
    for section in dashboard["views"][0]["sections"]:
        for card in section["cards"]:
            for feature in card.get("features", []):
                if feature["type"] == "media-player-playback":
                    feature["controls"] = controls
                    if controls is None:
                        del feature["controls"]

    assert check_dashboard(dashboard)


def _tiles_card(dashboard: dict[str, Any]) -> dict[str, Any]:
    (tile,) = [
        card
        for section in dashboard["views"][0]["sections"]
        for card in section["cards"]
        if card.get("entity") == TV
    ]
    return tile


_CALLS = {"action": "perform-action", "perform_action": "media_player.turn_on"}


@pytest.mark.parametrize(
    "change",
    [
        {"tap_action": None},
        {"icon_tap_action": None},
        {"hold_action": None},
        {"double_tap_action": None},
        {"tap_action": {"action": "more-info"}},
        {"tap_action": _CALLS},
        {"visibility": None},
        {"visibility": [{"condition": "state", "entity": TV, "state": "off"}]},
        {"show_entity_picture": True},
        {"show_entity_picture": None},
    ],
)
def test_the_dashboards_check_holds_the_tvs_tile_to_f1(change: dict[str, Any]) -> None:
    dashboard = yaml.safe_load(render_file(HEATING, tv=TV_FILE))
    tile = _tiles_card(dashboard)
    for key, value in change.items():
        if value is None:
            del tile[key]
        else:
            tile[key] = value

    assert check_dashboard(dashboard)


@pytest.mark.parametrize("entity", [TV, "media_player.other", "remote.tv"])
@pytest.mark.parametrize(
    "change",
    [
        {},
        {"tap_action": {"action": "toggle"}},
        {
            "icon_tap_action": {
                "action": "perform-action",
                "perform_action": "homeassistant.turn_on",
            }
        },
        {"hold_action": {"action": "more-info"}},
    ],
    ids=["default", "toggle", "turn_on", "dialog"],
)
def test_the_dashboards_check_refuses_any_action_of_a_media_players_card(
    entity: str, change: dict[str, Any]
) -> None:
    keys = ("tap_action", "icon_tap_action", "hold_action", "double_tap_action")
    quiet = {key: {"action": "none"} for key in keys}
    card: dict[str, Any] = {"type": "tile", "entity": entity, **quiet}
    dashboard = yaml.safe_load(render_file(HEATING, tv=TV_FILE))
    dashboard["views"][0]["sections"][0]["cards"].append(card)
    assert check_dashboard(dashboard) == []

    if change:
        card.update(change)
    else:
        for key in keys:
            del card[key]

    assert check_dashboard(dashboard)


@pytest.mark.parametrize(
    "service",
    ["media_player.turn_on", "media_player.toggle", "remote.turn_on", "remote.toggle"],
)
def test_the_dashboards_check_refuses_to_switch_the_tv_on(service: str) -> None:
    dashboard = yaml.safe_load(render_file(HEATING, tv=TV_FILE))
    heading = dashboard["views"][0]["sections"][0]["cards"][0]
    heading["tap_action"] = {"action": "perform-action", "perform_action": service}

    assert any(service in problem for problem in check_dashboard(dashboard))


@pytest.mark.parametrize(("language", "name"), [("en", "Switch off"), ("de", "Ausschalten")])
def test_switch_off_is_there_in_the_files_language_only_while_the_tv_is_on(
    language: str, name: str
) -> None:
    dashboard = render_file(HEATING, tv=TV_FILE, language=language)
    found = [c for c in _cards(dashboard) if c.get("entity") == tv.OFF_BUTTON]

    assert [card["name"] for card in found] == [name]
    assert found[0]["visibility"][0] == {"condition": "state", "entity": TV, "state": "on"}
    assert found[0]["tap_action"]["perform_action"] == "input_button.press"


def test_the_wall_card_gets_the_tv_and_nothing_to_switch_it_on_with() -> None:
    wall = yaml.safe_load(render_wall_file(HEATING, tv=TV_FILE))
    card = wall["views"][0]["cards"][0]

    assert set(card["tv"]) == {"entity", "name", "off", "cast", "apps"}
    assert card["tv"]["entity"] == TV
    assert card["tv"]["off"] == tv.OFF_BUTTON
