"""The calculator for the heating (concept section 15.7, rule K9).

Pure: no Home Assistant import. It computes and changes nothing (rule K1): it reads the chains of
readings and the counters' hours, and returns an answer.

**The question**: a room's or every room's comfort, eco or away temperature changed by some
kelvin; the comfort hours of a day lengthened or shortened by some hours; or, for comparison, the
home in ``away`` for some days. Over a past period the owner chooses, by default the last complete
heating season with readings (1 July to 30 June), else everything since readings began.

**The answer** recomputes the degree-hours of each radiator's room, hour by hour over the
period's reading intervals, with the changed targets and the same outdoor temperatures, and
multiplies the difference by the allocator's factor fitted over those intervals (a ratio of sums,
15.7). It is given as a difference to what was read, in units, in percent and, where a price
exists, in euros of that price's kind; with a range from the fit's spread (the factor plus and
minus its spread) and nothing else, and with what the model leaves out, the outdoor temperature
first where the table's long-term means were used.

**It answers only** when, for every radiator it covers, the period holds at least three reading
intervals with positive degree-hours that together cover at least 90 days; otherwise it says what
is missing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, tzinfo
from fractions import Fraction
from typing import Any, Final

from . import estimate, model
from .counters import Hour, hour_key, hour_start
from .ledger import day_start
from .model import Chain, Kind, Rough
from .money import cents
from .schema import CostsConfig

COMFORT_TEMPERATURE: Final = "comfort_temperature"
ECO_TEMPERATURE: Final = "eco_temperature"
AWAY_TEMPERATURE: Final = "away_temperature"
COMFORT_HOURS: Final = "comfort_hours"
AWAY_DAYS: Final = "away_days"
CHANGES: Final = (
    COMFORT_TEMPERATURE,
    ECO_TEMPERATURE,
    AWAY_TEMPERATURE,
    COMFORT_HOURS,
    AWAY_DAYS,
)
COOLING_TARGET: Final = "cooling_target"
"""The cooling target of a cooled room changed by some kelvin (work package 29, ``cooling.py``)."""
ALL_CHANGES: Final = (*CHANGES, COOLING_TARGET)
UNITS_OF_CHANGE: Final = {
    COMFORT_TEMPERATURE: "K",
    ECO_TEMPERATURE: "K",
    AWAY_TEMPERATURE: "K",
    COMFORT_HOURS: "h a day",
    AWAY_DAYS: "days",
}
_TEMPERATURE_REASONS: Final = {
    # A pre-heat runs at the comfort target (concept section 5.9), so a changed comfort
    # temperature changes its hours as it changes the comfort hours.
    COMFORT_TEMPERATURE: ("comfort", "preheat"),
    ECO_TEMPERATURE: ("eco",),
    AWAY_TEMPERATURE: ("away",),
}
# The reasons whose hours a day in away spends at the away temperature instead.
_AWAY_INSTEAD: Final = ("comfort", "preheat", "eco")

MIN_INTERVALS: Final = 3
MIN_DAYS: Final = 90

CAVEAT_OUTDOOR: Final = (
    "The outdoor temperature is the table's long-term monthly mean for some of these months, not "
    "the real one: a month 2 K colder than its mean, at about 15 K between inside and outside, "
    "makes the factor and the stated saving about 13 % too large. Entering the real monthly "
    "values (outdoor_temperatures.months in costs.yaml) removes most of it."
)
CAVEAT_SETBACK: Final = (
    "This is a longer or deeper setback: it saves less than its degree-hours say, because the "
    "room and its walls keep heat through the setback and are warmed again afterwards."
)
CAVEAT_WALLS: Final = (
    "Heat stored in the walls is not modelled: the room follows a changed target with a delay."
)
CAVEATS_ALWAYS: Final = (
    "Heat from and to the neighbours' flats is not modelled.",
    "The sun, cooking and people are not modelled.",
    "The allocators' start temperature is not modelled: a lukewarm radiator may count nothing.",
    "The building's own regulation of the flow temperature is not modelled.",
    "The price per unit depends on the whole building's consumption, so a saving of the flat "
    "changes the price only a little and the units a lot.",
    "A saving reduces only the consumption share of the bill; the base share stays.",
    "A widely repeated rule of thumb says each kelvin less saves about 6 % of the heating energy "
    "(BUND Naturschutz); the Umweltbundesamt says only that every degree less saves energy. The "
    "figure above is this flat's own.",
)


@dataclass(frozen=True, slots=True)
class Question:
    change: str
    amount: float
    room: str | None = None
    """``None``: every room."""
    start: date | None = None
    end: date | None = None
    """The period's first and last day; ``None``: the default."""


