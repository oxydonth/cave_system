"""From warnings to messages (rules U3 to U6), without Home Assistant."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_dwd.events import (
    ADVANCE,
    Event,
    Message,
    Step,
    lines,
    pending,
    rank,
    step,
)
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
        self.tags: list[str] = []

    def run(self, now: datetime, *, good: bool) -> Step:
        found = step(self.known, self.events, now, ZONE, good_read=good)
        self.events = found.events
        self.sent.extend((now, message) for message in found.send)
        self.cleared.extend(now for _ in found.clear)
        self.tags.extend(found.clear)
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


@pytest.mark.parametrize(("level", "told"), [(2, 1), (3, 2)])
def test_a_split_says_nothing_and_only_a_severe_one_taken_back_is_told_again(
    level: int, told: int
) -> None:
    days = Days()
    days.read(at(1, 12), storm(level, at(1, 13), at(1, 22)))
    days.read(at(1, 13), storm(level, at(1, 13), at(1, 16)), storm(level, at(1, 18), at(1, 22)))
    days.read(at(1, 14), storm(level, at(1, 13), at(1, 22)))
    assert len(days.sent) == 1
    days.read(at(1, 15))  # the first good read without it
    assert days.cleared == []
    days.read(at(1, 15, 15))
    assert days.cleared == [at(1, 15, 15)]
    days.read(at(1, 16), storm(level, at(1, 16), at(1, 22)))
    assert len(days.sent) == told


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


def stored(sent: int, start: datetime, end: datetime, **more: object) -> Event:
    return replace(Event("storm", sent, start, end, start, start, end), **more)


def test_without_known_warnings_only_the_ends_are_acted_on() -> None:
    event = stored(rank(2), at(1, 13), at(1, 16))
    found = step(None, [event], at(1, 15), ZONE, good_read=False)
    assert (found.send, found.clear) == ((), ())
    found = step(None, [event], at(1, 16), ZONE, good_read=False)
    assert (found.send, found.clear) == ((), ("cave_dwd_storm",))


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
    event = stored(ADVANCE, at(1, 13), at(1, 16), slot=7, gone=at(1, 14), missing=1)
    assert Event.from_data(event.to_data()) == event
    for key, value in (
        ("kind", "comet"),
        ("sent", 0),
        ("sent", 9),
        ("unsure", "yes"),
        ("gone", "2030-07-01T10:00:00"),
        ("severe_at", "soon"),
        ("slot", 0),
        ("slot", 11),
        ("told_start", "2030-07-01T10:00:00"),
        ("end", "2030-07-01T10:00:00"),
    ):
        with pytest.raises(ValueError, match=r"stored event|isoformat"):
            Event.from_data(event.to_data() | {key: value})


# --- every told event has its own id (rule U6) ------------------------------------------------


def test_a_later_event_of_a_kind_neither_replaces_nor_removes_the_earlier_one() -> None:
    days = Days()
    days.read(at(1, 12), storm(4, at(1, 13), at(1, 22)), storm(2, at(2, 8), at(2, 10)))
    days.tick(at(1, 21))
    assert [m.tag for _, m in days.sent] == ["cave_dwd_storm", "cave_dwd_storm_2"]
    # The later one is taken back: its message goes, the severe one's stays.
    days.read(at(1, 21, 15), storm(4, at(1, 13), at(1, 22)))
    days.read(at(1, 21, 30), storm(4, at(1, 13), at(1, 22)))
    assert days.tags == ["cave_dwd_storm_2"]
    days.tick(at(1, 22))
    assert days.tags == ["cave_dwd_storm_2", "cave_dwd_storm"]


def events_of(count: int, level: int, *, advance: bool = False) -> list[Warn]:
    """``count`` storms of an hour, seven hours apart, so that each is an event of its own."""
    first = at(1, 13)
    return [
        storm(level, start, start + timedelta(minutes=30), advance=advance)
        for start in (first + timedelta(hours=7 * number) for number in range(count))
    ]


def test_advance_information_comes_one_per_kind_and_step_and_only_five_of_it() -> None:
    days = Days()
    flood = events_of(100, 2, advance=True)
    found = days.read(at(1, 12), *flood)
    assert [(m.start, m.tag) for m in found.send] == [(at(1, 13), "cave_dwd_storm")]
    for minute in range(1, 30):
        days.tick(at(1, 12, minute))
    assert [m.start for _, m in days.sent] == [w.start for w in flood[:5]]
    assert len({m.tag for _, m in days.sent}) == 5
    # What waits is on the dashboard.
    assert len(lines(flood, at(1, 12))) == 100


def test_a_step_sends_five_lesser_messages_at_most_and_the_rest_later() -> None:
    days = Days()
    kinds = ("storm", "thunderstorm", "rain", "ice", "frost", "heat", "snow")
    warnings = [
        Warn(kind, 3 if kind == "snow" else 2, False, at(1, 14), at(1, 20)) for kind in kinds
    ]
    first = days.read(at(1, 12), *warnings)
    # The severe one first, and it does not count.
    assert next(m.kind for m in first.send) == "snow"
    assert len(first.send) == 6
    assert len(days.tick(at(1, 12, 1)).send) == 1


def test_a_severe_one_takes_a_lesser_ones_id_when_all_are_taken() -> None:
    days = Days()
    days.events = tuple(
        stored(rank(2), at(3 + slot, 12), at(3 + slot, 13), slot=slot) for slot in range(1, 6)
    )
    found = days.read(at(1, 12), storm(4, at(1, 13), at(1, 20)))
    (message,) = found.send
    assert message.tag in {
        "cave_dwd_storm",
        "cave_dwd_storm_2",
        "cave_dwd_storm_3",
        "cave_dwd_storm_4",
        "cave_dwd_storm_5",
    }
    assert found.clear == ()
    assert sum(e.shown for e in days.events) == 5
    assert [e.sent for e in days.events if e.shown].count(rank(4)) == 1


def test_a_lesser_one_waits_for_a_free_id_and_a_severe_one_never_takes_a_severe_ones() -> None:
    days = Days()
    days.events = tuple(
        stored(rank(3), at(3 + slot, 12), at(3 + slot, 13), slot=slot) for slot in range(1, 6)
    )
    assert days.read(at(1, 12), storm(2, at(1, 13), at(1, 20))).send == ()
    days.known = [storm(3, at(1, 13), at(1, 20))]
    (message,) = days.tick(at(1, 12, 15)).send
    assert message.tag == "cave_dwd_storm_6"
    assert sum(e.shown for e in days.events) == 6


# --- joined with advance information (rules U3 and U4) ----------------------------------------


@pytest.mark.parametrize("restarts", [False, True])
@pytest.mark.parametrize("end", [12, 14])
@pytest.mark.parametrize("level", [3, 4])
def test_advance_information_joined_to_an_ended_severe_event_is_not_told_as_severe(
    level: int, end: int, restarts: bool
) -> None:
    days = Days()

    def read(now: datetime, *warnings: Warn) -> None:
        if restarts:
            days.events = tuple(Event.from_data(e.to_data()) for e in days.events)
        days.read(now, *warnings)

    today = storm(level, at(1, 11), at(1, 16))
    ahead = storm(level, at(2, 8), at(2, 14), advance=True)
    read(at(1, 9), today, ahead)
    assert [m.level for _, m in days.sent] == [level, None]
    read(at(1, 16, 15), ahead)  # today's has ended and its message is taken away
    assert days.tags == ["cave_dwd_storm"]
    # Lower warnings link the two.
    link = storm(2, at(1, 16, 30), at(2, 9))
    read(at(1, 17), link, ahead)
    # The advance information becomes a firm warning, for no longer than it named.
    firm = storm(level, at(2, 8), at(2, end))
    for now in (at(1, 19), at(1, 21), at(2, 2), at(2, 7)):
        read(now, link, firm)
    # The linking warning, which no message named, and then the firm one; each once.
    assert [m.level for _, m in days.sent[2:]] == [2, level]
    message = days.sent[-1][1]
    assert (message.severe_from, message.end) == (at(2, 8), at(2, end))


# --- a chain of severe periods (rule U4) ------------------------------------------------------


def test_a_further_severe_period_after_the_told_end_is_told_again_under_the_same_id() -> None:
    days = Days()
    first = storm(3, at(1, 12), at(1, 18))
    days.read(at(1, 9), first)
    second = storm(3, at(1, 21), at(2, 3))
    days.read(at(1, 10), first, second)
    assert len(days.sent) == 1  # due six hours before it begins
    days.tick(at(1, 15))
    assert days.messages()[1] == (3, at(1, 12), at(2, 3))
    assert [m.tag for _, m in days.sent] == ["cave_dwd_storm"] * 2
    # What was told covers this: nothing.
    days.read(at(1, 22), second, storm(3, at(1, 23), at(2, 2)))
    days.tick(at(2, 1))
    assert len(days.sent) == 2


def test_it_is_told_again_at_most_once_in_six_hours() -> None:
    days = Days()
    chain = [storm(3, at(1, 10), at(1, 12))]
    days.read(at(1, 9), *chain)
    chain.append(storm(3, at(1, 14), at(1, 20)))
    days.read(at(1, 9, 30), *chain)
    days.tick(at(1, 12, 59))
    assert len(days.sent) == 1
    days.tick(at(1, 13))  # an hour before it begins at the latest
    assert days.messages()[-1] == (3, at(1, 14), at(1, 20))
    chain.append(storm(3, at(2, 1), at(2, 3)))
    days.read(at(1, 18), *chain)
    days.tick(at(1, 18, 59))
    assert len(days.sent) == 2
    days.tick(at(1, 19))  # six hours after the second
    assert len(days.sent) == 3


def test_a_further_period_waits_at_most_until_an_hour_before_it() -> None:
    days = Days()
    first = storm(3, at(1, 10), at(1, 11))
    days.read(at(1, 9), first)
    days.read(at(1, 10, 30), first, storm(3, at(1, 12), at(1, 13)))
    days.tick(at(1, 10, 59))
    assert len(days.sent) == 1
    days.tick(at(1, 11))
    assert [(now, m.end) for now, m in days.sent][1:] == [(at(1, 11), at(1, 13))]


def test_a_higher_level_is_told_at_once_and_a_chain_of_level_two_is_not_told_again() -> None:
    days = Days()
    days.read(at(1, 9), storm(2, at(1, 10), at(1, 12)))
    days.read(at(1, 9, 30), storm(2, at(1, 10), at(1, 12)), storm(2, at(1, 14), at(1, 20)))
    days.tick(at(1, 19))
    assert len(days.sent) == 1
    days.read(at(1, 19, 15), storm(3, at(1, 19, 30), at(1, 21)))
    assert [m.level for _, m in days.sent] == [2, 3]


@pytest.mark.parametrize("minutes", [0, 1])
def test_a_period_that_starts_at_the_named_end_is_a_beginning(minutes: int) -> None:
    days = Days()
    first = storm(3, at(1, 12), at(1, 18))
    days.read(at(1, 12, 30), first)
    second = storm(3, at(1, 18, minutes), at(1, 23))
    days.read(at(1, 13), first, second)
    days.tick(at(1, 16, 59))
    assert len(days.sent) == 1
    # An hour before it begins, not only when it begins.
    days.tick(at(1, 17, minutes))
    assert [(m.start, m.end) for _, m in days.sent][1:] == [(at(1, 12), at(1, 23))]


def test_only_a_good_read_brings_an_events_end_nearer() -> None:
    days = Days()
    days.read(at(1, 9), storm(3, at(1, 12), at(1, 20)))
    # One sensor alone, after a restart: it names a shorter time of the same event.
    days.known = [storm(2, at(1, 10), at(1, 15))]
    days.tick(at(1, 14))
    assert (days.events[0].end, days.cleared) == (at(1, 20), [])
    days.read(at(1, 14, 15), storm(2, at(1, 14), at(1, 16)))
    assert days.events[0].end == at(1, 16)


def test_an_extension_issued_as_a_new_warning_gives_one_further_message() -> None:
    days = Days()
    first = storm(3, at(1, 12), at(1, 14))
    days.read(at(1, 11), first)
    second = storm(3, at(1, 14), at(1, 23))
    now = at(1, 12, 30)
    while now < at(1, 23):
        days.read(now, *(w for w in (first, second) if w.end > now))
        now += timedelta(minutes=15)
    assert days.messages() == [(3, at(1, 12), at(1, 14)), (3, at(1, 12), at(1, 23))]
    assert days.sent[-1][0] <= at(1, 13)


# --- a further severe time is never hidden (rule U4) ------------------------------------------


def covered(days: Days, now: datetime) -> bool:
    """The last message of the storm names ``now``."""
    message = days.sent[-1][1]
    return message.start <= now <= message.end


def test_a_new_severe_period_is_told_when_it_begins_at_the_latest() -> None:
    days = Days()
    first = storm(3, at(1, 13), at(1, 14))
    days.read(at(1, 7), first)
    days.read(at(1, 15), storm(3, at(1, 15, 30), at(1, 22)))
    days.tick(at(1, 15, 30))
    assert len(days.sent) == 2
    assert covered(days, at(1, 15, 30))


def test_advance_information_and_level_two_never_hold_a_severe_one_back() -> None:
    days = Days()
    days.read(at(1, 9), storm(2, at(1, 10), at(1, 14)))
    days.read(at(1, 14, 1), storm(3, at(1, 15), at(1, 20), advance=True))
    days.read(at(1, 14, 30), storm(3, at(1, 15, 30), at(1, 20)))
    assert [m.level for _, m in days.sent] == [2, 3]
    assert covered(days, at(1, 15, 30))


def test_a_higher_level_is_not_held_back() -> None:
    days = Days()
    days.read(at(1, 12), storm(3, at(1, 13), at(1, 17)))
    days.read(at(1, 14), storm(3, at(1, 13), at(1, 17)), storm(4, at(1, 17, 47), at(1, 20)))
    assert [m.level for _, m in days.sent] == [3, 4]
    assert covered(days, at(1, 17, 47))


def test_an_extension_is_told_before_the_told_end_passes() -> None:
    days = Days()
    days.read(at(1, 11), storm(3, at(1, 12), at(1, 14)))
    longer = storm(3, at(1, 12), at(1, 23))
    days.read(at(1, 12, 30), longer)
    hour = at(1, 12, 30)
    while hour < at(1, 23):
        days.tick(hour)
        assert covered(days, hour), hour
        hour += timedelta(minutes=15)
    assert days.messages() == [(3, at(1, 12), at(1, 14)), (3, at(1, 12), at(1, 23))]
    assert days.sent[-1][0] <= at(1, 14)
    assert days.cleared == []


@pytest.mark.parametrize(("lead", "most"), [(1, 25), (8, 5)])
def test_an_end_that_moves_on_every_hour_is_told_a_bounded_number_of_times(
    lead: int, most: int
) -> None:
    """Once in six hours, and else only when the told end is reached: with an end that stays an
    hour ahead that is once an hour."""
    days = Days()
    first = at(1, 0)
    for quarter in range(96):
        now = first + timedelta(minutes=15 * quarter)
        days.read(now, storm(3, first, first + timedelta(hours=quarter // 4 + lead)))
        assert covered(days, now), now
    assert len(days.sent) <= most


def test_an_earlier_time_than_the_message_names_is_told() -> None:
    days = Days()
    days.read(at(1, 9), storm(3, at(1, 15), at(1, 20)))
    days.read(at(1, 10), storm(3, at(1, 10), at(1, 12)), storm(3, at(1, 15), at(1, 20)))
    assert covered(days, at(1, 10))


def test_a_higher_level_later_still_names_the_severe_time_before_it() -> None:
    days = Days()
    days.read(at(1, 12), storm(3, at(1, 13), at(1, 22)))
    days.read(at(1, 14), storm(3, at(1, 13), at(1, 22)), storm(4, at(1, 15), at(1, 16)))
    assert days.messages()[-1] == (4, at(1, 13), at(1, 22))


def test_a_stop_between_sending_and_storing_tells_it_again_under_its_id() -> None:
    days = Days()
    sent = days.read(at(1, 7), storm(3, at(1, 8), at(1, 14)))
    days.events = tuple(Event.from_data(e.to_data()) for e in pending(sent.events, sent.send))
    again = days.tick(at(1, 7, 1))
    assert [m.tag for m in again.send] == [m.tag for m in sent.send]
    assert days.tick(at(1, 7, 2)).send == ()


@pytest.mark.parametrize(
    ("levels", "highest_from"),
    [((2, 3), "severe"), ((3, 4), "highest")],
)
def test_a_level_that_moves_earlier_than_the_message_says_is_told(
    levels: tuple[int, int], highest_from: str
) -> None:
    days = Days()
    low, high = levels
    base = storm(low, at(1, 8), at(1, 20))
    days.read(at(1, 7), base, storm(high, at(1, 14), at(1, 20)))
    days.read(at(1, 8, 30), base, storm(high, at(1, 9), at(1, 20)))
    assert len(days.sent) == 2, highest_from
    message = days.sent[-1][1]
    assert (message.level, message.from_level or message.start) == (high, at(1, 9))


def test_a_severe_level_below_the_highest_that_moves_earlier_is_told() -> None:
    days = Days()
    base = storm(2, at(1, 8), at(1, 20))
    highest = storm(4, at(1, 16), at(1, 20))
    days.read(at(1, 7), base, storm(3, at(1, 14), at(1, 20)), highest)
    days.read(at(1, 8, 30), base, storm(3, at(1, 9), at(1, 20)), highest)
    assert len(days.sent) == 2
    assert days.sent[-1][1].severe_from == at(1, 9)


def test_a_level_four_that_returns_after_a_message_without_it_is_told() -> None:
    days = Days()
    base = storm(3, at(1, 8), at(1, 20))
    days.read(at(1, 7), base, storm(4, at(1, 9), at(1, 12)))
    days.read(at(1, 14), storm(3, at(1, 8), at(1, 23)))
    days.tick(at(1, 20))  # the longer end, without level 4
    assert days.sent[-1][1].level == 3
    days.read(at(1, 20, 15), storm(3, at(1, 8), at(1, 23)), storm(4, at(1, 20), at(1, 22)))
    assert days.sent[-1][1].level == 4


def test_an_earlier_beginning_is_told_an_hour_before_it() -> None:
    days = Days()
    days.read(at(1, 12), storm(3, at(1, 18), at(1, 23)))
    days.read(at(1, 12, 10), storm(3, at(1, 14), at(1, 23)))
    days.tick(at(1, 12, 59))
    assert len(days.sent) == 1
    days.tick(at(1, 13))
    assert days.messages()[-1] == (3, at(1, 14), at(1, 23))


@pytest.mark.parametrize(("start", "due"), [(at(2, 12), at(2, 6)), (at(2, 9), at(2, 3))])
def test_at_night_only_what_begins_within_six_hours_is_told(start: datetime, due: datetime) -> None:
    days = Days()
    first = storm(3, at(1, 20), at(2, 8))
    days.read(at(1, 20), first)
    further = storm(3, start, start + timedelta(hours=2))
    days.read(at(1, 20, 30), first, further)
    days.tick(due - timedelta(minutes=1))
    assert len(days.sent) == 1
    days.tick(due)
    assert len(days.sent) == 2


# --- taken back, and issued again (rule U6) ---------------------------------------------------


def test_a_warning_taken_back_silences_nothing_that_comes_later() -> None:
    days = Days()
    week = storm(3, at(1, 8), at(4, 8))
    days.read(at(1, 7), week)
    days.read(at(1, 12))
    days.read(at(1, 12, 15))
    assert days.tags == ["cave_dwd_storm"]
    days.read(at(3, 12), storm(3, at(3, 13), at(3, 18)))
    assert len(days.sent) == 2


def test_a_warning_without_a_real_end_taken_back_is_forgotten() -> None:
    days = Days()
    days.read(at(1, 7), storm(4, at(1, 8), datetime(2099, 1, 1, tzinfo=UTC)))
    days.read(at(1, 7, 30))
    days.read(at(1, 7, 45))
    days.read(at(20, 7), storm(4, at(20, 8), at(20, 12)))
    assert len(days.sent) == 2
    assert [e.end for e in days.events] == [at(20, 12)]


@pytest.mark.parametrize(
    ("again_at", "start", "due"),
    [
        # An hour after it was taken back.
        (at(1, 12, 30), at(1, 17), at(1, 13, 15)),
        # An hour before it begins at the latest, so at once here.
        (at(1, 12, 30), at(1, 12, 45), at(1, 12, 30)),
        # At once when it has begun.
        (at(1, 12, 30), at(1, 8), at(1, 12, 30)),
    ],
)
def test_a_severe_warning_issued_again_is_told_again(
    again_at: datetime, start: datetime, due: datetime
) -> None:
    days = Days()
    days.read(at(1, 7), storm(3, at(1, 8), at(1, 22)))
    days.read(at(1, 12))
    days.read(at(1, 12, 15))
    days.read(again_at, storm(3, start, at(1, 22)))
    if due > again_at:
        days.tick(due - timedelta(minutes=1))
        assert len(days.sent) == 1
        days.tick(due)
    assert [now for now, _ in days.sent][1:] == [due]


# --- two events that become one (rule U6) -----------------------------------------------------


@pytest.mark.parametrize("levels", [(3, 3), (4, 3), (3, 4)])
def test_joined_events_leave_one_message_that_names_every_severe_time(
    levels: tuple[int, int],
) -> None:
    days = Days()
    first = storm(levels[0], at(1, 21), at(1, 22))
    second = storm(levels[1], at(2, 4, 30), at(2, 6))
    days.read(at(1, 21), first, second)
    assert [m.tag for _, m in days.sent] == ["cave_dwd_storm", "cave_dwd_storm_2"]
    bridge = storm(2, at(1, 21, 30), at(2, 5))
    days.read(at(1, 21, 15), first, bridge, second)
    message = days.sent[-1][1]
    assert days.tags == [t for t in ("cave_dwd_storm", "cave_dwd_storm_2") if t != message.tag]
    assert (message.level, message.start, message.end) == (max(levels), at(1, 21), at(2, 6))
    assert len(days.sent) == 3
    assert [e.slot for e in days.events if e.shown] == [message.slot]


def test_joined_events_without_their_warnings_keep_a_message() -> None:
    days = Days()
    days.read(at(1, 21), storm(3, at(1, 21), at(1, 22)), storm(3, at(2, 4, 30), at(2, 6)))
    days.read(at(1, 21, 15), storm(2, at(1, 21, 30), at(2, 5)))
    message = days.sent[-1][1]
    assert (message.level, message.start, message.end) == (3, at(1, 21), at(2, 6))
    assert [e.slot for e in days.events if e.shown] == [message.slot]
    assert message.tag not in days.tags


# --- the lines (22.6) -------------------------------------------------------------------------


def test_one_line_per_event_with_the_levels_that_matter() -> None:
    warnings = [
        storm(2, at(1, 14), at(1, 16)),
        storm(3, at(1, 17), at(1, 19)),
        storm(2, at(2, 14), at(2, 16)),
        storm(1, at(3, 14), at(3, 16)),
        Warn("heat", 1, False, at(1, 11), at(1, 19)),
        storm(2, at(1, 14), at(1, 18), advance=True),
        storm(4, at(2, 14), at(2, 16), advance=True),
    ]
    found = [(x.kind, x.level, x.advance, x.start, x.end) for x in lines(warnings, at(1, 9))]
    assert found == [
        ("heat", 1, False, at(1, 11), at(1, 19)),
        ("storm", 3, False, at(1, 14), at(1, 19)),
        ("storm", 4, True, at(2, 14), at(2, 16)),
        ("storm", 2, False, at(2, 14), at(2, 16)),
    ]
