"""The rules of the battery forecast (``forecast.py``), without Home Assistant. Invented levels."""

from __future__ import annotations

import math
from collections.abc import Iterable
from datetime import date, timedelta

import pytest

from custom_components.cave_batteries.forecast import (
    CONFIRM_DAYS,
    LOW,
    MONTHS,
    UNKNOWN,
    WEEKS,
    Outlook,
    Track,
    advise,
    from_data,
    observe,
    outlook,
    pending,
    to_data,
)

FIRST = date(2030, 1, 1)


def day(n: int) -> date:
    return FIRST + timedelta(days=n)


def track_of(values: Iterable[float | None], start: int = 0) -> Track:
    """One reading a day; ``None`` is a day without one."""
    track = Track()
    for n, value in enumerate(values, start):
        if value is not None:
            track = observe(track, day(n), value)
    return track


def look(values: list[float | None], low: float = 20) -> Outlook:
    return outlook(track_of(values), day(len(values) - 1), low)


def linear(days: int, start: float, per_day: float) -> list[float]:
    return [start - per_day * n for n in range(days)]


def test_a_linear_decline_gives_the_weeks_left() -> None:
    # 80 to about 35 in 60 days: 0.75 a day, 20 is some 3 weeks away.
    found = look(list(linear(61, 80, 0.75)))

    assert found.kind == WEEKS
    assert found.weeks == 3


def test_a_slow_decline_is_more_than_two_months() -> None:
    assert look(list(linear(90, 100, 0.2))).kind == MONTHS


