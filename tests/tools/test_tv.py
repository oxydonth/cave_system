"""The TV's file, cards and automations (concept section 23; work package 82, step 1).

Golden files in ``tests/tools/golden_tv/``. Rewrite them after a deliberate change with
``UPDATE_GOLDEN=1 uv run pytest tests/tools/test_tv.py`` and review the diff. What the
automations do is tested in a running Home Assistant (``tests/packages/test_tv_ha.py``), what
the card says in ``tests/packages/test_tv_card.py``.
"""

from __future__ import annotations

import os
import re
from functools import partial
from pathlib import Path
from typing import Any

import pytest
import yaml

from tools import lamps, tv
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


def test_the_tv_itself_may_be_named_in_the_note_at_leaving_and_nowhere_else(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    heating = yaml.safe_load(HEATING.read_text(encoding="utf-8"))
    source = tmp_path / "heating.yaml"
    file = tmp_path / "tv.yaml"
    file.write_text(yaml.safe_dump(FULL), encoding="utf-8")

    def checked(also: str, **elsewhere: str) -> int:
        note = {"also": [{"entity": also, "name": "TV"}]}
        source.write_text(
            yaml.safe_dump(heating | {"leaving_note": note} | elsewhere), encoding="utf-8"
        )
        return tv.main([str(file), "--heating", str(source)])

    assert checked(FULL["tv"]) == 0
    assert checked(FULL["tv"], outdoor_temperature=FULL["tv"]) == 1
    assert checked(FULL["cast"]) == 1
    assert "heating.yaml" in capsys.readouterr().err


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


# ---- step 2: the receiver and the music when coming home ---------------------------------------

CAST = "media_player.living_room_cast"
VIDEO = "example-id_"
WELCOME: dict[str, Any] = {"video": VIDEO, "from": "17:00", "until": "21:00", "volume": 25}
MUSIC = {**FULL, "welcome": WELCOME}
HOUSEHOLD = tv.Household(presence=("device_tracker.phone",))
DROPPED = object()


def test_the_keys_of_welcome_and_their_defaults() -> None:
    found = tv.parse(MUSIC, household=HOUSEHOLD)

    assert found.welcome == tv.Welcome(VIDEO, "17:00", "21:00", 25, 120)
    assert found.receiver is False
    behind = {key: value for key, value in WELCOME.items() if key != "volume"}
    found = tv.parse(
        {**MUSIC, "receiver": True, "welcome": {**behind, "minutes": 15}}, household=HOUSEHOLD
    )
    assert found.welcome == tv.Welcome(VIDEO, "17:00", "21:00", None, 15)


@pytest.mark.parametrize(
    ("key", "value", "field"),
    [
        ("video", f"https://www.youtube.com/watch?v={VIDEO}", "welcome.video"),
        ("video", f"vnd.youtube://{VIDEO}", "welcome.video"),
        ("video", VIDEO[:10], "welcome.video"),
        ("video", f"{VIDEO}x", "welcome.video"),
        ("video", 12345678901, "welcome.video"),
        ("video", DROPPED, "welcome.video"),
        ("from", "11:59", "welcome.from"),
        ("from", 1020, "welcome.from"),
        ("from", DROPPED, "welcome.from"),
        ("until", "22:01", "welcome.until"),
        ("until", "17:00", "welcome.until"),
        ("until", "16:00", "welcome.until"),
        ("until", DROPPED, "welcome.until"),
        ("volume", 0, "welcome.volume"),
        ("volume", 101, "welcome.volume"),
        ("volume", 2.5, "welcome.volume"),
        ("volume", True, "welcome.volume"),
        ("volume", DROPPED, "welcome.volume"),
        ("minutes", 14, "welcome.minutes"),
        ("minutes", 361, "welcome.minutes"),
        ("loop", True, "welcome.loop"),
    ],
)
def test_a_wrong_welcome_is_named_by_its_field_and_never_quotes_the_video(
    key: str, value: object, field: str
) -> None:
    welcome = dict(WELCOME)
    if value is DROPPED:
        del welcome[key]
    else:
        welcome[key] = value

    with pytest.raises(tv.TvError) as err:
        tv.parse({**MUSIC, "welcome": welcome}, household=HOUSEHOLD)

    said = " ".join(err.value.errors)
    assert f'"{field}"' in said
    assert VIDEO not in said
    assert VIDEO[:10] not in said


@pytest.mark.parametrize(
    "data",
    [
        {**MUSIC, "welcome": f"video:{VIDEO}"},
        {**MUSIC, "welcome": {**WELCOME, f"video:{VIDEO}": None}},
        {**MUSIC, f"video:{VIDEO}": None},
        {**MUSIC, "welcome": [VIDEO]},
    ],
    ids=["a text", "a mistyped key", "a mistyped top key", "a list"],
)
def test_a_mistyped_line_with_the_video_is_not_quoted(data: dict[str, Any]) -> None:
    with pytest.raises(tv.TvError) as err:
        tv.parse(data, household=HOUSEHOLD)

    assert VIDEO not in " ".join(err.value.errors)


def test_welcome_needs_cast_presence_and_a_volume_that_fits_the_receiver() -> None:
    with pytest.raises(tv.TvError) as err:
        tv.parse({k: v for k, v in MUSIC.items() if k != "cast"}, household=HOUSEHOLD)
    assert '"cast"' in str(err.value)

    for household in (None, tv.Household()):
        with pytest.raises(tv.TvError) as err:
            tv.parse(MUSIC, household=household)
        assert '"presence"' in str(err.value)

    with pytest.raises(tv.TvError) as err:
        tv.parse({**MUSIC, "receiver": True}, household=HOUSEHOLD)
    assert '"welcome.volume": is not allowed with "receiver: true"' in str(err.value)

    with pytest.raises(tv.TvError) as err:
        tv.parse({**FULL, "receiver": "yes"})
    assert '"receiver"' in str(err.value)


def test_a_presence_taken_out_of_heating_yaml_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    heating = yaml.safe_load(HEATING.read_text(encoding="utf-8"))
    heating["presence"] = "device_tracker.phone"
    source = tmp_path / "heating.yaml"
    source.write_text(yaml.safe_dump(heating), encoding="utf-8")
    file = tmp_path / "tv.yaml"
    file.write_text(yaml.safe_dump(MUSIC), encoding="utf-8")

    assert tv.main([str(file), "--heating", str(source)]) == 0
    out = capsys.readouterr().out
    assert "music when coming home" in out
    assert VIDEO not in out

    del heating["presence"]
    source.write_text(yaml.safe_dump(heating), encoding="utf-8")
    assert tv.main([str(file), "--heating", str(source)]) == 1
    err = capsys.readouterr().err
    assert "presence" in err
    assert VIDEO not in err


def test_step_1s_validator_refuses_each_new_key_by_its_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A release from before this step knows these keys only: it names the new one."""
    monkeypatch.setattr(tv, "TOP_KEYS", frozenset({"version", "name", "tv", "cast", "notify"}))

    for key, value in (("receiver", False), ("welcome", WELCOME)):
        with pytest.raises(tv.TvError) as err:
            tv.parse({**FULL, key: value}, household=HOUSEHOLD)
        assert f'Field "{key}": is not a known field' in str(err.value)


def test_the_household_of_a_heating_yaml() -> None:
    found = tv.household_of(
        {
            "presence": "zone.home",
            "holiday": {"calendar": "calendar.holidays"},
            "rooms": [
                {"id": "a", "schedule": "input_boolean.guest"},
                {"id": "b", "schedule": "schedule.b"},
                {"id": "c", "schedule": "input_boolean.guest"},
                {"id": "d"},
            ],
        }
    )

    assert found == tv.Household(
        ("zone.home",), True, ("input_boolean.guest",), ("a", "b", "c", "d")
    )


def _home_with(tmp_path: Path, data: dict[str, Any]) -> tuple[Path, Path]:
    heating = yaml.safe_load(HEATING.read_text(encoding="utf-8"))
    heating["presence"] = ["device_tracker.phone"]
    source = tmp_path / "heating.yaml"
    source.write_text(yaml.safe_dump(heating), encoding="utf-8")
    file = tmp_path / "tv.yaml"
    file.write_text(yaml.safe_dump(data), encoding="utf-8")
    return source, file


def _rendered(tmp_path: Path, data: dict[str, Any], language: str) -> list[Any]:
    source, file = _home_with(tmp_path, data)
    return [
        yaml.safe_load(render(source, tv=file, language=language))
        for render in (render_file, render_wall_file, partial(render_wall_file, look=NEON))
    ]


def _without_volume_keys(node: Any) -> Any:
    if isinstance(node, dict):
        return {key: _without_volume_keys(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_without_volume_keys(v) for v in node if v not in ("volume_down", "volume_up")]
    return node


@pytest.mark.parametrize("language", ["en", "de"])
def test_a_receiver_takes_louder_and_quieter_from_the_three_views_and_nothing_else(
    tmp_path: Path, language: str
) -> None:
    plain = _rendered(tmp_path, FULL, language)
    behind = _rendered(tmp_path, {**FULL, "receiver": True}, language)

    assert "volume_up" in yaml.safe_dump(plain[0])
    assert behind[0] == _without_volume_keys(plain[0])
    for before, after in zip(plain[1:], behind[1:], strict=True):
        card = after["views"][0]["cards"][0]
        assert card["tv"].pop("receiver") is True
        assert after == before
    assert check_dashboard(behind[0]) == []


@pytest.mark.parametrize(
    ("language", "name"), [("en", "Music when coming home"), ("de", "Musik beim Heimkommen")]
)
def test_welcome_adds_the_switch_to_more_and_nothing_else(
    tmp_path: Path, language: str, name: str
) -> None:
    plain = _rendered(tmp_path, FULL, language)
    music = _rendered(tmp_path, MUSIC, language)

    assert check_dashboard(music[0]) == []
    assert music[1:] == plain[1:]
    (more,) = [view for view in music[0]["views"] if view["path"] == "more"]
    found = [
        card
        for section in more["sections"]
        for card in section["cards"]
        if card.get("entity") == tv.WELCOME_SWITCH
    ]
    assert [(c["type"], c["name"], c["tap_action"]) for c in found] == [
        ("tile", name, {"action": "toggle"})
    ]
    for section in more["sections"]:
        section["cards"] = [c for c in section["cards"] if c not in found]
    assert music[0] == plain[0]
    assert VIDEO not in yaml.safe_dump(music)


def test_without_the_new_keys_the_generated_files_are_step_1s(tmp_path: Path) -> None:
    """The golden files are step 1's, untouched; the automations of a file without ``welcome``
    are the three of step 1, whatever the household and the lamps."""
    parsed = tv.parse(FULL)

    assert tv.automations(parsed) == tv.automations(parsed, HOUSEHOLD, ["switch.lamp"])
    assert [a["id"] for a in tv.automations(parsed)] == [
        "cave_tv_off",
        "cave_tv_message",
        "cave_tv_parcels",
    ]


def test_the_generator_takes_the_lamps_b3_switches_off(tmp_path: Path) -> None:
    source, file = _home_with(tmp_path, MUSIC)
    lamps = tmp_path / "lamps.yaml"
    lamps.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "lamps": [
                    {"id": "desk", "name": "Desk", "entity": "switch.desk"},
                    {
                        "id": "hall",
                        "name": "Hall",
                        "entity": "switch.hall",
                        "off_when_away": False,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    arguments = [str(source), str(tmp_path / "dashboard.yaml"), "--tv", str(file)]
    arguments += ["--lamps", str(lamps), "--automations", str(tmp_path / "automations")]

    assert main(arguments) == 0

    text = (tmp_path / "automations" / "tv.yaml").read_text(encoding="utf-8")
    (welcome,) = [a for a in yaml.safe_load(text) if a["id"] == "cave_tv_welcome"]
    conditions = yaml.safe_dump(welcome["conditions"])
    assert "switch.desk" in conditions
    assert "switch.hall" not in conditions
    assert text.count(VIDEO) == 1


def test_every_video_and_playlist_in_the_repository_is_an_invented_one() -> None:
    """The last of the 11 characters of a real video id is never ``_``; the one playlist named
    anywhere is ``example-playlist_``."""
    root = Path(__file__).resolve().parents[2]
    videos: set[str] = set()
    lists: set[str] = set()
    named = re.compile(
        r"""(?:vnd\.youtube://|[?&]v=|youtu\.be/|\bvideo["']?:\s*["']?)"""
        r"([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])"
    )
    starts = re.compile(r"""\bstarts["']?:\s*\[([^\]{}]*)\]""")
    playlist = re.compile(r"""(?:[?&]list=|\bplaylist["']?:\s*["'])([A-Za-z0-9_-]{13,64})""")
    for folder in ("custom_components", "docs", "homeassistant", "ops", "sim", "tests", "tools"):
        for path in (root / folder).rglob("*"):
            if path.suffix in (".py", ".yaml", ".md", ".js", ".json"):
                text = path.read_text(encoding="utf-8")
                videos.update(named.findall(text))
                lists.update(playlist.findall(text))
                for listed in starts.findall(text):
                    videos.update(re.findall(r"""["']([A-Za-z0-9_-]{11})["']""", listed))

    assert VIDEO in videos
    assert len(videos) > 1, "the guide's songs are found too"
    assert [video for video in videos if not video.endswith("_")] == []
    assert lists == {"example-playlist_"}


# ---- a playlist --------------------------------------------------------------------------------

PLAYLIST = "example-playlist_"
STARTS = [VIDEO, "example-2__"]
LISTED = {key: value for key, value in WELCOME.items() if key != "video"}
LISTED |= {"playlist": PLAYLIST, "starts": STARTS}


def test_a_playlist_with_its_starts() -> None:
    found = tv.parse({**FULL, "welcome": LISTED}, household=HOUSEHOLD).welcome

    assert found is not None
    assert (found.video, found.playlist, found.starts) == (None, PLAYLIST, tuple(STARTS))
    many = [f"example{number:03}_" for number in range(50)]
    assert tv.parse({**FULL, "welcome": {**LISTED, "starts": many}}, household=HOUSEHOLD)


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"video": VIDEO}, '"welcome.playlist": is not allowed beside'),
        ({"playlist": DROPPED}, '"welcome.starts": needs "welcome.playlist"'),
        ({"playlist": DROPPED, "starts": DROPPED}, '"welcome.video"'),
        ({"starts": DROPPED}, '"welcome.starts": must be a list'),
        ({"starts": []}, '"welcome.starts": must be a list'),
        ({"starts": VIDEO}, '"welcome.starts": must be a list'),
        ({"starts": [f"example{n:03}_" for n in range(51)]}, '"welcome.starts": must be a list'),
        ({"starts": [VIDEO, "short"]}, '"welcome.starts", entry 2'),
        ({"starts": [f"{VIDEO}&t=1"]}, '"welcome.starts", entry 1'),
        ({"starts": ["a'}}{{x_1_"]}, '"welcome.starts", entry 1'),
        ({"starts": [12345678901]}, '"welcome.starts", entry 1'),
        ({"starts": [VIDEO, VIDEO]}, "already in the list"),
        ({"playlist": f"https://www.youtube.com/playlist?list={PLAYLIST}"}, '"welcome.playlist"'),
        ({"playlist": f"{PLAYLIST}&index=2"}, '"welcome.playlist"'),
        ({"playlist": f"{PLAYLIST}#t"}, '"welcome.playlist"'),
        ({"playlist": VIDEO}, '"welcome.playlist"'),
        ({"playlist": "x" * 65}, '"welcome.playlist"'),
        ({"playlist": None}, '"welcome.playlist"'),
        ({"minutes": 60}, '"welcome.minutes": is not allowed with "welcome.playlist"'),
        ({"minutes": 120}, '"welcome.minutes": is not allowed'),
    ],
)
def test_a_wrong_playlist_is_named_by_its_field_and_quotes_no_id(
    change: dict[str, Any], field: str
) -> None:
    welcome = {**LISTED, **change}
    welcome = {key: value for key, value in welcome.items() if value is not DROPPED}

    with pytest.raises(tv.TvError) as err:
        tv.parse({**FULL, "welcome": welcome}, household=HOUSEHOLD)

    said = " ".join(err.value.errors)
    assert field in said
    assert PLAYLIST not in said
    assert "example-" not in said


