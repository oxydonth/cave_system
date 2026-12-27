"""The weak radiator check (work package 88, rules Q1 to Q13), with warm-ups made to measure:
the pure module beside the pre-heat's own classes. Every room and figure is invented."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from homeassistant.helpers.json import prepare_save_json

from custom_components.cave_heating.preheat import (
    REACH_BELOW,
    STEP,
    Basis,
    Doubt,
    Preheat,
    PreheatConfig,
    Result,
    RoomSetup,
    Warmup,
)
from custom_components.cave_heating.radiator_check import (
    BUILDING_KEY,
    MAX_LINES,
    NOHEAT_KEY,
    Hint,
    Line,
    RadiatorCheck,
    RadiatorConfig,
    Reading,
    RoomCheck,
    State,
    room_key,
)
from custom_components.cave_heating.window_reminder import Message

ZONE = ZoneInfo("Europe/Berlin")
FIRST = date(2027, 1, 4)
NAMES = {"attic": "Attic", "den": "Den", "study": "Study", "nook": "Nook"}


class Home:
    """The pre-heat's rooms and a check beside them; days are counted from ``FIRST``."""

    def __init__(
        self,
        *rooms: str,
        basis: Basis = Basis.ROOM_SENSOR,
        config: RadiatorConfig | None = None,
    ) -> None:
        self.preheat = Preheat(PreheatConfig(), ZONE)
        self.setups = {
            room: RoomSetup(NAMES[room], basis, True, (room,)) for room in rooms or ("den",)
        }
        self.preheat.configure(PreheatConfig(), self.setups)
        self.check = RadiatorCheck(config or RadiatorConfig(), ZONE)
        self.sent: list[tuple[datetime, Message]] = []

    def at(self, day: int, hour: int = 6, minute: int = 30) -> datetime:
        return datetime.combine(
            FIRST + timedelta(days=day), datetime.min.time(), tzinfo=ZONE
        ) + timedelta(hours=hour, minutes=minute)

    def step(self, moment: datetime, **readings: Reading) -> list[Message]:
        messages = self.check.step(moment, self.preheat, readings)
        self.sent += [(moment, message) for message in messages]
        return messages

    def warmup(
        self,
        day: int,
        minutes: float | None,
        room: str = "den",
        *,
        hour: int = 6,
        t0: float = 17.5,
        comfort: float = 21.0,
        outdoor: float | None = 1.0,
        flags: tuple[str, ...] = (),
        result: str = Result.SAMPLE,
        confirmed: bool = True,
        during: Reading | None = None,
        trv: tuple[float, float] | None = None,
        rise_in_hour: float | None = None,
        finish: bool = True,
        full: bool = False,
    ) -> Warmup:
        """A warm-up of ``room`` that reaches +1.0 K ``minutes`` after its confirmation
        (``None``: never), recorded as the pre-heat would and seen by the check."""
        start = self.at(day, hour)
        basis = self.setups[room].basis
        warmup = Warmup(start, start, t0, comfort, basis, False, False, full=full)
        if confirmed:
            warmup.confirmed = start
        learner = self.preheat.rooms[room]
        learner.running = warmup
        quiet = during or Reading()
        first = Reading(
            window_open=quiet.window_open,
            temperature=t0,
            thermostat=None if trv is None else trv[0],
            heard=start,
        )
        self.step(start, **{room: first})
        if not finish:
            return warmup
        later = start + timedelta(minutes=50)
        warm = Reading(
            window_open=quiet.window_open,
            temperature=t0 + 1,
            thermostat=None if trv is None else trv[0] + trv[1],
            heard=later,
        )
        self.step(later, **{room: warm})
        top = round((comfort - REACH_BELOW - t0) / STEP)
        if minutes is None:
            # It never rose: cut off after four hours.
            warmup.steps = {1: 3600.0, 2: 7200.0}
            end = start + timedelta(hours=4)
        else:
            warmup.steps = {step: minutes * 60 * step / 10 for step in range(1, max(top, 10) + 1)}
            end = start + timedelta(minutes=minutes * top / 10)
        if rise_in_hour is not None:
            warmup.steps = dict.fromkeys(range(1, round(rise_in_hour / STEP) + 1), 1800.0) | {
                step: seconds for step, seconds in warmup.steps.items() if seconds > 3600
            }
        warmup.ended = end
        warmup.tracking = False
        warmup.flags = set(flags)
        warmup.result = result
        if outdoor is not None:
            length = (end - start).total_seconds()
            warmup.outdoor_sum, warmup.outdoor_seconds = outdoor * length, length
        learner.running = None
        learner.warmups.append(warmup)
        learner.warmups = learner.warmups[-14:]
        self.step(end + timedelta(minutes=1), **{room: warm})
        return warmup

    def history(self, days: range | int = 8, minutes: float = 30, room: str = "den") -> None:
        for day in range(days) if isinstance(days, int) else days:
            self.warmup(day, minutes, room)

    def morning(self, day: int, hour: int = 8) -> list[Message]:
        """The evaluation at 08:00 (or ``hour``) on ``day``."""
        return self.step(self.at(day, hour, 1))

    def state(self, day: int, room: str = "den") -> State:
        return self.check.view(room, self.at(day, 12)).state

    def view(self, day: int, room: str = "den") -> Any:
        return self.check.view(room, self.at(day, 12))

    def lines(self, room: str = "den") -> list[Line]:
        return self.check.rooms[room].current()

    def messages(self, key: str) -> list[tuple[datetime, Message]]:
        return [(at, m) for at, m in self.sent if m.key == key and m.message is not None]


def weak(slow: int = 4, room: str = "den", start: int = 8, home: Home | None = None) -> Home:
    """8 healthy warm-ups, then ``slow`` slow ones (with 5 judged in all, the first healthy)."""
    home = home or Home()
    home.history(8, room=room)
    home.warmup(start, 30, room)
    for day in range(start + 1, start + 1 + slow):
        home.warmup(day, 70, room)
    return home


