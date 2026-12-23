"""The month in numbers for the costs: rules Y8 to Y13 of work package 84 (concept section 15.9).

Pure: no Home Assistant import. It changes nothing (rule K1) and computes nothing of its own: the
figures come from the functions behind the costs' entities (``model.figure`` over a month's
readings, the estimate's days of rule K7, and the periods of the cooling and the measured
devices), so that a month that is over shows the figure of "last month" to the cent (Y13).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta, tzinfo
from fractions import Fraction
from typing import Any

from . import cooling, electricity, model, report
from .const import HOME
from .cooling import RoomFigures
from .counters import hour_start
from .estimate import Days
from .model import Chain, Figure, Kind, Rough
from .money import cents
from .month_days import (
    COMPARED,
    NOW,
    RANGES,
    Measure,
    Range,
    figure,
    month_of,
)
from .schema import CostsConfig
from .texts import say

# Why there is no difference, beside those of ``month_days``.
BASIS = "basis"  # raw units are never compared with rated ones
BASE_SHARE = "base_share"  # one side lacks part of the base share
HELD = "held"  # a side has an hour held as implausible
CHANGED = "changed"  # the two sides are of different devices


@dataclass(frozen=True)
class _Heating:
    """One range's heating: the figure behind its units and euros."""

    figure: Figure | None
    days: int
    estimated: bool


def _whole_month(span: Range) -> bool:
    following = (span.first.replace(day=1) + timedelta(days=32)).replace(day=1)
    return len(span) > 0 and span.first.day == 1 and span.last + timedelta(days=1) == following


def _read_month(
    config: CostsConfig,
    chains: Mapping[str, Chain],
    span: Range,
    rough: Rough | None,
    tz: tzinfo,
) -> Figure | None:
    """A month that is over, between the readings at its edges; ``None`` without them."""
    if not _whole_month(span):
        return None
    year, month = span.first.year, span.first.month
    windows = model.month_windows(config, dict(chains), year, month, tz)
    if not windows or any(window is None for window in windows.values()):
        return None
    following = date(*model.next_month(year, month), 1)
    return model.figure(config, dict(chains), windows, (span.first, following), rough, tz)


def _estimated(
    config: CostsConfig, days: Mapping[str, Days], span: Range, rough: Rough | None
) -> _Heating:
    """The sum of the estimate's days of the range that every radiator has (Y9, Y10)."""
    ids = [radiator.id for radiator in config.radiators]
    names = {radiator.id: radiator.name for radiator in config.radiators}
    counted = [
        day
        for day in span.days()
        if all(
            (found := days.get(radiator)) is not None
            and day in found.raw
            and day not in found.unknown
            for radiator in ids
        )
    ]
    if not counted:
        return _Heating(None, 0, True)
    total = Figure()
    for day in counted:
        one, _how = report.day_figure(config, days, ids, day, day, rough, Fraction(1), names)
        total.consumption += one.consumption
        total.base += one.base
        total.base_known = total.base_known and one.base_known
        total.not_priced += [reason for reason in one.not_priced if reason not in total.not_priced]
        total.units_raw = _add(total.units_raw, one.units_raw)
        total.units_rated = _add(total.units_rated, one.units_rated)
    return _Heating(total, len(counted), True)


def _add(a: Fraction | None, b: Fraction | None) -> Fraction | None:
    return None if a is None or b is None else a + b


def _weaker(*kinds: str | None) -> str | None:
    found = [Kind[kind.upper()] for kind in kinds if kind is not None]
    weakest = model.weakest(found)
    return None if weakest is None else weakest.label


def _compared(shown: dict[str, Any], kinds: Mapping[str, str | None]) -> dict[str, Any]:
    """Each range's kind, and the weaker of the two for each change (Y13)."""
    for key in RANGES:
        shown[key]["kind"] = kinds[key]
    for key in COMPARED:
        if shown[key].get("change") is not None:
            shown[key]["change_kind"] = _weaker(kinds[NOW], kinds[key])
    return shown


