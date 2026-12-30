"""The list of parcels: one entry each, pairs, and leaving (concept section 19.3, P6 to P8)."""

import re
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from typing import Any

import pytest

from custom_components.cave_parcels.ledger import (
    MAX_KEPT,
    MAX_LISTED,
    Key,
    Line,
    Record,
    apply,
    detailed,
    finish,
    line_id,
    lines,
    make_room,
    note,
    pairs,
    sweep,
    waiting,
)
from custom_components.cave_parcels.parser import Mention, Report

from .messages import ZONE

DAY = date(2026, 4, 13)


def at(day: int, hour: int = 9) -> datetime:
    """A moment ``day`` days after Monday, 13 April 2026."""
    return datetime(2026, 4, 13, hour, tzinfo=ZONE) + timedelta(days=day)


def on(day: int) -> date:
    return DAY + timedelta(days=day)


def report(
    carrier: str = "dhl",
    number: str = "1",
    status: str = "announced",
    sent: datetime | None = None,
    day: int | None = None,
    **more: object,
) -> Report:
    return Report(
        carrier,
        number,
        status,
        sent or at(0),
        day=None if day is None else on(day),
        **more,  # type: ignore[arg-type]
    )


class Book:
    """The records of a test, with the day it is."""

    def __init__(self) -> None:
        self.records: dict[Key, Record] = {}

    def add(self, *reports: Report) -> None:
        for one in reports:
            apply(self.records, one)
            make_room(self.records, one.sent.astimezone(ZONE).date(), 3, ZONE)

    def shown(self, today: int = 0, forget: int = 3) -> list[Line]:
        sweep(self.records, on(today), forget, ZONE)
        return lines(self.records, on(today))


def summary(shown: list[Line]) -> list[tuple[str, str]]:
    return [(line.carrier, line.status) for line in shown]


# --- P6 ----------------------------------------------------------------------------------------


def test_one_parcel_is_one_entry_and_an_older_message_changes_nothing() -> None:
    book = Book()
    book.add(report(sent=at(1), status="out_for_delivery", day=1))
    book.add(report(sent=at(0), status="announced", day=4))
    (line,) = book.shown(1)
    assert (line.status, line.day) == ("out_for_delivery", on(1))


def test_a_new_day_brings_its_own_window_or_none() -> None:
    book = Book()
    book.add(report(day=0, start=time(13), until=time(15)))
    book.add(report(sent=at(0, 10), day=1))
    (line,) = book.shown()
    assert (line.day, line.start, line.until) == (on(1), None, None)


def test_today_after_one_or_two_workdays_leaves_no_last_day() -> None:
    book = Book()
    book.add(report("dpd", day=1, day_latest=on(2)))
    book.add(report("dpd", sent=at(1), status="out_for_delivery", day=1))
    (line,) = book.shown(1)
    assert (line.day, line.day_latest) == (on(1), None)


def test_a_message_without_a_day_keeps_it_and_a_failed_delivery_clears_it() -> None:
    book = Book()
    book.add(report(day=1, start=time(13), until=time(15)))
    book.add(report(sent=at(0, 10)))
    (line,) = book.shown()
    assert (line.day, line.start) == (on(1), time(13))
    book.add(report(sent=at(0, 11), status="not_delivered"))
    (line,) = book.shown()
    assert (line.day, line.start, line.until) == (None, None, None)


def test_a_moved_delivery_clears_the_day() -> None:
    book = Book()
    book.add(report(day=1), report(sent=at(0, 10), moved=True))
    assert book.shown()[0].day is None


def test_a_day_that_passed_is_overdue_without_window() -> None:
    book = Book()
    book.add(report(status="out_for_delivery", day=0, start=time(13), until=time(15)))
    assert book.shown(0)[0].overdue is False
    (line,) = book.shown(1)
    assert (line.overdue, line.start, line.until, line.day) == (True, None, None, on(0))


def unread(book: Book, today: int = 0) -> list[str | None]:
    return [line.unread for line in book.shown(today)]


def unknown(book: Book, hour: int, *numbers: str, carrier: str = "dhl") -> None:
    note(book.records, Mention(carrier, frozenset(numbers or ("1",)), at(0, hour)))


