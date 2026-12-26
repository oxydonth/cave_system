"""On our way: rules Z1 to Z9 of concept section 5.21.

Pure logic without Home Assistant, as ``holiday.py``: every function takes the time as an
argument, so the tests drive simulated time, clock jumps included. Somebody who is coming home
presses ``switch.cave_on_our_way``, and until they are there, or for ``LIMIT`` at most, the
controller gives every room that follows away row 4c of the decision table (section 5.3), the
warm-up of a holiday's return. The feature in ``builtin_features.py`` tells :class:`OnOurWay` at
each evaluation what each entity of ``presence`` says itself. An outage is neither a departure nor
an arrival (Z5).

It never changes the home mode, the occupancy or a holiday while it runs (Z4), so nothing else
takes the home for occupied. What an arrival ends, the feature does (Z5).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Final

from .logic import Presence, restored_end

# Z6: the longest it heats an empty home, the same for everybody: as long as a change made by hand
# may last (``override_max``), and longer than most journeys begun with a press.
LIMIT: Final = timedelta(hours=6)


class End(Enum):
    """How a run ended by itself."""

    ARRIVED = "arrived"  # Z5: somebody came home
    TIME_UP = "time_up"  # Z6: nobody came; everything is as before


@dataclass(frozen=True, slots=True)
class Finished:
    """What a run that ended leaves to do."""

    end: End
    # An arrival ends the holidays in effect that had begun by this moment, the press. None: none
    # was in effect then.
    holiday: datetime | None


@dataclass(slots=True)
class Run:
    """One press, until it ends."""

    until: datetime
    # Whether a holiday was in effect at the press: only that one ends with the arrival (Z5).
    holiday: bool
    # The entities of ``presence`` whose "home" is an arrival (Z5): those that were not home at the
    # press, and those that have been read as gone for the away delay since.
    away: set[str]
    # The others that are gone, a telephone asleep perhaps: since when, less every outage; for how
    # long until then during an outage. Not stored: after a restart it is counted anew.
    gone: dict[str, datetime | timedelta] = field(default_factory=dict)

    def read(self, now: datetime, entity: str, said: Presence, delay: timedelta) -> None:
        """Count how long an entity that may not arrive yet has been read as gone."""
        gone = self.gone.pop(entity, timedelta(0))
        if isinstance(gone, datetime):
            gone = now - gone
        if gone >= delay and (gone or said is Presence.NOT_HOME):
            self.away.add(entity)
        elif said is Presence.NOT_HOME:
            self.gone[entity] = now - gone
        elif said is Presence.UNKNOWN and gone:
            self.gone[entity] = gone


class OnOurWay:
    """The press that runs, if one does."""

    def __init__(self) -> None:
        """Nothing was pressed."""
        self.run: Run | None = None

    def press(self, now: datetime, last: Mapping[str, Presence], *, holiday: bool) -> None:
        """Z1: warm the rooms from now on; ``last`` is the last reading of each entity of
        ``presence``, before an outage perhaps. A press while one runs changes nothing, so that a
        tap sent twice neither ends nor lengthens it."""
        if not self.running(now):
            away = {entity for entity, said in last.items() if said is Presence.NOT_HOME}
            self.run = Run(now + LIMIT, holiday, away)

    def cancel(self) -> None:
        """Z7: taken back, without an arrival."""
        self.run = None

    def running(self, now: datetime) -> bool:
        """Whether the rooms are warmed for the arrival now. By the time alone, so that nothing
        that fails elsewhere heats an empty home for longer."""
        return self.run is not None and now < self.run.until

    def step(
        self, now: datetime, heard: Mapping[str, Presence], delay: timedelta
    ) -> Finished | None:
        """One evaluation; ``heard`` is what each entity of ``presence`` says itself now, and
        ``delay`` the home's away delay. What to do when the run ended with it, None otherwise."""
        run = self.run
        if run is None:
            return None
        # Z8: a clock that was ahead and is set back leaves no more than ``LIMIT``.
        run.until = min(run.until, now + LIMIT)
        pressed = run.until - LIMIT if run.holiday else None
        for entity, said in heard.items():
            if entity not in run.away:
                run.read(now, entity, said, delay)
        if any(heard.get(entity) is Presence.HOME for entity in run.away):
            self.run = None
            return Finished(End.ARRIVED, pressed)
        if now >= run.until:
            self.run = None
            return Finished(End.TIME_UP, pressed)
        return None

    def next_moments(self, delay: timedelta) -> list[datetime]:
        """When it ends without an arrival, and when an entity that is gone may arrive: the state
        file keeps that from then on."""
        if self.run is None:
            return []
        since = [gone for gone in self.run.gone.values() if isinstance(gone, datetime)]
        return [self.run.until, *(moment + delay for moment in since)]

    # --- The state file (Z8) --------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any] | None:
        """The run, or None: a home where nothing runs has no key of it."""
        run = self.run
        if run is None:
            return None
        return {"until": run.until.isoformat(), "holiday": run.holiday, "away": sorted(run.away)}

    def restore(self, data: Mapping[str, Any], now: datetime) -> None:
        """A run kept across a restart. One that ended meanwhile, at most ``LIMIT`` ago, warms
        nothing (:meth:`running`), and the first :meth:`step` says whether somebody came. One that
        ends further ahead than it can last is cut to ``LIMIT``, and one that cannot be read is
        none."""
        try:
            until = datetime.fromisoformat(data["until"])
        except KeyError, TypeError, ValueError:
            return
        if until.tzinfo is None or until <= now - LIMIT:
            return
        away = data.get("away")
        # The warning goes into the log, so it says nothing of an empty home.
        until = restored_end(until, now, LIMIT, "the end of a warm-up")
        self.run = Run(
            until,
            data.get("holiday") is True,
            set(map(str, away)) if isinstance(away, list) else set(),
        )
