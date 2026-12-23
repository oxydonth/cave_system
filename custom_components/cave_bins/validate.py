"""Validate a bins.yaml, and read the calendar, without a running Home Assistant (concept 21.3).

Usage, with Home Assistant's configuration directory as the working directory::

    python -m custom_components.cave_bins.validate cave/bins.yaml
    python -m custom_components.cave_bins.validate cave/bins.yaml --calendar \
        [--dates cave/.applied/bins-dates.json] < bins.ics.base64
    python -m custom_components.cave_bins.validate cave/bins.yaml --changes \
        cave/.applied/bins.yaml

Without ``--calendar`` the file alone is judged: exit status 0 means it is valid, one line on
standard output says so; 1 means it is not valid or cannot be read, and standard error names
every problem by its field, or a broken YAML file by line and column, never with a value; 2 means
the command was called wrongly.

With ``--changes`` it compares the file with the applied copy before it and prints one line of
JSON: ``form``, whether it has the city's form; ``changed``, whether ``form``, ``ignore`` or a
bin's ``id``, ``match`` or ``seasonal`` differs, or there is no copy that can be read (rule T8).

With ``--calendar`` it reads the calendar, base64 encoded, from standard input and prints one line
of JSON: ``taken``; ``lines``, what to tell the person; and, when taken, ``dates``, the new
content of the dates file, with those of ``--dates`` merged in (rule T5). With ``form`` the
integration merges instead, and the file holds the calendar's own dates (rule T8). Nothing of an
entry but its date and its bin is in it (T7). Exit status 0 also for a calendar that is not
taken.
"""

from __future__ import annotations

import base64
import json
import os
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime, tzinfo
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .dates import Dates, dumps, last_date, loads, merge
from .ics import MAX_BYTES, Calendar, CalendarError, read
from .schema import BinsConfig, ConfigError, load_file

EXIT_VALID = 0
EXIT_INVALID = 1
EXIT_USAGE = 2

USAGE = (
    "Usage: python -m custom_components.cave_bins.validate <bins.yaml> "
    "[--calendar [--dates <bins-dates.json>] | --changes <applied bins.yaml>]\n"
)


def _zone() -> tzinfo:
    """The home's time zone: ``TZ``, which Compose sets."""
    try:
        return ZoneInfo(os.environ["TZ"])
    except KeyError, ValueError, OSError:
        return datetime.now(UTC).astimezone().tzinfo or UTC


def _counts(config: BinsConfig, found: Calendar) -> list[str]:
    lines = ["The calendar holds:"]
    for item in config.bins:
        days = found.dates.get(item.id, ())
        lines.append(
            f"  {item.id}: {len(days)} dates, {days[0]} to {days[-1]}"
            if days
            else f"  {item.id}: no date (seasonal)"
        )
    if found.unknown or found.undated:
        lines.append(
            "Entries that are no reminder, because they fit no bin, recur or lie more than 18 "
            "months ahead:"
        )
        lines.extend(f"  {day}" for day in found.unknown)
        if found.undated:
            lines.append(f"  {found.undated} without a readable date")
    return lines


def _own(found: Calendar, old: Dates) -> Dates:
    """The dates for a home with ``form``, where the integration merges (rule T8): the
    calendar's own, without the passing of a day changing them, so that one calendar is judged
    once. A file that already says the same from the calendar's first date on stays as it is,
    with what it holds before that date."""
    since = {
        bin_id: kept
        for bin_id, days in old.items()
        if (kept := tuple(day for day in days if day >= found.first))
    }
    return old if since == found.dates else found.dates


def take(
    config: BinsConfig, content: bytes, old: Dates, today: date, zone: tzinfo
) -> dict[str, Any]:
    """Judge a calendar against the configuration and the dates before it."""
    try:
        found = read(content, config, today, zone)
    except CalendarError as err:
        return {"taken": False, "lines": [f"The calendar is not taken: {err}."]}
    lines = _counts(config, found)
    before = last_date({item.id: old.get(item.id, ()) for item in config.bins})
    if before is not None and found.last < before:
        lines.append(f"It ends on {found.last}, earlier than the dates before it ({before}).")
    return {
        "taken": True,
        "lines": lines,
        "dates": dumps(
            merge(old, found.dates, today, found.first) if config.form is None else _own(found, old)
        ),
    }


def _asked(config: BinsConfig) -> object:
    """What decides what the city is asked and which entries count."""
    return (
        config.form,
        sorted(config.ignore),
        sorted((item.id, sorted(item.match), item.seasonal) for item in config.bins),
    )


def changes(config: BinsConfig, previous: Path) -> dict[str, bool]:
    try:
        before: BinsConfig | None = load_file(previous)
    except ConfigError:
        before = None
    return {
        "form": config.form is not None,
        "changed": before is None or _asked(before) != _asked(config),
    }


def _old_dates(path: str | None) -> Dates:
    if path is None:
        return {}
    try:
        return loads(Path(path).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}


def _calendar(config: BinsConfig, dates: str | None) -> int:
    try:
        # A larger input is not read beyond what tells that it is too large.
        content = base64.b64decode(sys.stdin.read(2 * MAX_BYTES), validate=False)
        zone = _zone()
        result = take(config, content, _old_dates(dates), datetime.now(zone).date(), zone)
    except Exception as err:  # its words could quote the calendar
        result = {
            "taken": False,
            "lines": [f"The calendar cannot be read ({type(err).__name__})."],
        }
    sys.stdout.write(json.dumps(result) + "\n")
    return EXIT_VALID


def main(argv: Sequence[str]) -> int:
    """Validate the file named in ``argv`` and return the exit status."""
    path_given = argv[:1]
    rest = list(argv[1:])
    calendar = rest[:1] == ["--calendar"]
    if calendar:
        del rest[0]
    dates = rest[1] if calendar and len(rest) == 2 and rest[0] == "--dates" else None
    if dates is not None:
        rest = []
    previous = rest[1] if not calendar and len(rest) == 2 and rest[0] == "--changes" else None
    if previous is not None:
        rest = []
    if not path_given or path_given[0].startswith("-") or rest:
        sys.stderr.write(USAGE)
        return EXIT_USAGE
    path = Path(path_given[0])
    try:
        config = load_file(path)
    except ConfigError as err:
        count = len(err.errors)
        sys.stderr.write(f"{path} is not valid ({count} problem{'s' if count != 1 else ''}):\n")
        for error in err.errors:
            sys.stderr.write(f"{error}\n")
        return EXIT_INVALID
    if calendar:
        return _calendar(config, dates)
    if previous is not None:
        sys.stdout.write(json.dumps(changes(config, Path(previous))) + "\n")
        return EXIT_VALID
    sys.stdout.write(
        f"{path} is valid: version {config.version}, {len(config.bins)} bins, "
        f"message at {config.time:%H:%M}.\n"
    )
    return EXIT_VALID


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
