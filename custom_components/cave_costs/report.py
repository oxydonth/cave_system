"""What the entities show (concept section 15.9), computed from the model in one pass.

Pure: no Home Assistant import. The integration builds a ``Report`` after every change (a
reading, a correction, a reload, a new day) and its entities only read from it, so everything
an entity shows is tested here without Home Assistant.

Every euro figure is rounded once to cents (rule K5): the flat's total is rounded, and the rooms
get it by the largest-remainder method, together with the base share while it is shown for the
flat only, so that the parts always add up to the total shown. Every figure says what it is
(rule K2): ``kind`` is the weakest kind in it, ``parts`` lists each part with its own.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, tzinfo
from fractions import Fraction
from typing import Any, Final

from . import effect, model
from .const import BASE, HOME
from .counters import Hour
from .estimate import HOW_TEXT, Days, IntervalCache, radiator_days
from .language import Date, Joined, Num, Said
from .ledger import Ledger, day_start, number_text
from .model import Chain, Figure, Kind, Part, Rough
from .money import cents, distribute, euros_text
from .schema import CostsConfig
from .texts import say

PERIODS: Final = ("last_month", "this_period", "previous_period")
# The estimate's periods (rule K7, concept section 15.7): days and weeks have no readings.
ESTIMATE_PERIODS: Final = ("today", "yesterday", "this_week", "last_week")
ESTIMATE_NOTE: Final = say("note_estimate")
DAYS_SHOWN: Final = 14


def _units(value: Fraction | None) -> float | None:
    """Units for a state: two decimals at most."""
    return None if value is None else round(float(value), 2)


def _euros(amount: int | None) -> float | None:
    return None if amount is None else amount / 100


def _local(instant: datetime | None, tz: tzinfo) -> str | None:
    return None if instant is None else instant.astimezone(tz).isoformat()


@dataclass
class Shown:
    """One entity's state and attributes."""

    state: Any
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass
class Report:
    """Everything the entities show."""

    radiators: dict[str, Shown] = field(default_factory=dict)
    units: dict[tuple[str, str], Shown] = field(default_factory=dict)
    costs: dict[tuple[str, str], Shown] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)
    bill_check: Shown = field(default_factory=lambda: Shown(None))
    monthly_information: Shown = field(default_factory=lambda: Shown(None))
    week_comparison: Shown = field(default_factory=lambda: Shown(None))
    changes: Shown | None = None
    """What did it bring? ``None`` without ``changes`` in the file."""
    chains: dict[str, Chain] = field(default_factory=dict)
    due: list[str] = field(default_factory=list)
    """Radiators whose reading this month's reminder asks for."""
    rough: Rough | None = None
    days: dict[str, Days] = field(default_factory=dict)
    """Per radiator, the estimated days (rule K7)."""


def scopes(config: CostsConfig) -> list[str]:
    """The flat (``home``) and each room, in the order the view shows them."""
    return [HOME, *(room.id for room in config.rooms)]


def _windows_for(
    radiator_ids: list[str], windows: dict[str, tuple[datetime, datetime] | None]
) -> dict[str, tuple[datetime, datetime] | None]:
    return {radiator_id: windows[radiator_id] for radiator_id in radiator_ids}


@dataclass
class _Period:
    """One period's windows, base-share days and description."""

    windows: dict[str, tuple[datetime, datetime] | None]
    days: tuple[date, date] | None
    label: str
    bill: Any = None


def _periods(
    config: CostsConfig, chains: dict[str, Chain], now: datetime, tz: tzinfo
) -> dict[str, _Period | None]:
    found: dict[str, _Period | None] = {}
    month = model.last_complete_month(config, chains, tz)
    if month is None:
        found["last_month"] = None
    else:
        following = model.next_month(*month)
        found["last_month"] = _Period(
            model.month_windows(config, chains, *month, tz),
            (date(*month, 1), date(*following, 1)),
            f"{month[0]:04d}-{month[1]:02d}",
        )
    start = model.period_start(config, now, tz)
    latest = max((link.at for chain in chains.values() for link in chain.readings), default=None)
    this_windows = {
        radiator_id: model.period_window(chain, start, now) for radiator_id, chain in chains.items()
    }
    end_day = latest.astimezone(tz).date() if latest is not None else start.astimezone(tz).date()
    found["this_period"] = _Period(
        this_windows,
        (start.astimezone(tz).date(), max(end_day, start.astimezone(tz).date())),
        f"since {(start - timedelta(seconds=1)).astimezone(tz).date()}",
    )
    previous = model.period_start(config, start - timedelta(seconds=1), tz)
    previous_windows = {
        radiator_id: model.period_window(chain, previous, start, to_the_end=True)
        for radiator_id, chain in chains.items()
    }
    first, last = previous.astimezone(tz).date(), start.astimezone(tz).date()
    bill = next(
        (b for b in config.bills if b.end == last - timedelta(days=1) and b.start <= first), None
    )
    found["previous_period"] = _Period(
        previous_windows, (first, last), f"{first} to {last - timedelta(days=1)}", bill
    )
    return found


