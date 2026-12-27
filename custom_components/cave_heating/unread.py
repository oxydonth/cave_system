"""Since when a calendar the heating reads cannot be read (concept section 5.4).

The holiday calendar (``holiday.calendar``) and the calendar of the public holidays
(``days_off.public_holidays``) are read every quarter of an hour. A reading that fails changes
nothing: what was last read goes on counting. After ``UNREAD_TOLD`` without a successful one the
owner is told by one repair notice, ``calendar_unread``, which names each such calendar
(``HeatingRuntime._sync_issues``). Whether an old reading counts is not decided here.

The first failed reading is kept in the state file, so a restart, that of a nightly update too,
does not begin the day anew. It is written once the readings have failed for ``UNREAD_KEPT`` and
when that is over: neither at every reading nor for a calendar that comes and goes. So a restart
before that loses at most as much of the day. The last failed one is not kept: after a start nothing
is told before a reading has failed again.

A calendar that Home Assistant does not have is not counted, neither as failed nor as read: it has
a notice of its own, and at a start it can be missing for a moment.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Final

from .clock_step import ClockStep
from .values import moment

# Longer than a night without internet, or a provider's bad evening.
UNREAD_TOLD: Final = timedelta(days=1)
# From when on the state file keeps it.
UNREAD_KEPT: Final = timedelta(hours=1)
# A stored moment before this year cannot be real; one that lies ahead ``failed`` puts right.
_FIRST_YEAR: Final = 2000


class Unread:
    """The failed readings of one calendar since the last successful one."""

    def __init__(self) -> None:
        """No reading has failed."""
        self.since: datetime | None = None  # the first
        self._last: datetime | None = None  # the last of this run

    def failed(self, now: datetime) -> None:
        """A reading failed. A first one that lies ahead is of a clock that was wrong."""
        if self.since is None or self.since > now:
            self.since = now
        self._last = now

    def works(self) -> None:
        """A reading succeeded, or this calendar is not to be read any more."""
        self.since = self._last = None

    def told(self) -> datetime | None:
        """The first failed reading once the last one came ``UNREAD_TOLD`` after it, else None."""
        since, last = self.since, self._last
        return since if since and last and last - since >= UNREAD_TOLD else None

    def clock_stepped(self, step: ClockStep) -> None:
        """The clock was set back: it is told no later for it, and with the right time."""
        step.starts(self, "since", "_last")

    def stored(self) -> dict[str, str]:
        """For the state file: nothing while the calendar can be read or has failed for less than
        ``UNREAD_KEPT``. What a restart brought back stays before a reading has failed again."""
        since, last = self.since, self._last
        if since is None or (last is not None and last - since < UNREAD_KEPT):
            return {}
        return {"unread_since": since.isoformat()}

    def restore(self, value: object) -> None:
        """What the state file kept; a moment that cannot be read or be real is left out."""
        kept = moment(value)
        self.since = kept if kept is not None and kept.year >= _FIRST_YEAR else None