# --- Q1, Q3, Q4: the figure and the judgement ----------------------------------------------------


def test_seven_like_warm_ups_judge_nothing_and_eight_do() -> None:
    home = Home()
    home.history(7)
    home.warmup(7, 90)
    assert [line.verdict for line in home.lines()] == [""] * 8
    home = Home()
    home.history(8)
    home.warmup(8, 90)
    assert home.lines()[-1].verdict == "s"
    assert home.lines()[-1].factor == 3.0


def test_the_figure_is_from_the_confirmation_to_one_kelvin() -> None:
    home = Home()
    home.warmup(0, 40)
    assert home.lines()[0].minutes == 40
    assert not home.lines()[0].censored


def test_a_warm_up_that_gives_up_counts_at_least_the_time_it_ran() -> None:
    home = Home()
    home.warmup(0, None)
    (line,) = home.lines()
    assert line.censored
    assert line.minutes == 240


@pytest.mark.parametrize(
    "change",
    [
        {"t0": 18.4},  # 0.9 K warmer than the like ones
        {"t0": 18.6},  # it started over 1 K warmer than them
        {"outdoor": -6.0},  # colder than 5 K below their outdoor mean
        {"hour": 9},  # 150 minutes later in the day
    ],
)
def test_only_like_ones_are_compared_with(change: dict[str, Any]) -> None:
    home = Home()
    home.history(8)
    home.warmup(8, 90, **change)
    if change == {"t0": 18.4}:
        assert home.lines()[-1].verdict == "s"
    else:
        assert home.lines()[-1].verdict == ""


@pytest.mark.parametrize(
    ("others", "like"),
    # begun 105 and 90 minutes earlier, 10 and 11 minutes later
    [(4.25, False), (4.5, True), (6 + 10 / 60, True), (6 + 11 / 60, False)],
)
def test_an_earlier_one_that_began_much_later_in_the_day_is_not_like(
    others: float, like: bool
) -> None:
    home = Home()
    for day in range(8):
        home.warmup(day, 30, hour=others)  # type: ignore[arg-type]
    home.warmup(8, 90)
    assert (home.lines()[-1].verdict == "s") is like


def test_an_earlier_one_that_started_colder_than_one_kelvin_is_not_like() -> None:
    home = Home()
    for day in range(8):
        home.warmup(day, 30, t0=16.0)
    home.warmup(8, 90, t0=17.5)
    assert home.lines()[-1].verdict == ""


def test_another_basis_is_not_like() -> None:
    home = Home()
    home.history(8)
    home.check.rooms["den"].lines = {
        start: Line(**{**{f: getattr(line, f) for f in Line.__slots__}, "basis": "t"})
        for start, line in home.check.rooms["den"].lines.items()
    }
    home.warmup(8, 90)
    assert home.lines()[-1].verdict == ""


@pytest.mark.parametrize("before", [False, True])
def test_a_warm_up_with_the_full_target_is_not_like_one_without_it(before: bool) -> None:
    """Work package 108: switched on or off, the room is compared with nothing until there are
    enough warm-ups of the new kind; until then the check says nothing of it."""
    home = Home("den")
    for day in range(8):
        home.warmup(day, 60, full=before)
    home.warmup(8, 120, full=not before)
    assert home.lines()[-1].verdict == ""
    for day in range(9, 16):
        home.warmup(day, 60, full=not before)
    home.warmup(16, 120, full=not before)
    assert home.lines()[-1].verdict == "s"


def test_a_line_keeps_whether_the_full_target_was_sent_and_reads_the_older_form() -> None:
    line = Line(1_800_000_000, "r", 17.5, 1.0, 60, False, 1.2, None, "n", 1.0, 0)
    assert len(line.pack().split(",")) == 11  # as the release before wrote it
    assert Line.unpack(line.pack()) == line
    marked = replace(line, full=True)
    assert Line.unpack(marked.pack()) == marked
    assert not Line.unpack(line.pack()).full


def test_a_warm_up_without_an_outdoor_mean_is_neither_judged_nor_compared() -> None:
    home = Home()
    home.history(8)
    home.warmup(8, 90, outdoor=None)
    assert home.lines()[-1].verdict == ""
    home = Home()
    home.history(7)
    home.warmup(7, 30, outdoor=None)
    home.warmup(8, 90)
    assert home.lines()[-1].verdict == ""


def test_slow_needs_the_factor_and_fifteen_minutes() -> None:
    home = Home()
    home.history(8, minutes=20)
    home.warmup(8, 34)  # 1.7 times, 14 minutes more
    home.warmup(9, 35)
    assert [line.verdict for line in home.lines()[-2:]] == ["n", "s"]


def test_an_at_least_below_the_limit_is_not_judged() -> None:
    home = Home()
    home.history(8, minutes=200)
    home.warmup(8, None, rise_in_hour=0.7)  # 240 at least, 1.2 times
    assert home.lines()[-1].verdict == ""


def test_an_at_least_below_the_middle_does_not_make_the_others_look_slow() -> None:
    home = Home()
    home.history(8)
    lines = home.check.rooms["den"].lines
    for day in range(8):
        start = int(home.at(day).timestamp()) + 60
        lines[start] = Line(start, "r", 17.5, 1.0, 5, True, 0.7)
    home.warmup(8, 45)
    assert home.lines()[-1].verdict == "n"  # 1.5 times the 30 minutes of those that got there


def test_no_rise_in_four_hours_is_slow_without_like_ones() -> None:
    home = Home()
    for day in range(8):
        home.warmup(day, 30, outdoor=20.0)  # none of them like a day of 1 °C
    home.warmup(8, None)
    assert home.lines()[-1].verdict == "s"
    assert home.lines()[-1].factor is None
    home = Home()
    for day in range(7):
        home.warmup(day, 30, outdoor=20.0)
    home.warmup(7, None)
    assert home.lines()[-1].verdict == ""


# --- Q2: which warm-ups count -------------------------------------------------------------------


