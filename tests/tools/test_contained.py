"""A programming error while making one optional file's cards (finding B2): a notice stands in
their place, every other card is written, and an error in the heating's own part writes nothing."""

from __future__ import annotations

import difflib
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.dashboard_inputs import FILES, inputs
from tools import dashboard_texts, render_dashboard

PANELS = ("wall.yaml", "neon.yaml", "floor_plan.yaml")


def _generate(folder: Path, language: str = "en", which: str = "everything") -> int:
    home = inputs()[which]
    folder.mkdir()
    arguments = [str(folder / "heating.in"), str(folder / "heating.yaml"), "--language", language]
    for name, data in home.items():
        source = folder / f"{name}.in"
        source.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
        if name in FILES:
            arguments += [f"--{name}", str(source)]
    return render_dashboard.main([*arguments, "--automations", str(folder / "automations")])


def _made(folder: Path) -> dict[str, Any]:
    return {path.name: yaml.safe_load(path.read_text()) for path in folder.glob("*.yaml")}


def _cards(dashboard: dict[str, Any]) -> list[str]:
    """Every card of the sections' views, in order, each with its view's path."""
    return [
        yaml.safe_dump([view["path"], card])
        for view in dashboard["views"]
        for section in view.get("sections", [])
        for card in section["cards"]
    ]


def _notice(file: str, language: str = "en") -> dict[str, str]:
    text = dashboard_texts.TEXTS["cards_failed"][language].format(file=f"{file}.yaml")
    return {"type": "markdown", "content": text}


def _line(file: str) -> str:
    return f"render_dashboard: the cards for {file}.yaml could not be made: KeyError\n"


def _break(monkeypatch: pytest.MonkeyPatch, *helpers: str) -> None:
    def broken(*args: Any, **kwargs: Any) -> Any:
        raise KeyError("sensor.zzmarked")

    for helper in helpers:
        monkeypatch.setattr(render_dashboard, helper, broken)


CASES = [
    ("costs", "_costs_view"),
    ("garage", "garage_status"),
    ("garage", "_garage_section"),
    ("cooling", "cooling_status"),
    ("cooling", "_cooling_section"),
    ("lamps", "lamp_cards"),
    ("lamps", "_lived_in_cards"),
    ("laundry", "laundry_status"),
    ("laundry", "_laundry_section"),
    ("laundry", "laundry_entities"),
    ("parcels", "parcels_status"),
    ("parcels", "_parcels_view"),
    ("cameras", "camera_card"),
    ("bins", "bins_status"),
    ("bins", "_bins_section"),
    ("dwd", "warnings_status"),
    ("dwd", "_warnings_section"),
    ("dwd", "pollen_status"),
    ("dwd", "_pollen_section"),
    ("batteries", "battery_outlook_template"),
    ("tv", "tv_cards"),
    ("tv", "tv_room_cards"),
    ("tv", "tv_welcome_cards"),
    ("tv", "tv_wall"),
    ("household", "shopping_status"),
    ("household", "_shopping_view"),
    ("household", "appointments_status"),
    ("household", "_appointments_view"),
]
# What the wall card holds of a file; ``words`` follow from the other keys.
ON_THE_WALL = {"laundry": {"machines"}, "tv": {"tv"}}


def test_every_file_of_a_home_has_a_case() -> None:
    # ``plan`` has tests of its own below.
    files = {file for file, _ in CASES} | {"plan"}
    assert files == set(FILES) == set(render_dashboard._OPTIONAL_FILES)


@pytest.mark.parametrize(("file", "helper"), CASES)
def test_one_files_error_leaves_out_its_cards_alone(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    file: str,
    helper: str,
) -> None:
    assert _generate(tmp_path / "good") == 0
    capsys.readouterr()
    _break(monkeypatch, helper)

    # Success: `cave apply` shows the line, and an update is not held to have failed.
    assert _generate(tmp_path / "bad") == 0

    assert capsys.readouterr().err == _line(file)
    good, bad = _made(tmp_path / "good"), _made(tmp_path / "bad")
    assert sorted(bad) == sorted(good)
    assert "zzmarked" not in str(bad)
    notice = yaml.safe_dump(_notice(file))
    shown = 0
    for name in ("heating.yaml", "month.yaml"):
        before, after = _cards(good[name]) if name == "heating.yaml" else [], []
        if name == "heating.yaml":
            after = _cards(bad[name])
        else:
            assert bad[name] == good[name]
        for kind, _, _, start, end in difflib.SequenceMatcher(
            a=before, b=after, autojunk=False
        ).get_opcodes():
            if kind != "equal":
                # What is gone has the notice where it was, and nothing else is new.
                new = [yaml.safe_load(card)[1] for card in after[start:end]]
                assert new, kind
                assert all(yaml.safe_dump(card) == notice for card in new)
                shown += len(new)
    for name in PANELS:
        for old, view in zip(good[name]["views"], bad[name]["views"], strict=True):
            (card,), (was,) = view["cards"], old["cards"]
            if card == was:
                continue
            assert card["type"] == "vertical-stack"
            first, rest = card["cards"]
            assert first == _notice(file)
            # The card itself is the same but for what came of the file.
            own = ON_THE_WALL.get(file, set()) | {"words"}
            assert {k: v for k, v in rest.items() if k not in own} == {
                k: v for k, v in was.items() if k not in own
            }
            shown += 1
    assert shown


