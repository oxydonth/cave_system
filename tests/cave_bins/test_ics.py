"""The reader of the calendar (concept section 21.2, T1, T2, T5), with invented calendars."""

from __future__ import annotations

from datetime import UTC, date, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from cave_ops.commands.demo import demo_calendar
from custom_components.cave_bins import ics, schema
from custom_components.cave_bins.dates import dumps, last_date, loads, merge

from . import calendars as c

ZONE = ZoneInfo("Europe/Berlin")
TODAY = date(2030, 3, 1)
CONFIG = schema.load_text(c.CONFIG)
D = date


def read(content: bytes, config: schema.BinsConfig = CONFIG, today: date = TODAY) -> ics.Calendar:
    return ics.read(content, config, today, ZONE)


def with_all(*events: list[str]) -> bytes:
    """The events, beside one later date of every bin that has to have one."""
    return c.calendar(
        c.event(D(2030, 6, 1), "Paper"),
        c.event(D(2030, 6, 2), "Organic bin"),
        c.event(D(2030, 6, 3), "Residual waste"),
        *events,
    )


def test_a_calendar_with_all_the_traits_gives_exactly_its_collections() -> None:
    content = c.calendar(
        c.event(D(2030, 3, 4), "Paper"),
        c.event(D(2030, 3, 5), "Organic bin\\, first collection of the seasonal bin"),
        c.event(D(2030, 3, 18), "Paper"),
        c.event(D(2030, 3, 18), "New calendar is out"),
        c.event(D(2030, 4, 1), "Residual waste"),
        c.event(D(2030, 4, 2), "Seasonal bin"),
    )
    found = read(content)
    assert found.dates == {
        "paper": (D(2030, 3, 4), D(2030, 3, 18)),
        "organic": (D(2030, 3, 5),),
        "residual": (D(2030, 4, 1),),
        "garden": (D(2030, 4, 2),),
    }
    assert (found.unknown, found.undated) == ((), 0)
    assert (found.first, found.last) == (D(2030, 3, 4), D(2030, 4, 2))


def test_a_folded_line_crlf_and_escapes_are_read() -> None:
    config = schema.load_text(
        'version: 1\nbins:\n  - {id: a, name: a, match: "Tonne, grün; groß"}\n'
    )
    content = c.calendar(c.event(D(2030, 3, 4), "Tonne\\, gr\r\n ün\\; gro\r\n\tß"))
    assert read(content, config).dates == {"a": (D(2030, 3, 4),)}
    assert read(content.replace(b"\r\n", b"\n"), config).dates == {"a": (D(2030, 3, 4),)}
    assert read(b"\xef\xbb\xbf" + content, config).dates == {"a": (D(2030, 3, 4),)}


@pytest.mark.parametrize(
    ("title", "bin_id"),
    [
        ("paper", "p"),
        ("PAPER ", "p"),
        ("Paper (blue)", "p"),
        ("Paper 2", "p"),
        ("Paper bank", "bank"),
        ("Paper banking", "p"),
        ("Paperchase", None),
        ("Paperü", None),
        ("The paper", None),
        ("", None),
    ],
)
def test_the_kind_is_the_beginning_of_the_title(title: str, bin_id: str | None) -> None:
    config = schema.load_text(
        "version: 1\nbins:\n  - {id: p, name: p, match: Paper}\n"
        "  - {id: bank, name: b, match: Paper bank}\n"
    )
    assert ics.kind(title, config) == (bin_id, False)


def test_ignore_wins_over_match() -> None:
    config = schema.load_text(
        "version: 1\nbins:\n  - {id: p, name: p, match: Paper bank}\nignore: [Paper]\n"
    )
    assert ics.kind("Paper bank", config) == (None, True)


def test_two_entries_of_one_bin_on_one_day_are_one() -> None:
    twice = [c.event(D(2030, 4, 2), title) for title in ("Seasonal bin", "Garden waste")]
    found = read(with_all(*twice))
    assert found.dates["garden"] == (D(2030, 4, 2),)