def _fourth(home: Home, **kwargs: Any) -> State:
    """Three slow mornings, then a fourth slow one with ``kwargs``; the state the next day."""
    home.warmup(12, 70, **kwargs)
    return home.state(13)


def test_the_fourth_slow_warm_up_makes_the_room_slow() -> None:
    assert _fourth(weak(3)) is State.SLOW


@pytest.mark.parametrize(
    "kwargs",
    [
        {"flags": (flag,)}
        for flag in (
            Result.WINDOW,
            Result.COMFORT_CHANGED,
            Result.THERMOSTAT,
            Result.TEMPERATURE,
            Result.STOPPED,
            Result.HOME_MODE,
            Result.HEAT_HOURS,
            Result.NO_HEAT_TIME,
        )
    ]
    + [
        # The flags decide, not the result, which names only the first cause.
        {"flags": (Result.REASON, Result.HOME_MODE), "result": Result.REASON},
        {"confirmed": False},
        {"t0": 19.6},  # less than 1.5 K below comfort
        {"during": Reading(window_open=True)},  # a window, a guess too
    ],
    ids=str,
)
def test_an_excluded_warm_up_is_not_counted(kwargs: dict[str, Any]) -> None:
    home = weak(3)
    assert _fourth(home, **kwargs) is State.LEARNING  # four judged: not slow
    assert len(home.lines()) == 12


def test_a_window_up_to_thirty_minutes_before_spoils_it() -> None:
    home = weak(3)
    home.step(home.at(12, 5, 45), den=Reading(window_open=True))
    home.step(home.at(12, 6, 5), den=Reading())  # closed 25 minutes before
    assert _fourth(home) is State.LEARNING
    home = weak(3)
    home.step(home.at(12, 5, 0), den=Reading(window_open=True))
    home.step(home.at(12, 5, 55), den=Reading())  # closed 35 minutes before
    assert _fourth(home) is State.SLOW


def test_a_guessed_window_on_five_mornings_gives_no_message() -> None:
    home = Home()
    home.history(8)
    for day in range(8, 14):
        home.warmup(day, 90, during=Reading(window_open=True))
        home.morning(day + 1)
    assert home.state(14) is State.LEARNING
    assert home.sent == []


def test_the_homes_no_heat_time_spoils_it(monkeypatch: pytest.MonkeyPatch) -> None:
    home = weak(3)
    monkeypatch.setattr(home.preheat, "home_time", lambda: (5 * 60, 7 * 60, FIRST))
    assert _fourth(home) is State.LEARNING


def test_one_that_ended_as_the_rooms_reason_changed_counts_if_it_is_already_slow() -> None:
    home = weak(3)
    assert _fourth(home, flags=(Result.REASON,), result=Result.REASON) is State.SLOW
    home = weak(3)
    home.warmup(12, 40, flags=(Result.REASON,), result=Result.REASON)
    assert len(home.lines()) == 12  # not slow: not kept
    assert home.state(13) is State.LEARNING


def _late(home: Home, *, other_rise: float) -> State:
    """A late warm-up of ``den`` (``no_heat``) while ``study`` warmed up too, its first rise
    after ``other_rise`` minutes."""
    start = home.at(12)
    other = Warmup(start, start, 17.5, 21.0, Basis.ROOM_SENSOR, False, False)
    other.confirmed = start
    other.first_rise = start + timedelta(minutes=other_rise)
    other.ended = start + timedelta(hours=1)
    other.tracking = False
    home.preheat.rooms["study"].warmups.append(other)
    return _fourth(home, result=Result.NO_HEAT)


def test_a_late_one_counts_only_if_another_room_rose_in_its_usual_time() -> None:
    assert _late(weak(3, home=Home("den", "study")), other_rise=10) is State.SLOW
    assert _late(weak(3, home=Home("den", "study")), other_rise=60) is State.LEARNING
    home = weak(3)  # no other room
    assert _fourth(home, result=Result.NO_HEAT) is State.LEARNING


def test_a_late_one_waits_while_another_rooms_warm_up_may_still_show_it() -> None:
    home = weak(3, home=Home("den", "study"))
    start = home.at(12)
    other = Warmup(start, start, 17.5, 21.0, Basis.ROOM_SENSOR, False, False)
    home.preheat.rooms["study"].running = other
    home.warmup(12, 70, result=Result.NO_HEAT)
    assert len(home.lines()) == 12
    other.first_rise = start + timedelta(minutes=10)
    home.step(home.at(12, 9))
    assert len(home.lines()) == 13


def test_a_warm_up_the_check_did_not_see_begin_is_comparison_only() -> None:
    home = Home()
    for day in range(10):
        start = home.at(day)
        warmup = Warmup(start, start, 17.5, 21.0, Basis.ROOM_SENSOR, False, False)
        warmup.confirmed, warmup.ended, warmup.tracking = start, start + timedelta(hours=2), False
        warmup.steps = {step: (30 if day < 8 else 90) * 6 * step for step in range(1, 34)}
        warmup.outdoor_sum, warmup.outdoor_seconds = 7200.0, 7200.0
        warmup.result = Result.SAMPLE
        home.preheat.rooms["den"].samples.append(warmup)
    home.step(home.at(10))
    home.step(home.at(10, 7))  # again: each once
    assert len(home.lines()) == 10
    assert all(line.verdict == "" and line.thermostat is None for line in home.lines())


# --- Q5, Q6, Q8, Q9: the room's state and what is told --------------------------------------------


def test_slow_is_told_the_next_morning_from_eight_and_once() -> None:
    home = weak(4)
    assert home.messages(room_key("den")) == []  # its day is not over
    assert home.morning(13, 7) == []
    (message,) = home.morning(13, 8)
    text = str(message.message)
    assert text.startswith("Den has taken about 2.3 times as long as usual to warm up, in 4 of")
    assert "Feel the radiator" in text
    assert message.buttons[0].uri == "/cave-heating/room-den"
    assert home.morning(13, 9) == []
    assert home.morning(14) == []