def test_a_message_not_understood_is_said_until_a_later_one_is() -> None:
    book = Book()
    book.add(report(day=0, start=time(9), until=time(12)))
    before = book.shown(0)[0]
    assert before.unread is None
    unknown(book, 11)
    assert book.shown(0)[0] == replace(before, unread="dhl")  # and nothing else
    unknown(book, 9)  # an older one arrives later and takes nothing back
    book.add(report(sent=at(0, 10)))
    assert unread(book) == ["dhl"]
    book.add(report(status="out_for_delivery", sent=at(0, 11)))  # of the same second
    assert unread(book) == [None]


def test_every_listed_parcel_a_message_names_is_marked() -> None:
    book = Book()
    book.add(report(number="1"), report(number="2"), report(number="3"))
    unknown(book, 11, "1", "3", "999")
    marked = {number for (_, number), record in book.records.items() if record.unread}
    assert marked == {"1", "3"}
    assert len(book.records) == 3


def test_what_was_not_understood_counts_only_for_an_open_parcel_and_when_newer() -> None:
    book = Book()
    unknown(book, 9)
    assert not book.records  # nobody knows what it is about
    book.add(report(sent=at(0, 10)))
    unknown(book, 9)
    unknown(book, 11, carrier="hermes")
    assert unread(book) == [None]
    book.add(report(status="delivered", sent=at(0, 12)))
    unknown(book, 13)
    assert unread(book) == [None]
    kept = book.records["dhl", "1"]
    book.records["dhl", "1"] = replace(kept, left=on(0), status="announced")
    unknown(book, 14)
    assert book.records["dhl", "1"].unread is None


def test_after_a_report_dated_ahead_one_not_understood_counts_whatever_its_date() -> None:
    book = Book()
    book.add(report(sent=at(0, 12), ahead=True))
    unknown(book, 10)
    assert unread(book) == ["dhl"]


def test_a_delivery_ends_the_note_also_when_it_is_older() -> None:
    book = Book()
    book.add(report(sent=at(0, 9)))
    unknown(book, 12)
    book.add(report(status="delivered", sent=at(0, 11)))
    assert unread(book) == [None]


def test_amazons_half_is_named_only_when_the_carrier_said_nothing_since() -> None:
    book = Book()
    book.add(report("amazon", "A", sent=at(0, 8)))
    book.add(report("dhl", "1", sent=at(0, 9), amazon=True))
    unknown(book, 10, "A", carrier="amazon")
    assert unread(book) == ["amazon"]
    book.add(report("dhl", "1", sent=at(0, 11), amazon=True))
    assert unread(book) == [None]
    unknown(book, 12)
    unknown(book, 13, "A", carrier="amazon")
    assert unread(book) == ["dhl"]  # of both, the carrier's


def test_a_note_survives_the_store_and_a_list_from_before_it_has_none() -> None:
    book = Book()
    book.add(report())
    unknown(book, 11)
    record = book.records["dhl", "1"]
    stored = record.to_dict()
    assert Record.from_dict(stored) == record
    del stored["unread"]
    assert Record.from_dict(stored) == replace(record, unread=None)


def test_a_parcel_in_a_shop_since_yesterday_is_not_overdue() -> None:
    book = Book()
    book.add(report("hermes", day=0), report("hermes", sent=at(0, 10), status="ready_for_pickup"))
    assert book.shown(1)[0].overdue is False


def test_the_last_day_counts_for_overdue() -> None:
    book = Book()
    book.add(report("dpd", day=1, day_latest=on(2)))
    assert book.shown(2)[0].overdue is False
    assert book.shown(3)[0].overdue is True


# --- P7 ----------------------------------------------------------------------------------------


def amazon(number: str = "A", **more: object) -> Report:
    return report("amazon", number, **more)  # type: ignore[arg-type]


def via_dhl(number: str = "D", **more: object) -> Report:
    return report("dhl", number, amazon=True, **more)  # type: ignore[arg-type]


def test_the_same_parcel_through_dhl_counts_once_and_two_count_twice() -> None:
    book = Book()
    book.add(amazon(day=1), via_dhl(day=1))
    assert summary(book.shown()) == [("dhl", "announced")]
    assert waiting(book.shown()) == 1
    book.add(amazon("B", sent=at(0, 10), day=1), via_dhl("E", sent=at(0, 10), day=1))
    assert waiting(book.shown()) == 2
    assert pairs(book.records) == {("amazon", "A"): ("dhl", "D"), ("amazon", "B"): ("dhl", "E")}


def test_the_pair_shows_the_carrier_and_amazons_window() -> None:
    book = Book()
    book.add(via_dhl(status="out_for_delivery", day=0))
    book.add(amazon(status="announced", day=0, start=time(14), until=time(16)))
    (line,) = book.shown()
    assert (line.carrier, line.status, line.start, line.until) == (
        "dhl",
        "out_for_delivery",
        time(14),
        time(16),
    )


