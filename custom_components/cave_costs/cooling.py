"""The cooling's costs (concept sections 15.5 to 15.7, rules K2, K4, K8 and K9).

Pure: no Home Assistant import. The integration hands it the hourly rows of Home Assistant's
long-term statistics of each cooled room's energy counter, the electricity price and the hours
the unit cooled; everything the entities show comes from here.

**The counter's hours (rule K8).** An hour's energy is the change of the statistic's ``sum``
since the row before it. Home Assistant has already applied its own rules to the counter (concept
section 15.5): an unavailable counter leaves no row, so the consumption of an outage appears in
the hour it is heard again; a value that falls by less than 10 % lowers the sum (a dip); one that
falls further starts a new cycle, whose whole value is counted (a reset, and so also a misdecoded
drop); a jump up is counted. From those changes:

- A negative change is not counted and is carried forward against the next rises, so that a dip
  and its recovery count nothing.
- A rise, less what is carried, is implausible when it exceeds the unit's rated input times the
  hours since the row before (the last time the counter had a value) times the margin: it is
  held, not counted and not priced, and the problem sensor says so. A reset that the recorder
  turned into a spike is held by the same bound. Holding is not final: when the owner corrects
  the hour's sum in Home Assistant's statistics, the next pass counts it.

**The price (rule K4).** The electricity price applies by date: a range of ``cooling.prices``
from the start of its first day to the end of its last, or the price entity's value from the
moment it was seen until it changed. An hour is priced at the mean of the prices over it, only
when a price covers the whole hour: a price is never applied to a time outside its range.

**The kind (rule K2).** Energy and euros of an hour before ``cooling.verified`` (the day the
checklist compared the counter with a meter) are *unverified*, from that day on *read*; a figure
that combines both is unverified.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, tzinfo
from decimal import Decimal
from fractions import Fraction
from itertools import pairwise
from typing import Any, Final, Protocol

from .const import HOME
from .counters import hour_key, hour_start
from .language import Num, Stamp
from .ledger import day_start
from .model import Kind, weakest
from .money import cents, distribute, largest_remainder
from .schema import Cooling, CostsConfig, EnergyPrice
from .texts import say

HOUR: Final = timedelta(hours=1)
COOLING_PERIODS: Final = (
    "today",
    "yesterday",
    "this_month",
    "last_month",
    "this_year",
    "last_year",
)
UNVERIFIED_NOTE: Final = (
    "Unverified: the unit's own energy counter, not yet compared with a metering plug or the "
    "flat's meter (the hardware acceptance checklist; cooling.verified in costs.yaml)."
)
HOURLY_NOTE: Final = "Counted up to the last full hour, from Home Assistant's hourly statistics."
PROBLEM_DAYS: Final = 31
"""A held hour keeps the problem sensor on for this many days; it stays listed under ``held``."""
MAX_HELD_LISTED: Final = 10


def _fraction(value: float) -> Fraction:
    """A statistics value as an exact number of at most six decimals (a µkWh)."""
    return Fraction(Decimal(repr(round(value, 6))))


def _kwh(value: Fraction) -> float:
    return round(float(value), 2)


# --- the counter's hours (rule K8) -------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Change:
    """The change of the counter's statistic in one hour, and the hours since the row before."""

    change: Fraction
    gap: int = 1

    def to_json(self) -> list[Any]:
        return [float(self.change), self.gap]

    @classmethod
    def from_json(cls, data: Any) -> Change:
        change, gap = data
        return cls(_fraction(float(change)), int(gap))


def changes_from_rows(rows: Sequence[tuple[int, float]]) -> dict[int, Change]:
    """The hourly changes of statistics rows ``(hour key, sum in kWh)`` in time order; the
    recorder converts a counter in Wh or MWh to kWh when it is read. The first row has no row
    before it and gives no change."""
    found: dict[int, Change] = {}
    for (before, before_sum), (hour, total) in pairwise(rows):
        if hour <= before:
            continue
        found[hour] = Change(_fraction(total - before_sum), hour - before)
    return found


