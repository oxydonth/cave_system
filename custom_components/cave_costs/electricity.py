"""The measured devices' electricity (concept sections 15.6, 15.9, rules K12 to K16).

Pure: no Home Assistant import. Nothing here counts or prices by itself: the hours of each
device's counter are counted by the cooling's rule K8 (``cooling.count_counters``), priced by
its ``cooling.priced_figures`` and summed by its ``cooling.period_sums`` (rule K12). What differs
is that a plug's counter measures, so every figure is *read* from the start and there is no
checklist date (rule K2), and that the bound of K8 is the device's ``max_power`` in watts with K8's
default margin.

An hour without a price gives kilowatt-hours only, never zero euros (rule K13). The sum is that of
the *measured devices*, never of the flat (rule K16).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, timedelta, tzinfo
from fractions import Fraction
from typing import Any, Final

from . import cooling
from .const import HOME
from .cooling import CountedHour, PriceTimeline, RoomFigures, Shown
from .counters import hour_key, hour_start
from .language import Num, Stamp
from .ledger import day_start
from .model import Kind, weakest
from .money import cents
from .schema import DEFAULT_MARGIN, ElectricDevice, Electricity
from .texts import say

PERIODS: Final = cooling.COOLING_PERIODS
"""The cooling's periods, from today to last year."""


def bound_kw(device: ElectricDevice) -> Fraction:
    """The bound of rule K8 as the cooling takes it, in kW."""
    return device.max_power / 1000


def figures(
    electricity: Electricity,
    timeline: PriceTimeline,
    changes: Mapping[str, Mapping[str, Mapping[int, cooling.Change]]],
    counters: Mapping[str, cooling.Counters],
    tz: tzinfo,
) -> dict[str, RoomFigures]:
    """Each device's counted and priced hours (rules K8 and K12)."""
    found: dict[str, RoomFigures] = {}
    for device in electricity.devices:
        counted: list[CountedHour] = cooling.count_counters(
            changes.get(device.id, {}),
            counters.get(device.id) or [(device.energy, None)],
            bound_kw(device),
            DEFAULT_MARGIN,
        )
        found[device.id] = cooling.priced_figures(
            electricity, timeline, counted, lambda _: Kind.READ, tz
        )
    return found


def current_price(electricity: Electricity, now: datetime, tz: tzinfo) -> Fraction | None:
    """The price of this moment by the configured ranges; ``None`` outside every one."""
    day: date = now.astimezone(tz).date()
    return next((p.price_per_kwh for p in electricity.prices if p.covers(day)), None)


def build(
    electricity: Electricity,
    measured: Mapping[str, RoomFigures],
    now: datetime,
    tz: tzinfo,
) -> dict[tuple[str, str], Shown]:
    """Per device and for all of them together (``home``), each period's kWh with its euros
    where a price covers every hour of it with energy (rule K13). Where every device's are, the
    sum is rounded once and shared by K5; a device with an unpriced hour takes the euros from
    itself and the sum, not from the others. A period in which no hour was counted has neither a
    figure nor euros (rule K16)."""
    shown: dict[tuple[str, str], Shown] = {}
    ids = [device.id for device in electricity.devices if device.id in measured]
    names = {device.id: device.name for device in electricity.devices}
    for period, (first, last, label) in cooling.cooling_periods(now, tz).items():
        counted = cooling.period_sums(
            measured,
            ids,
            electricity.priced,
            day_start(first, tz),
            day_start(last + timedelta(days=1), tz),
        )
        for scope, found in [(HOME, counted.total), *counted.sums.items()]:
            counted_any = found.hours > len(found.held_hours)
            amount = counted.home_cents if scope == HOME else counted.scope_cents.get(scope)
            if scope != HOME and not counted.priced and electricity.priced and not found.unpriced:
                amount = cents(found.euros)  # its own: another's hours have no price
            if not counted_any:
                amount = None
            kind = weakest(found.kinds) if counted_any else None
            attributes: dict[str, Any] = {
                "period": label,
                "kind": kind.label if kind is not None else None,
                "euros": amount / 100 if amount is not None else None,
                "euros_kind": kind.label if kind is not None and amount is not None else None,
                "not_priced": (
                    cooling.not_priced(electricity.priced, found.unpriced, tz, "electricity")
                    if found.unpriced or not electricity.priced
                    else None
                ),
                "held_kwh": round(float(found.held), 2) if found.held else None,
                "held": [cooling.local_hour(h, tz) for h in sorted(found.held_hours)][
                    -cooling.MAX_HELD_LISTED :
                ],
                "hours": found.hours,
                "note": cooling.HOURLY_NOTE,
            }
            if scope == HOME:
                attributes["devices"] = [names[device] for device in ids]
            else:
                attributes["device"] = names[scope]
            state = round(float(found.kwh), 2) if counted_any else None
            shown[(scope, period)] = Shown(state, attributes)
    return shown


def problems(
    electricity: Electricity, measured: Mapping[str, RoomFigures], now: datetime, tz: tzinfo
) -> list[str]:
    """The held hours of the last ``cooling.PROBLEM_DAYS`` days, each with what to do."""
    found: list[str] = []
    since = hour_key(now - timedelta(days=cooling.PROBLEM_DAYS))
    for device in electricity.devices:
        figure = measured.get(device.id)
        for hour in figure.hours if figure else []:
            if not hour.held or hour.hour < since:
                continue
            found.append(
                say(
                    "device_counter_rose",
                    name=device.name,
                    kwh=Num(round(float(hour.held), 2), ".2f"),
                    hour=Stamp(hour_start(hour.hour).astimezone(tz).replace(minute=0)),
                    gap=hour.gap,
                    bound=Num(round(float(hour.bound), 2), ".2f"),
                )
            )
    return found
