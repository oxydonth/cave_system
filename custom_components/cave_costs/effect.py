"""What did a change bring? Units per degree-day before and after a day, with a range (concept
section 15.6, rules K17 to K29).

Pure: no Home Assistant import, nothing stored. Every answer is computed again from the chains
(the readings), the counters' hours and the configuration, so a corrected reading corrects it.
Nothing here is a sentence: the outcome and its reasons are keys, the figures are values; the
view words them. A percentage of the result appears only with ``less`` or ``more`` (rule K26).
"""

from __future__ import annotations

import math
from bisect import bisect_left
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo
from enum import StrEnum
from statistics import median
from typing import Final

from .counters import Hour, hour_key
from .model import Chain, Link
from .schema import Change, CostsConfig, Radiator

# The figures of rules K17 to K28.
JOIN_DAYS: Final = 28
SETTLE: Final = (3, 7)
PIECE_DAYS: Final = 7
FULL_DAYS: Final = 56
MOST_DAYS: Final = 100
REACH_DAYS: Final = 180
MIN_DAYS: Final = 14
LOOKS: Final = (14, 28, 56)
HEATING: Final = 5.0
"""Degree-days a day on average below which a piece does not count."""
KNOWN_SHARE: Final = 0.9
DAY_SHARE: Final = 0.5
"""The share of a day's hours that must be real for the day to have a mean at all."""
INSIDE: Final = (20.0, 13.0)
"""The two temperatures inside the weather is computed from (K22)."""
LEAST_DEGREES: Final = 1.0
"""What a day of heating counts at least from the lower of them, so that a mild side stays a
wide range and never a division by nothing."""
HEATING_LIMIT: Final = 15.0
UPS_AND_DOWNS: Final = ((56, 0.13), (28, 0.15), (0, 0.20))
"""The usual ups and downs of a home, from 56, 28 and 14 days on (K22); its own quiet pairs can
only widen them."""
QUIET_PAIRS: Final = 10
QUIET_QUANTILE: Final = 0.8
"""The value that eight of ten of the home's quiet pairs stay below counts."""
NO_WITNESS_MORE: Final = 0.10
WITNESSES: Final = 3
FACTOR_DOUBT: Final = 1.3
EXCHANGE_DOUBT: Final = 1.5
"""The same for a radiator with different allocators, for each one that no bill confirms: how the
new one counts beside the old one is only what the file says. Where a bill confirms one of them,
the doubt about the pair lies on the other alone, so that one is tried by the square."""
AWAY_RESERVATION: Final = 0.10
AWAY_TOO_MUCH: Final = 0.25
TARGET_STEADY: Final = 0.5
HOURS_STEADY: Final = 1.0
SETPOINT_MOVED: Final = 0.25
FEWEST_UNITS: Final = 3.0
"""A stretch with fewer units before is no measure for a witness or a quiet pair."""
DISPLAY_STEP: Final = 1.0
"""Units a display's whole numbers may be off at each edge of a run of pieces."""
AWAY_REASONS: Final = ("away", "holiday")


class Outcome(StrEnum):
    """The state of ``sensor.cave_costs_changes``: the newest change's result."""

    WAITING = "waiting"
    LESS = "less"
    MORE = "more"
    CANNOT_TELL = "cannot_tell"


class Reason(StrEnum):
    """Why there is no ``less`` or ``more``. ``None`` in a result that has one."""

    # With ``waiting``.
    NOT_YET = "not_yet"
    """Before the first look; ``next_look`` is the date from which a reading helps."""
    REFERENCE_VALUE_MISSING = "reference_value_missing"
    """A reference-date value is not entered; ``radiator`` names it."""
    UNITS_UNKNOWN = "units_unknown"
    """The units of a radiator are not known otherwise (readings go down); ``radiator`` names it."""
    READING_MISSING = "reading_missing"
    """A radiator of the change was not read when the others were; ``radiator`` names it."""
    # With ``cannot_tell``.
    TOO_SMALL = "too_small"
    """Too small to be seen here; points to the calculator. ``smallest_percent`` says from about
    which size a change would show."""
    OTHER_ROOMS_TOO = "other_rooms_too"
    """The other rooms changed the same way, so the building or the season may be the cause."""
    FACTOR_UNKNOWN = "factor_unknown"
    """A rating factor is not known; ``radiator`` names it."""
    OUTDOOR_UNKNOWN = "outdoor_unknown"
    """The outdoor temperature is known for less than nine tenths of a side's days."""
    NO_HEATING_BEFORE = "no_heating_before"
    """Before the change there was (nearly) no heating to compare with."""
    TOO_LITTLE_BEFORE = "too_little_before"
    """Less than 14 days of readings before the change."""
    TOO_LITTLE_AFTER = "too_little_after"
    """The next change or 180 days came before 14 days of readings after this one."""
    AWAY = "away"
    """The heating was turned down (``away``, ``holiday``) on far more days of one side."""


class NoWitness(StrEnum):
    """Why there is no witness among the other rooms (the range is then 10 points wider)."""

    FEW_ROOMS = "few_rooms"
    """Fewer than three other rooms can serve as a witness."""
    WHOLE_FLAT = "whole_flat"
    """The change is of every room."""


@dataclass(frozen=True, slots=True)
class Side:
    """The pieces of one side, before or after the change."""

    first: date
    last: date
    """The days of the first and the last reading used."""
    days: int
    """The days of the pieces that count."""
    units: float
    """The units of the radiators on those pieces."""
    raw: bool
    """``units`` are raw display units, not rated ones (a scale or factor is unknown)."""
    degree_days: float
    """From 20 °C inside (rule K19)."""


@dataclass(frozen=True, slots=True)
class RadiatorFigure:
    """One radiator of the change, as information only (rule K21)."""

    radiator: str
    name: str
    room: str
    units_before: float | None
    units_after: float | None
    """Raw display units on each side's pieces."""
    percent: int | None
    """Its own change of units per degree-day, only with ``less`` or ``more`` and only when it
    counted something before."""


