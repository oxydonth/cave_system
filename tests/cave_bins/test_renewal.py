"""When the city is asked and what becomes of its calendar (rules T8, T9 and T11), without
Home Assistant and without a network."""

from __future__ import annotations

import random
from collections import Counter
from datetime import date, datetime, timedelta
from itertools import pairwise

import pytest

from custom_components.cave_bins import renewal as r
from custom_components.cave_bins.form import REFUSED, UNREACHABLE
from custom_components.cave_bins.ics import Calendar
from custom_components.cave_bins.schema import load_text

from .calendars import CONFIG

CONF = load_text(CONFIG)
TODAY = date(2030, 3, 1)


def day(offset: int) -> date:
    return TODAY + timedelta(days=offset)


def calendar(**bins: list[int]) -> Calendar:
    dates = {name: tuple(day(offset) for offset in offsets) for name, offsets in bins.items()}
    first = min(days[0] for days in dates.values())
    return Calendar(dates, (), first)


STORED = {"paper": (day(10), day(100)), "organic": (day(5), day(90)), "residual": (day(7), day(95))}
HELD = r.State(dates=STORED, minute=r.EARLIEST)


@pytest.mark.parametrize(("end", "taken"), [(92, False), (93, True), (100, True), (130, True)])
def test_a_calendar_may_end_at_most_a_week_earlier(end: int, taken: bool) -> None:
    new = calendar(paper=[11, end], organic=[5, 90], residual=[7, 95])
    state = r.take_form(HELD, CONF, new, TODAY)
    assert (state.problem is None) == taken
    assert (state.dates["paper"] == (day(11), day(end))) == taken
    assert (state.fetched == TODAY) == taken
    assert state.dates == STORED or taken


def test_a_seasonal_bin_and_a_bin_whose_dates_are_past_may_end_earlier() -> None:
    held = r.State(dates=STORED | {"garden": (day(150),), "paper": (day(-3),)})
    new = calendar(paper=[11], organic=[90], residual=[95], garden=[20])
    assert r.take_form(held, CONF, new, TODAY).problem is None


def test_after_a_new_mark_the_first_calendar_is_not_compared_and_the_next_is() -> None:
    moved = r.notice_mark(HELD, "a mark")
    assert (moved.compare, moved.pending) == (False, True)
    assert r.notice_mark(moved, "a mark") == moved
    assert r.notice_mark(HELD, None) == HELD
    short = calendar(paper=[11], organic=[5], residual=[7])
    taken = r.take_form(moved, CONF, short, TODAY)
    assert (taken.problem, taken.dates["paper"], taken.compare) == (None, (day(11),), True)
    again = r.take_form(taken, CONF, calendar(paper=[2], organic=[5], residual=[7]), TODAY)
    assert again.problem == r.ENDS_EARLIER


def test_a_hand_calendar_is_judged_once_and_always_compared() -> None:
    old = {"paper": (day(10), day(60)), "organic": (day(90),), "residual": (day(95),)}
    state = r.take_hand(r.notice_mark(HELD, "m"), CONF, old, TODAY)
    # Compared, also after a new mark.
    assert (state.problem, state.dates) == (r.ENDS_EARLIER, STORED)
    # The same content is not judged again, so it never replaces what came later.
    newer = r.take_form(state, CONF, calendar(paper=[40], organic=[41], residual=[42]), TODAY)
    assert r.take_hand(newer, CONF, old, TODAY) == newer
    fine = old | {"paper": (day(12), day(100))}
    taken = r.take_hand(state, CONF, fine, TODAY)
    assert (taken.problem, taken.dates["paper"]) == (None, (day(10), day(12), day(100)))
    assert r.take_hand(HELD, CONF, {}, TODAY) == HELD


def test_new_unknown_entries_are_to_be_named_once() -> None:
    def with_unknown(*offsets: int) -> Calendar:
        found = calendar(paper=[11, 100], organic=[90], residual=[95])
        return Calendar(found.dates, tuple(day(o) for o in offsets), found.first)

    first = r.take_form(HELD, CONF, with_unknown(-2, 20, 30), TODAY)
    assert first.unknown == first.to_name == (day(20), day(30))
    named = r.replace(first, to_name=())
    same = r.take_form(named, CONF, with_unknown(20, 30), TODAY)
    assert same.to_name == ()
    # A second entry on a day that has one is new; one that is gone is no longer to be named.
    more = r.take_form(named, CONF, with_unknown(20, 20, 30), TODAY)
    assert more.to_name == (day(20),)
    assert r.take_form(more, CONF, with_unknown(30), TODAY).to_name == ()


def test_the_state_is_stored_and_read_back() -> None:
    state = r.started(
        r.take_form(HELD, CONF, calendar(paper=[100], organic=[90], residual=[95]), TODAY),
        TODAY,
        r.FORCED,
    )
    assert r.from_data(r.to_data(state)) == state
    assert r.from_data(None).dates == {}
    for broken in (5, {}, r.to_data(state) | {"dates": []}, r.to_data(state) | {"wait": "x"}):
        with pytest.raises((TypeError, KeyError, ValueError, AttributeError)):
            r.from_data(broken)