@pytest.mark.parametrize("step", [5, 10])
def test_coarse_steps_give_a_forecast_once_there_are_two_falls(step: int) -> None:
    # A step every 25 days per 10 points: 0.4 a day.
    values = [100 - step * (n // (step * 5 // 2)) for n in range(100)]

    found = look(list(values))

    assert found.kind in (WEEKS, MONTHS)


def test_one_coarse_step_is_not_a_trend() -> None:
    assert look([100] * 40 + [90] * 20).kind == UNKNOWN


def test_noise_about_a_level_gives_nothing() -> None:
    assert look([80 + 4 * math.sin(n) for n in range(90)]).kind == UNKNOWN


def test_noise_on_a_decline_keeps_the_forecast() -> None:
    values = [value + (3 if n % 2 else -3) for n, value in enumerate(linear(61, 80, 0.75))]

    found = look(values)

    assert found.kind == WEEKS
    assert 2 <= (found.weeks or 0) <= 4


def test_a_cold_spell_that_passes_is_not_a_decline() -> None:
    values: list[float | None] = [80] * 40 + [65] * 10 + [80] * 10

    assert look(values).kind == UNKNOWN


def test_a_sudden_fall_that_lasts_is_still_not_known() -> None:
    assert look([80] * 40 + [62] * 10).kind == UNKNOWN


def test_a_cold_night_does_not_lower_the_day() -> None:
    track = observe(observe(Track(), day(0), 80), day(0), 62)

    assert track.days == ((day(0), 80),)


def test_too_little_history_says_nothing() -> None:
    assert look(list(linear(20, 80, 1.5))).kind == UNKNOWN
    assert look(list(linear(40, 80, 1.0))).kind == WEEKS


def test_too_few_days_with_a_reading_say_nothing() -> None:
    values: list[float | None] = [
        value if n % 6 == 0 else None for n, value in enumerate(linear(61, 80, 0.75))
    ]

    assert look(values).kind == UNKNOWN


def test_gaps_keep_the_decline_over_the_days_that_passed() -> None:
    values: list[float | None] = list(linear(71, 90, 0.75))
    for n in range(20, 32):
        values[n] = None

    found = look(values)

    assert found.kind == WEEKS
    assert found.weeks in (3, 4, 5)


def test_a_last_reading_that_is_old_says_nothing() -> None:
    track = track_of(linear(61, 80, 0.75))

    assert outlook(track, day(60 + 7), 20).kind == WEEKS
    assert outlook(track, day(60 + 8), 20).kind == UNKNOWN


def test_at_or_below_the_limit_it_is_low() -> None:
    assert look([20] * 3).kind == LOW
    assert look([31] * 3, low=30).kind == UNKNOWN
    assert look([30] * 3, low=30).kind == LOW


def test_a_new_battery_needs_a_second_day_and_then_starts_anew() -> None:
    old = track_of(linear(61, 80, 0.75))
    old, _ = advise(old, Outlook(LOW), day(60), 3)
    assert old.told

    once = observe(old, day(61), 100)

    assert pending(once)
    assert outlook(once, day(61), 20).kind == UNKNOWN
    assert once.told

    twice = observe(once, day(62), 100)

    assert twice == Track(days=((day(61), 100), (day(62), 100)))
    assert not pending(twice)


def test_one_high_reading_does_not_start_anew() -> None:
    track = observe(observe(track_of([50] * 30), day(30), 100), day(31), 50)

    assert len(track.days) == 32
    assert not pending(track)


def test_a_recovery_after_the_cold_is_no_new_battery() -> None:
    track = track_of([80] * 30 + [62] * 10 + [80] * 3)

    assert len(track.days) == 43


def test_a_fresh_battery_from_a_high_level_is_seen() -> None:
    track = track_of([80] * 30 + [100, 100])

    assert len(track.days) == 2


@pytest.mark.parametrize("ahead", [(400,), (60, 61)])
def test_one_or_two_days_from_a_clock_ahead_are_dropped(ahead: tuple[int, ...]) -> None:
    track = track_of([80] * 30)
    for n in ahead:
        track = observe(track, day(n), 50)

    after = observe(track, day(30), 79)

    assert after.days == (*track_of([80] * 30).days, (day(30), 79))


def test_a_reading_from_a_clock_behind_is_ignored() -> None:
    track = track_of([80] * 90)

    assert observe(track, day(30), 100).days == track.days
    assert observe(track, day(86), 100).days == track.days  # three stored days lie after it


def test_after_a_week_of_ignored_readings_the_later_days_are_dropped() -> None:
    track = track_of([80] * 30)
    for n in range(3):
        track = observe(track, day(395 + n), 80)

    for n in range(30, 37):
        track = observe(track, day(n), 79)
        assert track.days[-1][0] == day(397)
    # The mark is stored, so a restart does not begin the week again.
    track = observe(from_data(to_data(track)), day(37), 79)

    assert track.days[-1] == (day(37), 79)
    assert track.ignored_since is None
    assert observe(track, day(38), 79).days[-1] == (day(38), 79)


def test_an_accepted_reading_clears_the_mark() -> None:
    track = observe(track_of([80] * 30), day(5), 80)
    assert track.ignored_since == day(5)

    assert observe(track, day(30), 80).ignored_since is None


def test_one_reading_far_ahead_drops_nothing() -> None:
    track = observe(track_of([80] * 90), day(400), 80)

    assert len(track.days) == 91
    assert len(observe(track, day(90), 80).days) == 91


def test_a_second_day_after_a_long_gap_lets_the_old_readings_go() -> None:
    track = observe(observe(track_of([80] * 90), day(400), 80), day(401), 80)

    assert [when for when, _ in track.days] == [day(400), day(401)]


def test_old_readings_are_dropped() -> None:
    track = track_of([80] * 200)

    assert track.days[0][0] == day(19)


# --- a cell that holds its level and then ends ------------------------------------------------


@pytest.mark.parametrize(
    ("lasts", "expected"),
    [
        # (answer, the day of the fall it begins on, the level then)
        (14, [("unknown", 0, 100), ("weeks7", 8, 43), ("weeks4", 9, 36), ("weeks2", 10, 29),
              ("weeks1", 11, 21), ("low", 12, 14)]),
        (28, [("unknown", 0, 100), ("weeks7", 12, 57), ("weeks5", 13, 54), ("weeks4", 14, 50),
              ("weeks3", 15, 46), ("weeks2", 16, 43), ("weeks1", 18, 36), ("low", 23, 18)]),
        (45, [("unknown", 0, 100), ("weeks7", 16, 64), ("weeks6", 17, 62), ("weeks5", 18, 60),
              ("weeks4", 19, 58), ("weeks3", 21, 53), ("weeks2", 24, 47), ("weeks1", 28, 38),
              ("low", 36, 20)]),
    ],
)  # fmt: skip
def test_a_lithium_cell_is_never_said_to_last_months_while_it_ends(
    lasts: int, expected: list[tuple[str, int, int]]
) -> None:
    values = [100] * 150 + [round(100 - 100 * n / lasts) for n in range(1, lasts + 1)]
    track = Track()
    answers: list[tuple[str, int, int]] = []
    for n, value in enumerate(values):
        track = observe(track, day(n), value)
        if n < 149:
            continue
        found = outlook(track, day(n), 20)
        said = f"{found.kind}{found.weeks or ''}"
        if not answers or answers[-1][0] != said:
            answers.append((said, n - 149, value))

    assert answers == expected


def test_a_slow_end_is_seen_over_two_weeks_not_one() -> None:
    # 1.2 points a day: 8 points in a week, which is under the 10 that count.
    values = [60] * 100 + [60 - 1.2 * n for n in range(1, 13)]

    assert look(list(values)).kind == UNKNOWN


# --- the thresholds, each just inside and just outside ----------------------------------------


@pytest.mark.parametrize(("bump", "kind"), [(94.0, MONTHS), (94.25, UNKNOWN)])
def test_the_slowest_fall_that_counts(bump: float, kind: str) -> None:
    # 0.021 points a day with the first spell, 0.019 with the second.
    # Two falls early, then a level with a higher spell, which takes the slope down.
    values = [100] * 7 + [94] * 7 + [88] * 46 + [bump] * 40 + [88] * 20

    assert look(values).kind == kind


@pytest.mark.parametrize(("second", "found"), [(8, True), (6, False)])
def test_one_step_may_be_at_most_sixty_percent_of_the_fall(second: int, found: bool) -> None:
    values = [90] * 30 + [90 - 11] * 15 + [90 - 11 - second] * 15  # 11 of 19, or of 17

    assert (look(values).kind != UNKNOWN) is found


@pytest.mark.parametrize(("spell", "seen"), [(3, False), (4, True)])
def test_a_dip_shorter_than_half_the_smoothing_is_not_seen(spell: int, seen: bool) -> None:
    values: list[float | None] = [90] * 20 + [80] * 20 + [70] * 20
    steady = look(values)
    values[28 : 28 + spell] = [60] * spell

    assert (look(values) != steady) is seen


@pytest.mark.parametrize(("to", "new"), [(75, True), (74, False)])
def test_how_far_a_new_battery_jumps(to: int, new: bool) -> None:
    track = track_of([50] * 30 + [to, to])

    assert (len(track.days) == 2) is new


@pytest.mark.parametrize(
    ("before", "to", "new"), [(80, 95, True), (81, 95, False), (79, 94, False)]
)
def test_how_far_a_new_battery_jumps_to_full(before: int, to: int, new: bool) -> None:
    track = track_of([before] * 30 + [to, to])

    assert (len(track.days) == 2) is new


def test_more_than_eight_weeks_is_months() -> None:
    values = list(linear(121, 80, 0.25))
    level = values[-2]  # the median of the last three

    assert look(values, low=level - 56.5 * 0.25).kind == MONTHS
    assert look(values, low=level - 55.5 * 0.25).kind == WEEKS


def test_the_last_month_counts_when_it_fell_faster() -> None:
    values = list(linear(90, 100, 0.2)) + [82 - 0.9 * n for n in range(30)]

    found = look(values)

    assert found.kind == WEEKS
    assert (found.weeks or 0) <= 6  # at the pace of all 120 days it would be months


def test_low_by_the_newest_day_alone_and_by_the_median_alone() -> None:
    assert look([50] * 40 + [20]).kind == LOW
    assert look([50] * 40 + [20, 20, 25]).kind == LOW


# --- the message ------------------------------------------------------------------------------


def run(track: Track, found: Outlook, days: range, ahead: int = 3) -> tuple[Track, list[int]]:
    sent = []
    for n in days:
        track, send = advise(track, found, day(n), ahead)
        if send:
            sent.append(n)
    return track, sent


def test_soon_on_three_days_tells_once() -> None:
    _, sent = run(Track(), Outlook(WEEKS, 3), range(30))

    assert sent == [CONFIRM_DAYS - 1]


def test_a_day_that_is_not_soon_begins_the_count_again() -> None:
    track, sent = run(Track(), Outlook(WEEKS, 2), range(2))
    track, _ = advise(track, Outlook(UNKNOWN), day(2), 3)
    _, again = run(track, Outlook(WEEKS, 2), range(3, 6))

    assert (sent, again) == ([], [5])


@pytest.mark.parametrize(
    "found", [Outlook(WEEKS, 4), Outlook(MONTHS), Outlook(UNKNOWN), Outlook(LOW)]
)
def test_nothing_is_told_in_advance_of_those(found: Outlook) -> None:
    assert run(Track(), found, range(10))[1] == []


def test_a_battery_that_was_low_is_not_told_afterwards() -> None:
    track, _ = advise(Track(), Outlook(LOW), day(0), 3)

    assert run(track, Outlook(WEEKS, 1), range(1, 10))[1] == []


def test_a_new_battery_is_told_again() -> None:
    track, _ = run(track_of(linear(61, 80, 0.75)), Outlook(WEEKS, 1), range(61, 70))
    assert track.told

    fresh = observe(observe(track, day(70), 100), day(71), 100)

    assert run(fresh, Outlook(WEEKS, 1), range(80, 85))[1] == [82]


def test_what_is_stored_reads_back() -> None:
    track = Track(((day(0), 80.0),), True, day(1), True, day(2))

    assert from_data(to_data(track)) == track
    with pytest.raises((KeyError, TypeError, ValueError)):
        from_data({"days": [["no date", 1]], "told": False, "named": False, "soon": None})
    with pytest.raises(TypeError):
        from_data({"days": [], "told": "yes", "named": False, "soon": None})
