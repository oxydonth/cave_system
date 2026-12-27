"""The full target of a warm-up and the correction kept for the next one (concept section 5.13,
work package 108), without Home Assistant: each condition alone, then a simulated room."""

from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta
from typing import Any

import pytest

from custom_components.cave_heating.correction import (
    Correction,
    CorrectionState,
    Hold,
    Turn,
)
from custom_components.cave_heating.full_warmup import PAUSE, TRUST
from tests.cave_heating.warmup_model import (
    DAY,
    EVENING,
    FRITZ,
    IDENTITY,
    MIN,
    MORNING,
    STALE,
    START,
    STEP,
    Model,
    made,
    minutes_to,
    peak,
)

FULL = 3.0  # sensor_correction_max of the rooms below


def update(
    correction: Correction,
    now: datetime,
    temperature: float | None = 19.0,
    *,
    target: float = 21.0,
    warms: bool | None = True,
    reported: datetime | None = None,
    **fields: Any,
) -> float:
    return correction.update(
        now,
        temperature=temperature,
        target=target,
        override_until=fields.pop("override_until", None),
        hold=fields.pop("hold", None),
        limits=FRITZ,
        reported=reported if reported is not None else now,
        warms=warms,
        **fields,
    )


def knowing(most: float = FULL) -> Correction:
    """A new correction that remembers 2 K, which held the room."""
    correction = made(most, True)
    assert correction.full is not None
    correction.full.held = 2.0
    return correction


def begun(now: datetime = START) -> Correction:
    """A correction whose full target runs since ``now``."""
    correction = knowing()
    assert update(correction, now) == FULL
    return correction


# --- When it begins and ends ---------------------------------------------------------------------


def test_a_cold_room_is_sent_the_maximum_at_once_and_shows_it() -> None:
    correction = begun()
    assert correction.shown is CorrectionState.FULL
    assert update(correction, START + MIN, 20.7) == FULL
    # 0.2 K below its target it ends, and the correction, still zero, is sent.
    assert update(correction, START + 2 * MIN, 20.8) == 0.0
    assert correction.shown is CorrectionState.HOLDING


def test_without_the_key_the_correction_takes_its_steps() -> None:
    correction = made(FULL, False)
    assert [update(correction, START + STEP * i) for i in range(4)] == [0.0, 0.5, 1.0, 1.5]
    assert correction.shown is CorrectionState.ACTIVE
    assert "full_warmup" not in correction.to_dict()


@pytest.mark.parametrize(("temperature", "added"), [(20.0, FULL), (20.1, 0.0)])
def test_it_begins_one_kelvin_below_the_target(temperature: float, added: float) -> None:
    assert update(knowing(), START, temperature) == added


def test_it_waits_until_a_correction_has_held_the_room() -> None:
    """Without one the room would fall back by a kelvin afterwards: the first day is as before."""
    new, before = made(FULL, True), made(FULL, False)
    for step, temperature in enumerate([19.0] * 5 + [20.7] * 4):
        now = START + STEP * step
        assert update(new, now, temperature) == update(before, now, temperature)
    assert held(new) is not None
    assert update(new, START + STEP * 12, 19.5) == FULL


def test_never_more_than_the_thermostats_accept() -> None:
    assert update(knowing(6.0), START, 20.0, target=25.0) == 3.0


@pytest.mark.parametrize("warms", [False, None])
def test_only_a_row_that_warms_the_room(warms: bool | None) -> None:
    """Eco, away, holiday and mould (False); an override, a window, the radiators off (None)."""
    assert update(knowing(), START, warms=warms) == 0.0
    correction = begun()
    assert update(correction, START + MIN, warms=warms) == 0.0
    # No pause: back in the row, it goes on.
    assert update(correction, START + 2 * MIN) == FULL


def test_a_changed_target_only_sends_a_new_one() -> None:
    correction = begun()
    assert update(correction, START + MIN, target=22.5) == FULL
    assert update(correction, START + 2 * MIN, target=20.5) == FULL
    assert update(correction, START + 3 * MIN, target=19.0) == 0.0


def test_a_pause_of_an_hour_after_it_ended() -> None:
    correction = begun()
    ended = START + MIN
    assert update(correction, ended, 20.8) == 0.0
    assert update(correction, ended + PAUSE - MIN, 19.9) < FULL
    assert update(correction, ended + PAUSE, 19.9) == FULL


