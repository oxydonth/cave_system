"""Invented answers of ``effect.evaluate``, to test how they are shown (work package 89)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from typing import Any

from custom_components.cave_costs.effect import (
    Outcome,
    RadiatorFigure,
    Reason,
    Result,
    RoomConditions,
    Side,
    Witness,
)

WHAT = "Thermostat on the second radiator"


def side(first: date, last: date, units: float, degree_days: float) -> Side:
    return Side(first, last, 56, units, False, degree_days)


def result(**fields: Any) -> Result:
    """A change of the living room that brought less, with every figure the module can give."""
    base = Result(
        days=(date(2025, 2, 3),),
        what=(WHAT,),
        rooms=("living_room",),
        whole_flat=False,
        outcome=Outcome.LESS,
        low=-56,
        high=-34,
        final=False,
        next_look=date(2025, 4, 1),
        look_days=28,
        before=side(date(2024, 12, 9), date(2025, 2, 3), 512.4, 950.0),
        after=side(date(2025, 2, 10), date(2025, 3, 10), 140.0, 470.0),
        apart_days=7,
        radiators=(
            RadiatorFigure("living_window", "Wohnzimmer Fenster", "living_room", 512.0, 140.0, -45),
        ),
        witnesses=(Witness("bedroom", -3), Witness("bathroom", 2), Witness("living_room", 1)),
        witness_percent=-3,
        flat_low=12,
        flat_high=20,
        conditions=(
            RoomConditions(
                "living_room",
                21.0,
                19.0,
                16.0,
                12.5,
                21.0,
                19.0,
                17.0,
                17.0,
                0.0,
                0.3,
                comfort_moved=True,
            ),
        ),
        away_reservation=True,
    )
    return replace(base, **fields)


def unanswered(outcome: Outcome, reason: Reason, **fields: Any) -> Result:
    """``waiting`` or ``cannot_tell``, with every number that must not be shown filled all the
    same (rule K26)."""
    return result(outcome=outcome, reason=reason, **fields)
