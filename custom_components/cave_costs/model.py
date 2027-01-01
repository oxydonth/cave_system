"""From readings to units and euros (concept sections 15.4 and 15.6, rules K2 and K4 to K6).

Pure: no Home Assistant import, so every rule is tested with synthetic histories alone.

**The chain.** Per radiator, the readings that count are joined into a chain of observations:
each reading; at the end of every reference date, the reference-date value (the display's value
before it starts again from zero) and the zero it starts from; at every exchange, the old
device's final value and the new device's start value. Between two neighbours of the chain the
display counted their difference, except where it started again (a reset or a new device),
which counts nothing. Displays that keep counting over the reference date
(``display_restarts: false``) have no such zero: the new period counts on from the
reference-date value. A difference whose value is missing (a reference-date value not entered)
is unknown, and so is every sum that contains it: nothing is guessed. The chain begins where the
display started counting the period of the first reading: the end of the last reference date
before it, where the allocator in service then started from zero, or the start of a first
allocator installed after that; exchanges in between join the chain with their known values.

**Units** are raw (what the display counted) or rated (rule K5: times the factor in the unit
scale, as they are in the product scale; unknown while scale or factor is). **Euros** are priced
difference by difference: each lies within one billing period, because the ends of reference
dates are links of the chain.
"""

from __future__ import annotations

import calendar
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, tzinfo
from enum import IntEnum
from fractions import Fraction
from itertools import pairwise
from typing import Final

from . import outdoor
from .const import BASE
from .language import Date, Joined, Num, Said
from .ledger import Ledger, Reading, boundaries, boundary, day_start, number_text, show
from .money import cents, distribute, euros_text
from .schema import Bill, CostsConfig, Device, Radiator
from .texts import say

ROUGH_NOTE: Final = say("note_rough")
HOT_WATER_NOTE: Final = say("note_hot_water")
RAW_NOTE: Final = say("note_raw")


class Kind(IntEnum):
    """What a figure is (rule K2), from the strongest kind to the weakest."""

    BILLED = 0
    READ = 1
    PROVISIONAL = 2
    ESTIMATED = 3
    ROUGH = 4
    UNVERIFIED = 5

    @property
    def label(self) -> str:
        return self.name.lower()


NOT_PRICED: Final = "not priced"


def weakest(kinds: Iterable[Kind]) -> Kind | None:
    """The label of a figure that combines kinds: the weakest of them."""
    return max(kinds, default=None)


# --- The chain ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Link:
    """One observation of the chain."""

    at: datetime
    order: int
    device: Device
    value: Fraction | None
    what: str
    """``reading``, ``reference``, ``reset``, ``final`` or ``start``."""
    reading: Reading | None = None


_ORDER: Final = {"reference": 0, "reset": 1, "final": 2, "start": 3, "reading": 4}


@dataclass(frozen=True, slots=True)
class Step:
    """What the display counted between two neighbours of the chain."""

    start: datetime
    end: datetime
    device: Device
    raw: Fraction | None
    rated: Fraction | None
    problem: str | None = None
    """Why ``raw`` is unknown."""


@dataclass(frozen=True, slots=True)
class Chain:
    """A radiator's chain and its steps."""

    radiator: Radiator
    links: tuple[Link, ...]
    steps: tuple[Step, ...]

    @property
    def readings(self) -> list[Link]:
        return [link for link in self.links if link.what == "reading"]

    def between(self, start: datetime, end: datetime) -> list[Step]:
        return [step for step in self.steps if start <= step.start and step.end <= end]

    def units(self, start: datetime, end: datetime) -> tuple[Fraction | None, Fraction | None]:
        """Raw and rated units between two links of the chain; ``None`` where unknown."""
        steps = self.between(start, end)
        raw = _sum(step.raw for step in steps)
        rated = _sum(step.rated for step in steps)
        return raw, rated


def _sum(values: Iterable[Fraction | None]) -> Fraction | None:
    total = Fraction(0)
    for value in values:
        if value is None:
            return None
        total += value
    return total


def _local_day(instant: datetime, tz: tzinfo) -> date:
    return instant.astimezone(tz).date()