def test_a_room_sensor_without_a_report_for_half_an_hour_ends_it() -> None:
    correction = begun()
    assert correction.next_deadline() == START + STEP
    assert update(correction, START + 29 * MIN, reported=START) == FULL
    # Its own deadline: nothing else need happen for it to end.
    assert correction.next_deadline() == START + TRUST
    assert update(correction, START + TRUST, reported=START) == correction.offset < FULL
    assert update(knowing(), START + TRUST, reported=START) == 0.0
    # A report lets it begin again: nothing had warmed the room.
    assert update(correction, START + TRUST + MIN) == FULL


def test_an_unavailable_room_sensor_keeps_it_for_half_an_hour() -> None:
    correction = begun()
    for minutes, added in ((1, FULL), (29, FULL), (30, 0.0)):
        now = START + minutes * MIN
        sent = update(correction, now, None, reported=START, unavailable=True)
        assert sent == added, minutes
    assert update(knowing(), START, None, unavailable=True) == 0.0


def test_a_falling_room_ends_it_and_pauses() -> None:
    """Half a kelvin within half an hour: a window that no contact reports."""
    correction = begun()
    assert update(correction, START + 10 * MIN, 19.4) == FULL
    assert update(correction, START + 20 * MIN, 19.0) == FULL
    fell = START + 25 * MIN
    assert update(correction, fell, 18.9) < FULL
    assert update(correction, fell + PAUSE - MIN, 18.9) < FULL
    assert update(correction, fell + PAUSE, 18.9) == FULL


def test_a_slow_fall_does_not_end_it_and_a_fall_keeps_one_from_beginning() -> None:
    correction = begun()
    for step in range(1, 9):
        assert update(correction, START + step * 10 * MIN, 19.0 - step * 0.1) == FULL
    falling = knowing()
    update(falling, START, 19.0, warms=False)
    assert update(falling, START + 5 * MIN, 18.5) == 2.0  # what is remembered, not the maximum
    assert update(falling, START + 31 * MIN, 18.5) == FULL


def test_what_a_reported_window_let_out_does_not_count_as_a_fall() -> None:
    correction = begun()
    update(correction, START + MIN, 19.0, warms=None, hold=Hold.RADIATORS_OFF)
    update(correction, START + 9 * MIN, 17.0, warms=None, hold=Hold.RADIATORS_OFF)
    assert update(correction, START + 10 * MIN, 16.9) == FULL


def warming() -> Correction:
    """21 °C and 5 K sent, the room at 20 °C and 2 K learnt."""
    correction = knowing(5.0)
    correction.offset = 2.0
    assert update(correction, START, 20.0) == 5.0
    return correction


def turned(correction: Correction, dial: float, target: float, until: datetime) -> float:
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


def test_a_turn_below_the_room_ends_it_and_the_way_back_is_the_target_of_before() -> None:
    """21 °C and 5 K, the room at 20: 25 °C on the dial are 20 °C, and the display falls to 22.
    Turned up again it is never warmer than before, until the dial is beyond the old figure."""
    until = START + timedelta(hours=2)
    first = warming()
    assert turned(first, 25.0, 21.0, until) == 20.0
    held = update(first, START + MIN, 20.0, target=20.0, warms=None, override_until=until)
    assert held == 2.0
    for dial, wanted in ((22.5, 20.5), (23.0, 21.0), (25.0, 21.0), (26.0, 21.0), (27.5, 22.5)):
        again = copy.deepcopy(first)
        assert turned(again, dial, 20.0, until) == wanted
        shown = update(
            again, START + 2 * MIN, 19.8, target=wanted, warms=None, override_until=until
        )
        assert wanted + shown == dial
    # One turn after the other as well.
    target = 20.0
    for dial, wanted in ((25.0, 21.0), (26.0, 21.0), (28.0, 23.0), (25.0, 20.0), (26.0, 21.0)):
        target = turned(first, dial, target, until)
        assert target == wanted
        update(first, START + 2 * MIN, 20.0, target=target, warms=None, override_until=until)
    # And after a turn up and one down that ends it: up again is never colder.
    assert turned(first, 28.0, 21.0, until) == 23.0
    assert turned(first, 27.0, 23.0, until) == 22.0
    now = START + 3 * MIN
    assert update(first, now, 22.0, target=22.0, warms=None, override_until=until) == 2.0
    assert turned(copy.deepcopy(first), 26.0, 22.0, until) == 22.0
    assert turned(first, 28.0, 22.0, until) == 23.0


