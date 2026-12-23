"""The air conditioner's hours (work package 93, concept section 14.3, C13 and L10).

Pure logic without Home Assistant. A *look* is a moment at which the unit was seen on or not;
what counts is the time from one look to the next when the unit was on at the first.
"""

from __future__ import annotations

from typing import Final

# One interval counts at most this much, so that a clock put forward adds little.
MOST_SECONDS: Final = 30 * 60.0


class Looks:
    """The last look at one unit. Nothing before the first look counts."""

    def __init__(self) -> None:
        """No look yet."""
        self.at: float | None = None
        self.on = False

    def look(self, now: float, on: bool) -> float:
        """Look at the unit at ``now``; the seconds to add to every count of the room. A unit
        that cannot be reached is not on."""
        added = 0.0
        if self.at is not None and self.on:
            added = min(max(now - self.at, 0.0), MOST_SECONDS)
        self.at, self.on = now, on
        return added