def _last_day(end: datetime, tz: tzinfo) -> date:
    """The last local day an interval ending at ``end`` (exclusive) touches."""
    return (end - timedelta(microseconds=1)).astimezone(tz).date()


def chain(config: CostsConfig, radiator: Radiator, ledger: Ledger, tz: tzinfo) -> Chain:
    """The radiator's chain from its first reading to its last."""
    readings = ledger.active(radiator.id)
    if not readings:
        return Chain(radiator, (), ())
    first, last = readings[0].time, readings[-1].time
    start = _counting_start(config, radiator, ledger, first, tz)
    links: list[Link] = [start]
    for reading in readings:
        device = radiator.device_on(_local_day(reading.time, tz))
        if device is not None:
            links.append(
                Link(reading.time, _ORDER["reading"], device, reading.value, "reading", reading)
            )
    for instant in boundaries(config.reference_date, tz, first, last):
        device = radiator.device_on(_last_day(instant, tz))
        if device is None:
            continue
        value = ledger.reference_value(radiator.id, instant, config.reference_date, tz)
        links.append(Link(instant, _ORDER["reference"], device, value, "reference"))
        if config.display_restarts:
            links.append(Link(instant, _ORDER["reset"], device, Fraction(0), "reset"))
    devices = radiator.devices
    for index, exchange in enumerate(radiator.exchanges):
        instant = day_start(exchange.day, tz)
        if start.at <= instant <= last and devices[index + 1] != start.device:
            links.append(
                Link(instant, _ORDER["final"], devices[index], exchange.final_value, "final")
            )
            links.append(
                Link(instant, _ORDER["start"], devices[index + 1], exchange.start_value, "start")
            )
    links.sort(key=lambda link: (link.at, link.order))
    steps: list[Step] = []
    for before, after in pairwise(links):
        if after.what in ("reset", "start"):
            continue
        rating = radiator.rating_on(after.device.start)
        if before.value is None or after.value is None:
            missing = before if before.value is None else after
            problem = say("no_reference", name=radiator.name, day=Date(_last_day(missing.at, tz)))
            steps.append(Step(before.at, after.at, after.device, None, None, problem))
            continue
        raw = after.value - before.value
        if raw < 0:
            problem = say(
                "readings_down",
                name=radiator.name,
                before=Num(show(before.value)),
                after=Num(show(after.value)),
                first=Date(_local_day(before.at, tz)),
                last=Date(_local_day(after.at, tz)),
            )
            steps.append(Step(before.at, after.at, after.device, None, None, problem))
            continue
        steps.append(Step(before.at, after.at, after.device, raw, rating.rated(raw)))
    return Chain(radiator, tuple(links), tuple(steps))


def _counting_start(
    config: CostsConfig, radiator: Radiator, ledger: Ledger, first: datetime, tz: tzinfo
) -> Link:
    """Where the display started counting the period of the first reading (concept section
    15.2: the current value is the consumption of the running period): the end of the last
    reference date before it, where the allocator in service then started again from zero; or,
    when the radiator's first allocator started after that, its start with its start value.
    Exchanges between this start and the first reading join the chain with their known final
    and start values, so an allocator replaced in the meantime is counted too. A display that
    keeps counting stood at its reference-date value there, which is unknown until it is
    entered with the first reading."""
    year = first.astimezone(tz).year + 1
    reset = boundary(config.reference_date, year, tz)
    while reset > first:
        year -= 1
        reset = boundary(config.reference_date, year, tz)
    device = radiator.device_on(_last_day(reset, tz))
    if device is None:
        device = radiator.devices[0]
        return Link(
            day_start(device.start, tz), _ORDER["start"], device, device.start_value, "start"
        )
    if not config.display_restarts:
        value = ledger.reference_value(radiator.id, reset, config.reference_date, tz)
        return Link(reset, _ORDER["reference"], device, value, "reference")
    return Link(reset, _ORDER["reset"], device, Fraction(0), "reset")


def chains(config: CostsConfig, ledger: Ledger, tz: tzinfo) -> dict[str, Chain]:
    return {radiator.id: chain(config, radiator, ledger, tz) for radiator in config.radiators}


