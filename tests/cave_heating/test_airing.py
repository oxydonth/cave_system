"""Unit tests of airing.py: rules A1 to A9 of concept section 5.14, with simulated time.

The dew point against the table the guard's tests use, the qualification and the ranking, the
text, and the day: one judgement at ``time``, the day that waits for someone to come home or for a
reading until ``catch_up_until``, restarts, reloads and the days the clocks change. No Home
Assistant.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_heating.airing import (
    Airing,
    AiringConfig,
    Candidate,
    Inputs,
    judge,
    message,
    outdoor_dew_point,
)
from custom_components.cave_heating.mould import dew_point
from custom_components.cave_heating.window_reminder import Button
from tests.cave_heating.test_mould import TABLE

ZONE = ZoneInfo("Europe/Berlin")
MIN = timedelta(minutes=1)
HOUR = timedelta(hours=1)
DAY = date(2026, 12, 7)  # a Monday, winter time


def local(hour: int, minute: int = 0, day: date = DAY) -> datetime:
    """A local time of ``day`` as an instant."""
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=ZONE).astimezone(UTC)


def room(
    room_id: str = "a",
    surface: float = 78.0,
    dew: float = 10.0,
    *,
    notified: bool = False,
    heated: bool = True,
) -> Candidate:
    return Candidate(room_id, f"Room {room_id.upper()}", heated, surface, dew, notified)


def inputs(outdoor: float | None = 1.0, *rooms: Candidate) -> Inputs:
    return Inputs(outdoor, rooms or (room(),))


def airing(**config: Any) -> Airing:
    return Airing(AiringConfig(**config), ZONE)


class Day:
    """One ``Airing`` driven through simulated evaluations with what is home and what is read."""

    def __init__(self, reminder: Airing | None = None, **config: Any) -> None:
        self.reminder = reminder or airing(**config)
        self.home = True
        self.holiday = False
        self.readings: Inputs | Callable[[], Inputs] = inputs()
        self.reads = 0
        self.sent: list[tuple[datetime, str]] = []

    def read(self) -> Inputs:
        self.reads += 1
        return self.readings() if callable(self.readings) else self.readings

    def at(self, moment: datetime) -> str | None:
        """An evaluation; the text sent, if any."""
        sent = self.reminder.step(moment, home=self.home, holiday=self.holiday, read=self.read)
        if sent is None:
            return None
        assert sent.message is not None
        self.sent.append((moment, sent.message))
        return sent.message

    def run(self, start: datetime, end: datetime, step: timedelta = 5 * MIN) -> None:
        moment = start
        while moment <= end:
            self.at(moment)
            moment += step


# --- the dew point (A2) ---------------------------------------------------------------------


@pytest.mark.parametrize(("temperature", "humidity", "expected"), TABLE)
def test_the_outdoor_dew_point_is_the_guards_and_matches_its_table(
    temperature: float, humidity: float, expected: float
) -> None:
    found = outdoor_dew_point(temperature, humidity)
    assert found == dew_point(temperature, humidity), "the guard's function, not a copy"
    assert found == pytest.approx(expected, abs=0.1)


@pytest.mark.parametrize(
    ("temperature", "humidity"),
    [
        (None, 80.0),
        (5.0, None),
        (5.0, 0.0),
        (5.0, -3.0),
        (5.0, 100.1),
        (5.0, float("nan")),
        (5.0, float("inf")),
        (-45.1, 80.0),
        (60.1, 80.0),
        (float("nan"), 80.0),
    ],
)
def test_a_missing_or_impossible_outdoor_reading_gives_no_dew_point(
    temperature: float | None, humidity: float | None
) -> None:
    assert outdoor_dew_point(temperature, humidity) is None


@pytest.mark.parametrize(("temperature", "humidity"), [(-45.0, 100.0), (60.0, 100.0), (5.0, 0.1)])
def test_the_ends_of_the_range_are_readings(temperature: float, humidity: float) -> None:
    assert outdoor_dew_point(temperature, humidity) is not None


# --- which rooms qualify and in which order (A4, A5) -----------------------------------------


@pytest.mark.parametrize(
    ("offset", "named"),
    [(-0.1, False), (0.0, True), (0.1, True), (5.0, True)],
)
def test_the_gap_is_met_at_the_gap_and_not_a_tenth_of_a_kelvin_below(
    offset: float, named: bool
) -> None:
    """A room at 10.0 °C dew point, a gap of 3.0 K: outdoors 7.0 is exactly at it."""
    outdoor = 10.0 - 3.0 - offset
    result = judge(AiringConfig(dew_point_gap=3.0), inputs(outdoor, room(dew=10.0)))
    assert (result is not None) is named


def test_the_gap_is_met_exactly_whatever_the_last_bit_of_a_float_says() -> None:
    """0.1 + 0.2 is not 0.3: the room's dew point less the gap is the outdoor one, and counts."""
    gap = 0.3
    inside = 10.0 + 0.1 + 0.2
    outdoor = inside - gap
    assert judge(AiringConfig(dew_point_gap=gap), inputs(outdoor, room(dew=inside))) is not None