def _parts(figure: Figure, total_cents: int | None) -> list[dict[str, Any]]:
    """Each part of a figure with its source and kind (rule K2). With a total, the parts get the
    total's cents by the largest-remainder method, so they add up to it exactly (rule K5);
    without one (not priced), each is rounded on its own."""
    merged: dict[tuple[bool, str, Kind], Fraction] = {}
    said: dict[tuple[bool, str, Kind], str] = {}
    for parts, base in ((figure.consumption, False), (figure.base, True)):
        for part in parts:
            key = (base, part.of, part.kind)
            merged[key] = merged.get(key, Fraction(0)) + part.euros
            said[key] = say("source_base_share", source=part.source) if base else part.source
    keys = list(merged)
    exact = [merged[key] for key in keys]
    shares = (
        distribute(total_cents, exact) if total_cents is not None else [cents(e) for e in exact]
    )
    return [
        {"source": said[key], "kind": key[2].label, "euros": _euros(amount)}
        for key, amount in zip(keys, shares, strict=True)
    ]


def _cost_shown(
    figure: Figure, total_cents: int | None, period: _Period, rough: Rough | None, base: str
) -> Shown:
    kind = figure.kind
    attributes: dict[str, Any] = {
        "period": period.label,
        "kind": model.NOT_PRICED if total_cents is None else (kind.label if kind else None),
        "parts": _parts(figure, total_cents),
        "base_share": base
        if figure.base_known
        else "not known: no bill and no advance payment cover these days",
    }
    if figure.not_priced:
        attributes["not_priced"] = list(figure.not_priced)
    if figure.missing:
        attributes["missing"] = list(figure.missing)
    if total_cents is not None and kind is Kind.ROUGH and rough is not None:
        attributes["note"] = rough.note
    return Shown(_euros(total_cents), attributes)


def _period_report(
    config: CostsConfig,
    chains: dict[str, Chain],
    period: _Period,
    name: str,
    rough: Rough | None,
    tz: tzinfo,
    report: Report,
) -> None:
    """Units and euros of the flat and of each room for one period."""
    flat = model.figure(config, chains, period.windows, period.days, rough, tz)
    room_figures = {
        room.id: model.figure(
            config,
            chains,
            _windows_for(model.room_radiators(config, room.id), period.windows),
            period.days,
            rough,
            tz,
            base_share=model.area_share(config, room.id),
        )
        for room in config.rooms
    }
    shares, _raw = model.shares(config, flat.by_radiator)
    previous_units: dict[str, Fraction | None] = {}
    if name == "last_month" and period.label:
        year, month = int(period.label[:4]), int(period.label[5:])
        before = model.month_windows(config, chains, *model.previous_month(year, month), tz)
        previous_flat = model.figure(config, chains, before, None, None, tz)
        previous_units[HOME] = previous_flat.units if previous_flat.raw == flat.raw else None
        for room in config.rooms:
            ids = model.room_radiators(config, room.id)
            room_before = model.figure(config, chains, _windows_for(ids, before), None, None, tz)
            previous_units[room.id] = room_before.units if room_before.raw == flat.raw else None

    # Euros: the flat's total rounded once, the rooms' share of it by the largest remainder.
    flat_total = flat.total()
    flat_cents = cents(flat_total) if flat_total is not None else None
    room_cents: dict[str, int | None] = dict.fromkeys(room_figures)
    base_where = "per room by floor area" if config.areas_known else "for the flat only"
    if flat_cents is not None:
        keys = list(room_figures)
        exact: list[Fraction] = []
        for key in keys:
            room_total = room_figures[key].total()
            exact.append(room_total if room_total is not None else Fraction(0))
        if not config.areas_known:
            keys.append(BASE)
            exact.append(flat.base_euros() or Fraction(0))
        split = distribute(flat_cents, exact)
        room_cents.update(
            {key: value for key, value in zip(keys, split, strict=True) if key != BASE}
        )
        base_cents = dict(zip(keys, split, strict=True)).get(BASE)
    else:
        base_cents = None

    # A billed period shows the bill's own figures (rule K2: billed is the strongest kind).
    billed: dict[str, int] | None = None
    if period.bill is not None:
        billed = model.billed_parts(config, period.bill)

    for scope in scopes(config):
        figure = flat if scope == HOME else room_figures[scope]
        attributes: dict[str, Any] = {
            "period": period.label,
            "basis": "raw" if figure.raw else "rated",
            "kind": "read",
            "radiators": {
                radiator_id: _units(values[1] if values[1] is not None else values[0])
                for radiator_id, values in figure.by_radiator.items()
            },
        }
        if figure.raw:
            attributes["note"] = model.RAW_NOTE
        if scope != HOME:
            share = shares.get(scope)
            attributes["share_percent"] = None if share is None else round(float(share * 100), 1)
        if figure.missing:
            attributes["missing"] = list(figure.missing)
        if name == "last_month":
            before_units = previous_units.get(scope)
            attributes["previous_month"] = _units(before_units)
            units = figure.units
            attributes["change_percent"] = (
                round(float((units - before_units) / before_units * 100), 1)
                if units is not None and before_units
                else None
            )
        report.units[(scope, name)] = Shown(_units(figure.units), attributes)

        total = flat_cents if scope == HOME else room_cents.get(scope)
        shown = _cost_shown(figure, total, period, rough, base_where)
        if scope == HOME and base_cents is not None:
            shown.attributes["base_share_euros"] = _euros(base_cents)
        if billed is not None and period.bill is not None:
            bill_key = scope if scope != HOME else None
            shown.attributes["billed"] = _euros(
                cents(period.bill.heating_total) if bill_key is None else billed.get(bill_key)
            )
            # The state is the bill's; `parts` are the bill's parts and add up to it, and the
            # readings' own figure stands beside it as `read`, with its parts in `read_parts`.
            source = say("source_bill", start=Date(period.bill.start), end=Date(period.bill.end))
            if scope == HOME:
                heating = cents(period.bill.heating_total)
                # One base share in `parts` and in `base_share_euros`: the share of the bill's
                # total that the largest-remainder split gives it, which the room rows add up to.
                base = billed.get(BASE, min(cents(period.bill.base_share), heating))
                billed_parts = [
                    {"source": source, "kind": Kind.BILLED.label, "euros": _euros(heating - base)},
                    {
                        "source": say("source_base_share", source=source),
                        "kind": Kind.BILLED.label,
                        "euros": _euros(base),
                    },
                ]
                state: int | None = heating
                if BASE in billed:
                    shown.attributes["base_share_euros"] = _euros(billed[BASE])
            elif bill_key in billed:
                state = billed[bill_key]
                billed_parts = [
                    {"source": source, "kind": Kind.BILLED.label, "euros": _euros(state)}
                ]
            else:
                state = None
            if state is not None:
                shown.attributes["read_parts"] = shown.attributes["parts"]
                shown.attributes["parts"] = billed_parts
                shown.state = _euros(state)
                shown.attributes["kind"] = Kind.BILLED.label
                shown.attributes["read"] = _euros(total)
        report.costs[(scope, name)] = shown