# --- Prices -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PriceSource:
    """The price per unit of a stretch of days, and what kind of euros it makes."""

    kind: Kind
    price: Fraction
    label: Said
    of: str
    """What it is, to tell sources apart without reading the sentence."""


def consumption_price(config: CostsConfig, first: date, last: date) -> PriceSource | None:
    """The price for units counted from day ``first`` to day ``last`` (rule K4): the bill of
    their period (read), else a price whose range covers them, else the newest bill before them
    (both provisional). ``None`` when there is none: never a price outside its range."""
    for bill in config.bills:
        if bill.covers(first) and bill.covers(last):
            return PriceSource(Kind.READ, bill.price_per_unit, *_bill_source(bill))
    for price in config.prices:
        if price.covers(first) and price.covers(last):
            return PriceSource(
                Kind.PROVISIONAL,
                price.price_per_unit,
                say(f"source_price_{price.source}"),
                f"price:{price.source}",
            )
    older = [bill for bill in config.bills if bill.end < first]
    if older:
        bill = older[-1]
        return PriceSource(
            Kind.PROVISIONAL,
            bill.price_per_unit,
            say("source_older_bill", start=Date(bill.start), end=Date(bill.end)),
            f"older_bill:{bill.start}:{bill.end}",
        )
    return None


def _bill_source(bill: Bill) -> tuple[Said, str]:
    return (
        say("source_bill", start=Date(bill.start), end=Date(bill.end)),
        f"bill:{bill.start}:{bill.end}",
    )


def base_share_per_day(
    config: CostsConfig, day: date, rough: Rough | None
) -> tuple[Kind, Fraction, Said, str] | None:
    """The flat's base share of one day: its bill's, an older bill's, or the rough one."""
    for bill in config.bills:
        if bill.covers(day):
            return (Kind.READ, bill.base_share / bill.days, *_bill_source(bill))
    older = [bill for bill in config.bills if bill.end < day]
    if older:
        bill = older[-1]
        return (Kind.PROVISIONAL, bill.base_share / bill.days, *_bill_source(bill))
    if rough is not None:
        return Kind.ROUGH, rough.base_per_day, say("source_advance"), "advance"
    return None


# --- The rough scale --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Rough:
    """The rough scale of rule K5, from the advance payment."""

    price: Fraction
    base_per_day: Fraction
    rated: bool
    """Whether it prices rated units (every radiator's are known) or raw ones."""
    yearly_units: Fraction
    extrapolated: bool
    note: str


def _year_before(day: date) -> date:
    try:
        return day.replace(year=day.year - 1)
    except ValueError:  # 29 February
        return day.replace(year=day.year - 1, day=28)


def rough_scale(config: CostsConfig, all_chains: dict[str, Chain], tz: tzinfo) -> Rough | str:
    """The rough price per unit and base share per day, or why there is none.

    The yearly advance times the consumption share, divided by the flat's units of a year: per
    radiator the units of the twelve months before its last reading, or, before twelve months of
    readings, its units so far divided by the share of the year's degree-days they cover. The
    rest of the advance is the base share, spread evenly over the days of that year.
    """
    advance = config.advance
    if advance is None:
        return "no advance payment is configured"
    yearly = advance.monthly * 12
    rated = True
    per_radiator: list[tuple[Chain, Link, Link]] = []
    for radiator_chain in all_chains.values():
        readings = radiator_chain.readings
        if len(readings) < 2:
            return f"{radiator_chain.radiator.name} needs at least two readings"
        last = readings[-1]
        year_start = day_start(_year_before(_local_day(last.at, tz)), tz)
        earlier = [link for link in readings if link.at <= year_start]
        start = earlier[-1] if earlier else readings[0]
        per_radiator.append((radiator_chain, start, last))
        _raw, rated_units = radiator_chain.units(start.at, last.at)
        if rated_units is None:
            rated = False
    total = Fraction(0)
    extrapolated = False
    for radiator_chain, start, last in per_radiator:
        raw, rated_units = radiator_chain.units(start.at, last.at)
        units = rated_units if rated else raw
        if units is None:
            return (
                f"the units of {radiator_chain.radiator.name} since {_local_day(start.at, tz)} are "
                "not known"
            )
        last_day = _local_day(last.at, tz)
        span = outdoor.degree_days(config.outdoor, _local_day(start.at, tz), last_day)
        year = outdoor.degree_days(config.outdoor, _year_before(last_day), last_day)
        if span == 0:
            return (
                f"the readings of {radiator_chain.radiator.name} cover no heating degree-days yet, "
                "so a year cannot be extrapolated from them"
            )
        if span != year:
            extrapolated = True
        total += units * year / span
    if total <= 0:
        return "the flat has counted no units yet"
    as_of = max(_local_day(last.at, tz) for _, _, last in per_radiator)
    days = (as_of - _year_before(as_of)).days
    notes: list[str] = [ROUGH_NOTE]
    if advance.includes_hot_water:
        notes.append(HOT_WATER_NOTE)
    if not rated:
        notes.append(say("note_rough_raw"))
    if extrapolated:
        notes.append(say("note_extrapolated"))
    return Rough(
        price=yearly * advance.consumption_share / total,
        base_per_day=yearly * (1 - advance.consumption_share) / days,
        rated=rated,
        yearly_units=total,
        extrapolated=extrapolated,
        note=say("sentences", parts=Joined(notes, " ")),
    )


