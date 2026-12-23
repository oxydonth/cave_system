"""Which backups are kept, which may go to make room, and what ``cave backup`` records about it
(concept section 11; rules V8, V9 and V11 of work package 78).

Nothing here deletes or opens an archive: it looks at names and times and answers. The work on
the files is ``commands/_places.py``. ``cave offsite`` keeps its copies by ``kept`` too, and
``cave status`` and ``cave watch`` read the record.

A name here is the stem of an archive, ``<stamp>[-<n>]`` in UTC, followed by any suffix
(``.age`` at the storage outside the home, nothing for the local archives).
"""

from __future__ import annotations

import datetime
import json
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from . import nofollow
from .paths import Paths
from .records import ahead_of_clock, give_to_directory_owner, write_atomic

FUTURE = 3600.0
"""A time stamp in a name this far ahead of the clock is a wrong clock's, not a newer file."""
_GAP = 45 * 86400
"""A newest file this much later than the one before it: nothing is deleted on its account."""
RECENT = 7 * 86400
"""A local archive whose file was written this recently is kept: one fetched from elsewhere is
there when it is to be restored."""
NEVER = 3
"""So many of the newest archives are never deleted to make room."""


def order(name: str) -> tuple[str, int]:
    """The sort key of a name: its time, then its counter."""
    stamp_, _, counter = name.partition(".")[0].partition("-")
    return stamp_, int(counter or 1)


def stamp(name: str) -> float | None:
    """The time in a name, seconds since the epoch."""
    try:
        made = datetime.datetime.strptime(name[:16], "%Y%m%dT%H%M%SZ")
    except ValueError:
        return None
    return made.replace(tzinfo=datetime.UTC).timestamp()


def in_the_future(name: str, now: float) -> bool:
    made = stamp(name)
    return made is None or made > now + FUTURE


def newest_name(names: Iterable[str], now: float) -> str | None:
    """The newest of ``names`` that is not dated ahead of the clock; only where every one is, the
    newest of all."""
    every = list(names)
    past = [name for name in every if not in_the_future(name, now)]
    return max(past or every, key=order, default=None)


def _week(name: str) -> tuple[int, int]:
    """The ISO year and week of a name's day."""
    day = datetime.date(int(name[:4]), int(name[4:6]), int(name[6:8]))
    year, week, _ = day.isocalendar()
    return year, week


def kept(names: Iterable[str], days: int, months: int, now: float, weeks: int = 0) -> set[str]:
    """What the retention keeps: the newest file of each of the last ``days`` days that have one,
    of each of the last ``weeks`` ISO weeks that have one, and of each of the last ``months``
    calendar months that have one, the current ones included. Days, weeks and months are UTC's,
    read from the names.

    Where in doubt, more is kept: a name dated ahead of the clock is kept and counts for no day,
    week or month, and they are counted among the files, not back from the clock, so that a clock
    that is ahead cannot age the files out. Where the newest file is more than 45 days later than
    the one before it (a long pause, or a wrong clock), everything is kept."""
    every = list(names)
    ahead = {name for name in every if in_the_future(name, now)}
    newest_first = sorted(set(every) - ahead, key=order, reverse=True)
    # A name dated ahead does not count here: it would hold off every deletion for good.
    times = [stamp(name) or 0.0 for name in newest_first]
    if len(times) > 1 and times[0] - times[1] > _GAP:
        return set(every)
    result = set(ahead)
    seen_days: set[str] = set()
    seen_weeks: set[tuple[int, int]] = set()
    seen_months: set[str] = set()
    for name in newest_first:
        day, week, month = name[:8], _week(name), name[:6]
        if day not in seen_days:
            if len(seen_days) < days:
                result.add(name)
            seen_days.add(day)
        if week not in seen_weeks:
            if len(seen_weeks) < weeks:
                result.add(name)
            seen_weeks.add(week)
        if month not in seen_months:
            if len(seen_months) < months:
                result.add(name)
            seen_months.add(month)
    return result


# ------------------------------------------------------------------------------ local archives
@dataclass(frozen=True)
class Archive:
    """One local archive: a regular file of the command's own name."""

    name: str
    stem: str
    written: float
    """The file's time."""
    frees: int
    """The bytes that deleting it gives back: 0 for a file with another hard link."""


def dated_ahead(archive: Archive, now: float) -> bool:
    """Whether its name or its file's time says it was made by a clock that was ahead."""
    return in_the_future(archive.stem, now) or ahead_of_clock(archive.written, now)


def keeps(
    archives: Iterable[Archive],
    days: int,
    weeks: int,
    months: int,
    now: float,
    *,
    just: str | None = None,
    good: frozenset[str] = frozenset(),
) -> set[str]:
    """V8: the names of the archives that are kept. In any case: ``just`` (the one just written),
    every file written within the last 7 days and ``good`` (the newest whose databases could all
    be read, and any that could not be read to tell)."""
    every = list(archives)
    stems = kept([a.stem for a in every], days, months, now, weeks)
    return {
        a.name
        for a in every
        if a.stem in stems or a.written > now - RECENT or a.name == just or a.name in good
    }