def test_a_parcel_of_another_shop_is_no_pair() -> None:
    book = Book()
    book.add(amazon(day=1), report("dhl", "D", day=1))
    assert waiting(book.shown()) == 2


def test_days_that_contradict_make_no_pair_also_when_that_shows_later() -> None:
    book = Book()
    book.add(amazon(), via_dhl())
    assert waiting(book.shown()) == 1
    book.add(amazon(sent=at(0, 10), day=1), via_dhl(sent=at(0, 10), day=4))
    assert summary(book.shown()) == [("amazon", "announced"), ("dhl", "announced")]


def test_reported_more_than_three_days_apart_is_no_pair() -> None:
    book = Book()
    book.add(amazon(), via_dhl(sent=at(4)))
    assert waiting(book.shown(4)) == 2


def test_a_delivered_half_of_a_wrong_pair_hides_nothing_still_under_way() -> None:
    # Amazon's own delivery is done; DHL's parcel is reported under way after that.
    book = Book()
    book.add(amazon(), via_dhl())
    book.add(amazon(sent=at(0, 12), status="delivered"))
    book.add(via_dhl(sent=at(0, 13), status="out_for_delivery", day=0))
    assert summary(book.shown()) == [("dhl", "out_for_delivery"), ("amazon", "delivered")]
    assert waiting(book.shown()) == 1


def test_only_amazons_half_delivered_shows_the_carriers_status() -> None:
    book = Book()
    book.add(amazon(), via_dhl(status="out_for_delivery", day=0))
    book.add(amazon(sent=at(0, 12), status="delivered"))
    assert summary(book.shown()) == [("dhl", "out_for_delivery")]


def test_a_delivered_amazon_half_and_the_carrier_under_way_leave_the_carrier() -> None:
    book = Book()
    book.add(amazon(), via_dhl(day=1))
    book.add(amazon(sent=at(0, 12), status="delivered"))
    assert summary(book.shown(1)) == [("dhl", "announced")]


def finished_pair(late: bool) -> Book:
    book = Book()
    book.add(amazon(day=0), via_dhl(day=0))
    book.add(via_dhl(sent=at(0, 12), status="delivered"))
    assert summary(book.shown(0)) == [("dhl", "delivered")]
    assert book.shown(1) == []
    if late:
        book.add(amazon(sent=at(1, 8), status="delivered"))
    return book


def test_amazons_half_of_a_finished_pair_does_not_come_back_alone() -> None:
    assert finished_pair(late=False).shown(1) == []
    assert finished_pair(late=False).shown(5) == []


def test_amazons_late_delivered_of_a_finished_pair_shows_nothing() -> None:
    assert finished_pair(late=True).shown(1) == []


# --- P8 ----------------------------------------------------------------------------------------


def test_a_delivered_parcel_is_shown_until_the_end_of_its_messages_day() -> None:
    book = Book()
    book.add(report(status="delivered", sent=at(0, 23)))
    assert summary(book.shown(0)) == [("dhl", "delivered")]
    assert waiting(book.shown(0)) == 0
    assert book.shown(1) == []


def test_an_undelivered_parcel_is_forgotten_after_its_last_day() -> None:
    book = Book()
    book.add(report("dpd", day=1, day_latest=on(2)))
    assert book.shown(5) != []
    assert book.shown(6) == []


def test_forget_after_is_the_files() -> None:
    book = Book()
    book.add(report(day=0))
    assert book.shown(1, forget=1) != []
    assert book.shown(2, forget=1) == []


def test_without_a_day_and_in_a_shop_ten_days_after_the_last_message() -> None:
    for status in ("announced", "ready_for_pickup"):
        book = Book()
        book.add(report(status=status, day=None))
        assert book.shown(10) != []
        assert book.shown(11) == []
    book = Book()
    book.add(report(day=0), report(sent=at(2), status="ready_for_pickup"))
    assert book.shown(12) != []
    assert book.shown(13) == []


def test_a_late_message_does_not_bring_a_delivered_parcel_back() -> None:
    book = Book()
    book.add(report(status="delivered"))
    assert book.shown(1) == []
    book.add(report(sent=at(1), status="out_for_delivery", day=1))
    assert book.shown(1) == []
    book.add(report(sent=at(-1), status="announced", day=1))
    assert book.shown(1) == []