# --- Figures ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Part:
    """One part of a figure: its exact euros, its kind, and what priced it: the sentence
    that says so and ``of``, by which parts are told apart and added up."""

    euros: Fraction
    kind: Kind
    source: Said
    of: str


@dataclass
class Figure:
    """Units and euros of some radiators over a stretch of time."""

    units_raw: Fraction | None = Fraction(0)
    units_rated: Fraction | None = Fraction(0)
    consumption: list[Part] = field(default_factory=list)
    base: list[Part] = field(default_factory=list)
    not_priced: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    base_known: bool = True
    by_radiator: dict[str, tuple[Fraction | None, Fraction | None]] = field(default_factory=dict)

    @property
    def units(self) -> Fraction | None:
        """Rated units where every radiator's are known, else raw ones."""
        return self.units_rated if self.units_rated is not None else self.units_raw

    @property
    def raw(self) -> bool:
        return self.units_rated is None

    @property
    def priced(self) -> bool:
        return not self.not_priced and not self.missing

    @property
    def kind(self) -> Kind | None:
        return weakest(part.kind for part in [*self.consumption, *self.base])

    def consumption_euros(self) -> Fraction | None:
        if not self.priced:
            return None
        return sum((part.euros for part in self.consumption), Fraction(0))

    def base_euros(self) -> Fraction | None:
        if not self.base_known:
            return None
        return sum((part.euros for part in self.base), Fraction(0))

    def total(self) -> Fraction | None:
        consumption = self.consumption_euros()
        if consumption is None:
            return None
        return consumption + (self.base_euros() or Fraction(0))


def _price_steps(
    config: CostsConfig,
    radiator: Radiator,
    steps: Sequence[Step],
    rough: Rough | None,
    figure: Figure,
    tz: tzinfo,
) -> None:
    for step in steps:
        # A step of no length (an exchange at the end of a reference date) lies on its day.
        first = _local_day(step.start, tz)
        last = max(first, _last_day(step.end, tz))
        source = consumption_price(config, first, last)
        if step.raw is None:
            if step.problem and step.problem not in figure.missing:
                figure.missing.append(step.problem)
            continue
        if source is None:
            if rough is None:
                reason = say("no_price_for", name=radiator.name, first=Date(first), last=Date(last))
                if reason not in figure.not_priced:
                    figure.not_priced.append(reason)
                continue
            units = step.rated if rough.rated else step.raw
            if units is None:
                figure.not_priced.append(say("factor_unknown_short", name=radiator.name))
                continue
            figure.consumption.append(
                Part(
                    units * rough.price,
                    Kind.ROUGH,
                    say("source_advance"),
                    "advance",
                )
            )
            continue
        if step.rated is None:
            reason = say("factor_unknown", name=radiator.name)
            if reason not in figure.not_priced:
                figure.not_priced.append(reason)
            continue
        figure.consumption.append(
            Part(
                step.rated * source.price,
                source.kind,
                source.label,
                source.of,
            )
        )


