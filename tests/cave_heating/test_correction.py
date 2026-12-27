"""The room-sensor correction of concept section 5.13, without Home Assistant: its steps, its
bounds, what holds it, what drops it, and what the state file keeps of it."""

from __future__ import annotations

import copy
import json
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest

from custom_components.cave_heating import correction as correction_module
from custom_components.cave_heating.correction import (
    Correction,
    CorrectionState,
    Hold,
    Turn,
)
from custom_components.cave_heating.limits import Limits

TRANSLATIONS = Path(correction_module.__file__).parent / "translations"
START = datetime(2027, 1, 4, 10, 0, tzinfo=UTC)
STEP = timedelta(minutes=15)
MIN = timedelta(minutes=1)
FRITZ = Limits(8.0, 28.0, 0.5)


def _correction(max_offset: float = 3.0) -> Correction:
    return Correction(max_offset, STEP)


def _run(
    correction: Correction,
    readings: Sequence[float | None],
    *,
    target: float = 21.0,
    hold: Hold | None = None,
    limits: Limits = FRITZ,
    start: datetime = START,
    override_until: datetime | None = None,
    setback: bool | None = False,
    closed: bool = False,
) -> list[float]:
    """One update per interval with each reading; what each returned."""
    added = []
    for index, reading in enumerate(readings):
        added.append(
            correction.update(
                start + STEP * index,
                temperature=reading,
                target=target,
                override_until=override_until,
                hold=hold,
                limits=limits,
                setback=setback,
                closed=closed,
            )
        )
    return added


def test_a_cold_room_raises_the_target_sent_at_most_half_a_kelvin_a_step() -> None:
    correction = _correction()
    # The first reading is the start: nothing moves until an interval has passed.
    added = _run(correction, [19.0] * 6)
    assert added == [0.0, 0.5, 1.0, 1.5, 2.0, 2.5]
    assert correction.state is CorrectionState.ACTIVE
    assert correction.holding is None


def test_a_small_error_moves_by_half_of_it_and_the_sent_target_keeps_the_step() -> None:
    correction = _correction()
    added = _run(correction, [20.6] * 4)
    # 0.2 K a step: 0.2, 0.4 (rounded 0.5), 0.6 (0.5).
    assert [round(value, 2) for value in added] == [0.0, 0.0, 0.5, 0.5]
    assert correction.offset == pytest.approx(0.6)


def test_a_warm_room_lowers_it() -> None:
    added = _run(_correction(), [22.0] * 3)
    assert added == [0.0, -0.5, -1.0]


def test_within_the_dead_band_nothing_moves() -> None:
    correction = _correction()
    added = _run(correction, [20.8] * 5 + [21.2] * 5)
    assert added == [0.0] * 10
    assert correction.offset == 0.0
    assert correction.state is CorrectionState.ACTIVE


def test_the_size_is_bounded_both_ways() -> None:
    correction = _correction(max_offset=1.5)
    assert _run(correction, [15.0] * 10)[-1] == 1.5
    assert correction.offset == 1.5
    assert correction.holding is Hold.LIMIT
    correction = _correction(max_offset=1.5)
    assert _run(correction, [27.0] * 10)[-1] == -1.5


def test_the_rate_is_bounded() -> None:
    correction = _correction()
    added = _run(correction, [10.0] * 4)
    steps = [later - earlier for earlier, later in pairwise(added)]
    assert steps == [0.5] * 3


def test_it_never_winds_up_beyond_what_the_thermostats_accept() -> None:
    """At 27 °C with a maximum of 28 the valve can do no more than 28: the correction stops at
    +1 and is not pulled back either."""
    correction = _correction()
    added = _run(correction, [20.0] * 8, target=27.0)
    assert added[-1] == 1.0
    assert correction.offset == 1.0
    assert correction.holding is Hold.LIMIT
    # A target the correction had gone beyond keeps it: it is only sent within the range.
    correction = _correction()
    _run(correction, [19.0] * 5)
    assert correction.offset == 2.0
    assert correction.applied(27.0, FRITZ) == 1.0
    assert correction.applied(21.0, FRITZ) == 2.0