@dataclass(frozen=True, slots=True)
class CountedHour:
    """One hour of the counter as rule K8 counts it; energy in kWh."""

    hour: int
    kwh: Fraction
    """The energy counted (and priced where a price covers the hour)."""
    held: Fraction = Fraction(0)
    """A rise held as implausible: not counted, not priced."""
    bound: Fraction = Fraction(0)
    gap: int = 1
    carried: Fraction = Fraction(0)
    """The fall still carried forward after this hour."""


def count(
    changes: Mapping[int, Change], rated_input: Fraction, margin: Fraction
) -> list[CountedHour]:
    """Rule K8 over the changes in time order."""
    counted: list[CountedHour] = []
    carried = Fraction(0)
    for hour in sorted(changes):
        change = changes[hour]
        bound = rated_input * change.gap * margin
        if change.change < 0:
            carried += -change.change
            counted.append(
                CountedHour(hour, Fraction(0), bound=bound, gap=change.gap, carried=carried)
            )
            continue
        net = change.change - carried
        if net <= 0:
            carried = -net
            counted.append(
                CountedHour(hour, Fraction(0), bound=bound, gap=change.gap, carried=carried)
            )
            continue
        carried = Fraction(0)
        if net > bound:
            counted.append(CountedHour(hour, Fraction(0), net, bound, change.gap))
        else:
            counted.append(CountedHour(hour, net, bound=bound, gap=change.gap))
    return counted


type Counters = Sequence[tuple[str, int | None]]
"""A room's energy counters in the order they were named: each entity and the hour from which it
is the room's counter (``None``: from the beginning)."""


def count_counters(
    changes: Mapping[str, Mapping[int, Change]],
    counters: Counters,
    rated_input: Fraction,
    margin: Fraction,
) -> list[CountedHour]:
    """Rule K8 for a room whose counter was replaced by another, as the metering plug replaces
    the unit's own counter after the checklist: each counter's hours count from the hour it was
    named until the hour the next one was, each with its own carry. So the new counter's hours
    before it was named, which may be another appliance's, are not counted, and the old
    counter's hours before the change still are."""
    counted: list[CountedHour] = []
    for index, (entity, since) in enumerate(counters):
        until = counters[index + 1][1] if index + 1 < len(counters) else None
        own = {
            hour: change
            for hour, change in changes.get(entity, {}).items()
            if (since is None or hour >= since) and (until is None or hour < until)
        }
        counted += count(own, rated_input, margin)
    return counted


# --- the price (rule K4) ------------------------------------------------------------------------


type PriceLog = Sequence[tuple[float, Fraction | None]]
"""The price entity's values: from a moment (seconds since 1970) on, a price, or none from the
moment its value could not be used as one."""


class PriceTimeline:
    """The price entity's values in time order, searched by bisection: pricing every hour of a
    year against a year of hourly prices takes as long as reading them once, not their square."""

    __slots__ = ("prices", "times")

    def __init__(self, log: PriceLog) -> None:
        ordered = sorted(log, key=lambda entry: entry[0])
        self.times: list[float] = [since for since, _ in ordered]
        self.prices: list[Fraction | None] = [price for _, price in ordered]

    def pieces(self, start: float, end: float) -> list[tuple[float, float, Fraction | None]]:
        """The parts of ``[start, end)``, each with the price that held over it."""
        index = bisect_right(self.times, start) - 1
        price = self.prices[index] if index >= 0 else None
        found: list[tuple[float, float, Fraction | None]] = []
        piece = start
        index += 1
        while index < len(self.times) and self.times[index] < end:
            if self.times[index] > piece:
                found.append((piece, self.times[index], price))
                piece = self.times[index]
            price = self.prices[index]
            index += 1
        found.append((piece, end, price))
        return found


class Priced(Protocol):
    """What prices an hour: the cooling's or the devices' configuration (``prices`` or
    ``price_entity``)."""

    @property
    def prices(self) -> tuple[EnergyPrice, ...]: ...

    @property
    def price_entity(self) -> str | None: ...


def _range_price(cooling: Priced, instant: datetime, tz: tzinfo) -> Fraction | None:
    day = instant.astimezone(tz).date()
    for price in cooling.prices:
        if price.covers(day):
            return price.price_per_kwh
    return None