def add_base(
    config: CostsConfig,
    first: date,
    end: date,
    rough: Rough | None,
    figure: Figure,
    share: Fraction,
) -> None:
    """The base share of the days from ``first`` up to, not including, ``end``, times ``share``."""
    day = first
    while day < end:
        found = base_share_per_day(config, day, rough)
        if found is None:
            figure.base_known = False
            day += timedelta(days=1)
            continue
        kind, per_day, source, of = found
        amount = per_day * share
        if figure.base and figure.base[-1].kind == kind and figure.base[-1].of == of:
            previous = figure.base[-1]
            figure.base[-1] = replace(previous, euros=previous.euros + amount)
        else:
            figure.base.append(Part(amount, kind, source, of))
        day += timedelta(days=1)


def figure(
    config: CostsConfig,
    all_chains: dict[str, Chain],
    windows: dict[str, tuple[datetime, datetime] | None],
    days: tuple[date, date] | None,
    rough: Rough | None,
    tz: tzinfo,
    *,
    base_share: Fraction = Fraction(1),
) -> Figure:
    """Units and euros of the radiators in ``windows``, each between its two links, plus
    ``base_share`` (1 for the flat, a room's share of the floor area) of the base share of the
    days in ``days`` (from, up to but not including)."""
    result = Figure()
    for radiator_id, window in windows.items():
        radiator_chain = all_chains[radiator_id]
        radiator = radiator_chain.radiator
        if window is None:
            result.missing.append(say("no_edges", name=radiator.name))
            result.units_raw = None
            result.units_rated = None
            result.by_radiator[radiator_id] = (None, None)
            continue
        raw, rated = radiator_chain.units(*window)
        result.by_radiator[radiator_id] = (raw, rated)
        result.units_raw = (
            None if raw is None or result.units_raw is None else result.units_raw + raw
        )
        result.units_rated = (
            None if rated is None or result.units_rated is None else result.units_rated + rated
        )
        _price_steps(config, radiator, radiator_chain.between(*window), rough, result, tz)
    if days is not None and base_share:
        add_base(config, days[0], days[1], rough, result, base_share)
    return result


# --- Periods ----------------------------------------------------------------------------------


def period_start(config: CostsConfig, instant: datetime, tz: tzinfo) -> datetime:
    """The start of the billing period ``instant`` lies in: the end of the last reference date."""
    year = instant.astimezone(tz).year
    for candidate in (year, year - 1, year - 2):
        start = boundary(config.reference_date, candidate, tz)
        if start <= instant:
            return start
    raise AssertionError("a reference date lies within two years")


def period_window(
    radiator_chain: Chain, start: datetime, end: datetime, *, to_the_end: bool = False
) -> tuple[datetime, datetime] | None:
    """The links of the chain that bound a billing period from ``start`` to ``end``: the period's
    first link at or after its start, and its last at or before its end, which with
    ``to_the_end`` must be the end itself (the reference date's value)."""
    inside = [link for link in radiator_chain.links if start <= link.at <= end]
    if len(inside) < 2 or (to_the_end and inside[-1].at != end):
        return None
    return inside[0].at, inside[-1].at


def edge_reading(radiator_chain: Chain, first: date, last: date, tz: tzinfo) -> Link | None:
    """The radiator's first reading taken on one of the days from ``first`` to ``last``."""
    for link in radiator_chain.readings:
        if first <= _local_day(link.at, tz) <= last:
            return link
    return None


def month_edge(
    config: CostsConfig, radiator_chain: Chain, year: int, month: int, tz: tzinfo
) -> Link | None:
    """The reading that opens a month: the first taken in the ten days from the reminder day."""
    day = config.reminder.day or 1
    days_in_month = calendar.monthrange(year, month)[1]
    first = date(year, month, min(day, days_in_month))
    last = date(year, month, min(day + 9, days_in_month))
    return edge_reading(radiator_chain, first, last, tz)


def next_month(year: int, month: int) -> tuple[int, int]:
    return (year + 1, 1) if month == 12 else (year, month + 1)