@pytest.mark.parametrize("hold", sorted(set(Hold) - {Hold.LIMIT, Hold.STARTING, Hold.CLOSED}))
def test_a_hold_keeps_it_as_it_is(hold: Hold) -> None:
    correction = _correction()
    _run(correction, [19.0] * 3)
    kept = correction.offset
    added = _run(correction, [18.0] * 4, hold=hold, start=START + STEP * 3)
    assert added == [1.0] * 4
    assert correction.offset == kept
    assert correction.state is CorrectionState.HOLDING
    assert correction.holding is hold


def test_a_changed_target_holds_it_for_one_step() -> None:
    correction = _correction()
    _run(correction, [17.5] * 2, target=17.5)
    assert correction.offset == 0.0
    # Comfort begins: the first step sees the new target and waits.
    _run(correction, [17.0], target=21.0, start=START + STEP * 2)
    assert correction.holding is Hold.TARGET_CHANGED
    assert correction.offset == 0.0
    _run(correction, [17.1], target=21.0, start=START + STEP * 3)
    assert correction.offset == 0.5


def test_a_room_on_its_way_holds_it() -> None:
    """A room that warms faster than 0.5 K an hour towards its target is on its way."""
    correction = _correction()
    _run(correction, [18.0, 18.2, 18.4], target=21.0)
    assert correction.holding is Hold.ON_ITS_WAY
    assert correction.offset == 0.0
    # Slower than that: it moves.
    _run(correction, [18.5], start=START + STEP * 3)
    assert correction.offset == 0.5
    # A warm room that cools towards its target, the same.
    correction = _correction()
    _run(correction, [23.0, 22.8, 22.6], target=21.0)
    assert correction.holding is Hold.ON_ITS_WAY
    assert correction.offset == 0.0


def test_no_fresh_reading_drops_it_at_once_and_it_starts_again_from_zero() -> None:
    correction = _correction()
    _run(correction, [19.0] * 5)
    assert correction.offset == 2.0
    gone = correction.update(
        START + STEP * 5,
        temperature=None,
        target=21.0,
        override_until=None,
        hold=None,
        limits=FRITZ,
    )
    assert gone == 0.0
    assert correction.offset == 0.0
    assert correction.state is CorrectionState.NO_SENSOR
    assert correction.next_deadline() is None
    added = _run(correction, [19.0] * 2, start=START + STEP * 6)
    assert added == [0.0, 0.5]


def _turn(correction: Correction, dial: float, until: datetime, *, target: float = 21.0) -> float:
    """The dial turned to ``dial`` in a room wanted at ``target``: the room's new target."""
    distance = correction.applied(target, FRITZ) + correction.hidden
    meant = correction.meant(dial, distance, target)
    wanted = FRITZ.fit(meant)
    correction.turned(
        until,
        dial=dial,
        meant=meant,
        target=wanted,
        before=target,
        distance=distance,
        limits=FRITZ,
    )
    return wanted


def test_a_turn_holds_back_the_correction_and_gives_it_back_first() -> None:
    """All the way down the display shows the room's 8 °C, and the 2 K are not lost: back up,
    or once its override has ended, they count again."""
    until = START + timedelta(hours=6)
    correction = _correction()
    _run(correction, [19.0] * 5)
    assert _turn(correction, 8.0, until) == 8.0
    assert _run(correction, [19.0], target=8.0, start=START + STEP * 5, override_until=until) == [
        0.0
    ]
    assert (correction.offset, correction.hidden) == (2.0, 2.0)
    back = copy.deepcopy(correction)
    assert _turn(back, 23.0, until, target=8.0) == 21.0
    assert _run(back, [19.0], start=START + STEP * 6, override_until=until) == [2.0]
    assert _run(correction, [19.0], start=START + STEP * 6) == [2.0]
    assert correction.turn is None


def test_what_is_held_back_moves_by_the_usual_steps() -> None:
    until = START + timedelta(hours=6)
    correction = _correction()
    _run(correction, [19.0] * 5)
    assert _turn(correction, 9.0, until) == 8.0
    # The room much too warm with a valve that is open: the correction itself goes down.
    assert _run(
        correction, [19.0] * 4, target=8.0, start=START + STEP * 5, override_until=until
    ) == [1.0, 0.5, 0.0, 0.0]
    assert (correction.offset, correction.hidden) == (1.0, 1.0)
    # And much too cold: what is held back comes first, then the correction.
    assert _run(
        correction, [6.0] * 6, target=8.0, start=START + STEP * 9, override_until=until
    ) == [0.5, 1.0, 1.5, 2.0, 2.5, 3.0]
    assert correction.offset == 3.0


