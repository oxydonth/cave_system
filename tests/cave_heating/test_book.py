"""The rules of the book of days (``book.py``, work package 84, Y1 to Y4) with simulated time.

The controller's part is in ``test_book_ha.py``. All names and figures here are invented.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

import pytest
from homeassistant.helpers.json import prepare_save_json

from custom_components.cave_heating.book import (
    ALARM,
    CONTACT_OPEN,
    MOULD_HIGH,
    OPENINGS,
    Book,
    Openings,
    RoomDay,
)
from custom_components.cave_heating.insights import HEAT_CALL, DayFigure, Insights, key_of
from custom_components.cave_heating.summer import DayClock

MIN = timedelta(minutes=1)
T0 = datetime(2026, 3, 2, 8, 0, tzinfo=UTC)
HOLD = timedelta(minutes=20)


class Windows:
    """Feeds the rules with what each room's deciding source says, minute by minute."""

    def __init__(self, *shared: tuple[str, ...]) -> None:
        self.rules = Openings()
        self.shared = shared
        self.now = T0
        self.count: list[tuple[str, str]] = []

    def at(self, minutes: float, **rooms: tuple[str, bool] | None) -> list[tuple[str, str]]:
        self.now = T0 + minutes * MIN
        begun = self.rules.observe(self.now, rooms, self.shared, HOLD)
        self.count += begun
        return begun


OPEN, CLOSED = ("contact", True), ("contact", False)


def test_an_opening_is_a_change_from_closed_to_open() -> None:
    windows = Windows()
    assert windows.at(0, bath=OPEN) == [], "open when first seen: no change"
    windows.at(1, bath=CLOSED)
    assert windows.at(30, bath=OPEN) == [("bath", "contact")]
    assert windows.at(31, bath=OPEN) == []


def test_a_door_that_swings_for_four_minutes_is_one_opening() -> None:
    windows = Windows()
    windows.at(0, hall=CLOSED)
    for minute in range(10, 14):
        windows.at(minute, hall=OPEN)
        windows.at(minute + 0.5, hall=CLOSED)
    assert windows.count == [("hall", "contact")]
    windows.at(13.5 + 6, hall=OPEN)
    assert len(windows.count) == 2, "more than 5 minutes after the last closing"


def test_an_opening_exactly_five_minutes_after_the_closing_continues_it() -> None:
    windows = Windows()
    windows.at(0, hall=CLOSED)
    windows.at(1, hall=OPEN)
    windows.at(2, hall=CLOSED)
    assert windows.at(7, hall=OPEN) == []


def test_a_silent_source_adds_no_opening_also_when_another_source_says_closed() -> None:
    windows = Windows()
    windows.at(0, bath=CLOSED)
    windows.at(10, bath=OPEN)
    windows.at(20, bath=None)
    assert windows.at(60, bath=OPEN) == []
    # The contact is silent and the thermostat's detection decides meanwhile, saying closed.
    windows.at(70, bath=("detection", False))
    assert windows.at(90, bath=OPEN) == []
    windows.at(100, bath=CLOSED)
    assert windows.at(120, bath=OPEN) == [("bath", "contact")]


def test_a_closed_contact_ends_what_the_detection_saw() -> None:
    windows = Windows()
    windows.at(0, bath=("detection", False))
    assert windows.at(10, bath=("detection", True)) == [("bath", "detection")]
    windows.at(11, bath=CLOSED)
    assert windows.at(30, bath=OPEN) == [("bath", "contact")]


def test_an_opening_the_silent_contact_saw_is_not_counted_again_by_the_detection() -> None:
    windows = Windows()
    windows.at(0, bath=("detection", False))
    windows.at(1, bath=CLOSED)
    windows.at(10, bath=OPEN)
    assert windows.at(30, bath=("detection", True)) == []


def detection(is_open: bool) -> tuple[str, bool]:
    return ("detection", is_open)