def previous_month(year: int, month: int) -> tuple[int, int]:
    return (year - 1, 12) if month == 1 else (year, month - 1)


def month_windows(
    config: CostsConfig, all_chains: dict[str, Chain], year: int, month: int, tz: tzinfo
) -> dict[str, tuple[datetime, datetime] | None]:
    """Per radiator, the readings that open the month and the next one."""
    following = next_month(year, month)
    windows: dict[str, tuple[datetime, datetime] | None] = {}
    for radiator_id, radiator_chain in all_chains.items():
        start = month_edge(config, radiator_chain, year, month, tz)
        end = month_edge(config, radiator_chain, *following, tz)
        windows[radiator_id] = (start.at, end.at) if start and end else None
    return windows


def last_complete_month(
    config: CostsConfig, all_chains: dict[str, Chain], tz: tzinfo
) -> tuple[int, int] | None:
    """The newest month for which some radiator has the readings at both edges."""
    found: tuple[int, int] | None = None
    for radiator_chain in all_chains.values():
        for link in radiator_chain.readings:
            day = _local_day(link.at, tz)
            month = previous_month(day.year, day.month)
            windows = month_windows(
                config, {radiator_chain.radiator.id: radiator_chain}, *month, tz
            )
            if windows[radiator_chain.radiator.id] is not None and (found is None or month > found):
                found = month
    return found


def week_windows(
    all_chains: dict[str, Chain], start: date, tz: tzinfo
) -> dict[str, tuple[datetime, datetime] | None]:
    """Per radiator, the first readings taken on the week's first day and seven days later."""
    windows: dict[str, tuple[datetime, datetime] | None] = {}
    end = start + timedelta(days=7)
    for radiator_id, radiator_chain in all_chains.items():
        first = edge_reading(radiator_chain, start, start, tz)
        last = edge_reading(radiator_chain, end, end, tz)
        windows[radiator_id] = (first.at, last.at) if first and last else None
    return windows


# --- Shares and rooms -------------------------------------------------------------------------


def room_radiators(config: CostsConfig, room: str) -> list[str]:
    return [radiator.id for radiator in config.radiators if radiator.room == room]


def area_share(config: CostsConfig, room: str) -> Fraction:
    """A room's share of the floor area, or 0 while not every room has an area (rule K5)."""
    if not config.areas_known:
        return Fraction(0)
    total = sum((r.area or Fraction(0) for r in config.rooms), Fraction(0))
    found = config.room(room)
    return (found.area or Fraction(0)) / total if found and total else Fraction(0)


def shares(
    config: CostsConfig, by_radiator: dict[str, tuple[Fraction | None, Fraction | None]]
) -> tuple[dict[str, Fraction | None], bool]:
    """Each room's share of the flat's units, and whether they are shares of raw units."""
    rated = all(values[1] is not None for values in by_radiator.values())
    index = 1 if rated else 0
    per_room: dict[str, Fraction | None] = {}
    for room in config.rooms:
        values = [
            by_radiator.get(radiator_id, (None, None))[index]
            for radiator_id in room_radiators(config, room.id)
        ]
        per_room[room.id] = _sum(values) if values else Fraction(0)
    known = [value for value in per_room.values() if value is not None]
    total = sum(known, Fraction(0))
    if len(known) != len(per_room) or total == 0:
        return dict.fromkeys(per_room), not rated
    return {room: value / total for room, value in per_room.items() if value is not None}, not rated


# --- The bill (rule K6) -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LineCheck:
    """One allocator of a bill against the readings."""

    serial: str
    radiator: str
    billed: Fraction
    read: Fraction | None
    difference: Fraction | None
    counts: bool
    note: str = ""