def hour_price(cooling: Priced, timeline: PriceTimeline, hour: int, tz: tzinfo) -> Fraction | None:
    """The mean price over the hour, weighted exactly by the time each price held, or ``None``
    when a part of it has no price."""
    start = hour_start(hour)
    end = start + HOUR
    if cooling.price_entity is not None:
        pieces = timeline.pieces(start.timestamp(), end.timestamp())
    elif cooling.prices:
        cuts = [start.timestamp(), end.timestamp()]
        midnight = day_start(start.astimezone(tz).date() + timedelta(days=1), tz)
        if start < midnight < end:
            cuts.insert(1, midnight.timestamp())
        pieces = [
            (piece, following, _range_price(cooling, datetime.fromtimestamp(piece, UTC), tz))
            for piece, following in pairwise(cuts)
        ]
    else:
        return None
    total = Fraction(0)
    for piece, following, price in pieces:
        if price is None:
            return None
        total += price * (Fraction(following) - Fraction(piece))
    return total / (Fraction(end.timestamp()) - Fraction(start.timestamp()))


def hour_kind(cooling: Cooling, hour: int, tz: tzinfo) -> Kind:
    """*Read* from the checklist's day on, *unverified* before it (rule K2)."""
    if cooling.verified is not None and hour_start(hour).astimezone(tz).date() >= cooling.verified:
        return Kind.READ
    return Kind.UNVERIFIED


# --- the periods and what the entities show -----------------------------------------------------


def cooling_periods(now: datetime, tz: tzinfo) -> dict[str, tuple[date, date, str]]:
    """Each period's first and last day and its label: days, months and years (a summer is
    counted in its calendar year, so that a cooling day in spring or autumn has a place too)."""
    today = now.astimezone(tz).date()
    month = today.replace(day=1)
    last_month = (month - timedelta(days=1)).replace(day=1)
    found = {
        "today": (today, today),
        "yesterday": (today - timedelta(days=1), today - timedelta(days=1)),
        "this_month": (month, today),
        "last_month": (last_month, month - timedelta(days=1)),
        "this_year": (date(today.year, 1, 1), today),
        "last_year": (date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)),
    }
    return {
        name: (first, last, first.isoformat() if first == last else f"{first} to {last}")
        for name, (first, last) in found.items()
    }


@dataclass
class RoomFigures:
    """One cooled room's counted hours, priced."""

    hours: list[CountedHour]
    prices: dict[int, Fraction | None] = field(default_factory=dict)
    kinds: dict[int, Kind] = field(default_factory=dict)


def priced_figures(
    source: Priced,
    timeline: PriceTimeline,
    counted: Sequence[CountedHour],
    kind_of: Callable[[int], Kind],
    tz: tzinfo,
    needed: Callable[[int], bool] = lambda _: False,
) -> RoomFigures:
    """The counted hours with each hour's kind, and the price of every hour that needs one: an
    hour with energy, or one ``needed`` otherwise."""
    figure = RoomFigures(list(counted))
    for hour in counted:
        figure.kinds[hour.hour] = kind_of(hour.hour)
        if hour.kwh or needed(hour.hour):
            figure.prices[hour.hour] = hour_price(source, timeline, hour.hour, tz)
    return figure


def room_figures(
    cooling: Cooling,
    timeline: PriceTimeline,
    counted: Sequence[CountedHour],
    cooled: Mapping[int, CoolingHour],
    tz: tzinfo,
) -> RoomFigures:
    """One room's counted hours with each hour's kind and the price of every hour that needs
    one: an hour with energy, for the figures' euros, and an hour in which the unit cooled, for
    the calculator's euros (concept section 15.7), also when its counter did not move in it."""

    def needed(hour: int) -> bool:
        record = cooled.get(hour)
        return record is not None and record.cooled > 0

    return priced_figures(
        cooling, timeline, counted, lambda hour: hour_kind(cooling, hour, tz), tz, needed
    )


@dataclass
class Shown:
    """One entity's state and attributes."""

    state: Any
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass
class Sum:
    kwh: Fraction = Fraction(0)
    euros: Fraction = Fraction(0)
    held: Fraction = Fraction(0)
    held_hours: list[int] = field(default_factory=list)
    unpriced: list[int] = field(default_factory=list)
    kinds: set[Kind] = field(default_factory=set)
    hours: int = 0