def test_what_a_turn_asked_for_beyond_the_range_counts_with_the_target_of_before() -> None:
    """The dial asked for 7 °C of a room that takes 8 °C at least, before a full target began."""
    until = START + timedelta(hours=2)
    correction = warming()
    correction.turn = Turn(until, hidden=1.0)
    turned(correction, 14.0, 8.0, until)
    assert correction.turn.first == (7.0, 6.0)
    assert not correction.turn.down
    # 7.5 °C is more than the 7 °C asked for before, and less than the 8 °C the room took.
    correction.turn = Turn(until, hidden=1.0)
    turned(correction, 13.5, 8.0, until)
    assert not correction.turn.down
    # Then the present target, less what lies beyond the range, is the most a turn up means.
    correction.turn = Turn(until, hidden=1.0, first=(6.0, FULL))
    assert correction.meant(10.0, 0.0, 8.0) == 7.0


def test_a_room_that_got_what_the_dial_asked_for_forgets_the_figure_of_before() -> None:
    until = START + timedelta(hours=2)
    correction = warming()
    turned(correction, 25.0, 21.0, until)
    update(correction, START + MIN, 20.0, target=20.0, warms=None, override_until=until)
    turned(correction, 25.0, 20.0, until)
    now = START + 2 * MIN
    assert update(correction, now, 20.0, warms=None, override_until=until) == 4.0
    now = START + 20 * MIN
    assert update(correction, now, 20.9, warms=None, override_until=until) == 2.0
    assert turned(correction, 25.0, 21.0, until) == 23.0


def test_what_a_full_target_adds_after_a_turn_is_not_taken_for_the_correction() -> None:
    """A turn up while the end of the full target is on its way: the 5 K shown end with the new
    target reached, and what the correction has learnt counts again."""
    until = START + timedelta(hours=2)
    correction = warming()
    assert update(correction, START + MIN, 20.9) == 2.0
    correction.turned(
        until, dial=27.0, meant=22.0, target=22.0, before=21.0, distance=5.0, limits=FRITZ
    )
    now = START + 2 * MIN
    assert update(correction, now, 20.9, target=22.0, warms=None, override_until=until) == 5.0
    now = START + 20 * MIN
    assert update(correction, now, 21.8, target=22.0, warms=None, override_until=until) == 2.0


def test_a_full_target_after_a_turn_adds_no_less_than_the_correction() -> None:
    until = START + timedelta(hours=2)
    correction = warming()
    turned(correction, 24.0, 21.0, until)
    assert correction.full_target
    assert correction.turn is not None
    correction.turn.level = 1.0
    assert correction.applied(19.0, FRITZ) == correction.offset == 2.0


def test_it_stands_still_while_home_assistant_starts() -> None:
    """The room's row may not be the right one yet, and nothing is sent."""
    correction = begun()
    assert update(correction, START + MIN, warms=False, starting=True) == FULL
    assert update(correction, START + 2 * MIN) == FULL
    assert correction.full is not None
    assert not correction.full.lowered


def test_a_clock_set_back_neither_lengthens_the_trust_nor_the_pause() -> None:
    correction = begun()
    back = START - timedelta(hours=5)
    assert update(correction, back, reported=START) == FULL
    assert update(correction, back + TRUST, reported=START) < FULL
    correction = begun()
    update(correction, START + MIN, 20.8)
    assert update(correction, back, 19.0) < FULL
    assert update(correction, back + PAUSE, 19.0) == FULL


# --- The correction that held the room -----------------------------------------------------------


def settled(offset: float = 2.0, *, now: datetime = START) -> Correction:
    """A correction that held the room at its target with ``offset``."""
    correction = made(FULL, True)
    correction.offset = offset
    for step in range(3):
        update(correction, now + STEP * step, 21.0)
    return correction


def held(correction: Correction) -> float | None:
    assert correction.full is not None
    return correction.full.held