# ---- F16: the TV in its room and on the floor plan (work package 104) ---------------------------

IN_A_ROOM = {**FILE, "room": "office"}
ON_A_PLAN = (
    "version: 2\nfloors:\n  - id: ground\n    name: Ground\n    view_box: [0, 0, 100, 100]\n"
    "    rooms:\n      - {id: office, shape: {rect: [0, 0, 90, 90]}}\n    tv: {at: [70, 70]}\n"
)


@pytest.mark.parametrize(
    ("room", "said"),
    [
        ("attic", '"attic" is not a room of heating.yaml; its rooms are: "office"'),
        (5, "must be the id of a room"),
        ("hall", "watched_rooms"),
    ],
)
def test_a_room_that_is_no_heated_room_is_refused(room: object, said: str) -> None:
    household = tv.Household(rooms=("office",), watched_rooms=("hall",))

    with pytest.raises(tv.TvError) as raised:
        tv.parse({**FILE, "room": room}, household=household)

    assert said in " ".join(raised.value.errors)
    assert raised.value.errors[0].startswith('Field "room"')


def _files(tmp_path: Path, data: dict[str, Any]) -> tuple[Path, Path]:
    path = tmp_path / "tv.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    plan = tmp_path / "plan.yaml"
    plan.write_text(ON_A_PLAN, encoding="utf-8")
    return path, plan


