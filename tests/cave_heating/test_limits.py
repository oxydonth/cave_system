"""The pure rules of ``limits.py`` (work package 48): a thermostat's range, their intersection,
and the stored form."""

from __future__ import annotations

import math
from typing import Any

import pytest

from custom_components.cave_heating.limits import (
    DEFAULT_LIMITS,
    Combined,
    Limits,
    combine,
    device_limits,
    ranges_from_dict,
    ranges_to_dict,
)


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ((8.0, 28.0, None, 0.5), Limits(8.0, 28.0, 0.5)),  # FRITZ!: no step, half degrees
        ((8.0, 28.0, None, 0.1), Limits(8.0, 28.0, 0.5)),  # a finer precision: half degrees
        ((8.0, 28.0, None, 1.0), Limits(8.0, 28.0, 1.0)),  # a coarser one: the precision
        ((8.0, 28.0, None, None), Limits(8.0, 28.0, 0.5)),
        ((5.0, 30.0, 0.2, 1.0), Limits(5.0, 30.0, 0.2)),  # a reported step wins
        ((5.0, 30.0, 0.0, None), Limits(5.0, 30.0, 0.5)),
        ((5.0, 30.0, math.inf, None), Limits(5.0, 30.0, 0.5)),
        ((None, 30.0, 0.5, None), None),
        ((5.0, None, 0.5, None), None),
        ((30.0, 5.0, 0.5, None), None),
        ((math.nan, 30.0, 0.5, None), None),
        ((5.0, math.inf, 0.5, None), None),
    ],
)
def test_device_limits(args: tuple[Any, ...], expected: Limits | None) -> None:
    minimum, maximum, step, precision = args
    assert device_limits(minimum, maximum, step, precision) == expected


def test_no_range_is_the_default() -> None:
    assert combine([]) == Combined(DEFAULT_LIMITS)
    assert Limits(5.0, 30.0, 0.5) == DEFAULT_LIMITS


def test_the_intersection_with_the_coarsest_step() -> None:
    assert combine([Limits(5.0, 30.0, 0.5), Limits(8.0, 28.0, 1.0), Limits(4.0, 25.0, 0.2)]) == (
        Combined(Limits(8.0, 25.0, 1.0))
    )


def test_ranges_that_touch_have_one_temperature() -> None:
    assert combine([Limits(5.0, 10.0, 0.5), Limits(10.0, 30.0, 0.5)]) == Combined(
        Limits(10.0, 10.0, 0.5)
    )


def test_ranges_without_a_common_temperature_give_the_widest_and_a_conflict() -> None:
    assert combine([Limits(5.0, 10.0, 0.5), Limits(20.0, 30.0, 1.0)]) == Combined(
        Limits(20.0, 30.0, 1.0), conflict=True
    )


@pytest.mark.parametrize(
    ("value", "fitted"),
    [(6.0, 8.0), (8.0, 8.0), (20.25, 20.5), (20.2, 20.0), (28.0, 28.0), (30.0, 28.0)],
)
def test_fit_rounds_half_up_then_clamps(value: float, fitted: float) -> None:
    assert Limits(8.0, 28.0, 0.5).fit(value) == fitted


@pytest.mark.parametrize(
    ("value", "accepted"), [(7.99, False), (7.996, True), (8.0, True), (28.0, True), (28.01, False)]
)
def test_accepts_within_a_hundredth(value: float, accepted: bool) -> None:
    assert Limits(8.0, 28.0, 0.5).accepts(value) is accepted


def test_ranges_round_trip_and_bad_entries_are_left_out() -> None:
    ranges = {"climate.b": Limits(8.0, 28.0, 0.5), "climate.a": Limits(5.0, 30.0, 1.0)}
    assert ranges_from_dict(ranges_to_dict(ranges)) == ranges
    assert ranges_from_dict(
        {
            "climate.ok": {"min": 8, "max": 28, "step": 0.5},
            "climate.text": {"min": "8", "max": 28, "step": 0.5},
            "climate.flag": {"min": True, "max": 28, "step": 0.5},
            "climate.upside_down": {"min": 28, "max": 8, "step": 0.5},
            "climate.missing": {"min": 8, "max": 28},
            "climate.list": [8, 28, 0.5],
            3: {"min": 8, "max": 28, "step": 0.5},
        }
    ) == {"climate.ok": Limits(8.0, 28.0, 0.5)}
    assert ranges_from_dict(None) == {}
    assert ranges_from_dict([1, 2]) == {}