@dataclass(frozen=True, slots=True)
class Witness:
    """A room without a change that serves as a witness (rule K23)."""

    room: str
    percent: int | None
    """Its change of units per degree-day, only with ``less`` or ``more``."""


@dataclass(frozen=True, slots=True)
class RoomConditions:
    """What else was different in a room of the change (rule K27). ``None`` where the stored
    hours do not say."""

    room: str
    target_before: float | None
    target_after: float | None
    """The mean target while the radiators were wanted on, in °C."""
    on_hours_before: float | None
    on_hours_after: float | None
    """Hours a day with the radiators wanted on."""
    comfort_before: float | None
    comfort_after: float | None
    eco_before: float | None
    eco_after: float | None
    away_share_before: float | None
    away_share_after: float | None
    """The share of the time (0 to 1) in ``away`` or ``holiday``."""
    comfort_moved: bool = False
    eco_moved: bool = False
    hours_moved: bool = False


@dataclass(frozen=True, slots=True)
class Result:
    """The answer for one change (or for changes less than 28 days apart, joined, rule K17)."""

    days: tuple[date, ...]
    """The days of the change or changes, ascending."""
    what: tuple[str, ...]
    """One per entry, in the order of ``days``."""
    rooms: tuple[str, ...]
    """Room ids; every room with a radiator for a change of the whole flat."""
    whole_flat: bool
    outcome: Outcome
    reason: Reason | None = None
    radiator: str | None = None
    """The radiator's name, for the reasons that name one."""
    low: int | None = None
    high: int | None = None
    """The range of the change of units per degree-day in whole percent, rounded outward, signed
    (-30 to -12: 12 to 30 % less). Only with ``less`` or ``more``."""
    smallest_percent: int | None = None
    """With ``too_small``: a change of less than about this many percent does not show."""
    final: bool = False
    """No later reading can change the answer (rule K25); ``cannot_tell`` that is not final
    reads "yet"."""
    next_look: date | None = None
    """The date from which a reading gives the next look; ``None`` once ``final``."""
    look_days: int | None = None
    """The look the answer is from: 14, 28 or 56 days after the change."""
    before: Side | None = None
    after: Side | None = None
    apart_days: int | None = None
    """Days between the end of *before* and the start of *after* (the pieces that count)."""
    radiators: tuple[RadiatorFigure, ...] = ()
    witnesses: tuple[Witness, ...] = ()
    witness_percent: int | None = None
    """The middle witness's change, only with ``less`` or ``more``."""
    no_witness: NoWitness | None = None
    """``None`` when at least three witnesses counted, or no comparison was made."""
    flat_low: int | None = None
    flat_high: int | None = None
    """"About ``flat_low`` to ``flat_high`` of 100 units of the flat" less (with ``more``:
    more), both positive, if the other rooms stay as they are (rule K28)."""
    conditions: tuple[RoomConditions, ...] = ()
    away_reservation: bool = False
    """The share in ``away`` or ``holiday`` differs by more than a tenth: a reservation."""


# --- Changes (rule K17) -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Group:
    days: tuple[date, ...]
    what: tuple[str, ...]
    rooms: frozenset[str]
    whole: bool


def _groups(config: CostsConfig, changes: Sequence[Change]) -> list[_Group]:
    """Changes of one room less than 28 days apart are one change."""
    every = frozenset(radiator.room for radiator in config.radiators)
    groups: list[list[Change]] = []
    for change in sorted(changes, key=lambda entry: entry.day):
        rooms = frozenset(change.rooms) or every
        joined = [change]
        kept: list[list[Change]] = []
        for group in groups:
            near = any(
                (change.day - other.day).days < JOIN_DAYS
                and rooms & (frozenset(other.rooms) or every)
                for other in group
            )
            if near:
                joined = group + joined
            else:
                kept.append(group)
        groups = [*kept, sorted(joined, key=lambda entry: entry.day)]
    found: list[_Group] = []
    for group in groups:
        whole = any(not entry.rooms for entry in group)
        covered = every if whole else frozenset(r for entry in group for r in entry.rooms)
        found.append(
            _Group(
                tuple(entry.day for entry in group),
                tuple(entry.what for entry in group),
                covered,
                whole or covered >= every,
            )
        )
    return found


# --- Readings -----------------------------------------------------------------------------------

type _Key = tuple[str, float | None, str]
"""Units that may be added up: the radiator, its weight (rated units per displayed one; ``None``
while unknown) and, while it is unknown, the allocator's serial number."""


@dataclass(frozen=True, slots=True)
class _Step:
    start: datetime
    end: datetime
    key: _Key
    confirmed: bool
    raw: float | None
    reference: bool
    """Why ``raw`` is unknown is a missing reference-date value."""


class _Series:
    """A radiator's readings by day and what its display counted between them."""

    def __init__(
        self, config: CostsConfig, radiator: Radiator, chain: Chain, today: date, tz: tzinfo
    ) -> None:
        self.readings: dict[date, Link] = {}
        for link in chain.readings:
            day = link.at.astimezone(tz).date()
            if day <= today:
                self.readings[day] = link
        confirmed = {
            (line.serial, line.factor) for bill in config.bills for line in bill.allocators
        }
        self.steps: list[_Step] = []
        for step in chain.steps:
            rating = radiator.rating_on(step.device.start)
            serial = step.device.serial
            weight: float | None = None
            sure = True
            if rating.scale == "product":
                weight = 1.0
            elif rating.scale == "unit" and rating.factor is not None:
                weight = float(rating.factor)
                sure = (serial, rating.factor) in confirmed
            key = (radiator.id, weight, "" if weight is not None and sure else serial)
            self.steps.append(
                _Step(
                    step.start,
                    step.end,
                    key,
                    sure,
                    None if step.raw is None else float(step.raw),
                    getattr(step.problem, "key", None) == "no_reference",
                )
            )
        self.starts = [step.start for step in self.steps]

    def between(self, start: datetime, end: datetime) -> list[_Step]:
        found: list[_Step] = []
        for step in self.steps[bisect_left(self.starts, start) :]:
            if step.end > end:
                break
            found.append(step)
        return found