def _room_page(text: str) -> list[dict[str, Any]]:
    (page,) = [v for v in yaml.safe_load(text)["views"] if v["path"] == "room-office"]
    return [card for section in page["sections"] for card in section["cards"]]


@pytest.mark.parametrize(
    ("language", "on", "off", "lost"),
    [
        (
            "en",
            "Living room TV: on",
            "Living room TV: off",
            "The TV cannot be reached. Switch it on with its remote.",
        ),
        (
            "de",
            "Living room TV: an",
            "Living room TV: aus",
            "Der Fernseher ist nicht erreichbar. Schalte ihn mit seiner Fernbedienung ein.",
        ),
    ],
)
def test_the_rooms_page_has_one_tile_for_each_state_and_none_while_lost(
    tmp_path: Path, language: str, on: str, off: str, lost: str
) -> None:
    path, _plan = _files(tmp_path, IN_A_ROOM)
    cards = _room_page(render_file(HEATING, tv=path, language=language))

    found = {
        card["name"]: (card["entity"], card["icon"], card["visibility"][0]["state"])
        for card in cards
        if str(card.get("entity", "")).startswith("input_button.cave_tv")
    }
    assert found == {
        on: (tv.OFF_BUTTON, "mdi:television-play", "on"),
        off: (tv.ON_BUTTON, "mdi:television", "off"),
    }
    (said,) = [c for c in cards if lost in str(c.get("content", ""))]
    assert said["visibility"] == [{"condition": "state", "entity": TV, "state_not": ["on", "off"]}]
    assert "tap_action" not in said