def _radiators(
    config: CostsConfig, ledger: Ledger, chains: dict[str, Chain], now: datetime, tz: tzinfo
) -> dict[str, Shown]:
    shown: dict[str, Shown] = {}
    start = model.period_start(config, now, tz)
    missing = {
        radiator.id: ledger.missing_reference_values(config, radiator, tz)
        for radiator in config.radiators
    }
    for radiator in config.radiators:
        latest = ledger.latest(radiator.id)
        held = ledger.held(radiator.id)
        chain = chains[radiator.id]
        window = model.period_window(chain, start, now)
        raw, rated = chain.units(*window) if window else (None, None)
        device = radiator.device_on(now.astimezone(tz).date())
        attributes: dict[str, Any] = {
            "radiator": radiator.name,
            "room": radiator.room,
            "serial": device.serial if device else None,
            "time": _local(latest.time if latest else None, tz),
            "age_days": (now - latest.time).days if latest else None,
            "source": latest.source if latest else None,
            "encrypted": latest.encrypted if latest else None,
            "reading_id": latest.id if latest else None,
            "units_this_period": _units(raw),
            "rated_units_this_period": _units(rated),
            "held": number_text(held.value) if held else None,
            "reference_value_needed": [
                (instant - timedelta(seconds=1)).astimezone(tz).date().isoformat()
                for instant, _reading in missing[radiator.id]
            ],
        }
        if latest is not None and latest.check_value:
            attributes["check_value"] = latest.check_value
        shown[radiator.id] = Shown(float(latest.value) if latest is not None else None, attributes)
    return shown