# --- The weather and the hours (rule K19) -----------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Weather:
    degree_days: tuple[float, float]
    """From 20 °C and from 13 °C inside, of a day with this day's temperature."""
    known: float
    """The share of the day for which the temperature is real."""


def _keys(day: date, tz: tzinfo) -> range:
    first = datetime.combine(day, time(0), tzinfo=tz)
    last = datetime.combine(day + timedelta(days=1), time(0), tzinfo=tz)
    return range(hour_key(first), hour_key(last))


def _real_hours(
    hours: Mapping[str, Mapping[int, Hour]], day: date, tz: tzinfo
) -> tuple[float, float]:
    """The real hours of a day, of any room, and their temperatures times their hours."""
    seen = total = 0.0
    rooms = list(hours.values())
    for key in _keys(day, tz):
        for records in rooms:
            record = records.get(key)
            if record is not None and record.seen and record.real >= record.seen - 1e-6:
                seen += record.seen
                total += record.outdoor_sum
                break
    return seen, total


def _degree_days(mean: float) -> tuple[float, float]:
    if mean >= HEATING_LIMIT:
        return 0.0, 0.0
    return INSIDE[0] - mean, max(INSIDE[1] - mean, LEAST_DEGREES)


def _weather(config: CostsConfig, day: date, real: tuple[float, float], tz: tzinfo) -> _Weather:
    """The outdoor entity's hours or the month the owner entered; never the table's means."""
    seen, total = real
    share = min(seen / len(_keys(day, tz)), 1.0)
    month = config.outdoor.months.get((day.year, day.month))
    if month is not None and (config.outdoor.entity is None or share < KNOWN_SHARE):
        if month.mean is not None:
            return _Weather(_degree_days(float(month.mean)), 1.0)
        assert month.degree_days is not None  # noqa: S101  (a month has one or the other)
        following = (day.replace(day=1) + timedelta(days=32)).replace(day=1)
        per_day = float(month.degree_days) / (following - day.replace(day=1)).days
        lower = max(per_day - (INSIDE[0] - INSIDE[1]), LEAST_DEGREES) if per_day else 0.0
        return _Weather((per_day, lower), 1.0)
    if share < DAY_SHARE:
        return _Weather((0.0, 0.0), 0.0)
    return _Weather(_degree_days(total / seen), share)


@dataclass(frozen=True, slots=True)
class _Day:
    """A room's counted hours of one local day."""

    seen: float = 0.0
    on: float = 0.0
    target_sum: float = 0.0
    target_hours: float = 0.0
    comfort_sum: float = 0.0
    comfort_hours: float = 0.0
    eco_sum: float = 0.0
    eco_hours: float = 0.0
    away: float = 0.0


@dataclass(frozen=True, slots=True)
class _Conditions:
    target: float | None
    on: float | None
    comfort: float | None
    eco: float | None
    away: float | None
    covered: float
    """The share of the days' hours that were counted."""


# --- Pieces (rule K18) ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Piece:
    first: date
    last: date
    start: datetime
    end: datetime
    days: float
    known: float
    """Days of it with a real temperature."""
    degree_days: tuple[float, float]
    """Of the known days."""

    @property
    def filled(self) -> tuple[float, float]:
        """The missing days take the mean of the others of the piece."""
        scale = self.days / self.known if self.known else 0.0
        return self.degree_days[0] * scale, self.degree_days[1] * scale

    @property
    def heating(self) -> bool:
        return self.known > 0 and self.degree_days[0] / self.known >= HEATING

    @property
    def usable(self) -> bool:
        """Heating, or with no temperature at all, which the share of known days judges."""
        return self.heating or not self.known


@dataclass(frozen=True, slots=True)
class _Units:
    """What the radiators of a set counted over some stretches."""

    by_key: dict[_Key, float]
    confirmed: dict[_Key, bool]
    problem: tuple[Radiator, bool] | None
    """The radiator whose units are unknown, and whether a reference-date value is why."""

    def radiator(self, radiator: str) -> dict[_Key, float]:
        return {key: value for key, value in self.by_key.items() if key[0] == radiator}

    def raw(self, radiator: str) -> float:
        return sum(self.radiator(radiator).values())


@dataclass(frozen=True, slots=True)
class _Compared:
    """The ratio of units after to units before, weather not yet taken out."""

    low: float
    high: float
    middle: float


def _weighted(pairs: Sequence[tuple[float, float, float, float]], upper: bool) -> float | None:
    """The largest (or smallest) sum of w*after over sum of w*before with each w between its two
    bounds (Dinkelbach's method); ``None`` when there is no bound. ``pairs``: (least w, most w,
    after, before)."""
    ratio = 0.0
    for _ in range(64):
        after = before = 0.0
        for least, most, a, b in pairs:
            weight = most if (a - ratio * b > 0) == upper else least
            after += weight * a
            before += weight * b
        if before <= 0:
            return None if after > 0 else 0.0
        found = after / before
        if abs(found - ratio) < 1e-12:
            return found
        ratio = found
    return ratio


def _bounds(
    key: _Key, confirmed: Mapping[_Key, bool], doubt: float = FACTOR_DOUBT
) -> tuple[float, float]:
    """A weight as it is when a bill confirms it, else tried ``doubt`` times larger and
    smaller."""
    weight = key[1] if key[1] is not None else 1.0
    if key[1] is None or confirmed.get(key, True):
        return weight, weight
    return weight / doubt, weight * doubt