@dataclass(frozen=True, slots=True)
class BillCheck:
    """A bill against the readings (rule K6)."""

    bill: Bill
    lines: tuple[LineCheck, ...]
    read_total_cents: int | None
    billed_total_cents: int
    note: str = ""
    compared: bool = True
    """Some radiator was read in the bill's period. A bill entered only for its price, for a
    period before the first reading, is not compared."""

    @property
    def total_difference_cents(self) -> int | None:
        if self.read_total_cents is None:
            return None
        return self.read_total_cents - self.billed_total_cents

    @property
    def differences(self) -> list[str]:
        """Every difference that counts, in words."""
        found: list[str] = [
            say(
                "bill_units",
                start=Date(self.bill.start),
                end=Date(self.bill.end),
                serial=line.serial,
                radiator=line.radiator,
                read=Num(show(line.read)),
                billed=Num(show(line.billed)),
            )
            for line in self.lines
            if line.counts and line.read is not None
        ]
        difference = self.total_difference_cents
        if difference:
            found.append(
                say(
                    "bill_total",
                    start=Date(self.bill.start),
                    end=Date(self.bill.end),
                    read=_euros(self.read_total_cents),
                    billed=_euros(self.billed_total_cents),
                )
            )
        return found


def _euros(amount: int | None) -> Num | str:
    return say("unknown") if amount is None else Num(euros_text(amount))


def check_bill(
    config: CostsConfig, bill: Bill, all_chains: dict[str, Chain], tz: tzinfo
) -> BillCheck:
    """Compare a bill with the readings: each allocator's rated units, then the heating total."""
    start = day_start(bill.start, tz)
    end = day_start(bill.end + timedelta(days=1), tz)
    devices = {
        device.serial: radiator_chain
        for radiator_chain in all_chains.values()
        for device in radiator_chain.radiator.devices
    }
    lines: list[LineCheck] = []
    for line in bill.allocators:
        radiator_chain = devices[line.serial]
        steps = [
            step
            for step in radiator_chain.steps
            if step.device.serial == line.serial and step.end > start and step.start < end
        ]
        straddles = any(step.start < start or step.end > end for step in steps)
        device = next(d for d in radiator_chain.radiator.devices if d.serial == line.serial)
        in_service = device.end is None or day_start(device.end, tz) > end
        reaches_end = any(
            link.at == end and link.device.serial == line.serial for link in radiator_chain.links
        )
        read = None if straddles else _sum(step.rated for step in steps)
        note = ""
        if not radiator_chain.links or radiator_chain.links[0].at >= end:
            read = None
            note = say("bill_no_readings")
        elif in_service and not reaches_end:
            read = None
            note = say("bill_no_reading_after")
        elif straddles:
            note = say("bill_no_reading_edge")
        elif read is None:
            problems = [step.problem for step in steps if step.problem]
            note = (
                say("bill_line_problem", why=problems[0])
                if problems
                else say("bill_factor_unknown")
            )
        elif not steps:
            read = None
            note = say("bill_nothing_read")
        difference = None if read is None else read - line.rated_units
        counts = difference is not None and abs(difference) > line.tolerance
        lines.append(
            LineCheck(
                line.serial,
                radiator_chain.radiator.name,
                line.rated_units,
                read,
                difference,
                counts,
                note,
            )
        )
    windows = {
        radiator_id: period_window(radiator_chain, start, end, to_the_end=True)
        for radiator_id, radiator_chain in all_chains.items()
    }
    read_figure = figure(
        config, all_chains, windows, (bill.start, bill.end + timedelta(days=1)), None, tz
    )
    read_total = read_figure.total()
    compared = any(c.links and c.links[0].at < end for c in all_chains.values())
    note = ""
    if not compared:
        note = say("bill_price_only")
    elif read_total is None:
        reasons = [*read_figure.missing, *read_figure.not_priced]
        note = say("reasons", parts=Joined(reasons, "; "))
    return BillCheck(
        bill,
        tuple(lines),
        cents(read_total) if read_total is not None else None,
        cents(bill.heating_total),
        note,
        compared,
    )


def billed_parts(config: CostsConfig, bill: Bill) -> dict[str, int] | None:
    """The bill's heating total in cents per room (and ``base`` for the flat's base share while
    rooms have no areas), by the largest-remainder method; ``None`` without the bill's table of
    allocators."""
    if not bill.allocators:
        return None
    serial_room = {
        device.serial: radiator.room for radiator in config.radiators for device in radiator.devices
    }
    exact: dict[str, Fraction] = {room.id: Fraction(0) for room in config.rooms}
    for line in bill.allocators:
        room_id = serial_room.get(line.serial)
        if room_id is not None:
            exact[room_id] = (
                exact.get(room_id, Fraction(0)) + line.rated_units * bill.price_per_unit
            )
    if config.areas_known:
        for room in config.rooms:
            exact[room.id] += bill.base_share * area_share(config, room.id)
    else:
        exact[BASE] = bill.base_share
    keys = list(exact)
    split = distribute(cents(bill.heating_total), [exact[key] for key in keys])
    return dict(zip(keys, split, strict=True))