@pytest.mark.parametrize(("surface", "named"), [(69.9, False), (70.0, True), (70.1, True)])
def test_a_room_is_named_only_from_surface_from(surface: float, named: bool) -> None:
    result = judge(AiringConfig(surface_from=70.0), inputs(0.0, room(surface=surface)))
    assert (result is not None) is named


def test_surface_from_is_the_owners_own_value() -> None:
    assert judge(AiringConfig(surface_from=85.0), inputs(0.0, room(surface=84.0))) is None
    assert judge(AiringConfig(surface_from=55.0), inputs(0.0, room(surface=56.0))) is not None


def test_a_room_with_its_mould_notification_in_force_is_not_named() -> None:
    quiet, told = room("a", 90.0), room("b", 80.0, notified=True)
    result = judge(AiringConfig(), inputs(0.0, quiet, told))
    assert result is not None
    assert [r.id for r in result.named] == ["a"]
    assert judge(AiringConfig(), inputs(0.0, told)) is None, "every qualifying room told: none"


def test_the_rooms_are_ranked_by_surface_humidity_with_ties_in_the_order_given() -> None:
    rooms = (
        room("a", 72.0),
        room("b", 80.0),
        room("c", 72.0),
        room("w", 80.0, heated=False),
        room("d", 75.0),
    )
    result = judge(AiringConfig(max_rooms=10), inputs(0.0, *rooms))
    assert result is not None
    assert [r.id for r in result.named] == ["b", "w", "d", "a", "c"]
    assert result.more == 0


def test_at_most_max_rooms_are_named_and_the_others_counted() -> None:
    rooms = tuple(room(name, 80.0 - index) for index, name in enumerate("abcde"))
    result = judge(AiringConfig(max_rooms=3), inputs(0.0, *rooms))
    assert result is not None
    assert [r.id for r in result.named] == ["a", "b", "c"]
    assert result.more == 2
    one = judge(AiringConfig(max_rooms=1), inputs(0.0, *rooms))
    assert one is not None
    assert [r.id for r in one.named] == ["a"]


def test_the_cut_falls_among_equals_in_the_order_given_with_watched_rooms_last() -> None:
    rooms = (room("w", 80.0, heated=False), room("a", 80.0))
    # the caller gives heated rooms first, then the watched ones
    ordered = (rooms[1], rooms[0])
    result = judge(AiringConfig(max_rooms=1), inputs(0.0, *ordered))
    assert result is not None
    assert [r.id for r in result.named] == ["a"]


def test_without_an_outdoor_dew_point_nothing_qualifies() -> None:
    assert judge(AiringConfig(), inputs(None)) is None


def test_the_inside_dew_point_is_the_highest_of_the_rooms_named() -> None:
    result = judge(
        AiringConfig(max_rooms=2),
        inputs(0.0, room("a", 90.0, dew=9.0), room("b", 80.0, dew=12.0), room("c", 70.0, dew=15.0)),
    )
    assert result is not None
    assert result.inside_dew_point == 12.0


# --- the text (A7) ---------------------------------------------------------------------------


def test_the_text_names_the_rooms_rounds_as_the_guard_does_and_is_true() -> None:
    result = judge(
        AiringConfig(),
        inputs(1.2, room("a", 78.4, dew=9.8), room("b", 71.6, dew=7.0)),
    )
    assert result is not None
    sent = message(result)
    assert sent.key == "airing"
    assert sent.title == "Airing"
    assert sent.message == (
        "Air the rooms this morning, the walls are damp: Room A about 78 %, Room B about 72 % on "
        "the coldest spot. Outside the air is drier (dew point 1.2 °C against 9.8 °C inside at "
        "most). Open the windows wide for a few minutes."
    )
    assert sent.buttons == (Button("URI", "Open dashboard", "/cave-heating/room-a"),)
    assert sent.copy is True


