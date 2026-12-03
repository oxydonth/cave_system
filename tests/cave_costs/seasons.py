"""Synthetic heating seasons with a known truth, for the estimate and the calculator (work
package 28): a season of the simulators' room model (``cave_sim.season``), its changes fed to
the counters as the integration feeds them, and an allocator on its radiator read on the 1st of
each month at 10:00. Every figure is invented (concept section 15.10).
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from fractions import Fraction
from typing import Any

from cave_sim.season import BERLIN, WANTED_ON, Season, SeasonSpec, simulate
from custom_components.cave_costs import counters, model, outdoor
from custom_components.cave_costs.counters import Counters, Hour, Observed
from custom_components.cave_costs.ledger import Ledger
from custom_components.cave_costs.schema import CostsConfig, parse

TZ = BERLIN
ROOM = "living_room"
RADIATOR = "living_window"
SERIAL = "90000001"
OFFSET = 100
"""What the display showed when the season began."""


def config(**changes: Any) -> CostsConfig:
    """One radiator in the living room; reference date 30 June, so no season is cut."""
    data: dict[str, Any] = {
        "version": 1,
        "reference_date": "06-30",
        "radiators": [
            {
                "id": RADIATOR,
                "name": "Wohnzimmer Fenster",
                "room": ROOM,
                "allocator": {"serial": SERIAL, "from": "2020-10-01"},
            }
        ],
    }
    data.update(copy.deepcopy(changes))
    return parse(data, {ROOM: "Wohnzimmer"})


def monthly(season: Season, hour: int = 10) -> list[datetime]:
    """The 1st of each month at ``hour``, local, from the season's first day to its end."""
    found = []
    day = season.spec.start
    while True:
        instant = datetime(day.year, day.month, 1, hour, tzinfo=TZ)
        if instant >= season.end:
            return found
        if instant >= season.start:
            found.append(instant)
        day = date(day.year + (day.month == 12), day.month % 12 + 1, 1)


def table_outdoor(cfg: CostsConfig) -> counters.OutdoorSource:
    def source(instant: datetime) -> tuple[float, bool]:
        local = instant.astimezone(TZ)
        return outdoor.hourly_temperature(cfg.outdoor, local.year, local.month)

    return source


def real_outdoor(season: Season) -> counters.OutdoorSource:
    """An outdoor entity that shows the real hourly mean."""
    by_hour = {hour.start: hour.outdoor for hour in season.hours}

    def source(instant: datetime) -> tuple[float, bool]:
        return by_hour[instant.replace(minute=0, second=0, microsecond=0)], True

    return source


def count(
    season: Season, source: counters.OutdoorSource, until: datetime | None = None
) -> Counters:
    changes = [
        (
            season.spec.room,
            change.at,
            Observed(change.reason, change.target, change.comfort, change.eco, change.away),
        )
        for change in season.changes
        if until is None or change.at < until
    ]
    return counters.replay(changes, until or season.end, source, [season.spec.room])


def reading_weights(season: Season, cfg: CostsConfig, records: dict[int, Hour]) -> None:
    """Replace each hour's degree-hours by the thermostat's own reading minus the outdoor
    temperature, while the radiators were wanted on: the alternative the package compares."""
    source = table_outdoor(cfg)
    for hour in season.hours:
        out, _real = source(hour.start)
        record = records[counters.hour_key(hour.start)]
        record.degree_hours = max(hour.reading - out, 0.0) if hour.reason in WANTED_ON else 0.0


@dataclass
class Run:
    """A season read like a real flat."""

    season: Season
    config: CostsConfig
    ledger: Ledger
    counters: Counters
    times: list[datetime]
    extra: dict[datetime, int] = field(default_factory=dict)

    @property
    def chain(self) -> model.Chain:
        return model.chain(self.config, self.config.radiators[0], self.ledger, TZ)

    @property
    def records(self) -> dict[int, Hour]:
        return self.counters.hours[self.season.spec.room]

    @property
    def chains(self) -> dict[str, model.Chain]:
        return model.chains(self.config, self.ledger, TZ)

    @property
    def hours(self) -> dict[str, dict[int, Hour]]:
        return {self.season.spec.room: self.records}

    def truth(self) -> dict[date, float]:
        return self.season.true_units_by_day()


def read(
    season: Season,
    cfg: CostsConfig | None = None,
    *,
    times: Sequence[datetime] | None = None,
    source: Callable[[Season, CostsConfig], counters.OutdoorSource] | None = None,
    extra: Callable[[datetime], int] | None = None,
) -> Run:
    """Read the season's allocator at ``times`` (default: monthly), with the display's
    ``OFFSET`` and, from ``extra``, units counted that the room model does not know of."""
    cfg = cfg or config()
    chosen = list(times) if times is not None else monthly(season)
    ledger = Ledger()
    for instant in chosen:
        value = season.display(instant, OFFSET) + (extra(instant) if extra else 0)
        # Stored as the integration stores it: in UTC.
        stored = instant.astimezone(UTC)
        outcome = ledger.record(
            cfg, RADIATOR, stored, Fraction(value), "dashboard", now=stored, tz=TZ
        )
        assert outcome.status == "recorded", outcome.reason
    out = (source or (lambda s, c: table_outdoor(c)))(season, cfg)
    return Run(season, cfg, ledger, count(season, out), chosen)


def winter(start: date = date(2025, 10, 1), days: int = 212, **changes: Any) -> Season:
    """October to April unless told otherwise."""
    return simulate(SeasonSpec(start, days, **changes))


def day_end(day: date) -> datetime:
    return datetime.combine(day + timedelta(days=1), datetime.min.time(), tzinfo=TZ)
