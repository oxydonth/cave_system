"""What is shown and what is due (concept section 21.2, T3 and T6), from dates and clock alone."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_bins import due, schema

from .calendars import CONFIG

ZONE = ZoneInfo("Europe/Berlin")
BINS = schema.load_text(CONFIG)
D = date
FAR = D(2030, 12, 1)


def at(day: date, hour: int = 17, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=ZONE)


def dates(**days: tuple[date, ...]) -> dict[str, tuple[date, ...]]:
    """These dates, and one far ahead, so that nothing runs out."""
    return {**days, "residual": (*days.get("residual", ()), FAR)}


def kinds(found: list[due.Message]) -> list[tuple[str, tuple[str, ...]]]:
    return [(message.kind, message.names) for message in found]


def test_one_message_names_the_bins_of_the_next_day_in_the_files_order() -> None:
    listed = dates(organic=(D(2030, 3, 2),), paper=(D(2030, 3, 2),), other=(D(2030, 3, 2),))
    found = due.due(BINS, listed, at(D(2030, 3, 1)), due.Sent())
    assert kinds(found) == [("collection", ("paper", "organic"))]
    assert found[0].sent == due.Sent(evening=D(2030, 3, 1))


@pytest.mark.parametrize(
    ("hour", "minute", "sent"),
    [(16, 59, False), (17, 0, True), (21, 59, True), (22, 0, False), (0, 0, False)],
)
def test_a_message_goes_out_from_its_time_until_22(hour: int, minute: int, sent: bool) -> None:
    listed = dates(paper=(D(2030, 3, 2),))
    assert bool(due.due(BINS, listed, at(D(2030, 3, 1), hour, minute), due.Sent())) is sent


@pytest.mark.parametrize(
    "evening",
    [D(2030, 3, 30), D(2030, 3, 31), D(2030, 10, 26), D(2030, 10, 27), D(2030, 12, 31)],
)
def test_the_clock_changes_and_the_turn_of_the_year(evening: date) -> None:
    tomorrow = evening + timedelta(days=1)
    listed = {"paper": (tomorrow,), "residual": (D(2031, 12, 1),)}
    assert kinds(due.due(BINS, listed, at(evening), due.Sent())) == [("collection", ("paper",))]
    assert due.due(BINS, listed, at(tomorrow), due.Sent()) == []


def test_an_evening_sent_is_not_sent_again_and_one_ahead_is_dropped() -> None:
    listed = dates(paper=(D(2030, 3, 2),))
    now = at(D(2030, 3, 1))
    assert due.due(BINS, listed, now, due.Sent(evening=D(2030, 3, 1))) == []
    assert due.due(BINS, listed, now, due.Sent(evening=D(2030, 3, 9)))
    assert due.due(BINS, listed, now, due.Sent(evening=D(2030, 2, 28)))


def test_the_dates_running_out_are_said_twice() -> None:
    last = D(2030, 6, 20)
    listed = {"paper": (last,)}
    assert due.due(BINS, listed, at(last - timedelta(days=15)), due.Sent()) == []
    first = due.due(BINS, listed, at(last - timedelta(days=14)), due.Sent())
    assert [(message.kind, message.last) for message in first] == [("running_out", last)]
    sent = first[0].sent
    assert due.due(BINS, listed, at(last - timedelta(days=13)), sent) == []
    eve = due.due(BINS, listed, at(last - timedelta(days=1)), sent)
    assert kinds(eve) == [("collection", ("paper",))]
    again = due.due(BINS, listed, at(last), sent)
    assert [message.kind for message in again] == ["last_day"]
    assert due.due(BINS, listed, at(last), again[0].sent) == []
    assert due.due(BINS, listed, at(last + timedelta(days=1)), again[0].sent) == []


def test_new_dates_are_said_anew_and_first_seen_on_the_last_day_only_once() -> None:
    sent = due.Sent(running_out=D(2030, 6, 20), last_day=D(2030, 6, 20))
    found = due.due(BINS, {"paper": (D(2030, 12, 20),)}, at(D(2030, 12, 10)), sent)
    assert [message.kind for message in found] == ["running_out"]
    found = due.due(BINS, {"paper": (D(2030, 6, 25),)}, at(D(2030, 6, 25)), due.Sent())
    assert [message.kind for message in found] == ["last_day"]
    assert due.due(BINS, {"paper": (D(2030, 6, 25),)}, at(D(2030, 6, 25)), found[0].sent) == []


def test_both_messages_of_one_evening_carry_each_others_marks() -> None:
    last = D(2030, 6, 20)
    found = due.due(BINS, {"paper": (D(2030, 6, 11), last)}, at(D(2030, 6, 10)), due.Sent())
    assert [message.kind for message in found] == ["collection", "running_out"]
    assert found[1].sent == due.Sent(
        evening=D(2030, 6, 10), running_out=last, running_out_on=D(2030, 6, 10)
    )


def test_no_dates_no_message() -> None:
    assert due.due(BINS, {}, at(D(2030, 3, 1)), due.Sent()) == []
    assert due.due(BINS, {"other": (D(2030, 3, 2),)}, at(D(2030, 3, 1)), due.Sent()) == []


def test_every_bin_has_its_next_date_behind_many_of_others() -> None:
    today = D(2030, 3, 1)
    listed = {
        "paper": tuple(today + timedelta(days=n) for n in range(12)),
        "organic": (D(2030, 2, 1), D(2030, 8, 1)),
    }
    assert [(item.id, item.date) for item in due.next_dates(BINS, listed, today)] == [
        ("paper", today),
        ("organic", D(2030, 8, 1)),
        ("residual", None),
        ("garden", None),
    ]


def test_what_was_stored_for_an_evening_ahead_is_dropped() -> None:
    today, later, last = D(2030, 3, 1), D(2030, 3, 9), D(2030, 3, 12)
    ahead = due.Sent(later, last, last, later, later)
    assert due.drop_ahead(ahead, today) == due.Sent()
    kept = due.Sent(today, last, last, today, D(2030, 2, 1))
    assert due.drop_ahead(kept, today) == kept
    # So a warning stored by a wrong clock does not use up the real one.
    found = due.due(
        BINS, {"paper": (last,)}, at(today), due.Sent(running_out=last, running_out_on=later)
    )
    assert [message.kind for message in found] == ["running_out"]