def test_rooms_not_named_are_counted_in_the_text() -> None:
    rooms = tuple(room(name, 80.0 - index) for index, name in enumerate("abc"))
    two = message(judge(AiringConfig(max_rooms=2), inputs(0.0, *rooms)) or pytest.fail("none"))
    assert two.message is not None
    assert "Room A about 80 %, Room B about 79 % on the coldest spot. 1 more room is damp too." in (
        two.message
    )
    four = tuple(room(name, 80.0 - index) for index, name in enumerate("abcd"))
    text = message(judge(AiringConfig(max_rooms=2), inputs(0.0, *four)) or pytest.fail("none"))
    assert text.message is not None
    assert "2 more rooms are damp too." in text.message
    assert "Room C" not in text.message


def test_the_button_of_a_watched_room_opens_the_start_view() -> None:
    result = judge(AiringConfig(), inputs(0.0, room("w", 80.0, heated=False)))
    assert result is not None
    assert message(result).buttons == (Button("URI", "Open dashboard", "/cave-heating/rooms"),)


# --- the day (A1, A3, A6) --------------------------------------------------------------------


def test_it_sends_once_at_time_and_not_again_the_same_day() -> None:
    day = Day()
    day.run(local(6), local(7, 55))
    assert day.sent == []
    assert day.at(local(8)) is not None
    day.run(local(8, 5), local(23, 55))
    assert len(day.sent) == 1
    assert day.reminder.judged == DAY
    assert day.reminder.waiting is None


def test_the_next_local_day_sends_again() -> None:
    day = Day()
    day.run(local(7), local(9))
    tomorrow = DAY + timedelta(days=1)
    day.run(local(7, day=tomorrow), local(9, day=tomorrow))
    assert [moment for moment, _ in day.sent] == [local(8), local(8, day=tomorrow)]


def test_an_evaluation_a_few_minutes_late_still_judges_the_morning() -> None:
    day = Day(catch_up_until=time(8, 0))
    day.at(local(7, 59))
    assert day.at(local(8, 3)) is not None, "also with catch_up_until equal to time"


def test_a_long_gap_between_evaluations_is_not_made_up() -> None:
    day = Day(catch_up_until=time(8, 0))
    day.at(local(7, 0))
    assert day.at(local(9)) is None
    assert day.reminder.judged is None


def test_nothing_is_judged_before_time_or_for_the_first_evaluation_after_time() -> None:
    day = Day()
    assert day.at(local(9)) is None, "the first evaluation of a run, after time: not made up"
    assert day.reminder.judged is None
    assert day.reads == 0


def test_a_clean_judgement_that_finds_no_room_ends_the_day_and_a_later_gap_sends_nothing() -> None:
    day = Day()
    day.readings = inputs(9.5, room(dew=10.0))  # gap of 0.5 K, below 3.0
    day.at(local(7, 55))
    assert day.at(local(8)) is None
    assert day.reminder.judged == DAY
    assert day.reminder.last is not None
    assert day.reminder.last.result == "no_room"
    day.readings = inputs(0.0, room(dew=10.0))  # the gap opens
    day.run(local(8, 5), local(11, 30))
    assert day.sent == []
    assert day.reads == 1


def test_a_gap_that_is_closed_at_the_judgement_sends_nothing_and_ends_the_day() -> None:
    day = Day()
    day.readings = inputs(7.1, room(dew=10.0))  # 2.9 K: a tenth short
    day.at(local(7, 55))
    assert day.at(local(8)) is None
    day.readings = inputs(7.0, room(dew=10.0))
    assert day.at(local(8, 5)) is None


# --- nobody home (A1, A3) --------------------------------------------------------------------


def test_with_nobody_home_at_time_the_day_waits_and_an_arrival_is_judged_once() -> None:
    day = Day()
    day.home = False
    day.run(local(7), local(9))
    assert day.sent == []
    assert day.reminder.waiting == DAY
    assert day.reminder.judged is None
    assert day.reads == 0
    day.home = True
    assert day.at(local(9, 10)) is not None
    assert day.reminder.judged == DAY
    assert day.reminder.waiting is None
    day.home = False
    day.run(local(9, 15), local(10, 30))
    day.home = True
    day.run(local(10, 35), local(23, 0))
    assert len(day.sent) == 1, "a second arrival the same day sends nothing"