def test_a_tv_without_a_room_or_a_place_changes_nothing(tmp_path: Path) -> None:
    path, plan = _files(tmp_path, FILE)
    plan.write_text(ON_A_PLAN.replace("    tv: {at: [70, 70]}\n", ""), encoding="utf-8")

    heating = render_file(HEATING, tv=path, plan=plan)
    wall = render_wall_file(HEATING, tv=path, plan=plan, look=NEON)

    assert tv.ON_BUTTON not in heating + wall
    assert "tvStart" not in wall


@pytest.mark.parametrize("placed_by", ["room", "plan"])
def test_a_room_or_a_place_gives_the_start_view_and_the_wall_switch_on(
    tmp_path: Path, placed_by: str
) -> None:
    path, plan = _files(tmp_path, IN_A_ROOM if placed_by == "room" else FILE)
    place = plan if placed_by == "plan" else None

    dashboard = render_file(HEATING, tv=path, plan=place)
    start = [c for c in _cards(dashboard) if c.get("entity") == tv.ON_BUTTON]
    wall = yaml.safe_load(render_wall_file(HEATING, tv=path, plan=place))
    card = wall["views"][0]["cards"][0]

    assert [c["visibility"][0]["state"] for c in start] == ["off"]
    assert card["tv"]["on"] == tv.ON_BUTTON
    assert ["en.tvStart", "Switch on"] in card["words"]
    assert check_dashboard(yaml.safe_load(dashboard)) == []