def test_it_is_not_told_at_night() -> None:
    home = weak(4)
    assert home.morning(13, 22) == []
    assert home.morning(14, 8)


def test_it_is_told_once_more_after_four_weeks_only_if_still_slow_lately() -> None:
    home = weak(4)
    home.morning(13)
    assert home.morning(45) == []  # nothing slow in the last 7 days
    home.warmup(45, 70)
    assert home.morning(46)
    home.warmup(80, 70)
    assert home.morning(81) == []  # a second time only


def test_the_room_is_ok_again_after_three_that_were_not_slow() -> None:
    home = weak(4)
    home.morning(13)
    home.warmup(13, 30)
    home.warmup(14, 30)
    assert home.state(15) is State.SLOW
    home.warmup(15, 30)
    assert home.state(16) is State.OK
    removal = home.morning(16)
    assert [(m.key, m.message) for m in removal] == [(room_key("den"), None)]


def test_slow_needs_four_of_the_last_five_within_twenty_one_days() -> None:
    home = Home()
    home.history(8)
    home.warmup(8, 30)
    for day in (9, 40, 41, 42):
        home.warmup(day, 70)
    assert home.state(43) is State.OK


def test_three_slow_of_the_last_five_are_not_enough() -> None:
    home = Home()
    home.history(8)
    for day, minutes in zip(range(8, 13), (30, 30, 70, 70, 70), strict=True):
        home.warmup(day, minutes)
    assert home.state(13) is State.OK


def test_the_five_and_the_slow_time_are_not_compared_with() -> None:
    home = weak(4)
    for day in range(13, 40):
        home.warmup(day, 70)
    assert home.lines()[-1].factor == pytest.approx(2.3, abs=0.05)
    assert home.view(40).factor == pytest.approx(2.3, abs=0.05)
    assert home.view(40).since == (FIRST + timedelta(days=12)).isoformat()


def test_scattered_like_ones_are_unclear_and_never_slow() -> None:
    home = Home()
    for day, minutes in enumerate((10, 90, 12, 85, 14, 80, 11, 95)):
        home.warmup(day, minutes)
    for day in range(8, 14):
        home.warmup(day, 200)
        home.morning(day + 1)
    assert home.state(14) is State.UNCLEAR
    assert home.sent == []


def test_learning_until_five_warm_ups_are_judged() -> None:
    home = Home()
    home.history(12)
    assert home.view(13).judged == 4
    assert home.state(13) is State.LEARNING
    home.warmup(13, 30)
    assert home.state(14) is State.OK
    assert home.view(14).compared_with >= 8


def test_all_rooms_slow_is_the_building_and_no_rooms_message() -> None:
    home = Home("den", "study")
    home.history(8)
    home.history(8, room="study")
    for day in range(8, 15):
        home.warmup(day, 70)
        home.warmup(day, 70, "study")
        home.morning(day + 1)
    assert home.messages(room_key("den")) == []
    assert home.messages(room_key("study")) == []
    ((at, message),) = home.messages(BUILDING_KEY)
    assert at == home.at(11, 8, 1)  # after the third day
    assert "building's heating, not to your radiators" in str(message.message)
    assert home.state(15) is State.LEARNING  # the building's days are taken out


def test_one_of_two_weak_is_that_rooms() -> None:
    home = Home("den", "study")
    home.history(8)
    home.history(8, room="study")
    for day in range(8, 13):
        home.warmup(day, 30 if day == 8 else 70)
        home.warmup(day, 30, "study")
    home.morning(13)
    ((_at, message),) = home.messages(room_key("den"))
    assert "building" not in str(message.message)
    assert home.messages(BUILDING_KEY) == []


@pytest.mark.parametrize("rooms", [("den",), ("den", "study")])
def test_a_room_that_nothing_tells_apart_from_the_building_is_named_with_it(
    rooms: tuple[str, ...],
) -> None:
    """The only room of a home, and one whose other rooms were not judged on its slow days."""
    home = weak(4, home=Home(*rooms))
    home.morning(13)
    ((_at, message),) = home.messages(room_key("den"))
    assert "so it may be that too" in str(message.message)


def test_a_weak_radiator_that_never_warms_is_told_without_a_factor() -> None:
    home = Home()
    for day in range(8):
        home.warmup(day, 30, outdoor=20.0)
    for day in range(8, 13):
        home.warmup(day, None)
    home.morning(13)
    ((_at, message),) = home.messages(room_key("den"))
    assert "far more slowly than usual" in str(message.message)


# --- Q7: no heat at all -------------------------------------------------------------------------


def _cold_morning(rooms: tuple[str, ...] = ("den", "study"), hour: int = 6) -> Home:
    home = Home(*rooms)
    for day in range(8):
        for room in rooms:
            home.warmup(day, 30, room, hour=hour)
    for room in rooms:
        home.warmup(8, None, room, finish=False, hour=hour)
    return home


def _cold(home: Home, hour: int, minute: int = 0, temperature: float = 17.5) -> list[Message]:
    at = home.at(8, hour, minute)
    return home.step(
        at, **{room: Reading(temperature=temperature, heard=at) for room in home.setups}
    )


def test_nothing_warming_after_two_hours_is_told_the_same_morning() -> None:
    home = _cold_morning()
    assert _cold(home, 8, 29) == []
    (message,) = _cold(home, 8, 31)
    assert message.key == NOHEAT_KEY
    assert str(message.message).startswith("Nothing has warmed up since 06:30: Den, Study.")
    assert _cold(home, 9) == []  # once a day


def test_it_is_not_told_before_seven() -> None:
    home = _cold_morning(hour=4)
    assert _cold(home, 6, 45) == []
    assert _cold(home, 7, 1)


def test_a_third_room_that_rose_means_the_boiler_heats() -> None:
    home = _cold_morning(("den", "study", "attic"))
    running = home.preheat.rooms["attic"].running
    assert running is not None
    running.steps = dict.fromkeys(range(1, 6), 3600.0)
    assert _cold(home, 8, 31) == []