def test_a_room_sensor_lost_drops_what_is_held_back_too() -> None:
    until = START + timedelta(hours=6)
    correction = _correction()
    _run(correction, [19.0] * 5)
    _turn(correction, 8.0, until)
    assert _run(correction, [None], target=8.0, start=START + STEP * 5, override_until=until) == [
        0.0
    ]
    assert _turn(correction, 23.0, until, target=8.0) == 21.0
    assert _run(correction, [19.0] * 3, start=START + STEP * 6, override_until=until) == [
        0.0,
        0.5,
        1.0,
    ]


def test_nothing_is_held_back_of_a_correction_that_begins_anew() -> None:
    """27 °C and 2 K show 28 °C, of which 1 K counts; turned to 27 °C, 1 K is held back. A sensor
    that comes back meanwhile finds a correction of zero, and not one below it."""
    until = START + timedelta(hours=6)
    correction = _correction()
    _run(correction, [19.0] * 5)
    assert correction.applied(27.0, FRITZ) == 1.0
    assert _turn(correction, 27.0, until, target=27.0) == 26.0
    kept = {"target": 26.0, "override_until": until}
    # As after a restart that comes too late to go on with it.
    restored = _correction()
    restored.restore(correction.to_dict(), START + timedelta(hours=5), timedelta(hours=3))
    assert restored.turn is not None
    assert (restored.offset, restored.turn.back) == (0.0, 0.0)
    assert _run(correction, [25.0, None, 25.0], start=START + STEP * 5, **kept)[1:] == [0.0, 0.0]


def test_the_state_file_keeps_it_across_a_restart() -> None:
    correction = _correction()
    _run(correction, [19.0] * 5)
    stored = correction.to_dict()
    assert stored == {
        "offset": 2.0,
        "checked": (START + STEP * 4).isoformat(),
        "before_setback": None,
    }
    restored = _correction()
    later = START + STEP * 4 + timedelta(minutes=5)
    restored.restore(stored, later, timedelta(hours=3))
    # Applied at once, also before the room sensor has reported again.
    first = restored.update(
        later, temperature=None, target=21.0, override_until=None, hold=None, limits=FRITZ
    )
    assert first == 2.0
    assert restored.state is CorrectionState.HOLDING
    assert restored.holding is Hold.STARTING
    assert restored.next_deadline() == START + STEP * 4 + timedelta(hours=3)
    # With a reading it goes on from there.
    added = _run(restored, [19.0] * 2, start=later)
    assert added == [2.0, 2.5]


def test_a_kept_one_without_a_reading_is_dropped_when_it_turns_stale() -> None:
    restored = _correction()
    restored.restore({"offset": 2.0, "checked": START.isoformat()}, START, timedelta(hours=3))
    late = START + timedelta(hours=3)
    assert (
        restored.update(
            late, temperature=None, target=21.0, override_until=None, hold=None, limits=FRITZ
        )
        == 0.0
    )
    assert restored.state is CorrectionState.NO_SENSOR


@pytest.mark.parametrize(
    "stored",
    [
        {"offset": 2.0, "checked": (START - timedelta(hours=4)).isoformat()},
        {"offset": 2.0, "checked": None},
        {"offset": "2", "checked": START.isoformat()},
        {"offset": True, "checked": START.isoformat()},
        {"offset": 2.0, "checked": "yesterday"},
        {"offset": 2.0, "checked": "2027-01-04T10:00:00"},
        {"offset": 2.0, "checked": (START + timedelta(hours=1)).isoformat()},
        "nothing",
        None,
    ],
)
def test_what_cannot_be_used_from_the_file_starts_from_zero(stored: Any) -> None:
    restored = _correction()
    restored.restore(stored, START, timedelta(hours=3))
    assert restored.offset == 0.0
    assert restored.keep_until is None


def test_the_file_keeps_a_size_within_the_bound() -> None:
    restored = _correction(max_offset=1.0)
    restored.restore({"offset": -2.5, "checked": START.isoformat()}, START, timedelta(hours=3))
    assert restored.offset == -1.0


