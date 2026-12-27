"""Public holidays and days off: rules DO1 to DO8 of work package 111 (concept section 5.20).

A room's schedule helper knows weekdays only. :class:`DaysOff` says which dates follow the
helper's Sunday instead, and what the helper would say then: its state and its next change
(:meth:`DaysOff.schedule`). On every other day it answers None, and the helper itself stands.

Pure logic without Home Assistant: every function takes the time as an
argument, so the tests drive simulated time. What a day does is worked out in UTC from the
moments its periods begin and end, so the days on which the clocks change need no rule of their
own.

What is kept of a day off is its date, never "on" (DO5): the switches are read from the dates and
today, so nothing has to end them.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Any, Final

from .unread import Unread
from .week import WEEKDAYS, Week

KEY: Final = "days_off"
# The unique IDs, after ``home_``, and the entity IDs, after ``cave_``, of the two switches (DO5).
DAY_OFF_TODAY: Final = "day_off_today"
DAY_OFF_TOMORROW: Final = "day_off_tomorrow"
# Which day from today each switch is about.
AHEAD: Final[Mapping[str, int]] = {DAY_OFF_TODAY: 0, DAY_OFF_TOMORROW: 1}

SATURDAY: Final = 5
SUNDAY: Final = 6
_DAY: Final = 24 * 3600
# DO3: until when, in seconds of the day, a period that ran over midnight belongs to the evening
# it began in. After the hours in which the clocks change.
TAIL_UNTIL: Final = 4 * 3600
# How many days a change of the schedule is looked for: one more than a week, as the helper does,
# and the day after a day off.
LOOK_AHEAD: Final = 9
# The years a stored date may be in.
_YEARS: Final = range(2000, 3000)

# A period of a day in seconds of the day, its end not in it; the end of the day is ``_DAY``.
type Period = tuple[int, int]
type Periods = tuple[Period, ...]


@dataclass(frozen=True, slots=True)
class DaysOffConfig:
    """The ``days_off:`` block of heating.yaml (concept section 5.1)."""

    # A calendar whose all-day events are the public holidays (DO1).
    public_holidays: str | None = None


@dataclass(frozen=True, slots=True)
class Shown:
    """What a room's schedule helper would say if it knew the day off."""

    on: bool
    next_event: datetime | None


def _seconds(text: str) -> int:
    parts = [int(part) for part in text.split(":")]
    return parts[0] * 3600 + parts[1] * 60 + (parts[2] if len(parts) == 3 else 0)


def _merged(periods: Iterable[Period]) -> Periods:
    """In order, with what overlaps or touches as one."""
    result: list[Period] = []
    for start, end in sorted(periods):
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(result[-1][1], end))
        elif start < end:
            result.append((start, end))
    return tuple(result)


def week_periods(week: Week) -> tuple[Periods, ...]:
    """The seven days of a week as ``week.py`` shows it, Monday first."""
    return tuple(
        _merged(
            (_seconds(start), _seconds(end))
            for start, end in (period.split("-") for period in week[day])
        )
        for day in WEEKDAYS
    )


def day_plan(week: tuple[Periods, ...], day: int, before: int) -> Periods:
    """DO3: what a date does that follows the weekday ``day``, after a date that followed
    ``before``.

    A period over midnight stands in the helper as two, and belongs to the evening it began in:
    the date begins with what runs on from the weekday ``before``, and leaves out what would run
    on from the weekday before ``day``, each until ``TAIL_UNTIL`` at the latest. Two weekdays in
    their order give the week as it stands."""
    runs_on = _to_midnight(week[before])
    periods = [
        (0, min(end, TAIL_UNTIL)) for start, end in week[(before + 1) % 7] if runs_on and start == 0
    ]
    cut = _to_midnight(week[(day - 1) % 7])
    periods += [(TAIL_UNTIL if cut and start == 0 else start, end) for start, end in week[day]]
    return _merged((start, end) for start, end in periods if start < end)


def _to_midnight(periods: Periods) -> bool:
    return bool(periods) and periods[-1][1] == _DAY