def test_one_room_that_rose_means_the_boiler_heats() -> None:
    home = _cold_morning()
    running = home.preheat.rooms["study"].running
    assert running is not None
    running.steps = dict.fromkeys(range(1, 6), 3600.0)
    assert _cold(home, 8, 31) == []


@pytest.mark.parametrize("spoil", ["flags", "silent", "window", "unconfirmed", "never_rose"])
def test_a_room_that_cannot_tell_is_not_named(spoil: str) -> None:
    home = _cold_morning()
    running = home.preheat.rooms["study"].running
    assert running is not None
    at = home.at(8, 8, 31)
    readings = {room: Reading(temperature=17.5, heard=at) for room in home.setups}
    if spoil == "flags":
        running.flags = {Result.WINDOW}
    elif spoil == "silent":
        readings["study"] = Reading(temperature=17.5, heard=home.at(8, 6, 40))
    elif spoil == "window":
        readings["study"] = Reading(window_open=True, temperature=17.5, heard=at)
    elif spoil == "unconfirmed":
        running.confirmed = None
    else:
        lines = home.check.rooms["study"].lines
        for start, line in lines.items():
            lines[start] = Line(**{**{f: getattr(line, f) for f in Line.__slots__}, "rise": 0.2})
    assert home.step(at, **readings) == []


def test_a_room_that_rises_while_the_warm_ups_run_replaces_the_message() -> None:
    home = _cold_morning()
    _cold(home, 8, 31)
    (message,) = _cold(home, 9, 0, temperature=18.1)
    assert message.key == NOHEAT_KEY
    assert str(message.message) == "It is warming again: Den, Study."
    assert _cold(home, 10, 0, temperature=18.1) == []


def test_after_warm_ups_without_a_rise_it_stays_until_a_room_warms_or_midnight() -> None:
    home = _cold_morning()
    _cold(home, 8, 31)
    for room in home.setups:
        home.preheat.rooms[room].running = None
    assert _cold(home, 11) == []
    (removal,) = _cold(home, 12, temperature=18.1)
    assert (removal.key, removal.message) == (NOHEAT_KEY, None)

    home = _cold_morning()
    _cold(home, 8, 31)
    for room in home.setups:
        home.preheat.rooms[room].running = None
    (removal,) = home.step(home.at(9, 0, 1))
    assert (removal.key, removal.message) == (NOHEAT_KEY, None)


# --- Q11: the thermostat's own reading ----------------------------------------------------------


def _hinted(usual: float, slow: float, *, basis: Basis = Basis.ROOM_SENSOR) -> Hint | None:
    home = Home(basis=basis)
    for day in range(9):
        home.warmup(day, 30, trv=(17.5, usual), rise_in_hour=1.0)
    for day in range(9, 13):
        home.warmup(day, 90, trv=(17.5, slow), rise_in_hour=0.2)
    assert home.state(13) is State.SLOW
    return home.view(13).hint


@pytest.mark.parametrize(
    ("slow", "hint"),
    [(2.4, Hint.COVERED), (2.0, None), (1.5, Hint.COLD)],  # of 3 K: 0.8, 0.67 and 0.5 of usual
)
def test_the_thermostats_reading_tells_covered_from_cold(slow: float, hint: Hint | None) -> None:
    assert _hinted(3.0, slow) is hint


def test_a_reading_that_hardly_rises_means_a_cold_radiator() -> None:
    assert _hinted(3.0, 0.5) is Hint.COLD


def test_no_hint_where_the_two_readings_never_differed() -> None:
    assert _hinted(1.0, 1.0) is None


def test_no_hint_without_a_room_sensor() -> None:
    assert _hinted(3.0, 0.5, basis=Basis.THERMOSTATS) is None


def test_the_hint_is_in_the_message() -> None:
    home = Home()
    for day in range(9):
        home.warmup(day, 30, trv=(17.5, 3.0), rise_in_hour=1.0)
    for day in range(9, 13):
        home.warmup(day, 90, trv=(17.5, 0.5), rise_in_hour=0.2)
    home.morning(13)
    ((_at, message),) = home.messages(room_key("den"))
    assert "seems to stay cold" in str(message.message)


# --- what a new review found: the building's days, the wait and the rooms that left ---------------


def _put(home: Home, room: str, days: dict[int, str], minutes: int = 70) -> None:
    """Judged lines of ``room``, one per day of ``days``, with the verdict given."""
    home.step(home.at(0, 1))
    lines = home.check.rooms[room].lines
    for day, verdict in days.items():
        start = int(home.at(day).timestamp())
        length = minutes if verdict.lower() == "s" else 30
        lines[start] = Line(start, "r", 17.5, 1.0, length, False, 1.0, None, verdict, 1.0)
    home.check._revision += 1


def test_a_buildings_day_is_not_compared_with() -> None:
    home = Home("den", "study")
    home.history(8)
    for room in ("den", "study"):
        _put(home, room, dict.fromkeys(range(8, 18), "s"))
    home.warmup(20, 70)
    assert home.lines()[-1].verdict == "s"  # the median is that of the healthy mornings


def test_the_last_five_judged_are_not_compared_with() -> None:
    home = Home()
    for day, minutes in enumerate((20, 20, 20, 20, 40, 40, 40, 40)):
        home.warmup(day, minutes)
    for day in range(8, 13):
        home.warmup(day, 40)
    home.warmup(13, 55)
    assert home.lines()[-1].verdict == "s"  # against 30 minutes, not against 40


def test_scattered_verdicts_do_not_end_slow() -> None:
    home = Home()
    _put(home, "den", dict(zip(range(8), "nssssNNN", strict=True)))
    assert home.state(9) is State.SLOW


@pytest.mark.parametrize(("days", "told"), [((0, 4, 9), False), ((4, 6, 9), True)])
def test_the_buildings_days_are_those_of_the_last_seven(days: tuple[int, ...], told: bool) -> None:
    home = Home("den", "study")
    for room in ("den", "study"):
        _put(home, room, dict.fromkeys(days, "s"))
    home.morning(10)
    assert bool(home.messages(BUILDING_KEY)) is told


