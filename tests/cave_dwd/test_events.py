"""From warnings to messages (rules U3 to U6), without Home Assistant."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_dwd.events import ADVANCE, Event, Message, Step, rank, step
from custom_components.cave_dwd.reader import Warn

ZONE = ZoneInfo("Europe/Berlin")


def at(day: int, hour: int, minute: int = 0, month: int = 7) -> datetime:
    return datetime(2030, month, day, hour, minute, tzinfo=ZONE).astimezone(UTC)


def storm(level: int, start: datetime, end: datetime, *, advance: bool = False) -> Warn:
    return Warn("storm", level, advance, start, end)


class Days:
    """The events kept from one moment to the next, with what was sent."""

    def __init__(self) -> None:
        self.events: tuple[Event, ...] = ()
        self.known: list[Warn] = []
        self.sent: list[tuple[datetime, Message]] = []
        self.cleared: list[datetime] = []

    def run(self, now: datetime, *, good: bool) -> Step:
        found = step(self.known, self.events, now, ZONE, good_read=good)
        self.events = found.events
        self.sent.extend((now, message) for message in found.send)
        self.cleared.extend(now for _ in found.clear)
        return found

    def read(self, now: datetime, *warnings: Warn) -> Step:
        self.known = list(warnings)
        return self.run(now, good=True)

    def tick(self, now: datetime) -> Step:
        return self.run(now, good=False)

    def messages(self) -> list[tuple[int | None, datetime, datetime]]:
        return [(m.level, m.start, m.end) for _, m in self.sent]


def test_a_warning_is_sent_six_hours_before_it_starts() -> None:
    days = Days()
    days.read(at(1, 7, 59), storm(2, at(1, 14), at(1, 20)))
    assert days.sent == []
    days.tick(at(1, 8))
    assert days.messages() == [(2, at(1, 14), at(1, 20))]


def test_levels_below_the_kinds_are_not_sent() -> None:
    days = Days()
    days.read(at(1, 12), storm(1, at(1, 13), at(1, 20)))
    days.read(at(1, 12), Warn("snow", 2, False, at(1, 13), at(1, 20)))
    days.read(at(1, 12), Warn("other", 2, True, at(1, 13), at(1, 20)))
    assert days.sent == []
    days.read(at(1, 12), Warn("heat", 1, False, at(1, 13), at(1, 20)))
    assert len(days.sent) == 1


@pytest.mark.parametrize(("levels", "sent"), [((3, 2, 3), [3]), ((2, 3, 4), [2, 3, 4])])
def test_only_a_higher_level_sends_again(levels: tuple[int, ...], sent: list[int]) -> None:
    days = Days()
    for minute, level in enumerate(levels):
        days.read(at(1, 12, minute), storm(level, at(1, 14), at(1, 20)))
    assert [m.level for _, m in days.sent] == sent


def test_a_split_into_two_and_back_and_a_cancellation_issued_again_say_nothing() -> None:
    days = Days()
    days.read(at(1, 12), storm(3, at(1, 13), at(1, 22)))
    days.read(at(1, 13), storm(3, at(1, 13), at(1, 16)), storm(3, at(1, 18), at(1, 22)))
    days.read(at(1, 14), storm(3, at(1, 13), at(1, 22)))
    assert len(days.sent) == 1
    days.read(at(1, 15))  # the first good read without it
    assert days.cleared == []
    days.read(at(1, 15, 15))
    assert days.cleared == [at(1, 15, 15)]
    days.read(at(1, 16), storm(3, at(1, 16), at(1, 22)))
    assert len(days.sent) == 1


def test_a_read_that_holds_it_again_starts_the_count_anew() -> None:
    days = Days()
    days.read(at(1, 12), storm(3, at(1, 13), at(1, 22)))
    days.read(at(1, 13))
    days.read(at(1, 13, 15), storm(3, at(1, 13), at(1, 22)))
    days.read(at(1, 13, 30))
    days.tick(at(1, 13, 31))  # no good read: not counted
    assert days.cleared == []


def test_five_hot_days_are_one_message() -> None:
    days = Days()
    heat = [Warn("heat", 1, False, at(d, 11), at(d, 19)) for d in range(1, 6)]
    for day in range(1, 6):
        days.read(at(day, 8), *[w for w in heat if w.end > at(day, 8)][:2])
        days.tick(at(day, 19))
    assert len(days.sent) == 1


def test_two_storms_seven_hours_apart_are_two_messages() -> None:
    days = Days()
    days.read(at(1, 8), storm(2, at(1, 10), at(1, 12)), storm(2, at(1, 19), at(1, 21)))
    days.tick(at(1, 13))
    assert [m.start for _, m in days.sent] == [at(1, 10), at(1, 19)]
    # The first one had ended; the second message took its place under the kind's id.
    assert days.cleared == []


def test_six_hours_apart_is_one_event() -> None:
    days = Days()
    days.read(at(1, 8), storm(2, at(1, 10), at(1, 12)), storm(2, at(1, 18), at(1, 21)))
    days.tick(at(1, 13))
    assert len(days.sent) == 1


def test_a_new_level_two_late_at_night_waits_and_is_dropped_when_it_ended() -> None:
    days = Days()
    night = storm(2, at(2, 1), at(2, 5))
    days.read(at(1, 23, 30), night)
    days.tick(at(2, 1, 30))
    assert days.sent == []
    days.tick(at(2, 7))
    assert days.sent == []


def test_a_waiting_warning_that_still_holds_is_sent_in_the_morning() -> None:
    days = Days()
    days.read(at(1, 23, 30), storm(2, at(2, 1), at(2, 12)))
    days.tick(at(2, 6, 59))
    assert days.sent == []
    days.tick(at(2, 7))
    assert len(days.sent) == 1


def test_a_level_three_of_the_evening_is_sent_in_the_afternoon() -> None:
    days = Days()
    days.read(at(1, 2), storm(3, at(1, 20), at(1, 23)))
    days.tick(at(1, 13, 59))
    assert days.sent == []
    days.tick(at(1, 14))
    assert len(days.sent) == 1


def test_from_nine_in_the_evening_what_falls_due_before_seven_is_sent() -> None:
    days = Days()
    days.read(at(1, 20, 59), storm(2, at(2, 12, 59), at(2, 15)))
    assert days.sent == []
    days.tick(at(1, 21))
    assert len(days.sent) == 1


def test_what_falls_due_at_seven_waits() -> None:
    days = Days()
    days.read(at(1, 21, 30), storm(2, at(2, 13), at(2, 15)))
    days.tick(at(2, 0))
    days.tick(at(2, 6, 59))
    assert days.sent == []
    days.tick(at(2, 7))
    assert len(days.sent) == 1


def test_advance_information_waits_for_the_morning_and_only_comes_first() -> None:
    days = Days()
    days.read(at(1, 23), storm(3, at(3, 12), at(3, 20), advance=True))
    assert days.sent == []
    days.tick(at(2, 7))
    assert days.messages() == [(None, at(3, 12), at(3, 20))]
    days.read(at(2, 8), storm(2, at(3, 14), at(3, 20)))
    days.tick(at(3, 8))
    assert [m.level for _, m in days.sent] == [None, 2]
    # After a firm message, advance information says nothing, even of a higher level.
    days.read(
        at(3, 9), storm(2, at(3, 14), at(3, 20)), storm(4, at(3, 15), at(3, 20), advance=True)
    )
    assert len(days.sent) == 2


def test_a_level_that_begins_later_is_said_with_its_start() -> None:
    days = Days()
    days.read(at(1, 12), storm(2, at(1, 14), at(1, 18)), storm(3, at(1, 16), at(1, 20)))
    ((_, message),) = days.sent
    assert (message.level, message.start, message.end, message.from_level) == (
        3,
        at(1, 14),
        at(1, 20),
        at(1, 16),
    )


def test_the_end_follows_the_reads_and_the_event_is_kept_for_the_gap() -> None:
    days = Days()
    days.read(at(1, 12), storm(2, at(1, 13), at(1, 20)))
    days.read(at(1, 14), storm(2, at(1, 13), at(1, 16)))
    days.tick(at(1, 16))
    assert days.cleared == [at(1, 16)]
    (event,) = days.events
    assert (event.sent, event.end, event.shown) == (rank(2), at(1, 16), False)
    days.tick(at(1, 22))
    assert days.events != ()
    days.tick(at(1, 22, 1))
    assert days.events == ()


def test_without_known_warnings_only_the_ends_are_acted_on() -> None:
    event = Event("storm", rank(2), at(1, 13), at(1, 16))
    found = step(None, [event], at(1, 15), ZONE, good_read=False)
    assert (found.send, found.clear) == ((), ())
    found = step(None, [event], at(1, 16), ZONE, good_read=False)
    assert (found.send, found.clear) == ((), ("storm",))


def test_a_newer_message_of_the_kind_keeps_the_older_events_end_from_removing_it() -> None:
    days = Days()
    days.read(at(1, 8), storm(2, at(1, 9), at(1, 11)), storm(3, at(1, 20), at(1, 22)))
    days.tick(at(1, 14))
    assert len(days.sent) == 2
    # The older one has ended; the message shown is the newer one's, which stays.
    assert days.cleared == []
    days.tick(at(1, 22))
    assert days.cleared == [at(1, 22)]


@pytest.mark.parametrize(
    ("day", "month", "due_utc"),
    [
        # The clock goes forward on 31 March 2030 and back on 27 October 2030: six hours
        # before 07:00 are six hours that pass, and the night ends at 07:00 on the wall.
        (31, 3, datetime(2030, 3, 31, 5, 0, tzinfo=UTC)),
        (27, 10, datetime(2030, 10, 27, 6, 0, tzinfo=UTC)),
    ],
)
def test_the_days_of_the_clock_change(day: int, month: int, due_utc: datetime) -> None:
    start = at(day, 9, month=month)
    days = Days()
    days.read(at(day, 0, 30, month=month), storm(2, start, start + timedelta(hours=2)))
    days.tick(due_utc - timedelta(minutes=1))
    assert days.sent == []
    days.tick(due_utc)
    assert len(days.sent) == 1


def test_an_event_reads_back_and_refuses_what_it_did_not_write() -> None:
    event = Event("storm", ADVANCE, at(1, 13), at(1, 16), False, 1)
    assert Event.from_data(event.to_data()) == event
    for key, value in (
        ("kind", "comet"),
        ("sent", 0),
        ("sent", 9),
        ("shown", "yes"),
        ("end", "2030-07-01T10:00:00"),
    ):
        with pytest.raises(ValueError, match="stored event"):
            Event.from_data(event.to_data() | {key: value})
