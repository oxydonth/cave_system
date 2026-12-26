"""On our way without Home Assistant (work package 109; Z1, Z5, Z6 and Z8 of concept section 5.20):
the press, the arrival, the six hours and the state file, with simulated time in 2030."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from custom_components.cave_heating.on_our_way import LIMIT, End, Finished, OnOurWay

NOW = datetime(2030, 1, 9, 12, 0, tzinfo=UTC)
MIN, HOUR = timedelta(minutes=1), timedelta(hours=1)


def pressed(*, holiday: bool = False, seen: bool = False) -> OnOurWay:
    way = OnOurWay()
    way.press(NOW, holiday=holiday, seen=seen)
    return way


def test_it_runs_from_the_press_for_six_hours_and_not_a_second_longer() -> None:
    way = pressed()
    assert timedelta(hours=6) == LIMIT
    assert way.running(NOW)
    assert way.step(NOW + LIMIT - timedelta(seconds=1), seen=False) is None
    assert way.next_deadline() == NOW + LIMIT
    assert not way.running(NOW + LIMIT), "by the time alone, also when no step runs"
    assert way.step(NOW + LIMIT, seen=False) == Finished(End.TIME_UP, holiday=False)
    assert (way.run, way.next_deadline()) == (None, None)
    assert way.step(NOW + LIMIT, seen=False) is None, "told once"


@pytest.mark.parametrize("holiday", [False, True])
def test_the_first_home_after_nobody_was_seen_is_the_arrival(holiday: bool) -> None:
    way = pressed(holiday=holiday)
    assert way.step(NOW + HOUR, seen=False) is None
    assert way.step(NOW + 2 * HOUR, seen=True) == Finished(End.ARRIVED, holiday=holiday)
    assert not way.running(NOW + 2 * HOUR)


def test_whoever_is_home_at_the_press_is_no_arrival_until_they_were_gone() -> None:
    way = pressed(seen=True)
    assert way.step(NOW + HOUR, seen=True) is None
    assert way.step(NOW + 2 * HOUR, seen=False) is None
    assert way.step(NOW + 3 * HOUR, seen=True) == Finished(End.ARRIVED, holiday=False)


def test_whoever_is_home_when_the_time_is_up_ends_it_as_an_arrival() -> None:
    way = pressed(holiday=True, seen=True)
    assert way.step(NOW + LIMIT - MIN, seen=True) is None
    assert way.step(NOW + LIMIT, seen=True) == Finished(End.ARRIVED, holiday=True)


def test_a_second_press_neither_ends_nor_lengthens_it_and_one_after_it_begins_anew() -> None:
    way = pressed(holiday=True)
    way.press(NOW + HOUR, holiday=False, seen=True)
    assert way.run is not None
    assert (way.run.until, way.run.holiday, way.run.empty) == (NOW + LIMIT, True, True)
    later = NOW + LIMIT
    way.press(later, holiday=False, seen=False)
    assert way.next_deadline() == later + LIMIT


def test_a_clock_set_back_leaves_at_most_six_hours() -> None:
    """Pressed by a clock that was three days ahead."""
    way = pressed()
    back = NOW - timedelta(days=3)
    assert way.step(back, seen=False) is None
    assert way.next_deadline() == back + LIMIT
    assert way.step(back + LIMIT, seen=False) == Finished(End.TIME_UP, holiday=False)


@pytest.mark.parametrize("holiday", [False, True])
@pytest.mark.parametrize("seen", [False, True])
def test_the_state_file_gives_back_what_it_kept(holiday: bool, seen: bool) -> None:
    way = pressed(holiday=holiday, seen=seen)
    stored = way.to_dict()
    assert stored is not None
    again = OnOurWay()
    again.restore(stored, NOW + HOUR)
    assert again.run == way.run
    assert again.to_dict() == stored


def test_without_a_press_nothing_is_stored() -> None:
    way = OnOurWay()
    assert way.to_dict() is None
    way.press(NOW, holiday=False, seen=False)
    way.cancel()
    assert way.to_dict() is None


def test_an_end_further_ahead_than_it_can_be_is_cut(caplog: pytest.LogCaptureFixture) -> None:
    stored = pressed().to_dict()
    assert stored is not None
    way, start = OnOurWay(), NOW - timedelta(days=30)
    way.restore(stored, start)
    assert way.next_deadline() == start + LIMIT
    assert "the end of a warm-up" in caplog.text


@pytest.mark.parametrize(
    "stored",
    [
        {},
        {"until": None},
        {"until": 5},
        {"until": "soon"},
        {"until": "2030-01-09T14:00:00"},
        {"until": NOW.isoformat()},
        {"until": (NOW - HOUR).isoformat(), "holiday": True, "empty": True},
    ],
)
def test_what_cannot_be_read_or_is_over_is_nothing_pressed(stored: dict[str, Any]) -> None:
    way = OnOurWay()
    way.restore(stored, NOW)
    assert way.run is None


def test_a_part_that_is_missing_ends_no_holiday_and_is_no_arrival() -> None:
    way = OnOurWay()
    way.restore({"until": (NOW + HOUR).isoformat(), "holiday": "yes", "empty": 1}, NOW)
    assert way.run is not None
    assert (way.run.holiday, way.run.empty) == (False, False)