def test_the_generator_writes_the_floor_plan_and_switch_on_from_the_plan(tmp_path: Path) -> None:
    path, plan = _files(tmp_path, FILE)
    output, automations = tmp_path / "heating-dashboard.yaml", tmp_path / "automations"

    code = main(
        [
            *(str(HEATING), str(output), "--tv", str(path), "--plan", str(plan)),
            *("--automations", str(automations)),
        ]
    )

    assert code == 0
    written = yaml.safe_load((automations / "tv.yaml").read_text(encoding="utf-8"))
    assert [item["id"] for item in written] == ["cave_tv_off", "cave_tv_on"]
    for name in ("floor_plan.yaml", "neon.yaml", output.name):
        assert TV in (tmp_path / name).read_text(encoding="utf-8"), name
    floors = yaml.safe_load((tmp_path / "floor_plan.yaml").read_text(encoding="utf-8"))
    assert floors["views"][0]["cards"][0]["floors"][0]["tv"] == {
        "entity": TV,
        "name": "Living room TV",
        "at": [70, 70],
        "on": tv.ON_BUTTON,
        "off": tv.OFF_BUTTON,
    }


# ---------------------------------------------------------------------------------------------
# The lamp that follows a film: film_lamp (F13)
# ---------------------------------------------------------------------------------------------

