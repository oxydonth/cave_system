"""The reader of the city's calendar, ``bins.ics`` (concept section 21.2, rules T1, T2 and T5).

It takes nothing of an entry but its date and the bin its title begins with: no title, place or
address leaves this module (T7). Standard library only, and each line is looked at once.
"""

from __future__ import annotations

import re
from codecs import BOM_UTF8
from dataclasses import dataclass
from datetime import UTC, date, datetime, tzinfo
from typing import Final
from zoneinfo import ZoneInfo

from .schema import BinsConfig

MAX_BYTES: Final = 2 * 1024 * 1024
MAX_ENTRIES: Final = 2000
MAX_LINE: Final = 10_000
MONTHS_AHEAD: Final = 18

_DATE: Final = re.compile(r"\d{8}")
_DATE_TIME: Final = re.compile(r"(\d{8})T(\d{6})(Z?)")
_ESCAPE: Final = re.compile(r"\\(.)", re.DOTALL)
_RECURS: Final = frozenset({"RRULE", "RDATE", "RECURRENCE-ID"})


class CalendarError(Exception):
    """The calendar is not taken (T5); the message says which condition failed and quotes
    nothing of the file. ``missing``: it can be read, but lacks dates."""

    def __init__(self, message: str, *, missing: bool = False) -> None:
        super().__init__(message)
        self.missing = missing


@dataclass(frozen=True, slots=True)
class Calendar:
    """What a sound calendar holds: the dates of each bin it has entries of, the dates of the
    entries that fit nothing, and how many of those have no readable date at all."""

    dates: dict[str, tuple[date, ...]]
    unknown: tuple[date, ...]
    first: date
    """The first date of any entry, also of one that is no reminder."""
    undated: int = 0

    @property
    def last(self) -> date:
        return max(days[-1] for days in self.dates.values())


def _lines(content: bytes) -> list[str]:
    """The unfolded lines of a calendar that is complete (T5)."""
    if len(content) > MAX_BYTES:
        raise CalendarError("it is larger than 2 MB")
    # Unfolded before it is decoded: some programs fold by bytes, also inside a character.
    parts: list[list[bytes]] = []
    for raw in content.removeprefix(BOM_UTF8).split(b"\n"):
        line = raw.removesuffix(b"\r")
        if line[:1] in (b" ", b"\t") and parts:
            parts[-1].append(line[1:])
        elif line:
            parts.append([line])
    try:
        joined = [b"".join(of_one).decode("utf-8") for of_one in parts]
    except UnicodeDecodeError:
        raise CalendarError("it is not UTF-8 text") from None
    if any(len(line) > MAX_LINE for line in joined):
        raise CalendarError("it has a line of more than 10,000 characters")
    if not joined or joined[0].strip().upper() != "BEGIN:VCALENDAR":
        raise CalendarError("it is not a calendar file")
    if joined[-1].strip().upper() != "END:VCALENDAR":
        raise CalendarError("it does not end with END:VCALENDAR, so it is cut off")
    return joined


def _split(line: str) -> tuple[str, str, str]:
    """A line's name, parameters and value; a ``:`` inside a quoted parameter is not the
    value's."""
    quoted = False
    for index, char in enumerate(line):
        if char == '"':
            quoted = not quoted
        elif char == ":" and not quoted:
            name, _, params = line[:index].partition(";")
            return name.strip().upper(), params, line[index + 1 :]
    return "", "", ""


