"""The heating insights: rules I1 to I7 of concept section 5.8.

Pure logic without Home Assistant, as ``logic.py`` and ``summer.py``: every function takes the time
as an argument, so the tests drive simulated days, clock changes included. The controller in
``runtime.py`` tells it, after every evaluation, what each room does (calling for heat or not,
windows open or not, or not known) and whether the home mode is ``off``; it shows the figures in
the room's sensors, stores them at the checkpoints of I7 and sends the weekly summary it returns.

* :func:`heat_call` and :func:`windows_open` read one moment (I1, I2).
* :class:`Insights` counts the time of each figure into its day, completes the days (I3, I4),
  keeps the last ``DAYS_KEPT`` of them (``DAYS_SHOWN`` shown), and writes the weekly
  summary (I6).

Nothing here is energy: the figures are durations (I4).

For the book of days (``book.py``) the insights also count the openings and the mould risk, with a
tally per day of what is no duration, and remember which windows are open.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from typing import Any, Final

from .book import Openings
from .language import Joined, Num
from .logic import restored_moment
from .preheat import GAP_MAX
from .summer import EPOCH, ONE_DAY, DayClock, Notification
from .texts import day_label, say

# The figures of a room (concept section 5.2): the key part of the entity's ID before ``_time``.
HEAT_CALL: Final = "heat_call"
WINDOW_OPEN: Final = "window_open"
MEASURES: Final = (HEAT_CALL, WINDOW_OPEN)
# The home's own figure: the time the home mode was off (I6). Not an entity.
HOME: Final = "home"
OFF: Final = "off"
WEEK: Final = 7
# How many completed days are shown in the attribute ``days`` (concept section 5.2).
DAYS_SHOWN: Final = 14
# How many are kept: a summary sent late, up to the Sunday of its week (I6), still has the
# week before the one it covers: two whole weeks and six days, and the day running.
DAYS_KEPT: Final = 3 * WEEK
# How far behind the newest moment counted the clock may be and still be taken at its word, as
# ``ahead_of_clock`` of ``ops/cave_ops/records.py`` allows: a clock is corrected by seconds or
# minutes all the time.
CLOCK_SLACK: Final = timedelta(minutes=5)
# The weekday the summary is sent on, and the weekday of the Unix epoch's first day (a Thursday).
MONDAY: Final = 0
EPOCH_WEEKDAY: Final = 3
SUMMARY_KEY: Final = "insights_week"
SUMMARY_TITLE: Final = say("summary_title")
NOT_ENERGY: Final = say("not_energy")


@dataclass(frozen=True, slots=True)
class InsightsConfig:
    """The ``insights:`` block of ``heating.yaml``, with its defaults (concept section 5.8)."""

    summary: bool = True
    summary_time: time = time(8, 0)


def key_of(scope: str, measure: str) -> str:
    """The key of one figure: a room's id (or ``home``) and what is counted."""
    return f"{scope}.{measure}"


# --- I1 and I2: one moment ----------------------------------------------------------------------


def heat_call(
    *,
    heating: bool | None,
    available: bool,
    action: bool | None,
    temperature: float | None,
    target: float | None,
) -> bool | None:
    """Whether a room calls for heat now (I1); ``None`` when that is not known.

    ``heating`` is whether its radiators are wanted on (``None``: the controller has no decision
    for the room, or failed on it); ``available`` whether any of its thermostats is; ``action``
    what its available thermostats report (``True`` one heats, ``False`` all report something
    else, ``None`` not every one reports); ``temperature`` and ``target`` the room thermostat's.
    """
    if heating is None or not available:
        return None
    if not heating:
        return False
    if action is not None:
        return action
    if temperature is None or target is None:
        return None
    if not (math.isfinite(temperature) and math.isfinite(target)):
        return None
    return temperature < target


def windows_open(states: Iterable[str | None]) -> bool | None:
    """Whether a room's windows are open now (I2), from its sources' states (``None``: the entity
    does not exist). Open while one is ``on``, closed while all are ``off``, otherwise not known,
    also for a room without sources."""
    seen = list(states)
    if "on" in seen:
        return True
    if seen and all(state == "off" for state in seen):
        return False
    return None