@pytest.mark.parametrize("held_by", [OPEN, ("guess", True)], ids=["contact", "guess"])
def test_while_a_source_that_said_open_is_silent_a_lower_ones_own_changes_count(
    held_by: tuple[str, bool],
) -> None:
    windows = Windows()
    windows.at(0, bath=(held_by[0], False))
    windows.at(10, bath=held_by)
    windows.at(20, bath=detection(False))
    for minute in (30, 50, 70):
        assert windows.at(minute, bath=detection(True)) == [("bath", "detection")]
        windows.at(minute + 10, bath=detection(False))
    assert windows.at(100, bath=held_by) == [], "the silent source's window is still the same"


def test_a_detection_that_stays_open_is_not_counted_at_each_drop_out_of_the_contact() -> None:
    windows = Windows()
    windows.at(0, bath=detection(False))
    windows.at(10, bath=detection(True))
    for minute in (20, 40, 60):
        windows.at(minute, bath=CLOSED)
        assert windows.at(minute + 10, bath=detection(True)) == []
    assert windows.count == [("bath", "detection")]


def test_a_source_a_room_no_longer_has_is_forgotten() -> None:
    windows = Windows()
    windows.at(0, bath=detection(False), hall=CLOSED)
    windows.at(10, bath=detection(True), hall=OPEN)
    windows.rules.keep({"bath": ["contact"]})
    assert list(windows.rules.rooms) == ["bath"]
    assert windows.rules.rooms["bath"].open == {}


def guess(is_open: bool) -> tuple[str, bool]:
    return ("guess", is_open)


def test_a_guess_in_two_rooms_of_a_group_counts_once_and_again_after_the_hold() -> None:
    windows = Windows(("bath", "kitchen"))
    windows.at(0, bath=guess(False), kitchen=guess(False))
    assert windows.at(10, bath=guess(True), kitchen=guess(True)) == [("bath", "guess")]
    windows.at(15, bath=guess(False), kitchen=guess(False))
    assert windows.at(30, bath=guess(False), kitchen=guess(True)) == [], "within the hold"
    windows.at(31, bath=guess(False), kitchen=guess(False))
    assert windows.at(52, bath=guess(True), kitchen=guess(False)) == [("bath", "guess")]


def test_a_guess_that_goes_on_holds_its_group_whatever_the_order_of_the_rooms() -> None:
    windows = Windows(("bath", "kitchen"))
    windows.at(0, bath=guess(False), kitchen=guess(False))
    windows.at(10, bath=guess(False), kitchen=guess(True))
    assert windows.at(40, bath=guess(True), kitchen=guess(True)) == []


def test_a_guess_elsewhere_holds_nobody() -> None:
    windows = Windows(("bath", "kitchen"))
    windows.at(0, bath=guess(False), office=guess(False))
    windows.at(10, bath=guess(True), office=guess(False))
    assert windows.at(11, bath=guess(True), office=guess(True)) == [("office", "guess")]


def test_the_memory_of_the_openings_outlasts_a_restart() -> None:
    windows = Windows()
    windows.at(0, bath=CLOSED)
    windows.at(10, bath=OPEN)
    restored = Openings()
    restored.restore(windows.rules.to_dict())
    assert restored.observe(T0 + 60 * MIN, {"bath": OPEN}, (), HOLD) == []
    shut = Windows()
    shut.at(0, bath=CLOSED)
    reopened = Openings()
    reopened.restore(shut.rules.to_dict())
    assert reopened.observe(T0 + 60 * MIN, {"bath": OPEN}, (), HOLD) == [("bath", "contact")]
    restored.restore({"bath": "nonsense", "hall": {"open": {"contact": "yes"}}})
    assert restored.rooms["hall"].open == {}


# --- what the insights count for the book -----------------------------------------------------


def clock() -> DayClock:
    return DayClock(timedelta(hours=24), UTC)