def test_a_file_of_a_release_that_gave_way_to_the_dial_is_read() -> None:
    """Its ``hand_until`` is ignored: the correction, then zero, goes on from there."""
    until = START + timedelta(hours=2)
    restored = _correction()
    stored = {"offset": 0.0, "hand_until": until.isoformat(), "checked": None}
    restored.restore(stored, START, timedelta(hours=3))
    added = _run(restored, [19.0] * 2, target=26.0, override_until=until)
    assert added == [0.0, 0.5]


def test_the_file_keeps_a_turn() -> None:
    correction = _correction()
    _run(correction, [19.0] * 5)
    until = START + timedelta(hours=6)
    _turn(correction, 10.0, until)
    now = START + STEP * 4
    restored = _correction()
    restored.restore(json.loads(json.dumps(correction.to_dict())), now, timedelta(hours=3))
    assert restored.turn == correction.turn
    assert restored.turn is not None
    assert _turn(restored, 23.0, until, target=8.0) == 21.0


@pytest.mark.parametrize(
    "stored",
    ["x", {}, {"until": "soon"}, {"until": None, "hidden": 3.0}],
)
def test_a_turn_that_cannot_be_read_is_none(stored: Any) -> None:
    restored = _correction()
    kept = {"offset": 2.0, "checked": START.isoformat(), "turn": stored}
    restored.restore(kept, START, timedelta(hours=3))
    assert (restored.turn, restored.offset) == (None, 2.0)


def test_a_turn_with_figures_that_cannot_be_read_counts_without_them() -> None:
    until = START + timedelta(hours=1)
    turn = {
        "until": until.isoformat(),
        "hidden": "3",
        "level": [],
        "first": [21, "x"],
    }
    restored = _correction()
    kept = {"offset": 2.0, "checked": START.isoformat(), "turn": turn}
    restored.restore(kept, START, timedelta(hours=3))
    assert restored.turn == Turn(until)


@pytest.mark.parametrize(("later", "follows"), [(timedelta(0), True), (STEP, False)])
def test_a_turn_follows_its_override_cut_at_the_restore(later: timedelta, follows: bool) -> None:
    """Issue #188 and the review of #190: an override stored by a clock three days ahead is cut
    to end six hours from now; what the turn left goes on until its new end (concept section
    5.13), and only with that override."""
    stored, cut = START + timedelta(days=3), START + timedelta(hours=6)
    restored = _correction()
    turn = {"until": stored.isoformat(), "hidden": 2.0, "back": 2.0, "level": None, "first": None}
    kept = {"offset": 2.0, "turn": turn, "checked": START.isoformat()}
    restored.restore(kept, START, timedelta(hours=3))
    restored.follow_cut(stored + later, cut)
    [added] = _run(restored, [19.0], target=8.0, start=START + MIN, override_until=cut)
    assert (added, restored.hidden) == ((0.0, 2.0) if follows else (2.0, 0.0))


def test_the_file_is_not_rewritten_at_every_step() -> None:
    """At rest, ``checked`` is renewed once an hour; a move renews it at once."""
    correction = _correction()
    _run(correction, [21.0] * 3)
    first = correction.to_dict()
    _run(correction, [21.0] * 2, start=START + STEP * 3)
    assert correction.to_dict() == first
    _run(correction, [21.0] * 2, start=START + STEP * 5)
    assert correction.to_dict() != first


def test_a_coarser_step_and_a_target_at_the_minimum() -> None:
    whole = Limits(5.0, 30.0, 1.0)
    correction = _correction()
    added = _run(correction, [19.0] * 4, limits=whole)
    # 0.5 rounds away from zero to 1; 1.0 and 1.5 (rounded 2) follow.
    assert added == [0.0, 1.0, 1.0, 2.0]
    correction = _correction()
    added = _run(correction, [10.0] * 3, target=8.0)
    assert added == [0.0, 0.0, 0.0]
    assert correction.holding is Hold.LIMIT


def test_a_warm_room_whose_valves_are_shut_holds_it() -> None:
    """After a change to a lower target the room is too warm while the thermostats read above
    their target: their valves are shut, and a lower target would wind the correction down for
    nothing. Once a thermostat heats again (reads below), it moves."""
    correction = _correction()
    _run(correction, [19.0] * 5)
    assert correction.offset == 2.0
    for index, reading in enumerate([20.9, 20.85, 20.8, 20.75]):
        correction.update(
            START + STEP * (5 + index),
            temperature=reading,
            target=17.5,
            override_until=None,
            hold=None,
            limits=FRITZ,
            closed=True,
        )
    assert correction.holding is Hold.CLOSED
    assert correction.offset == 2.0
    correction.update(
        START + STEP * 9,
        temperature=20.75,
        target=17.5,
        override_until=None,
        hold=None,
        limits=FRITZ,
        closed=False,
    )
    assert correction.offset == 1.5