@dataclass
class Answer:
    """What the calculator says: an answer, or a refusal with what is missing."""

    question: Question
    answered: bool
    period: tuple[date, date] | None = None
    missing: list[str] = field(default_factory=list)
    basis: str = "raw"
    units: float | None = None
    units_range: tuple[float, float] | None = None
    read_units: float | None = None
    percent: float | None = None
    percent_range: tuple[float, float] | None = None
    euros: float | None = None
    euros_range: tuple[float, float] | None = None
    euros_kind: str | None = None
    not_priced: str | None = None
    degree_hours: float | None = None
    degree_hours_changed: float | None = None
    radiators: dict[str, dict[str, Any]] = field(default_factory=dict)
    excluded: list[str] = field(default_factory=list)
    caveats: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        """The service's response and the sensor's attributes."""
        question = self.question
        return {
            "status": "answered" if self.answered else "refused",
            "change": question.change,
            "amount": question.amount,
            "unit_of_change": UNITS_OF_CHANGE.get(question.change),
            "room": question.room or "all",
            "period": [day.isoformat() for day in self.period] if self.period else None,
            "missing": list(self.missing),
            "basis": self.basis,
            "units": self.units,
            "units_range": list(self.units_range) if self.units_range else None,
            "read_units": self.read_units,
            "percent": self.percent,
            "percent_range": list(self.percent_range) if self.percent_range else None,
            "euros": self.euros,
            "euros_range": list(self.euros_range) if self.euros_range else None,
            "euros_kind": self.euros_kind,
            "not_priced": self.not_priced,
            "degree_hours": self.degree_hours,
            "degree_hours_changed": self.degree_hours_changed,
            "radiators": self.radiators,
            "excluded": list(self.excluded),
            "caveats": list(self.caveats),
        }


def default_period(chains: Mapping[str, Chain], now: datetime, tz: tzinfo) -> tuple[date, date]:
    """The last complete heating season with readings, else everything since readings began."""
    today = now.astimezone(tz).date()
    readings = sorted(
        link.at.astimezone(tz).date() for chain in chains.values() for link in chain.readings
    )
    season_end = estimate.season_start(today) - timedelta(days=1)
    while readings and season_end >= readings[0]:
        season_first = estimate.season_start(season_end)
        if any(season_first <= day <= season_end for day in readings):
            return season_first, season_end
        season_end = season_first - timedelta(days=1)
    return (readings[0] if readings else today), today


def _positive(value: float) -> float:
    return value if value > 0 else 0.0


def _hour_degree_hours(record: Hour, shift: Mapping[str, float]) -> float:
    """An hour's degree-hours from its reasons, with each reason's target shifted."""
    out = record.outdoor
    if out is None:
        return 0.0
    total = 0.0
    for reason, (hours, target_hours) in record.reasons.items():
        if hours <= 0:
            continue
        target = target_hours / hours + shift.get(reason, 0.0)
        total += _positive(target - out) * hours
    return total


def _hour_keys(intervals: Sequence[estimate.Interval]) -> list[int]:
    keys: set[int] = set()
    for interval in intervals:
        keys.update(range(hour_key(interval.start), hour_key(interval.end)))
    return sorted(keys)