def _bills(config: CostsConfig, chains: dict[str, Chain], tz: tzinfo) -> tuple[Shown, list[str]]:
    checks = [model.check_bill(config, bill, chains, tz) for bill in config.bills]
    differences = [text for check in checks for text in check.differences]
    bills = []
    for check in checks:
        bills.append(
            {
                "period": f"{check.bill.start} to {check.bill.end}",
                "heating_total": euros_text(check.billed_total_cents),
                "from_readings": (
                    euros_text(check.read_total_cents)
                    if check.read_total_cents is not None
                    else None
                ),
                "difference": (
                    euros_text(check.total_difference_cents)
                    if check.total_difference_cents is not None
                    else None
                ),
                "note": check.note or None,
                "compared": check.compared,
                "allocators": [
                    {
                        "serial": line.serial,
                        "radiator": line.radiator,
                        "billed": float(line.billed),
                        "read": _units(line.read),
                        "difference": _units(line.difference),
                        "counts": line.counts,
                        "note": line.note or None,
                    }
                    for line in check.lines
                ],
            }
        )
    compared = [check for check in checks if check.compared]
    state: str | None
    if not checks:
        state = "no_bill"
    elif not compared:
        state = "not_compared"
    elif differences:
        state = "differs"
    elif any(c.read_total_cents is None for c in compared):
        state = "incomplete"
    else:
        state = "matches"
    return Shown(state, {"bills": bills, "differences": differences}), differences


def _monthly(config: CostsConfig, ledger: Ledger, chains: dict[str, Chain], tz: tzinfo) -> Shown:
    checks = model.check_monthly(config, ledger, chains, tz)
    if not checks:
        return Shown(None, {"months": []})
    latest = checks[-1]
    months = [
        {
            "month": check.month,
            "units": _units(check.units),
            "kwh": _units(check.kwh),
            "radiators_rated_units": _units(check.radiators),
            "difference": _units(check.difference),
            "kwh_change": None if check.kwh_change is None else round(float(check.kwh_change), 3),
            "radiators_change": (
                None if check.radiators_change is None else round(float(check.radiators_change), 3)
            ),
        }
        for check in checks
    ]
    state = latest.units if latest.units is not None else latest.kwh
    return Shown(
        _units(state),
        {
            "month": latest.month,
            "unit": "units" if latest.units is not None else "kWh",
            "months": months,
        },
    )


def _weeks(
    config: CostsConfig,
    chains: dict[str, Chain],
    weeks: tuple[date | None, date | None],
    tz: tzinfo,
    hours: Mapping[str, Mapping[int, Hour]],
) -> Shown:
    first, second = weeks
    if first is None or second is None:
        return Shown(None, {"week_a": None, "week_b": None})
    result: dict[str, Any] = {"week_a": first.isoformat(), "week_b": second.isoformat()}
    totals: list[Figure] = []
    for key, start in (("a", first), ("b", second)):
        windows = model.week_windows(chains, start, tz)
        figure = model.figure(config, chains, windows, None, None, tz)
        totals.append(figure)
        result[f"radiators_{key}"] = {
            radiator_id: _units(values[0]) for radiator_id, values in figure.by_radiator.items()
        }
        result[f"units_{key}"] = _units(figure.units_raw)
        # The weather of the week, from real temperatures only (rule K19); nothing is corrected.
        weather = effect.degree_days(config, hours, start, 7, tz)
        result[f"degree_days_{key}"] = None if weather is None else round(weather)
        result[f"missing_{key}"] = [
            chains[radiator_id].radiator.name
            for radiator_id, window in windows.items()
            if window is None
        ]
    a, b = totals[0].units_raw, totals[1].units_raw
    change = None if a is None or b is None or a == 0 else round(float((b - a) / a * 100), 1)
    result["note"] = say("note_week")
    return Shown(change, result)


def due_radiators(config: CostsConfig, ledger: Ledger, now: datetime, tz: tzinfo) -> list[str]:
    """The radiators this month's reminder asks for: none read since the reminder day began
    (rule K11). Empty before the reminder's moment and when there is no reminder."""
    reminder = config.reminder
    if reminder.day is None:
        return []
    local = now.astimezone(tz)
    day = date(local.year, local.month, reminder.day)
    moment = datetime.combine(day, reminder.at, tzinfo=tz)
    if local < moment:
        return []
    since = day_start(day, tz)
    due: list[str] = []
    for radiator in config.radiators:
        newest = [
            r for r in ledger.readings if r.radiator == radiator.id and r.superseded_by is None
        ]
        if not any(r.time >= since for r in newest):
            due.append(radiator.id)
    return due