def test_the_arrival_is_judged_with_the_readings_of_the_arrival_gap_closed_since() -> None:
    day = Day()
    day.home = False
    day.readings = inputs(0.0, room(dew=10.0))  # open at time
    day.run(local(7, 55), local(8, 30))
    day.readings = inputs(8.0, room(dew=10.0))  # closed at the arrival
    day.home = True
    assert day.at(local(9)) is None
    assert day.reminder.judged == DAY, "that judgement ends the day"
    assert day.reminder.last is not None
    assert day.reminder.last.result == "no_room"
    day.readings = inputs(0.0, room(dew=10.0))
    assert day.at(local(9, 30)) is None


def test_the_arrival_sends_when_the_gap_opened_since() -> None:
    day = Day()
    day.home = False
    day.readings = inputs(9.0, room(dew=10.0))  # closed at time
    day.run(local(7, 55), local(8, 30))
    day.readings = inputs(0.0, room(dew=10.0))
    day.home = True
    text = day.at(local(9))
    assert text is not None
    assert day.sent[0][0] == local(9)


def test_an_arrival_at_or_after_catch_up_until_sends_nothing() -> None:
    for arrival in (local(11), local(11, 1), local(14)):
        day = Day(catch_up_until=time(11, 0))
        day.home = False
        day.run(local(7, 55), local(10, 50))
        day.home = True
        assert day.at(arrival) is None, arrival
        assert day.reminder.waiting is None
        day.run(arrival, local(23, 0))
        assert day.sent == []
        assert day.reminder.last is not None
        assert day.reminder.last.result == "nobody_home"


def test_an_arrival_one_minute_before_catch_up_until_is_judged() -> None:
    day = Day(catch_up_until=time(11, 0))
    day.home = False
    day.run(local(7, 55), local(10, 50))
    day.home = True
    assert day.at(local(10, 59)) is not None


def test_with_catch_up_until_equal_to_time_nobody_home_at_time_ends_the_wait_at_once() -> None:
    day = Day(catch_up_until=time(8, 0))
    day.home = False
    day.at(local(7, 59))
    assert day.at(local(8)) is None
    assert day.reminder.waiting is None
    day.home = True
    assert day.at(local(8, 10)) is None


def test_a_holiday_sends_nothing_and_never_catches_up() -> None:
    day = Day()
    day.holiday = True
    day.home = False
    day.run(local(7, 55), local(8, 10))
    assert day.reminder.waiting is None
    assert day.reminder.judged == DAY
    day.holiday = False
    day.home = True
    day.run(local(8, 15), local(10, 55))
    assert day.sent == []
    assert day.reminder.last is not None
    assert day.reminder.last.result == "holiday"


def test_a_holiday_that_begins_while_the_day_waits_ends_it() -> None:
    day = Day()
    day.home = False
    day.run(local(7, 55), local(8, 30))
    day.holiday = True
    day.home = True
    day.at(local(9))
    day.holiday = False
    assert day.at(local(9, 30)) is None
    assert day.reminder.judged == DAY


# --- a missing reading (A2) -------------------------------------------------------------------


def test_a_missing_outdoor_reading_at_time_leaves_the_day_waiting_and_a_return_is_judged() -> None:
    day = Day()
    day.readings = inputs(None)
    day.run(local(7, 55), local(9))
    assert day.sent == []
    assert day.reminder.waiting == DAY
    assert day.reminder.judged is None
    assert day.reminder.last is not None
    assert day.reminder.last.result == "waiting_no_outdoor_reading"
    day.readings = inputs(0.0, room(dew=10.0))
    assert day.at(local(9, 5)) is not None
    assert day.reminder.judged == DAY


def test_a_reading_that_returns_after_catch_up_until_sends_nothing() -> None:
    day = Day()
    day.readings = inputs(None)
    day.run(local(7, 55), local(10, 55))
    day.readings = inputs(0.0, room(dew=10.0))
    assert day.at(local(11, 0)) is None
    day.run(local(11, 5), local(23, 0))
    assert day.sent == []
    assert day.reminder.waiting is None
    assert day.reminder.last is not None
    assert day.reminder.last.result == "no_outdoor_reading"