# --- I3 and I4: days and their figures ----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DayFigure:
    """A completed day of one figure: the seconds counted, known and in the day."""

    start: datetime
    label: str
    on: float
    known: float
    length: float
    tally: Mapping[str, int] = field(default_factory=dict)  # counts of the day, for the book

    @property
    def hours(self) -> float | None:
        """The hours counted, or ``None`` when nothing of the day is known (I4)."""
        return self.on / 3600 if self.known > 0 else None

    @property
    def unknown_hours(self) -> float:
        """The hours of the day that are not known."""
        return max(self.length - self.known, 0.0) / 3600

    def shown(self) -> dict[str, Any]:
        """One entry of the attribute ``days``."""
        hours = self.hours
        return {
            "date": self.label,
            "hours": None if hours is None else round(hours, 1),
            "unknown_hours": round(self.unknown_hours, 1),
        }

    def to_dict(self) -> dict[str, Any]:
        """For the state file."""
        return {
            "start": self.start.isoformat(),
            "label": self.label,
            "on": self.on,
            "known": self.known,
            "length": self.length,
            **({"tally": dict(self.tally)} if self.tally else {}),
        }

    @classmethod
    def from_dict(cls, data: object) -> DayFigure | None:
        """A stored day; ``None`` when it cannot be read."""
        if not isinstance(data, Mapping):
            return None
        try:
            start = datetime.fromisoformat(data["start"])
            day = cls(
                start=start,
                label=str(data["label"]),
                on=float(data["on"]),
                known=float(data["known"]),
                length=float(data["length"]),
                tally=_tally(data.get("tally")),
            )
        except KeyError, TypeError, ValueError:
            return None
        values = (day.on, day.known, day.length)
        if start.tzinfo is None or not all(math.isfinite(v) and v >= 0 for v in values):
            return None
        return day


@dataclass(slots=True)
class Track:
    """One figure: its value now, the running day's seconds, and the completed days."""

    value: bool | None = None
    on: float = 0.0
    known: float = 0.0
    days: list[DayFigure] = field(default_factory=list)
    tally: dict[str, int] = field(default_factory=dict)  # the running day's

    def count(self, seconds: float) -> None:
        """The value held for ``seconds``."""
        if self.value is None or seconds <= 0:
            return
        self.known += seconds
        if self.value:
            self.on += seconds

    def keep(self, day: DayFigure) -> None:
        """Keep a completed day among the others, in the order of their starts. A day lived again,
        after a clock that was wrong, is kept as the count that knows more of it. Days after it,
        which such a clock left, push out none before it, nor the other way round."""
        same = next((other for other in self.days if other.start == day.start), None)
        if same is not None and same.known >= day.known:
            day = same
        before = [other for other in self.days if other.start < day.start]
        after = [other for other in self.days if other.start > day.start]
        self.days = [*before, day][-DAYS_KEPT:] + after[-DAYS_KEPT:]

    def complete(self, day: DayFigure) -> None:
        """Keep a completed day and begin the next."""
        self.keep(day)
        self.on = 0.0
        self.known = 0.0
        self.tally = {}


def weekday(clock: DayClock, start: datetime) -> int:
    """The weekday of the day that begins at ``start``, Monday 0.

    A shortened day counts its weekdays from the Unix epoch, whose first day was a Thursday.
    """
    if clock.calendar:
        return start.astimezone(clock.zone).weekday()
    index = round((start - EPOCH) / clock.length)
    return (index + EPOCH_WEEKDAY) % WEEK


def shift(clock: DayClock, start: datetime, days: int) -> datetime:
    """The start of the day ``days`` days after (or before) the day that begins at ``start``."""
    if clock.calendar:
        local = start.astimezone(clock.zone).date() + days * ONE_DAY
        return datetime.combine(local, time(0), tzinfo=clock.zone).astimezone(UTC)
    return start + days * clock.length


def whole_days(clock: DayClock, start: datetime, until: datetime) -> int:
    """How many days begin from the day starting at ``start`` up to ``until``, a day's start."""
    if clock.calendar:
        zone = clock.zone
        return (until.astimezone(zone).date() - start.astimezone(zone).date()).days
    return round((until - start) / clock.length)


def summary_moment(clock: DayClock, monday: datetime, at: time) -> datetime:
    """When the summary of the week before is due: ``at`` on the Monday that begins at
    ``monday``; for a shortened day, the same share of the day (I6)."""
    if clock.calendar:
        local = monday.astimezone(clock.zone).date()
        return datetime.combine(local, at, tzinfo=clock.zone).astimezone(UTC)
    share = (at.hour * 3600 + at.minute * 60 + at.second) / 86400
    return monday + clock.length * share


