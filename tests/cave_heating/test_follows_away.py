"""A room kept out of the away setback: the room key ``follows_away`` (concept sections 5.1 and
5.3, row 5), in the file and in the decision table. Through Home Assistant in
test_follows_away_ha.py."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from custom_components.cave_heating.logic import (
    Boost,
    HolidayTarget,
    HomeMode,
    Override,
    Preset,
    Reason,
    RoomMode,
    RoomState,
    decide,
    is_away,
)
from custom_components.cave_heating.schema import ConfigError, parse
from custom_components.cave_heating.validate import main

T0 = datetime(2026, 11, 16, 8, 0, tzinfo=UTC)
COMFORT, ECO, AWAY = 24.0, 8.0, 16.0


def _room(**fields: Any) -> dict[str, Any]:
    return {
        "id": "guest_room",
        "name": "Gästezimmer",
        "trvs": [{"entity": "climate.gast"}],
        "schedule": "input_boolean.guest_mode",
        **fields,
    }


def _errors(room: dict[str, Any]) -> list[str]:
    with pytest.raises(ConfigError) as caught:
        parse({"version": 1, "rooms": [room]})
    return caught.value.errors


# --- The key in heating.yaml ------------------------------------------------------------------


def test_a_room_without_the_key_follows_away() -> None:
    """The default: every room of an existing file stays as it was."""
    assert parse({"version": 1, "rooms": [_room()]}).rooms[0].follows_away is True


@pytest.mark.parametrize("value", [True, False])
def test_the_key_is_read(value: bool) -> None:
    config = parse({"version": 1, "rooms": [_room(follows_away=value)]})
    assert config.rooms[0].follows_away is value
    assert config.version == 1


@pytest.mark.parametrize(
    ("raw", "shown"), [("no", '"no"'), (0, "0"), (1, "1"), (None, "None"), ("false", '"false"')]
)
def test_the_key_must_be_a_boolean(raw: object, shown: str) -> None:
    assert _errors(_room(follows_away=raw)) == [
        f'Room "guest_room" (rooms[0]), field "follows_away": must be true or false, but is '
        f"{shown}."
    ]


def test_the_validator_accepts_the_key_and_refuses_a_value_that_is_not_a_boolean(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """What ``./cave apply`` runs (concept section 5.1)."""
    good = tmp_path / "good.yaml"
    good.write_text(
        yaml.safe_dump({"version": 1, "rooms": [_room(follows_away=False)]}), encoding="utf-8"
    )
    bad = tmp_path / "bad.yaml"
    bad.write_text(
        yaml.safe_dump({"version": 1, "rooms": [_room(follows_away="no")]}), encoding="utf-8"
    )
    assert main([str(good)]) == 0
    assert main([str(bad)]) == 1
    assert 'field "follows_away": must be true or false' in capsys.readouterr().err


# --- Row 5 in the decision table ------------------------------------------------------------


def _decide(
    *,
    follows_away: bool,
    home_mode: HomeMode = HomeMode.AUTO,
    occupied: bool = True,
    schedule: bool,
    hand: Boost | Override | None = None,
    mode: RoomMode = RoomMode.HEAT,
    window: bool = False,
    holiday: HolidayTarget | None = None,
    preheat: bool = False,
) -> tuple[float, Preset, Reason, bool]:
    decision = decide(
        home_mode=home_mode,
        room=RoomState(comfort=COMFORT, eco=ECO, mode=mode, hand=hand),
        window_paused=window,
        away=is_away(home_mode, occupied, follows_away),
        schedule_is_on=schedule,
        away_temperature=AWAY,
        preheat=preheat,
        holiday=holiday,
    )
    return decision.target, decision.preset, decision.reason, decision.heating


AWAY_CAUSES = {"home_mode": (HomeMode.AWAY, True), "presence": (HomeMode.AUTO, False)}


@pytest.mark.parametrize("cause", list(AWAY_CAUSES))
@pytest.mark.parametrize("schedule", [True, False])
def test_a_room_that_follows_away_is_at_the_away_temperature(cause: str, schedule: bool) -> None:
    """``follows_away: true``, also set explicitly: row 5 as before, whatever the schedule."""
    home_mode, occupied = AWAY_CAUSES[cause]
    assert _decide(
        follows_away=True, home_mode=home_mode, occupied=occupied, schedule=schedule
    ) == (AWAY, Preset.AWAY, Reason.AWAY, True)


@pytest.mark.parametrize("cause", list(AWAY_CAUSES))
def test_a_room_that_does_not_follow_away_keeps_its_schedule(cause: str) -> None:
    """``follows_away: false``: row 5 is skipped, rows 7 and 8 decide; the guest switch on is
    comfort (24 °C), off is eco (8 °C), also while nobody is home."""
    home_mode, occupied = AWAY_CAUSES[cause]
    on = _decide(follows_away=False, home_mode=home_mode, occupied=occupied, schedule=True)
    off = _decide(follows_away=False, home_mode=home_mode, occupied=occupied, schedule=False)
    assert on == (COMFORT, Preset.COMFORT, Reason.COMFORT, True)
    assert off == (ECO, Preset.ECO, Reason.ECO, True)


def test_a_room_that_does_not_follow_away_is_pre_heated_while_the_home_is_away() -> None:
    """Row 6 comes after the skipped row 5."""
    assert _decide(follows_away=False, home_mode=HomeMode.AWAY, schedule=False, preheat=True) == (
        COMFORT,
        Preset.COMFORT,
        Reason.PREHEAT,
        True,
    )


def test_with_someone_home_the_key_changes_nothing() -> None:
    for follows_away in (True, False):
        assert _decide(follows_away=follows_away, schedule=True)[2] is Reason.COMFORT
        assert _decide(follows_away=follows_away, schedule=False)[2] is Reason.ECO


def test_every_other_row_still_applies_to_a_room_that_does_not_follow_away() -> None:
    """Rows 1 to 4 are unchanged: summer, the room off, the window pause, a boost or an
    override. The holiday (rows 4b and 4c) is not given to such a room by the controller
    (test_follows_away_ha.py); given, it is applied as to any room."""
    away = {"follows_away": False, "home_mode": HomeMode.AWAY, "schedule": True}
    summer = _decide(follows_away=False, home_mode=HomeMode.OFF, schedule=True)
    assert summer[2:] == (Reason.SUMMER, False)
    assert _decide(**away, mode=RoomMode.OFF)[2:] == (Reason.ROOM_OFF, False)
    assert _decide(**away, window=True)[2:] == (Reason.WINDOW, False)
    boost = Boost(25.0, T0 + timedelta(minutes=30))
    assert _decide(**away, hand=boost) == (25.0, Preset.BOOST, Reason.BOOST, True)
    override = Override(T0 + timedelta(hours=1), target=20.0)
    assert _decide(**away, hand=override) == (20.0, Preset.NONE, Reason.OVERRIDE, True)
    holiday = _decide(**away, holiday=HolidayTarget(9.0, warmup=False))
    assert holiday == (9.0, Preset.AWAY, Reason.HOLIDAY, True)
    warmup = _decide(**away, holiday=HolidayTarget(26.0, warmup=True))
    assert warmup == (26.0, Preset.BOOST, Reason.WARMUP, True)


def test_row_5_s_condition_for_a_room() -> None:
    """``is_away``: the home's away for a room that follows it, never for one that does not."""
    assert is_away(HomeMode.AWAY, True) is True
    assert is_away(HomeMode.AUTO, False) is True
    assert is_away(HomeMode.AUTO, True) is False
    assert is_away(HomeMode.AWAY, False, follows_away=True) is True
    assert is_away(HomeMode.AWAY, False, follows_away=False) is False
    assert is_away(HomeMode.AUTO, False, follows_away=False) is False
