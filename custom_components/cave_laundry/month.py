"""The month in numbers for the laundry: rules Y8 to Y11 of work package 84 (concept section
17.4).

Pure: no Home Assistant import. From the list of runs (Y6): per machine how many ended in each
range, with their kWh and euros. A run is of the local day it finished. Runs count from the day
the list began (Y9); a sum holds what is known and is never scaled up (Y10), so a figure also says
of how many runs it is known. No time of a run is given.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from datetime import date, datetime, tzinfo
from typing import Any

from .month_days import COMPARED, NOW, RANGES, Measure, Range, figure, month_of
from .runs import Run

INCOMPLETE = "incomplete"  # a side lacks the kWh or the euros of a run


def _amounts(
    runs: Mapping[str, list[Run]], value: Callable[[Run], float | None], days: Mapping[str, int]
) -> tuple[dict[str, Measure], dict[str, int], dict[str, str]]:
    """One amount of the runs per range: the sum of what is known, of how many runs, and why a
    range cannot be compared."""
    measures: dict[str, Measure] = {}
    known: dict[str, int] = {}
    blocked: dict[str, str] = {}
    complete: dict[str, bool] = {}
    for key in RANGES:
        amounts = [amount for run in runs[key] if (amount := value(run)) is not None]
        counted = days[key]
        known[key] = len(amounts)
        complete[key] = len(amounts) == len(runs[key])
        nothing = not counted or (runs[key] and not amounts)
        measures[key] = Measure(None if nothing else sum(amounts), 0 if nothing else counted)
    for key in COMPARED:
        if not complete[key] or not complete[NOW]:
            blocked[key] = INCOMPLETE
    return measures, known, blocked


def answer(
    machines: Mapping[str, str],
    runs: Iterable[Run],
    since: str,
    spans: Mapping[str, Range],
    tz: tzinfo,
) -> dict[str, Any]:
    """The laundry's figures of a month: ``machines`` the applied file's, id to name."""
    began = date.fromisoformat(since)
    counted = {key: [day for day in span.days() if day >= began] for key, span in spans.items()}
    days = {key: len(found) for key, found in counted.items()}
    wanted = {key: set(found) for key, found in counted.items()}
    found: dict[str, dict[str, list[Run]]] = {}
    for run in runs:
        day = datetime.fromtimestamp(run.finished, tz).date()
        for key in RANGES:
            if day in wanted[key]:
                found.setdefault(run.machine, {name: [] for name in RANGES})[key].append(run)
    listed = []
    for machine in [*machines, *sorted(set(found) - set(machines))]:
        of_machine = found.get(machine, {key: [] for key in RANGES})
        counts = {
            key: Measure(len(of_machine[key]) if days[key] else None, days[key]) for key in RANGES
        }
        entry: dict[str, Any] = {
            "name": machines.get(machine, machine),
            "runs": figure(counts, spans, amount=True, compare=False, digits=0),
        }
        for part, value in (("kwh", lambda run: run.kwh), ("euros", lambda run: run.euros)):
            measures, known, blocked = _amounts(of_machine, value, days)
            entry[part] = figure(measures, spans, amount=True, blocked=blocked, digits=2)
            for key in RANGES:
                entry[part][key]["known"] = known[key]
        listed.append(entry)
    return {
        "month": month_of(spans[NOW].first),
        "first": month_of(began),
        "ranges": {key: span.as_dict() for key, span in spans.items()},
        "machines": listed,
    }