def test_on_its_way_means_towards_the_target_only() -> None:
    """A cold room that cools fast, or a warm one that warms fast, is not on its way: it moves."""
    correction = _correction()
    _run(correction, [19.6, 19.4, 19.2])
    assert correction.holding is None
    assert correction.offset == 1.0
    correction = _correction()
    _run(correction, [22.4, 22.6, 22.8])
    assert correction.holding is None
    assert correction.offset == -1.0


def test_what_is_sent_never_exceeds_the_maximum() -> None:
    """A maximum between two steps of the thermostats is not rounded beyond: 0.75 on a 0.5 K
    step sends at most 0.5, 2.5 on a 1 K step at most 2, either way."""
    correction = _correction(max_offset=0.75)
    added = _run(correction, [17.0] * 4)
    assert correction.offset == 0.75
    assert added[-1] == 0.5
    correction = _correction(max_offset=0.75)
    added = _run(correction, [25.0] * 4)
    assert added[-1] == -0.5
    whole = Limits(5.0, 30.0, 1.0)
    correction = _correction(max_offset=2.5)
    added = _run(correction, [17.0] * 7, limits=whole)
    assert correction.offset == 2.5
    assert added[-1] == 2.0
    correction = _correction(max_offset=2.5)
    added = _run(correction, [25.0] * 7, limits=whole)
    assert added[-1] == -2.0


def test_a_clock_set_back_does_not_stop_it_for_hours() -> None:
    correction = _correction()
    _run(correction, [19.0] * 2)
    assert correction.offset == 0.5
    back = START - timedelta(hours=2)
    _run(correction, [19.0] * 3, start=back)
    assert correction.due == back + STEP * 3
    assert correction.offset == 1.5


def test_a_room_sensor_quiet_for_two_intervals_holds_it() -> None:
    """Its reading may be frozen: the correction holds while it stays fresh."""
    correction = _correction()
    _run(correction, [19.0] * 3)
    assert correction.offset == 1.0

    def update(index: int, reported: datetime) -> None:
        correction.update(
            START + STEP * index,
            temperature=19.0,
            target=21.0,
            override_until=None,
            hold=None,
            limits=FRITZ,
            reported=reported,
        )

    # Reported two intervals ago: it moves; longer ago: it holds.
    update(3, START + STEP)
    assert correction.offset == 1.5
    update(4, START + STEP * 2 - timedelta(seconds=1))
    assert correction.holding is Hold.QUIET
    assert correction.state is CorrectionState.HOLDING
    assert correction.offset == 1.5
    update(5, START + STEP * 5)
    assert correction.holding is None
    assert correction.offset == 2.0


def _gone(correction: Correction, now: datetime, *, unavailable: bool) -> float:
    return correction.update(
        now,
        temperature=None,
        target=21.0,
        override_until=None,
        hold=None,
        limits=FRITZ,
        unavailable=unavailable,
    )


def test_an_unavailable_room_sensor_keeps_it_for_half_an_hour() -> None:
    correction = _correction()
    _run(correction, [19.0] * 3)
    last = START + STEP * 2
    # Unavailable: kept, not moved, until 30 minutes after it last reported.
    assert _gone(correction, last + timedelta(minutes=1), unavailable=True) == 1.0
    assert correction.holding is Hold.QUIET
    assert correction.next_deadline() == last + timedelta(minutes=30)
    assert _gone(correction, last + timedelta(minutes=29), unavailable=True) == 1.0
    assert correction.offset == 1.0
    assert _gone(correction, last + timedelta(minutes=30), unavailable=True) == 0.0
    assert correction.state is CorrectionState.NO_SENSOR
    assert correction.offset == 0.0


def test_a_room_sensor_back_within_the_grace_goes_on() -> None:
    correction = _correction()
    _run(correction, [19.0] * 3)
    last = START + STEP * 2
    _gone(correction, last + timedelta(minutes=10), unavailable=True)
    added = _run(correction, [19.0], start=last + timedelta(minutes=20))
    assert added == [1.5]
    assert correction.state is CorrectionState.ACTIVE
    assert correction.next_deadline() == last + timedelta(minutes=35)