def build(
    config: CostsConfig,
    ledger: Ledger,
    now: datetime,
    tz: tzinfo,
    *,
    weeks: tuple[date | None, date | None] = (None, None),
    extra_problems: list[str] | None = None,
    hours: Mapping[str, Mapping[int, Hour]] | None = None,
    cache: IntervalCache | None = None,
    settled: datetime | None = None,
    effects: Effects | None = None,
) -> Report:
    """Everything the entities show, as of ``now``; ``hours`` are the counters' records per room
    (concept section 15.7), from which the estimate's days come."""
    chains = model.chains(config, ledger, tz)
    rough_or_reason = model.rough_scale(config, chains, tz)
    rough = rough_or_reason if isinstance(rough_or_reason, Rough) else None
    report = Report(chains=chains, rough=rough)
    report.radiators = _radiators(config, ledger, chains, now, tz)
    for name, period in _periods(config, chains, now, tz).items():
        if period is None:
            for scope in scopes(config):
                report.units[(scope, name)] = Shown(None, {"period": None})
                report.costs[(scope, name)] = Shown(None, {"period": None, "kind": None})
            continue
        _period_report(config, chains, period, name, rough, tz, report)
    _estimates(config, chains, hours or {}, rough, now, tz, report, cache, settled)
    if rough is None and config.advance is not None:
        for (scope, _name), shown in report.costs.items():
            if scope == HOME:
                shown.attributes["rough_scale"] = rough_or_reason
    report.bill_check, differences = _bills(config, chains, tz)
    report.monthly_information = _monthly(config, ledger, chains, tz)
    report.week_comparison = _weeks(config, chains, weeks, tz, hours or {})
    report.problems = model.problems(config, ledger, chains, tz) + list(extra_problems or [])
    del differences
    report.due = due_radiators(config, ledger, now, tz)
    if config.changes:
        results = (effects or Effects()).ask(
            config, ledger, chains, hours or {}, now.astimezone(tz).date(), tz
        )
        report.changes = changes_shown(config, results)
    return report


# --- What did it bring? (rules K17 to K29) ------------------------------------------------------


@dataclass
class Effects:
    """The last answers of ``effect.evaluate``, which takes too long to ask at every refresh.

    They are computed again when what they come from changed: the applied configuration, the
    readings or the local day. Whoever adds hours of past days (the counters' catch-up after a
    restart) starts with a new one."""

    config: CostsConfig | None = None
    key: tuple[object, ...] | None = None
    results: tuple[effect.Result, ...] = ()

    def ask(
        self,
        config: CostsConfig,
        ledger: Ledger,
        chains: Mapping[str, Chain],
        hours: Mapping[str, Mapping[int, Hour]],
        today: date,
        tz: tzinfo,
    ) -> tuple[effect.Result, ...]:
        key = (today, tz, tuple(ledger.readings))
        if config != self.config or key != self.key:
            self.results = effect.evaluate(config, config.changes, chains, hours, today, tz)
            self.config, self.key = config, key
        return self.results


APART_SAID_FROM: Final = 30
"""Days between the sides from which the paragraph says how far apart they lie."""


def changes_shown(config: CostsConfig, results: tuple[effect.Result, ...]) -> Shown:
    """``sensor.cave_costs_changes``: the newest change's result, and per change its figures and
    the sentences of its paragraph."""
    state = results[0].outcome.value if results else None
    return Shown(state, {"changes": [_change_shown(config, result) for result in results]})


def _room_name(config: CostsConfig, room_id: str) -> str:
    room = config.room(room_id)
    return room.name if room is not None else room_id


def _spread(low: int, high: int) -> tuple[int, int]:
    """The size of a signed range, the smaller end first."""
    first, second = sorted((abs(low), abs(high)))
    return first, second


def _headline(result: effect.Result) -> Said:
    if result.low is not None and result.high is not None and _says_a_number(result):
        low, high = _spread(result.low, result.high)
        key = "change_less" if result.outcome is effect.Outcome.LESS else "change_more"
        return say(key, low=low, high=high)
    if result.outcome is effect.Outcome.WAITING:
        return say("change_waiting")
    return say("change_cannot_tell" if result.final else "change_cannot_tell_yet")


def _says_a_number(result: effect.Result) -> bool:
    """Rule K26: only ``less`` and ``more`` show a percentage of the result."""
    return result.outcome in (effect.Outcome.LESS, effect.Outcome.MORE)


def _reason(result: effect.Result) -> Said | None:
    radiator = result.radiator or ""
    match result.reason:
        case None:
            return None
        case effect.Reason.NOT_YET:
            if result.next_look is None:
                return None
            return say("change_not_yet", day=Date(result.next_look))
        case effect.Reason.TOO_SMALL:
            return say("change_too_small", percent=result.smallest_percent)
        case effect.Reason.REFERENCE_VALUE_MISSING:
            return say("change_reference_missing", radiator=radiator)
        case effect.Reason.UNITS_UNKNOWN:
            return say("change_units_unknown", radiator=radiator)
        case effect.Reason.READING_MISSING:
            return say("change_reading_missing", radiator=radiator)
        case effect.Reason.FACTOR_UNKNOWN:
            return say("change_factor_unknown", radiator=radiator)
        case effect.Reason.OTHER_ROOMS_TOO:
            return say("change_other_rooms")
        case effect.Reason.OUTDOOR_UNKNOWN:
            return say("change_outdoor_unknown")
        case effect.Reason.NO_HEATING_BEFORE:
            return say("change_no_heating_before")
        case effect.Reason.TOO_LITTLE_BEFORE:
            return say("change_little_before")
        case effect.Reason.TOO_LITTLE_AFTER:
            return say("change_little_after")
        case effect.Reason.AWAY:
            return say("change_away")