# --- The monthly information (rule K6) --------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MonthCheck:
    """The monthly information of one month against the radiators' sum."""

    month: str
    units: Fraction | None
    kwh: Fraction | None
    radiators: Fraction | None
    difference: Fraction | None
    kwh_change: Fraction | None
    radiators_change: Fraction | None


def check_monthly(
    config: CostsConfig, ledger: Ledger, all_chains: dict[str, Chain], tz: tzinfo
) -> list[MonthCheck]:
    """Each month of monthly information: in units against the radiators' rated units; in kWh
    only shown beside them, with the change from the month before compared as a ratio."""
    figures = ledger.monthly_figures()
    result: list[MonthCheck] = []

    def radiators_of(month: str) -> Fraction | None:
        year, number = int(month[:4]), int(month[5:])
        windows = month_windows(config, all_chains, year, number, tz)
        if any(window is None for window in windows.values()):
            return None
        rated = [all_chains[r].units(*w)[1] for r, w in windows.items() if w is not None]
        return _sum(rated)

    for month in sorted(figures):
        entry = figures[month]
        year, number = int(month[:4]), int(month[5:])
        before = "{:04d}-{:02d}".format(*previous_month(year, number))
        radiators = radiators_of(month)
        difference = (
            radiators - entry.units if radiators is not None and entry.units is not None else None
        )
        kwh_change: Fraction | None = None
        radiators_change: Fraction | None = None
        previous = figures.get(before)
        if entry.kwh is not None and previous is not None and previous.kwh:
            kwh_change = entry.kwh / previous.kwh
        radiators_before = radiators_of(before)
        if radiators is not None and radiators_before:
            radiators_change = radiators / radiators_before
        result.append(
            MonthCheck(
                month, entry.units, entry.kwh, radiators, difference, kwh_change, radiators_change
            )
        )
    return result


# --- Long-term statistics (rule K10) ----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Point:
    """One hour of a radiator's statistics: the reading shown and the units counted so far."""

    hour: datetime
    state: Fraction
    total: Fraction


def statistic_points(radiator_chain: Chain) -> list[Point]:
    """Per reading, at the start of its hour: the value read and the raw units counted since the
    first reading. A difference that is not known adds nothing; the newest reading of an hour
    wins."""
    points: dict[datetime, Point] = {}
    steps = sorted(radiator_chain.steps, key=lambda step: step.end)
    total = Fraction(0)
    counted = 0
    for link in radiator_chain.readings:
        while counted < len(steps) and steps[counted].end <= link.at:
            total += steps[counted].raw or Fraction(0)
            counted += 1
        hour = link.at.replace(minute=0, second=0, microsecond=0)
        assert link.value is not None  # noqa: S101  (readings always have a value)
        points[hour] = Point(hour, link.value, total)
    return [points[hour] for hour in sorted(points)]


def problems(
    config: CostsConfig, ledger: Ledger, all_chains: dict[str, Chain], tz: tzinfo
) -> list[str]:
    """What the problem sensor names (rule K11): a held reading, readings that go down, and a
    bill that differs from the readings beyond rule K6's tolerance."""
    found: list[str] = []
    for radiator in config.radiators:
        held = ledger.held(radiator.id)
        if held is not None:
            found.append(
                say(
                    "reading_held",
                    name=radiator.name,
                    value=Num(number_text(held.value)),
                    day=Date(_local_day(held.time, tz)),
                )
            )
        for step in all_chains[radiator.id].steps:
            if isinstance(step.problem, Said) and step.problem.key == "readings_down":
                found.append(step.problem)
    for bill in config.bills:
        found.extend(check_bill(config, bill, all_chains, tz).differences)
    return found