def _comfort_hours_change(
    records: Mapping[int, Hour],
    keys: Sequence[int],
    amount: float,
    tz: tzinfo,
    by_day: dict[date, float] | None = None,
) -> float:
    """The change of degree-hours when each day's comfort hours are ``amount`` hours longer
    (eco hours next to comfort ones become comfort) or shorter (the reverse)."""
    days: dict[date, list[int]] = {}
    for key in keys:
        if key in records:
            days.setdefault(hour_start(key).astimezone(tz).date(), []).append(key)
    lengthen = amount > 0
    take_from, take_to = ("eco", "comfort") if lengthen else ("comfort", "eco")
    change = 0.0
    for day, day_keys in days.items():
        other = [k for k in day_keys if records[k].reasons.get(take_to, (0.0, 0.0))[0] > 0]
        candidates = [k for k in day_keys if records[k].reasons.get(take_from, (0.0, 0.0))[0] > 0]
        if not other or not candidates:
            continue  # a day without comfort or without eco hours (away, off) stays as it is
        candidates.sort(key=lambda k: (min(abs(k - o) for o in other), k))
        left = abs(amount)
        for key in candidates:
            if left <= 0:
                break
            record = records[key]
            hours, old_target = record.reason_hours(take_from)
            new_target = record.setpoint(take_to)
            if new_target is None:
                new_target = record.reason_hours(take_to)[1]
            if new_target is None:
                new_target = _day_mean_target(records, other, take_to)
            out = record.outdoor
            if old_target is None or new_target is None or out is None:
                continue
            taken = min(hours, left)
            step = taken * (_positive(new_target - out) - _positive(old_target - out))
            change += step
            if by_day is not None:
                by_day[day] = by_day.get(day, 0.0) + step
            left -= taken
    return change


def _day_mean_target(records: Mapping[int, Hour], keys: Sequence[int], reason: str) -> float | None:
    hours = sum(records[k].reasons.get(reason, (0.0, 0.0))[0] for k in keys)
    total = sum(records[k].reasons.get(reason, (0.0, 0.0))[1] for k in keys)
    return total / hours if hours else None


def _away_days_change(
    records: Mapping[int, Hour], keys: Sequence[int], amount: float, tz: tzinfo
) -> float:
    """``amount`` days in ``away``: the mean change of a day's degree-hours when its comfort,
    pre-heat and eco hours are at the away temperature, times the days."""
    per_day: dict[date, float] = {}
    for key in keys:
        record = records.get(key)
        if record is None or record.outdoor is None:
            continue
        away = record.setpoint("away")
        if away is None:
            continue
        out = record.outdoor
        change = 0.0
        for reason in _AWAY_INSTEAD:
            hours, target = record.reason_hours(reason)
            if hours and target is not None:
                change += hours * (_positive(away - out) - _positive(target - out))
        day = hour_start(key).astimezone(tz).date()
        per_day[day] = per_day.get(day, 0.0) + change
    if not per_day:
        return 0.0
    return sum(per_day.values()) / len(per_day) * amount


def _changed(
    question: Question,
    records: Mapping[int, Hour],
    keys: Sequence[int],
    tz: tzinfo,
) -> tuple[float, float]:
    """The degree-hours over ``keys`` as they were, and with the change."""
    base = sum(_hour_degree_hours(records[k], {}) for k in keys if k in records)
    change = question.change
    if change in _TEMPERATURE_REASONS:
        shift = dict.fromkeys(_TEMPERATURE_REASONS[change], question.amount)
        changed = sum(_hour_degree_hours(records[k], shift) for k in keys if k in records)
        return base, changed
    if change == COMFORT_HOURS:
        return base, base + _comfort_hours_change(records, keys, question.amount, tz)
    return base, base + _away_days_change(records, keys, question.amount, tz)


def _changes_by_day(
    question: Question, records: Mapping[int, Hour], keys: Sequence[int], tz: tzinfo
) -> dict[date, float]:
    """The change of degree-hours per local day, so that each day is priced at its own price
    (rule K4). Days away are the period's mean change of a day, spread evenly over its days."""
    found: dict[date, float] = {}
    change = question.change
    if change in _TEMPERATURE_REASONS:
        shift = dict.fromkeys(_TEMPERATURE_REASONS[change], question.amount)
        for key in keys:
            record = records.get(key)
            if record is not None:
                day = hour_start(key).astimezone(tz).date()
                difference = _hour_degree_hours(record, shift) - _hour_degree_hours(record, {})
                found[day] = found.get(day, 0.0) + difference
        return found
    if change == COMFORT_HOURS:
        _comfort_hours_change(records, keys, question.amount, tz, found)
        return found
    days = sorted({hour_start(key).astimezone(tz).date() for key in keys if key in records})
    total = _away_days_change(records, keys, question.amount, tz)
    return {day: total / len(days) for day in days} if days else {}