def test_the_tallies_of_a_day_are_kept_with_it_and_begin_anew() -> None:
    insights = Insights(clock(), T0)
    key = key_of("bath", OPENINGS)
    insights.configure([key])
    insights.observe(T0, {key: False})
    insights.count_up(key, "contact")
    insights.count_up(key, "contact")
    insights.mark(key, ALARM)
    insights.mark(key, ALARM)
    stored = insights.to_dict()
    restored = Insights(clock(), T0 + MIN)
    restored.configure([key])
    restored.restore(stored)
    assert restored.tracks[key].tally == {"contact": 2, ALARM: 1}
    restored.advance(datetime(2026, 3, 3, 0, 0, tzinfo=UTC))
    (day,) = restored.days(key)
    assert day.tally == {"contact": 2, ALARM: 1}
    assert restored.tracks[key].tally == {}
    again = Insights(clock(), datetime(2026, 3, 3, 0, 0, tzinfo=UTC))
    again.configure([key])
    again.restore(restored.to_dict())
    assert again.days(key)[0].tally == {"contact": 2, ALARM: 1}


def test_the_clock_may_be_a_few_minutes_behind_and_no_more() -> None:
    insights = Insights(clock(), T0)
    insights.configure([key_of("home", "off")])
    insights.advance(T0 + 60 * MIN)
    assert not insights.behind(T0 + 56 * MIN)
    assert insights.behind(T0 + 54 * MIN)


def test_a_clock_behind_gives_up_no_kept_day_and_the_sync_brings_them_back() -> None:
    key = key_of("home", "off")
    insights = Insights(clock(), T0)
    insights.configure([key])
    for hour in range(50):
        insights.observe(T0 + hour * 60 * MIN, {key: False})
    real = [(day.label, day.known) for day in insights.days(key)]
    assert [label for label, _known in real] == ["2026-03-02", "2026-03-03"]

    behind = T0 - timedelta(days=365)
    restarted = Insights(clock(), behind)
    restarted.configure([key])
    restarted.restore(insights.to_dict())
    assert restarted.behind(behind)
    assert restarted.days(key) == [], "none of them is over by this clock"
    for hour in range(30):  # a midnight of the wrong time passes before the sync
        restarted.observe(behind + hour * 60 * MIN, {key: False})
    assert len(restarted.days(key)) == 1
    restarted.observe(T0 + 72 * 60 * MIN, {key: False})
    kept = [(day.label, day.known) for day in restarted.days(key)]
    assert [day for day in kept if day[0] in dict(real)] == real, "not the jump's unknown days"
    assert not [label for label, _known in kept if label.startswith("2025")], "pushed out"


def test_days_a_clock_ahead_left_push_out_no_day_before_them() -> None:
    insights = Insights(clock(), T0)
    key = key_of("home", "off")
    insights.configure([key])
    track = insights.tracks[key]
    for number in range(21):
        track.keep(figure(f"2027-01-{number + 1:02d}", 0, 0))
    for number in range(3):
        track.keep(figure(f"2026-03-{number + 2:02d}", 0, 500))
    assert [day.label for day in track.days][:3] == ["2026-03-02", "2026-03-03", "2026-03-04"]
    assert len(track.days) == 24
    track.keep(figure("2027-01-01", 0, 400))
    track.keep(figure("2027-01-01", 0, 300))
    assert track.days[3].known == 400, "the fuller count of a day lived again"


# --- the book ---------------------------------------------------------------------------------


def figure(label: str, on: float, known: float, **tally: int) -> DayFigure:
    start = datetime.combine(date.fromisoformat(label), time(0), tzinfo=UTC)
    return DayFigure(start, label, on, known, 86400, tally)