def heating(
    config: CostsConfig,
    chains: Mapping[str, Chain],
    days: Mapping[str, Days],
    rough: Rough | None,
    spans: Mapping[str, Range],
    tz: tzinfo,
) -> tuple[dict[str, Any], dict[str, _Heating]]:
    """Units and euros of all radiators (the flat's figure, as "last month" has it)."""
    found: dict[str, _Heating] = {}
    for key, span in spans.items():
        read = _read_month(config, chains, span, rough, tz)
        found[key] = (
            _estimated(config, days, span, rough)
            if read is None
            else _Heating(read, len(span), False)
        )
    units: dict[str, Measure] = {}
    euros: dict[str, Measure] = {}
    basis: dict[str, str | None] = {}
    unit_kinds: dict[str, str | None] = {}
    euro_kinds: dict[str, str | None] = {}
    base_known: dict[str, bool] = {}
    for key, one in found.items():
        value = None if one.figure is None else one.figure.units
        units[key] = Measure(None, 0) if value is None else Measure(float(value), one.days)
        total = None if one.figure is None else one.figure.total()
        amount = None if total is None else cents(total) / 100
        euros[key] = Measure(amount, one.days if amount is not None else 0)
        basis[key] = None
        if value is not None and one.figure is not None:
            basis[key] = "raw" if one.figure.raw else "rated"
        unit_kinds[key] = None if value is None else "estimated" if one.estimated else "read"
        kind = None if one.figure is None or amount is None else one.figure.kind
        euro_kinds[key] = None if kind is None else kind.label
        base_known[key] = one.figure is None or one.figure.base_known
    unit_blocks = {
        key: BASIS for key in COMPARED if basis[key] is not None and basis[key] != basis[NOW]
    }
    euro_blocks = {key: BASE_SHARE for key in COMPARED if base_known[key] != base_known[NOW]}
    shown_units = _compared(
        figure(units, spans, amount=True, blocked=unit_blocks, digits=2), unit_kinds
    )
    for key in RANGES:
        shown_units[key]["basis"] = basis[key]
    shown_euros = _compared(
        figure(euros, spans, amount=True, blocked=euro_blocks, digits=2), euro_kinds
    )
    for key in RANGES:
        shown_euros[key]["base_known"] = base_known[key]
    return {"units": shown_units, "euros": shown_euros}, found


def _first_day(measured: RoomFigures, tz: tzinfo) -> date | None:
    """The local day of the first hour counted."""
    if not measured.hours:
        return None
    return hour_start(min(hour.hour for hour in measured.hours)).astimezone(tz).date()


@dataclass(frozen=True)
class _Energy:
    """One device, or all of them, in one range."""

    kwh: float | None
    cents: int | None
    days: int
    held: bool
    kind: str | None


def _energy_figures(
    found: Mapping[str, _Energy], spans: Mapping[str, Range], blocked: Mapping[str, str]
) -> dict[str, Any]:
    kwh = {key: Measure(e.kwh, e.days if e.kwh is not None else 0) for key, e in found.items()}
    euros = {
        key: Measure(
            None if e.cents is None else e.cents / 100, e.days if e.cents is not None else 0
        )
        for key, e in found.items()
    }
    held = {key: HELD for key in COMPARED if found[key].held or found[NOW].held}
    blocks = {**blocked, **held}
    kinds = {key: e.kind for key, e in found.items()}
    return {
        "kwh": _compared(figure(kwh, spans, amount=True, blocked=blocks, digits=2), kinds),
        "euros": _compared(figure(euros, spans, amount=True, blocked=blocks, digits=2), kinds),
    }


def _days_since(span: Range, since: date | None) -> int:
    return 0 if since is None else sum(1 for day in span.days() if day >= since)


def _one(
    scope: Any, days: int, kwh: float | None, amount: int | None, kind: Kind | None
) -> _Energy:
    if not days:
        return _Energy(None, None, 0, False, None)
    return _Energy(
        kwh, amount, days, bool(scope and scope.held_hours), None if kind is None else kind.label
    )


def _other_parts(made_of: Mapping[str, Mapping[str, int]]) -> dict[str, str]:
    """Which comparisons of a sum are of other parts: ``made_of`` is per range the counted days
    of each part with a figure. Parts counted for unequal days within a range, or other parts in
    one of two ranges, make the sums not comparable."""

    def uneven(key: str) -> bool:
        return len(set(made_of[key].values())) > 1

    return {
        key: CHANGED
        for key in COMPARED
        if uneven(NOW) or uneven(key) or made_of[key].keys() != made_of[NOW].keys()
    }