FILM = {"lamp": "desk", "apps": ["Netflix"]}
DESK = {"version": 1, "lamps": [{"id": "desk", "name": "Desk", "entity": "switch.desk"}]}


@pytest.mark.parametrize(
    ("data", "lamps", "said"),
    [
        ({**FULL, "film_lamp": "desk"}, ["desk"], 'field "film_lamp": must be a mapping'),
        ({**FILE, "film_lamp": FILM}, ["desk"], 'field "film_lamp": needs "cast"'),
        ({**FULL, "film_lamp": FILM}, None, "needs a cave/lamps.yaml"),
        ({**FULL, "film_lamp": FILM}, ["hall"], 'field "film_lamp.lamp"'),
        ({**FULL, "film_lamp": {"apps": ["Netflix"]}}, ["desk"], 'field "film_lamp.lamp"'),
        ({**FULL, "film_lamp": {"lamp": "desk"}}, ["desk"], 'field "film_lamp.apps"'),
        ({**FULL, "film_lamp": {**FILM, "apps": []}}, ["desk"], 'field "film_lamp.apps"'),
        ({**FULL, "film_lamp": {**FILM, "apps": "Netflix"}}, ["desk"], 'field "film_lamp.apps"'),
        ({**FULL, "film_lamp": {**FILM, "apps": ["a"] * 21}}, ["desk"], 'field "film_lamp.apps"'),
        ({**FULL, "film_lamp": {**FILM, "apps": ["a", " "]}}, ["desk"], "entry 2"),
        ({**FULL, "film_lamp": {**FILM, "apps": [1]}}, ["desk"], "entry 1"),
        ({**FULL, "film_lamp": {**FILM, "apps": ["a\nb"]}}, ["desk"], "entry 1"),
        ({**FULL, "film_lamp": {**FILM, "apps": ["a", "a"]}}, ["desk"], "already in the list"),
        ({**FULL, "film_lamp": {**FILM, "off": 1}}, ["desk"], 'field "film_lamp.off"'),
    ],
)
def test_a_wrong_film_lamp_is_named_by_its_field(
    data: dict[str, Any], lamps: list[str] | None, said: str
) -> None:
    with pytest.raises(tv.TvError) as err:
        tv.parse(data, lamps=lamps)

    assert said.lower() in " ".join(err.value.errors).lower()


def test_the_validator_reads_the_lamps_beside_the_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file, lamps = tmp_path / "tv.yaml", tmp_path / "lamps.yaml"
    file.write_text(yaml.safe_dump({**FULL, "film_lamp": FILM}), encoding="utf-8")
    lamps.write_text(yaml.safe_dump(DESK), encoding="utf-8")
    arguments = [str(file), "--heating", str(HEATING)]

    assert tv.main(arguments) == 1
    assert "lamps.yaml" in capsys.readouterr().err
    assert tv.main([*arguments, "--lamps", str(lamps)]) == 0
    assert "a lamp follows a film" in capsys.readouterr().out