def test_a_newer_message_brings_a_forgotten_parcel_back_but_delivered_does_not() -> None:
    book = Book()
    book.add(report(day=0))
    assert book.shown(4) == []
    book.add(report(sent=at(4), status="delivered"))
    assert book.shown(4) == []
    other = Book()
    other.add(report(day=0))
    assert other.shown(4) == []
    other.add(report(sent=at(4), status="out_for_delivery", day=4))
    assert summary(other.shown(4)) == [("dhl", "out_for_delivery")]


def test_what_left_is_kept_30_days() -> None:
    book = Book()
    book.add(report(status="delivered"))
    book.shown(1)
    book.shown(31)
    assert book.records
    book.shown(32)
    assert book.records == {}


def test_the_order_of_arrival() -> None:
    book = Book()
    book.add(
        report("dhl", "1"),
        report("dpd", "2", day=1),
        report("hermes", "3", day=0, start=time(16), until=time(18)),
        report("ups", "4", day=0, until=time(12)),
        report("dhl", "5", status="delivered"),
        report("hermes", "6", status="ready_for_pickup"),
    )
    assert [line.carrier + line.status[0] for line in book.shown()] == [
        "hermesr",
        "upsa",
        "hermesa",
        "dpda",
        "dhla",
        "dhld",
    ]


def test_a_record_survives_storing() -> None:
    book = Book()
    book.add(report("dpd", day=1, day_latest=on(2), start=time(9), until=time(10), amazon=True))
    (record,) = book.records.values()
    assert Record.from_dict(record.to_dict()) == record


# --- What a later message made wrong, what arrives after a forged date, and the cap ------------


@pytest.mark.parametrize("change", [{"status": "not_delivered"}, {"moved": True}])
def test_amazons_old_day_is_not_taken_once_the_carrier_cleared_it(change: dict[str, Any]) -> None:
    book = Book()
    book.add(amazon(day=0, start=time(14), until=time(16)), via_dhl(day=0))
    book.add(via_dhl(sent=at(0, 11), **change))
    (line,) = book.shown()
    assert (line.day, line.start, line.until) == (None, None, None)
    # A day Amazon names after that counts again.
    book.add(amazon(sent=at(0, 12), day=1, start=time(9), until=time(11)))
    (line,) = book.shown()
    assert (line.day, line.start) == (on(1), time(9))


def test_amazons_older_window_does_not_stand_beside_a_new_day_after_clearing() -> None:
    book = Book()
    book.add(amazon(day=1, start=time(14), until=time(16)), via_dhl(day=0))
    book.add(via_dhl(sent=at(0, 11), status="not_delivered"))
    book.add(via_dhl(sent=at(0, 12), status="announced", day=1))
    (line,) = book.shown()
    assert (line.day, line.start, line.until) == (on(1), None, None)


def test_a_message_that_arrives_after_one_dated_ahead_counts() -> None:
    book = Book()
    book.add(report(status="delivered", sent=at(0, 12), ahead=True))
    book.add(report(sent=at(0, 9), status="out_for_delivery", day=0))
    assert summary(book.shown()) == [("dhl", "out_for_delivery")]
    # And from then on an older message changes nothing again.
    book.add(report(sent=at(0, 8), status="delivered"))
    assert summary(book.shown()) == [("dhl", "out_for_delivery")]


def test_one_dated_ahead_that_left_as_delivered_does_not_hide_a_later_one() -> None:
    book = Book()
    book.add(report(status="delivered", ahead=True))
    assert book.shown(1) == []
    book.add(report(sent=at(1), status="out_for_delivery", day=1))
    assert summary(book.shown(1)) == [("dhl", "out_for_delivery")]


def test_the_amazon_flag_counts_also_from_a_later_message_and_stays() -> None:
    book = Book()
    book.add(amazon(), report("dhl", "D"))
    assert waiting(book.shown()) == 2
    book.add(report("dhl", "D", sent=at(0, 10), amazon=True))
    assert waiting(book.shown()) == 1
    book.add(report("dhl", "D", sent=at(0, 11)))
    assert waiting(book.shown()) == 1


def test_a_pair_dropped_as_overdue_does_not_come_back_as_amazon() -> None:
    book = Book()
    book.add(amazon(), via_dhl(day=0))
    assert summary(book.shown(3)) == [("dhl", "announced")]
    assert book.shown(4) == []


def fill(book: Book, count: int, **more: object) -> None:
    for index in range(count):
        book.add(report(number=f"f{index}", **more))  # type: ignore[arg-type]