def _compare(
    radiators: Sequence[Radiator], before: _Units, after: _Units, edges: tuple[float, float]
) -> _Compared | str:
    """The ratio of rules K20 and K21, or the name of the radiator whose factor is missing (empty
    when nothing was counted to compare with). ``edges`` is the display's doubt in units, per
    side."""
    keys = {
        radiator.id: sorted(
            set(before.radiator(radiator.id)) | set(after.radiator(radiator.id)),
            key=lambda key: (key[1] or 0.0, key[2]),
        )
        for radiator in radiators
    }
    unknown = [r for r in radiators if any(key[1] is None for key in keys[r.id])]
    confirmed = {**before.confirmed, **after.confirmed}

    def pairs(ids: Sequence[str], sign: int) -> list[tuple[float, float, float, float]]:
        found: list[tuple[float, float, float, float]] = []
        for radiator_id in ids:
            doubt = FACTOR_DOUBT
            if len(keys[radiator_id]) > 1:
                sure = any(confirmed.get(key, True) for key in keys[radiator_id])
                doubt = EXCHANGE_DOUBT**2 if sure else EXCHANGE_DOUBT
            for key in keys[radiator_id]:
                least, most = _bounds(key, confirmed, doubt)
                a = after.by_key.get(key)
                b = before.by_key.get(key)
                found.append(
                    (
                        least,
                        most,
                        0.0 if a is None else max(a + sign * edges[1], 0.0),
                        0.0 if b is None else max(b - sign * edges[0], 0.0),
                    )
                )
        return found

    def nominal(ids: Sequence[str]) -> float | None:
        a = sum((key[1] or 1.0) * after.by_key.get(key, 0.0) for i in ids for key in keys[i])
        b = sum((key[1] or 1.0) * before.by_key.get(key, 0.0) for i in ids for key in keys[i])
        return a / b if b > 0 else None

    # An exchange that brought another factor or scale needs both (rule K20).
    for radiator in unknown:
        if len(keys[radiator.id]) > 1:
            return radiator.name
    together = not unknown or len(radiators) == 1
    sets = [[r.id for r in radiators]] if together else [[r.id] for r in radiators]
    lows: list[float] = []
    highs: list[float] = []
    middles: list[float] = []
    for ids in sets:
        if not together and not before.raw(ids[0]) and not after.raw(ids[0]):
            continue
        low = _weighted(pairs(ids, -1), upper=False)
        high = _weighted(pairs(ids, 1), upper=True)
        middle = nominal(ids)
        if low is None or high is None:
            return "" if together else unknown[0].name
        lows.append(low)
        highs.append(high)
        if middle is not None:
            middles.append(middle)
    if not middles:
        return ""
    return _Compared(min(lows), max(highs), median(middles))


def _runs(pieces: Sequence[_Piece]) -> list[tuple[_Piece, _Piece]]:
    """The first and last piece of each unbroken stretch."""
    found: list[tuple[_Piece, _Piece]] = []
    for piece in sorted(pieces, key=lambda entry: entry.start):
        if found and found[-1][1].end == piece.start:
            found[-1] = (found[-1][0], piece)
        else:
            found.append((piece, piece))
    return found


def _windows(pieces: Sequence[_Piece]) -> list[tuple[date, date]]:
    return [(first.first, last.last) for first, last in _runs(pieces)]


def _total(pieces: Sequence[_Piece], inside: int) -> float:
    return sum(piece.filled[inside] for piece in pieces)


def _length(pieces: Sequence[_Piece]) -> int:
    return round(sum(piece.days for piece in pieces))


def _days_of(pieces: Sequence[_Piece]) -> list[date]:
    found: list[date] = []
    for piece in pieces:
        day = piece.first
        while day < piece.last:
            found.append(day)
            day += timedelta(days=1)
    return found


def _known_enough(pieces: Sequence[_Piece]) -> bool:
    days = sum(piece.days for piece in pieces)
    return days > 0 and sum(piece.known for piece in pieces) / days >= KNOWN_SHARE - 1e-9


# --- One evaluation -----------------------------------------------------------------------------