def test_what_held_the_room_twice_is_remembered() -> None:
    correction = made(FULL, True)
    correction.offset = 2.0
    update(correction, START, 20.7)
    update(correction, START + STEP, 21.0)
    assert held(correction) is None
    update(correction, START + 2 * STEP, 21.1)
    assert held(correction) == 2.0


@pytest.mark.parametrize(
    ("temperature", "remembered"), [(20.5, True), (20.3, False), (21.5, True), (21.7, False)]
)
def test_only_near_the_target_is_a_room_held(temperature: float, remembered: bool) -> None:
    correction = made(FULL, True)
    correction.offset = 1.0
    for step in range(4):
        update(correction, START + STEP * step, temperature)
    assert (held(correction) is not None) is remembered


@pytest.mark.parametrize(
    ("offset", "readings", "remembered"),
    [
        (FULL, [19.0, 19.0, 19.0], FULL),
        (FULL, [19.8, 19.4, 19.0], None),  # an open window, not a room it holds
        (-FULL, [23.0, 23.0, 23.0], None),
    ],
)
def test_at_its_limit_it_can_do_no_more_for_a_cold_room(
    offset: float, readings: list[float], remembered: float | None
) -> None:
    correction = made(FULL, True)
    correction.offset = offset
    for step, reading in enumerate(readings):
        update(correction, START + STEP * step, reading)
    assert held(correction) == remembered


@pytest.mark.parametrize("warms", [False, None])
def test_only_a_row_that_warms_teaches_it(warms: bool | None) -> None:
    correction = made(FULL, True)
    correction.offset = 2.0
    for step in range(4):
        update(correction, START + STEP * step, 21.0, warms=warms)
    assert held(correction) is None


def lowered(correction: Correction, *, setback: bool = False) -> datetime:
    """A night at 17 °C in a room too warm for it: the correction goes down below zero."""
    now = START + timedelta(hours=12)
    for step in range(9):
        update(correction, now + STEP * step, 18.5, target=17.0, warms=False, setback=setback)
    assert correction.offset < 0
    return now + STEP * 9


def test_a_warm_up_after_eco_begins_with_it() -> None:
    correction = settled()
    now = lowered(correction)
    assert update(correction, now, 20.5) == 2.0


def test_it_is_only_taken_up_if_it_is_higher() -> None:
    correction = settled(1.0)
    now = START + timedelta(hours=12)
    for step in range(5):
        update(correction, now + STEP * step, 15.0, target=17.0, warms=False)
    assert correction.offset > 1.0
    kept = correction.offset
    update(correction, now + STEP * 5, 20.5)
    assert correction.offset == kept


@pytest.mark.parametrize("began", [False, True])
def test_a_room_sensor_that_comes_back_brings_it_back(began: bool) -> None:
    """Gone for more than half an hour, across the start of comfort or within it: the correction
    dropped to zero, and what held the room is taken up again with the first new reading."""
    correction = settled()
    now = START + 3 * STEP
    update(correction, now, 21.0, warms=began)
    for minute in range(1, 100):
        added = update(correction, now + minute * MIN, None, reported=now, unavailable=True)
    assert added == 0.0
    assert update(correction, now + 100 * MIN, 20.5) == 2.0
    # The full target itself, for a room that has cooled, ends in it too.
    correction = settled()
    for minutes in (0, 100):
        update(correction, now + minutes * MIN, None, unavailable=True, warms=began)
    assert update(correction, now + STALE, 19.5) == FULL
    assert update(correction, now + STALE + MIN, 20.8) == 2.0


def test_nothing_is_learnt_while_the_full_target_warms_the_room() -> None:
    """The correction moves freely near the target then, but it is not what holds the room."""
    correction = begun()
    for step in range(1, 5):
        assert update(correction, START + STEP * step, 20.6) == FULL
    assert correction.offset > 0.0
    assert held(correction) == 2.0


def test_a_smaller_maximum_bounds_it_after_a_long_stop_too() -> None:
    stored = json.loads(json.dumps(settled().to_dict()))
    later = START + 2 * STEP + STALE + MIN
    again = made(1.0, True)
    again.restore(stored, later, STALE)
    assert update(again, later, 20.5) == 1.0
    assert again.offset == 1.0