def test_a_returning_reading_whose_gap_is_closed_ends_the_day_without_a_message() -> None:
    day = Day()
    day.readings = inputs(None)
    day.run(local(7, 55), local(9))
    day.readings = inputs(9.9, room(dew=10.0))
    assert day.at(local(9, 5)) is None
    assert day.reminder.judged == DAY
    day.readings = inputs(0.0, room(dew=10.0))
    assert day.at(local(9, 10)) is None


def test_an_exception_while_reading_leaves_the_day_waiting_and_is_tried_again() -> None:
    day = Day()
    broken = True

    def readings() -> Inputs:
        if broken:
            raise RuntimeError("the sensor's state is not a number")
        return inputs(0.0, room(dew=10.0))

    day.readings = readings
    day.at(local(7, 55))
    with pytest.raises(RuntimeError):
        day.at(local(8))
    assert day.reminder.waiting == DAY
    assert day.reminder.judged is None
    assert day.reminder.last is not None
    assert day.reminder.last.result == "waiting_failed"
    broken = False
    assert day.at(local(8, 5)) is not None
    assert day.reminder.judged == DAY


def test_an_exception_after_catch_up_until_loses_the_day() -> None:
    day = Day()
    day.readings = lambda: (_ for _ in ()).throw(RuntimeError("broken"))
    day.at(local(7, 55))
    with pytest.raises(RuntimeError):
        day.at(local(8))
    assert day.at(local(11)) is None
    assert day.reminder.waiting is None
    assert day.reminder.last is not None
    assert day.reminder.last.result == "failed"


# --- the switch (A6) ---------------------------------------------------------------------------


def test_off_nothing_is_sent_the_day_is_not_counted_and_it_is_not_made_up() -> None:
    day = Day()
    day.reminder.switch_on = False
    day.run(local(7, 55), local(8, 30))
    assert day.sent == []
    assert day.reminder.judged is None
    assert day.reminder.waiting is None
    assert day.reads == 0
    day.reminder.switch_on = True
    day.run(local(8, 35), local(11, 30))
    assert day.sent == [], "the moment passed while it was off"
    tomorrow = DAY + timedelta(days=1)
    day.run(local(7, 55, tomorrow), local(8, 5, tomorrow))
    assert len(day.sent) == 1


def test_switched_off_while_the_day_waits_the_wait_ends_and_switching_on_makes_nothing_up() -> None:
    day = Day()
    day.home = False
    day.run(local(7, 55), local(8, 30))
    assert day.reminder.waiting == DAY
    day.reminder.turn(False, local(8, 31))
    assert day.reminder.waiting is None, "no more evaluations are wanted for it"
    assert day.reminder.last is not None
    assert day.reminder.last.result == "nobody_home"
    day.reminder.turn(True, local(9))
    day.home = True
    day.run(local(9, 5), local(11, 30))
    assert day.sent == [], "the same morning, nothing is made up"
    tomorrow = DAY + timedelta(days=1)
    day.run(local(7, 55, tomorrow), local(8, 5, tomorrow))
    assert len(day.sent) == 1


def test_a_reload_that_moves_time_to_a_moment_just_past_sends_nothing() -> None:
    day = Day(time=time(9, 0))
    day.run(local(6), local(7, 0))
    day.reminder.configure(AiringConfig(time=time(8, 1)), (), local(8, 2))
    day.run(local(8, 2), local(11, 30))
    assert day.sent == []


def test_a_reload_before_the_new_time_still_judges_at_it() -> None:
    day = Day()
    day.run(local(6), local(6, 30))
    day.reminder.configure(AiringConfig(time=time(9, 0)), (), local(6, 40))
    day.run(local(6, 45), local(9, 5))
    assert [moment for moment, _ in day.sent] == [local(9, 0)]


# --- readings of the rooms (A3) -------------------------------------------------------------


def with_unknown(outdoor: float | None, unknown: int, *rooms: Candidate) -> Inputs:
    return Inputs(outdoor, rooms, unknown)


