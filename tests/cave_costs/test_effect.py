"""What did a change bring? Rules K17 to K29 and the acceptance of work package 89, with invented
homes (``homes.py``). The statistical part is in ``test_effect_statistics.py``.

The homes here are quiet ones unless a test says otherwise: a radiator counts in proportion to
the kelvin of a day below 18 °C, so that each test sees its one effect.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import fields, is_dataclass
from datetime import UTC, date, datetime, time, timedelta
from fractions import Fraction
from itertools import pairwise
from typing import Any

import pytest

from cave_sim.season import Schedule as SeasonSchedule
from cave_sim.season import SeasonSpec, Weather, simulate
from custom_components.cave_costs import counters, effect, model
from custom_components.cave_costs.ledger import Ledger
from custom_components.cave_costs.schema import Change, CostsConfig
from tests.cave_costs import homes
from tests.cave_costs.homes import ROOMS, TZ, Schedule

START = date(2026, 10, 1)
CHANGE = date(2026, 12, 15)
DAYS = 190
END = START + timedelta(days=DAYS)
LIVING = "living_room"
MEANS = homes.daily_means(START, DAYS, seed=7)
HOURS = homes.hours_for(START, MEANS)
Outcome, Reason = effect.Outcome, effect.Reason


def quiet_units(
    config: CostsConfig,
    means: Sequence[float] = MEANS,
    *,
    less: Mapping[str, float] | None = None,
    change: date = CHANGE,
    start: date = START,
    split: Mapping[str, float] | None = None,
) -> dict[str, list[float]]:
    """Units without noise; ``less``: the share a radiator counts less from ``change`` on (a
    room's name: each of its radiators)."""
    heat = {room: [max(18.0 - mean, 0.0) * 1.5 for mean in means] for room in ROOMS}
    found = homes.units_from(config, heat, split)
    offset = (change - start).days
    for radiator in config.radiators:
        saved = (less or {}).get(radiator.id, (less or {}).get(radiator.room, 0.0))
        found[radiator.id] = [
            value * (1 - saved if index >= offset else 1.0)
            for index, value in enumerate(found[radiator.id])
        ]
    return found


def every(
    days: int, *, change: date = CHANGE, start: date = START, count: int = DAYS
) -> list[date]:
    return [d for d in homes.days_from(start, count + 1) if (d - change).days % days == 0]


def home(
    config: CostsConfig | None = None,
    *,
    less: Mapping[str, float] | None = None,
    read: Sequence[date] | None = None,
    hours: dict[str, dict[int, counters.Hour]] | None = None,
    change: date = CHANGE,
    means: Sequence[float] = MEANS,
    start: date = START,
    split: Mapping[str, float] | None = None,
) -> homes.Home:
    config = config or homes.config()
    units = quiet_units(config, means, less=less, change=change, start=start, split=split)
    reading = (
        list(read) if read is not None else every(7, change=change, start=start, count=len(means))
    )
    return homes.Home(config, start, units, reading, HOURS if hours is None else hours)


def ask(
    house: homes.Home,
    *changes: Change,
    today: date = END,
    **options: Any,
) -> tuple[effect.Result, ...]:
    return house.evaluate(today, changes=changes or (Change(CHANGE, "x", (LIVING,)),), **options)


def one(house: homes.Home, *changes: Change, **options: Any) -> effect.Result:
    (result,) = ask(house, *changes, **options)
    return result


def width(result: effect.Result) -> int:
    assert result.low is not None
    assert result.high is not None
    return result.high - result.low


# --- The plain answers ------------------------------------------------------------------------


def test_a_large_saving_is_said_with_its_range_and_both_sides() -> None:
    result = one(home(less={LIVING: 0.3}))
    assert (result.outcome, result.reason) == (Outcome.LESS, None)
    assert result.low is not None
    assert result.high is not None
    assert result.low <= -30 <= result.high < 0
    assert result.final
    assert result.next_look is None
    assert result.look_days == 56
    assert result.before is not None
    assert result.after is not None
    assert result.before.days == 56
    assert result.after.days >= 56
    assert result.before.last == CHANGE
    assert result.after.first == CHANGE + timedelta(days=7)
    assert result.apart_days == 7
    assert [r.radiator for r in result.radiators] == ["living_a", "living_b"]
    assert all(-45 < (r.percent or 0) < -20 for r in result.radiators)
    assert {w.room for w in result.witnesses} == set(ROOMS) - {LIVING}
    assert result.witness_percent is not None
    assert abs(result.witness_percent) <= 8
    assert result.no_witness is None


def test_more_is_said_the_same_way() -> None:
    result = one(home(less={LIVING: -0.5}))
    assert result.outcome is Outcome.MORE
    assert result.low is not None
    assert result.low > 0
    assert result.flat_low is not None
    assert result.flat_high is not None


def test_a_small_saving_cannot_be_told_and_points_to_about_twenty_percent() -> None:
    result = one(home(less={LIVING: 0.04}))
    assert (result.outcome, result.reason) == (Outcome.CANNOT_TELL, Reason.TOO_SMALL)
    assert result.smallest_percent is not None
    assert 10 <= result.smallest_percent <= 25


def test_no_answer_carries_no_percentage() -> None:
    """K26: neither ``waiting`` nor ``cannot_tell`` holds a figure of the result anywhere."""
    waiting = one(home(less={LIVING: 0.3}), today=CHANGE + timedelta(days=8))
    cannot = one(home(less={LIVING: 0.04}))
    others = one(home(less=dict.fromkeys(ROOMS, 0.25)))
    assert waiting.outcome is Outcome.WAITING
    assert others.reason is Reason.OTHER_ROOMS_TOO

    def percentages(value: Any, name: str = "") -> list[tuple[str, Any]]:
        if is_dataclass(value):
            found = []
            for entry in fields(value):
                found += percentages(getattr(value, entry.name), entry.name)
            return found
        if isinstance(value, tuple):
            return [item for element in value for item in percentages(element, name)]
        shown = ("low", "high", "percent", "witness_percent", "flat_low", "flat_high")
        return [(name, value)] if name in shown and value is not None else []

    for result in (waiting, cannot, others):
        assert percentages(result) == []
    assert percentages(one(home(less={LIVING: 0.3})))


# --- K17: the changes -------------------------------------------------------------------------


def test_changes_of_one_room_twenty_days_apart_are_one() -> None:
    later = CHANGE + timedelta(days=20)
    result = one(
        home(less={LIVING: 0.3}),
        Change(later, "second", (LIVING,)),
        Change(CHANGE, "first", (LIVING,)),
    )
    assert result.days == (CHANGE, later)
    assert result.what == ("first", "second")
    assert result.before is not None
    assert result.before.last <= CHANGE
    assert result.after is not None
    assert result.after.first >= later


def test_changes_forty_days_apart_stay_two_and_end_each_others_sides() -> None:
    later = CHANGE + timedelta(days=40)
    newest, older = ask(
        home(less={LIVING: 0.3}),
        Change(CHANGE, "first", (LIVING,)),
        Change(later, "second", (LIVING,)),
    )
    assert newest.days == (later,)
    assert older.days == (CHANGE,)
    assert older.after is not None
    assert older.after.last <= later
    assert older.final
    assert newest.before is not None
    assert newest.before.first >= CHANGE


def test_changes_of_different_rooms_are_not_joined_and_the_whole_flat_joins_every_one() -> None:
    soon = CHANGE + timedelta(days=5)
    apart = ask(home(), Change(CHANGE, "a", (LIVING,)), Change(soon, "b", ("kitchen",)))
    assert [result.rooms for result in apart] == [("kitchen",), (LIVING,)]
    (flat,) = ask(home(), Change(CHANGE, "a", (LIVING,)), Change(soon, "b"))
    assert flat.whole_flat
    assert flat.rooms == tuple(ROOMS)
    assert flat.no_witness is effect.NoWitness.WHOLE_FLAT


def test_the_newest_ten_are_answered() -> None:
    changes = [
        Change(date(2026, 10, 1) + timedelta(days=30 * index), str(index), (LIVING,))
        for index in range(12)
    ]
    found = ask(home(), *changes)
    assert [result.what for result in found] == [(str(index),) for index in range(11, 1, -1)]


# --- K18: the pieces ----------------------------------------------------------------------------


def monthly_on(day_of_month: int) -> list[date]:
    return [date(2026, month, day_of_month) for month in (10, 11, 12)] + [
        date(2027, month, day_of_month) for month in (1, 2, 3, 4)
    ]


def test_monthly_readings_with_one_on_the_day_of_the_change() -> None:
    result = one(home(less={LIVING: 0.4}, read=monthly_on(15)))
    assert result.outcome is Outcome.LESS
    assert result.before is not None
    assert result.before.last == CHANGE
    assert result.after is not None
    assert result.after.first == CHANGE


def test_monthly_readings_without_one_on_the_day_lose_the_month_of_the_change() -> None:
    result = one(home(less={LIVING: 0.4}, read=monthly_on(3)))
    assert result.outcome is Outcome.LESS
    assert result.before is not None
    assert result.before.last == date(2026, 12, 3)
    assert result.after is not None
    assert result.after.first == date(2027, 1, 3)
    assert result.apart_days == 31


def test_the_first_reading_three_to_seven_days_after_begins_the_after_side() -> None:
    daily = one(home(less={LIVING: 0.3}, read=every(1)))
    assert daily.after is not None
    assert daily.after.first == CHANGE + timedelta(days=3)


def test_readings_closer_than_a_week_are_joined_to_pieces_of_seven_days() -> None:
    """With daily readings the sides end on whole weeks."""
    result = one(home(less={LIVING: 0.3}, read=every(1)))
    assert result.before is not None
    assert result.after is not None
    assert result.before.days % 7 == 0
    assert result.after.days % 7 == 0
    assert result.before.days == 56


def test_a_side_takes_at_most_a_hundred_days() -> None:
    """Fifty days before the change; the fifty-five before them would make 105."""
    start = date(2026, 9, 1)
    means = [5.0] * 220
    after = [d for d in every(7, start=start, count=220) if d > CHANGE]
    house = home(
        less={LIVING: 0.4},
        means=means,
        start=start,
        hours=homes.hours_for(start, means),
        read=[start, CHANGE - timedelta(days=50), CHANGE, *after],
    )
    result = one(house, today=start + timedelta(days=220))
    assert result.before is not None
    assert result.before.days == 50


def test_a_change_in_july_is_compared_with_spring_and_says_how_far_apart() -> None:
    start, change = date(2027, 2, 1), date(2027, 7, 15)
    means = homes.daily_means(start, 330, seed=3)
    house = home(
        less={LIVING: 0.4},
        change=change,
        start=start,
        means=means,
        hours=homes.hours_for(start, means),
    )
    result = one(house, Change(change, "x", (LIVING,)), today=start + timedelta(days=330))
    assert result.outcome is Outcome.LESS
    assert result.before is not None
    assert result.before.last < date(2027, 6, 1)
    assert result.after is not None
    assert result.after.first >= date(2027, 9, 1)
    assert result.apart_days is not None
    assert result.apart_days > 90


def test_pieces_more_than_180_days_away_are_not_used() -> None:
    start, change = date(2026, 12, 1), date(2027, 9, 15)
    means = homes.daily_means(start, 420, seed=3)
    house = home(
        less={LIVING: 0.4},
        change=change,
        start=start,
        means=means,
        hours=homes.hours_for(start, means),
    )
    result = one(house, Change(change, "x", (LIVING,)), today=start + timedelta(days=420))
    assert result.before is not None
    assert (change - result.before.first).days <= 180


def test_a_change_on_the_first_day_of_readings_has_too_little_before() -> None:
    result = one(home(change=START), Change(START, "x", (LIVING,)))
    assert (result.outcome, result.reason) == (Outcome.CANNOT_TELL, Reason.TOO_LITTLE_BEFORE)
    assert result.final


def test_fewer_than_fourteen_days_before_say_at_once_that_they_cannot() -> None:
    change = START + timedelta(days=13)
    result = one(
        home(change=change), Change(change, "x", (LIVING,)), today=change + timedelta(days=1)
    )
    assert (result.outcome, result.reason) == (Outcome.CANNOT_TELL, Reason.TOO_LITTLE_BEFORE)


def test_no_heating_before_is_said() -> None:
    means = [19.0 if day < 75 else 2.0 for day in range(DAYS)]
    house = home(means=means, hours=homes.hours_for(START, means))
    assert one(house).reason is Reason.NO_HEATING_BEFORE


def test_readings_across_both_clock_changes_give_whole_days() -> None:
    start, change = date(2026, 10, 1), date(2026, 10, 26)
    means = homes.daily_means(start, 220, seed=5)
    house = home(
        less={LIVING: 0.4},
        change=change,
        means=means,
        hours=homes.hours_for(start, means),
        read=every(1, change=change, count=220),
    )
    result = one(house, Change(change, "x", (LIVING,)), today=start + timedelta(days=220))
    assert result.outcome is Outcome.LESS
    assert result.before is not None
    assert result.before.days == 21
    spring = date(2027, 3, 29)
    house = home(
        less={LIVING: 0.4},
        change=spring,
        means=means,
        hours=homes.hours_for(start, means),
        read=every(1, change=spring, count=220),
    )
    result = one(house, Change(spring, "x", (LIVING,)), today=start + timedelta(days=220))
    assert result.after is not None
    assert result.after.days % 7 == 0


# --- K19: the weather ---------------------------------------------------------------------------


def seasonal(mild_first: bool) -> effect.Result:
    """Nothing changes, but one side is a mild October and the other a cold January."""
    start = date(2026, 9, 25) if mild_first else date(2027, 1, 1)
    change = date(2026, 11, 25) if mild_first else date(2027, 3, 5)
    anomalies = {(2026, 10): 2.0, (2027, 1): -4.0, (2027, 4): 2.0}
    days = 160
    means = homes.daily_means(start, days, seed=2, anomalies=anomalies)
    house = home(change=change, start=start, means=means, hours=homes.hours_for(start, means))
    return one(house, Change(change, "x", (LIVING,)), today=start + timedelta(days=days))


@pytest.mark.parametrize("mild_first", [True, False])
def test_mild_against_cold_without_a_change_says_neither_less_nor_more(mild_first: bool) -> None:
    result = seasonal(mild_first)
    assert result.outcome is Outcome.CANNOT_TELL
    assert result.before is not None
    assert result.after is not None
    ratio = (result.after.degree_days / result.after.days) / (
        result.before.degree_days / result.before.days
    )
    assert (ratio > 1.25) if mild_first else (ratio < 0.8), "the sides' weather differs"


def test_without_an_outdoor_entity_or_months_the_tables_means_are_in_no_figure() -> None:
    hours = homes.hours_for(START, MEANS, real=False)
    result = one(home(hours=hours, less={LIVING: 0.3}))
    assert (result.outcome, result.reason) == (Outcome.CANNOT_TELL, Reason.OUTDOOR_UNKNOWN)
    assert result.before is None


def test_months_the_owner_entered_count_for_the_time_before_the_counters() -> None:
    months = {
        f"{year}-{month:02d}": {"mean": 3}
        for year, month in ((2026, 10), (2026, 11), (2026, 12), (2027, 1), (2027, 2), (2027, 3))
    }
    config = homes.config(outdoor={"months": months})
    result = one(home(config, less={LIVING: 0.4}, hours={}, means=[3.0] * DAYS))
    assert result.outcome is Outcome.LESS
    assert result.before is not None
    assert result.before.degree_days == pytest.approx(17 * result.before.days, rel=0.02)


def test_months_entered_as_degree_days_are_used_as_they_are() -> None:
    months = {
        f"{year}-{month:02d}": {"degree_days": 510}
        for year, month in ((2026, 10), (2026, 11), (2026, 12), (2027, 1), (2027, 2), (2027, 3))
    }
    config = homes.config(outdoor={"months": months})
    value = effect.degree_days(config, {}, date(2026, 11, 1), 10, TZ)
    assert value == pytest.approx(170.0)


def without_hours(share: float) -> dict[str, dict[int, counters.Hour]]:
    """An outage that takes ``share`` of all hours, in blocks of a few hours spread evenly."""
    found = {room: dict(records) for room, records in HOURS.items()}
    keys = sorted(found[LIVING])
    for start in range(0, len(keys), 100):
        for key in keys[start : start + round(share * 100)]:
            for records in found.values():
                records.pop(key, None)
    return found


def test_an_outage_of_five_percent_still_answers_and_one_of_fifteen_does_not() -> None:
    assert one(home(less={LIVING: 0.3}, hours=without_hours(0.05))).outcome is Outcome.LESS
    lost = one(home(less={LIVING: 0.3}, hours=without_hours(0.15)))
    assert lost.reason is Reason.OUTDOOR_UNKNOWN


def test_degree_days_of_a_stretch_are_those_of_rule_k19() -> None:
    config = homes.config()
    hours = homes.hours_for(date(2026, 11, 1), [5.0, 15.0, 14.0, 10.0])
    assert effect.degree_days(config, hours, date(2026, 11, 1), 4, TZ) == pytest.approx(31.0)
    assert effect.degree_days(config, hours, date(2026, 11, 1), 5, TZ) is None


# --- The two traps ------------------------------------------------------------------------------


def lowered_room() -> tuple[homes.Home, float]:
    """The simulator's room with targets 3 °C lower from the change on, without sun, and three
    rooms that stay as they are; the true change of units at equal weather."""
    spec = {"start": START, "days": DAYS, "weather": Weather(seed=4)}
    before = simulate(SeasonSpec(**spec, schedule=SeasonSchedule(21.0, 17.0)))
    after = simulate(SeasonSpec(**spec, schedule=SeasonSchedule(18.0, 14.0)))
    config = homes.config(
        {room: (ROOMS[room][0],) for room in (LIVING, "bedroom", "kitchen", "study")}
    )
    switch = datetime.combine(CHANGE, time(0), tzinfo=TZ).astimezone(UTC)
    hours = [a if a.start >= switch else b for a, b in zip(after.hours, before.hours, strict=True)]
    daily: dict[date, float] = {}
    for hour in hours:
        day = hour.start.astimezone(TZ).date()
        daily[day] = daily.get(day, 0.0) + hour.heat
    units = [daily[day] * 4 for day in homes.days_from(START, DAYS)]
    unchanged = [before.true_units_by_day()[day] * 4 for day in homes.days_from(START, DAYS)]
    records: dict[str, dict[int, counters.Hour]] = {room.room: {} for room in config.radiators}
    for index, hour in enumerate(hours):
        for room, found in records.items():
            moved = room == LIVING and hour.start >= switch
            comfort, eco = (18.0, 14.0) if moved else (21.0, 17.0)
            target = comfort if 6 <= hour.start.astimezone(TZ).hour < 22 else eco
            found[counters.hour_key(hour.start)] = counters.Hour(
                degree_hours=max(target - hours[index].outdoor, 0.0),
                on=1.0,
                seen=1.0,
                outdoor_sum=hour.outdoor,
                real=1.0,
                reasons={"comfort": [1.0, target]},
                setpoints={"comfort": [1.0, comfort], "eco": [1.0, eco]},
            )
    house = homes.Home(
        config,
        START,
        {r.id: units if r.room == LIVING else unchanged for r in config.radiators},
        every(7),
        records,
    )
    first = (CHANGE + timedelta(days=7) - START).days
    truth = sum(units[first : first + 56]) / sum(unchanged[first : first + 56]) - 1
    return house, truth * 100


def test_a_target_three_degrees_lower_is_found_with_the_truth_in_the_range() -> None:
    house, truth = lowered_room()
    result = one(house)
    assert result.outcome is Outcome.LESS, result
    assert result.low is not None
    assert result.high is not None
    assert result.low <= truth <= result.high
    (room,) = result.conditions
    assert room.comfort_moved
    assert room.eco_moved
    assert not room.hours_moved
    assert room.target_before is not None
    assert room.target_after is not None
    assert room.target_before - room.target_after == pytest.approx(3.0, abs=0.3)


def test_the_degree_hours_of_the_target_would_hide_the_saving(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The first trap: divided by the degree-hours of 15.7 instead of degree-days, the same
    saving disappears, so the test above guards against it."""
    house, _ = lowered_room()
    original = effect._Run.piece

    def by_the_target(run: Any, radiators: Any, first: date, last: date) -> Any:
        piece = original(run, radiators, first, last)
        total = sum(
            house.hours[LIVING][key].degree_hours
            for day in homes.days_from(first, (last - first).days)
            for key in effect._keys(day, TZ)
        )
        warm = total / 24
        return effect._Piece(
            piece.first, piece.last, piece.start, piece.end, piece.days, piece.days, (warm, warm)
        )

    monkeypatch.setattr(effect._Run, "piece", by_the_target)
    assert one(house).outcome is not Outcome.LESS


def test_a_lower_schedule_in_the_hours_alone_is_no_saving() -> None:
    """The second trap: the targets fall, the radiators count as before."""
    lower = [(CHANGE, Schedule(comfort=18.0, eco=14.0))]
    hours = homes.hours_for(START, MEANS, schedules={LIVING: lower})
    result = one(home(hours=hours))
    assert result.outcome is Outcome.CANNOT_TELL


# --- K20 and K21: factors and radiators ---------------------------------------------------------


def one_takes_over(factors: Mapping[str, str | None] | None = None) -> effect.Result:
    config = homes.config(factors=factors)
    house = home(config)
    offset = (CHANGE - START).days
    a, b = house.units["living_a"], house.units["living_b"]
    heat = [x * 1.2 + y * 0.8 for x, y in zip(a, b, strict=True)]
    for index in range(offset, DAYS):
        a[index] *= 0.4
        b[index] = (heat[index] - a[index] * 1.2) / 0.8
    return one(house)


def test_a_radiator_that_takes_over_all_of_the_others_is_no_saving() -> None:
    result = one_takes_over()
    assert result.outcome is Outcome.CANNOT_TELL


def test_with_a_factor_unknown_the_range_goes_from_one_radiator_to_the_other() -> None:
    result = one_takes_over({"living_b": None})
    assert result.outcome is Outcome.CANNOT_TELL, "one radiator says less, the other more"
    less = one(
        home(
            homes.config(factors={"living_a": None}),
            less={"living_a": 0.5, "living_b": 0.3},
        )
    )
    assert less.outcome is Outcome.LESS
    assert less.low is not None
    assert less.high is not None
    assert less.low <= -50
    assert less.high >= -30
    assert less.before is not None
    assert less.before.raw
    assert less.flat_low is None


def test_with_a_factor_unknown_the_radiators_are_never_added_up_raw() -> None:
    """The large radiator counts far less, the small one far more: added up as displayed the
    room would say less, but with its factor unknown the room may lie anywhere between them."""
    saving = {"living_a": 0.6, "living_b": -0.6}
    split = {"living_a": 0.85, "living_b": 0.15}
    known = one(home(less=saving, split=split))
    assert known.outcome is Outcome.LESS
    unknown = one(home(homes.config(factors={"living_b": None}), less=saving, split=split))
    assert unknown.outcome is Outcome.CANNOT_TELL


def test_a_confirmed_factor_gives_a_narrower_range_than_the_same_unconfirmed() -> None:
    saving = {"living_a": 0.6, "living_b": 0.2}
    unconfirmed = one(home(less=saving))
    confirmed = one(home(homes.config(confirmed=("living_a", "living_b")), less=saving))
    assert unconfirmed.outcome is confirmed.outcome is Outcome.LESS
    assert width(confirmed) < width(unconfirmed)


def test_a_corrected_factor_leaves_each_radiators_own_percentage_as_it_was() -> None:
    saving = {"living_a": 0.6, "living_b": 0.2}
    house = home(less=saving)
    corrected = homes.Home(
        homes.config(factors={"living_a": "3"}),
        house.start,
        house.units,
        house.reading_days,
        house.hours,
    )
    first, second = one(house), one(corrected)
    assert [r.percent for r in first.radiators] == [r.percent for r in second.radiators]
    assert (first.low, first.high) != (second.low, second.high)


def exchanged(new_factor: str | None) -> effect.Result:
    """The first radiator of the living room gets another allocator on the change's day, which
    starts at zero and displays the heat in its own factor."""
    ratings = [
        {"from": "2020-10-01", "to": "2026-12-14", "scale": "unit", "factor": "1.2"},
        {"from": "2026-12-15", "scale": "unit", **({"factor": new_factor} if new_factor else {})},
    ]
    units = quiet_units(homes.config(), less={LIVING: 0.6})["living_a"]
    offset = (CHANGE - START).days
    final = math.floor(100 + sum(units[:offset]))
    config = homes.config(
        ratings={"living_a": ratings},
        exchanges={
            "living_a": [
                {
                    "date": "2026-12-15",
                    "final_value": final,
                    "serial": "90000099",
                    "start_value": 0,
                }
            ]
        },
    )
    house = home(config, less={LIVING: 0.6})
    scale = 1.2 / float(new_factor or 1.2)
    ledger = Ledger()
    total = 100.0
    for index, day in enumerate(homes.days_from(START, DAYS)):
        if day == CHANGE:
            total = 0.0
        if day in house.reading_days:
            outcome = ledger.record(
                config,
                "living_a",
                datetime.combine(day, time(10), tzinfo=TZ),
                Fraction(math.floor(total)),
                "dashboard",
                now=datetime.combine(END, time(12), tzinfo=TZ),
                tz=TZ,
            )
            assert outcome.status == "recorded", outcome.reason
        total += units[index] * (scale if index >= offset else 1)
    chains = house.chains()
    chains["living_a"] = model.chain(config, config.radiators[0], ledger, TZ)
    (result,) = effect.evaluate(config, [Change(CHANGE, "x", (LIVING,))], chains, HOURS, END, TZ)
    return result


def test_an_exchange_with_another_factor_compares_rated_units() -> None:
    result = exchanged("0.6")
    assert result.outcome is Outcome.LESS
    living = result.radiators[0]
    assert -75 < (living.percent or 0) < -50


def swapped_room(
    counts: float, *, old: bool = False, new: bool = False, swapped: Sequence[str] = ROOMS[LIVING]
) -> list[effect.Result]:
    """The ``swapped`` radiators of the living room get another allocator on the day of the change,
    the same heat goes on, and each new one counts ``counts`` times as much for it; the file has no
    new rating. With ``old`` a bill has the factor of the allocators before, with ``new`` that of
    the new ones."""
    units = quiet_units(homes.config())
    offset = (CHANGE - START).days
    exchanges = {
        radiator: [
            {
                "date": CHANGE.isoformat(),
                "final_value": math.floor(100 + sum(units[radiator][:offset])),
                "serial": f"9000009{index}",
                "start_value": 0,
            }
        ]
        for index, radiator in enumerate(swapped)
    }
    config = homes.config(
        exchanges=exchanges,
        confirmed=ROOMS[LIVING] if old else (),
        confirmed_new={f"9000009{i}": r for i, r in enumerate(swapped)} if new else None,
    )
    house = home(config)
    chains = house.chains()
    for radiator in ROOMS[LIVING]:
        ledger = Ledger()
        total = 100.0
        for index, day in enumerate(homes.days_from(START, DAYS)):
            if day == CHANGE and radiator in swapped:
                total = 0.0
            if day in house.reading_days:
                outcome = ledger.record(
                    config,
                    radiator,
                    datetime.combine(day, time(10), tzinfo=TZ),
                    Fraction(math.floor(total)),
                    "dashboard",
                    now=datetime.combine(END, time(12), tzinfo=TZ),
                    tz=TZ,
                )
                assert outcome.status == "recorded", outcome.reason
            total += house.units[radiator][index] * (
                counts if index >= offset and radiator in swapped else 1
            )
        found = config.radiator(radiator)
        assert found is not None
        chains[radiator] = model.chain(config, found, ledger, TZ)
    return [
        effect.evaluate(
            config,
            [Change(CHANGE, "x", (LIVING,))],
            chains,
            HOURS,
            CHANGE + timedelta(days=7 + look),
            TZ,
        )[0]
        for look in (14, 28, 56)
    ]


@pytest.mark.parametrize("swapped", [ROOMS[LIVING], ROOMS[LIVING][:1]])
@pytest.mark.parametrize("old", [False, True])
@pytest.mark.parametrize("counts", [0.4, 0.5, 0.7, 1.6, 2.0])
def test_new_allocators_that_count_differently_are_no_change(
    counts: float, old: bool, swapped: Sequence[str]
) -> None:
    """Also when a bill has the old allocators but not yet the new ones, the usual state."""
    results = swapped_room(counts, old=old, swapped=swapped)
    assert [result.look_days for result in results] == [14, 28, 56]
    assert {result.outcome for result in results} == {Outcome.CANNOT_TELL}


def test_allocators_whose_factor_a_bill_confirms_are_compared_across_the_exchange() -> None:
    """What a bill confirms for the old and the new ones is taken as it is."""
    assert swapped_room(0.5, old=True, new=True)[-1].outcome is Outcome.LESS


def test_a_first_reading_on_the_fifth_day_waits_fourteen_days_from_it() -> None:
    house = home()
    for radiator in ROOMS[LIVING]:
        house.read_on[radiator] = [
            *(day for day in every(7) if day <= CHANGE),
            CHANGE + timedelta(days=5),
        ]
    result = one(house, today=CHANGE + timedelta(days=6))
    assert (result.outcome, result.next_look) == (Outcome.WAITING, CHANGE + timedelta(days=19))


def test_an_exchange_without_a_new_factor_cannot_be_compared() -> None:
    result = exchanged(None)
    assert (result.outcome, result.reason) == (Outcome.CANNOT_TELL, Reason.FACTOR_UNKNOWN)
    assert result.radiator == "Wohnzimmer A"


def test_a_missing_reading_of_one_radiator_names_it() -> None:
    house = home(less={LIVING: 0.3})
    house.read_on["living_b"] = [day for day in every(7) if day <= CHANGE]
    result = one(house, today=CHANGE + timedelta(days=30))
    assert (result.outcome, result.reason) == (Outcome.WAITING, Reason.READING_MISSING)
    assert result.radiator == "Wohnzimmer B"
    over = one(house, today=CHANGE + timedelta(days=200))
    assert (over.outcome, over.reason) == (Outcome.CANNOT_TELL, Reason.READING_MISSING)
    house.read_on["living_b"] = [day for day in every(7) if day > CHANGE]
    before = one(house)
    assert (before.outcome, before.reason) == (Outcome.CANNOT_TELL, Reason.READING_MISSING)


def test_a_radiator_never_read_is_named() -> None:
    house = home()
    house.read_on["living_b"] = []
    result = one(house)
    assert (result.reason, result.radiator) == (Reason.READING_MISSING, "Wohnzimmer B")


# --- K22: the range -----------------------------------------------------------------------------


def test_the_usual_ups_and_downs_narrow_with_the_days() -> None:
    house = home(less={LIVING: 0.4})
    widths = [width(one(house, today=CHANGE + timedelta(days=7 + days))) for days in (14, 28, 56)]
    assert widths[0] > widths[1] > widths[2]


def test_the_two_temperatures_inside_widen_the_range_when_the_weather_differs() -> None:
    same = one(
        home(less={LIVING: 0.4}, means=[4.0] * DAYS, hours=homes.hours_for(START, [4.0] * DAYS))
    )
    means = [9.0 if day < 75 else -3.0 for day in range(DAYS)]
    other = one(home(less={LIVING: 0.4}, means=means, hours=homes.hours_for(START, means)))
    assert same.low is not None
    assert same.high is not None
    assert other.low is not None
    assert other.high is not None
    relative = width(other) / (200 + other.low + other.high)
    assert relative > width(same) / (200 + same.low + same.high) + 0.01


def test_the_displays_whole_units_widen_the_range_of_a_radiator_that_counts_little() -> None:
    saving = {LIVING: 0.4}
    much, little = home(less=saving), home(less=saving)
    for radiator in ("living_a", "living_b"):
        little.units[radiator] = [value / 40 for value in little.units[radiator]]
    assert width(one(little)) > width(one(much)) + 3


def test_the_homes_own_quiet_pairs_widen_the_range_and_never_narrow_it() -> None:
    start, change = date(2026, 9, 1), date(2027, 1, 15)
    means = [3.0] * 210
    hours = homes.hours_for(start, means)

    def answer(swing: float) -> effect.Result:
        house = home(change=change, start=start, means=means, hours=hours, less={LIVING: 0.6})
        for name, values in house.units.items():
            if not name.startswith("living"):
                house.units[name] = [
                    v * (1 + swing * (1 if (i // 14) % 2 else -1)) for i, v in enumerate(values)
                ]
        return one(house, Change(change, "x", (LIVING,)), today=change + timedelta(days=21))

    calm, wild = answer(0.0), answer(0.3)
    assert calm.outcome is Outcome.LESS
    assert wild.outcome is Outcome.LESS
    assert width(wild) > width(calm) + 4


# --- K23 and K24: the witnesses -----------------------------------------------------------------


def test_all_rooms_less_with_one_named_is_the_other_rooms_too() -> None:
    result = one(home(less=dict.fromkeys(ROOMS, 0.25)))
    assert (result.outcome, result.reason) == (Outcome.CANNOT_TELL, Reason.OTHER_ROOMS_TOO)
    assert len(result.witnesses) == 4
    assert one(home(less={LIVING: 0.25})).outcome is Outcome.LESS
    more = one(home(less=dict.fromkeys(ROOMS, -0.4)))
    assert more.reason is Reason.OTHER_ROOMS_TOO


def test_two_witnesses_instead_of_three_give_a_wider_range() -> None:
    three = {room: ROOMS[room] for room in (LIVING, "bedroom", "kitchen", "study")}
    two = {room: ROOMS[room] for room in (LIVING, "bedroom", "kitchen")}
    wide = one(home(homes.config(two), less={LIVING: 0.4}))
    narrow = one(home(homes.config(three), less={LIVING: 0.4}))
    assert narrow.no_witness is None
    assert wide.no_witness is effect.NoWitness.FEW_ROOMS
    assert wide.witness_percent is None
    assert width(wide) > width(narrow) + 5


@pytest.mark.parametrize(
    "schedule",
    [Schedule(comfort=22.0), Schedule(comfort_hours=13)],
    ids=["comfort one degree more", "three comfort hours less"],
)
def test_a_room_whose_heating_moved_is_no_witness(schedule: Schedule) -> None:
    hours = homes.hours_for(START, MEANS, schedules={"bedroom": [(CHANGE, schedule)]})
    if schedule.comfort_hours != 16:
        for key, record in hours["bedroom"].items():
            later = counters.hour_start(key) >= datetime.combine(CHANGE, time(0), tzinfo=TZ)
            if later and key % 24 < 3:
                record.on = 0.0
    result = one(home(less={LIVING: 0.4}, hours=hours))
    assert "bedroom" not in {w.room for w in result.witnesses}
    assert "kitchen" in {w.room for w in result.witnesses}


def test_a_room_with_a_change_of_its_own_or_without_readings_is_no_witness() -> None:
    house = home(less={LIVING: 0.4})
    house.read_on["kitchen_a"] = [day + timedelta(days=3) for day in every(7)]
    result = one(
        house,
        Change(CHANGE, "x", (LIVING,)),
        today=END,
    )
    assert "kitchen" not in {w.room for w in result.witnesses}
    newest, older = ask(
        home(less={LIVING: 0.4}),
        Change(CHANGE, "x", (LIVING,)),
        Change(CHANGE + timedelta(days=30), "y", ("bedroom",)),
    )
    assert "bedroom" not in {w.room for w in older.witnesses}
    assert newest.rooms == ("bedroom",)


# --- K25: when it looks -------------------------------------------------------------------------


def test_before_the_first_look_it_waits_and_says_from_which_day_a_reading_helps() -> None:
    result = one(home(less={LIVING: 0.3}, read=every(1)), today=CHANGE + timedelta(days=5))
    assert (result.outcome, result.reason) == (Outcome.WAITING, Reason.NOT_YET)
    assert result.next_look == CHANGE + timedelta(days=17)
    ahead = one(home(), today=CHANGE - timedelta(days=3))
    assert ahead.outcome is Outcome.WAITING


def test_with_daily_readings_the_answer_changes_only_at_the_three_looks() -> None:
    house = home(less={LIVING: 0.25}, read=every(1))
    chains = house.chains()
    change = Change(CHANGE, "x", (LIVING,))
    answers = []
    for offset in range(1, 90):
        (result,) = effect.evaluate(
            house.config,
            [change],
            chains,
            house.hours,
            CHANGE + timedelta(days=offset),
            TZ,
        )
        answers.append((offset, result))
    changed = [offset for (_, before), (offset, after) in pairwise(answers) if before != after]
    assert changed == [17, 31, 59]
    assert [answers[offset - 1][1].look_days for offset in (17, 31, 59)] == [14, 28, 56]
    fourteen = answers[16][1]
    assert not fourteen.final
    assert fourteen.next_look == CHANGE + timedelta(days=31)


def test_the_next_change_before_the_first_look_makes_it_final() -> None:
    soon = CHANGE + timedelta(days=30)
    reading = [date(2026, 10, 1), date(2026, 11, 1), CHANGE, soon + timedelta(days=2)]
    newest, older = ask(
        home(read=reading),
        Change(CHANGE, "x", (LIVING,)),
        Change(soon, "y", (LIVING,)),
        today=soon + timedelta(days=1),
    )
    assert (older.outcome, older.reason) == (Outcome.CANNOT_TELL, Reason.TOO_LITTLE_AFTER)
    assert older.final
    assert newest.reason is Reason.TOO_LITTLE_BEFORE


def test_after_180_days_without_readings_it_says_that_it_cannot() -> None:
    house = home(read=[date(2026, 10, 1), date(2026, 11, 1), CHANGE])
    assert one(house, today=CHANGE + timedelta(days=180)).outcome is Outcome.WAITING
    over = one(house, today=CHANGE + timedelta(days=181))
    assert (over.outcome, over.reason, over.final) == (
        Outcome.CANNOT_TELL,
        Reason.TOO_LITTLE_AFTER,
        True,
    )


# --- The reference date and a correction --------------------------------------------------------


def from_ledger(
    reference_date: str,
    reference: date | None,
    *,
    with_value: bool = True,
    correct: tuple[date, float] | None = None,
) -> effect.Result:
    """The living room's two radiators entered in a ledger, their display starting again from
    zero after ``reference``; one reading may be corrected afterwards."""
    config = homes.config({LIVING: ROOMS[LIVING]}, reference_date=reference_date)
    units = quiet_units(homes.config(), less={LIVING: 0.3})
    ledger = Ledger()
    now = datetime.combine(END, time(12), tzinfo=TZ)
    ids = {}
    for radiator in config.radiators:
        total = 100.0
        owed: float | None = None
        for index, day in enumerate(homes.days_from(START, DAYS)):
            if day in every(7):
                at = datetime.combine(day, time(10), tzinfo=TZ)
                value = Fraction(math.floor(total))
                if correct and radiator.id == "living_a" and day == correct[0]:
                    value = Fraction(math.floor(total + correct[1]))
                extra: dict[str, Any] = {}
                if owed is not None and with_value:
                    extra["reference_value"] = Fraction(math.floor(owed))
                if owed is not None:
                    owed = None
                outcome = ledger.record(
                    config, radiator.id, at, value, "dashboard", now=now, tz=TZ, **extra
                )
                assert outcome.status == "recorded", outcome.reason
                ids[(radiator.id, day)] = value
            total += units[radiator.id][index]
            if day == reference:
                owed, total = total, 0.0
    if correct:
        reading = next(
            r for r in ledger.active("living_a") if r.time.astimezone(TZ).date() == correct[0]
        )
        true = reading.value - Fraction(math.floor(correct[1]))
        outcome = ledger.correct(
            config, "living_a", reading_id=reading.id, value=true, now=now, tz=TZ
        )
        assert outcome.status == "recorded", outcome.reason
    chains = model.chains(config, ledger, TZ)
    (result,) = effect.evaluate(config, [Change(CHANGE, "x", (LIVING,))], chains, HOURS, END, TZ)
    return result


@pytest.mark.parametrize("reference", [date(2026, 11, 30), date(2027, 1, 10)])
def test_a_reference_date_inside_a_side_changes_nothing_with_its_value(reference: date) -> None:
    name = f"{reference.month:02d}-{reference.day:02d}"
    plain = from_ledger("06-30", None)
    reset = from_ledger(name, reference)
    assert plain.outcome is reset.outcome is Outcome.LESS
    assert plain.low is not None
    assert reset.low is not None
    assert plain.high is not None
    assert reset.high is not None
    assert abs(plain.low - reset.low) <= 1
    assert abs(plain.high - reset.high) <= 1
    missing = from_ledger(name, reference, with_value=False)
    assert (missing.outcome, missing.reason) == (Outcome.WAITING, Reason.REFERENCE_VALUE_MISSING)
    assert missing.radiator == "Wohnzimmer A"


def test_a_corrected_reading_corrects_the_answer() -> None:
    plain = from_ledger("06-30", None)
    wrong_day = CHANGE + timedelta(days=63)
    assert wrong_day in every(7)
    corrected = from_ledger("06-30", None, correct=(wrong_day, 40.0))
    assert corrected == plain


# --- K27: what else was different ----------------------------------------------------------------


def away_hours(share_of_week: int) -> dict[str, dict[int, counters.Hour]]:
    """The living room ``away`` for ``share_of_week`` days of every week after the change."""
    days = {
        d
        for d in homes.days_from(CHANGE, DAYS)
        if d < END and (d - CHANGE).days % 7 < share_of_week
    }
    schedules = []
    for d in homes.days_from(CHANGE, (END - CHANGE).days):
        schedules.append((d, Schedule(away=d in days)))
    return homes.hours_for(START, MEANS, schedules={LIVING: schedules})


def test_more_days_away_are_a_reservation_and_far_more_no_answer() -> None:
    none = one(home(less={LIVING: 0.4}))
    some = one(home(less={LIVING: 0.4}, hours=away_hours(1)))
    many = one(home(less={LIVING: 0.4}, hours=away_hours(2)))
    assert not none.away_reservation
    assert some.outcome is Outcome.LESS
    assert some.away_reservation
    assert (many.outcome, many.reason) == (Outcome.CANNOT_TELL, Reason.AWAY)
    (room,) = some.conditions
    assert room.away_share_before == 0
    assert room.away_share_after == pytest.approx(1 / 7, abs=0.02)


def test_hours_that_moved_are_named() -> None:
    hours = homes.hours_for(START, MEANS)
    for key, record in hours[LIVING].items():
        later = counters.hour_start(key) >= datetime.combine(CHANGE, time(0), tzinfo=TZ)
        if later and key % 24 < 6:
            record.on = 0.0
            record.reasons = {}
    (room,) = one(home(less={LIVING: 0.4}, hours=hours)).conditions
    assert room.hours_moved
    assert not room.comfort_moved
    assert not room.eco_moved
    assert room.on_hours_before == pytest.approx(24)
    assert room.on_hours_after == pytest.approx(18, abs=0.2)


def test_without_hours_of_the_room_its_conditions_are_unknown_not_zero() -> None:
    hours = {room: records for room, records in HOURS.items() if room != LIVING}
    result = one(home(less={LIVING: 0.4}, hours=hours))
    (room,) = result.conditions
    assert room.on_hours_before is None
    assert room.target_after is None
    assert room.away_share_before is None


def holiday(first: date, days: int, level: float) -> effect.Result:
    """Nothing changes, but for ``days`` days from ``first`` the living room is ``holiday`` and
    its radiators give ``level`` of their heat."""
    schedules = [(first, Schedule(away=True)), (first + timedelta(days=days), Schedule())]
    hours = homes.hours_for(START, MEANS, schedules={LIVING: schedules})
    house = home(hours=hours)
    offset = (first - START).days
    for radiator in ROOMS[LIVING]:
        for index in range(offset, offset + days):
            house.units[radiator][index] *= level
    return one(house)


@pytest.mark.parametrize(
    ("first", "level"),
    [(CHANGE - timedelta(days=30), 0.0), (CHANGE + timedelta(days=15), 0.4)],
    ids=["before", "after"],
)
def test_a_holiday_on_one_side_widens_the_range_past_a_claim(first: date, level: float) -> None:
    result = holiday(first, 14, level)
    assert result.away_reservation
    assert (result.outcome, result.reason) == (Outcome.CANNOT_TELL, Reason.TOO_SMALL)


def test_a_late_winter_against_spring_in_a_well_insulated_home_is_no_saving() -> None:
    """The heat stops at 13 °C outside, the degree-days count from 20 °C: the second temperature
    inside (K22) covers it."""
    start, change = date(2027, 1, 1), date(2027, 3, 1)
    means = [1.0 if day < 59 else 8.0 for day in range(140)]
    house = home(change=change, start=start, means=means, hours=homes.hours_for(start, means))
    for radiators in ROOMS.values():
        for radiator in radiators:
            house.units[radiator] = [max(13.0 - mean, 0.0) for mean in means]
    result = one(house, Change(change, "x", (LIVING,)), today=start + timedelta(days=140))
    assert result.look_days == 56
    assert (result.outcome, result.reason) == (Outcome.CANNOT_TELL, Reason.TOO_SMALL)


def test_a_side_milder_than_the_lower_temperature_inside_is_only_a_wide_range() -> None:
    """Fourteen degrees outside: heating from 20 °C, nothing from 13 °C."""
    means = [5.0 if day < 75 else 14.0 for day in range(DAYS)]
    result = one(home(means=means, hours=homes.hours_for(START, means)))
    assert (result.outcome, result.reason) == (Outcome.CANNOT_TELL, Reason.TOO_SMALL)


# --- K28 and K29: the flat's share and units ------------------------------------------------------


def test_the_flats_share_of_a_saving() -> None:
    result = one(home(homes.config(confirmed=homes.ALL_RADIATORS), less={LIVING: 0.4}))
    assert result.flat_low is not None
    assert result.flat_high is not None
    # One room of five alike saves 40 %: 8 of 100 units of the flat.
    assert result.flat_low <= 8 <= result.flat_high
    assert result.flat_high - result.flat_low <= 8
    unsure = one(home(less={LIVING: 0.4}))
    assert unsure.flat_high is not None
    assert unsure.flat_low is not None
    assert unsure.flat_high - unsure.flat_low >= result.flat_high - result.flat_low


def test_no_share_without_every_factor_or_for_the_whole_flat() -> None:
    result = one(home(homes.config(factors={"kitchen_a": None}), less={LIVING: 0.4}))
    assert result.outcome is Outcome.LESS
    assert result.flat_low is None
    assert result.flat_high is None
    flat = one(home(less=dict.fromkeys(ROOMS, 0.5)), Change(CHANGE, "x"))
    assert flat.outcome is Outcome.LESS
    assert flat.flat_low is None


def test_the_sides_hold_the_allocators_rated_units() -> None:
    house = home(less={LIVING: 0.3})
    result = one(house)
    before = result.before
    assert before is not None
    assert not before.raw
    first = (before.first - START).days
    last = (before.last - START).days
    rated = sum(house.units["living_a"][first:last]) * 1.2
    rated += sum(house.units["living_b"][first:last]) * 0.8
    assert before.units == pytest.approx(rated, abs=3)