def _side_shown(side: effect.Side) -> dict[str, Any]:
    return {
        "first": side.first.isoformat(),
        "last": side.last.isoformat(),
        "days": side.days,
        "units": round(side.units, 1),
        "raw": side.raw,
        "degree_days": round(side.degree_days),
    }


def _side_said(key: str, side: effect.Side) -> Said:
    return say(
        key,
        first=Date(side.first),
        last=Date(side.last),
        days=side.days,
        units=Num(side.units, ".0f"),
        degree_days=Num(side.degree_days, ".0f"),
    )


def _radiator_said(figure: effect.RadiatorFigure, numbers: bool) -> Said | None:
    if figure.units_before is None or figure.units_after is None:
        return None
    line = say(
        "change_radiator",
        name=figure.name,
        before=Num(figure.units_before, ".0f"),
        after=Num(figure.units_after, ".0f"),
    )
    if not numbers or figure.percent is None:
        return say("change_radiator_only", line=line)
    key = "change_radiator_less" if figure.percent <= 0 else "change_radiator_more"
    return say(key, line=line, percent=abs(figure.percent))


def _conditions_said(config: CostsConfig, result: effect.Result) -> list[Said]:
    """Rule K27: what else was different."""
    said: list[Said] = []
    before_away = after_away = 0.0
    for conditions in result.conditions:
        room = _room_name(config, conditions.room)
        for key, before, after in (
            ("change_target", conditions.target_before, conditions.target_after),
            ("change_hours", conditions.on_hours_before, conditions.on_hours_after),
        ):
            if before is not None and after is not None:
                said.append(say(key, room=room, before=Num(before, ".1f"), after=Num(after, ".1f")))
        for key, moved in (
            ("change_comfort_moved", conditions.comfort_moved),
            ("change_eco_moved", conditions.eco_moved),
            ("change_hours_moved", conditions.hours_moved),
        ):
            if moved:
                said.append(say(key, room=room))
        before_away += conditions.away_share_before or 0.0
        after_away += conditions.away_share_after or 0.0
    if result.away_reservation:
        said.append(say("change_away_after" if after_away > before_away else "change_away_before"))
    return said


def _change_shown(config: CostsConfig, result: effect.Result) -> dict[str, Any]:
    numbers = _says_a_number(result)
    rooms = [_room_name(config, room) for room in result.rooms]
    lines: list[Said] = [
        say("change_whole_flat") if result.whole_flat else say("change_rooms", rooms=Joined(rooms))
    ]
    if len(result.days) > 1:
        lines.append(say("change_joined", days=Joined([Date(day) for day in result.days])))
    lines.append(_headline(result))
    reason = _reason(result)
    if reason is not None:
        lines.append(reason)
    if result.look_days is not None:
        lines.append(say("change_look", days=result.look_days))
    # ``not_yet`` has named the day already.
    if result.next_look is not None and result.reason is not effect.Reason.NOT_YET:
        lines.append(say("change_next_look", day=Date(result.next_look)))
    details: list[Said] = []
    if result.before is not None:
        details.append(_side_said("change_before", result.before))
    if result.after is not None:
        details.append(_side_said("change_after", result.after))
    if any(side is not None and side.raw for side in (result.before, result.after)):
        details.append(say("change_raw"))
    if result.apart_days is not None and result.apart_days > APART_SAID_FROM:
        details.append(say("change_apart", days=result.apart_days))
    details += filter(None, (_radiator_said(figure, numbers) for figure in result.radiators))
    if result.witnesses:
        names = [_room_name(config, witness.room) for witness in result.witnesses]
        details.append(say("change_witnesses", rooms=Joined(names)))
    if numbers and result.witness_percent is not None:
        key = "change_witness_less" if result.witness_percent <= 0 else "change_witness_more"
        details.append(say(key, percent=abs(result.witness_percent)))
    if result.no_witness is effect.NoWitness.FEW_ROOMS:
        details.append(say("change_few_rooms"))
    elif result.no_witness is effect.NoWitness.WHOLE_FLAT:
        details.append(say("change_no_witness_flat"))
    flat = None
    if numbers and result.flat_low is not None and result.flat_high is not None:
        flat = [result.flat_low, result.flat_high]
        key = "change_flat_less" if result.outcome is effect.Outcome.LESS else "change_flat_more"
        details.append(say(key, low=result.flat_low, high=result.flat_high))
    details += _conditions_said(config, result)
    return {
        "date": result.days[0].isoformat(),
        "dates": [day.isoformat() for day in result.days],
        "rooms": rooms,
        "whole_flat": result.whole_flat,
        "what": list(result.what),
        "result": result.outcome.value,
        "reason": reason,
        "range": [result.low, result.high] if numbers else None,
        "final": result.final,
        "next_look": result.next_look.isoformat() if result.next_look else None,
        "look_days": result.look_days,
        "before": _side_shown(result.before) if result.before else None,
        "after": _side_shown(result.after) if result.after else None,
        "apart_days": result.apart_days,
        "radiators": [
            {
                "name": figure.name,
                "room": _room_name(config, figure.room),
                "units_before": figure.units_before,
                "units_after": figure.units_after,
                "percent": figure.percent if numbers else None,
            }
            for figure in result.radiators
        ],
        "witnesses": [
            {
                "room": _room_name(config, witness.room),
                "percent": witness.percent if numbers else None,
            }
            for witness in result.witnesses
        ],
        "witness_percent": result.witness_percent if numbers else None,
        "flat": flat,
        "conditions": [
            {
                "room": _room_name(config, item.room),
                "target_before": item.target_before,
                "target_after": item.target_after,
                "on_hours_before": item.on_hours_before,
                "on_hours_after": item.on_hours_after,
                "comfort_before": item.comfort_before,
                "comfort_after": item.comfort_after,
                "eco_before": item.eco_before,
                "eco_after": item.eco_after,
                "away_share_before": item.away_share_before,
                "away_share_after": item.away_share_after,
            }
            for item in result.conditions
        ],
        "lines": lines,
        "details": details,
    }