class _Run:
    def __init__(
        self,
        config: CostsConfig,
        groups: Sequence[_Group],
        chains: Mapping[str, Chain],
        hours: Mapping[str, Mapping[int, Hour]],
        today: date,
        tz: tzinfo,
    ) -> None:
        self.config = config
        self.groups = groups
        self.hours = hours
        self.today = today
        self.tz = tz
        self.series = {
            radiator.id: _Series(config, radiator, chains[radiator.id], today, tz)
            for radiator in config.radiators
            if radiator.id in chains
        }
        self.rooms: dict[str, list[Radiator]] = {}
        for radiator in config.radiators:
            self.rooms.setdefault(radiator.room, []).append(radiator)
        self.weather: dict[date, _Weather] = {}
        self.room_days: dict[tuple[str, date], _Day] = {}
        self.quiet: dict[int, list[tuple[date, float]]] = {}
        self.read_days: dict[tuple[str, ...], list[date]] = {}

    # --- weather and hours ----------------------------------------------------------------------

    def day_weather(self, day: date) -> _Weather:
        found = self.weather.get(day)
        if found is None:
            real = _real_hours(self.hours, day, self.tz)
            found = self.weather[day] = _weather(self.config, day, real, self.tz)
        return found

    def room_day(self, room: str, day: date) -> _Day:
        cached = self.room_days.get((room, day))
        if cached is not None:
            return cached
        records = self.hours.get(room, {})
        seen = on = target_sum = target_hours = away = 0.0
        comfort_sum = comfort_hours = eco_sum = eco_hours = 0.0
        for key in _keys(day, self.tz):
            record = records.get(key)
            if record is None:
                continue
            seen += record.seen
            on += record.on
            for reason, (hours, total) in record.reasons.items():
                target_hours += hours
                target_sum += total
                if reason in AWAY_REASONS:
                    away += hours
            known = record.setpoints.get("comfort")
            if known:
                comfort_hours += known[0]
                comfort_sum += known[1]
            known = record.setpoints.get("eco")
            if known:
                eco_hours += known[0]
                eco_sum += known[1]
        found = _Day(
            seen,
            on,
            target_sum,
            target_hours,
            comfort_sum,
            comfort_hours,
            eco_sum,
            eco_hours,
            away,
        )
        self.room_days[(room, day)] = found
        return found

    def conditions(self, room: str, days: Sequence[date]) -> _Conditions:
        found = [self.room_day(room, day) for day in days]
        seen = sum(d.seen for d in found)
        hours = sum(len(_keys(day, self.tz)) for day in days)

        def mean(total: float, weight: float) -> float | None:
            return total / weight if weight else None

        return _Conditions(
            mean(sum(d.target_sum for d in found), sum(d.target_hours for d in found)),
            sum(d.on for d in found) / seen * 24 if seen else None,
            mean(sum(d.comfort_sum for d in found), sum(d.comfort_hours for d in found)),
            mean(sum(d.eco_sum for d in found), sum(d.eco_hours for d in found)),
            sum(d.away for d in found) / seen if seen else None,
            seen / hours if hours else 0.0,
        )

    # --- readings -------------------------------------------------------------------------------

    def occasions(self, radiators: Sequence[Radiator]) -> list[date]:
        """The days on which every one of the radiators was read."""
        ids = tuple(radiator.id for radiator in radiators)
        found = self.read_days.get(ids)
        if found is None:
            common: set[date] | None = None
            for radiator_id in ids:
                series = self.series.get(radiator_id)
                days = set(series.readings) if series else set()
                common = days if common is None else common & days
            found = self.read_days[ids] = sorted(common or ())
        return found

    def piece(self, radiators: Sequence[Radiator], first: date, last: date) -> _Piece:
        link = self.series[radiators[0].id].readings
        start, end = link[first].at, link[last].at
        begins = start.astimezone(self.tz).replace(tzinfo=None)
        ends = end.astimezone(self.tz).replace(tzinfo=None)
        known = warm = cool = 0.0
        day = first
        while day <= last:
            midnight = datetime.combine(day, time(0))
            share = (min(ends, midnight + timedelta(days=1)) - max(begins, midnight)) / timedelta(
                days=1
            )
            weather = self.day_weather(day)
            weight = max(share, 0.0) * weather.known
            known += weight
            warm += weight * weather.degree_days[0]
            cool += weight * weather.degree_days[1]
            day += timedelta(days=1)
        return _Piece(
            first, last, start, end, (ends - begins) / timedelta(days=1), known, (warm, cool)
        )

    def pieces(
        self, radiators: Sequence[Radiator], days: Sequence[date], backwards: bool
    ) -> list[_Piece]:
        """The reading days, given from the change outwards, joined to pieces of at least 7
        days."""
        found: list[_Piece] = []
        if not days:
            return found
        anchor = days[0]
        for day in days[1:]:
            if abs((day - anchor).days) < PIECE_DAYS:
                continue
            first, last = (day, anchor) if backwards else (anchor, day)
            found.append(self.piece(radiators, first, last))
            anchor = day
            if abs((anchor - days[0]).days) > REACH_DAYS:
                break
        return found

    def units(self, radiators: Sequence[Radiator], windows: Sequence[tuple[date, date]]) -> _Units:
        by_key: dict[_Key, float] = {}
        confirmed: dict[_Key, bool] = {}
        problem: tuple[Radiator, bool] | None = None
        for radiator in radiators:
            series = self.series[radiator.id]
            for first, last in windows:
                for step in series.between(series.readings[first].at, series.readings[last].at):
                    if step.raw is None:
                        if problem is None or (step.reference and not problem[1]):
                            problem = (radiator, step.reference)
                        continue
                    by_key[step.key] = by_key.get(step.key, 0.0) + step.raw
                    confirmed[step.key] = step.confirmed
        return _Units(by_key, confirmed, problem)

    # --- the sides ------------------------------------------------------------------------------

    def neighbours(self, group: _Group) -> tuple[date | None, date | None]:
        """The last day of the rooms' previous change and the first of their next one."""
        previous = [
            other.days[-1]
            for other in self.groups
            if other.rooms & group.rooms and other.days[-1] < group.days[0]
        ]
        following = [
            other.days[0]
            for other in self.groups
            if other.rooms & group.rooms and other.days[0] > group.days[-1]
        ]
        return max(previous, default=None), min(following, default=None)

    def before(
        self, radiators: Sequence[Radiator], change: date, previous: date | None
    ) -> tuple[list[_Piece], Reason | None]:
        """The pieces nearest before the change, or why they do not do."""
        days = [
            day
            for day in self.occasions(radiators)
            if day <= change and (previous is None or day >= previous)
        ]
        near: list[_Piece] = []
        chosen: list[_Piece] = []
        for piece in self.pieces(radiators, days[::-1], backwards=True):
            if (change - piece.first).days > REACH_DAYS:
                break
            if piece.usable and _length([*chosen, piece]) > MOST_DAYS:
                break
            near.append(piece)
            if piece.usable:
                chosen.append(piece)
            if _length(chosen) >= FULL_DAYS:
                break
        if _length(chosen) >= MIN_DAYS:
            if not _known_enough(chosen):
                return chosen, Reason.OUTDOOR_UNKNOWN
            return [piece for piece in chosen if piece.known], None
        if _length(near) >= MIN_DAYS:
            if not _known_enough(near):
                return near, Reason.OUTDOOR_UNKNOWN
            return near, Reason.NO_HEATING_BEFORE
        return near, Reason.TOO_LITTLE_BEFORE

    def after(
        self, radiators: Sequence[Radiator], change: date, following: date | None
    ) -> tuple[list[_Piece], int | None, date | None]:
        """The pieces of the last look reached (else all there are), that look, and the first
        reading of the side."""
        days = [
            day
            for day in self.occasions(radiators)
            if day >= change and (following is None or day <= following)
        ]
        if not days:
            return [], None, None
        low, high = (change + timedelta(days=settle) for settle in SETTLE)
        start = next((day for day in days if low <= day <= high), days[0])
        chosen: list[_Piece] = []
        look: int | None = None
        reached: list[_Piece] = []
        for piece in self.pieces(radiators, days[days.index(start) :], backwards=False):
            if (piece.last - change).days > REACH_DAYS:
                break
            if not piece.usable:
                continue
            if _length([*chosen, piece]) > MOST_DAYS:
                break
            chosen.append(piece)
            passed = [target for target in LOOKS if _length(chosen) >= target]
            if passed and passed[-1] != look:
                look, reached = passed[-1], list(chosen)
            if look == LOOKS[-1]:
                break
        return (reached if look else chosen), look, start

    def missing(
        self, radiators: Sequence[Radiator], first: date, last: date, needed: int
    ) -> Radiator | None:
        """The radiator that keeps the others' readings from ``first`` to ``last`` from
        spanning ``needed`` days."""
        if len(radiators) < 2:
            return None
        own = [day for day in self.occasions(radiators) if first <= day <= last]
        have = (own[-1] - own[0]).days if own else 0
        if have >= needed:
            return None
        for radiator in radiators:
            others = [other for other in radiators if other is not radiator]
            days = [day for day in self.occasions(others) if first <= day <= last]
            if days and (days[-1] - days[0]).days >= needed:
                return radiator
        return None

    # --- witnesses, quiet pairs, the flat -------------------------------------------------------

    def close_to(
        self, radiators: Sequence[Radiator], windows: Sequence[tuple[date, date]]
    ) -> list[tuple[date, date]] | None:
        """The radiators' own reading days at most 2 days from the ends of each window."""
        days = self.occasions(radiators)
        found: list[tuple[date, date]] = []
        for window in windows:
            edges: list[date] = []
            for wanted in window:
                index = bisect_left(days, wanted - timedelta(days=2))
                close = [d for d in days[index : index + 5] if abs((d - wanted).days) <= 2]
                if not close:
                    return None
                edges.append(min(close, key=lambda day: abs((day - wanted).days)))
            if edges[0] >= edges[1]:
                return None
            found.append((edges[0], edges[1]))
        return found

    def room_ratio(
        self,
        radiators: Sequence[Radiator],
        before: Sequence[tuple[date, date]],
        after: Sequence[tuple[date, date]],
    ) -> float | None:
        """A room's units per degree-day after over before, for a witness or a quiet pair."""
        sides: list[_Units] = []
        weather: list[float] = []
        for windows in (before, after):
            units = self.units(radiators, windows)
            if units.problem is not None:
                return None
            pieces = [self.piece(radiators, first, last) for first, last in windows]
            if not _known_enough(pieces) or not all(piece.heating for piece in pieces):
                return None
            sides.append(units)
            weather.append(_total(pieces, 0))
        if sum(sides[0].by_key.values()) < FEWEST_UNITS:
            return None
        compared = _compare(radiators, sides[0], sides[1], (0.0, 0.0))
        if isinstance(compared, str):
            return None
        return compared.middle * weather[0] / weather[1]

    def witnesses(
        self, group: _Group, before: Sequence[_Piece], after: Sequence[_Piece]
    ) -> list[tuple[str, float]]:
        first = min(piece.first for piece in before)
        last = max(piece.last for piece in after)
        found: list[tuple[str, float]] = []
        for room, radiators in self.rooms.items():
            if room in group.rooms or any(
                room in other.rooms and any(first < day < last for day in other.days)
                for other in self.groups
            ):
                continue
            old = self.close_to(radiators, _windows(before))
            new = self.close_to(radiators, _windows(after))
            if old is None or new is None:
                continue
            then = self.conditions(room, _days_of(before))
            now = self.conditions(room, _days_of(after))
            if then.covered < KNOWN_SHARE or now.covered < KNOWN_SHARE:
                continue
            if then.on is None or now.on is None:
                continue
            if abs(now.on - then.on) >= HOURS_STEADY:
                continue
            if (then.target is None) != (now.target is None):
                continue
            if (
                then.target is not None
                and now.target is not None
                and abs(now.target - then.target) >= TARGET_STEADY
            ):
                continue
            ratio = self.room_ratio(radiators, old, new)
            if ratio is not None:
                found.append((room, ratio))
        return found

    def quiet_pairs(self, length: int) -> list[tuple[date, float]]:
        """Neighbouring stretches of one room without a change: when the later one ended, and by
        how much its units per degree-day differed from the earlier one's."""
        found = self.quiet.get(length)
        if found is not None:
            return found
        found = self.quiet[length] = []
        for room, radiators in self.rooms.items():
            changed = [day for group in self.groups if room in group.rooms for day in group.days]
            days = self.occasions(radiators)
            edges = days[:1]
            for day in days[1:]:
                if (day - edges[-1]).days >= length:
                    edges.append(day)
            for first, middle, last in zip(edges, edges[1:], edges[2:], strict=False):
                if (last - first).days > 4 * length + 2 * PIECE_DAYS:
                    continue
                if any(first < day < last for day in changed):
                    continue
                ratio = self.room_ratio(radiators, [(first, middle)], [(middle, last)])
                if ratio is not None:
                    found.append((last, abs(ratio - 1)))
        return found

    def ups_and_downs(self, shorter: int, until: date) -> float:
        usual = next(value for days, value in UPS_AND_DOWNS if shorter >= days)
        length = next((days for days in reversed(LOOKS) if shorter >= days), LOOKS[0])
        values = sorted(value for last, value in self.quiet_pairs(length) if last <= until)
        if len(values) >= QUIET_PAIRS:
            usual = max(usual, values[math.ceil(QUIET_QUANTILE * len(values)) - 1])
        return usual

    def flat_share(self, group: _Group, before: Sequence[_Piece]) -> tuple[float, float] | None:
        """The least and the most the rooms of the change may have been of the flat's units
        before; ``None`` without every scale, factor and reading."""
        own = [0.0, 0.0]
        rest = [0.0, 0.0]
        for room, radiators in self.rooms.items():
            windows = self.close_to(radiators, _windows(before))
            if windows is None:
                return None
            units = self.units(radiators, windows)
            if units.problem is not None:
                return None
            if any(s.key[1] is None for r in radiators for s in self.series[r.id].steps):
                return None
            side = own if room in group.rooms else rest
            for key, value in units.by_key.items():
                least, most = _bounds(key, units.confirmed)
                side[0] += least * value
                side[1] += most * value
        if own[0] + rest[1] <= 0 or own[1] + rest[0] <= 0:
            return None
        return own[0] / (own[0] + rest[1]), own[1] / (own[1] + rest[0])

    # --- the result -----------------------------------------------------------------------------

    def result(self, group: _Group) -> Result:
        rooms = tuple(room.id for room in self.config.rooms if room.id in group.rooms)
        radiators = [r for r in self.config.radiators if r.room in group.rooms]

        def answer(outcome: Outcome, reason: Reason | None, **values: object) -> Result:
            return Result(
                group.days,
                group.what,
                rooms,
                group.whole,
                outcome,
                reason,
                **values,  # type: ignore[arg-type]
            )

        def waiting(reason: Reason, **values: object) -> Result:
            return answer(Outcome.WAITING, reason, **values)

        def final(reason: Reason, **values: object) -> Result:
            return answer(Outcome.CANNOT_TELL, reason, final=True, **values)

        first_change, last_change = group.days[0], group.days[-1]
        previous, following = self.neighbours(group)
        deadline = last_change + timedelta(days=REACH_DAYS)
        if following is not None:
            deadline = min(deadline, following)
        if self.today <= first_change:
            return waiting(Reason.NOT_YET, next_look=last_change + timedelta(days=MIN_DAYS))
        unread = [r for r in radiators if r.id not in self.series or not self.series[r.id].readings]
        if unread:
            expected = last_change + timedelta(days=MIN_DAYS)
            return waiting(Reason.READING_MISSING, radiator=unread[0].name, next_look=expected)

        before, why = self.before(radiators, first_change, previous)
        if why is not None:
            earliest = previous or first_change - timedelta(days=REACH_DAYS)
            absent = self.missing(radiators, earliest, first_change, MIN_DAYS)
            if why is Reason.TOO_LITTLE_BEFORE and absent is not None:
                return final(Reason.READING_MISSING, radiator=absent.name)
            return final(why)

        after, look, start = self.after(radiators, last_change, following)
        units_before = self.units(radiators, [(p.first, p.last) for p in before])
        units_after = self.units(radiators, [(p.first, p.last) for p in after])
        problem = units_before.problem or units_after.problem
        if problem is not None:
            reason = Reason.REFERENCE_VALUE_MISSING if problem[1] else Reason.UNITS_UNKNOWN
            return waiting(reason, radiator=problem[0].name)
        if look is None:
            if start is None or not after:
                # Once the walls have settled, fourteen days of readings.
                settled = last_change + timedelta(days=SETTLE[0])
                expected = max(start or settled, settled) + timedelta(days=MIN_DAYS)
            else:
                have = _length(after)
                expected = max(
                    start + timedelta(days=MIN_DAYS),
                    after[-1].last + timedelta(days=MIN_DAYS - have),
                )
            absent = self.missing(radiators, last_change, min(self.today, deadline), MIN_DAYS)
            if self.today > deadline:
                if absent is not None:
                    return final(Reason.READING_MISSING, radiator=absent.name)
                return final(Reason.TOO_LITTLE_AFTER)
            if absent is not None:
                return waiting(Reason.READING_MISSING, radiator=absent.name, next_look=expected)
            return waiting(Reason.NOT_YET, next_look=expected)

        later = [target for target in LOOKS if target > look]
        next_look = None
        if later:
            next_look = after[-1].last + timedelta(days=max(later[0] - _length(after), 1))
        done = next_look is None or self.today > deadline or next_look > deadline
        common: dict[str, object] = {
            "final": done,
            "next_look": None if done else next_look,
            "look_days": look,
        }
        return self.compared(
            group, radiators, before, after, (units_before, units_after), answer, common
        )

    def what_else(
        self, rooms: Sequence[str], before: Sequence[_Piece], after: Sequence[_Piece]
    ) -> tuple[tuple[RoomConditions, ...], float]:
        """What else was different in the rooms (K27), and by how much of the time more they
        were in ``away`` or ``holiday`` after than before."""

        def moved(a: float | None, b: float | None, by: float) -> bool:
            return a is not None and b is not None and abs(b - a) >= by

        away: list[float] = []
        found: list[RoomConditions] = []
        for room in rooms:
            then = self.conditions(room, _days_of(before))
            now = self.conditions(room, _days_of(after))
            if then.away is not None and now.away is not None:
                away.append(now.away - then.away)
            found.append(
                RoomConditions(
                    room,
                    then.target,
                    now.target,
                    then.on,
                    now.on,
                    then.comfort,
                    now.comfort,
                    then.eco,
                    now.eco,
                    then.away,
                    now.away,
                    moved(then.comfort, now.comfort, SETPOINT_MOVED),
                    moved(then.eco, now.eco, SETPOINT_MOVED),
                    moved(then.on, now.on, HOURS_STEADY),
                )
            )
        return tuple(found), sum(away) / len(away) if away else 0.0

    def compared(
        self,
        group: _Group,
        radiators: Sequence[Radiator],
        before: list[_Piece],
        after: list[_Piece],
        counted: tuple[_Units, _Units],
        answer: Callable[..., Result],
        common: dict[str, object],
    ) -> Result:
        """The range of rules K20 to K24 at a look, and what stands around it."""
        units_before, units_after = counted
        rooms = [room.id for room in self.config.rooms if room.id in group.rooms]
        raw = any(key[1] is None for units in counted for key in units.by_key)

        def side(pieces: list[_Piece], units: _Units) -> Side:
            total = sum(
                value * (1.0 if raw else key[1] or 0.0) for key, value in units.by_key.items()
            )
            return Side(
                min(piece.first for piece in pieces),
                max(piece.last for piece in pieces),
                _length(pieces),
                round(total, 3),
                raw,
                round(_total(pieces, 0), 3),
            )

        conditions, more_away = self.what_else(rooms, before, after)
        differs = abs(more_away)
        common.update(
            before=side(before, units_before),
            after=side(after, units_after),
            apart_days=(
                min(piece.first for piece in after) - max(piece.last for piece in before)
            ).days,
            conditions=conditions,
            away_reservation=differs > AWAY_RESERVATION,
        )

        def figures(shown: bool) -> tuple[RadiatorFigure, ...]:
            found: list[RadiatorFigure] = []
            for radiator in radiators:
                then = units_before.raw(radiator.id)
                now = units_after.raw(radiator.id)
                percent: int | None = None
                if shown and then > 0:
                    own = _compare([radiator], units_before, units_after, (0.0, 0.0))
                    if not isinstance(own, str):
                        ratio = own.middle * _total(before, 0) / _total(after, 0)
                        percent = round((ratio - 1) * 100)
                found.append(
                    RadiatorFigure(radiator.id, radiator.name, radiator.room, then, now, percent)
                )
            return tuple(found)

        def cannot(reason: Reason, **values: object) -> Result:
            merged = {"radiators": figures(False), **common, **values}
            return answer(Outcome.CANNOT_TELL, reason, **merged)

        if not _known_enough(after):
            return cannot(Reason.OUTDOOR_UNKNOWN)
        # The display's doubt: a unit at each edge of every unbroken stretch.
        edges = (DISPLAY_STEP * len(_runs(before)), DISPLAY_STEP * len(_runs(after)))
        ratio = _compare(radiators, units_before, units_after, edges)
        if isinstance(ratio, str):
            if ratio:
                return cannot(Reason.FACTOR_UNKNOWN, radiator=ratio)
            return cannot(Reason.NO_HEATING_BEFORE)
        if differs > AWAY_TOO_MUCH:
            return cannot(Reason.AWAY)
        weather = [_total(before, inside) / _total(after, inside) for inside in (0, 1)]

        witnesses: list[tuple[str, float]] = []
        no_witness: NoWitness | None = NoWitness.WHOLE_FLAT
        if not group.whole:
            witnesses = self.witnesses(group, before, after)
            no_witness = None if len(witnesses) >= WITNESSES else NoWitness.FEW_ROOMS
        middle = median(value for _, value in witnesses) if no_witness is None else None
        doubt = self.ups_and_downs(
            min(_length(before), _length(after)), max(piece.last for piece in after)
        )
        if no_witness is not None:
            doubt += NO_WITNESS_MORE
        low = ratio.low * min(weather) * (1 - doubt)
        high = ratio.high * max(weather) * (1 + doubt)
        # A side with more days in ``away`` or ``holiday`` counted less for that alone.
        if more_away > 0:
            high /= 1 - more_away
        else:
            low *= 1 + more_away
        low_percent = math.floor((low - 1) * 100 + 1e-9)
        high_percent = math.ceil((high - 1) * 100 - 1e-9)
        common["no_witness"] = no_witness
        unshown = tuple(Witness(room, None) for room, _ in witnesses)

        if high_percent < 0 and (middle is None or high < middle):
            outcome = Outcome.LESS
        elif low_percent > 0 and (middle is None or low > middle):
            outcome = Outcome.MORE
        elif high_percent < 0 or low_percent > 0:
            return cannot(Reason.OTHER_ROOMS_TOO, witnesses=unshown)
        else:
            central = ratio.middle * _total(before, 0) / _total(after, 0)
            # From about which change on the whole range would lie on one side.
            smallest = (1 - central / high) * 100 if high > 0 else 0.0
            return cannot(
                Reason.TOO_SMALL,
                witnesses=unshown,
                smallest_percent=max(5, 5 * round(smallest / 5)),
            )

        flat_low = flat_high = None
        share = None if group.whole else self.flat_share(group, before)
        if share is not None:
            less = outcome is Outcome.LESS
            least, most = (1 - high, 1 - low) if less else (low - 1, high - 1)
            flat_low = max(math.floor(share[0] * least * 100), 0)
            flat_high = math.ceil(share[1] * most * 100)
        return answer(
            outcome,
            None,
            low=low_percent,
            high=high_percent,
            radiators=figures(True),
            witnesses=tuple(Witness(room, round((value - 1) * 100)) for room, value in witnesses),
            witness_percent=None if middle is None else round((middle - 1) * 100),
            flat_low=flat_low,
            flat_high=flat_high,
            **common,
        )