def _sum(figures: RoomFigures, first: datetime, last: datetime) -> Sum:
    found = Sum()
    low, high = hour_key(first), hour_key(last)
    for hour in figures.hours:
        if not low <= hour.hour < high:
            continue
        found.hours += 1
        found.kinds.add(figures.kinds[hour.hour])
        if hour.held:
            found.held += hour.held
            found.held_hours.append(hour.hour)
        if not hour.kwh:
            continue
        found.kwh += hour.kwh
        price = figures.prices.get(hour.hour)
        if price is None:
            found.unpriced.append(hour.hour)
        else:
            found.euros += hour.kwh * price
    return found


def local_hour(hour: int, tz: tzinfo) -> str:
    return hour_start(hour).astimezone(tz).strftime("%Y-%m-%d %H:00")


def not_priced(priced: bool, unpriced: list[int], tz: tzinfo, section: str = "cooling") -> str:
    if not priced:
        return f"no electricity price is configured ({section}.prices or {section}.price_entity)"
    first = hour_start(min(unpriced)).astimezone(tz).date()
    last = hour_start(max(unpriced)).astimezone(tz).date()
    span = str(first) if first == last else f"{first} to {last}"
    return f"no electricity price covers {len(unpriced)} hour(s) with energy, {span}"


def split_cents(total: int, euros: Sequence[Fraction]) -> list[int]:
    """The flat's ``total`` cents given to the rooms by their exact ``euros`` (rule K5).

    Where every room's euros have the same sign, by :func:`distribute`. A price below zero can
    give a room negative euros beside another's positive ones: scaled to their sum, which may be
    near or exactly zero, their shares would grow without bound or be evened out to nothing; so
    each room keeps its own exact cents, and the difference to ``total`` that the flat's single
    rounding makes (under a cent per room) is spread over the rooms evenly before the
    largest-remainder method."""
    if all(part >= 0 for part in euros) or all(part <= 0 for part in euros):
        return distribute(total, euros)
    exact = [part * 100 for part in euros]
    gap = (total - sum(exact, Fraction(0))) / len(exact)
    return largest_remainder(total, [share + gap for share in exact])


@dataclass
class PeriodSums:
    """One period: every scope's sum, the total, and whether every hour of it has a price; the
    total's cents and each scope's share of them (rule K5), only then."""

    sums: dict[str, Sum]
    total: Sum
    priced: bool
    home_cents: int | None
    scope_cents: dict[str, int]


def period_sums(
    figures: Mapping[str, RoomFigures],
    scopes: Sequence[str],
    configured: bool,
    begins: datetime,
    ends: datetime,
) -> PeriodSums:
    """The sums of ``scopes`` from ``begins`` to ``ends``; ``configured`` says that a price is
    configured at all."""
    sums = {scope: _sum(figures[scope], begins, ends) for scope in scopes}
    total = Sum()
    for found in sums.values():
        total.kwh += found.kwh
        total.euros += found.euros
        total.held += found.held
        total.held_hours += found.held_hours
        total.unpriced += found.unpriced
        total.kinds |= found.kinds
        total.hours += found.hours
    priced = configured and not total.unpriced
    home_cents = cents(total.euros) if priced else None
    scope_cents = (
        dict(zip(scopes, split_cents(home_cents, [sums[s].euros for s in scopes]), strict=True))
        if home_cents is not None
        else {}
    )
    return PeriodSums(sums, total, priced, home_cents, scope_cents)