@pytest.mark.parametrize(("slow", "building"), [(2, False), (3, True)])
def test_the_building_needs_more_than_half_of_the_rooms(slow: int, building: bool) -> None:
    rooms = ("attic", "den", "nook", "study")
    home = Home(*rooms)
    for number, room in enumerate(rooms):
        _put(home, room, {3: "s" if number < slow else "n"})
    assert bool(home.check.building_days("9999")) is building


def _building(home: Home, days: range, verdict: str = "s") -> None:
    for room in ("den", "study"):
        _put(home, room, dict.fromkeys(days, verdict))
    home.morning(days[-1] + 1)


def test_the_buildings_message_goes_once_recovered_and_comes_back_after_four_weeks() -> None:
    home = Home("den", "study")
    _building(home, range(0, 3))
    assert len(home.messages(BUILDING_KEY)) == 1
    assert home.morning(12) == []  # nothing judged says nothing about it
    _building(home, range(12, 15), "n")
    assert [(m.key, m.message) for _at, m in home.sent][-1] == (BUILDING_KEY, None)
    _building(home, range(20, 23))
    assert len(home.messages(BUILDING_KEY)) == 1  # within four weeks of the first
    _building(home, range(32, 35))
    assert len(home.messages(BUILDING_KEY)) == 2


@pytest.mark.parametrize(
    "later",
    [
        # one of the judged days in the last seven is still the building's
        {12: "n", 13: "n", 14: "n", 15: "s"},
        # only two days were judged
        {12: "n", 13: "n"},
    ],
    ids=["a building day left", "two judged days"],
)
def test_the_buildings_message_stays_while_it_has_not_recovered(later: dict[int, str]) -> None:
    home = Home("den", "study")
    _building(home, range(0, 3))
    for room in ("den", "study"):
        _put(home, room, later)
    assert home.morning(max(later) + 1) == []


def test_the_button_ends_the_four_weeks() -> None:
    home = weak(4)
    home.morning(13)
    home.check.reset("den", home.at(13, 12))
    home.history(range(14, 22))
    home.warmup(22, 30)
    for day in range(23, 27):
        home.warmup(day, 70)
    home.morning(27)
    assert len(home.messages(room_key("den"))) == 2


def test_the_pre_heats_wait_goes_on_when_the_building_is_told_after_the_room() -> None:
    """The room's own message is up: the building's later one does not add the pre-heat's."""
    home = Home("den", "study")
    home.history(8)
    home.history(8, room="study")
    for day in range(8, 13):
        home.warmup(day, 70)
        home.warmup(day, 30, "study")
        home.morning(day + 1)
    assert home.messages(room_key("den"))
    for day in range(13, 17):
        home.warmup(day, 70)
        home.warmup(day, 70, "study")
        home.morning(day + 1)
    assert home.messages(BUILDING_KEY)
    assert home.check.quiet("den", home.at(17, 12))


def _after_the_building() -> Home:
    """Two rooms, three days on which both are slow, and the building's message."""
    home = Home("den", "study")
    home.history(8)
    home.history(8, room="study")
    for day in range(8, 11):
        home.warmup(day, 70)
        home.warmup(day, 70, "study")
    home.morning(11)
    assert home.messages(BUILDING_KEY)
    return home


def _then(home: Home, *den: int | None) -> None:
    """Five more days: ``den`` as given (one figure: the same each day), the study healthy."""
    for day, minutes in zip(range(11, 16), den if len(den) > 1 else den * 5, strict=True):
        home.warmup(day, minutes)
        home.warmup(day, 30, "study")
        home.morning(day + 1)
    assert home.state(16) is State.SLOW


def test_a_radiator_that_hardly_warms_is_told_in_spite_of_the_wait() -> None:
    home = _after_the_building()
    _then(home, None)
    assert home.messages(room_key("den"))
    assert home.check.quiet("den", home.at(16, 12))


@pytest.mark.parametrize(("never", "told"), [(1, False), (3, False), (4, True)])
def test_the_wait_ends_early_only_when_four_of_the_last_five_never_rose(
    never: int, told: bool
) -> None:
    home = _after_the_building()
    _then(home, *[70] * (5 - never), *[None] * never)
    assert bool(home.messages(room_key("den"))) is told


def test_the_pre_heats_doubt_waits_from_midnight_for_the_rooms_message_at_eight() -> None:
    home = weak(4)
    midnight = home.at(13, 0, 5)
    assert home.check.view("den", midnight).state is State.SLOW
    assert home.sent == []
    assert home.check.quiet("den", midnight)
    home.morning(13)
    assert home.messages(room_key("den"))


