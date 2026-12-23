"""Invented calendars with the traits of the ones seen (work package 81): all-day events, a
blank at the end of a title, an addition after an escaped comma, the notice of the next calendar
on a day that has a collection, and the home's address in every event."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, timedelta

# Invented. A search for any part of it must find nothing the system writes (T7).
STREET = "Zaunkoenigstieg"
TOWN = "Quellbrunn"
ADDRESS = f"{STREET} 47qz9\\, 00000 {TOWN}"
ADDRESS_PARTS = (STREET, TOWN, "47qz9", "00000 ")

CONFIG = """\
version: 1
bins:
  - id: paper
    name: paper
    match: Paper
  - id: organic
    name: organic
    match: Organic bin
  - id: residual
    name: residual waste
    match: Residual waste
  - id: garden
    name: garden waste
    match: [Garden waste, Seasonal bin]
    seasonal: true
ignore:
  - New calendar
"""


def event(day: date | str, title: str, *extra: str) -> list[str]:
    start = day if isinstance(day, str) else f"DTSTART;VALUE=DATE:{day:%Y%m%d}"
    return [
        "BEGIN:VEVENT",
        start,
        f"SUMMARY:{title} ",
        f"LOCATION:{ADDRESS}",
        f"DESCRIPTION:Collection at {ADDRESS}",
        *extra,
        "END:VEVENT",
    ]


def calendar(*events: Iterable[str]) -> bytes:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//invented//EN"]
    for lines_of_one in events:
        lines.extend(lines_of_one)
    lines.append("END:VCALENDAR")
    return ("\r\n".join(lines) + "\r\n").encode()


def rhythm(first: date, step: int, count: int) -> list[date]:
    return [first + timedelta(days=step * index) for index in range(count)]


def plain(days: Mapping[str, Iterable[date]]) -> bytes:
    """A calendar of these titles on these days."""
    return calendar(*(event(day, title) for title, listed in days.items() for day in listed))


def usual(today: date, weeks: int = 40) -> bytes:
    """A calendar of the bins of ``CONFIG`` from ``today`` on, the first paper tomorrow."""
    tomorrow = today + timedelta(days=1)
    return plain(
        {
            "Paper": rhythm(tomorrow, 28, weeks // 4),
            "Organic bin": rhythm(tomorrow, 14, weeks // 2),
            "Residual waste": rhythm(today + timedelta(days=8), 14, weeks // 2),
        }
    )