def never_for_room(
    archives: Iterable[Archive], wanted: set[str], now: float, good: frozenset[str]
) -> list[Archive]:
    """V9: the archives that are not deleted to make room, newest first: the three newest that
    are not dated ahead among those V8 keeps (``wanted``), and ``good``. Where every one is dated
    ahead (a clock that is far behind), the three newest of them."""
    every = sorted(archives, key=lambda a: order(a.stem), reverse=True)
    past = [a for a in every if not dated_ahead(a, now)]
    first = [a for a in (past or every) if a.name in wanted][:NEVER]
    return first + [a for a in every if a.name in good and a not in first]


def room_order(
    archives: Iterable[Archive], wanted: set[str], now: float, good: frozenset[str]
) -> list[Archive]:
    """V9: what may be deleted to make room, in the order in which it goes: what V8 does not keep,
    then what it keeps, then what was written within the last 7 days, what is dated ahead last;
    the oldest first in each."""
    every = list(archives)
    never = {a.name for a in never_for_room(every, wanted, now, good)}

    def key(a: Archive) -> tuple[int, tuple[str, int]]:
        if dated_ahead(a, now):
            rank = 3
        elif a.name not in wanted:
            rank = 0
        else:
            rank = 2 if a.written > now - RECENT else 1
        return rank, order(a.stem)

    return sorted((a for a in every if a.name not in never and a.frees > 0), key=key)


# --------------------------------------------------------------------------------------- record
DIRECTORY = "directory"
COPY = "copy"


@dataclass(frozen=True)
class Known:
    """An archive as it was when it was read: another file under its name is read again."""

    name: str
    size: int
    mtime_ns: int


@dataclass
class Place:
    """What was last known of one place where archives lie."""

    count: int = 0
    room: bool = False
    """Archives that would have been kept were deleted for room in the last backup."""
    needed: int | None = None
    """The bytes the last backup needed here and did not find; ``None``: it fitted."""
    good: Known | None = None
    """The newest archive whose databases could all be read."""
    bad: list[Known] = field(default_factory=list)
    """Archives that are known not to be that, so that they are not read again."""
    held: int | None = None
    """Set while deleting an archive has not been seen to free space: nothing more is deleted
    for room there until this many bytes are free."""
    held_for: str | None = None
    """The archive that was to be deleted when ``held`` was set: while it is still there, nothing
    was deleted and ``held`` means nothing."""


@dataclass
class Record:
    """``CAVE_DATA/.cave/backup.json``: written by ``cave backup``, so that nothing measures the
    state or reads an archive every five minutes."""

    state_size: int | None = None
    database_size: int | None = None
    archive: str | None = None
    """The last archive written, and the state's size when it was."""
    archive_state_size: int | None = None
    places: dict[str, Place] = field(default_factory=dict)


_NAME = re.compile(r"cave-backup-\d{8}T\d{6}Z(?:-\d+)?\.tar\.gz")


def record_path(paths: Paths) -> Path:
    return paths.lock_file.parent / "backup.json"


def _size(value: Any) -> int | None:
    good = isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 2**53
    return value if good else None


def _name(value: Any) -> str | None:
    return value if isinstance(value, str) and _NAME.fullmatch(value) else None


def _known(value: Any) -> Known | None:
    if not isinstance(value, dict):
        return None
    name, size, mtime = _name(value.get("name")), _size(value.get("size")), value.get("mtime_ns")
    if name is None or size is None or not isinstance(mtime, int) or not 0 <= mtime < 2**63:
        return None
    return Known(name, size, mtime)


def read_record(paths: Paths) -> Record | None:
    """The record, or ``None`` when there is none that can be read. It lies in the service user's
    directory: it is read without following a link and every value is checked."""
    try:
        raw = json.loads(nofollow.read_bytes(record_path(paths), paths.data))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(raw, dict):
        return None
    places: dict[str, Place] = {}
    found = raw.get("places")
    for key in (DIRECTORY, COPY):
        value = found.get(key) if isinstance(found, dict) else None
        if not isinstance(value, dict):
            continue
        bad = value.get("bad")
        places[key] = Place(
            _size(value.get("count")) or 0,
            value.get("room") is True,
            _size(value.get("needed")),
            _known(value.get("good")),
            [found for one in bad if (found := _known(one))] if isinstance(bad, list) else [],
            _size(value.get("held")),
            _name(value.get("held_for")),
        )
    return Record(
        _size(raw.get("state_size")),
        _size(raw.get("database_size")),
        _name(raw.get("archive")),
        _size(raw.get("archive_state_size")),
        places,
    )


def write_record(paths: Paths, record: Record) -> None:
    path = record_path(paths)
    write_atomic(path, (json.dumps(asdict(record)) + "\n").encode(), 0o644)
    give_to_directory_owner(path)