def test_no_room_qualifies_and_a_room_has_no_reading_the_day_waits_and_a_return_is_judged() -> None:
    day = Day()
    day.readings = with_unknown(0.0, 1)
    day.run(local(7, 55), local(9))
    assert day.sent == []
    assert day.reminder.waiting == DAY
    assert day.reminder.judged is None
    assert day.reminder.last is not None
    assert day.reminder.last.result == "waiting_no_room_reading"
    day.readings = with_unknown(0.0, 0, room(dew=10.0))
    assert day.at(local(9, 5)) is not None


def test_the_outdoor_reading_back_first_and_the_rooms_after_is_not_a_lost_day() -> None:
    day = Day()
    day.readings = with_unknown(None, 2)
    day.run(local(7, 55), local(8, 9))
    day.readings = with_unknown(0.0, 2)  # the outdoor humidity returned first
    day.run(local(8, 10), local(8, 12))
    assert day.reminder.judged is None
    day.readings = with_unknown(0.0, 0, room(dew=10.0), room("b", 75.0, 9.0))
    assert day.at(local(8, 15)) is not None


def test_only_the_rooms_sensors_missing_at_time_leaves_the_day_waiting() -> None:
    day = Day()
    day.readings = with_unknown(0.0, 2)
    day.run(local(7, 55), local(8, 30))
    assert day.reminder.waiting == DAY
    day.readings = with_unknown(0.0, 0, room(dew=10.0))
    assert day.at(local(8, 35)) is not None


def test_a_room_without_a_reading_does_not_hold_back_a_room_that_qualifies() -> None:
    day = Day()
    day.readings = with_unknown(0.0, 1, room("a", 80.0, 10.0))
    assert day.at(local(7, 55)) is None
    assert day.at(local(8)) is not None
    assert day.reminder.judged == DAY


def test_a_room_that_never_returns_ends_the_day_at_catch_up_until_without_a_message() -> None:
    day = Day()
    day.readings = with_unknown(0.0, 1)
    day.run(local(7, 55), local(11, 30))
    assert day.sent == []
    assert day.reminder.waiting is None
    assert day.reminder.last is not None
    assert day.reminder.last.result == "no_room_reading"


# --- restarts and reloads (A8) ---------------------------------------------------------------


def restarted(reminder: Airing, now: datetime) -> Airing:
    """A new object filled from the state file the old one wrote."""
    new = airing()
    new.restore(reminder.to_dict(), now)
    return new


def test_a_restart_after_time_of_an_unjudged_day_sends_nothing() -> None:
    day = Day()
    day.run(local(6), local(7, 55))
    again = Day(restarted(day.reminder, local(8, 30)))
    again.run(local(8, 30), local(23, 0))
    assert again.sent == []
    assert again.reminder.judged is None


def test_a_restart_before_time_still_judges_the_morning() -> None:
    day = Day()
    day.run(local(6), local(6, 30))
    again = Day(restarted(day.reminder, local(7)))
    again.run(local(7), local(8, 30))
    assert len(again.sent) == 1


def test_a_restart_after_the_judgement_sends_nothing_again_the_same_day() -> None:
    day = Day()
    day.run(local(7, 55), local(8, 10))
    assert len(day.sent) == 1
    again = Day(restarted(day.reminder, local(8, 30)))
    again.run(local(8, 30), local(23, 0))
    assert again.sent == []
    tomorrow = DAY + timedelta(days=1)
    again.run(local(7, 55, tomorrow), local(8, 10, tomorrow))
    assert len(again.sent) == 1


def test_a_day_waiting_for_someone_stays_waiting_across_a_restart() -> None:
    day = Day()
    day.home = False
    day.run(local(7, 55), local(8, 30))
    again = Day(restarted(day.reminder, local(9)))
    assert again.reminder.waiting == DAY
    again.home = True
    assert again.at(local(9, 5)) is not None


def test_a_day_waiting_for_a_reading_stays_waiting_across_a_restart() -> None:
    day = Day()
    day.readings = inputs(None)
    day.run(local(7, 55), local(8, 30))
    again = Day(restarted(day.reminder, local(9)))
    assert again.reminder.waiting == DAY
    again.readings = inputs(None)
    assert again.at(local(9, 5)) is None, "no reading yet"
    again.readings = inputs(0.0, room(dew=10.0))
    assert again.at(local(9, 10)) is not None