def test_a_long_stop_of_the_server_brings_it_back() -> None:
    """The correction in the state file is too old by then, what held the room is not."""
    correction = settled()
    stored = json.loads(json.dumps(correction.to_dict()))
    later = START + 2 * STEP + STALE + MIN
    again = made(FULL, True)
    again.restore(stored, later, STALE)
    assert again.offset == 0.0
    assert update(again, later, 20.5) == 2.0


def test_an_override_does_not_take_it_up_and_does_not_lose_it() -> None:
    correction = settled()
    now = lowered(correction)
    assert update(correction, now, 20.5, warms=None) < 0
    assert update(correction, now + MIN, 20.5) == 2.0


@pytest.mark.parametrize("warms", [True, False, None])
def test_after_away_everything_takes_the_value_from_before_as_without_the_key(
    warms: bool | None,
) -> None:
    """Also eco and an override, as work package 106 has it."""
    correction = settled()
    now = lowered(correction, setback=True)
    assert correction.before_setback == 2.0
    assert update(correction, now, 20.5, warms=warms) == 2.0


def test_another_sensor_or_thermostat_forgets_it() -> None:
    correction = settled()
    correction.set_full_warmup(True, IDENTITY)
    assert held(correction) == 2.0
    correction.set_full_warmup(True, (IDENTITY[0], "climate.other"))
    assert held(correction) is None
    stored = json.loads(json.dumps(settled().to_dict()))
    for identity, remembered in ((IDENTITY, 2.0), (("sensor.other", IDENTITY[1]), None)):
        restored = Correction(FULL, STEP)
        restored.set_full_warmup(True, identity)
        restored.restore(stored, START + 3 * STEP, STALE)
        assert held(restored) == remembered


def test_a_smaller_maximum_bounds_it() -> None:
    correction = settled()
    correction.bound(1.5)
    assert held(correction) == 1.5


# --- The state file ------------------------------------------------------------------------------


def restarted(correction: Correction, now: datetime) -> Correction:
    restored = made(FULL, True)
    restored.restore(json.loads(json.dumps(correction.to_dict())), now, STALE)
    return restored


def test_a_restart_goes_on_until_the_last_report_is_half_an_hour_old() -> None:
    correction = begun()
    now = START + STEP
    update(correction, now)
    # The stored correction is its own, not the full target that is sent.
    assert correction.to_dict()["offset"] == 0.5
    restored = restarted(correction, now + MIN)
    for minutes, added in ((1, FULL), (29, FULL), (30, 0.5)):
        moment = now + minutes * MIN
        sent = update(restored, moment, None, reported=None, unavailable=True)
        assert sent == added, minutes


def test_one_that_has_just_begun_outlives_a_restart_too() -> None:
    """Before the correction's first step."""
    stored = json.loads(json.dumps(begun().to_dict()))
    again = made(FULL, True)
    now = START + 5 * MIN
    again.restore(stored, now, STALE)
    assert update(again, now, None, unavailable=True) == FULL


def test_after_a_restart_a_fall_counts_from_the_first_new_reading() -> None:
    correction = begun()
    update(correction, START + MIN, 19.4)
    restored = restarted(correction, START + 2 * MIN)
    assert update(restored, START + 2 * MIN, 18.8) == FULL
    assert update(restored, START + 3 * MIN, 18.3) < FULL


def test_the_pause_and_the_lower_row_outlive_a_restart() -> None:
    correction = settled()
    now = lowered(correction)
    restored = restarted(correction, now)
    assert update(restored, now, 20.5) == 2.0
    assert update(restored, now + 31 * MIN, 20.0) == FULL
    ended = now + 32 * MIN
    assert update(restored, ended, 20.8) == 2.5
    again = restarted(restored, ended + MIN)
    assert update(again, ended + PAUSE - MIN, 20.0) < FULL
    assert update(again, ended + PAUSE, 20.0) == FULL


def test_times_ahead_of_the_clock_do_not_count() -> None:
    ahead = (START + timedelta(days=2)).isoformat()
    stored = begun().to_dict()
    stored["full_warmup"] |= {"full_report": ahead, "paused_until": ahead}
    restored = made(FULL, True)
    restored.restore(stored, START, STALE)
    assert update(restored, START) < FULL
    assert update(restored, START + PAUSE) == FULL


