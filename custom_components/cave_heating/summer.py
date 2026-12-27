"""The automatic summer mode: rules S1 to S10 of concept section 5.7.

Pure logic without Home Assistant, as ``logic.py``: every function takes the time as an argument,
so the tests drive simulated days, clock changes included. The controller in ``runtime.py`` feeds
it the outdoor temperature as ``sensor.cave_outdoor_temperature`` shows it (a number, or ``None``
while the source is missing, unavailable, not a number or stale), tells it about every change of
the home mode by hand, applies the home mode it asks for and sends the notifications it returns.

* :class:`DayClock` says where a day begins and ends: local midnight to midnight (23 or 25 hours
  when the clocks change), or, with a shortened ``summer_day``, days of exactly that length.
* :class:`DayMeans` integrates the value over time (S1): the running day's weighted sum and the
  time it had a value. A day is valid when that time covers ``min_coverage`` of it.
* :class:`SummerMode` keeps the streaks, the season, who set the home mode and the hold, and
  judges the completed days (S2 to S7). Its outcome is the home mode to set, if any, and what to
  tell the owner (S9).
* :func:`forecast_means` and :meth:`SummerMode.forecast` are S10: the hourly forecast's means of
  the running day and the next, which may end summer early and do nothing else.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta, tzinfo
from enum import StrEnum
from typing import Any, Final

from .clock_step import ClockStep
from .language import Joined, Num
from .logic import HomeMode
from .texts import day_label, days, say

ONE_DAY: Final = timedelta(days=1)
EPOCH: Final = datetime(1970, 1, 1, tzinfo=UTC)
# How many completed days ``daily_means`` shows (concept section 5.7, the entities).
DAYS_SHOWN: Final = 7
# The most days S10 looks ahead: Met.no's hourly forecast holds the 48 hours after its last fetch,
# the running day and the next at the judgement just after midnight (concept section 5.7).
FORECAST_DAYS_MOST: Final = 2
ONE_HOUR: Final = timedelta(hours=1)
# How often a running day is stored at least (S8); a crash loses at most what was counted since.
DAY_CHECKPOINT: Final = ONE_HOUR


class Season(StrEnum):
    """``sensor.cave_season`` (rule S4)."""

    HEATING = "heating"
    SUMMER = "summer"
    UNKNOWN = "unknown"


class SetBy(StrEnum):
    """Who set the home mode: the attribute ``set_by`` of ``select.cave_home_mode`` (S5)."""

    HAND = "hand"
    SUMMER = "summer"


@dataclass(frozen=True, slots=True)
class SummerConfig:
    """The ``summer:`` block of ``heating.yaml``, with its defaults (concept section 5.7)."""

    summer_from: float = 16.0
    summer_days: int = 3
    heating_below: float = 14.0
    heating_days: int = 2
    min_coverage: float = 0.75
    missing_days: int = 3
    forecast_days: int = 2  # S10; 0 uses no forecast


# --- S1: days and their means ---------------------------------------------------------------


class DayClock:
    """Where the summer mode's days begin and end.

    With the default ``summer_day`` of 24 hours a day is a local calendar day, from midnight to
    midnight in ``zone``, so the day the clocks go forward has 23 hours and the one they go back
    has 25. A shortened ``summer_day`` (the demo's, in seconds) makes days of exactly that length,
    counted from the Unix epoch, so that they do not depend on the time zone.
    """

    def __init__(self, length: timedelta, zone: tzinfo) -> None:
        """``length`` is ``summer_day``; ``zone`` is the home's time zone."""
        self.length = length
        self.zone = zone

    @property
    def calendar(self) -> bool:
        """Whether days are local calendar days."""
        return self.length == ONE_DAY

    def start_of(self, moment: datetime) -> datetime:
        """The start of the day ``moment`` lies in, in UTC."""
        if self.calendar:
            local = moment.astimezone(self.zone)
            return datetime.combine(local.date(), time(0), tzinfo=self.zone).astimezone(UTC)
        elapsed = (moment - EPOCH) % self.length
        return (moment - elapsed).astimezone(UTC)

    def next_start(self, start: datetime) -> datetime:
        """The start of the day after the one that starts at ``start``."""
        if self.calendar:
            local = start.astimezone(self.zone).date() + ONE_DAY
            return datetime.combine(local, time(0), tzinfo=self.zone).astimezone(UTC)
        return start + self.length

    def label(self, start: datetime) -> str:
        """How a day is named: its local date, or for shortened days its local start time."""
        local = start.astimezone(self.zone)
        if self.calendar:
            return local.date().isoformat()
        return local.isoformat(timespec="seconds")

    def is_start(self, moment: datetime) -> bool:
        """Whether ``moment`` is where a day of this clock begins."""
        return self.start_of(moment) == moment


@dataclass(frozen=True, slots=True)
class Day:
    """A completed day: its mean, or ``None`` when its values covered too little of it (S1)."""

    start: datetime
    label: str
    hours: float  # the hours the outdoor temperature had a value
    length_hours: float  # 24, or 23 and 25 when the clocks change
    mean: float | None

    @property
    def valid(self) -> bool:
        """A valid day has a mean; a missing one has none."""
        return self.mean is not None

    def to_dict(self) -> dict[str, Any]:
        """For the state file."""
        return {
            "start": self.start.isoformat(),
            "label": self.label,
            "hours": self.hours,
            "length_hours": self.length_hours,
            "mean": self.mean,
        }

    def shown(self) -> dict[str, Any]:
        """One entry of the attribute ``daily_means``."""
        return {
            "date": self.label,
            "mean": None if self.mean is None else round(self.mean, 1),
            "hours": round(self.hours, 2),
        }

    @classmethod
    def from_dict(cls, data: object) -> Day | None:
        """A stored day; ``None`` when it cannot be read."""
        if not isinstance(data, Mapping):
            return None
        try:
            start = datetime.fromisoformat(data["start"])
            mean = data.get("mean")
            day = cls(
                start=start,
                label=str(data["label"]),
                hours=float(data["hours"]),
                length_hours=float(data["length_hours"]),
                mean=None if mean is None else float(mean),
            )
        except KeyError, TypeError, ValueError:
            return None
        return day if start.tzinfo is not None else None


@dataclass(frozen=True, slots=True)
class Gap:
    """A run of whole days without any value, counted but not listed day by day."""

    count: int


class DayMeans:
    """The running day of rule S1: the time-weighted mean over the time with a value.

    The value holds from one observation to the next, but never beyond the moment it is valid
    until (its source's newest report plus ``outdoor_stale``), even when nobody looks at that
    moment: a suspended machine, a paused container or a jump of the clock must not make whole
    valid days of one reading. ``advance`` integrates it up to a moment and returns the days
    completed on the way; ``observe`` then takes the new value. The time Home Assistant was
    stopped counts as without a value: ``stop`` ends the value, and a restored running day starts
    again without one.
    """

    def __init__(self, clock: DayClock, min_coverage: float, now: datetime) -> None:
        """Start the day that ``now`` lies in, without a value yet."""
        self.clock = clock
        self.min_coverage = min_coverage
        self.day_start = clock.start_of(now)
        self.weighted = 0.0  # °C times seconds
        self.covered = 0.0  # seconds with a value
        self.value: float | None = None
        self.value_since: datetime | None = None
        self.value_until: datetime | None = None  # None: until the next observation
        self.last_advanced = now
        self._kept: dict[str, Any] | None = None  # as of the last checkpoint; None: taken anew
        self._kept_at = now

    def next_boundary(self) -> datetime:
        """When the running day ends."""
        return self.clock.next_start(self.day_start)

    def _add(self, until: datetime) -> None:
        """Count the value from where it was last counted up to ``until``, or to the moment it
        is valid until, whichever is earlier; past that moment there is no value."""
        if self.value is None or self.value_since is None:
            return
        end = until if self.value_until is None else min(until, self.value_until)
        if end > self.value_since:
            seconds = (end - self.value_since).total_seconds()
            self.weighted += self.value * seconds
            self.covered += seconds
            self.value_since = end
        if self.value_until is not None and until >= self.value_until:
            self._end_value()

    def _end_value(self) -> None:
        self.value = None
        self.value_since = None
        self.value_until = None

    def _complete(self, end: datetime) -> Day:
        length = (end - self.day_start).total_seconds()
        valid = length > 0 and self.covered >= self.min_coverage * length and self.covered > 0
        day = Day(
            start=self.day_start,
            label=self.clock.label(self.day_start),
            hours=self.covered / 3600,
            length_hours=length / 3600,
            mean=self.weighted / self.covered if valid else None,
        )
        self.day_start = end
        self.weighted = 0.0
        self.covered = 0.0
        return day

    def advance(self, now: datetime) -> list[Day | Gap]:
        """Integrate up to ``now``; the days completed on the way, oldest first.

        A long run of whole days without any value (Home Assistant stopped, or the source gone for
        a long time) is not visited day by day: all but the last ``DAYS_SHOWN`` of it come as one
        ``Gap``, in its place among the days.
        """
        completed: list[Day | Gap] = []
        now = max(now, self.last_advanced)  # the clock never runs backwards here
        while (end := self.next_boundary()) <= now:
            self._add(end)
            completed.append(self._complete(end))
            if self.value is None:
                whole = self._whole_days(self.clock.start_of(now))
                if whole > DAYS_SHOWN:
                    completed.append(Gap(whole - DAYS_SHOWN))
                    self.day_start = self._shift(whole - DAYS_SHOWN)
        self._add(now)
        self.last_advanced = now
        return completed

    def _whole_days(self, until: datetime) -> int:
        """How many days begin from the running day's start up to ``until``, a day's start."""
        if self.clock.calendar:
            zone = self.clock.zone
            return (until.astimezone(zone).date() - self.day_start.astimezone(zone).date()).days
        return round((until - self.day_start) / self.clock.length)

    def _shift(self, days: int) -> datetime:
        """The start of the day ``days`` days after the running day's start."""
        if self.clock.calendar:
            local = self.day_start.astimezone(self.clock.zone).date() + days * ONE_DAY
            return datetime.combine(local, time(0), tzinfo=self.clock.zone).astimezone(UTC)
        return self.day_start + days * self.clock.length

    def observe(
        self, now: datetime, value: float | None, until: datetime | None = None
    ) -> list[Day | Gap]:
        """The outdoor temperature from ``now`` on, valid until ``until`` at the latest (``None``:
        until the next observation); the days completed until then.

        A ``now`` before the last look (the clock was moved back) counts from the last look, so
        that no time is counted twice. A value already past ``until`` counts nothing.
        """
        completed = self.advance(now)
        if value is not None and not math.isfinite(value):
            value = None
        if value is None:
            self._end_value()
            return completed
        self.value = value
        self.value_since = self.last_advanced
        self.value_until = until
        return completed

    def clock_stepped(self, step: ClockStep) -> None:
        """The clock was set back. On the same day nothing changes: the time already counted is
        not counted twice. A day that has not begun yet by the new time is dropped, as ``restore``
        does, and the running one begins anew; the value goes on with the next look."""
        if self.day_start <= self.clock.start_of(step.now):
            return
        begun = DayMeans(self.clock, self.min_coverage, step.now)
        self.day_start, self.last_advanced = begun.day_start, begun.last_advanced
        self.weighted = self.covered = 0.0
        self._end_value()

    def stop(self, now: datetime) -> None:
        """Home Assistant stops: integrate up to now; from then on there is no value.

        A day that ended since the last look is not completed here but at the next start, where
        it is judged with the days that end while Home Assistant is stopped.
        """
        until = max(min(now, self.next_boundary()), self.last_advanced)
        self._add(until)
        self._end_value()
        self.last_advanced = until
        self._kept = None

    def running_hours(self) -> float:
        """The hours with a value so far in the running day."""
        return self.covered / 3600

    def to_dict(self) -> dict[str, Any]:
        """The running day for the state file (S8)."""
        return {
            "day_start": self.day_start.isoformat(),
            "weighted": self.weighted,
            "covered": self.covered,
            "at": self.last_advanced.isoformat(),
        }

    def kept(self) -> dict[str, Any]:
        """The running day as the state file holds it (S8): as counted up to its last checkpoint,
        at least every ``DAY_CHECKPOINT``, at once when a day begins, at a clean stop up to the
        stop. What was counted moves on with every evaluation, and would have the file written at
        each."""
        at = self._kept_at
        if (
            self._kept is None
            or not self.day_start <= at <= self.last_advanced < at + DAY_CHECKPOINT
        ):
            self._kept = self.to_dict()
            self._kept_at = self.last_advanced
        return self._kept

    def restore(self, data: object) -> None:
        """The running day from before a restart. Without a value: the stop counts as none (S1).

        A stored day that does not begin where this clock begins one (``summer_day`` changed in
        between) is dropped: the day is begun anew. A coverage longer than the time from the
        day's start to when it was stored cannot be, and is cut to that time, the mean kept.
        """
        if not isinstance(data, Mapping):
            return
        try:
            start = datetime.fromisoformat(data["day_start"])
            at = datetime.fromisoformat(data["at"])
            weighted = float(data["weighted"])
            covered = float(data["covered"])
        except KeyError, TypeError, ValueError:
            return
        if start.tzinfo is None or at.tzinfo is None or not self.clock.is_start(start):
            return
        if not (math.isfinite(weighted) and math.isfinite(covered)) or covered < 0:
            return
        if start > self.day_start:
            return  # stored from the future: the clock was moved back; keep the new day
        elapsed = (min(max(at, start), self.clock.next_start(start)) - start).total_seconds()
        if covered > elapsed:
            weighted = weighted * elapsed / covered
            covered = elapsed
        self.day_start = start
        self.weighted = weighted
        self.covered = covered
        self._end_value()
        self.last_advanced = max(at, start)


def forecast_means(
    hours: Iterable[tuple[datetime, float]],
    clock: DayClock,
    first: datetime,
    count: int,
    min_coverage: float,
) -> list[Day]:
    """S10: the forecast's means of ``count`` days, from the day that starts at ``first`` on.

    ``hours`` are the hourly forecast's times and temperatures in °C. Each value stands for the
    hour from its time on; values within the same hour count once, the first. A day's mean is the
    mean of the values in it, and the day counts only when they cover at least ``min_coverage``
    of it, as a measured day in S1; otherwise its mean is ``None``.
    """
    seen: dict[datetime, float] = {}
    for at, value in hours:
        if at.tzinfo is None or not math.isfinite(value):
            continue
        utc = at.astimezone(UTC)
        seen.setdefault(utc - (utc - EPOCH) % ONE_HOUR, value)
    days: list[Day] = []
    start = first
    for _ in range(count):
        end = clock.next_start(start)
        values = [value for hour, value in seen.items() if start <= hour < end]
        length = (end - start) / ONE_HOUR
        covered = min(float(len(values)), length)
        valid = bool(values) and covered >= min_coverage * length
        days.append(
            Day(
                start=start,
                label=clock.label(start),
                hours=covered,
                length_hours=length,
                mean=sum(values) / len(values) if valid else None,
            )
        )
        start = end
    return days


# --- S2 to S10: the season and the home mode ---------------------------------------------------


@dataclass(frozen=True, slots=True)
class Notification:
    """What the summer mode tells the owner (S9), through ``script.cave_notify``."""

    key: str  # the notification's id below ``cave_heating_``; a later one replaces it
    title: str
    message: str


@dataclass(frozen=True, slots=True)
class Outcome:
    """The result of a judgement: the home mode to set, if any, and what to tell the owner."""

    mode: HomeMode | None = None
    notifications: tuple[Notification, ...] = ()


TITLE: Final = say("heating_title")


def _means(days: Sequence[Day]) -> Joined:
    return Joined([say("mean", value=Num(day.mean, ".1f")) for day in days if day.mean is not None])


def _dated_means(days: Sequence[Day]) -> Joined:
    return Joined(
        [
            say("dated_mean", day=day_label(day.label), value=Num(day.mean, ".1f"))
            for day in days
            if day.mean is not None
        ]
    )


def _degrees(value: float) -> str:
    return say("celsius", value=Num(value, "g"))


@dataclass(slots=True)
class SummerMode:
    """The season, the streaks, who set the home mode and the hold (rules S2 to S7)."""

    season: Season = Season.UNKNOWN
    since: datetime | None = None
    last_known: Season | None = None  # the last season that was not unknown
    warm: int = 0  # consecutive valid days at or above summer_from
    cold: int = 0  # consecutive valid days below heating_below
    missing: int = 0  # consecutive missing days
    days: list[Day] = field(default_factory=list)  # the last DAYS_SHOWN completed days
    weather_missing: bool = False  # a missing day was notified, and no valid day since
    set_by: SetBy = SetBy.HAND
    held: bool = False
    held_season: Season | None = None  # the last known season when the hold was set

    # --- the home mode ------------------------------------------------------------------------

    def on_hand(self, mode: HomeMode) -> None:
        """The home mode was set by hand (S6): it holds until the season changes."""
        self.set_by = SetBy.HAND
        self.held = True
        self.held_season = self.last_known

    def restore_owner(self, mode: HomeMode, data: Mapping[str, Any]) -> None:
        """Who set the restored mode, and the hold (S8).

        A mode stored by a release before this one has no ``set_by``: it counts as set by hand,
        except ``auto``, which is the normal state and holds nothing (S6).
        """
        try:
            set_by = SetBy(data["set_by"])
        except KeyError, ValueError:
            self.set_by = SetBy.HAND
            self.held = mode is not HomeMode.AUTO
            self.held_season = None
            return
        self.set_by = set_by
        self.held = data.get("held") is True and set_by is SetBy.HAND
        self.held_season = _season(data.get("held_season"))

    def owner_to_dict(self) -> dict[str, Any]:
        """``set_by`` and the hold, for the state file."""
        return {
            "set_by": self.set_by.value,
            "held": self.held,
            "held_season": None if self.held_season is None else self.held_season.value,
        }

    # --- the judgement --------------------------------------------------------------------------

    @property
    def streak(self) -> int:
        """The days counted towards the next change of the season."""
        if self.season is Season.HEATING:
            return self.warm
        if self.season is Season.SUMMER:
            return self.cold
        return max(self.warm, self.cold)

    def record(self, items: Iterable[Day | Gap]) -> None:
        """Without a ``summer:`` block: keep the days for ``daily_means``, judge nothing."""
        for item in items:
            if isinstance(item, Day):
                self.days = [*self.days, item][-DAYS_SHOWN:]

    def unconfigured(self, mode: HomeMode) -> Outcome:
        """The ``summer:`` block is gone: its own ``off`` becomes ``auto``, told once, and the
        season and the streaks are forgotten.

        Nothing else would ever switch that ``off`` back, and days that pass without a
        ``summer:`` block are not counted, so a block added again starts as at the first start
        (S4), without a last season that was not unknown. Who set the home mode and the hold
        stay.
        """
        self.season = Season.UNKNOWN
        self.since = None
        self.last_known = None
        self.warm = 0
        self.cold = 0
        self.missing = 0
        self.weather_missing = False
        if mode is not HomeMode.OFF or self.set_by is not SetBy.SUMMER:
            return Outcome()
        return Outcome(
            HomeMode.AUTO,
            (
                Notification(
                    "summer_mode",
                    TITLE,
                    say("summer_unconfigured"),
                ),
            ),
        )

    def _count(self, item: Day | Gap, config: SummerConfig) -> None:
        if isinstance(item, Gap):
            self.missing += item.count
            self.warm = 0
            self.cold = 0
            return
        self.days = [*self.days, item][-DAYS_SHOWN:]
        if item.mean is None:
            self.missing += 1
            self.warm = 0
            self.cold = 0
            return
        self.missing = 0
        self.warm = self.warm + 1 if item.mean >= config.summer_from else 0
        self.cold = self.cold + 1 if item.mean < config.heating_below else 0

    def _season_after(self, config: SummerConfig) -> Season:
        if self.warm >= config.summer_days:
            return Season.SUMMER
        if self.cold >= config.heating_days:
            return Season.HEATING
        if self.missing >= config.missing_days:
            return Season.UNKNOWN
        return self.season

    def judge(
        self,
        items: Iterable[Day | Gap],
        mode: HomeMode,
        config: SummerConfig,
        now: datetime,
    ) -> Outcome:
        """Count the completed days (oldest first) and act on the season (S2 to S7, S9).

        ``items`` is what ``DayMeans.advance`` returned. The home mode changes at most once per
        judgement, and only when the season has changed.

        Several days are judged at once at a start, for the days completed while Home Assistant
        was stopped. Summer that would begin on one of them does not begin when a missing day
        follows it in the same judgement: ``off`` is set only when the last ``summer_days`` days
        were all valid and all warm (S7), and the missing day has ended the streak. The days that
        caused a change are those up to the change, not the last ones judged.
        """
        items = list(items)
        if not items:
            return Outcome()
        before = self.season
        known_before = self.last_known
        missing_before = self.weather_missing
        # Nothing is told about the first day after a first start, which began before the
        # system was there to count it.
        first = not self.days
        cause: list[Day] = []
        for index, item in enumerate(items):
            self._count(item, config)
            season = self._season_after(config)
            if season is self.season:
                continue
            if season is Season.SUMMER and any(map(_missing, items[index + 1 :])):
                continue
            self._set_season(season, now)
            if season is Season.SUMMER:
                cause = self.days[-config.summer_days :]
            elif season is Season.HEATING:
                cause = self.days[-config.heating_days :]
        last = items[-1]
        back = last if isinstance(last, Day) and last.mean is not None else None
        self.weather_missing = back is None and (missing_before or not first)
        notes: list[Notification] = []
        if back is None and not missing_before and not first:
            notes.append(self._missing_note(items))
        elif back is not None and back.mean is not None and missing_before:
            notes.append(
                Notification(
                    "outdoor_temperature",
                    TITLE,
                    say("back", day=day_label(back.label), mean=Num(back.mean, ".1f")),
                )
            )
        new_mode: HomeMode | None = None
        if self.season is not before:
            new_mode, note = self._act(mode, config, known_before, cause)
            if note is not None:
                notes.append(note)
        if new_mode is not None:
            self.set_by = SetBy.SUMMER
            self.held = False
            self.held_season = None
        return Outcome(new_mode, tuple(notes))

    def forecast(
        self,
        days: Sequence[Day],
        mode: HomeMode,
        config: SummerConfig,
        now: datetime,
    ) -> Outcome:
        """S10: the forecast ends summer early, and does nothing else.

        ``days`` are the forecast's means of the running day and the days after it
        (:func:`forecast_means`). While the season is ``summer``, when each of the first
        ``forecast_days`` has a valid mean below ``heating_below``, the season becomes ``heating``
        as by S3, with S5, S6 and S9, and the warm streak starts again, so that summer begins
        again only after ``summer_days`` new measured warm days. Anything else changes nothing:
        the forecast never makes the season ``summer`` or ``unknown``, never ends ``unknown`` and
        counts in no streak.
        """
        wanted = config.forecast_days
        cause = list(days[:wanted])
        if (
            self.season is not Season.SUMMER
            or wanted < 1
            or len(cause) < wanted
            or not all(day.mean is not None and day.mean < config.heating_below for day in cause)
        ):
            return Outcome()
        known_before = self.last_known
        self._set_season(Season.HEATING, now)
        self.warm = 0
        new_mode, note = self._act(mode, config, known_before, cause, forecast=True)
        if new_mode is not None:
            self.set_by = SetBy.SUMMER
            self.held = False
            self.held_season = None
        return Outcome(new_mode, () if note is None else (note,))

    def _set_season(self, season: Season, now: datetime) -> None:
        self.season = season
        self.since = now
        if season is not Season.UNKNOWN:
            self.last_known = season
            # S6: a hold ends when the season becomes different from the last season that was
            # not unknown when the hold was set; an outage in between ends none.
            if self.held and season is not self.held_season:
                self.held = False
                self.held_season = None

    def _act(
        self,
        mode: HomeMode,
        config: SummerConfig,
        known_before: Season | None,
        cause: Sequence[Day],
        *,
        forecast: bool = False,
    ) -> tuple[HomeMode | None, Notification | None]:
        """S5 and S7: what the new season does to the home mode; ``cause``: the days that made
        it summer or the heating season, the forecast's when ``forecast`` (S10)."""
        own_off = mode is HomeMode.OFF and self.set_by is SetBy.SUMMER
        if self.season is Season.SUMMER:
            if mode is HomeMode.AUTO and not self.held:
                return HomeMode.OFF, Notification(
                    "summer_mode",
                    TITLE,
                    say(
                        "summer_off",
                        from_=_degrees(config.summer_from),
                        days=days("row", len(cause)),
                        means=_means(cause),
                    ),
                )
            return None, None
        if self.season is Season.HEATING:
            if forecast:
                reason = say(
                    "forecast_two" if len(cause) > 1 else "forecast_today",
                    below=_degrees(config.heating_below),
                    means=_dated_means(cause),
                    days=days("cold", config.heating_days),
                )
            else:
                reason = say(
                    "measured_cold",
                    below=_degrees(config.heating_below),
                    days=days("row", len(cause)),
                    means=_means(cause),
                )
            if own_off:
                return HomeMode.AUTO, Notification(
                    "summer_mode", TITLE, say("season_on", reason=reason)
                )
            if mode is HomeMode.OFF and known_before is not Season.HEATING:
                return None, Notification(
                    "heating_season", TITLE, say("season_stays_off", reason=reason)
                )
            return None, None
        # S7: missing_days missing days in a row make the season unknown.
        if own_off:
            return HomeMode.AUTO, Notification(
                "season_unknown",
                TITLE,
                say(
                    "unknown_back",
                    missing=days("past", self.missing),
                    days=days("warm", config.summer_days),
                ),
            )
        # The mode is not named: a locked phone shows the message.
        return None, Notification(
            "season_unknown",
            TITLE,
            say("unknown_stays", missing=days("past", self.missing)),
        )

    def _missing_note(self, items: Sequence[Day | Gap]) -> Notification:
        first = next((item for item in items if isinstance(item, Day) and not item.valid), None)
        if first is None:
            what = say("gap")
        else:
            what = say(
                "short_day",
                day=day_label(first.label),
                hours=Num(first.hours, ".1f"),
                length=Num(first.length_hours, "g"),
            )
        return Notification("outdoor_temperature", TITLE, say("missing_day", what=what))

    # --- across a restart -------------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        """The season, the streaks and the last days, for the state file (S8)."""
        return {
            "season": self.season.value,
            "since": None if self.since is None else self.since.isoformat(),
            "last_known": None if self.last_known is None else self.last_known.value,
            "warm": self.warm,
            "cold": self.cold,
            "missing": self.missing,
            "days": [day.to_dict() for day in self.days],
            "weather_missing": self.weather_missing,
        }

    def restore(self, data: object) -> None:
        """The season and the streaks from before a restart."""
        if not isinstance(data, Mapping):
            return
        self.season = _season(data.get("season")) or Season.UNKNOWN
        since = data.get("since")
        try:
            parsed = datetime.fromisoformat(since) if isinstance(since, str) else None
        except ValueError:
            parsed = None
        self.since = parsed if parsed is not None and parsed.tzinfo is not None else None
        self.last_known = _season(data.get("last_known"))
        if self.last_known is Season.UNKNOWN:
            self.last_known = None
        self.warm = _count(data.get("warm"))
        self.cold = _count(data.get("cold"))
        self.missing = _count(data.get("missing"))
        raw_days = data.get("days")
        days = [Day.from_dict(item) for item in raw_days] if isinstance(raw_days, list) else []
        self.days = [day for day in days if day is not None][-DAYS_SHOWN:]
        self.weather_missing = data.get("weather_missing") is True


def _missing(item: Day | Gap) -> bool:
    """A missing day, or a run of them."""
    return isinstance(item, Gap) or item.mean is None


def _season(value: object) -> Season | None:
    try:
        return Season(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _count(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0