def test_a_restart_a_day_later_forgets_the_wait() -> None:
    day = Day()
    day.home = False
    day.run(local(7, 55), local(8, 30))
    tomorrow = DAY + timedelta(days=1)
    again = Day(restarted(day.reminder, local(6, day=tomorrow)))
    assert again.reminder.waiting is None
    again.run(local(6, day=tomorrow), local(7, 55, tomorrow))
    assert again.sent == []
    assert again.at(local(8, day=tomorrow)) is not None


def test_a_reload_that_keeps_the_object_neither_sends_nor_judges_again() -> None:
    day = Day()
    day.run(local(7, 55), local(8, 10))
    day.reminder.configure(AiringConfig(max_rooms=5), ("a",), local(8, 10))
    day.run(local(8, 15), local(23, 0))
    assert len(day.sent) == 1
    assert day.reminder.covered == ("a",)


def test_a_reload_before_time_judges_at_time_and_one_after_time_does_not_make_it_up() -> None:
    day = Day()
    day.run(local(6), local(7, 30))
    day.reminder.configure(
        AiringConfig(time=time(8, 30), catch_up_until=time(11, 0)), (), local(7, 30)
    )
    day.run(local(7, 35), local(8, 25))
    assert day.sent == []
    day.run(local(8, 30), local(9))
    assert len(day.sent) == 1
    other = Day()
    other.run(local(6), local(7, 30))
    other.reminder.configure(AiringConfig(time=time(7, 0)), (), local(7, 30))
    other.run(local(7, 35), local(11, 30))
    assert other.sent == [], "a time already past is not made up"


def test_the_state_file_holds_only_what_is_named_and_reads_back() -> None:
    day = Day()
    day.run(local(7, 55), local(8, 10))
    data = day.reminder.to_dict()
    assert set(data) == {"switch", "judged", "waiting", "last", "sent_at"}
    assert data["judged"] == DAY.isoformat()
    assert data["waiting"] is None
    assert data["last"]["rooms"] == ["a"]
    other = airing()
    other.restore(data, local(9))
    assert other.to_dict() == data


@pytest.mark.parametrize(
    "stored",
    [
        None,
        "x",
        [],
        {"switch": "yes", "judged": 3, "waiting": [], "last": "x"},
        {"judged": "not a date", "waiting": "2026-13-45", "last": {"date": 1}},
        {"last": {"date": "2026-12-07", "result": 3}},
    ],
)
def test_a_stored_part_that_cannot_be_read_is_left_out(stored: object) -> None:
    reminder = airing()
    reminder.restore(stored, local(9))
    assert reminder.switch_on is True
    assert reminder.judged is None
    assert reminder.waiting is None
    assert reminder.last is None


def test_a_judgement_stored_by_a_clock_that_was_ahead_does_not_hold_back_today() -> None:
    reminder = airing()
    reminder.restore({"judged": "2027-06-01", "waiting": "2027-06-01"}, local(6))
    assert reminder.judged is None
    assert reminder.waiting is None


def test_the_switch_is_kept() -> None:
    reminder = airing()
    reminder.switch_on = False
    other = airing()
    other.restore(reminder.to_dict(), local(6))
    assert other.switch_on is False


# --- clock changes (A8) -------------------------------------------------------------------------

SPRING = date(2026, 3, 29)  # 02:00 becomes 03:00
AUTUMN = date(2026, 10, 25)  # 03:00 becomes 02:00


@pytest.mark.parametrize("day_of", [SPRING, AUTUMN])
@pytest.mark.parametrize("at", [time(1, 30), time(2, 30), time(3, 30), time(8, 0)])
def test_on_the_days_the_clocks_change_it_sends_exactly_once(day_of: date, at: time) -> None:
    day = Day(time=at, catch_up_until=time(23, 59))
    start = datetime.combine(day_of, time(0, 0), tzinfo=ZONE).astimezone(UTC)
    end = datetime.combine(day_of + timedelta(days=1), time(0, 0), tzinfo=ZONE).astimezone(UTC)
    moment = start
    while moment < end:
        day.at(moment)
        moment += 10 * MIN
    assert len(day.sent) == 1, [moment.astimezone(ZONE) for moment, _ in day.sent]


def test_a_time_in_the_gap_of_the_spring_is_judged_at_the_moment_after_the_gap_begins() -> None:
    reminder = airing(time=time(2, 30))
    assert reminder.time_at(SPRING) == datetime(2026, 3, 29, 1, 30, tzinfo=UTC)
    assert reminder.time_at(SPRING).astimezone(ZONE).hour == 3


