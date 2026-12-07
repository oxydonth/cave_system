"""The learning pre-heat against the simulator's room model: work package 38's acceptance.

Each test runs one home of ``preheat_season.py`` through synthetic January days in steps of one
minute, with pre-heat, with the plain schedule and with comfort forced at the earliest start
allowed, and asserts the criteria of the package's acceptance for it (concept section 5.9). The
figures in the comments are what the runs show.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from datetime import time
from typing import Final
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_heating.preheat import Result, inside, minute_of_day
from tests.cave_heating.preheat_season import (
    FRITZ_ALONE,
    FRITZ_SENSOR,
    HOME_ROOMS,
    SEEDS,
    STUCK_DAYS,
    WINDOW_DAYS,
    Morning,
    Outcome,
    Scenario,
    TestRoom,
    clock_of,
    faulty,
    first_ready,
    fits,
    run,
)

SIX: Final = time(6, 0)
HALF_SEVEN: Final = time(7, 30)
BOILER: Final = 5 * 60  # the simulated boiler's day begins at 05:00
HEAT_HOURS: Final = (5 * 60, 23 * 60)
EARLY, LATE = -45.0, 15.0  # the window a room's warmth must fall in, minutes from comfort start
SENSOR_ROOMS: Final = tuple(room for room in HOME_ROOMS if room.basis.value == "room_sensor")
ZONE: Final = ZoneInfo("Europe/Berlin")  # the minute home's time zone


_RUNS: Final[dict[str, Outcome]] = {}


def outcome(scenario: Scenario) -> Outcome:
    """One run, shared by the tests of a worker that ask for the same scenario (a room's stuck
    mornings are a mapping, so the scenario is told by its ``repr``)."""
    key = repr(scenario)
    if key not in _RUNS:
        _RUNS[key] = run(scenario)
    return _RUNS[key]


def home(
    comfort_start: time,
    seed: int,
    *,
    days: int = 31,
    heat_hours: bool = False,
    rooms: tuple[TestRoom, ...] = HOME_ROOMS,
    mode: str = "preheat",
    outdoor: bool = True,
) -> Outcome:
    return outcome(
        Scenario(
            rooms,
            comfort_start,
            seed,
            days=days,
            heat_hours=HEAT_HOURS if heat_hours else None,
            mode=mode,  # type: ignore[arg-type]
            outdoor=outdoor,
        )
    )


def after_ready(mornings: list[Morning]) -> list[Morning]:
    ready = first_ready(mornings)
    assert ready is not None
    return [morning for morning in mornings if morning.day >= ready]


def within(lates: Iterable[float | None]) -> float:
    """The share of mornings warm within the window."""
    values = list(lates)
    good = [late for late in values if late is not None and EARLY <= late <= LATE]
    return len(good) / len(values) if values else 1.0


def start_minute(morning: Morning) -> float:
    assert morning.start is not None
    return minute_of_day(morning.start, ZONE)


def no_heat_spans(morning: Morning) -> list[tuple[int, int]]:
    spans = []
    for text in morning.no_heat:
        start, end = text.split("-")
        spans.append((_minutes(start), _minutes(end)))
    return spans


def _minutes(text: str) -> int:
    hours, minutes = text.split(":")
    return int(hours) * 60 + int(minutes)


def assert_ready_and_never_doubtful(result: Outcome) -> None:
    """Every room ready from day 8 or 9, and from then never doubtful (P7, P8)."""
    for room in result.scenario.rooms:
        mornings = result.mornings[room.id]
        assert first_ready(mornings) in (8, 9), (room.id, first_ready(mornings))
        for morning in after_ready(mornings):
            assert morning.doubt is None, (room.id, morning.day, morning.doubt)
            assert morning.scatter is not None, (room.id, morning)
            assert morning.scatter < 0.5, (room.id, morning)


def assert_never_later_than_plain(
    result: Outcome, plain: Outcome, *, except_days: Iterable[int] = (), room_id: str = ""
) -> None:
    skipped = set(except_days)
    for room in result.scenario.rooms:
        plain_by_day = {m.day: m for m in plain.mornings[room.id]}
        for morning in after_ready(result.mornings[room.id]):
            if room.id == room_id and morning.day in skipped:
                continue
            other = plain_by_day[morning.day]
            assert morning.late is not None, (room.id, morning.day)
            assert other.late is None or morning.late <= other.late + 1e-9, (
                room.id,
                morning.day,
                morning.late,
                other.late,
            )


# --- 31 days at 07:30 and at 06:00, with heat_hours and without -----------------------------


@pytest.mark.parametrize("heat_hours", [False, True], ids=["learnt", "heat_hours"])
@pytest.mark.parametrize("seed", SEEDS)
def test_a_comfort_start_at_half_past_seven_is_met(seed: int, heat_hours: bool) -> None:
    """Its lead fits within the boiler's day: on at least 90 % of the days after a room is
    ready it is warm no earlier than 45 minutes before and no later than 15 minutes after the
    comfort start (all days, 36 minutes early to 1 minute early)."""
    result = home(HALF_SEVEN, seed, heat_hours=heat_hours)
    plain = home(HALF_SEVEN, seed, heat_hours=heat_hours, mode="plain")
    assert_ready_and_never_doubtful(result)
    for room in HOME_ROOMS:
        mornings = after_ready(result.mornings[room.id])
        assert within(m.late for m in mornings) >= 0.9, (room.id, [m.late for m in mornings])
    assert_never_later_than_plain(result, plain)
    # The FRITZ! room with a room sensor settles 0.2 to 0.3 K below comfort (P4).
    last = result.mornings[FRITZ_SENSOR.id][-1]
    assert 20.7 - 1e-9 <= last.threshold + 0.2 <= 20.8 + 1e-9


@pytest.mark.parametrize("heat_hours", [False, True], ids=["learnt", "heat_hours"])
@pytest.mark.parametrize("seed", SEEDS)
def test_a_comfort_start_at_six_is_met_where_the_warm_up_fits(seed: int, heat_hours: bool) -> None:
    """One hour after the boiler's day begins: a room with at least 10 days whose true warm-up
    fits meets the window on at least 90 % of them; every day it is warm no later than under the
    plain schedule; a day that does not fit starts at 05:00 with heat_hours, and without it no
    earlier than the end of the no-heat times that apply, except a probe or a morning before one
    applies."""
    result = home(SIX, seed, heat_hours=heat_hours)
    plain = home(SIX, seed, heat_hours=heat_hours, mode="plain")
    forced = home(SIX, seed, heat_hours=heat_hours, mode="forced")
    assert_ready_and_never_doubtful(result)
    assert_never_later_than_plain(result, plain)
    for room in HOME_ROOMS:
        mornings = after_ready(result.mornings[room.id])
        fitting = fits(forced.mornings, room.id)
        fit_mornings = [m for m in mornings if m.day in fitting]
        if len(fit_mornings) >= 10:
            assert within(m.late for m in fit_mornings) >= 0.9, room.id
        for morning in mornings:
            if morning.day in fitting:
                continue
            assert morning.start is not None, (room.id, morning.day)
            minute = start_minute(morning)
            if heat_hours:
                assert minute == BOILER, (room.id, morning.day, clock_of(morning.start))
            elif morning.no_heat and not morning.probe:
                for start, end in no_heat_spans(morning):
                    assert not inside(minute, start, end), (room.id, morning.day, morning)
    if not heat_hours:
        return
    # Fits: the FRITZ! thermostat alone 11 to 18 of 23 days, the thermostat fed the room sensor
    # 1 to 4, the FRITZ! thermostat with a room sensor none.
    assert len(fits(forced.mornings, FRITZ_ALONE.id)) >= 10


# --- The boiler's night, learnt: no ratchet over 31 and 75 days (P6) --------------------------


@pytest.mark.parametrize("days", [31, 75])
@pytest.mark.parametrize("seed", SEEDS)
def test_the_boiler_s_night_is_learnt_without_a_ratchet(seed: int, days: int) -> None:
    result = home(SIX, seed, days=days)
    plain = home(SIX, seed, days=days, mode="plain")
    assert_never_later_than_plain(result, plain)
    home_from: int | None = None
    for index, home_time in result.home_times:
        if home_time is not None and home_from is None:
            home_from = index
    assert home_from is not None
    for room in HOME_ROOMS:
        mornings = after_ready(result.mornings[room.id])
        if room in SENSOR_ROOMS:
            # Each room with a room sensor finds its own no-heat time within its first 6
            # mornings after it is ready.
            found = next(m.day for m in result.mornings[room.id] if m.own is not None)
            assert found - mornings[0].day <= 6, (room.id, found, mornings[0].day)
            probes = [m for m in mornings if m.probe]
            assert len(probes) == (1 if days == 31 else 4), (room.id, [p.day for p in probes])
            told = [
                note
                for _day, note in result.notes
                if "give no heat" in note.message and f"{room.id}:" in note.message
            ]
            assert len(told) == 1, (room.id, [note.message for note in told])
        for morning in result.mornings[room.id]:
            if morning.day < home_from:
                continue
            # From the morning a second room has one, the home's applies to all three rooms,
            # the FRITZ! thermostat alone included; its end lies within 5 minutes of 05:00.
            assert morning.no_heat, (room.id, morning.day)
            assert morning.heats_from is not None
            assert BOILER - 5 <= morning.heats_from <= BOILER + 5, (room.id, morning)
        for morning in mornings:
            if morning.day < home_from or morning.start is None or morning.probe:
                continue
            minute = start_minute(morning)
            assert minute >= BOILER - 20, (room.id, morning.day, clock_of(morning.start))
            for start, end in no_heat_spans(morning):
                assert not inside(minute, start, end), (room.id, morning.day)
    if days != 75:
        return
    learnt_31 = home(SIX, seed, days=31)
    with_hours = home(SIX, seed, days=days, heat_hours=True)
    for room in SENSOR_ROOMS:
        rate_31 = learnt_31.mornings[room.id][-1].rate
        rate_75 = result.mornings[room.id][-1].rate
        rate_hours = with_hours.mornings[room.id][-1].rate
        assert rate_31 is not None
        assert rate_75 is not None
        assert rate_hours is not None
        assert abs(rate_75 - rate_31) <= 0.1 * rate_31, (room.id, rate_31, rate_75)
        assert abs(rate_75 - rate_hours) <= 0.15 * rate_hours, (room.id, rate_75, rate_hours)


def test_without_an_outdoor_temperature_it_learns_and_pre_heats_the_same() -> None:
    """P12: the outdoor temperature is recorded and used for nothing."""
    with_outdoor = home(SIX, SEEDS[0])
    without = home(SIX, SEEDS[0], outdoor=False)
    for room in HOME_ROOMS:
        assert [(m.start, m.result, m.rate) for m in with_outdoor.mornings[room.id]] == [
            (m.start, m.result, m.rate) for m in without.mornings[room.id]
        ]
    assert any(
        warmup.outdoor() is not None
        for learner in with_outdoor.preheat.rooms.values()
        for warmup in learner.warmups
    )
    assert all(
        warmup.outdoor() is None
        for learner in without.preheat.rooms.values()
        for warmup in learner.warmups
    )


# --- A window, and a faulty radiator ----------------------------------------------------------


@pytest.mark.parametrize("comfort_start", [HALF_SEVEN, SIX], ids=["07:30", "06:00"])
@pytest.mark.parametrize("seed", SEEDS)
def test_a_window_before_the_comfort_start_is_discarded(seed: int, comfort_start: time) -> None:
    """Three windows in the FRITZ! room with a room sensor: those warm-ups are ``window``, its
    rate moves by at most 0.5 minutes per kelvin, and every other start that is not a probe by
    at most 5 minutes at 07:30 and 10 minutes at 06:00."""
    airy = replace(FRITZ_SENSOR, windows=WINDOW_DAYS)
    rooms = (HOME_ROOMS[0], airy, HOME_ROOMS[2])
    result = home(comfort_start, seed, rooms=rooms)
    calm = home(comfort_start, seed)
    by_day = {m.day: m for m in calm.mornings[FRITZ_SENSOR.id]}
    for morning in result.mornings[FRITZ_SENSOR.id]:
        if morning.day in WINDOW_DAYS:
            assert morning.result == Result.WINDOW, morning
    rate, calm_rate = (r.mornings[FRITZ_SENSOR.id][-1].rate for r in (result, calm))
    assert rate is not None
    assert calm_rate is not None
    assert abs(rate - calm_rate) <= 0.5
    limit = 5 if comfort_start == HALF_SEVEN else 10
    for morning in result.mornings[FRITZ_SENSOR.id]:
        other = by_day[morning.day]
        if morning.day in WINDOW_DAYS or morning.probe or other.probe:
            continue
        if morning.start is None or other.start is None:
            assert morning.start == other.start, morning.day
            continue
        moved = abs((morning.start - other.start).total_seconds()) / 60
        assert moved <= limit, (morning.day, clock_of(morning.start), clock_of(other.start))


@pytest.mark.parametrize("comfort_start", [HALF_SEVEN, SIX], ids=["07:30", "06:00"])
@pytest.mark.parametrize("seed", SEEDS)
def test_one_room_s_stuck_radiator_stops_nothing_in_the_others(
    seed: int, comfort_start: time
) -> None:
    """A fourth room whose radiator gives no heat until 06:40 on two mornings in a row: the
    others' starts move by at most 5 minutes; the faulty room's own time is ended by the other
    rooms' heat arrivals; it is warm later than the plain schedule only on those two mornings."""
    sick = (*HOME_ROOMS, faulty())
    well = (*HOME_ROOMS, faulty(healthy=True))
    result = home(comfort_start, seed, rooms=sick)
    healthy = home(comfort_start, seed, rooms=well)
    plain = home(comfort_start, seed, rooms=sick, mode="plain")
    forced = home(comfort_start, seed, rooms=sick, mode="forced")
    for room in HOME_ROOMS:
        by_day = {m.day: m for m in healthy.mornings[room.id]}
        for morning in result.mornings[room.id]:
            other = by_day[morning.day]
            if morning.start is None or other.start is None:
                assert morning.start == other.start, (room.id, morning.day)
                continue
            moved = abs((morning.start - other.start).total_seconds()) / 60
            assert moved <= 5, (room.id, morning.day, morning.start, other.start)
    assert_never_later_than_plain(result, plain, except_days=STUCK_DAYS, room_id="faulty")
    mornings = {m.day: m for m in result.mornings["faulty"]}
    first, second = STUCK_DAYS
    if comfort_start == SIX:
        # Reaching past the comfort start: nothing changes after the first morning, and after
        # the second the other rooms' heat arrivals end it, so that its earliest useful start
        # stays at 04:55 to 05:10.
        for day in range(second + 1, len(mornings)):
            heats_from = mornings[day].heats_from
            assert heats_from is not None, day
            assert 4 * 60 + 55 <= heats_from <= 5 * 60 + 10, day
        assert mornings[second].own == mornings[first].own
    else:
        own = mornings[second].own
        assert own is not None, "one such morning makes a time ending before the comfort start"
        assert 5 * 60 + 50 <= own[1] <= 6 * 60 + 10, own
        fitting = fits(forced.mornings, "faulty") - set(STUCK_DAYS)
        lates = [m.late for m in after_ready(result.mornings["faulty"]) if m.day in fitting]
        assert all(late is not None and -45 <= late <= 15 for late in lates), lates


def test_the_minute_runs_are_deterministic() -> None:
    """A rerun gives the same mornings: the tests above compare runs with each other."""
    scenario = Scenario(HOME_ROOMS, HALF_SEVEN, SEEDS[0], days=10)
    first, second = run(scenario), run(scenario)
    for room in HOME_ROOMS:
        assert first.mornings[room.id] == second.mornings[room.id]