@pytest.mark.parametrize(
    ("start", "day"),
    [
        ("DTSTART;VALUE=DATE:20300331", D(2030, 3, 31)),
        ("DTSTART:20300404T235900", D(2030, 4, 4)),
        # In Berlin's summer time this is the next day.
        ("DTSTART:20300404T233000Z", D(2030, 4, 5)),
        ("DTSTART:20300101T000000Z", D(2030, 1, 1)),
        ('DTSTART;TZID="America/New_York":20300404T200000', D(2030, 4, 5)),
    ],
)
def test_a_time_counts_on_its_local_day_and_a_date_is_never_converted(
    start: str, day: date
) -> None:
    assert read(with_all(c.event(start, "Seasonal bin")), today=D(2030, 1, 1)).dates["garden"] == (
        day,
    )


def test_an_entry_that_is_not_taken_is_unknown() -> None:
    found = read(
        with_all(
            c.event(D(2030, 4, 1), "Paper", "RRULE:FREQ=WEEKLY"),
            c.event(D(2099, 4, 1), "Paper"),
            c.event(D(2030, 4, 3), "Christmas trees"),
            c.event("DTSTART:soon", "Paper"),
            c.event("UID:nothing", "Paper"),
            c.event(D(2030, 4, 4), "Paper", "STATUS:CANCELLED"),
        )
    )
    assert found.unknown == (D(2030, 4, 1), D(2030, 4, 3), D(2099, 4, 1))
    assert found.undated == 2
    assert found.dates["paper"] == (D(2030, 6, 1),)
    assert found.last == D(2030, 6, 3)


def test_what_lies_inside_an_entry_is_not_read_as_its_own() -> None:
    alarm = ["BEGIN:VALARM", "SUMMARY:Residual waste", "TRIGGER:-PT12H", "END:VALARM"]
    found = read(with_all(c.event(D(2030, 4, 5), "Seasonal bin", *alarm)))
    assert found.dates["garden"] == (D(2030, 4, 5),)
    assert D(2030, 4, 5) not in found.dates["residual"]


GOOD = c.usual(TODAY)