class Insights:
    """The figures of every room and the home's ``off`` time (I3 to I7).

    ``advance`` counts every figure's value up to a moment, completing the days on the way;
    ``observe`` then takes the new values. The time Home Assistant is stopped or still starting
    is not known: ``stop`` ends every value, and a restored running day starts again without one.
    """

    def __init__(self, clock: DayClock, now: datetime) -> None:
        """Start the day that ``now`` lies in, with nothing known yet."""
        self.clock = clock
        self.day_start = clock.start_of(now)
        self.counted = now  # everything is counted up to here
        self.newest = now  # the newest moment ever counted up to, also before a restart
        self.tracks: dict[str, Track] = {}
        self.summarised: datetime | None = None  # the Monday whose summary was handled
        self.openings = Openings()  # which windows are open, for the book's openings

    # --- the figures ---------------------------------------------------------------------------

    def configure(self, keys: Iterable[str]) -> None:
        """The figures the configuration asks for: new ones start with nothing known, figures no
        longer asked for are forgotten (I7)."""
        wanted = set(keys)
        for key in list(self.tracks):
            if key not in wanted:
                del self.tracks[key]
        for key in wanted:
            self.tracks.setdefault(key, Track())

    def next_boundary(self) -> datetime:
        """When the running day ends."""
        return self.clock.next_start(self.day_start)

    def _count(self, until: datetime, *, known: bool = True) -> None:
        seconds = (until - self.counted).total_seconds()
        if seconds > 0:
            if known:
                for track in self.tracks.values():
                    track.count(seconds)
            self.counted = until

    def advance(self, now: datetime) -> list[datetime]:
        """Count up to ``now``; the starts of the days completed on the way, oldest first.

        A run of whole days of which nothing is known (Home Assistant stopped for weeks) is not
        visited day by day: only its last ``DAYS_KEPT`` days are completed, as unknown. A gap of
        more than the pre-heat's ``GAP_MAX`` since the last count is not known either (I3): the
        controller counts at least hourly (``INSIGHTS_CHECKPOINT`` in ``runtime.py``), so it is a
        host that slept or a clock that jumped forward (issue #169).
        """
        completed: list[datetime] = []
        now = max(now, self.counted)  # the clock never runs backwards here
        known = now - self.counted <= GAP_MAX
        self.newest = max(self.newest, now)
        while (end := self.next_boundary()) <= now:
            self._count(end, known=known)
            length = (end - self.day_start).total_seconds()
            label = self.clock.label(self.day_start)
            for track in self.tracks.values():
                track.complete(
                    DayFigure(
                        self.day_start, label, track.on, track.known, length, tally=track.tally
                    )
                )
            completed.append(self.day_start)
            self.day_start = end
            if not known or all(track.value is None for track in self.tracks.values()):
                whole = whole_days(self.clock, self.day_start, self.clock.start_of(now))
                if whole > DAYS_KEPT:
                    self.day_start = shift(self.clock, self.day_start, whole - DAYS_KEPT)
                    self.counted = self.day_start
        self._count(now, known=known)
        return completed

    def observe(self, now: datetime, values: Mapping[str, bool | None]) -> list[datetime]:
        """The figures' values from ``now`` on; the days completed until then.

        A figure not named keeps its value. A ``now`` before the last count (the clock was moved
        back) counts from the last count, so that no time is counted twice.
        """
        completed = self.advance(now)
        for key, value in values.items():
            if (track := self.tracks.get(key)) is not None:
                track.value = value
        return completed

    def behind(self, now: datetime) -> bool:
        """Whether the clock is earlier than what was already counted: it is behind, as before a
        time sync, or it was ahead then. Nothing tells which, so nothing kept is given up."""
        return now < self.newest - CLOCK_SLACK

    def unknown(self, measures: Collection[str]) -> None:
        """What the figures of these measures hold is not known from the last count on."""
        for key, track in self.tracks.items():
            if key.rpartition(".")[2] in measures:
                track.value = None

    def count_up(self, key: str, name: str) -> None:
        """One more of ``name`` in the running day of a figure (an opening)."""
        if (track := self.tracks.get(key)) is not None:
            track.tally[name] = track.tally.get(name, 0) + 1

    def mark(self, key: str, name: str) -> None:
        """``name`` happened in the running day of a figure, however often."""
        if (track := self.tracks.get(key)) is not None:
            track.tally[name] = 1

    def stop(self, now: datetime) -> None:
        """Home Assistant stops: count up to now; from then on nothing is known (I3)."""
        self.advance(now)
        for track in self.tracks.values():
            track.value = None

    def today_start(self, now: datetime) -> datetime:
        """Where the day that ``now`` lies in began; the running day's start until it ends."""
        if now < self.next_boundary():
            return self.day_start
        return self.clock.start_of(now)

    def today(self, key: str, now: datetime) -> tuple[float | None, float]:
        """The hours of a figure in the day that ``now`` lies in, up to ``now``, and its hours not
        known, without counting anything; the hours are ``None`` while nothing of the day is known.

        Until the next count, a day that has ended since (a start after midnight with a stored
        running day of the day before) shows as ended: today has only what is held from its start.
        """
        track = self.tracks.get(key)
        start = self.today_start(now)
        ended = start != self.day_start
        end = max(now, self.counted) if ended else min(max(now, self.counted), self.next_boundary())
        elapsed = max((end - start).total_seconds(), 0.0)
        if track is None:
            return None, elapsed / 3600
        held = max((end - max(self.counted, start)).total_seconds(), 0.0)
        value = track.value if end - self.counted <= GAP_MAX else None  # as ``advance`` counts
        before_on, before_known = (0.0, 0.0) if ended else (track.on, track.known)
        known = before_known + (held if value is not None else 0.0)
        on = before_on + (held if value else 0.0)
        shown = known > 0 or value is not None  # known from now on: zero so far
        return (on / 3600 if shown else None), max(elapsed - known, 0.0) / 3600

    def days(self, key: str) -> list[DayFigure]:
        """The completed days of a figure that are kept and over, oldest first: a day after the
        running one, which a wrong clock left, is kept but not shown."""
        track = self.tracks.get(key)
        return [day for day in track.days if day.start < self.day_start] if track else []

    def shown_days(self, key: str) -> list[DayFigure]:
        """The last ``DAYS_SHOWN`` completed days of a figure, oldest first."""
        return self.days(key)[-DAYS_SHOWN:]

    # --- I6: the weekly summary ----------------------------------------------------------------

    def this_monday(self, now: datetime) -> datetime:
        """The start of the Monday of the week ``now`` lies in."""
        start = self.clock.start_of(now)
        return shift(self.clock, start, -weekday(self.clock, start))

    def summary_due(self, now: datetime, at: time) -> datetime | None:
        """When this week's summary of the week before is due; ``None`` once it was handled."""
        monday = self.this_monday(now)
        if self.summarised is not None and self.summarised >= monday:
            return None  # handled, also when the clock was moved back across a Monday
        return summary_moment(self.clock, monday, at)

    def summarise(
        self,
        now: datetime,
        config: InsightsConfig,
        rooms: Sequence[tuple[str, str]],
    ) -> Notification | None:
        """The summary of the week before, when it is due and was not handled yet (I6).

        ``rooms`` are the rooms' ids and names in the order of the file. The week counts as
        handled once it is due, whether a notification results or not.
        """
        due = self.summary_due(now, config.summary_time)
        if due is None or now < due:
            return None
        monday = self.this_monday(now)
        self.summarised = monday
        if not config.summary:
            return None
        start = shift(self.clock, monday, -WEEK)
        week = _Week(self, start, monday)
        home = week.figure(key_of(HOME, OFF))
        if home.known <= 0 or home.on >= home.known:
            return None  # nothing of the week known, or the home mode off all the time known
        before = _Week(self, shift(self.clock, start, -WEEK), start)
        lines: list[object] = [
            say(
                "summary_from",
                start=day_label(self.clock.label(start)),
                end=day_label(self.clock.label(week.last)),
            )
        ]
        for room_id, name in rooms:
            heat = week.figure(key_of(room_id, HEAT_CALL))
            called = say("called", hours=_hours(heat))
            earlier = before.figure(key_of(room_id, HEAT_CALL))
            if earlier.known > 0:
                called = say("week_before", called=called, hours=_hours(earlier))
            parts = [called]
            window_key = key_of(room_id, WINDOW_OPEN)
            if window_key in self.tracks:
                window = week.figure(window_key)
                parts.append(say("windows_open", hours=_hours(window)))
            lines.append(say("summary_room", name=name, parts=Joined(parts, "; ")))
        if home.on > 0:
            lines.append(say("home_off", hours=Num(home.on / 3600, ".1f")))
        lines.append(NOT_ENERGY)
        message = say("summary_lines", lines=Joined(lines, "\n"))
        return Notification(key=SUMMARY_KEY, title=SUMMARY_TITLE, message=message)

    # --- I7: the state file ----------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        """Everything counted so far, for the state file."""
        return {
            "day_start": self.day_start.isoformat(),
            "at": self.counted.isoformat(),
            "newest": self.newest.isoformat(),
            "summarised": self.summarised.isoformat() if self.summarised else None,
            "tracks": {
                key: {
                    "on": track.on,
                    "known": track.known,
                    "days": [day.to_dict() for day in track.days],
                    **({"tally": dict(track.tally)} if track.tally else {}),
                }
                for key, track in self.tracks.items()
            },
            **({"openings": self.openings.to_dict()} if self.openings.rooms else {}),
        }

    def restore(self, data: object) -> None:
        """What was stored before a restart, for the figures configured now; the time since it
        was stored is not known (I3, I7).

        A stored day that does not begin where this clock begins one (``insights_day`` or the
        time zone changed) is not continued: every figure starts anew. A running day stored from
        the future (the clock was moved back) is dropped, its completed days kept, and so is a
        week last summarised that has not begun yet.
        """
        if not isinstance(data, Mapping):
            return
        self.openings.restore(data.get("openings"))
        # A state file of the release before has only ``at``, its newest moment.
        for stored_moment in (_moment(data.get("newest")), _moment(data.get("at"))):
            if stored_moment is not None:
                self.newest = max(self.newest, stored_moment)
        summarised = _moment(data.get("summarised"))
        if summarised is not None and self.clock.is_start(summarised):
            # A week after this one, stored by a clock that was ahead, would hold back every
            # summary until then: it is forgotten (issue #169).
            self.summarised = restored_moment(
                summarised, self.counted, timedelta(0), "the week last summarised"
            )
        start = _moment(data.get("day_start"))
        at = _moment(data.get("at"))
        stored = data.get("tracks")
        if start is None or at is None or not isinstance(stored, Mapping):
            return
        if not self.clock.is_start(start):
            return
        running = start <= self.day_start
        elapsed = (min(max(at, start), self.clock.next_start(start)) - start).total_seconds()
        for key, track in self.tracks.items():
            item = stored.get(key)
            if not isinstance(item, Mapping):
                continue
            days = item.get("days")
            for raw in days if isinstance(days, list) else []:
                day = DayFigure.from_dict(raw)
                # Days after the running one stay: the clock may be behind (``behind``).
                if day is not None and self.clock.is_start(day.start):
                    track.keep(day)
            if running:
                on, known = _seconds(item.get("on")), _seconds(item.get("known"))
                known = min(known, elapsed)
                track.on, track.known = min(on, known), known
                track.tally = _tally(item.get("tally"))
        if running:
            self.day_start = start
            self.counted = max(at, start)
            for track in self.tracks.values():
                track.value = None