def test_a_stale_room_sensor_has_no_grace() -> None:
    correction = _correction()
    _run(correction, [19.0] * 3)
    assert _gone(correction, START + STEP * 2 + timedelta(minutes=1), unavailable=False) == 0.0
    assert correction.state is CorrectionState.NO_SENSOR


def _reported(correction: Correction, now: datetime, reported: datetime) -> None:
    """An update with a fresh reading of 19 °C that the room sensor reported at ``reported``."""
    correction.update(
        now,
        temperature=19.0,
        target=21.0,
        override_until=None,
        hold=None,
        limits=FRITZ,
        reported=reported,
    )


def test_the_grace_counts_from_the_room_sensors_last_report() -> None:
    """Not from the last update with a fresh reading: a room sensor that last reported ten
    minutes before that update keeps it for twenty minutes after it."""
    correction = _correction()
    _run(correction, [19.0] * 3)
    now = START + STEP * 3
    reported = now - timedelta(minutes=10)
    _reported(correction, now, reported)
    assert correction.offset == 1.5
    assert _gone(correction, now + timedelta(minutes=1), unavailable=True) == 1.5
    assert correction.next_deadline() == reported + timedelta(minutes=30)
    assert _gone(correction, reported + timedelta(minutes=30), unavailable=True) == 0.0
    assert correction.state is CorrectionState.NO_SENSOR


def test_a_room_sensor_silent_for_long_and_then_unavailable_drops_it_at_once() -> None:
    """Silent for 2 h 50 min, its reading still fresh, it holds the correction; unavailable
    then, its grace has long run out."""
    correction = _correction()
    _run(correction, [19.0] * 3)
    reported = START + STEP * 2
    now = reported + timedelta(hours=2, minutes=50)
    _reported(correction, now, reported)
    assert correction.holding is Hold.QUIET
    assert correction.offset == 1.0
    assert _gone(correction, now + timedelta(minutes=1), unavailable=True) == 0.0
    assert correction.state is CorrectionState.NO_SENSOR


def test_a_clock_set_back_during_the_grace_does_not_keep_it_for_hours() -> None:
    correction = _correction()
    _run(correction, [19.0] * 3)
    last = START + STEP * 2
    assert _gone(correction, last + timedelta(minutes=2), unavailable=True) == 1.0
    back = last + timedelta(minutes=2) - timedelta(hours=6, minutes=30)
    assert _gone(correction, back, unavailable=True) == 1.0
    assert correction.next_deadline() == back + timedelta(minutes=30)
    assert _gone(correction, back + timedelta(minutes=30), unavailable=True) == 0.0
    assert correction.state is CorrectionState.NO_SENSOR


def test_a_clock_set_back_after_a_restart_keeps_it_no_longer_than_sensor_stale() -> None:
    restored = _correction()
    stale = timedelta(hours=3)
    restored.restore({"offset": 2.0, "checked": START.isoformat()}, START, stale)
    back = START - timedelta(hours=6)
    assert _gone(restored, back, unavailable=True) == 2.0
    assert restored.next_deadline() == back + stale
    assert _gone(restored, back + stale, unavailable=True) == 0.0
    assert restored.state is CorrectionState.NO_SENSOR


def test_a_maximum_below_the_thermostats_step_sends_nothing() -> None:
    """0.5 K on thermostats that take whole degrees: it reaches the maximum and holds there."""
    whole = Limits(5.0, 30.0, 1.0)
    correction = _correction(max_offset=0.5)
    added = _run(correction, [19.0] * 4, limits=whole)
    assert added == [0.0] * 4
    assert correction.offset == 0.5
    assert correction.state is CorrectionState.HOLDING
    assert correction.holding is Hold.LIMIT


@pytest.mark.parametrize("language", ["en", "de"])
def test_every_state_has_a_name(language: str) -> None:
    translations = json.loads((TRANSLATIONS / f"{language}.json").read_text(encoding="utf-8"))
    attributes = translations["entity"]["climate"]["room"]["state_attributes"]
    names = attributes["sensor_correction_state"]["state"]
    assert set(names) == {state.value for state in CorrectionState}


# --- Away and on holiday ----------------------------------------------------------------------


def _learnt() -> Correction:
    """A correction of 2 K, learnt at comfort."""
    correction = _correction()
    _run(correction, [19.0] * 5)
    assert correction.offset == 2.0
    return correction