def test_without_form_only_the_limits_stay() -> None:
    state = r.replace(HELD, hand="h", mark="m", tried=(TODAY,), blocked=day(3), unknown=(day(3),))
    kept = state.limits()
    assert (kept.tried, kept.blocked) == ((TODAY,), day(3))
    assert (kept.dates, kept.hand, kept.mark, kept.unknown) == ({}, None, None, ())


class Run:
    """The city asked over many days: every minute it is asked whether to try."""

    def __init__(self, outcome, days_left=lambda today: 100, *, seed: int = 1) -> None:
        self.random = random.Random(seed)
        self.state = r.State()
        self.outcome = outcome
        self.days_left = days_left
        self.tries: list[tuple[date, str]] = []

    def day(self, today: date, *, restart_in_try: bool = False, hours=range(24)) -> None:
        for hour in hours:
            for minute in range(60):
                now = datetime(today.year, today.month, today.day, hour, minute)
                self.state, why = r.try_due(self.state, now, self.days_left(today))
                if why is None:
                    continue
                self.tries.append((today, why))
                self.state = r.started(self.state, today, why)
                # What is stored before the try is what a restart finds.
                self.state = r.from_data(r.to_data(self.state))
                if restart_in_try:
                    continue
                word = self.outcome(today)
                if word is None:
                    self.state = r.readable(self.state, today)
                else:
                    self.state = r.failed(self.state, today, word)

    def run(self, days: int, start: date = TODAY, **kwargs: object) -> None:
        for offset in range(days):
            self.day(start + timedelta(days=offset), **kwargs)  # type: ignore[arg-type]

    def gaps(self) -> list[int]:
        return [(b - a).days for (a, _), (b, _) in pairwise(self.tries)]


def ok(_today: date) -> None:
    return None


def test_above_14_days_about_one_try_a_month() -> None:
    run = Run(ok)
    run.run(400)
    assert 11 <= len(run.tries) <= 17
    assert all(25 <= gap <= 35 for gap in run.gaps())


def test_at_14_days_and_below_one_try_a_day_also_while_the_calendar_is_the_old_one() -> None:
    run = Run(ok, lambda today: 14)
    run.run(60)
    assert run.gaps() == [1] * 59


def test_after_a_failure_a_week_above_14_days() -> None:
    run = Run(lambda today: UNREACHABLE)
    run.run(100)
    assert set(run.gaps()) == {7}


def test_below_14_days_one_a_week_after_14_failures() -> None:
    run = Run(lambda today: UNREACHABLE, lambda today: 3)
    run.run(80)
    assert run.gaps()[:13] == [1] * 13
    assert set(run.gaps()[13:]) == {7}
    run.outcome = ok
    run.run(30, start=day(80))
    assert run.gaps()[-20:] == [1] * 20


def test_a_refusal_stops_for_a_week_also_for_a_new_mark() -> None:
    run = Run(lambda today: REFUSED, lambda today: 0)
    run.day(TODAY)
    for offset in range(1, 7):
        run.state = r.notice_mark(run.state, f"mark {offset}")
        run.day(day(offset))
    assert run.tries == [(TODAY, r.REGULAR)]
    run.day(day(7))
    assert run.tries[-1] == (day(7), r.FORCED)


def test_a_new_mark_tries_at_once_at_most_three_a_day() -> None:
    run = Run(ok)
    for change in range(6):
        run.state = r.notice_mark(run.state, f"mark {change}")
        run.day(TODAY, hours=[3])
    assert [why for _, why in run.tries] == [r.FORCED] * 3
    run.day(day(1), hours=[3])
    assert run.tries[-1] == (day(1), r.FORCED)
    assert len(run.tries) == 4
    run.day(day(2))
    assert len(run.tries) == 4


def test_the_try_is_between_9_and_17() -> None:
    for seed in range(20):
        run = Run(ok, seed=seed)
        run.state = r.State(tried=(day(-40),), minute=r.minute_of_day())
        run.day(TODAY, hours=[*range(9), *range(17, 24)])
        assert run.tries == []
        run.day(day(1))
        assert len(run.tries) == 1
    assert {r.minute_of_day() // 60 for _ in range(2000)} == set(range(9, 17))


@pytest.mark.parametrize("seed", range(5))
def test_400_days_with_failures_restarts_and_a_jumping_clock(seed: int) -> None:
    chance = random.Random(seed)
    words = [None, None, None, UNREACHABLE, REFUSED]
    left = lambda today: (today.toordinal() // 40 % 3) * 20  # noqa: E731
    run = Run(lambda today: chance.choice(words), left, seed=seed)
    today, visited = TODAY, 0
    while visited < 400:
        run.day(today, restart_in_try=chance.random() < 0.1)
        jump = chance.random()
        if jump < 0.05:
            today -= timedelta(days=chance.randrange(1, 5))
        elif jump < 0.07:
            run.day(today + timedelta(days=365))
            run.day(today)
        else:
            today += timedelta(days=1)
        visited += 1
    per_day = Counter(tried for tried, why in run.tries if why == r.REGULAR)
    assert max(per_day.values()) == 1
    assert 20 < len(run.tries) < 300


def test_a_block_set_by_a_wrong_clock_lasts_a_week() -> None:
    state = r.failed(r.State(minute=r.EARLIEST), day(365), REFUSED)
    state, why = r.try_due(state, datetime(2030, 3, 1, 12), 0)
    assert why is None
    assert state.blocked == day(7)