def test_the_notice_is_in_the_households_language(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _break(monkeypatch, "_garage_section")

    assert _generate(tmp_path / "de", "de") == 0

    cards = _cards(_made(tmp_path / "de")["heating.yaml"])
    assert any(yaml.safe_load(card)[1] == _notice("garage", "de") for card in cards)


def test_two_files_errors_are_each_named_on_the_wall(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _break(monkeypatch, "tv_wall", "laundry_entities")

    assert _generate(tmp_path / "bad") == 0

    (card,) = _made(tmp_path / "bad")["wall.yaml"]["views"][0]["cards"]
    *notices, wall = card["cards"]
    assert notices == [_notice("laundry"), _notice("tv")]
    assert wall["machines"] == []
    assert "tv" not in wall
    for kept in ("rooms", "lamps", "cameras"):
        assert wall[kept], kept
    assert sorted(capsys.readouterr().err.splitlines(keepends=True)) == [
        _line("laundry"),
        _line("tv"),
    ]


def test_a_camera_that_cannot_be_put_on_the_plan_is_left_off_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _generate(tmp_path / "good", which="plan") == 0
    capsys.readouterr()
    _break(monkeypatch, "plan_camera")

    assert _generate(tmp_path / "bad", which="plan") == 0

    assert capsys.readouterr().err == _line("cameras")
    good, bad = _made(tmp_path / "good"), _made(tmp_path / "bad")
    for name, view in (("floor_plan.yaml", 0), ("neon.yaml", 1)):
        (card,) = bad[name]["views"][view]["cards"]
        (was,) = good[name]["views"][view]["cards"]
        first, rest = card["cards"]
        assert first == _notice("cameras")
        assert any("cameras" in floor for floor in was["floors"])
        assert rest["floors"] == [
            {key: value for key, value in floor.items() if key != "cameras"}
            for floor in was["floors"]
        ]


def test_a_plan_card_that_cannot_be_made_leaves_the_wall_its_rooms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _break(monkeypatch, "plan_card")

    assert _generate(tmp_path / "bad", which="plan") == 0

    made = _made(tmp_path / "bad")
    (floor,) = made["floor_plan.yaml"]["views"][0]["cards"]
    assert floor == _notice("plan")
    # No second view of the neon look: a wall has no way back from one without tabs.
    (view,) = made["neon.yaml"]["views"]
    notice, rooms = view["cards"][0]["cards"]
    assert notice == _notice("plan")
    assert rooms["type"] == "custom:cave-neon-card"
    assert "tabs" not in rooms
    assert capsys.readouterr().err == _line("plan")


@pytest.mark.parametrize(
    ("helpers", "file"),
    [
        (("warnings_status", "pollen_status", "_warnings_section", "_pollen_section"), "dwd"),
        (("shopping_status", "appointments_status"), "household"),
    ],
)
def test_one_notice_stands_for_a_files_neighbouring_cards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, helpers: tuple[str, ...], file: str
) -> None:
    _break(monkeypatch, *helpers)

    assert _generate(tmp_path / "bad") == 0

    cards = [yaml.safe_load(card) for card in _cards(_made(tmp_path / "bad")["heating.yaml"])]
    views = [path for path, card in cards if card == _notice(file)]
    assert views
    assert len(views) == len(set(views))


@pytest.mark.parametrize("error", [MemoryError, render_dashboard.DashboardError])
@pytest.mark.parametrize("helper", ["garage_status", "_garage_section", "_costs_view", "tv_wall"])
def test_a_refusal_or_a_lack_of_memory_is_not_contained(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, helper: str, error: type[Exception]
) -> None:
    def broken(*args: Any, **kwargs: Any) -> Any:
        raise error("no")

    monkeypatch.setattr(render_dashboard, helper, broken)

    if error is MemoryError:
        with pytest.raises(MemoryError):
            _generate(tmp_path / "bad")
    else:
        assert _generate(tmp_path / "bad") == 1

    assert [path.name for path in (tmp_path / "bad").iterdir() if path.suffix != ".in"] == []


@pytest.mark.parametrize(
    "helper", ["_banner", "_card_room", "_maintenance_view", "windows_line_template"]
)
def test_an_error_in_the_heatings_own_part_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, helper: str
) -> None:
    _break(monkeypatch, helper)

    with pytest.raises(KeyError):
        _generate(tmp_path / "bad")

    assert [path.name for path in (tmp_path / "bad").iterdir() if path.suffix != ".in"] == []
