"""What a clock that was set back does to the moments kept in memory (work package 113).

Every moment the heating reckons with is one of the wall clock. When that clock is set back while
the heating runs, a moment kept from before lies too far ahead by as much: a refused thermostat is
not tried again for days, an hour of boost lasts for days. ``clock_watch.py`` measures the step and
the controller hands it to every part that keeps moments (``HeatingRuntime.clock_stepped``), which
moves them back by it, so that each is as far off, or as long ago, as before the step.

A clock set forward leaves every moment as it is: nothing then waits longer than it would have.
What a person chose on the calendar (a holiday, a schedule) is no such moment and never moves.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True, slots=True)
class ClockStep:
    """The clock was changed since the last check."""

    now: datetime
    # How far it was set back; zero after a step forward.
    back: timedelta
    # How long ago the last check was: what was kept since then may be of either clock.
    unseen: timedelta

    def end[T: (datetime, datetime | None)](self, moment: T) -> T:
        """A moment something waits for. One that would have been over before the last check was
        set after the step and stays."""
        if moment is None or moment - self.back < self.now - self.unseen:
            return moment
        return moment - self.back

    def due[T: (datetime, datetime | None)](self, moment: T) -> T:
        """An end that may be long over, because what is to happen then is held back or because
        nothing clears it. Nothing tells such a one from an end set after the step, which would
        be over by its old clock too, so it always moves: a moment set since the step comes early
        by it, never late. Where the time until the end is known, ``until`` tells them apart."""
        return moment if moment is None else moment - self.back

    def until[T: (datetime, datetime | None)](self, moment: T, lasts: timedelta) -> T:
        """An end that may be long over, of something that lasts ``lasts``: its beginning tells
        whether it was set after the step, and then it stays. One that began as long ago as the
        step is large, to the minute, is taken for new: it is over late, but never lasts longer
        from now than ``lasts``."""
        return moment if moment is None else self.start(moment - lasts) + lasts

    def start[T: (datetime, datetime | None)](self, moment: T) -> T:
        """A moment since when something counts. One since the last check was kept after the
        step and stays."""
        if moment is None or self.now - self.unseen <= moment <= self.now:
            return moment
        return moment - self.back

    def ends(self, owner: object, *names: str) -> None:
        """``end`` for each of these attributes."""
        for name in names:
            setattr(owner, name, self.end(getattr(owner, name)))

    def dues(self, owner: object, *names: str) -> None:
        """``due`` for each of these attributes."""
        for name in names:
            setattr(owner, name, self.due(getattr(owner, name)))

    def starts(self, owner: object, *names: str) -> None:
        """``start`` for each of these attributes."""
        for name in names:
            setattr(owner, name, self.start(getattr(owner, name)))
