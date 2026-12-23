"""The heating's month in numbers, rules Y8 to Y15 of work package 84, from an invented book and
invented hourly statistics, each figure worked out by hand."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_heating.book import Book, RoomDay
from custom_components.cave_heating.month import Room, answer
from custom_components.cave_heating.month_days import day_seconds, midnight, ranges

TZ = ZoneInfo("Europe/Berlin")
LIVING = Room("living", "Living room", heated=True, temperature="sensor.t", windows=True)
BED = Room("bed", "Bedroom", heated=True, windows=True)
OUT = "sensor.out"
FULL = 86400


def days(first: str, last: str) -> list[date]:
    start, end = date.fromisoformat(first), date.fromisoformat(last)
    return [start + timedelta(days=n) for n in range((end - start).days + 1)]


def line(heat: int | None = 3600, known: int = FULL, **more: Any) -> RoomDay:
    values: dict[str, Any] = {} if heat is None else {"heat": heat, "heat_known": known}
    return RoomDay(**{**values, **more})


def book_of(entries: Mapping[date, Mapping[str, RoomDay]], run: int | None = None) -> Book:
    book = Book()
    for day, rooms in entries.items():
        book.days[day.isoformat()] = {
            "run": int(day_seconds(day, TZ)) if run is None else run,
            "rooms": {room: one.line() for room, one in rooms.items()},
        }
    return book


def every(first: str, last: str, **rooms: RoomDay) -> dict[date, dict[str, RoomDay]]:
    return {day: dict(rooms) for day in days(first, last)}


def rows(first: str, last: str, mean: float, hours: int | None = None) -> list[dict[str, Any]]:
    """Hourly statistics of every day, ``hours`` of them (all the day has by default)."""
    found = []
    for day in days(first, last):
        start = midnight(day, TZ)
        for hour in range(int(day_seconds(day, TZ) // 3600) if hours is None else hours):
            found.append(
                {
                    "start": (start + timedelta(hours=hour)).timestamp(),
                    "mean": mean,
                    "min": mean - 1,
                    "max": mean + 1,
                }
            )
    return found


def asked(
    book: Book,
    month: str = "2027-02",
    today: date = date(2027, 3, 10),
    rooms: Iterable[Room] = (LIVING,),
    statistics: Mapping[str, Mapping[str, list[dict[str, Any]]]] | None = None,
    groups: tuple[tuple[str, ...], ...] = (),
    outdoor: str | None = OUT,
) -> dict[str, Any]:
    found = {} if statistics is None else statistics
    return answer(
        book,
        ranges(month, today),
        TZ,
        today=today,
        rooms=list(rooms),
        groups=groups,
        outdoor=outdoor,
        statistics={key: found.get(key, {}) for key in ("now", "before", "year")},
    )


def test_heat_demand_of_a_month_against_the_one_before() -> None:
    book = book_of(
        {
            **every("2027-01-01", "2027-01-31", living=line(3600)),
            **every("2027-02-01", "2027-02-28", living=line(7200)),
        }
    )

    total = asked(book)["heat"]["total"]

    assert total["now"] == {"value": 56.0, "days": 28}
    assert total["before"] == {"value": 31.0, "days": 31, "change": 100.0, "why": None}
    assert total["year"] == {"value": None, "days": 0, "change": None, "why": "unknown"}


def test_a_gap_of_ten_days_is_counted_as_missing_and_never_as_off() -> None:
    february = every("2027-02-01", "2027-02-28", living=line(3600))
    for day in days("2027-02-05", "2027-02-14"):
        del february[day]  # the system did not run: the book has no entry
    book = book_of({**every("2027-01-01", "2027-01-31", living=line(3600)), **february})

    found = asked(book)

    total = found["heat"]["total"]
    assert total["now"] == {"value": 18.0, "days": 18}  # not scaled up to 28
    assert found["ranges"]["now"]["days"] == 28
    assert total["before"]["why"] == "gaps"
    assert [bar["hours"] for bar in found["heat"]["days"]][4:14] == [None] * 10
    assert found["heat"]["days"][0]["hours"] == 1.0


def test_a_day_with_too_little_of_a_room_known_counts_for_no_room_total() -> None:
    book = book_of(
        {
            **every("2027-02-01", "2027-02-28", living=line(3600), bed=line(3600)),
            date(2027, 2, 3): {"living": line(3600), "bed": line(3600, known=FULL * 3 // 4 - 1)},
            date(2027, 2, 4): {"living": line(3600)},  # nothing of the bedroom at all
        }
    )

    heat = asked(book, rooms=[LIVING, BED])["heat"]

    assert heat["total"]["now"] == {"value": 52.0, "days": 26}
    assert [room["now"]["days"] for room in heat["rooms"]] == [28, 26]


def test_the_clock_changes_make_a_day_of_23_and_25_hours_count() -> None:
    # 17.25 hours of the 23 hour day are three quarters; 18.75 of the 25 hour day.
    for month, day, short, enough in (
        ("2027-03", date(2027, 3, 28), 62099, 62100),
        ("2027-10", date(2027, 10, 31), 67499, 67500),
    ):
        for known, counted in ((short, 0), (enough, 1)):
            book = book_of({day: {"living": line(3600, known=known)}})
            total = asked(book, month, date(2028, 1, 1))["heat"]["total"]
            assert total["now"]["days"] == counted, (month, known)


def test_the_running_month_stops_at_yesterday_and_the_other_at_the_same_day() -> None:
    book = book_of(every("2027-01-01", "2027-02-15", living=line(3600)))

    total = asked(book, today=date(2027, 2, 16))["heat"]["total"]

    assert (total["now"]["days"], total["before"]["days"]) == (15, 15)
    assert total["before"]["change"] == 0.0


def test_a_room_added_taken_out_and_renamed() -> None:
    book = book_of(
        {
            **every("2027-01-01", "2027-01-31", living=line(3600), gone=line(3600)),
            **every("2027-02-01", "2027-02-14", living=line(3600)),
            **every("2027-02-15", "2027-02-28", living=line(3600), bed=line(3600)),
        }
    )
    book.names = {"living": "Old name", "gone": "Attic", "bed": "Bedroom"}

    heat = asked(book, rooms=[LIVING, BED])["heat"]

    rooms = {room["id"]: room for room in heat["rooms"]}
    assert rooms["living"]["name"] == "Living room"
    assert rooms["gone"]["name"] == "Attic"
    assert rooms["gone"]["now"] == {"value": None, "days": 0}
    assert rooms["bed"]["before"]["value"] is None
    # Before its first day the new room was not expected: every day counts, as the rooms were.
    assert heat["total"]["now"] == {"value": 42.0, "days": 28}
    assert heat["total"]["before"]["value"] == 62.0
    # 42 h of one or two rooms in February against 62 h of two in January: not comparable.
    before = heat["total"]["before"]
    assert (before["change"], before["why"]) == (None, "rooms")


def test_the_first_month_of_all_compares_with_nothing() -> None:
    book = book_of(every("2027-02-01", "2027-02-28", living=line(3600)))

    found = asked(book)

    assert found["first"] == "2027-02"
    assert found["heat"]["total"]["before"]["why"] == "unknown"


def test_weather_means_extremes_and_degree_days() -> None:
    book = book_of(every("2027-01-01", "2027-02-28", living=line()))
    statistics = {
        "now": {
            OUT: rows("2027-02-01", "2027-02-14", 5.0) + rows("2027-02-15", "2027-02-28", 17.0)
        },
        "before": {OUT: rows("2027-01-01", "2027-01-31", 1.0)},
    }

    weather = asked(book, statistics=statistics)["weather"]

    assert weather["mean"]["now"] == {"value": 11.0, "days": 28}
    assert weather["mean"]["before"]["change"] == 10.0  # degrees, not percent
    assert weather["low"]["now"]["value"] == 4.0
    assert weather["high"]["now"]["value"] == 18.0
    assert "change" not in weather["low"]["before"]
    # 14 days of 5 degrees are 15 each; a day of 17 degrees has none (below 15 only).
    assert weather["degree_days"]["now"]["value"] == 210.0
    assert weather["degree_days"]["before"]["value"] == 31 * 19.0
    assert weather["degree_days"]["before"]["change"] == -61.0


def test_a_day_the_system_did_not_run_counts_for_no_temperature() -> None:
    entries = every("2027-02-01", "2027-02-28", living=line())
    book = book_of(entries)
    book.days["2027-02-10"]["run"] = 4 * 3600  # an outage of 20 hours
    del book.days["2027-02-11"]  # and one of a whole day
    # Home Assistant fills both with the value from before the stop: a steady line.
    statistics = {
        "now": {
            OUT: rows("2027-02-01", "2027-02-09", 5.0)
            + rows("2027-02-10", "2027-02-11", 30.0)
            + rows("2027-02-12", "2027-02-28", 5.0)
        }
    }

    found = asked(book, statistics=statistics)

    assert found["weather"]["mean"]["now"] == {"value": 5.0, "days": 26}
    assert found["weather"]["high"]["now"]["value"] == 6.0
    assert found["heat"]["days"][9]["outdoor"] is None
    assert found["before_book"] is False


def test_before_the_book_only_the_statistics_count_and_the_answer_says_so() -> None:
    book = book_of(every("2027-02-01", "2027-02-28", living=line()))
    statistics = {"before": {OUT: rows("2027-01-01", "2027-01-31", 2.0)}}

    found = asked(book, statistics=statistics)

    assert found["weather"]["mean"]["before"]["value"] == 2.0
    assert found["before_book"] is True


def test_a_day_needs_three_quarters_of_its_hours_of_statistics() -> None:
    book = book_of(every("2027-02-01", "2027-02-02", living=line()))
    statistics = {
        "now": {
            OUT: rows("2027-02-01", "2027-02-01", 5.0, hours=18)
            + rows("2027-02-02", "2027-02-02", 9.0, hours=17)
        }
    }

    mean = asked(book, today=date(2027, 2, 3), statistics=statistics)["weather"]["mean"]

    assert mean["now"] == {"value": 5.0, "days": 1}


def test_statistics_that_cannot_be_read_leave_the_heat_demand() -> None:
    book = book_of(every("2027-02-01", "2027-02-28", living=line()))
    found = answer(
        book,
        ranges("2027-02", date(2027, 3, 1)),
        TZ,
        today=date(2027, 3, 1),
        rooms=[LIVING],
        groups=(),
        outdoor=OUT,
        statistics=None,
    )

    assert found["unreadable"] is True
    assert found["weather"] is None
    assert found["heat"]["total"]["now"]["value"] == 28.0


def mould(high: bool, known: int = FULL, alarm: int = 0) -> RoomDay:
    return line(mould_high=3600 if high else 0, mould_known=known, mould_alarm=alarm)


def test_days_with_a_mould_risk_are_those_whose_condition_held() -> None:
    entries = every("2027-02-01", "2027-02-28", living=mould(False))
    entries[date(2027, 2, 2)] = {"living": mould(True)}  # a shower: high, but never for long
    entries[date(2027, 2, 3)] = {"living": mould(True, alarm=1)}
    entries[date(2027, 2, 4)] = {"living": mould(True, known=3600, alarm=1)}  # too little known

    room = asked(book_of(entries))["climate"][0]

    assert room["mould"]["now"] == {"value": 1, "days": 27}


def test_a_room_without_the_guard_has_no_mould_days_rather_than_none() -> None:
    book = book_of(every("2027-02-01", "2027-02-28", living=line()))

    assert asked(book)["climate"][0]["mould"] is None


def opened(contact: int = 0, guess: int = 0, seconds: int | None = None) -> RoomDay:
    return line(
        openings_known=FULL,
        contact=contact,
        guess=guess,
        detection=0,
        contact_open=seconds,
        contact_known=None if seconds is None else FULL,
    )


def test_windows_how_often_from_every_source_and_how_long_only_from_a_contact() -> None:
    book = book_of(
        {
            **every(
                "2027-01-01", "2027-01-31", living=opened(contact=1, seconds=600), bed=opened()
            ),
            **every(
                "2027-02-01",
                "2027-02-28",
                living=opened(contact=2, seconds=1800),
                bed=opened(guess=1),
            ),
        }
    )

    living, bed = asked(book, rooms=[LIVING, BED])["windows"]

    assert (living["names"], living["source"]) == (["Living room"], "contact")
    assert living["openings"]["now"] == {"value": 56, "days": 28}
    assert living["openings"]["before"]["change"] == 100.0
    assert living["open_hours"]["now"]["value"] == 14.0
    assert living["open_hours"]["before"]["change"] == 200.0
    assert (bed["names"], bed["source"], bed["open_hours"]) == (["Bedroom"], "sensor", None)


def test_a_month_with_another_source_is_not_compared() -> None:
    book = book_of(
        {
            **every("2027-01-01", "2027-01-31", living=opened(guess=1)),
            **every("2027-02-01", "2027-02-28", living=opened(contact=1, seconds=60)),
        }
    )

    (living,) = asked(book)["windows"]

    assert living["openings"]["before"]["change"] is None
    assert living["openings"]["before"]["why"] == "source"


def test_a_guess_shared_group_is_one_line_with_all_its_names() -> None:
    book = book_of(every("2027-02-01", "2027-02-28", living=opened(guess=1), bed=opened(guess=0)))

    windows = asked(book, rooms=[LIVING, BED], groups=(("living", "bed"),))["windows"]

    assert [one["names"] for one in windows] == [["Living room", "Bedroom"]]
    assert windows[0]["openings"]["now"] == {"value": 28, "days": 28}


def test_a_room_with_a_contact_stays_on_its_own_line_in_a_group() -> None:
    book = book_of(
        every("2027-02-01", "2027-02-28", living=opened(contact=1, seconds=60), bed=opened(guess=1))
    )

    windows = asked(book, rooms=[LIVING, BED], groups=(("living", "bed"),))["windows"]

    assert [one["names"] for one in windows] == [["Living room"], ["Bedroom"]]


def test_the_temperature_of_each_room_and_nothing_per_day_of_its_windows() -> None:
    book = book_of(every("2027-02-01", "2027-02-28", living=opened(guess=1)))
    statistics = {"now": {"sensor.t": rows("2027-02-01", "2027-02-28", 20.0)}}

    found = asked(book, statistics=statistics)

    assert found["climate"][0]["temperature"]["mean"]["now"] == {"value": 20.0, "days": 28}
    # Presence: per day the answer gives the heat demand and the outdoor temperature only.
    assert {tuple(bar) for bar in found["heat"]["days"]} == {("day", "hours", "outdoor")}
    assert "2027-02-03" not in repr(found["windows"])


def test_the_hours_are_local_days_over_the_clock_change() -> None:
    book = book_of(every("2027-03-01", "2027-03-31", living=line()))
    statistics = {"now": {OUT: rows("2027-03-01", "2027-03-31", 3.0)}}

    found = asked(book, "2027-03", date(2027, 4, 2), statistics=statistics)

    assert found["weather"]["mean"]["now"] == {"value": 3.0, "days": 31}
    assert datetime.fromtimestamp(statistics["now"][OUT][0]["start"], TZ).hour == 0


@pytest.mark.parametrize(
    ("added", "removed"), [("bed", None), (None, "gone")], ids=["added", "taken out"]
)
def test_the_total_of_other_rooms_is_not_compared(added: str | None, removed: str | None) -> None:
    january = {"living": line(3600)}
    february = {"living": line(3600)}
    if added:
        february[added] = line(3600)
    if removed:
        january[removed] = line(3600)
    book = book_of({**every("2027-01-01", "2027-01-31", **january),
                    **every("2027-02-01", "2027-02-28", **february)})  # fmt: skip
    book.names = {}

    heat = asked(book, rooms=[LIVING, BED] if added else [LIVING])["heat"]

    # The room that stayed asked for an hour a day in both months: 0 % per day. The total doubled
    # or halved only because the rooms are others.
    living = next(room for room in heat["rooms"] if room["id"] == "living")
    assert living["before"]["change"] == 0.0
    assert (heat["total"]["before"]["change"], heat["total"]["before"]["why"]) == (None, "rooms")


def test_the_change_of_a_mean_is_that_of_the_two_values_shown() -> None:
    book = book_of(every("2027-01-01", "2027-02-28", living=line()))
    statistics = {
        "now": {OUT: rows("2027-02-01", "2027-02-28", 5.84)},
        "before": {OUT: rows("2027-01-01", "2027-01-31", 2.76)},
    }

    mean = asked(book, statistics=statistics)["weather"]["mean"]

    # Shown are 5.8 and 2.8: the change is 3.0, not the 3.1 of the values before rounding.
    assert (mean["now"]["value"], mean["before"]["value"]) == (5.8, 2.8)
    assert mean["before"]["change"] == 3.0


def test_humidity_is_given_in_whole_percent_with_the_change_of_those() -> None:
    room = Room("living", "Living room", heated=True, humidity="sensor.h")
    book = book_of(every("2027-01-01", "2027-02-28", living=line()))
    statistics = {
        "now": {"sensor.h": rows("2027-02-01", "2027-02-28", 47.6)},
        "before": {"sensor.h": rows("2027-01-01", "2027-01-31", 47.4)},
    }

    (climate,) = asked(book, rooms=[room], statistics=statistics)["climate"]

    mean = climate["humidity"]["mean"]
    assert (mean["now"]["value"], mean["before"]["value"]) == (48, 47)
    assert mean["before"]["change"] == 1


def test_days_with_a_mould_risk_are_numbers_without_a_change() -> None:
    watched = Room("living", "Living room", heated=True, mould=True)
    book = book_of(every("2027-01-01", "2027-02-28", living=line(mould_known=FULL, mould_alarm=1)))

    (climate,) = asked(book, rooms=[watched])["climate"]

    assert climate["mould"]["now"]["value"] == 28
    assert "change" not in climate["mould"]["before"]


@pytest.mark.parametrize(("hours", "counted"), [(19, 1), (18, 0)])
def test_a_day_of_25_hours_needs_three_quarters_of_25(hours: int, counted: int) -> None:
    # 31 October 2027: 25 hours, three quarters are 18.75.
    book = book_of(every("2027-10-01", "2027-10-31", living=line()))
    statistics = {"now": {OUT: rows("2027-10-31", "2027-10-31", 8.0, hours=hours)}}

    found = asked(book, month="2027-10", today=date(2027, 11, 10), statistics=statistics)

    weather = found["weather"]
    assert (0 if weather is None else weather["mean"]["now"]["days"]) == counted


def test_a_room_without_a_sensor_says_its_temperature_is_the_thermostats() -> None:
    bed = Room("bed", "Bedroom", heated=True, temperature="sensor.b", thermostat=True)
    book = book_of(every("2027-02-01", "2027-02-28", living=line(), bed=line()))
    statistics = {"now": {"sensor.b": rows("2027-02-01", "2027-02-28", 18.0)}}

    climate = asked(book, rooms=[LIVING, bed], statistics=statistics)["climate"]

    assert {room["id"]: room["thermostat"] for room in climate}["bed"] is True


def test_openings_the_thermostat_detected_count() -> None:
    book = book_of(every("2027-02-01", "2027-02-28", living=line(openings_known=FULL, detection=2)))

    (living,) = asked(book)["windows"]

    assert living["openings"]["now"] == {"value": 56, "days": 28}


def test_two_months_of_mixed_sources_are_not_compared() -> None:
    both = line(openings_known=FULL, contact=1, guess=1, contact_known=FULL, contact_open=60)
    book = book_of(every("2027-01-01", "2027-02-28", living=both))

    (living,) = asked(book)["windows"]

    assert living["source"] == "mixed"
    before = living["openings"]["before"]
    assert (before["change"], before["why"]) == (None, "source")


def test_a_day_of_a_group_needs_all_its_rooms_known() -> None:
    known, unknown = opened(guess=1), line(openings_known=3600, guess=1)
    book = book_of(
        {
            **every("2027-02-01", "2027-02-20", living=known, bed=known),
            **every("2027-02-21", "2027-02-28", living=known, bed=unknown),
        }
    )

    (group,) = asked(book, rooms=[LIVING, BED], groups=(("living", "bed"),))["windows"]

    assert group["openings"]["now"] == {"value": 40, "days": 20}