@pytest.mark.parametrize(
    "part", [None, "x", {}, {"held": "much", "lowered": 1, "full_report": 3, "paused_until": "x"}]
)
def test_a_file_of_an_older_release_or_a_broken_one_remembers_nothing(part: Any) -> None:
    stored = {"offset": 1.0, "checked": START.isoformat()}
    restored = made(FULL, True)
    restored.restore(stored if part is None else stored | {"full_warmup": part}, START, STALE)
    assert restored.offset == 1.0
    assert held(restored) is None
    assert update(restored, START, None, unavailable=True, reported=None) == 1.0


def test_a_room_that_turns_the_key_off_goes_on_with_its_correction() -> None:
    correction = begun()
    correction.set_full_warmup(False, IDENTITY)
    assert update(correction, START + MIN) == 0.0
    assert "full_warmup" not in correction.to_dict()


def test_the_state_file_is_not_rewritten_at_each_report() -> None:
    correction = begun()
    written = set()
    for minute in range(60):
        update(correction, START + minute * MIN)
        written.add(json.dumps(correction.to_dict()))
    assert len(written) == 4  # once a step of the correction


# --- A simulated room ----------------------------------------------------------------------------

ROOMS: dict[str, dict[str, float]] = {
    "2 K": {"bias": 2.0, "heat": 1.5},
    "4 K": {"bias": 4.0, "heat": 1.5},
    "7 K": {"bias": 7.0, "heat": 1.5},
    "2 K, strong": {"bias": 2.0},
    "4 K, strong": {"bias": 4.0},
    "7 K, strong": {"bias": 7.0},
    "2 K, slow valve": {"bias": 2.0, "heat": 1.5, "band": 6.0},
    "7 K, slow valve": {"bias": 7.0, "heat": 1.5, "band": 3.0},
}
NEVER = 10_000


def morning(full: bool, **room: float) -> tuple[Model, list[Any]]:
    """The fourth day of a room, from 6 to 22 o'clock, after nights of eco."""
    model = Model(full=full, **room)
    model.run(3 * DAY + MORNING)
    return model, model.run(EVENING - MORNING)


@pytest.mark.parametrize("name", ROOMS)
@pytest.mark.parametrize("most", [3.0, 5.0])
def test_no_ordinary_morning_is_slower_or_warmer_than_without_the_key(
    name: str, most: float
) -> None:
    """Judged at 0.2 K below the target, as the pre-heat judges a warm-up (P4). It rises at most
    0.5 K above its target, or as far as without the key."""
    _, before = morning(False, **ROOMS[name], most=most)
    _, now = morning(True, **ROOMS[name], most=most)
    for below in (0.5, 0.2):
        assert (minutes_to(now, below) or NEVER) <= (minutes_to(before, below) or NEVER)
    assert peak(now) <= max(peak(before), 0.5) + 0.05


def test_a_strong_radiator_that_reads_high_is_warm_an_hour_and_a_half_earlier() -> None:
    """7 K beside the radiator, ``sensor_correction_max`` 5. From then on the room stays within
    0.5 K. The thermostat gets at most four commands from 6 to 22 o'clock, the one at 6 included:
    the full target, what follows it, and two steps; without the key more than ten."""
    steps, before = morning(False, **ROOMS["7 K, strong"])
    model, now = morning(True, **ROOMS["7 K, strong"])
    slow, fast = minutes_to(before, 0.5), minutes_to(now, 0.5)
    assert slow is not None
    assert fast is not None
    assert slow - fast >= 90
    assert all(abs(minute.room - 22.0) <= 0.5 for minute in now[fast:])
    begins = 3 * DAY + MORNING
    assert len([m for m, _ in model.commands if m >= begins]) <= 4
    assert len([m for m, _ in steps.commands if m >= begins]) > 10


