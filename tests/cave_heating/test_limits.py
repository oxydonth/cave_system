"""The pure rules of ``limits.py`` (work package 48): a thermostat's range, their intersection,
and the stored form."""

from __future__ import annotations

import logging
import math
from typing import Any

import pytest

from custom_components.cave_heating.driver import round_target
from custom_components.cave_heating.limits import (
    DEFAULT_LIMITS,
    Combined,
    Limits,
    combine,
    device_limits,
    on_grid,
    ranges_from_dict,
    ranges_to_dict,
)
from custom_components.cave_heating.logic import plausible, restored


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
        ((4.5, 30.0, 1.0, None), Limits(5.0, 30.0, 1.0)),  # the ends on the step's grid
        ((8.0, 28.0, 0.1, None), Limits(8.0, 28.0, 0.1)),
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
    ("value", "fitted"),
    [(1e30, 28.0), (1e15, 28.0), (-1e30, 8.0), (1e300, 28.0), (math.inf, 28.0), (-math.inf, 8.0)],
)
def test_fit_takes_any_value_however_large(value: float, fitted: float) -> None:
    """Issue #133: clamped before it is rounded, a value too large to round fits to an end."""
    assert Limits(8.0, 28.0, 0.5).fit(value) == fitted


@pytest.mark.parametrize(
    ("value", "rounded"), [(40.0, 30.2), (1e30, 30.2), (30.1, 30.0), (-1e30, 4.8), (4.9, 5.0)]
)
def test_round_target_beyond_ends_off_the_grid_is_as_before(value: float, rounded: float) -> None:
    """A thermostat's own range need not lie on its step's grid: a value beyond 30.2 °C is still
    clamped to 30.2 (not first to 30.2 and then rounded down to 30), as before issue #133."""
    assert round_target(value, 0.5, 4.8, 30.2) == rounded


def test_round_target_refuses_not_a_number() -> None:
    with pytest.raises(ValueError, match="not a number"):
        round_target(math.nan, 0.5, 8.0, 28.0)


@pytest.mark.parametrize(
    ("value", "taken"),
    [
        (21.5, 21.5),
        (21, 21.0),
        (-50.0, -50.0),
        (100.0, 100.0),
        (-50.01, None),
        (100.01, None),
        (1e30, None),
        (10**400, None),  # an integer JSON can hold and no float can
        (math.nan, None),
        (math.inf, None),
        ("21.5", None),
        ("inf", None),
        (True, None),
        (None, None),
    ],
    ids=repr,
)
def test_a_plausible_stored_temperature(value: Any, taken: float | None) -> None:
    assert plausible(value) == taken


def test_a_restored_temperature_warns_only_for_damage(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        assert restored(None, "the away temperature") is None
        assert restored(35.0, "the away temperature") == 35.0
        assert caplog.records == []
        assert restored(1e30, "the away temperature") is None
    assert len(caplog.records) == 1
    assert "the away temperature" in caplog.records[0].getMessage()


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


@pytest.mark.parametrize(
    ("minimum", "maximum", "step", "expected"),
    [
        (4.5, 30.0, 1.0, Limits(5.0, 30.0, 1.0)),
        (4.0, 29.7, 0.5, Limits(4.0, 29.5, 0.5)),
        (8.0, 28.0, 0.1, Limits(8.0, 28.0, 0.1)),
        (7.3, 7.4, 1.0, Limits(7.3, 7.3, 1.0)),  # no multiple within: the minimum alone
    ],
)
def test_the_ends_lie_on_the_steps_grid(
    minimum: float, maximum: float, step: float, expected: Limits
) -> None:
    assert on_grid(minimum, maximum, step) == expected


@pytest.mark.parametrize(
    "ranges",
    [
        [Limits(4.5, 30.0, 0.5), Limits(4.0, 30.0, 1.0)],
        [Limits(4.5, 30.0, 0.5), Limits(5.0, 29.5, 0.5)],
        [Limits(8.0, 28.0, 0.5), Limits(4.0, 35.0, 0.1)],
        [Limits(5.0, 10.0, 0.5), Limits(20.2, 30.0, 1.0)],  # a conflict
    ],
)
def test_a_fitted_value_fits_to_itself(ranges: list[Limits]) -> None:
    """Review 1 of work package 48: an intersection's minimum of 4.5 °C in whole degrees was
    fitted to 4.5 once and to 5 the next time."""
    limits = combine(ranges).limits
    assert limits.fit(limits.minimum) == limits.minimum
    assert limits.fit(limits.maximum) == limits.maximum
    for tenth in range(0, 400):
        fitted = limits.fit(tenth / 10)
        assert limits.accepts(fitted)
        assert limits.fit(fitted) == fitted, tenth / 10
