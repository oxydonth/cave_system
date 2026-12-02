"""A synthetic flat for the tests of the costs: three radiators, invented serial numbers and
figures (concept section 15.10: real readings, bills and serial numbers never enter the
repository).

The rooms are those of the FRITZ! home of work package 18 (``tests/fritz_home/heating.yaml``):
``living_room``, ``bedroom`` and ``bathroom``. The reference date is 31 December. Every figure
here is made up so that the sums are easy to follow and still exercise the rounding of rule K5.
"""

from __future__ import annotations

import copy
from datetime import datetime
from fractions import Fraction
from typing import Any, Final
from zoneinfo import ZoneInfo

from custom_components.cave_costs.ledger import Ledger
from custom_components.cave_costs.schema import CostsConfig, parse

TZ: Final = ZoneInfo("Europe/Berlin")
HEATING_ROOMS: Final = {"living_room": "Wohnzimmer", "bedroom": "Schlafzimmer", "bathroom": "Bad"}

# The three allocators' invented serial numbers, and the one an exchange brings.
LIVING, BEDROOM, BATHROOM, REPLACEMENT = "90000001", "90000002", "90000003", "90000009"

BASE: Final[dict[str, Any]] = {
    "version": 1,
    "reference_date": "12-31",
    "radiators": [
        {
            "id": "living_window",
            "name": "Wohnzimmer Fenster",
            "room": "living_room",
            "allocator": {"serial": LIVING, "from": "2020-10-01"},
        },
        {
            "id": "bedroom_wall",
            "name": "Schlafzimmer",
            "room": "bedroom",
            "allocator": {"serial": BEDROOM, "from": "2020-10-01"},
        },
        {
            "id": "bathroom_towel",
            "name": "Bad",
            "room": "bathroom",
            "allocator": {"serial": BATHROOM, "from": "2020-10-01"},
        },
    ],
}

FACTORS: Final = {"living_window": "1.2", "bedroom_wall": "0.8", "bathroom_towel": "0.5"}


def config_data(**changes: Any) -> dict[str, Any]:
    """The base configuration as data, with top-level keys replaced or added."""
    data = copy.deepcopy(BASE)
    data.update(changes)
    return data


def with_factors(data: dict[str, Any], factors: dict[str, str] | None = None) -> dict[str, Any]:
    """Unit scale with the invented factors, valid from each allocator's start."""
    for radiator in data["radiators"]:
        factor = (factors or FACTORS)[radiator["id"]]
        radiator["ratings"] = [
            {"from": radiator["allocator"]["from"], "scale": "unit", "factor": Fraction(factor)}
        ]
    return data


def load(data: dict[str, Any]) -> CostsConfig:
    return parse(_as_yaml_values(data), HEATING_ROOMS)


def _as_yaml_values(value: Any) -> Any:
    """Fractions as the decimal strings a file would hold."""
    if isinstance(value, dict):
        return {key: _as_yaml_values(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_as_yaml_values(item) for item in value]
    if isinstance(value, Fraction):
        return str(float(value)) if value.denominator != 1 else int(value)
    return value


def at(year: int, month: int, day: int, hour: int = 10, minute: int = 0) -> datetime:
    """A local time in the flat's time zone."""
    return datetime(year, month, day, hour, minute, tzinfo=TZ)


NOW: Final = at(2027, 6, 1, 12)


def record(
    ledger: Ledger,
    config: CostsConfig,
    radiator: str,
    when: datetime,
    value: float | str,
    **extra: Any,
) -> None:
    """Record a reading that must be accepted."""
    outcome = ledger.record(
        config, radiator, when, Fraction(str(value)), "dashboard", now=NOW, tz=TZ, **extra
    )
    assert outcome.status == "recorded", outcome.reason


# The displays' values: for each radiator the reading of the 1st of each month from
# December 2024 to January 2026, and the reference-date value of 31 December 2025.
# Each counts up within the year and starts again from zero after 31 December.
MONTHLY: Final[dict[str, list[tuple[tuple[int, int], int]]]] = {
    "living_window": [
        ((2024, 12), 1310),
        ((2025, 1), 40),
        ((2025, 2), 330),
        ((2025, 3), 590),
        ((2025, 4), 800),
        ((2025, 5), 940),
        ((2025, 6), 1000),
        ((2025, 7), 1000),
        ((2025, 8), 1000),
        ((2025, 9), 1000),
        ((2025, 10), 1040),
        ((2025, 11), 1180),
        ((2025, 12), 1380),
        ((2026, 1), 30),
    ],
    "bedroom_wall": [
        ((2024, 12), 700),
        ((2025, 1), 20),
        ((2025, 2), 160),
        ((2025, 3), 300),
        ((2025, 4), 420),
        ((2025, 5), 520),
        ((2025, 6), 560),
        ((2025, 7), 560),
        ((2025, 8), 560),
        ((2025, 9), 560),
        ((2025, 10), 600),
        ((2025, 11), 680),
        ((2025, 12), 800),
        ((2026, 1), 20),
    ],
    "bathroom_towel": [
        ((2024, 12), 480),
        ((2025, 1), 15),
        ((2025, 2), 110),
        ((2025, 3), 200),
        ((2025, 4), 280),
        ((2025, 5), 340),
        ((2025, 6), 380),
        ((2025, 7), 400),
        ((2025, 8), 420),
        ((2025, 9), 440),
        ((2025, 10), 460),
        ((2025, 11), 500),
        ((2025, 12), 560),
        ((2026, 1), 10),
    ],
}
# The value each display held at the end of 31 December of the year.
REFERENCE: Final[dict[int, dict[str, int]]] = {
    2024: {"living_window": 1420, "bedroom_wall": 760, "bathroom_towel": 520},
    2025: {"living_window": 1500, "bedroom_wall": 900, "bathroom_towel": 600},
}


def year_of_readings(config: CostsConfig, ledger: Ledger | None = None) -> Ledger:
    """Every monthly reading above, the January ones with their reference-date value."""
    ledger = ledger or Ledger()
    for radiator, values in MONTHLY.items():
        for (year, month), value in values:
            extra: dict[str, Any] = {}
            if month == 1:
                extra["reference_value"] = Fraction(REFERENCE[year - 1][radiator])
            record(ledger, config, radiator, at(year, month, 1), value, **extra)
    return ledger


# The bill of 2025 that matches the readings above: rated units are the reference-date values
# times the factors (1500 x 1.2, 900 x 0.8, 600 x 0.5), priced at 0.0873 EUR, plus a base share
# of 108.77 EUR: 157.14 + 62.856 + 26.19 + 108.77 = 354.956, so a heating total of 354.96 EUR.
BILL_2025: Final[dict[str, Any]] = {
    "from": "2025-01-01",
    "to": "2025-12-31",
    "price_per_unit": Fraction("0.0873"),
    "base_share": Fraction("108.77"),
    "heating_total": Fraction("354.96"),
    "allocators": [
        {"serial": LIVING, "rated_units": "1800.0", "reading": 1500, "factor": Fraction("1.2")},
        {"serial": BEDROOM, "rated_units": "720.0", "reading": 900, "factor": Fraction("0.8")},
        {"serial": BATHROOM, "rated_units": "300.0", "reading": 600, "factor": Fraction("0.5")},
    ],
}