def test_the_memory_is_needed_too(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without it the room falls back after the full target, by more than 0.5 K of its target in
    the hours after."""
    _, with_memory = morning(True, **ROOMS["4 K"])
    monkeypatch.setattr(
        "custom_components.cave_heating.full_warmup.FullWarmup.begin_with",
        lambda _self, offset, _warms: offset,
    )
    _, without = morning(True, **ROOMS["4 K"])

    def fallen(day: list[Any]) -> float:
        warm = minutes_to(day, 0.3)
        assert warm is not None
        return 22.0 - min(minute.room for minute in day[warm : warm + 240])

    assert fallen(with_memory) + 0.1 < fallen(without)


@pytest.mark.parametrize("name", ROOMS)
def test_the_first_day_is_no_slower_than_without_the_key(name: str) -> None:
    """Switched on in the evening: the next morning nothing is remembered yet."""
    first = []
    for full in (False, True):
        model = Model(full=full, **ROOMS[name])
        model.run(MORNING)
        first.append(model.run(EVENING - MORNING))
    before, now = first
    for below in (0.5, 0.2):
        assert (minutes_to(now, below) or NEVER) <= (minutes_to(before, below) or NEVER)
    assert peak(now) <= max(peak(before), 0.5) + 0.05


@pytest.mark.parametrize("name", ROOMS)
def test_a_long_absence_is_followed_by_no_slower_and_no_warmer_return(name: str) -> None:
    returns = []
    for full in (False, True):
        model = Model(full=full, **{"heat": 2.0, **ROOMS[name]})
        model.run(3 * DAY)
        model.outdoors = 12.0
        model.run(6 * DAY + 10 * 60, away=16.0)
        returns.append(model.run(12 * 60 - 1))
    before, now = returns
    for below in (0.5, 0.2):
        assert (minutes_to(now, below) or NEVER) <= (minutes_to(before, below) or NEVER)
    assert peak(now) <= max(peak(before), 0.5) + 0.05
    assert now[-1].room >= before[-1].room - 0.2


def stopped(model: Model, hours: int = 24) -> float:
    """The room's highest temperature after the server stops now for good."""
    alone = copy.deepcopy(model)
    highest = alone.room
    for _ in range(hours * 60):
        alone.physics()
        alone.minute += 1
        highest = max(highest, alone.room)
    return highest


@pytest.mark.parametrize("outdoors", [4.0, 12.0])
@pytest.mark.parametrize(("comfort", "most"), [(22.0, 5.0), (22.0, 3.0), (18.0, 3.0)])
def test_a_server_that_stops_at_any_minute_leaves_at_most_the_rooms_maximum(
    comfort: float, most: float, outdoors: float
) -> None:
    """The last target stays at the thermostat, which regulates by itself: at most
    ``sensor_correction_max`` above the room's target, and so is the room, also on a mild day
    beside a radiator that hardly misleads the thermostat."""
    model = Model(
        held=2.0,
        bias=2.0,
        room=comfort - 4,
        comfort=comfort,
        eco=comfort - 4,
        most=most,
        outdoors=outdoors,
    )
    model.run(MORNING)
    full = 0
    for _ in range(EVENING - MORNING):
        if model.run(1)[0].full:
            full += 1
            assert model.sent <= comfort + most
            assert stopped(model) <= comfort + most
    assert full > 60


@pytest.mark.parametrize("bias", [2.0, 7.0])
def test_a_frozen_sensor_leaves_the_room_no_warmer_than_without_the_key(bias: float) -> None:
    """It goes on reporting one cold reading. The correction climbs to its maximum by itself."""
    peaks = []
    for full in (False, True):
        model = Model(full=full, held=2.0, bias=bias)
        model.run(MORNING + 20)
        model.run(6 * 60, reading=18.6)
        peaks.append(peak(model.run(9 * 60, reading=18.6)))
        assert max(sent for _, sent in model.commands) == 27.0
    assert peaks[1] <= peaks[0] + 0.05


def test_a_sensor_that_reads_low_leaves_the_room_no_warmer_than_without_the_key() -> None:
    peaks = []
    for full in (False, True):
        model = Model(full=full, held=2.0, bias=2.0)
        model.run(MORNING)
        model.run(6 * 60, reads_low=3.0)
        peaks.append(peak(model.run(9 * 60, reads_low=3.0)))
    assert peaks[1] <= peaks[0] + 0.05


def test_a_silent_sensor_ends_it_within_half_an_hour() -> None:
    model = Model(held=2.0)
    assert model.run(MORNING + 20)[-1].full
    day = model.run(60, silent=True)
    assert [minute.full for minute in day] == [True] * 29 + [False] * 31


def test_a_sensor_gone_as_comfort_begins_leaves_no_fall_back() -> None:
    """From 5:00 to 6:40: the full target runs when it is back, and ends in the correction that
    held the room, not in one of zero."""
    model = Model(**ROOMS["7 K, strong"])
    model.run(3 * DAY + MORNING - 60)
    for _ in range(100):
        target, warms = model.row()
        added = model.correction.update(
            model.now,
            temperature=None,
            target=target,
            override_until=None,
            hold=None,
            limits=FRITZ,
            unavailable=True,
            warms=warms,
        )
        if target + added != model.sent:
            model.sent = target + added
            model.queue.append((model.minute + 4, model.sent))
        model.physics()
        model.minute += 1
    day = model.run(860)
    warm = minutes_to(day, 0.2)
    assert warm is not None
    assert min(minute.room for minute in day[warm:]) >= 22.0 - 0.5


def test_a_window_without_a_contact_ends_it() -> None:
    model = Model(held=2.0)
    assert model.run(MORNING + 60)[-1].full
    airing = model.run(20, window=True)
    assert airing[0].full
    assert not airing[-1].full
    # The pause after it: also with the window closed again.
    assert not any(minute.full for minute in model.run(35))


def test_a_restart_at_any_tenth_minute_sends_nothing() -> None:
    model = Model(held=2.0)
    model.run(MORNING + 1)
    restarts = 0
    while model.run(1)[0].full:
        if model.minute % 10 == 0:
            commands = len(model.commands)
            again = copy.deepcopy(model)
            again.restart()
            again.run(1)
            assert len(again.commands) == commands or not again.correction.full_target
            restarts += again.correction.full_target
    assert restarts > 10


# What the correction of the release before this package sent in the week below ("minute:target"),
# recorded from its code.
WEEK = (
    "0:18.5 195:19 240:19.5 360:23 375:23.5 435:24 465:24.5 510:25 570:25.5 600:26 780:25.5 "
    "840:25 900:24.5 990:24 1320:20.5 1455:20 1485:19.5 1515:19 1590:18.5 1740:19 1785:19.5 "
    "1800:23 1815:23.5 1905:24 1935:24.5 1980:25 2010:25.5 2070:26 2085:26.5 2205:26 "
    "2235:25.5 2280:25 2310:24.5 2370:24 2760:20.5 2865:20 2910:19.5 2970:19 3015:18.5 "
    "3165:19 3210:19.5 3240:23 3255:23.5 3345:24 3375:24.5 3420:25 3450:25.5 3480:26 "
    "3495:26.5 3510:27 3840:26.5 3870:20.5 4065:20 4095:19.5 4155:19 4200:18.5 4275:18 "
    "4350:17.5 4455:17 4590:16.5 4800:16 5310:26.5 5325:27 5640:23.5 5670:23 5715:22.5 "
    "5805:22 5835:21.5 5989:18.5 6120:22 6145:22.5 6160:23 6190:23.5 6220:24 6250:24.5 "
    "6280:25 6325:25.5 6355:26 6400:26.5 6490:26 6535:25.5 6595:25 6625:24.5 6715:24 "
    "7080:20.5 7240:20 7285:19.5 7330:19 7390:18.5 7525:19 7560:22.5 7630:23 7690:23.5 "
    "7720:24 7765:24.5 7780:25 7825:25.5 7855:26 7885:26.5 7990:26 8065:25.5 8095:25 "
    "8155:24.5 8215:24 8520:20.5 8665:20 8695:19.5 8725:19 8785:18.5 8935:19 8980:19.5 "
    "9000:23 9100:23.5 9130:24 9160:24.5 9205:25 9235:25.5 9265:26 9325:26.5 9415:26 "
    "9475:25.5 9535:25 9565:24.5 9655:24 9960:20.5 "
)


def test_a_week_without_the_key_sends_exactly_what_the_release_before_sent() -> None:
    """Nights of eco, an airing nobody reports, a restart, a day away, a silent sensor."""
    model = Model(full=False)
    model.run(2 * DAY + 600)
    model.run(90, window=True)
    model.run(300)
    model.restart()
    model.run(DAY, away=16.0)
    model.run(500)
    model.run(200, silent=True)
    model.run(7 * DAY - model.minute)
    assert " ".join(f"{minute}:{target:g}" for minute, target in model.commands) == WEEK.strip()
