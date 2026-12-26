"""On our way: rules Z1 to Z9 of concept section 5.20.

Pure logic without Home Assistant, as ``holiday.py``: every function takes the time as an
argument, so the tests drive simulated time, clock jumps included. Somebody who is coming home
presses ``switch.cave_on_our_way``, and until they are there, or for ``LIMIT`` at most, the
controller gives every room that follows away row 4c of the decision table (section 5.3), the
warm-up of a holiday's return. The feature in ``builtin_features.py`` tells :class:`OnOurWay` at
each evaluation whether an entity of ``presence`` itself says that somebody is home.

It never changes the home mode, the occupancy or a holiday while it runs (Z4), so nothing else
takes the home for occupied. What an arrival ends, the feature does (Z5).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Final

from .logic import restored_end

# Z6: the longest it heats an empty home, the same for everybody: as long as a change made by hand
# may last (``override_max``), and longer than most journeys begun with a press.
LIMIT: Final = timedelta(hours=6)


class End(Enum):
    """How a run ended by itself."""

    ARRIVED = "arrived"  # Z5: somebody came home, or is home when the time is up
    TIME_UP = "time_up"  # Z6: nobody came; everything is as before


@dataclass(frozen=True, slots=True)
class Finished:
    """What a run that ended leaves to do."""

    end: End
    holiday: bool  # a holiday was in effect at the press, which an arrival ends


@dataclass(slots=True)
class Run:
    """One press, until it ends."""

    until: datetime
    # Whether a holiday was in effect at the press: only that one ends with the arrival (Z5).
    holiday: bool
    # Whether nobody was seen at home since the press: only then "home" is an arrival (Z5).
    empty: bool


class OnOurWay:
    """The press that runs, if one does."""

    def __init__(self) -> None:
        """Nothing was pressed."""
        self.run: Run | None = None

    def press(self, now: datetime, *, holiday: bool, seen: bool) -> None:
        """Z1: warm the rooms from now on. A press while one runs changes nothing, so that a tap
        sent twice neither ends nor lengthens it."""
        if not self.running(now):
            self.run = Run(now + LIMIT, holiday, not seen)

    def cancel(self) -> None:
        """Z7: taken back, without an arrival."""
        self.run = None

    def running(self, now: datetime) -> bool:
        """Whether the rooms are warmed for the arrival now. By the time alone, so that nothing
        that fails elsewhere heats an empty home for longer."""
        return self.run is not None and now < self.run.until

    def step(self, now: datetime, seen: bool) -> Finished | None:
        """One evaluation; ``seen`` is whether an entity of ``presence`` itself says that somebody
        is home. What to do when the run ended with it, None otherwise."""
        run = self.run
        if run is None:
            return None
        # Z8: a clock that was ahead and is set back leaves no more than ``LIMIT``.
        run.until = min(run.until, now + LIMIT)
        if not seen:
            run.empty = True
        over = now >= run.until
        if seen and (run.empty or over):
            self.run = None
            return Finished(End.ARRIVED, run.holiday)
        if over:
            self.run = None
            return Finished(End.TIME_UP, run.holiday)
        return None

    def next_deadline(self) -> datetime | None:
        """When it ends without an arrival."""
        return None if self.run is None else self.run.until

    # --- The state file (Z8) --------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any] | None:
        """The run, or None: a home where nothing runs has no key of it."""
        run = self.run
        if run is None:
            return None
        return {"until": run.until.isoformat(), "holiday": run.holiday, "empty": run.empty}

    def restore(self, data: Mapping[str, Any], now: datetime) -> None:
        """A run kept across a restart. One that ended meanwhile is over, one that ends further
        ahead than it can last is cut to ``LIMIT``, and one that cannot be read is none."""
        try:
            until = datetime.fromisoformat(data["until"])
        except KeyError, TypeError, ValueError:
            return
        if until.tzinfo is None or until <= now:
            return
        # The warning goes into the log, so it says nothing of an empty home.
        until = restored_end(until, now, LIMIT, "the end of a warm-up")
        self.run = Run(until, data.get("holiday") is True, data.get("empty") is True)
