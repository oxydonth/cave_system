"""Outdoor temperatures and degree-days (concept sections 15.4 and 15.6, rule K5).

The table: monthly long-term mean air temperatures for Germany, the means of the years 1991 to
2020 of the area means that the Deutscher Wetterdienst publishes as open data, one file per
month: https://opendata.dwd.de/climate_environment/CDC/regional_averages_DE/monthly/air_temperature_mean/
(``regional_averages_tm_01.txt`` to ``_12.txt``, column "Deutschland", files of 2 November 2026,
read on 2 December 2026; each value is the average of the thirty monthly values, rounded to a
tenth of a degree). The owner may replace a month's mean for all years (``means``), or give one
year and month its real mean or DWD's degree-days of a station (``months``).

Degree-days after VDI 3807 as the DWD computes them (room temperature 20 °C, heating limit
15 °C), but from monthly means: a month's days times 20 °C minus its mean when the mean is below
15 °C, and none otherwise. A month entered as degree-days is used as it is. A part of a month
counts the share of the month's degree-days that its days are of the month's days.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from fractions import Fraction
from typing import Final

from .schema import Outdoor

DWD_MEANS_1991_2020: Final[dict[int, Fraction]] = {
    1: Fraction("0.9"),
    2: Fraction("1.5"),
    3: Fraction("4.6"),
    4: Fraction("9.0"),
    5: Fraction("13.1"),
    6: Fraction("16.4"),
    7: Fraction("18.3"),
    8: Fraction("18.0"),
    9: Fraction("13.8"),
    10: Fraction("9.4"),
    11: Fraction("4.8"),
    12: Fraction("1.8"),
}
ROOM_TEMPERATURE: Final = Fraction(20)
HEATING_LIMIT: Final = Fraction(15)


def month_mean(outdoor: Outdoor, year: int, month: int) -> Fraction | None:
    """The mean temperature used for a year and month; ``None`` when degree-days were entered."""
    value = outdoor.months.get((year, month))
    if value is not None:
        return value.mean
    return outdoor.means.get(month, DWD_MEANS_1991_2020[month])


def month_degree_days(outdoor: Outdoor, year: int, month: int) -> Fraction:
    """The degree-days of a whole month."""
    value = outdoor.months.get((year, month))
    if value is not None and value.degree_days is not None:
        return value.degree_days
    mean = month_mean(outdoor, year, month)
    assert mean is not None  # noqa: S101  (only degree-days entries have no mean)
    if mean >= HEATING_LIMIT:
        return Fraction(0)
    return calendar.monthrange(year, month)[1] * (ROOM_TEMPERATURE - mean)


def degree_days(outdoor: Outdoor, start: date, end: date) -> Fraction:
    """The degree-days of the days from ``start`` up to, not including, ``end``."""
    total = Fraction(0)
    day = start
    while day < end:
        days_in_month = calendar.monthrange(day.year, day.month)[1]
        next_month = date(day.year, day.month, days_in_month) + timedelta(days=1)
        until = min(end, next_month)
        share = Fraction((until - day).days, days_in_month)
        total += month_degree_days(outdoor, day.year, day.month) * share
        day = until
    return total


def hourly_temperature(outdoor: Outdoor, year: int, month: int) -> tuple[float, bool]:
    """The outdoor temperature the heating weight uses for every hour of a month (concept
    section 15.7), and whether it is the real value of that year and month.

    The mean the owner entered for the year and month; for a month entered as DWD's degree-days,
    the mean they imply (20 °C minus the degree-days per day, at most the heating limit of
    15 °C); otherwise the table's long-term mean, which is not that month's real value.
    """
    value = outdoor.months.get((year, month))
    if value is not None:
        if value.mean is not None:
            return float(value.mean), True
        assert value.degree_days is not None  # noqa: S101  (a month has one or the other)
        per_day = value.degree_days / calendar.monthrange(year, month)[1]
        return float(min(ROOM_TEMPERATURE - per_day, HEATING_LIMIT)), True
    return float(outdoor.means.get(month, DWD_MEANS_1991_2020[month])), False
