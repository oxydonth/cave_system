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

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, tzinfo
from fractions import Fraction
from typing import Any, Final

from . import model
from .const import BASE, HOME
from .ledger import Ledger, day_start, number_text
from .model import Chain, Figure, Kind, Rough
from .money import cents, distribute, euros_text
from .schema import CostsConfig

PERIODS: Final = ("last_month", "this_period", "previous_period")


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
    chains: dict[str, Chain] = field(default_factory=dict)
    due: list[str] = field(default_factory=list)
    """Radiators whose reading this month's reminder asks for."""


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
    merged: dict[tuple[str, Kind], Fraction] = {}
    for parts, prefix in ((figure.consumption, ""), (figure.base, "base share, ")):
        for part in parts:
            label = part.label.split(", ", 1)[1] if ", " in part.label else part.label
            key = (f"{prefix}{label}", part.kind)
            merged[key] = merged.get(key, Fraction(0)) + part.euros
    keys = list(merged)
    exact = [merged[key] for key in keys]
    shares = (
        distribute(total_cents, exact) if total_cents is not None else [cents(e) for e in exact]
    )
    return [
        {"source": label, "kind": kind.label, "euros": _euros(amount)}
        for (label, kind), amount in zip(keys, shares, strict=True)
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
            source = f"the bill {period.bill.start} to {period.bill.end}"
            if scope == HOME:
                heating = cents(period.bill.heating_total)
                # One base share in `parts` and in `base_share_euros`: the share of the bill's
                # total that the largest-remainder split gives it, which the room rows add up to.
                base = billed.get(BASE, min(cents(period.bill.base_share), heating))
                billed_parts = [
                    {"source": source, "kind": Kind.BILLED.label, "euros": _euros(heating - base)},
                    {
                        "source": f"base share, {source}",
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
        result[f"missing_{key}"] = [
            chains[radiator_id].radiator.name
            for radiator_id, window in windows.items()
            if window is None
        ]
    a, b = totals[0].units_raw, totals[1].units_raw
    change = None if a is None or b is None or a == 0 else round(float((b - a) / a * 100), 1)
    result["note"] = (
        "Raw units of each radiator compared with itself: a real measurement in any scale."
    )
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
) -> Report:
    """Everything the entities show, as of ``now``."""
    chains = model.chains(config, ledger, tz)
    rough_or_reason = model.rough_scale(config, chains, tz)
    rough = rough_or_reason if isinstance(rough_or_reason, Rough) else None
    report = Report(chains=chains)
    report.radiators = _radiators(config, ledger, chains, now, tz)
    for name, period in _periods(config, chains, now, tz).items():
        if period is None:
            for scope in scopes(config):
                report.units[(scope, name)] = Shown(None, {"period": None})
                report.costs[(scope, name)] = Shown(None, {"period": None, "kind": None})
            continue
        _period_report(config, chains, period, name, rough, tz, report)
    if rough is None and config.advance is not None:
        for (scope, _name), shown in report.costs.items():
            if scope == HOME:
                shown.attributes["rough_scale"] = rough_or_reason
    report.bill_check, differences = _bills(config, chains, tz)
    report.monthly_information = _monthly(config, ledger, chains, tz)
    report.week_comparison = _weeks(config, chains, weeks, tz)
    report.problems = model.problems(config, ledger, chains, tz) + list(extra_problems or [])
    del differences
    report.due = due_radiators(config, ledger, now, tz)
    return report
