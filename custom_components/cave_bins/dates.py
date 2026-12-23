"""The dates of the collections, ``cave/.applied/bins-dates.json`` (concept section 21.3).

The file holds bin ids, dates and, in a home with ``form``, the change mark, a random value
that ``cave apply`` makes; nothing else (rule T7). No import of Home Assistant.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Final

VERSION: Final = 1

type Dates = dict[str, tuple[date, ...]]


def dumps(dates: Mapping[str, Sequence[date]]) -> str:
    listed = {
        bin_id: [day.isoformat() for day in days] for bin_id, days in sorted(dates.items()) if days
    }
    return json.dumps({"bins": listed, "version": VERSION}, indent=1, sort_keys=True) + "\n"


def loads(text: str) -> Dates:
    """The dates of a file; raises ValueError for anything else."""
    try:
        data = json.loads(text)
        if data["version"] != VERSION:
            raise ValueError("an unknown version")
        return {
            str(bin_id): tuple(sorted({date.fromisoformat(day) for day in days}))
            for bin_id, days in data["bins"].items()
        }
    except (KeyError, TypeError, AttributeError, RecursionError) as err:
        raise ValueError("not a file of dates") from err


def read_mark(text: str) -> str | None:
    """The change mark of a file, or ``None``; raises ValueError like ``loads``."""
    loads(text)
    mark = json.loads(text).get("mark")
    return mark if isinstance(mark, str) else None


def merge(
    old: Mapping[str, Sequence[date]],
    new: Mapping[str, Sequence[date]],
    today: date,
    first: date,
) -> Dates:
    """A new calendar's dates replace the stored ones from its own ``first`` date on, that of any
    entry, whether it fits a bin or not; those before it, from today on, stay, because it may
    begin only where the old one ends (T5)."""
    merged: Dates = {}
    for bin_id in {*old, *new}:
        kept = {day for day in old.get(bin_id, ()) if today <= day < first}
        if days := sorted(kept | set(new.get(bin_id, ()))):
            merged[bin_id] = tuple(days)
    return merged


def last_date(dates: Mapping[str, Sequence[date]]) -> date | None:
    """The last date of any bin."""
    return max((day for days in dates.values() for day in days), default=None)