def devices(
    config: CostsConfig,
    measured: Mapping[str, RoomFigures],
    spans: Mapping[str, Range],
    tz: tzinfo,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Every measured device, dearest first, and their sum (never the flat's, rule K16)."""
    settings = config.electricity
    if settings is None:
        return [], None
    since = {device: _first_day(figures, tz) for device, figures in measured.items()}
    scopes = {
        key: electricity.period_scopes(settings, measured, span.first, span.last, tz)
        if len(span)
        else {}
        for key, span in spans.items()
    }
    listed: list[dict[str, Any]] = []
    present: dict[str, dict[str, int]] = {key: {} for key in RANGES}
    for device in settings.devices:
        if device.id not in measured:
            continue
        found: dict[str, _Energy] = {}
        for key in RANGES:
            scope = scopes[key].get(device.id)
            days = _days_since(spans[key], since[device.id])
            found[key] = (
                _Energy(None, None, 0, False, None)
                if scope is None
                else _one(scope.sum, days, scope.kwh, scope.cents, scope.kind)
            )
            if found[key].kwh is not None:
                present[key][device.id] = found[key].days
        listed.append({"name": device.name, **_energy_figures(found, spans, {})})
    listed.sort(
        key=lambda entry: (
            -(entry["euros"][NOW]["value"] or 0),
            -(entry["kwh"][NOW]["value"] or 0),
            entry["name"],
        )
    )
    if not listed:
        return [], None
    total: dict[str, _Energy] = {}
    for key in RANGES:
        scope = scopes[key].get(HOME)
        days = max(present[key].values(), default=0)
        total[key] = (
            _Energy(None, None, 0, False, None)
            if scope is None
            else _one(scope.sum, days, scope.kwh, scope.cents, scope.kind)
        )
    return listed, _energy_figures(total, spans, _other_parts(present))


def cooled(
    config: CostsConfig,
    measured: Mapping[str, RoomFigures],
    spans: Mapping[str, Range],
    tz: tzinfo,
) -> dict[str, Any] | None:
    """The cooling of all cooled rooms together."""
    settings = config.cooling
    if settings is None or not measured:
        return None
    firsts = {room: _first_day(figures, tz) for room, figures in measured.items()}
    since = min((day for day in firsts.values() if day), default=None)
    found: dict[str, _Energy] = {}
    present: dict[str, dict[str, int]] = {key: {} for key in RANGES}
    for key, span in spans.items():
        days = _days_since(span, since)
        if not len(span) or not days:
            found[key] = _Energy(None, None, 0, False, None)
            continue
        _counted, scopes = cooling.period_scopes(settings, measured, span.first, span.last, tz)
        scope = scopes[HOME]
        found[key] = _one(scope.sum, days, scope.kwh, scope.cents, scope.kind)
        present[key] = {
            room: counted
            for room in firsts
            if room in scopes
            and scopes[room].kwh is not None
            and (counted := _days_since(span, firsts[room]))
        }
    return _energy_figures(found, spans, _other_parts(present))


def first_month(
    config: CostsConfig,
    chains: Mapping[str, Chain],
    measured: Mapping[str, RoomFigures],
    cooled_hours: Mapping[str, RoomFigures],
    today: date,
    tz: tzinfo,
) -> str:
    """The first month with anything to show."""
    found = [link.at.astimezone(tz).date() for chain in chains.values() for link in chain.readings]
    found += [
        day
        for figures in [*measured.values(), *cooled_hours.values()]
        if (day := _first_day(figures, tz))
    ]
    return month_of(min(found, default=today))


def _notes(
    heat: dict[str, Any] | None,
    energy: list[dict[str, Any]],
    cool: dict[str, Any] | None,
    unpriced: bool,
) -> list[str]:
    """The reservations of what is shown, by key of ``texts.py``."""
    keys: list[str] = []
    euro_kinds = set()
    if heat is not None:
        for key in RANGES:
            units, euros = heat["units"][key], heat["euros"][key]
            euro_kinds.add(euros["kind"])
            if units["kind"] == "estimated":
                keys.append("month_estimated")
            if units["basis"] == "raw":
                keys.append("month_raw")
    if "rough" in euro_kinds:
        keys.append("month_rough")
    if "provisional" in euro_kinds:
        keys.append("month_provisional")
    if cool is not None and any(cool["kwh"][key]["kind"] == "unverified" for key in RANGES):
        keys.append("month_unverified")
    if heat is not None and any(
        heat["euros"][key]["value"] is not None and not heat["euros"][key]["base_known"]
        for key in RANGES
    ):
        keys.append("month_base")
    if unpriced:
        keys.append("month_unpriced")
    every = [*energy, *([cool] if cool else [])]
    if any(entry["kwh"][key].get("why") == HELD for entry in every for key in COMPARED):
        keys.append("month_held")
    return list(dict.fromkeys(keys))


def answer(
    config: CostsConfig,
    chains: Mapping[str, Chain],
    days: Mapping[str, Days],
    rough: Rough | None,
    measured: Mapping[str, RoomFigures],
    cooled_hours: Mapping[str, RoomFigures],
    spans: Mapping[str, Range],
    today: date,
    tz: tzinfo,
    language: str,
) -> dict[str, Any]:
    """The costs' figures of a month; the reservations in ``language``."""
    heat = None
    found: dict[str, _Heating] = {}
    if config.radiators:
        heat, found = heating(config, chains, days, rough, spans, tz)
    listed, total = devices(config, measured, spans, tz)
    cool = cooled(config, cooled_hours, spans, tz)
    unpriced = any(
        one.figure is not None and one.figure.units is not None and one.figure.total() is None
        for one in found.values()
    ) or any(
        entry["kwh"][key]["value"] and entry["euros"][key]["value"] is None
        for entry in [*listed, *([cool] if cool else [])]
        for key in RANGES
    )
    return {
        "month": month_of(spans[NOW].first),
        "first": first_month(config, chains, measured, cooled_hours, today, tz),
        "ranges": {key: span.as_dict() for key, span in spans.items()},
        "heating": heat,
        "devices": listed,
        "devices_total": total,
        "cooling": cool,
        "notes": [say(key).in_(language) for key in _notes(heat, listed, cool, unpriced)],
    }