def listed(book: Book) -> set[str]:
    return {number for (_, number), record in book.records.items() if record.left is None}


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ({"status": "delivered"}, {"day": -1}),
        ({"day": -1}, {"day": 9}),
        ({"day": 9}, {"day": 8}),
        ({"day": 8}, {}),
        ({}, {"day": 1}),
        ({"status": "ready_for_pickup", "day": 0}, {"day": 1}),
        ({"status": "not_delivered", "day": -1}, {"day": 1}),
        ({"sent": at(0, 1)}, {"sent": at(0, 2)}),
        ({"sent": at(0, 1), "day": 0}, {"sent": at(0, 2), "day": 0}),
    ],
    ids=[
        "delivered",
        "overdue",
        "farthest",
        "far before undated",
        "undated",
        "waiting in a shop",
        "not delivered",
        "oldest undated",
        "oldest",
    ],
)
def test_who_gives_way_first(first: dict[str, Any], second: dict[str, Any]) -> None:
    for order in ((first, "first", second, "second"), (second, "second", first, "first")):
        book = Book()
        fill(book, MAX_LISTED - 1, sent=at(0, 8), day=0)
        book.add(report(number=order[1], **order[0]))  # type: ignore[arg-type]
        book.add(report(number=order[3], **order[2]))  # type: ignore[arg-type]
        assert "second" in listed(book)
        assert "first" not in listed(book)
        assert len(listed(book)) == MAX_LISTED


def test_one_that_gave_way_comes_back_with_its_next_message() -> None:
    book = Book()
    fill(book, MAX_LISTED, day=0)
    book.add(report(number="late", day=9))
    assert ("dhl", "late") not in book.records
    book.add(report(number="late", sent=at(9), status="out_for_delivery", day=9))
    assert "late" in listed(book)


def test_the_kept_ones_are_capped_and_the_youngest_go_first() -> None:
    book = Book()
    book.add(report(number="known", status="delivered"))
    book.shown(1)
    for day in range(1, 8):
        for index in range(MAX_LISTED):
            book.add(report(number=f"{day}-{index}", status="delivered", sent=at(day)))
        book.shown(day + 1)
    kept = [record for record in book.records.values() if record.left is not None]
    assert len(kept) == MAX_KEPT
    assert ("dhl", "known") in book.records


def test_a_record_keeps_what_decides_later() -> None:
    book = Book()
    book.add(report(day=1, ahead=True), report(sent=at(0, 10), status="not_delivered"))
    book.add(report(sent=at(0, 11), day=1, ahead=True))
    (record,) = book.records.values()
    assert (record.ahead, record.listed, record.dated, record.cleared) == (
        True,
        True,
        at(0, 11),
        at(0, 10),
    )
    assert Record.from_dict(record.to_dict()) == record


# --- P12: a parcel marked as done ---------------------------------------------------------------

SECRET = b"a key for the tests alone"


def tick(book: Book, carrier: str = "dhl", number: str = "1", today: int = 0) -> bool:
    named = line_id(SECRET, book.records[(carrier, number)])
    return finish(book.records, on(today), SECRET, named)


@pytest.mark.parametrize("status", ["announced", "ready_for_pickup", "not_delivered"])
def test_a_done_parcel_leaves_at_once_and_no_later_or_older_message_brings_it_back(
    status: str,
) -> None:
    book = Book()
    book.add(report(status=status, day=0), report("hermes", "2", day=1))
    assert tick(book)

    assert summary(book.shown()) == [("hermes", "announced")]
    done = book.records[("dhl", "1")]
    assert (done.status, done.left) == ("delivered", DAY)
    book.add(
        report(sent=at(3), status="ready_for_pickup"),
        report(sent=at(-1), status="announced", day=2),
        report(sent=at(4), status="out_for_delivery", day=4),
    )
    assert summary(book.shown(today=4)) == [("hermes", "announced")]


def test_a_done_parcel_is_kept_for_thirty_days_and_then_forgotten() -> None:
    book = Book()
    book.add(report(day=1))
    assert tick(book)
    sweep(book.records, on(30), 3, ZONE)
    assert ("dhl", "1") in book.records
    sweep(book.records, on(31), 3, ZONE)
    assert book.records == {}


def test_a_done_parcel_whose_message_was_dated_ahead_stays_away_too() -> None:
    book = Book()
    book.add(report(day=1, ahead=True))
    assert tick(book)
    book.add(report(sent=at(1), status="ready_for_pickup"))
    assert book.shown(today=1) == []