def _is_setback(question: Question) -> bool:
    if question.change in (ECO_TEMPERATURE, AWAY_TEMPERATURE):
        return question.amount < 0
    if question.change == COMFORT_HOURS:
        return question.amount < 0
    if question.change == AWAY_DAYS:
        return question.amount > 0
    return False


def _round(value: float, digits: int = 2) -> float:
    return round(value, digits)


def calculate(
    config: CostsConfig,
    chains: Mapping[str, Chain],
    hours: Mapping[str, Mapping[int, Hour]],
    question: Question,
    now: datetime,
    tz: tzinfo,
    rough: Rough | None = None,
) -> Answer:
    """Answer the question, or say what is missing (rule K9)."""
    answer = Answer(question, answered=False)
    if question.change not in CHANGES:
        answer.missing.append(f'"{question.change}" is not a change the calculator knows')
        return answer
    rooms = [room for room in config.rooms if question.room in (None, room.id)]
    if not rooms:
        answer.missing.append(f'"{question.room}" is not a room of the cost configuration')
        return answer
    start, end = (
        (question.start, question.end)
        if question.start is not None and question.end is not None
        else default_period(chains, now, tz)
    )
    if question.start is not None and question.end is None:
        start, end = question.start, now.astimezone(tz).date()
    if question.start is None and question.end is not None:
        answer.missing.append(
            f"the period ends on {question.end} but has no first day: give the first day "
            "(from) too, or neither for the default period"
        )
        return answer
    if end < start:
        answer.missing.append(f"the period's end {end} lies before its start {start}")
        return answer
    answer.period = (start, end)
    begins = day_start(start, tz)
    ends = day_start(end + timedelta(days=1), tz)

    chosen: list[tuple[Chain, Mapping[int, Hour], list[estimate.Interval], estimate.Fit, bool]] = []
    # A room with follows_away: false keeps its schedule while the home is away (concept section
    # 5.3, row 5): days away change nothing in it.
    kept = question.change == AWAY_DAYS
    still_rooms: list[str] = []
    for room in rooms:
        radiators = [chains[r] for r in model.room_radiators(config, room.id) if r in chains]
        if not radiators:
            continue
        records = hours.get(room.id)
        if room.own or records is None:
            names = ", ".join(chain.radiator.name for chain in radiators)
            answer.excluded.append(
                f"{room.name} ({names}): the system does not drive its radiators, so it has no "
                "degree-hours"
            )
            continue
        for radiator_chain in radiators:
            found = estimate.intervals(radiator_chain, records, config.outdoor, tz)
            inside = [i for i in found if begins <= i.start and i.end <= ends]
            fitted = [i for i in inside if i.fitted]
            days = sum(i.length_days for i in fitted)
            name = radiator_chain.radiator.name
            if len(fitted) < MIN_INTERVALS or days < MIN_DAYS:
                answer.missing.append(
                    f"{name}: {len(fitted)} reading interval(s) with positive degree-hours "
                    f"covering {days:.1f} days from {start} to {end}; the calculator needs at "
                    f"least {MIN_INTERVALS} covering {MIN_DAYS} days"
                )
                continue
            found_fit = estimate.fit(fitted)
            assert found_fit is not None  # noqa: S101  (fitted is not empty)
            still = kept and not room.follows_away
            if still and room.name not in still_rooms:
                still_rooms.append(room.name)
            chosen.append((radiator_chain, records, fitted, found_fit, still))
    if not chosen and not answer.missing:
        answer.missing.extend(answer.excluded or ["no radiator in the chosen rooms has readings"])
    if answer.missing:
        return answer

    rated = all(f.rated is not None for _, _, _, f, _ in chosen)
    answer.basis = "rated" if rated else "raw"
    total = low = high = read = base_all = changed_all = 0.0
    real = seen = 0.0
    parts: list[tuple[float, float, dict[date, float]]] = []
    for radiator_chain, records, fitted, found_fit, still in chosen:
        factor_and_spread = found_fit.factor(rated)
        assert factor_and_spread is not None  # noqa: S101  (rated checked above)
        factor, spread = factor_and_spread
        keys = _hour_keys(fitted)
        if still:
            base = changed = sum(_hour_degree_hours(records[k], {}) for k in keys if k in records)
            by_day: dict[date, float] = {}
        else:
            base, changed = _changed(question, records, keys, tz)
            by_day = _changes_by_day(question, records, keys, tz)
        difference = changed - base
        parts.append((factor, spread, by_day))
        units = factor * difference
        bounds = sorted(((factor - spread) * difference, (factor + spread) * difference))
        units_read = sum(float((i.rated if rated else i.raw) or 0) for i in fitted)
        total += units
        low += bounds[0]
        high += bounds[1]
        read += units_read
        base_all += base
        changed_all += changed
        for key in keys:
            record = records.get(key)
            if record is not None:
                real += record.real
                seen += record.seen
        answer.radiators[radiator_chain.radiator.id] = {
            "factor": round(factor, 6),
            "spread": round(spread, 6),
            "intervals": len(fitted),
            "days": _round(sum(i.length_days for i in fitted), 1),
            "read_units": _round(units_read),
            "units": _round(units),
        }
    answer.answered = True
    answer.units = _round(total)
    answer.units_range = (_round(low), _round(high))
    answer.read_units = _round(read)
    answer.degree_hours = _round(base_all, 1)
    answer.degree_hours_changed = _round(changed_all, 1)
    if read > 0:
        answer.percent = _round(total / read * 100, 1)
        answer.percent_range = (_round(low / read * 100, 1), _round(high / read * 100, 1))
    _price(config, answer, rated, rough, parts)
    answer.caveats.extend(
        f"{name} keeps its schedule while the home is away (follows_away: false in heating.yaml), "
        "so days away change nothing in it."
        for name in still_rooms
    )
    if seen and real < seen:
        answer.caveats.append(CAVEAT_OUTDOOR)
    setback = _is_setback(question) and not all(still for *_, still in chosen)
    answer.caveats.append(CAVEAT_SETBACK if setback else CAVEAT_WALLS)
    answer.caveats.extend(CAVEATS_ALWAYS)
    return answer