@dataclass(slots=True)
class _Sum:
    on: float = 0.0
    known: float = 0.0
    length: float = 0.0

    @property
    def unknown(self) -> float:
        return max(self.length - self.known, 0.0)


class _Week:
    """The completed days of a week, from ``start`` up to ``end``, both a Monday's start."""

    def __init__(self, insights: Insights, start: datetime, end: datetime) -> None:
        self.insights = insights
        self.start = start
        self.end = end
        self.length = (end - start).total_seconds()
        self.last = shift(insights.clock, end, -1)

    def figure(self, key: str) -> _Sum:
        total = _Sum(length=self.length)
        for day in self.insights.days(key):
            if self.start <= day.start < self.end:
                total.on += day.on
                total.known += day.known
        return total


def _hours(total: _Sum) -> str:
    """A week's figure in words: its hours, and the hours not known, or that nothing is."""
    if total.known <= 0:
        return say("not_known")
    unknown = total.unknown / 3600
    if unknown >= 0.05:
        return say("hours_unknown", hours=Num(total.on / 3600, ".1f"), unknown=Num(unknown, ".1f"))
    return say("hours_value", hours=Num(total.on / 3600, ".1f"))


def _moment(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


def _tally(value: object) -> dict[str, int]:
    if not isinstance(value, Mapping):
        return {}
    return {str(name): count for name, count in value.items() if type(count) is int and count > 0}


def _seconds(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return 0.0
    return float(value) if math.isfinite(value) and value > 0 else 0.0