def build(
    config: CostsConfig,
    figures: Mapping[str, RoomFigures],
    names: Mapping[str, str],
    now: datetime,
    tz: tzinfo,
) -> dict[tuple[str, str], Shown]:
    """Per cooled room and for the flat (``home``), each period's energy in kWh with its euros
    where a price covers every hour of it, each with its kind (rule K2). The flat's euros are
    rounded once and given to the rooms by the largest-remainder method (rule K5)."""
    cooling = config.cooling
    shown: dict[tuple[str, str], Shown] = {}
    if cooling is None:
        return shown
    rooms = [room.room for room in cooling.rooms if room.room in figures]
    for period, (first, last, label) in cooling_periods(now, tz).items():
        counted, scopes = period_scopes(cooling, figures, first, last, tz)
        total, priced = counted.total, counted.priced
        for scope, found in [(HOME, total), *counted.sums.items()]:
            amount, kind = scopes[scope].cents, scopes[scope].kind
            attributes: dict[str, Any] = {
                "period": label,
                "kind": kind.label if kind is not None else None,
                "euros": amount / 100 if amount is not None else None,
                "euros_kind": kind.label if kind is not None and amount is not None else None,
                "not_priced": (
                    not_priced(cooling.priced, found.unpriced, tz)
                    if found.unpriced or not cooling.priced
                    else None
                ),
                "held_kwh": _kwh(found.held) if found.held else None,
                "held": [local_hour(h, tz) for h in sorted(found.held_hours)][-MAX_HELD_LISTED:],
                "hours": found.hours,
                "note": " ".join(
                    part
                    for part in (HOURLY_NOTE, UNVERIFIED_NOTE if kind == Kind.UNVERIFIED else "")
                    if part
                ),
            }
            if scope == HOME:
                attributes["rooms"] = [names.get(room, room) for room in rooms]
            else:
                attributes["room"] = names.get(scope, scope)
            if not priced and cooling.priced and found.unpriced == [] and total.unpriced:
                attributes["not_priced"] = "another room's hours have no price"
            shown[(scope, period)] = Shown(scopes[scope].kwh, attributes)
    return shown


@dataclass(frozen=True)
class Scope:
    """One cooled room's (or the flat's) figure over some days, as its entity shows it."""

    sum: Sum
    kwh: float
    cents: int | None
    kind: Kind | None


def period_scopes(
    cooling: Cooling,
    figures: Mapping[str, RoomFigures],
    first: date,
    last: date,
    tz: tzinfo,
) -> tuple[PeriodSums, dict[str, Scope]]:
    """The cooled rooms' and the flat's (``home``) figure from ``first`` to ``last``."""
    rooms = [room.room for room in cooling.rooms if room.room in figures]
    begins, ends = day_start(first, tz), day_start(last + timedelta(days=1), tz)
    counted = period_sums(figures, rooms, cooling.priced, begins, ends)
    scopes: dict[str, Scope] = {}
    for scope, found in [(HOME, counted.total), *counted.sums.items()]:
        amount = counted.home_cents if scope == HOME else counted.scope_cents.get(scope)
        scopes[scope] = Scope(found, _kwh(found.kwh), amount, weakest(found.kinds))
    return counted, scopes


def problems(
    config: CostsConfig,
    figures: Mapping[str, RoomFigures],
    names: Mapping[str, str],
    now: datetime,
    tz: tzinfo,
) -> list[str]:
    """The held hours of the last ``PROBLEM_DAYS`` days, each with what to do (rule K8)."""
    found: list[str] = []
    since = hour_key(now - timedelta(days=PROBLEM_DAYS))
    for room, figure in figures.items():
        for hour in figure.hours:
            if not hour.held or hour.hour < since:
                continue
            found.append(
                say(
                    "counter_rose",
                    name=names.get(room, room),
                    kwh=Num(_kwh(hour.held), ".2f"),
                    hour=Stamp(hour_start(hour.hour).astimezone(tz).replace(minute=0)),
                    gap=hour.gap,
                    bound=Num(_kwh(hour.bound), ".2f"),
                )
            )
    del config
    return found


# --- the hours the unit cooled, for the calculator (concept section 15.7) -----------------------


@dataclass(slots=True)
class CoolingHour:
    """One room's record of one hour: how long the unit cooled, at which target and outdoor
    temperature; durations in hours, temperatures in °C."""

    cooled: float = 0.0
    target_sum: float = 0.0
    outdoor_sum: float = 0.0
    real: float = 0.0
    """Hours cooled whose outdoor temperature was a real value, not the table's mean."""

    def degree_hours(self, shift: float = 0.0) -> float:
        """The hour's cooling weight: outdoor minus target while cooling, when positive."""
        if not self.cooled:
            return 0.0
        mean = (self.outdoor_sum - self.target_sum) / self.cooled - shift
        return self.cooled * mean if mean > 0 else 0.0

    def encode(self) -> str:
        return " ".join(
            f"{value:.4f}".rstrip("0").rstrip(".") or "0"
            for value in (self.cooled, self.target_sum, self.outdoor_sum, self.real)
        )

    @classmethod
    def decode(cls, text: str) -> CoolingHour:
        cooled, target_sum, outdoor_sum, real = (float(part) for part in text.split())
        return cls(cooled, target_sum, outdoor_sum, real)