# --- The estimate's days and weeks (rule K7) ----------------------------------------------------


def estimate_periods(now: datetime, tz: tzinfo) -> dict[str, tuple[date, date, str]]:
    """Each estimate period's first and last day and its label."""
    today = now.astimezone(tz).date()
    monday = today - timedelta(days=today.weekday())
    found = {
        "today": (today, today),
        "yesterday": (today - timedelta(days=1), today - timedelta(days=1)),
        "this_week": (monday, today),
        "last_week": (monday - timedelta(days=7), monday - timedelta(days=1)),
    }
    return {
        name: (first, last, first.isoformat() if first == last else f"{first} to {last}")
        for name, (first, last) in found.items()
    }


def day_figure(
    config: CostsConfig,
    days: Mapping[str, Days],
    radiator_ids: list[str],
    first: date,
    last: date,
    rough: Rough | None,
    base_share: Fraction,
    names: Mapping[str, str],
) -> tuple[Figure, set[str]]:
    """Estimated units and euros of some radiators over some days, like ``model.figure``: each
    radiator-day priced at its day's price (rule K4), or by the rough scale; ``estimated``
    euros, or ``rough`` by the rough scale (rule K2)."""
    figure = Figure()
    how: set[str] = set()
    for radiator_id in radiator_ids:
        found = days.get(radiator_id)
        raw_total: Fraction | None = Fraction(0)
        rated_total: Fraction | None = Fraction(0)
        day = first
        while day <= last:
            if found is None or day not in found.raw or day in found.unknown:
                name = names[radiator_id]
                reason = say("no_estimate_for", name=name, day=Date(day))
                if found is not None and found.first is None:
                    reason = say("no_readings_yet", name=name)
                elif found is not None and found.first is not None and day < found.first:
                    reason = say("no_readings_before", name=name, day=Date(found.first))
                elif found is not None and day in found.unknown:
                    reason = (
                        say(
                            "no_estimate_all_why",
                            name=name,
                            day=Date(day),
                            why=found.problems[0],
                        )
                        if found.problems
                        else say("no_estimate_all", name=name, day=Date(day))
                    )
                if reason not in figure.missing:
                    figure.missing.append(reason)
                raw_total = rated_total = None
                day += timedelta(days=1)
                continue
            how.update(found.how.get(day, set()))
            raw = Fraction(found.raw[day], 100)
            rated = (
                Fraction(found.rated[day], 100)
                if found.rated is not None and day in found.rated
                else None
            )
            raw_total = None if raw_total is None else raw_total + raw
            rated_total = None if rated_total is None or rated is None else rated_total + rated
            source = model.consumption_price(config, day, day)
            if source is not None and rated is not None:
                figure.consumption.append(
                    Part(
                        rated * source.price,
                        max(Kind.ESTIMATED, source.kind),
                        source.label,
                        source.of,
                    )
                )
            elif source is None and rough is not None and (rated is not None or not rough.rated):
                units = rated if rough.rated else raw
                assert units is not None  # noqa: S101  (checked above)
                figure.consumption.append(
                    Part(
                        units * rough.price,
                        Kind.ROUGH,
                        say("source_advance"),
                        "advance",
                    )
                )
            else:
                reason = (
                    say("factor_unknown", name=names[radiator_id])
                    if source is not None or rough is not None
                    else say("no_price_day", name=names[radiator_id], day=Date(day))
                )
                if reason not in figure.not_priced:
                    figure.not_priced.append(reason)
            day += timedelta(days=1)
        figure.by_radiator[radiator_id] = (raw_total, rated_total)
        figure.units_raw = (
            None if raw_total is None or figure.units_raw is None else figure.units_raw + raw_total
        )
        figure.units_rated = (
            None
            if rated_total is None or figure.units_rated is None
            else figure.units_rated + rated_total
        )
    if base_share:
        model.add_base(config, first, last + timedelta(days=1), rough, figure, base_share)
    return figure, how


