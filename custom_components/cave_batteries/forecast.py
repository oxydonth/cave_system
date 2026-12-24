"""When a battery will be low: the rules, without Home Assistant (concept section 6).

A battery's level is a percentage that moves in steps, with noise and with the temperature, and
its voltage does not fall evenly. So the answer is a rough range or "not known yet", never a date
(see ``outlook``). Everything here works on one battery's :class:`Track`: one reading per day,
the highest, since its battery was put in.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from itertools import pairwise
from statistics import median
from typing import Final

KEEP_DAYS: Final = 180  # readings older than this are forgotten
WINDOW_DAYS: Final = 120  # the fall is judged over this much
MIN_SPAN_DAYS: Final = 28  # less history than this is "not known yet"
MIN_SAMPLES: Final = 14  # days with a reading
MIN_DROP: Final = 10.0  # percentage points: two steps of 5, one of 10
MAX_STEP_SHARE: Final = 0.6  # one fall of more than this share of the whole is no trend
MIN_RATE: Final = 0.02  # points per day; slower is as good as level
RECENT_DAYS: Final = 30
SUDDEN_DAYS: Final = 14  # a fall this new forbids "more than 2 months"
MAX_LATER: Final = 2  # more stored days than this after a reading: the clock is behind
IGNORED_DAYS: Final = 7  # still ignored after this long: it was the stored days that were wrong
SMOOTH: Final = 7
STALE_DAYS: Final = 7  # an older last reading says nothing about now
JUMP: Final = 25.0  # a rise of this much is a new battery
FULL: Final = 95.0
FULL_JUMP: Final = 15.0  # or this much, when it reaches FULL
MONTHS_BEYOND_DAYS: Final = 56  # further off than this is "more than 2 months"
CONFIRM_DAYS: Final = 3  # "soon" on this many days in a row before anything is sent

UNKNOWN: Final = "unknown"
LOW: Final = "low"
WEEKS: Final = "weeks"
MONTHS: Final = "months"

type Sample = tuple[date, float]


@dataclass(frozen=True, slots=True)
class Track:
    """What is kept of one battery: a reading per day of this battery's life, whether nothing
    more is to be told about it in advance (``told``), whether a message named it (``named``),
    and since when it has been "soon"."""

    days: tuple[Sample, ...] = ()
    told: bool = False
    soon: date | None = None
    named: bool = False
    ignored_since: date | None = None  # the first day of readings ignored for stored later days


@dataclass(frozen=True, slots=True)
class Outlook:
    """What can be said: ``kind``, and for ``WEEKS`` how many."""

    kind: str
    weeks: int | None = None


def _is_jump(value: float, before: Sequence[Sample]) -> bool:
    if not before:
        return False
    rise = value - median(v for _, v in before)
    return rise >= JUMP or (value >= FULL and rise >= FULL_JUMP)


def pending(track: Track) -> bool:
    """Whether the newest day's reading looks like a new battery that no second day confirmed."""
    return bool(track.days) and _is_jump(track.days[-1][1], track.days[-4:-1])


def observe(track: Track, day: date, value: float) -> Track:
    """Take one reading. The day keeps its highest, so a cold night lowers nothing. A jump up
    that the next day confirms starts the calculation anew, message and all.

    A clock can be wrong. One or two stored days after ``day`` came from a clock that was ahead
    and are dropped. With more than that ``day`` is taken to be wrong and the reading is ignored;
    when readings are still ignored ``IGNORED_DAYS`` later, the stored days were the wrong ones
    and are dropped.
    Old readings are dropped by the age from the day before the newest, so that a single reading
    from a clock far ahead drops nothing."""
    if sum(1 for sample in track.days if sample[0] > day) > MAX_LATER:
        since = track.ignored_since
        if since is None or since > day:
            return replace(track, ignored_since=day)
        if (day - since).days < IGNORED_DAYS:
            return track
    days = [sample for sample in track.days if sample[0] <= day]
    if days and days[-1][0] == day:
        days[-1] = (day, max(days[-1][1], value))
    else:
        days.append((day, value))
    confirmed = days[-2][0] if len(days) > 1 else day
    days = [sample for sample in days if (confirmed - sample[0]).days < KEEP_DAYS]
    if len(days) >= 3 or (len(days) == 2 and track.days):
        before = days[-5:-2]
        if _is_jump(days[-2][1], before) and _is_jump(days[-1][1], before):
            return Track(days=tuple(days[-2:]))
    return replace(track, days=tuple(days), ignored_since=None)


