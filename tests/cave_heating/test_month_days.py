"""Rules Y8 to Y11 of work package 84: which days count and when two months may be compared."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_heating.month_days import (
    FEW_DAYS,
    GAPS,
    UNKNOWN,
    ZERO,
    Measure,
    Range,
    day_seconds,
    default_month,
    difference,
    ranges,
)

COMPONENTS = Path(__file__).parents[2] / "custom_components"
BERLIN = ZoneInfo("Europe/Berlin")


def span(found: dict[str, Range], key: str) -> tuple[str, str, int]:
    one = found[key]
    return one.first.isoformat(), one.last.isoformat(), len(one)


def test_the_three_integrations_hold_the_same_rules() -> None:
    mine = (COMPONENTS / "cave_heating" / "month_days.py").read_bytes()
    for other in ("cave_costs", "cave_laundry"):
        assert (COMPONENTS / other / "month_days.py").read_bytes() == mine, other


@pytest.mark.parametrize(
    ("month", "today", "now", "before", "year"),
    [
        # Over: each counts whole, February against January.
        (
            "2027-02",
            date(2027, 3, 10),
            ("2027-02-01", "2027-02-28", 28),
            ("2027-01-01", "2027-01-31", 31),
            ("2026-02-01", "2026-02-28", 28),
        ),
        # Running, on the 2nd: one day, and the others stop at the same day.
        (
            "2027-02",
            date(2027, 2, 2),
            ("2027-02-01", "2027-02-01", 1),
            ("2027-01-01", "2027-01-01", 1),
            ("2026-02-01", "2026-02-01", 1),
        ),
        # Running, on the 31st: thirty days, February stops at its last.
        (
            "2027-03",
            date(2027, 3, 31),
            ("2027-03-01", "2027-03-30", 30),
            ("2027-02-01", "2027-02-28", 28),
            ("2026-03-01", "2026-03-30", 30),
        ),
        # A leap year's February against the year before's.
        (
            "2028-02",
            date(2028, 3, 1),
            ("2028-02-01", "2028-02-29", 29),
            ("2028-01-01", "2028-01-31", 31),
            ("2027-02-01", "2027-02-28", 28),
        ),
        # The turn of the year.
        (
            "2027-01",
            date(2027, 2, 15),
            ("2027-01-01", "2027-01-31", 31),
            ("2026-12-01", "2026-12-31", 31),
            ("2026-01-01", "2026-01-31", 31),
        ),
    ],
)
def test_the_ranges_of_a_month(
    month: str,
    today: date,
    now: tuple[str, str, int],
    before: tuple[str, str, int],
    year: tuple[str, str, int],
) -> None:
    found = ranges(month, today)

    assert (span(found, "now"), span(found, "before"), span(found, "year")) == (now, before, year)


def test_on_the_first_the_running_month_has_no_day_and_the_card_opens_the_one_before() -> None:
    found = ranges("2027-02", date(2027, 2, 1))

    assert [len(found[key]) for key in ("now", "before", "year")] == [0, 0, 0]
    assert found["now"].as_dict() == {"first": None, "last": None, "days": 0}
    assert default_month(date(2027, 2, 1)) == "2027-01"
    assert default_month(date(2027, 1, 1)) == "2026-12"
    assert default_month(date(2027, 2, 2)) == "2027-02"


@pytest.mark.parametrize(
    ("day", "hours"),
    [(date(2027, 3, 28), 23), (date(2027, 10, 31), 25), (date(2027, 6, 15), 24)],
)
def test_a_day_is_as_long_as_the_clocks_make_it(day: date, hours: int) -> None:
    assert day_seconds(day, BERLIN) == hours * 3600


SPANS = ranges("2027-02", date(2027, 3, 10))  # 28 days against 31


def test_amounts_differ_by_their_mean_per_counted_day() -> None:
    # 56 in 28 days against 62 in 31: two a day both times.
    same = difference(Measure(56, 28), Measure(62, 31), SPANS, "before", amount=True)
    # 84 in 28 days is 3 a day against 2: half as much again, although 84 < 93 in sum.
    more = difference(Measure(84, 28), Measure(62, 31), SPANS, "before", amount=True)

    assert same == (0.0, None)
    assert more == (50.0, None)


def test_means_differ_in_their_own_unit() -> None:
    assert difference(Measure(3.5, 28), Measure(1.0, 31), SPANS, "before", amount=False) == (
        2.5,
        None,
    )


@pytest.mark.parametrize(
    ("now", "then", "why"),
    [
        (Measure(None, 0), Measure(1, 31), UNKNOWN),
        (Measure(1, 28), Measure(None, 0), UNKNOWN),
        (Measure(1, 6), Measure(1, 31), FEW_DAYS),
        (Measure(1, 28), Measure(1, 6), FEW_DAYS),
        (Measure(1, 20), Measure(1, 31), GAPS),  # 20 of 28 is less than three quarters
        (Measure(1, 28), Measure(1, 23), GAPS),  # 23 of 31 too
        (Measure(1, 28), Measure(0, 31), ZERO),
    ],
)
def test_why_there_is_no_difference(now: Measure, then: Measure, why: str) -> None:
    assert difference(now, then, SPANS, "before", amount=True) == (None, why)


def test_three_quarters_and_seven_days_are_enough() -> None:
    assert difference(Measure(21, 21), Measure(24, 24), SPANS, "before", amount=True) == (0.0, None)
    short = ranges("2027-02", date(2027, 2, 8))  # seven days counted
    assert difference(Measure(7, 7), Measure(7, 7), short, "before", amount=True) == (0.0, None)