def test_a_day_is_one_line_per_room_and_what_is_not_known_is_empty_not_zero() -> None:
    day = "2026-03-02"
    book = Book()
    book.add(
        [figure(day, 0, 86000)],
        {
            "bath": {
                HEAT_CALL: [figure(day, 3600, 80000)],
                OPENINGS: [figure(day, 600, 86000, contact=2)],
                CONTACT_OPEN: [figure(day, 600, 86000)],
                MOULD_HIGH: [figure(day, 100, 50000, alarm=1)],
            },
            "attic": {
                HEAT_CALL: [figure(day, 0, 0)],
                OPENINGS: [figure(day, 0, 0)],
                MOULD_HIGH: [figure(day, 0, 0)],
            },
            "shed": {HEAT_CALL: [figure(day, 0, 86400)]},
        },
        {"bath": "Bathroom", "shed": "Shed", "attic": "Attic"},
        heat=HEAT_CALL,
    )
    assert book.days[day] == {
        "run": 86000,
        "rooms": {
            "bath": "3600,80000,86000,2,0,0,600,86000,100,50000,1",
            "shed": "0,86400,,,,,,,,,",
        },
    }
    assert book.names == {"bath": "Bathroom", "shed": "Shed"}, "a room of which nothing is known"
    shed = RoomDay.read(book.days[day]["rooms"]["shed"])
    assert shed.heat == 0
    assert (shed.contact, shed.mould_high) == (None, None)


def test_a_day_is_replaced_only_by_a_fuller_count_of_it_and_no_room_is_lost() -> None:
    day = "2026-03-02"
    book = Book()
    heat = {"bath": {HEAT_CALL: [figure(day, 10, 100)]}}
    book.add([figure(day, 0, 100)], heat, {}, heat=HEAT_CALL)
    assert not book.lacks([figure(day, 0, 100)])
    assert book.lacks([figure(day, 0, 101)])
    fuller = {"hall": {HEAT_CALL: [figure(day, 20, 200)]}}
    assert book.add([figure(day, 0, 200)], fuller, {}, heat=HEAT_CALL) == [day]
    assert book.days[day]["run"] == 200
    assert sorted(book.days[day]["rooms"]) == ["bath", "hall"]
    assert book.add([figure(day, 0, 150)], heat, {}, heat=HEAT_CALL) == []
    assert book.days[day]["run"] == 200


def test_a_day_in_the_book_never_changes() -> None:
    day = "2026-03-02"
    book = Book()
    book.add([figure(day, 0, 100)], {}, {}, heat=HEAT_CALL)
    assert not book.lacks([figure(day, 0, 40)])
    book.add([figure(day, 0, 40)], {}, {}, heat=HEAT_CALL)
    assert book.days[day]["run"] == 100


@pytest.mark.parametrize("line", [None, "1,2", "a,,,,,,,,,,", "-1,,,,,,,,,,", "1.5,,,,,,,,,,"])
def test_a_line_that_cannot_be_read_is_refused(line: object) -> None:
    with pytest.raises(ValueError, match=r"day|int"):
        RoomDay.read(line)


@pytest.mark.parametrize(
    ("label", "data"),
    [
        ("yesterday", {"run": 1, "rooms": {}}),
        ("2026-03-02", []),
        ("2026-03-02", {"rooms": {}}),
        ("2026-03-02", {"run": 1, "rooms": {"bath": "x"}}),
    ],
)
def test_a_day_that_cannot_be_read_is_refused(label: str, data: object) -> None:
    with pytest.raises(ValueError, match=r"day|isoformat"):
        Book.read_day(label, data)


def test_a_year_of_fifteen_rooms_is_at_most_500_kb_as_home_assistant_writes_it() -> None:
    rooms = [f"living_room_{number:02d}" for number in range(15)]
    book = Book()
    full = RoomDay(86400, 86400, 86400, 12, 12, 12, 86400, 86400, 86400, 86400, 1).line()
    typical = RoomDay(14523, 86400, 86400, 3, 0, 0, 1840, 86400, 7200, 86400, 0).line()
    for number in range(366):
        label = (date(2026, 1, 1) + timedelta(days=number)).isoformat()
        line = full if number % 7 == 0 else typical
        book.days[label] = {"run": 86400, "rooms": dict.fromkeys(rooms, line)}
    book.names = dict.fromkeys(rooms, "Living room with a long name")
    _mode, text = prepare_save_json(
        {"version": 1, "minor_version": 1, "key": "cave_heating.days", "data": book.to_dict()},
        encoder=None,
    )
    size = len(text.encode() if isinstance(text, str) else text)
    assert size <= 500_000, f"a year of 15 rooms: {size} bytes"
