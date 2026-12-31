"""The hours in which an empty home keeps to its schedule (concept section 5.3, "The evening of an
empty home").

Pure logic without Home Assistant. A building's boiler that rests at night leaves no time to warm
rooms that were set back all afternoon when somebody comes home late. In ``heat_while_away`` a room
that is away by presence therefore follows its schedule, as if somebody were home, and is warm
before the boiler rests. Nothing else sees it: the home stays empty for every other feature.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, tzinfo
from typing import Final

from .preheat import DAY_MINUTES, at_minute

LONGEST: Final = timedelta(hours=24)
"""How long before the hours begin an absence may have begun: a longer one is a journey, and heating
an empty home every evening of it would be waste."""


def bounds(hours: tuple[int, int], day: date, zone: tzinfo) -> tuple[datetime, datetime]:
    """The hours on the local ``day``, in UTC."""
    end_day = day + timedelta(days=1) if hours[1] == DAY_MINUTES else day
    return at_minute(day, hours[0], zone), at_minute(end_day, hours[1], zone)


def keeps_schedule(
    hours: tuple[int, int] | None, since: datetime | None, now: datetime, zone: tzinfo
) -> bool:
    """Whether a room that nobody has been home for ``since`` follows its schedule ``now``."""
    if hours is None or since is None:
        return False
    start, end = bounds(hours, now.astimezone(zone).date(), zone)
    return start <= now < end and start - since < LONGEST


def next_change(hours: tuple[int, int] | None, now: datetime, zone: tzinfo) -> datetime | None:
    """When the hours begin or end next."""
    if hours is None:
        return None
    today = now.astimezone(zone).date()
    moments = [*bounds(hours, today, zone), *bounds(hours, today + timedelta(days=1), zone)]
    return min(moment for moment in moments if moment > now)
