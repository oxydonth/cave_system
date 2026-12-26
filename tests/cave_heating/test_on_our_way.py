"""On our way without Home Assistant (work package 109; Z1, Z5, Z6 and Z8 of concept section 5.21):
the press, the arrival, the six hours and the state file, with simulated time in 2030."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from custom_components.cave_heating.logic import Presence
from custom_components.cave_heating.on_our_way import LIMIT, End, Finished, OnOurWay

NOW = datetime(2030, 1, 9, 12, 0, tzinfo=UTC)
MIN, HOUR = timedelta(minutes=1), timedelta(hours=1)
A, B = "device_tracker.phone_a", "device_tracker.phone_b"


def said(**readings: str) -> dict[str, Presence]:
    """What the phones ``a`` and ``b`` said last; one that is left out never said anything."""
    return {
        f"device_tracker.phone_{phone}": Presence.HOME if at == "home" else Presence.NOT_HOME
        for phone, at in readings.items()
    }


GONE = said(a="gone", b="gone")


def pressed(readings: dict[str, Presence] = GONE, *, holiday: bool = False) -> OnOurWay:
    way = OnOurWay()
    way.press(NOW, readings, holiday=holiday)
    return way


def test_it_runs_from_the_press_for_six_hours_and_not_a_second_longer() -> None:
    way = pressed()
    assert timedelta(hours=6) == LIMIT
    assert way.running(NOW)
    assert way.step(NOW + LIMIT - timedelta(seconds=1), GONE) is None
    assert way.next_deadline() == NOW + LIMIT
    assert not way.running(NOW + LIMIT), "by the time alone, also when no step runs"
    assert way.step(NOW + LIMIT, GONE) == Finished(End.TIME_UP, None)
    assert (way.run, way.next_deadline()) == (None, None)
    assert way.step(NOW + LIMIT, GONE) is None, "told once"


@pytest.mark.parametrize("holiday", [False, True])
def test_the_first_of_those_away_who_says_home_is_the_arrival(holiday: bool) -> None:
    """It ends the holidays that had begun by the press, if one was in effect then."""
    way = pressed(holiday=holiday)
    assert way.step(NOW + HOUR, GONE) is None
    arrived = way.step(NOW + 2 * HOUR, said(a="gone", b="home"))
    assert arrived == Finished(End.ARRIVED, NOW if holiday else None)
    assert not way.running(NOW + 2 * HOUR)


def test_each_phone_is_judged_by_itself() -> None:
    """One at home at the press is no arrival, somebody else beside it is; and that one itself
    once it has left."""
    at_home = said(a="gone", b="home")
    way = pressed(at_home)
    assert way.step(NOW + HOUR, at_home) is None
    assert way.step(NOW + 2 * HOUR, said(a="home", b="home")) == Finished(End.ARRIVED, None)

    way = pressed(at_home)
    assert way.step(NOW + HOUR, GONE) is None
    assert way.step(NOW + 2 * HOUR, at_home) == Finished(End.ARRIVED, None)


def test_a_phone_never_read_arrives_only_after_it_was_away() -> None:
    way = pressed(said(a="gone"))
    assert way.step(NOW + MIN, said(a="gone", b="home")) is None
    assert way.step(NOW + 2 * MIN, GONE) is None
    assert way.step(NOW + 3 * MIN, said(a="gone", b="home")) == Finished(End.ARRIVED, None)


def test_a_phone_at_home_when_the_time_is_up_is_no_arrival() -> None:
    at_home = said(a="gone", b="home")
    way = pressed(at_home, holiday=True)
    assert way.step(NOW + LIMIT - MIN, at_home) is None
    assert way.step(NOW + LIMIT, at_home) == Finished(End.TIME_UP, NOW)


def test_a_second_press_neither_ends_nor_lengthens_it_and_one_after_it_begins_anew() -> None:
    way = pressed(holiday=True)
    way.press(NOW + HOUR, said(a="home", b="home"), holiday=False)
    assert way.run is not None
    assert (way.run.until, way.run.holiday, way.run.away) == (NOW + LIMIT, True, {A, B})
    later = NOW + LIMIT
    way.press(later, GONE, holiday=False)
    assert way.next_deadline() == later + LIMIT


def test_a_clock_set_back_leaves_at_most_six_hours() -> None:
    """Pressed by a clock that was three days ahead: then no holiday that begins later has begun
    by the press either."""
    way = pressed(holiday=True)
    back = NOW - timedelta(days=3)
    assert way.step(back, GONE) is None
    assert way.next_deadline() == back + LIMIT
    assert way.step(back + LIMIT, GONE) == Finished(End.TIME_UP, back)


@pytest.mark.parametrize("holiday", [False, True])
@pytest.mark.parametrize("readings", [GONE, said(a="gone", b="home"), {}])
def test_the_state_file_gives_back_what_it_kept(
    holiday: bool, readings: dict[str, Presence]
) -> None:
    way = pressed(readings, holiday=holiday)
    stored = way.to_dict()
    assert stored is not None
    again = OnOurWay()
    again.restore(stored, NOW + HOUR)
    assert again.run == way.run
    assert again.to_dict() == stored


def test_without_a_press_nothing_is_stored() -> None:
    way = pressed()
    way.cancel()
    assert (OnOurWay().to_dict(), way.to_dict()) == (None, None)


@pytest.mark.parametrize("came", [False, True])
def test_one_that_ended_during_a_stop_warms_nothing_and_is_judged_once(came: bool) -> None:
    stored = pressed(holiday=True).to_dict()
    assert stored is not None
    way, start = OnOurWay(), NOW + 2 * LIMIT - MIN
    way.restore(stored, start)
    assert not way.running(start)
    finished = way.step(start, said(a="home" if came else "gone", b="gone"))
    assert finished == Finished(End.ARRIVED if came else End.TIME_UP, NOW)
    assert way.run is None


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
        {"until": (NOW - LIMIT).isoformat(), "holiday": True, "away": [A]},
    ],
)
def test_what_cannot_be_read_or_is_long_over_is_nothing_pressed(stored: dict[str, Any]) -> None:
    way = OnOurWay()
    way.restore(stored, NOW)
    assert way.run is None


@pytest.mark.parametrize("away", [1, "device_tracker.phone_a", None, {}, [None, 5, {}]])
def test_a_part_that_cannot_be_read_ends_no_holiday_and_is_no_arrival(away: object) -> None:
    way = OnOurWay()
    way.restore({"until": (NOW + HOUR).isoformat(), "holiday": "yes", "away": away}, NOW)
    assert way.run is not None
    assert way.run.holiday is False
    assert way.step(NOW, said(a="home", b="home")) is None