def _estimates(
    config: CostsConfig,
    chains: dict[str, Chain],
    hours: Mapping[str, Mapping[int, Hour]],
    rough: Rough | None,
    now: datetime,
    tz: tzinfo,
    report: Report,
    cache: IntervalCache | None = None,
    settled: datetime | None = None,
) -> None:
    """Units and euros of today, yesterday, this week and last week, estimated (rule K7)."""
    names = {radiator.id: radiator.name for radiator in config.radiators}
    for radiator in config.radiators:
        room = config.room(radiator.room)
        records = None if room is None or room.own else hours.get(radiator.room)
        report.days[radiator.id] = radiator_days(
            chains[radiator.id], records, config.outdoor, now, tz, cache=cache, settled=settled
        )
    base_where = "per room by floor area" if config.areas_known else "for the flat only"
    today = now.astimezone(tz).date()
    for name, (first, last, label) in estimate_periods(now, tz).items():
        flat, flat_how = day_figure(
            config,
            report.days,
            [radiator.id for radiator in config.radiators],
            first,
            last,
            rough,
            Fraction(1),
            names,
        )
        rooms = {
            room.id: day_figure(
                config,
                report.days,
                model.room_radiators(config, room.id),
                first,
                last,
                rough,
                model.area_share(config, room.id),
                names,
            )
            for room in config.rooms
        }
        flat_total = flat.total()
        flat_cents = cents(flat_total) if flat_total is not None else None
        room_cents: dict[str, int | None] = dict.fromkeys(rooms)
        base_cents: int | None = None
        if flat_cents is not None:
            keys = list(rooms)
            exact = [rooms[key][0].total() or Fraction(0) for key in keys]
            if not config.areas_known:
                keys.append(BASE)
                exact.append(flat.base_euros() or Fraction(0))
            split = dict(zip(keys, distribute(flat_cents, exact), strict=True))
            room_cents.update({key: split[key] for key in rooms})
            base_cents = split.get(BASE)
        else:
            # The flat has no figure (a radiator without an estimate): each room that has one
            # is rounded on its own.
            for key, (room_figure, _how) in rooms.items():
                room_total = room_figure.total()
                room_cents[key] = cents(room_total) if room_total is not None else None
        period = _Period({}, (first, last + timedelta(days=1)), label)
        for scope in scopes(config):
            figure, how = (flat, flat_how) if scope == HOME else rooms[scope]
            attributes: dict[str, Any] = {
                "period": label,
                "basis": "raw" if figure.raw else "rated",
                "kind": Kind.ESTIMATED.label,
                "how": [HOW_TEXT[key] for key in sorted(how)],
                "radiators": {
                    radiator_id: _units(values[1] if values[1] is not None else values[0])
                    for radiator_id, values in figure.by_radiator.items()
                },
                "note": ESTIMATE_NOTE,
            }
            if figure.missing:
                attributes["missing"] = list(figure.missing)
            if name == "today":
                attributes["days"] = _days_list(
                    report.days,
                    [r.id for r in config.radiators if scope in (HOME, r.room)],
                    today,
                )
            report.units[(scope, name)] = Shown(_units(figure.units), attributes)
            total = flat_cents if scope == HOME else room_cents.get(scope)
            shown = _cost_shown(figure, total, period, rough, base_where)
            if scope == HOME and base_cents is not None:
                shown.attributes["base_share_euros"] = _euros(base_cents)
            report.costs[(scope, name)] = shown


def _days_list(days: Mapping[str, Days], radiator_ids: list[str], today: date) -> list[Any]:
    """The last days with their estimated units (rated where every radiator's are known) and
    how they were estimated, newest first; ``None`` where a radiator has none."""
    rated = all(days[r].rated is not None for r in radiator_ids)
    found: list[Any] = []
    for back in range(DAYS_SHOWN):
        day = today - timedelta(days=back)
        total: int | None = 0
        how: set[str] = set()
        for radiator_id in radiator_ids:
            radiator = days[radiator_id]
            values = radiator.rated if rated and radiator.rated is not None else radiator.raw
            if day not in values or day in radiator.unknown or total is None:
                total = None
                continue
            total += values[day]
            how.update(radiator.how.get(day, set()))
        found.append(
            {
                "day": day.isoformat(),
                "units": None if total is None else total / 100,
                "how": sorted(how),
            }
        )
    return found