def _price(
    config: CostsConfig,
    answer: Answer,
    rated: bool,
    rough: Rough | None,
    parts: Sequence[tuple[float, float, Mapping[date, float]]],
) -> None:
    """Euros day by day at each day's price (rule K4: its bill's, else a price whose range
    covers it, else the newest bill before it; else the rough scale), in the weakest kind of
    the prices used. Not priced while a scale or factor is unknown, except by the rough scale,
    which spreads euros over raw units too (rule K2), nor while a day has no price at all."""
    euros = low = high = Fraction(0)
    kinds: set[Kind] = set()
    unknown_factor = False
    no_price: set[date] = set()
    for factor, spread, by_day in parts:
        for day, difference in sorted(by_day.items()):
            if difference == 0:
                continue
            source = model.consumption_price(config, day, day)
            if source is not None and rated:
                price, kind = source.price, source.kind
            elif source is None and rough is not None and rough.rated == rated:
                price, kind = rough.price, Kind.ROUGH
            elif source is not None or (rough is not None and rough.rated != rated):
                unknown_factor = True
                continue
            else:
                no_price.add(day)
                continue
            kinds.add(kind)
            change = Fraction(difference)
            euros += Fraction(factor) * change * price
            ends = sorted(
                (
                    Fraction(factor - spread) * change * price,
                    Fraction(factor + spread) * change * price,
                )
            )
            low += ends[0]
            high += ends[1]
    if unknown_factor:
        answer.not_priced = "the scale or rating factor of an allocator is unknown"
        return
    if no_price:
        first, last = min(no_price), max(no_price)
        answer.not_priced = (
            f"no price covers {first}"
            if first == last
            else f"no price covers {first} to {last} ({len(no_price)} days with a change)"
        )
        return
    if not kinds:
        answer.euros = 0.0
        answer.euros_range = (0.0, 0.0)
        answer.euros_kind = None
        return
    answer.euros = cents(euros) / 100
    answer.euros_range = (cents(low) / 100, cents(high) / 100)
    answer.euros_kind = max(kinds).label