@pytest.mark.parametrize("delivered_by", ["carrier", "amazon"])
def test_a_done_pair_takes_both_records(delivered_by: str) -> None:
    book = Book()
    book.add(
        report("amazon", "A", day=1),
        report("dhl", "1", day=1, amazon=True),
        report("dpd", "2", day=1),
    )
    assert summary(book.shown()) == [("dhl", "announced"), ("dpd", "announced")]
    assert tick(book)

    assert summary(book.shown()) == [("dpd", "announced")]
    assert [r.status for r in book.records.values() if r.carrier != "dpd"] == ["delivered"] * 2
    later = ("amazon", "A") if delivered_by == "amazon" else ("dhl", "1")
    book.add(report(*later, sent=at(1), day=2))
    assert summary(book.shown(today=1)) == [("dpd", "announced")]


def test_amazons_half_that_is_shown_alone_takes_the_carriers_record_along() -> None:
    book = Book()
    book.add(report("dhl", "1", day=0, amazon=True), report("amazon", "A", day=0))
    sweep(book.records, on(4), 3, ZONE)  # both forgotten as overdue
    book.add(report("amazon", "A", "ready_for_pickup", sent=at(4)))  # Amazon alone says more
    assert summary(book.shown(today=4)) == [("amazon", "ready_for_pickup")]
    assert tick(book, "amazon", "A", today=4)
    assert book.shown(today=4) == []
    assert {r.status for r in book.records.values()} == {"delivered"}


def test_a_tick_does_not_hide_another_order_by_pairing_anew() -> None:
    book = Book()
    book.add(
        report("dhl", "1", amazon=True, day=0),
        report("dhl", "1", "delivered", sent=at(0, 10), amazon=True),
        report("amazon", "A3", sent=at(1), day=2),  # with the DPD one: DHL's was delivered before
        report("dpd", "2", sent=at(1, 12), amazon=True, day=2),
        report("amazon", "A1", sent=at(1, 10), day=2),
    )
    sweep(book.records, on(1), 3, ZONE)
    assert pairs(book.records) == {("amazon", "A3"): ("dpd", "2")}
    assert summary(book.shown(today=1)) == [("amazon", "announced"), ("dpd", "announced")]
    assert tick(book, "dpd", "2", today=1)
    assert summary(book.shown(today=1)) == [("amazon", "announced")]
    assert pairs(book.records) == {}


def test_a_late_message_about_a_ticked_parcel_does_not_hide_a_new_order() -> None:
    book = Book()
    book.add(report("dhl", "1", amazon=True, day=2))
    assert tick(book)
    book.add(report("amazon", "A", sent=at(1), day=2))
    assert summary(book.shown(today=1)) == [("amazon", "announced")]
    book.add(report("dhl", "1", "delivered", sent=at(1, 12), amazon=True))
    assert summary(book.shown(today=1)) == [("amazon", "announced")]


def test_that_a_person_took_it_off_is_stored_and_an_older_store_reads_as_not() -> None:
    book = Book()
    book.add(report(day=1))
    stored = next(iter(book.records.values())).to_dict()
    del stored["done"]  # as a release before P12 wrote it
    assert Record.from_dict(stored).done is False
    assert tick(book)
    (record,) = book.records.values()
    assert record.done is True
    assert Record.from_dict(record.to_dict()) == record


def test_an_id_that_names_no_line_changes_nothing() -> None:
    book = Book()
    book.add(report(day=1), report("dpd", "2", day=1))
    assert tick(book, "dpd", "2")
    before = dict(book.records)
    for named in (
        line_id(SECRET, book.records[("dpd", "2")]),  # done already
        line_id(b"another start", book.records[("dhl", "1")]),
        "0" * 16,
    ):
        assert not finish(book.records, DAY, SECRET, named)
    assert book.records == before


def test_the_id_is_short_keyed_and_holds_no_number() -> None:
    book = Book()
    book.add(report(number="00340434292135100186"), report("dpd", "00340434292135100186"))
    one, other = book.records.values()
    named = line_id(SECRET, one)
    assert re.fullmatch(r"[0-9a-f]{16}", named)
    assert named != line_id(SECRET, other)  # the carrier counts
    assert named != line_id(b"another start", one)
    assert [line["id"] for line in detailed(book.records, DAY, SECRET)] == [
        line_id(SECRET, r) for r in (one, other)
    ]
    assert one.number not in str(detailed(book.records, DAY, SECRET))