def _rate(samples: Sequence[Sample]) -> float:
    """The fall in points per day, by least squares; negative for a rise."""
    xs = [day.toordinal() for day, _ in samples]
    ys = [value for _, value in samples]
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    spread = sum((x - mean_x) ** 2 for x in xs)
    if not spread:
        return 0.0
    return -sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True)) / spread


def _smoothed(samples: Sequence[Sample]) -> list[Sample]:
    values = [value for _, value in samples]
    return [
        (day, median(values[max(0, index - SMOOTH + 1) : index + 1]))
        for index, (day, _) in enumerate(samples)
    ]


def outlook(track: Track, today: date, low: float) -> Outlook:
    """How long until the battery is at ``low`` percent. ``UNKNOWN`` unless the readings show a
    real, lasting fall."""
    start = today - timedelta(days=WINDOW_DAYS)
    days = [sample for sample in track.days if start < sample[0] <= today]
    if not days or (today - days[-1][0]).days > STALE_DAYS or pending(track):
        return Outlook(UNKNOWN)
    level = median(value for _, value in days[-3:])
    if days[-1][1] <= low or level <= low:
        return Outlook(LOW)
    if len(days) < MIN_SAMPLES or (days[-1][0] - days[0][0]).days < MIN_SPAN_DAYS:
        return Outlook(UNKNOWN)
    smooth = _smoothed(days)
    drop = median(value for _, value in days[:SMOOTH]) - smooth[-1][1]
    if drop < MIN_DROP:
        return Outlook(UNKNOWN)
    steepest = max(a[1] - b[1] for a, b in pairwise(smooth))
    if steepest > MAX_STEP_SHARE * drop:
        return Outlook(UNKNOWN)
    rate = _rate(smooth)
    if rate < MIN_RATE:
        return Outlook(UNKNOWN)
    # A battery falls faster towards its end: a faster last month counts, if it is a fall itself.
    recent = [s for s in smooth if (days[-1][0] - s[0]).days < RECENT_DAYS]
    if len(recent) >= 10 and recent[0][1] - recent[-1][1] >= MIN_DROP:
        rate = max(rate, _rate(recent))
    left = (level - low) / rate
    if left > MONTHS_BEYOND_DAYS:
        # A cell that holds its level and then ends fast: the long fit still sees the level.
        return Outlook(UNKNOWN if _ends_soon(days, low) else MONTHS)
    return Outlook(WEEKS, max(1, round(left / 7)))


def _ends_soon(days: Sequence[Sample], low: float) -> bool:
    """Whether the readings as they are, not smoothed, fell far enough in the last days to
    reach ``low`` within ``MONTHS_BEYOND_DAYS`` at that pace."""
    newest, level = days[-1]
    recent = [s for s in days if (newest - s[0]).days <= SUDDEN_DAYS]
    fall = recent[0][1] - level
    span = (newest - recent[0][0]).days
    return fall >= MIN_DROP and (level - low) * span <= MONTHS_BEYOND_DAYS * fall


def advise(track: Track, found: Outlook, today: date, ahead_weeks: int) -> tuple[Track, bool]:
    """The track after today's look, and whether to send its message now: once per battery, and
    only after ``CONFIRM_DAYS`` days of "soon". A battery that is low already gets today's "Low
    battery" and nothing in advance."""
    if found.kind == LOW:
        return replace(track, told=True, soon=None), False
    if found.kind != WEEKS or found.weeks is None or found.weeks > ahead_weeks:
        return replace(track, soon=None), False
    if track.told:
        return track, False
    since = track.soon if track.soon is not None and track.soon <= today else today
    if (today - since).days < CONFIRM_DAYS - 1:
        return replace(track, soon=since), False
    return replace(track, told=True, soon=since, named=True), True


def to_data(track: Track) -> dict[str, object]:
    return {
        "days": [[day.isoformat(), value] for day, value in track.days],
        "told": track.told,
        "soon": None if track.soon is None else track.soon.isoformat(),
        "named": track.named,
        "ignored_since": None if track.ignored_since is None else track.ignored_since.isoformat(),
    }


def from_data(data: object) -> Track:
    """What ``to_data`` wrote. Raises on anything else."""
    if not isinstance(data, dict):
        raise TypeError("a track is a mapping")
    days = tuple((date.fromisoformat(day), float(value)) for day, value in data["days"])
    told, named = data["told"], data["named"]
    if not isinstance(told, bool) or not isinstance(named, bool):
        raise TypeError("told and named are true or false")
    soon = data["soon"]
    ignored = data["ignored_since"]
    return Track(
        days,
        told,
        None if soon is None else date.fromisoformat(soon),
        named,
        None if ignored is None else date.fromisoformat(ignored),
    )