@pytest.mark.parametrize(("den", "quiet"), [(70, False), (None, True)])
def test_the_pre_heat_says_its_own_while_the_rooms_message_waits(
    den: int | None, quiet: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the real ``Preheat``: one matter gives one message, never none."""
    home = _after_the_building()
    _then(home, den)
    preheat = home.preheat
    monkeypatch.setattr(preheat, "_doubt", lambda room, now: Doubt.NOT_REACHED)

    class Ready:
        rate = 10.0

    monkeypatch.setattr(preheat, "model", lambda room, now, comfort=None: Ready())
    preheat.take_notifications()
    preheat.quiet = lambda room_id: home.check.quiet(room_id, home.at(16, 12))
    preheat.rooms = {"den": preheat.rooms["den"]}
    preheat.judge(home.at(16, 12))
    assert bool(preheat.take_notifications()) is not quiet
    assert bool(home.messages(room_key("den"))) is quiet


def test_no_room_is_told_for_four_weeks_after_the_buildings_message() -> None:
    home = Home("den", "study")
    home.history(8)
    home.history(8, room="study")
    for day in range(8, 11):
        home.warmup(day, 70)
        home.warmup(day, 70, "study")
    home.morning(11)
    assert home.messages(BUILDING_KEY)
    for day in range(11, 16):
        home.warmup(day, 70)
        home.warmup(day, 30, "study")
        home.morning(day + 1)
    assert home.state(16) is State.SLOW
    assert home.messages(room_key("den")) == []
    home.warmup(39, 70)
    home.morning(40)
    assert home.messages(room_key("den"))


@pytest.mark.parametrize("how", ["button", "another sensor"])
def test_a_new_start_in_one_room_does_not_give_another_the_buildings_days(how: str) -> None:
    home = Home("den", "study")
    home.history(8)
    home.history(8, room="study")
    for day in range(8, 15):
        home.warmup(day, 70)
        home.warmup(day, 70, "study")
        home.morning(day + 1)
    if how == "button":
        home.check.reset("study", home.at(15, 9))
    else:
        setups = dict(home.setups)
        setups["study"] = RoomSetup("Study", Basis.ROOM_SENSOR, True, ("other",))
        home.preheat.configure(PreheatConfig(), setups)
    home.morning(16)
    assert home.messages(room_key("den")) == []
    assert home.state(16) is State.LEARNING


def test_a_room_that_turns_ok_and_slow_again_waits_the_four_weeks_out() -> None:
    home = weak(4)
    home.morning(13)
    for day in range(13, 16):
        home.warmup(day, 30)
    home.morning(16)
    assert home.state(16) is State.OK
    for day in range(16, 20):
        home.warmup(day, 90)
    home = restarted(home)
    home.morning(20)
    assert home.state(20) is State.SLOW
    assert len(home.messages(room_key("den"))) == 1
    assert not home.check.quiet("den", home.at(20, 12))  # the pre-heat may say its own
    home.warmup(40, 90)
    home.morning(42)
    assert len(home.messages(room_key("den"))) == 2


@pytest.mark.parametrize(("minutes", "said"), [(70, "about"), (None, "at least")])
def test_at_least_is_said_where_the_figure_is_one(minutes: int | None, said: str) -> None:
    home = Home()
    home.history(8)
    home.warmup(8, 30)
    for day in range(9, 13):
        home.warmup(day, minutes)
    home.morning(13)
    ((_at, message),) = home.messages(room_key("den"))
    assert f"has taken {said} " in str(message.message)


def test_a_room_that_left_the_file_is_forgotten() -> None:
    home = weak(4)
    home.morning(13)
    removal = home.check.prune({"study"})
    assert [(m.key, m.message) for m in removal] == [(room_key("den"), None)]
    assert home.check.book_data() == {}


# --- restarts, each state that is kept ------------------------------------------------------------


def test_after_a_restart_the_buildings_message_is_not_sent_again_and_is_removed() -> None:
    home = Home("den", "study")
    _building(home, range(0, 3))
    home = restarted(home)
    home.morning(4)
    assert len(home.messages(BUILDING_KEY)) == 1
    _building(home, range(12, 15), "n")
    assert [(m.key, m.message) for _at, m in home.sent][-1] == (BUILDING_KEY, None)


def test_after_a_restart_the_no_heat_message_still_ends() -> None:
    home = _cold_morning()
    assert _cold(home, 8, 31)
    home = restarted(home)
    assert _cold(home, 9) == []  # not a second time
    (message,) = _cold(home, 9, 30, temperature=19.0)
    assert "warming again" in str(message.message)


def test_after_a_restart_a_warm_up_left_out_is_not_taken_up_again() -> None:
    home = Home()
    home.warmup(0, 30, during=Reading(window_open=True))
    home = restarted(home)
    home.step(home.at(0, 12))
    assert home.lines() == []


def test_after_a_restart_a_window_closed_just_before_still_counts() -> None:
    home = Home()
    home.step(home.at(0, 6, 0), den=Reading(window_open=True))
    home.step(home.at(0, 6, 10), den=Reading(window_open=False))
    home = restarted(home)
    home.warmup(0, 30)
    assert home.lines() == []


def test_after_a_restart_the_old_warm_ups_stay_out_of_a_new_comparison() -> None:
    home = Home()
    home.history(8)
    home.warmup(8, 30, during=Reading(window_open=True))  # left out, so without a line
    home.check.reset("den", home.at(8, 12))
    home = restarted(home)
    home.step(home.at(9))  # the pre-heat still holds them
    assert home.lines() == []


def test_after_a_restart_the_rooms_message_is_still_taken_away() -> None:
    home = weak(4)
    home.morning(13)
    home = restarted(home)
    removal = home.check.reset("den", home.at(13, 12))
    assert [(m.key, m.message) for m in removal] == [(room_key("den"), None)]


# --- Q13 and restarts ----------------------------------------------------------------------------


def restarted(home: Home) -> Home:
    """A new check filled from what the book's store and the state file keep."""
    stored = json.loads(json.dumps(home.check.to_dict()))
    book = json.loads(json.dumps(home.check.book_data()))
    home.check = RadiatorCheck(home.check.config, ZONE)
    for room_id, data in book.items():
        home.check.load(room_id, data)
    home.check.restore(stored)
    return home


def test_a_restart_loses_and_repeats_nothing() -> None:
    home = restarted(weak(3))  # learning
    home.warmup(12, 70)
    home = restarted(home)  # before it is told
    assert home.morning(13)
    home = restarted(home)  # told
    assert home.morning(14) == []
    assert home.state(14) is State.SLOW


def test_a_restart_during_a_warm_up_does_not_take_its_late_steps() -> None:
    """What was recorded after the restart came late: it is "at least" what was seen."""
    home = Home()
    warmup = home.warmup(0, 30, finish=False)
    home.step(home.at(0, 6, 50))
    home = restarted(home)
    warmup.steps = dict.fromkeys(range(1, 11), 3 * 3600.0)
    warmup.confirmed = warmup.start
    warmup.ended = warmup.start + timedelta(minutes=20)
    warmup.tracking = False
    warmup.outdoor_sum, warmup.outdoor_seconds = 1200.0, 1200.0
    learner = home.preheat.rooms["den"]
    learner.running, learner.warmups = None, [warmup]
    home.step(home.at(0, 10))
    (line,) = home.lines()
    assert (line.minutes, line.censored) == (20, True)


def test_a_warm_up_is_kept_until_it_is_no_longer_tracking() -> None:
    home = Home()
    warmup = home.warmup(0, 30)
    home.check.rooms["den"].lines.clear()
    warmup.tracking = True
    home.step(home.at(0, 8))
    assert home.lines() == []
    home.step(home.at(0, 11))  # four hours after its start
    assert len(home.lines()) == 1


def test_the_button_begins_anew() -> None:
    home = weak(4)
    home.morning(13)
    removal = home.check.reset("den", home.at(13, 12))
    assert [(m.key, m.message) for m in removal] == [(room_key("den"), None)]
    assert home.state(14) is State.LEARNING
    home.step(home.at(14, 9))  # the pre-heat still holds the old warm-ups: not taken again
    assert home.lines() == []
    assert len(home.check.rooms["den"].lines) == 13  # they stay, unused
    assert restarted(home).state(15) is State.LEARNING


def test_another_sensor_or_thermostat_begins_anew() -> None:
    home = weak(4)
    home.morning(13)
    setup = RoomSetup("Den", Basis.ROOM_SENSOR, True, ("other",))
    home.preheat.configure(PreheatConfig(), {"den": setup})
    removal = home.step(home.at(13, 10))
    assert [(m.key, m.message) for m in removal] == [(room_key("den"), None)]
    assert home.state(14) is State.LEARNING
    assert home.check.rooms["den"].number == 1


def test_a_clock_change_marks_what_is_noted_as_late() -> None:
    home = Home()
    home.warmup(0, 30, finish=False)
    home.check.pause()
    assert all(note.broken for note in home.check.notes["den"].values())


def test_a_line_that_cannot_be_read_is_an_error() -> None:
    good = Line(1_000_000, "r", 17.5, 1.0, 30, False, 1.0).pack()
    assert Line.unpack(good).pack() == good
    for bad in ("", "a,b", good.replace(",r,", ",x,"), good.replace("175", "nan")):
        with pytest.raises(ValueError, match=r"."):
            Line.unpack(bad)


def test_lines_are_kept_for_two_years_and_capped() -> None:
    home = weak(1)
    old = Line(int(home.at(0).timestamp()) - 800 * 86400, "r", 17.5, 1.0, 30, False, 1.0)
    home.check.rooms["den"].lines[old.start] = old
    home.warmup(10, 30)
    assert old.start not in home.check.rooms["den"].lines


def test_a_room_keeps_only_so_many_lines() -> None:
    home = weak(1)
    first = int(home.at(0).timestamp())
    lines = home.check.rooms["den"].lines
    for index in range(MAX_LINES):
        lines[first + index] = Line(first + index, "r", 17.5, 1.0, 30, False, 1.0)
    home.warmup(10, 30)
    assert len(lines) == MAX_LINES


def test_a_warm_up_first_seen_late_is_never_judged() -> None:
    home = Home()
    home.history(8)
    start = home.at(8)
    warmup = Warmup(start, start, 17.5, 21.0, Basis.ROOM_SENSOR, False, False)
    warmup.confirmed = start
    learner = home.preheat.rooms["den"]
    learner.running = warmup
    home.step(start + timedelta(minutes=10))  # a stop, or a restart without its note
    warmup.steps = {step: 90 * 6 * step for step in range(1, 34)}
    warmup.ended, warmup.tracking = start + timedelta(hours=5), False
    warmup.outdoor_sum, warmup.outdoor_seconds = 18000.0, 18000.0
    learner.running = None
    learner.warmups.append(warmup)
    home.step(start + timedelta(hours=6))
    assert len(home.lines()) == 9
    assert home.lines()[-1].verdict == ""


def test_two_years_of_fifteen_rooms_add_at_most_600_kb() -> None:
    lines = {
        start: Line(
            1_800_000_000 + start * 86400,
            "r",
            17.5,
            -12.5,
            199,
            True,
            0.9,
            3.5,
            "S",
            2.9,
            12,
        )
        for start in range(MAX_LINES)
    }
    check = RadiatorCheck(RadiatorConfig(), ZONE)
    check.rooms = {
        f"room_{index}": RoomCheck(
            ("sensor.room_temperature", "climate.radiator"), 12, None, dict(lines)
        )
        for index in range(15)
    }
    _mode, data = prepare_save_json(
        {"version": 1, "key": "x", "data": {"radiator": check.book_data()}}
    )
    assert len(data.encode() if isinstance(data, str) else data) <= 600_000


def test_slower_is_configurable() -> None:
    home = Home(config=RadiatorConfig(slower=3.0))
    home.history(8)
    home.warmup(8, 70)
    assert home.lines()[-1].verdict == "n"


# --- Q9: the pre-heat's "doubtful" ----------------------------------------------------------------


@pytest.mark.parametrize("doubt", [Doubt.NOT_REACHED, Doubt.LATE, Doubt.LOW_LEVEL, Doubt.SCATTER])
def test_the_pre_heats_doubt_waits_while_the_radiator_is_slow(
    doubt: Doubt, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = Home()
    preheat = home.preheat
    learner = preheat.rooms["den"]
    monkeypatch.setattr(preheat, "_doubt", lambda room, now: doubt)

    class Ready:
        rate = 10.0

    monkeypatch.setattr(preheat, "model", lambda room, now, comfort=None: Ready())

    def slow(room_id: str) -> bool:
        return True

    preheat.quiet = slow
    preheat.judge(home.at(0))
    told = preheat.take_notifications()
    if doubt is Doubt.SCATTER:
        assert len(told) == 1
        return
    assert told == []
    assert learner.doubt_told is None  # not marked as told
    preheat.quiet = lambda room_id: False
    preheat.judge(home.at(1))
    assert len(preheat.take_notifications()) == 1