def _entries(lines: list[str]) -> list[dict[str, tuple[str, str]]]:
    """The properties of each ``VEVENT``, without those of what lies inside it (an alarm)."""
    entries: list[dict[str, tuple[str, str]]] = []
    open_parts: list[str] = []
    for line in lines:
        name, params, value = _split(line)
        if name == "BEGIN":
            open_parts.append(value.strip().upper())
            if open_parts[-1] == "VEVENT":
                if len(entries) >= MAX_ENTRIES:
                    raise CalendarError("it has more than 2,000 entries")
                entries.append({})
        elif name == "END":
            if not open_parts or open_parts.pop() != value.strip().upper():
                raise CalendarError("a part of it is not closed, so it is cut off or damaged")
        elif open_parts and open_parts[-1] == "VEVENT" and name:
            entries[-1][name] = (params, value)
    if open_parts:
        raise CalendarError("a part of it is not closed, so it is cut off or damaged")
    return entries


def _day(params: str, value: str, zone: tzinfo) -> date | None:
    """The local day an entry starts on (T1), or ``None``. A date is never converted; a time is
    taken to its local day."""
    value = value.strip()
    try:
        if _DATE.fullmatch(value):
            return datetime.strptime(value, "%Y%m%d").date()
        if (found := _DATE_TIME.fullmatch(value)) is None:
            return None
        moment = datetime.strptime(found[1] + found[2], "%Y%m%d%H%M%S")
        if found[3]:
            return moment.replace(tzinfo=UTC).astimezone(zone).date()
        for param in params.split(";"):
            key, _, name = param.partition("=")
            if key.strip().upper() == "TZID":
                return moment.replace(tzinfo=ZoneInfo(name.strip('"'))).astimezone(zone).date()
        return moment.date()
    except ValueError, OverflowError, KeyError, OSError:
        return None


def unescape(value: str) -> str:
    return _ESCAPE.sub(lambda match: " " if match[1] in "nN" else match[1], value)


def begins(title: str, word: str) -> bool:
    """``title`` (case folded) begins with ``word``, followed by the end or no letter (T2)."""
    return title.startswith(word) and not title[len(word) : len(word) + 1].isalpha()


def kind(title: str, config: BinsConfig) -> tuple[str | None, bool]:
    """The bin of an entry's title, and whether it is one to ignore (T2)."""
    folded = unescape(title).strip().casefold()
    if any(begins(folded, word) for word in config.ignore):
        return None, True
    found = [
        (len(word), item.id) for item in config.bins for word in item.match if begins(folded, word)
    ]
    return (max(found)[1] if found else None), False


def _ahead(today: date, months: int) -> date:
    """The day ``months`` after ``today`` (the 28th at the latest)."""
    month = today.month - 1 + months
    return date(today.year + month // 12, month % 12 + 1, min(today.day, 28))


def read(content: bytes, config: BinsConfig, today: date, zone: tzinfo) -> Calendar:
    """Read a calendar. Raises CalendarError when it is not sound (T5)."""
    horizon = _ahead(today, MONTHS_AHEAD)
    dates: dict[str, set[date]] = {}
    unknown: list[date] = []
    undated = 0
    starts: list[date] = []
    for entry in _entries(_lines(content)):
        day = _day(*entry["DTSTART"], zone) if "DTSTART" in entry else None
        if day is not None:
            starts.append(day)
        if entry.get("STATUS", ("", ""))[1].strip().upper() == "CANCELLED":
            continue
        bin_id, ignored = kind(entry.get("SUMMARY", ("", ""))[1], config)
        if ignored:
            continue
        if day is None:
            undated += 1
        elif bin_id is None or _RECURS & entry.keys() or day > horizon:
            unknown.append(day)
        else:
            dates.setdefault(bin_id, set()).add(day)
    missing = [
        item.id
        for item in config.bins
        if not item.seasonal and not any(day >= today for day in dates.get(item.id, ()))
    ]
    if missing:
        raise CalendarError(f"it has no date from today on for: {', '.join(missing)}", missing=True)
    if not any(day >= today for days in dates.values() for day in days):
        raise CalendarError("it has no collection from today on", missing=True)
    return Calendar(
        {bin_id: tuple(sorted(days)) for bin_id, days in dates.items()},
        tuple(sorted(unknown)),
        min(starts),
        undated,
    )