@pytest.mark.parametrize(
    ("content", "said"),
    [
        (b"", "not a calendar"),
        (b"<!DOCTYPE html>\n<html><body>Error</body></html>\n", "not a calendar"),
        (GOOD[: len(GOOD) // 2], "cut off"),
        (GOOD + b"<!-- an error page -->\r\n", "does not end with END:VCALENDAR"),
        (GOOD.replace(b"END:VEVENT\r\nEND:VCALENDAR", b"END:VCALENDAR"), "not closed"),
        (GOOD.replace(b"VERSION:2.0", b"VERSION:\xff\xfe"), "not UTF-8"),
        (GOOD.replace(b"VERSION:2.0", b"X:" + b"a" * ics.MAX_LINE), "10,000 characters"),
        (GOOD.replace(b"VERSION:2.0", b"X:a" + b"\r\n " * 1 + b"b" * ics.MAX_LINE), "10,000"),
        (GOOD + b"\r\n" * ics.MAX_BYTES, "2 MB"),
        (c.calendar(*(c.event(D(2030, 4, 1), "Paper") for _ in range(2001))), "2,000 entries"),
        (c.plain({"Paper": [D(2030, 4, 1)], "Organic bin": [D(2030, 4, 2)]}), "for: residual"),
        (c.usual(date(2029, 1, 1)), "for: paper, organic, residual"),
        (c.calendar(), "for: paper, organic, residual"),
    ],
)
def test_only_a_sound_calendar_is_taken(content: bytes, said: str) -> None:
    with pytest.raises(ics.CalendarError, match=said) as caught:
        read(content)
    for part in c.ADDRESS_PARTS:
        assert part not in str(caught.value)


def test_the_limits_themselves_are_taken() -> None:
    days = c.rhythm(D(2030, 4, 1), 0, 2000 - 3)
    content = with_all(*(c.event(day, "Paper") for day in days))
    content = content.replace(b"VERSION:2.0", b"X:" + b"a" * (ics.MAX_LINE - 2))
    content = content + b"\r\n" * ((ics.MAX_BYTES - len(content)) // 2)
    assert len(content) <= ics.MAX_BYTES
    assert read(content).dates["paper"]


def test_only_seasonal_bins_still_need_a_collection_from_today_on() -> None:
    config = schema.load_text("version: 1\nbins:\n  - {id: g, name: g, match: G, seasonal: true}\n")
    with pytest.raises(ics.CalendarError, match="no collection"):
        read(c.plain({"G": [D(2029, 4, 1)]}), config)


def test_the_dates_before_the_new_calendar_stay_from_today_on() -> None:
    old = {"paper": (D(2030, 2, 1), D(2030, 3, 4), D(2030, 3, 30)), "gone": (D(2030, 3, 5),)}
    new = {"paper": (D(2030, 3, 20), D(2030, 4, 20))}
    assert merge(old, new, TODAY, D(2030, 3, 20)) == {
        "paper": (D(2030, 3, 4), D(2030, 3, 20), D(2030, 4, 20)),
        "gone": (D(2030, 3, 5),),
    }
    # The same calendar again changes nothing.
    once = merge(old, new, TODAY, D(2030, 3, 20))
    assert merge(once, new, TODAY, D(2030, 3, 20)) == once
    # An entry before the first of a bin drops what was stored from its date on.
    assert merge(old, new, TODAY, D(2030, 3, 4))["paper"] == (D(2030, 3, 20), D(2030, 4, 20))


def test_the_dates_file_holds_bin_ids_and_dates_only() -> None:
    dates = {"paper": (D(2030, 3, 4),), "empty": ()}
    assert loads(dumps(dates)) == {"paper": (D(2030, 3, 4),)}
    assert last_date(dates) == D(2030, 3, 4)
    assert last_date({}) is None
    for broken in ("", "[]", '{"version": 2, "bins": {}}', '{"version": 1, "bins": []}', "{"):
        with pytest.raises(ValueError, match=r".*"):
            loads(broken)


@pytest.mark.parametrize(
    "first", [("Christmas trees",), ("New calendar is out",), ("Paper", "STATUS:CANCELLED")]
)
def test_the_first_date_is_that_of_any_entry(first: tuple[str, ...]) -> None:
    found = read(with_all(c.event(D(2030, 3, 2), *first)))
    assert found.first == D(2030, 3, 2)


def test_a_line_folded_inside_a_character_is_read() -> None:
    content = with_all(c.event(D(2030, 4, 1), "Paper", "LOCATION:Stra\u00dfe"))
    folded = content.replace("\u00df".encode(), b"\xc3\r\n \x9f")
    assert folded != content
    assert D(2030, 4, 1) in read(folded).dates["paper"]


def test_18_months_ahead_is_taken_and_a_day_more_is_not() -> None:
    found = read(
        with_all(c.event(D(2031, 9, 1), "Paper"), c.event(D(2031, 9, 2), "Paper")),
    )
    assert found.last == D(2031, 9, 1)
    assert found.unknown == (D(2031, 9, 2),)


@pytest.mark.parametrize("today", [D(2030, 1, 31), D(2030, 12, 25)])
def test_the_demos_calendar_is_taken_with_two_bins_tomorrow(today: date) -> None:
    config = schema.load_file(Path(__file__).parents[2] / "sim" / "demo" / "bins.yaml")
    found = ics.read(demo_calendar(today), config, today, UTC)
    tomorrow = today + timedelta(days=1)
    assert [item.id for item in config.bins if tomorrow in found.dates[item.id]] == [
        "paper",
        "organic",
    ]
    assert found.unknown == ()
    assert found.last > today + timedelta(days=250)