def test_a_time_in_the_repeated_hour_of_the_autumn_is_the_first_of_the_two() -> None:
    reminder = airing(time=time(2, 30))
    assert reminder.time_at(AUTUMN) == datetime(2026, 10, 25, 0, 30, tzinfo=UTC)


def test_a_clock_set_back_after_the_judgement_does_not_send_again() -> None:
    day = Day()
    day.run(local(7, 55), local(8, 10))
    day.at(local(7, 0))  # the clock jumped back an hour
    day.run(local(7, 5), local(8, 30))
    assert len(day.sent) == 1


def test_the_local_date_not_the_utc_date_counts() -> None:
    """At 00:30 local time in December it is still the previous UTC day."""
    day = Day(time=time(0, 30), catch_up_until=time(23, 0))
    day.run(local(0, 5), local(1, 0), 5 * MIN)
    assert [moment.astimezone(ZONE).date() for moment, _ in day.sent] == [DAY]
    day.run(local(1, 5), local(23, 0))
    assert len(day.sent) == 1


# --- the moments (A3) ----------------------------------------------------------------------------


def test_the_next_moment_is_the_next_time_and_while_waiting_the_end_of_the_wait() -> None:
    reminder = airing()
    assert reminder.next_deadline(local(6)) == local(8)
    assert reminder.next_deadline(local(8)) == local(8, day=DAY + timedelta(days=1))
    day = Day(reminder)
    day.home = False
    day.run(local(7, 55), local(8, 30))
    assert reminder.next_deadline(local(8, 30)) == local(11)
    reminder.switch_on = False
    assert reminder.next_deadline(local(8, 30)) is None


def test_the_wait_ends_at_the_moment_it_is_armed_for() -> None:
    day = Day()
    day.home = False
    day.run(local(7, 55), local(8, 30))
    end = day.reminder.next_deadline(local(8, 30))
    assert end == local(11)
    day.home = True
    assert day.at(end) is None
    assert day.reminder.waiting is None


# --- it only reads (A9) --------------------------------------------------------------------------


def test_the_reminder_returns_nothing_but_a_message() -> None:
    day = Day()
    result = day.reminder.step(local(7, 55), home=True, holiday=False, read=day.read)
    assert result is None
    sent = day.reminder.step(local(8), home=True, holiday=False, read=day.read)
    assert sent is not None
    assert type(sent).__name__ == "Message"


def test_turned_on_after_a_long_silence_the_morning_that_passed_is_not_made_up() -> None:
    day = Day()
    day.at(local(6))
    day.reminder.turn(False, local(6, 1))
    day.reminder.turn(True, local(9))
    assert day.at(local(9, 1)) is None
    assert day.sent == []


def test_the_moment_of_the_message_is_kept_and_a_future_one_dropped() -> None:
    """Work package 87 (E7): the summer hints wait an hour after "Airing"."""
    reminder = Airing(AiringConfig(), UTC)
    now = datetime(2027, 7, 12, 9, 0, tzinfo=UTC)
    reminder.sent_at = now
    restored = Airing(AiringConfig(), UTC)
    restored.restore(reminder.to_dict(), now + timedelta(minutes=1))
    assert restored.sent_at == now
    restored.restore(reminder.to_dict(), now - timedelta(minutes=1))
    assert restored.sent_at is None


def test_the_morning_hint_ends_the_day_as_warm_outside() -> None:
    reminder = Airing(AiringConfig(), UTC)
    now = datetime(2027, 7, 12, 7, 0, tzinfo=UTC)
    reminder.warm_outside(now)
    assert reminder.judged == now.date()
    assert reminder.shown()["result"] == "warm_outside"


def test_a_day_already_judged_keeps_what_it_found() -> None:
    reminder = Airing(AiringConfig(), UTC)
    now = datetime(2027, 7, 12, 9, 0, tzinfo=UTC)
    reminder.judged = now.date()
    reminder.warm_outside(now)
    assert reminder.shown() is None


def test_switched_off_the_morning_hint_judges_no_day() -> None:
    reminder = Airing(AiringConfig(), UTC)
    reminder.switch_on = False
    reminder.warm_outside(datetime(2027, 7, 12, 7, 0, tzinfo=UTC))
    assert reminder.judged is None
    assert reminder.shown() is None