@dataclass(frozen=True, slots=True)
class CoolingState:
    """What a room shows at an instant: whether the unit cools, the target, the outdoor
    temperature (``None``: the table's) ."""

    cooling: bool = False
    target: float | None = None
    outdoor: float | None = None

    def to_json(self) -> list[Any]:
        return [self.cooling, self.target, self.outdoor]

    @classmethod
    def from_json(cls, data: Any) -> CoolingState:
        cooling, target, outdoor = [*list(data), False, None, None][:3]
        return cls(bool(cooling), target, outdoor)


type OutdoorSource = Callable[[datetime], tuple[float, bool]]
"""The outdoor temperature where the unit's own sensor has none: the cost configuration's outdoor
entity, else the table (concept section 15.4); and whether it is a real value."""


class CoolingHours:
    """Every cooled room's hours, its last state and the moment up to which they count. After a
    restart the time since ``until`` is counted with the state last seen, as the unit keeps
    cooling while Home Assistant is down (C11)."""

    def __init__(self) -> None:
        self.hours: dict[str, dict[int, CoolingHour]] = {}
        self.last: dict[str, CoolingState] = {}
        self.until: datetime | None = None

    def start(self, rooms: Iterable[str], now: datetime, fallback: OutdoorSource) -> None:
        wanted = set(rooms)
        for room in wanted:
            self.hours.setdefault(room, {})
            self.last.setdefault(room, CoolingState())
        for room in [room for room in self.last if room not in wanted]:
            del self.last[room]
        if self.until is None:
            self.until = now
        self.advance(now, fallback)

    def observe(
        self, room: str, state: CoolingState, at: datetime, fallback: OutdoorSource
    ) -> None:
        self.advance(at, fallback)
        self.last[room] = state

    def advance(self, until: datetime, fallback: OutdoorSource) -> None:
        if self.until is None:
            self.until = until
            return
        piece = self.until
        while piece < until:
            key = hour_key(piece)
            end = min(hour_start(key) + HOUR, until)
            hours = (end - piece) / HOUR
            for room, state in self.last.items():
                if not state.cooling or state.target is None:
                    continue
                if state.outdoor is not None:
                    outdoor, real = state.outdoor, True
                else:
                    outdoor, real = fallback(piece)
                record = self.hours.setdefault(room, {}).setdefault(key, CoolingHour())
                record.cooled += hours
                record.target_sum += state.target * hours
                record.outdoor_sum += outdoor * hours
                if real:
                    record.real += hours
            piece = end
        self.until = max(self.until, until)

    def to_json(self) -> dict[str, Any]:
        return {
            "until": self.until.isoformat() if self.until else None,
            "last": {room: state.to_json() for room, state in self.last.items()},
            "hours": {
                room: {str(key): record.encode() for key, record in sorted(records.items())}
                for room, records in self.hours.items()
            },
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any] | None) -> CoolingHours:
        found = cls()
        if not data:
            return found
        until = data.get("until")
        found.until = datetime.fromisoformat(until) if until else None
        found.last = {
            room: CoolingState.from_json(state) for room, state in (data.get("last") or {}).items()
        }
        found.hours = {
            room: {int(key): CoolingHour.decode(text) for key, text in hours.items()}
            for room, hours in (data.get("hours") or {}).items()
        }
        return found


# --- the calculator for cooling (concept section 15.7, rule K9) ---------------------------------


COOLING_TARGET: Final = "cooling_target"
MIN_VERIFIED_DAYS: Final = 30
CAVEAT_COARSE: Final = (
    "Coarser than the heating's answer: the PortaSplit regulates on its own sensor near the "
    "floor, and the sun on the room, the window kept ajar for the refrigerant line and the hours "
    "it runs decide more of its electricity than the outdoor temperature does."
)
CAVEAT_TABLE: Final = (
    "For some of the hours cooled the outdoor temperature is the table's long-term monthly mean, "
    "not a measured one: name the outdoor unit's temperature sensor (outdoor_temperature under "
    "cooling.rooms) for a better answer."
)
CAVEATS_COOLING: Final = (
    "The same hours are recomputed with the changed target: a higher target would also have "
    "started the unit later and less often, which this does not model.",
    "The counter is the unit's own; it was compared with a meter on the checklist's day only.",
)