def test_a_setback_lets_it_shrink_and_its_end_takes_it_up_again_at_once() -> None:
    correction = _learnt()
    away = START + STEP * 5
    # The valves are shut at first: nothing to gain. Then they would open in a room too warm.
    added = _run(correction, [20.0] * 3, target=16.0, start=away, setback=True, closed=True)
    assert added == [2.0] * 3
    added = _run(correction, [19.9] * 5, target=16.0, start=away + STEP * 3, setback=True)
    assert added == [1.5, 1.0, 0.5, 0.0, -0.5]
    # A room below its lower target gets more again.
    added = _run(correction, [15.0] * 2, target=16.0, start=away + STEP * 8, setback=True)
    assert added == [0.0, 0.5]
    # Home, between two steps: no waiting for the next one.
    now = away + STEP * 9 + timedelta(minutes=1)
    assert _run(correction, [15.0], start=now) == [2.0]
    assert correction.before_setback is None


def test_radiators_off_neither_end_nor_begin_a_setback() -> None:
    hold = Hold.RADIATORS_OFF
    correction = _learnt()
    _run(correction, [20.8], start=START + STEP * 5, setback=None, hold=hold)
    assert correction.before_setback is None
    _run(correction, [19.0] * 4, target=16.0, start=START + STEP * 6, setback=True)
    shrunk = correction.offset
    assert shrunk < 2.0
    _run(correction, [16.0], target=16.0, start=START + STEP * 10, setback=None, hold=hold)
    assert (correction.offset, correction.before_setback) == (shrunk, 2.0)
    assert _run(correction, [16.0], start=START + STEP * 11) == [2.0]


def test_the_state_file_keeps_what_was_before_a_setback() -> None:
    correction = _learnt()
    _run(correction, [19.0] * 4, target=16.0, start=START + STEP * 5, setback=True)
    stored = json.loads(json.dumps(correction.to_dict()))
    assert stored["before_setback"] == 2.0
    now = START + STEP * 9
    # Still away after the restart: it goes on, and remembers the same.
    restored = _correction()
    restored.restore(stored, now, timedelta(hours=3))
    _run(restored, [19.0], target=16.0, start=now, setback=True)
    assert (restored.offset, restored.before_setback) == (correction.offset, 2.0)
    # Back home meanwhile: taken up again, also before the room sensor has reported.
    restored = _correction(max_offset=1.5)
    restored.restore(stored, now, timedelta(hours=3))
    first = restored.update(
        now, temperature=None, target=21.0, override_until=None, hold=None, limits=FRITZ
    )
    assert first == restored.offset == 1.5  # within the bound of now


@pytest.mark.parametrize("before", ["2", True, None, float("nan"), float("inf")])
def test_a_file_without_a_usable_one_from_before_goes_on_with_what_it_has(before: Any) -> None:
    """Also the file of a release that did not know it, left while away."""
    stored = {"offset": 1.0, "checked": START.isoformat()}
    for data in (stored, stored | {"before_setback": before}):
        restored = _correction()
        restored.restore(data, START, timedelta(hours=3))
        assert (restored.offset, restored.before_setback) == (1.0, None)


def test_a_stale_sensor_during_a_setback_forgets_both() -> None:
    correction = _learnt()
    _run(correction, [19.0] * 2, target=16.0, start=START + STEP * 5, setback=True)
    correction.update(
        START + STEP * 7,
        temperature=None,
        target=16.0,
        override_until=None,
        hold=None,
        limits=FRITZ,
        setback=True,
    )
    assert correction.before_setback is None
    assert _run(correction, [20.9], start=START + STEP * 9) == [0.0]


def test_a_turn_during_a_setback_leaves_the_display_and_the_correction_of_before() -> None:
    until = START + timedelta(hours=9)
    correction = _learnt()
    kept = correction.offset
    _run(correction, [19.0] * 4, target=16.0, start=START + STEP * 5, setback=True)
    shown = correction.applied(16.0, FRITZ)
    assert shown < kept
    assert _turn(correction, 16.0 + shown + 4.0, until, target=16.0) == 20.0
    [added] = _run(correction, [18.0], target=20.0, start=START + STEP * 9, override_until=until)
    assert added == shown
    assert _run(correction, [20.9], start=START + STEP * 10) == [kept]