def test_the_generator_writes_the_film_lamps_automation_and_changes_nothing_else(
    tmp_path: Path,
) -> None:
    lamps = tmp_path / "lamps.yaml"
    lamps.write_text(yaml.safe_dump(DESK), encoding="utf-8")

    def made(name: str, data: dict[str, Any]) -> dict[str, str]:
        folder = tmp_path / name
        folder.mkdir()
        source = folder / "tv.yaml"
        source.write_text(yaml.safe_dump(data), encoding="utf-8")
        arguments = [str(HEATING), str(folder / "dashboard.yaml"), "--tv", str(source)]
        arguments += ["--lamps", str(lamps), "--automations", str(folder / "automations")]
        assert main(arguments) == 0
        return {
            "dashboard": (folder / "dashboard.yaml").read_text(encoding="utf-8"),
            "tv": (folder / "automations" / "tv.yaml").read_text(encoding="utf-8"),
        }

    without, with_it = made("without", FULL), made("with", {**FULL, "film_lamp": FILM})

    assert with_it["dashboard"] == without["dashboard"]
    before, after = yaml.safe_load(without["tv"]), yaml.safe_load(with_it["tv"])
    assert after[:-1] == before
    assert with_it["tv"].startswith(without["tv"])
    assert after[-1]["id"] == "cave_tv_film_lamp"
    assert after[-1]["alias"] == "Cave: TV film lamp"


# ---- F17: off when everybody leaves -------------------------------------------------------------


def _leaving(household: tv.Household) -> dict[str, Any]:
    parsed = tv.parse({**FILE, "off_when_leaving": True}, household=household)
    (found,) = [a for a in tv.automations(parsed, household) if a["id"] == "cave_tv_leaving"]
    return found


@pytest.mark.parametrize("presence", [(), ("person.a",)])
@pytest.mark.parametrize("holiday", [False, True])
def test_off_when_leaving_presses_the_off_button_at_the_lamps_moments(
    presence: tuple[str, ...], holiday: bool
) -> None:
    found = _leaving(tv.Household(presence=presence, holiday=holiday))

    heating = lamps.Heating(rooms={}, presence=bool(presence), holiday=holiday)
    assert found["triggers"] == lamps.becomes_away_triggers(heating)
    assert found["actions"] == [
        {"action": "input_button.press", "target": {"entity_id": "input_button.cave_tv_off"}}
    ]
    assert "conditions" not in found
    assert found["mode"] == "single"


@pytest.mark.parametrize("value", [None, False])
def test_without_off_when_leaving_the_automations_are_the_same(value: bool | None) -> None:
    household = tv.Household(presence=("person.a",), holiday=True)
    data = FULL if value is None else {**FULL, "off_when_leaving": value}

    found = tv.automations(tv.parse(data), household)

    assert tv.render_automations(found) == tv.render_automations(
        tv.automations(tv.parse(FULL), household)
    )
    assert "cave_tv_leaving" not in [item["id"] for item in found]


@pytest.mark.parametrize("value", ["yes please", 1, {}])
def test_off_when_leaving_is_true_or_false(value: object) -> None:
    with pytest.raises(tv.TvError) as err:
        tv.parse({**FILE, "off_when_leaving": value})

    assert err.value.errors == ['Field "off_when_leaving": must be true or false.']


def test_off_when_leaving_needs_the_heating_to_make_it() -> None:
    with pytest.raises(tv.TvError):
        tv.automations(tv.parse({**FILE, "off_when_leaving": True}))


def test_the_validator_and_the_generator_take_off_when_leaving(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file = tmp_path / "tv.yaml"
    file.write_text(yaml.safe_dump({**FILE, "off_when_leaving": True}), encoding="utf-8")

    assert tv.main([str(file), "--heating", str(HEATING)]) == 0
    assert "off when everybody leaves" in capsys.readouterr().out
    assert files(tmp_path, {**FILE, "off_when_leaving": True}) == {"tv.yaml"}
    written = yaml.safe_load((tmp_path / "automations" / "tv.yaml").read_text(encoding="utf-8"))
    assert [item["id"] for item in written] == ["cave_tv_off", "cave_tv_leaving"]