def evaluate(
    config: CostsConfig,
    changes: Sequence[Change],
    chains: Mapping[str, Chain],
    hours: Mapping[str, Mapping[int, Hour]],
    today: date,
    tz: tzinfo,
    *,
    limit: int | None = 10,
) -> tuple[Result, ...]:
    """The results of the newest ``limit`` changes (all with ``None``), newest first.

    ``changes`` is ``config.changes``, ``chains`` is :func:`model.chains` of the stored ledger,
    ``hours`` the counters' hours (``Counters.hours``, per room), and the real monthly values
    come from ``config.outdoor.months`` (the table's long-term means are never used).
    """
    groups = _groups(config, changes)
    run = _Run(config, groups, chains, hours, today, tz)
    newest = sorted(groups, key=lambda group: (group.days[-1], group.days[0]), reverse=True)
    return tuple(run.result(group) for group in newest[:limit])


def degree_days(
    config: CostsConfig,
    hours: Mapping[str, Mapping[int, Hour]],
    first: date,
    days: int,
    tz: tzinfo,
) -> float | None:
    """The degree-days (20 °C inside) of ``days`` days from ``first`` on, as rule K19 counts
    them: real temperatures only, the missing days with the mean of the others; ``None`` when
    less than nine tenths of the days are known."""
    known = total = 0.0
    for offset in range(days):
        day = first + timedelta(days=offset)
        weather = _weather(config, day, _real_hours(hours, day, tz), tz)
        known += weather.known
        total += weather.known * weather.degree_days[0]
    if not days or known / days < KNOWN_SHARE - 1e-9:
        return None
    return total / known * days