def public_days(events: object) -> frozenset[date] | None:
    """DO1: the dates of a calendar's all-day events, as ``calendar.get_events`` answers; None for
    an answer that is no list. An event with a time of day is no public holiday. The last day of
    an all-day event is the one before its end; one that ends where it begins is one day."""
    if not isinstance(events, list):
        return None
    found: set[date] = set()
    for event in events:
        if not isinstance(event, Mapping):
            continue
        first, end = _date(event.get("start")), _date(event.get("end"))
        if first is None:
            continue
        found.add(first)
        # Longer than a year is no holiday of anybody's; the loop has a bound.
        for days in range(1, min((end - first).days, 366) if end is not None else 0):
            found.add(first + timedelta(days=days))
    return frozenset(found)


def _date(value: object) -> date | None:
    """A date, or its text; None for a moment and for anything else."""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if not isinstance(value, str) or len(value) != 10:
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.year in _YEARS else None


def _dates(data: object) -> set[date]:
    items = data if isinstance(data, list) else []
    return {day for item in items if (day := _date(item)) is not None}


@dataclass(slots=True)
class DaysOff:
    """Which dates follow the Sunday, and the weeks they are read from."""

    config: DaysOffConfig
    zone: tzinfo
    #: The dates the switches hold (DO5).
    chosen: set[date] = field(default_factory=set)
    #: The public holidays as last read; None while the calendar was never read (DO6).
    public: frozenset[date] | None = None
    #: Since when the calendar cannot be read.
    unread: Unread = field(default_factory=Unread)
    #: Each schedule helper's week as last read (DO6), and the same in seconds.
    weeks: dict[str, Week] = field(default_factory=dict)
    _periods: dict[str, tuple[Periods, ...]] = field(default_factory=dict)

    # --- Which days ---------------------------------------------------------------------------

    def today(self, now: datetime) -> date:
        """The date where the home is."""
        return now.astimezone(self.zone).date()

    def is_public(self, day: date) -> bool | None:
        """Whether the calendar names the date; None while nothing was read."""
        return None if self.public is None else day in self.public

    def follows_sunday(self, day: date) -> bool:
        """DO2: whether the rooms follow their Sunday on a date that is none: a public holiday
        from Monday to Friday, or a date chosen by hand."""
        if day.weekday() == SUNDAY:
            return False
        return day in self.chosen or (day.weekday() < SATURDAY and self.is_public(day) is True)

    def weekday(self, day: date) -> int:
        """The weekday whose periods count on a date."""
        return SUNDAY if self.follows_sunday(day) else day.weekday()

    def _ordinary(self, day: date) -> bool:
        """Whether the helper itself is right on a date: also not in the night after a day off."""
        return (
            self.weekday(day) == day.weekday()
            and self.weekday(day - timedelta(days=1)) == (day.weekday() - 1) % 7
        )

    # --- The switches (DO5) -------------------------------------------------------------------

    def is_chosen(self, ahead: int, now: datetime) -> bool:
        """The switch of today (0) or tomorrow (1)."""
        return self.today(now) + timedelta(days=ahead) in self.chosen

    def choose(self, ahead: int, on: bool, now: datetime) -> None:
        """Set the switch of today (0) or tomorrow (1)."""
        day = self.today(now) + timedelta(days=ahead)
        if on:
            self.chosen.add(day)
        else:
            self.chosen.discard(day)

    def tidy(self, now: datetime) -> None:
        """Drop the dates that are over. Yesterday's still says what ran on over midnight; a date
        after tomorrow, which no switch can have set by this clock, is dropped too, so that a day
        chosen while the clock was ahead does not act weeks later."""
        today = self.today(now)
        near = {today + timedelta(days=days) for days in (-1, 0, 1)}
        self.chosen &= near
        if self.public is not None:
            self.public = frozenset(day for day in self.public if day >= min(near))

    # --- What is read (DO1, DO6) --------------------------------------------------------------

    def configure(self, config: DaysOffConfig, entities: Collection[str]) -> None:
        """Take the applied file's block and the rooms' schedule helpers. What was read of another
        calendar, or of a helper no room has now, is forgotten."""
        if config.public_holidays != self.config.public_holidays:
            self.public = None
            self.unread = Unread()
        self.config = config
        for entity in self.weeks.keys() - set(entities):
            del self.weeks[entity]
            self._periods.pop(entity, None)

    def set_week(self, entity: str, week: Week) -> bool:
        """A helper's week as read now; whether it changed."""
        if self.weeks.get(entity) == week:
            return False
        self._periods[entity] = week_periods(week)
        self.weeks[entity] = week
        return True

    # --- What the schedule says ---------------------------------------------------------------

    def schedule(
        self, entity: str, state: str | None, next_event: datetime | None, now: datetime
    ) -> Shown | None:
        """DO4: what counts now instead of the helper's ``state`` and ``next_event``; None while
        the helper itself is right: on an ordinary day whose next change is one, while the helper
        has no state (concept section 5.4), and while its week was never read (DO6)."""
        week = self._periods.get(entity)
        if week is None or state not in ("on", "off"):
            return None
        today = self.today(now)
        ordinary = self._ordinary(today)
        ahead = 0
        if next_event is not None and next_event > now:
            ahead = min(max((self.today(next_event) - today).days, 0), LOOK_AHEAD)
        if ordinary and all(
            self._ordinary(today + timedelta(days=days)) for days in range(1, ahead + 1)
        ):
            return None
        spans = self._spans(week, today)
        on = state == "on" if ordinary else any(start <= now < end for start, end in spans)
        return Shown(on, self._next(spans, now, on))

    def _spans(self, week: tuple[Periods, ...], today: date) -> list[tuple[datetime, datetime]]:
        """When the schedule is on, from midnight today, each as moments in UTC."""
        spans: list[tuple[datetime, datetime]] = []
        for days in range(LOOK_AHEAD + 1):
            day = today + timedelta(days=days)
            before = self.weekday(day - timedelta(days=1))
            for start, end in day_plan(week, self.weekday(day), before):
                begin, stop = self._moment(day, start), self._moment(day, end)
                if spans and begin <= spans[-1][1]:
                    spans[-1] = (spans[-1][0], max(spans[-1][1], stop))
                elif begin < stop:
                    spans.append((begin, stop))
        return spans

    def _moment(self, day: date, seconds: int) -> datetime:
        """A time of a date, or the midnight after it. The first of the two, in the hour that
        comes twice; a time that is left out comes as much later."""
        if seconds == _DAY:
            day, seconds = day + timedelta(days=1), 0
        clock = time(seconds // 3600, seconds % 3600 // 60, seconds % 60)
        return datetime.combine(day, clock, tzinfo=self.zone).astimezone(UTC)

    @staticmethod
    def _next(spans: list[tuple[datetime, datetime]], now: datetime, on: bool) -> datetime | None:
        """The next change: the end of what is on, or the next start."""
        moments = (end if on else start for start, end in spans)
        return next((moment for moment in moments if moment > now), None)

    def moments(self, now: datetime) -> list[datetime]:
        """When something changes that no helper tells: the next midnight, at which the dates move
        on, and on a day off, and the day after one, each helper's next change."""
        today = self.today(now)
        found = [self._moment(today, _DAY)]
        if not self._ordinary(today):
            for week in self._periods.values():
                bounds = [moment for span in self._spans(week, today) for moment in span]
                found += [moment for moment in bounds if moment > now][:1]
        return found

    # --- The state file (DO7) -----------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        """For the state file."""
        return {
            "chosen": sorted(day.isoformat() for day in self.chosen),
            "calendar": self.config.public_holidays,
            "public": None
            if self.public is None
            else sorted(day.isoformat() for day in self.public),
            "weeks": {entity: self.weeks[entity] for entity in sorted(self.weeks)},
            **self.unread.stored(),
        }

    def restore(self, data: Mapping[str, Any]) -> None:
        """What a restart keeps; what cannot be read is left out, a date or a week at a time."""
        self.chosen = _dates(data.get("chosen"))
        stored = data.get("public")
        if data.get("calendar") == self.config.public_holidays:
            self.unread.restore(data.get("unread_since"))
            if isinstance(stored, list):
                self.public = frozenset(_dates(stored))
        weeks = data.get("weeks")
        for entity, week in weeks.items() if isinstance(weeks, Mapping) else ():
            if isinstance(entity, str) and (read := _week(week)) is not None:
                self.set_week(entity, read)


def _week(data: object) -> Week | None:
    """A stored week, None when a day of it cannot be read."""
    if not isinstance(data, Mapping):
        return None
    week: Week = {}
    for day in WEEKDAYS:
        periods = data.get(day)
        if not isinstance(periods, list) or not all(_is_period(item) for item in periods):
            return None
        week[day] = list(periods)
    return week


def _is_period(item: object) -> bool:
    if not isinstance(item, str):
        return False
    try:
        start, end = (_seconds(part) for part in item.split("-"))
    except ValueError, IndexError:
        return False
    return 0 <= start < end <= _DAY
