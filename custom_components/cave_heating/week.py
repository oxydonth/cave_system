"""A room's week, from its schedule helper, for the dashboard (concept section 5.2, ``week``).

Home Assistant's templates see a schedule helper's state and its ``next_event``, not its week:
the week is in the helper's storage, and only the action ``schedule.get_schedule`` returns it.
So the room's reason sensor reads it with that action and shows it as the attribute ``week``,
which the dashboard's week plan renders (concept section 6). It changes nothing the heating
does: the controller still follows the helper's state.

This module turns the action's answer into the attribute, without Home Assistant imports.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import time
from typing import Any, Final

WEEKDAYS: Final = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)

Week = dict[str, list[str]]


def _clock(value: Any) -> str | None:
    """``HH:MM`` (``HH:MM:SS`` when it has seconds) of a time, ``24:00`` for the end of the day.

    The helper holds a period's end at midnight as ``time.max`` and writes it as ``24:00:00``;
    a time may arrive as a ``time`` or as its text.
    """
    if isinstance(value, time):
        if value == time.max:
            return "24:00"
        hour, minute, second = value.hour, value.minute, value.second
    elif isinstance(value, str):
        parts = value.split(":")
        if not 2 <= len(parts) <= 3 or not all(part.isdigit() for part in parts):
            return None
        hour, minute = int(parts[0]), int(parts[1])
        second = int(parts[2]) if len(parts) == 3 else 0
        if (hour, minute, second) == (24, 0, 0):
            return "24:00"
        if hour > 23 or minute > 59 or second > 59:
            return None
    else:
        return None
    text = f"{hour:02d}:{minute:02d}"
    return f"{text}:{second:02d}" if second else text


def week_from_schedule(answer: Any) -> Week | None:
    """The attribute ``week`` from what ``schedule.get_schedule`` returned for one helper.

    Each weekday, Monday first, lists its periods in the order of their start as
    ``"HH:MM-HH:MM"``; a day without periods is an empty list. An answer that is not a week, or
    a period without a start or an end, gives none: the dashboard then says that the week is not
    known, rather than showing a week that is not the helper's.
    """
    if not isinstance(answer, Mapping):
        return None
    week: Week = {}
    for day in WEEKDAYS:
        periods = answer.get(day) or []
        if not isinstance(periods, list):
            return None
        shown: list[tuple[str, str]] = []
        for period in periods:
            if not isinstance(period, Mapping):
                return None
            start, end = _clock(period.get("from")), _clock(period.get("to"))
            if start is None or end is None:
                return None
            shown.append((start, end))
        week[day] = [f"{start}-{end}" for start, end in sorted(shown)]
    return week