@dataclass(frozen=True, slots=True)
class CoolingQuestion:
    amount: float
    room: str | None = None
    start: date | None = None
    end: date | None = None


def _days_of(hours: Iterable[int], tz: tzinfo) -> dict[date, list[int]]:
    found: dict[date, list[int]] = {}
    for hour in hours:
        found.setdefault(hour_start(hour).astimezone(tz).date(), []).append(hour)
    return found


def default_cooling_period(
    config: CostsConfig, figures: Mapping[str, RoomFigures], now: datetime, tz: tzinfo
) -> tuple[date, date]:
    """The last complete calendar year with verified counter, else from the checklist's day (or
    the counter's first day) to today."""
    today = now.astimezone(tz).date()
    cooling = config.cooling
    verified = cooling.verified if cooling is not None else None
    counted = sorted(
        hour_start(h.hour).astimezone(tz).date() for f in figures.values() for h in f.hours
    )
    first = max(verified or today, counted[0]) if counted else (verified or today)
    previous = today.year - 1
    if verified is not None and verified <= date(previous, 1, 1):
        return date(previous, 1, 1), date(previous, 12, 31)
    return min(first, today), today


def calculate_cooling(
    config: CostsConfig,
    figures: Mapping[str, RoomFigures],
    hours: Mapping[str, Mapping[int, CoolingHour]],
    names: Mapping[str, str],
    question: CoolingQuestion,
    now: datetime,
    tz: tzinfo,
) -> dict[str, Any]:
    """The answer to "the cooling target changed by ``amount`` K", or what is missing."""
    answer: dict[str, Any] = {
        "status": "refused",
        "change": COOLING_TARGET,
        "amount": question.amount,
        "unit_of_change": "K",
        "room": question.room or "all",
        "period": None,
        "missing": [],
        "basis": "kWh",
        "coarse": True,
        "units": None,
        "units_range": None,
        "read_units": None,
        "percent": None,
        "percent_range": None,
        "euros": None,
        "euros_range": None,
        "euros_kind": None,
        "not_priced": None,
        "degree_hours": None,
        "degree_hours_changed": None,
        "radiators": {},
        "rooms": {},
        "excluded": [],
        "caveats": [],
    }
    missing: list[str] = answer["missing"]
    cooling = config.cooling
    if cooling is None:
        missing.append("no cooling costs are configured (cooling in costs.yaml)")
        return answer
    rooms = [room.room for room in cooling.rooms if question.room in (None, room.room)]
    if not rooms:
        missing.append(f'"{question.room}" is not a cooled room of the cost configuration')
        return answer
    if cooling.verified is None:
        missing.append(
            "the energy counter has not been compared with a meter yet (the hardware acceptance "
            "checklist; cooling.verified in costs.yaml): the calculator needs "
            f"{MIN_VERIFIED_DAYS} days of verified counter"
        )
        return answer
    if question.start is None and question.end is not None:
        missing.append(
            f"the period ends on {question.end} but has no first day: give the first day "
            "(from) too, or neither for the default period"
        )
        return answer
    if question.start is not None:
        start, end = question.start, question.end or now.astimezone(tz).date()
    else:
        start, end = default_cooling_period(config, figures, now, tz)
    if end < start:
        missing.append(f"the period's end {end} lies before its start {start}")
        return answer
    answer["period"] = [start.isoformat(), end.isoformat()]
    first = max(start, cooling.verified)

    chosen: list[tuple[str, RoomFigures, float, float, list[tuple[int, float, float]], float]] = []
    for room in rooms:
        figure = figures.get(room)
        records = hours.get(room, {})
        by_day = _days_of((h.hour for h in figure.hours) if figure else (), tz)
        good_days: list[date] = []
        for day, day_hours in sorted(by_day.items()):
            if not first <= day <= end:
                continue
            held = any(h.held for h in (figure.hours if figure else []) if h.hour in day_hours)
            if not held:
                good_days.append(day)
        name = names.get(room, room)
        if len(good_days) < MIN_VERIFIED_DAYS:
            missing.append(
                f"{name}: {len(good_days)} day(s) of verified counter without a held hour from "
                f"{first} to {end}; the calculator needs at least {MIN_VERIFIED_DAYS}"
            )
            continue
        assert figure is not None  # noqa: S101  (it has days)
        good = set(good_days)
        per_hour: list[tuple[int, float, float]] = []
        kwh_total = dh_total = 0.0
        day_pairs: dict[date, list[float]] = {}
        for counted in figure.hours:
            day = hour_start(counted.hour).astimezone(tz).date()
            if day not in good:
                continue
            record = records.get(counted.hour)
            base = record.degree_hours() if record else 0.0
            changed = record.degree_hours(question.amount) if record else 0.0
            kwh_total += float(counted.kwh)
            dh_total += base
            per_hour.append((counted.hour, base, changed))
            pair = day_pairs.setdefault(day, [0.0, 0.0])
            pair[0] += float(counted.kwh)
            pair[1] += base
        if dh_total <= 0 or kwh_total <= 0:
            missing.append(
                f"{name}: the unit cooled no hour with the outdoor temperature above the target "
                f"from {first} to {end}, so the counter cannot be related to the weather"
            )
            continue
        factor = kwh_total / dh_total
        weighted = sum(dh * (kwh / dh - factor) ** 2 for kwh, dh in day_pairs.values() if dh > 0)
        spread = math.sqrt(weighted / dh_total)
        real = sum(records[h].real for h, _, _ in per_hour if h in records)
        cooled = sum(records[h].cooled for h, _, _ in per_hour if h in records)
        chosen.append((room, figure, factor, spread, per_hour, kwh_total))
        if cooled and real < cooled and CAVEAT_TABLE not in answer["caveats"]:
            answer["caveats"].append(CAVEAT_TABLE)
    if missing:
        answer["caveats"] = []
        return answer

    total = low = high = read = base_all = changed_all = 0.0
    euros, euros_low, euros_high = Fraction(0), Fraction(0), Fraction(0)
    unpriced: list[int] = []
    for room, figure, factor, spread, per_hour, kwh_total in chosen:
        base = sum(b for _, b, _ in per_hour)
        changed = sum(c for _, _, c in per_hour)
        difference = changed - base
        units = factor * difference
        ends = sorted(((factor - spread) * difference, (factor + spread) * difference))
        total += units
        low += ends[0]
        high += ends[1]
        read += kwh_total
        base_all += base
        changed_all += changed
        for hour, b, c in per_hour:
            if c == b:
                continue
            price = figure.prices.get(hour)
            if price is None:
                unpriced.append(hour)
                continue
            change = Fraction(c - b)
            euros += Fraction(factor) * change * price
            bounds = sorted(
                (
                    Fraction(factor - spread) * change * price,
                    Fraction(factor + spread) * change * price,
                )
            )
            euros_low += bounds[0]
            euros_high += bounds[1]
        answer["rooms"][room] = {
            "name": names.get(room, room),
            "factor": round(factor, 6),
            "spread": round(spread, 6),
            "read_kwh": round(kwh_total, 2),
            "kwh": round(units, 2),
        }
    answer["status"] = "answered"
    answer["units"] = round(total, 2)
    answer["units_range"] = [round(low, 2), round(high, 2)]
    answer["read_units"] = round(read, 2)
    answer["degree_hours"] = round(base_all, 1)
    answer["degree_hours_changed"] = round(changed_all, 1)
    if read > 0:
        answer["percent"] = round(total / read * 100, 1)
        answer["percent_range"] = [round(low / read * 100, 1), round(high / read * 100, 1)]
    if not cooling.priced:
        answer["not_priced"] = (
            "no electricity price is configured (cooling.prices or cooling.price_entity)"
        )
    elif unpriced:
        answer["not_priced"] = not_priced(cooling.priced, unpriced, tz)
    else:
        answer["euros"] = cents(euros) / 100
        answer["euros_range"] = [cents(euros_low) / 100, cents(euros_high) / 100]
        answer["euros_kind"] = Kind.READ.label
    answer["caveats"] = [CAVEAT_COARSE, *answer["caveats"], *CAVEATS_COOLING]
    return answer
