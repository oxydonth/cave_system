"""Unit tests of logic.py: the decision table of concept section 5.3 and the input rules of 5.4.

No Home Assistant here: every function takes the time as an argument, and the tests move it.
"""

from __future__ import annotations

import ast
import itertools
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Final

import pytest

from custom_components.cave_heating import logic
from custom_components.cave_heating.logic import (
    RESTORED_TOLERANCE,
    AwayTracker,
    Boost,
    Contact,
    HolidayTarget,
    HomeMode,
    Override,
    Presence,
    PresenceReadings,
    Preset,
    Reason,
    RoomMode,
    RoomState,
    ScheduleTracker,
    WindowPause,
    contact_of,
    decide,
    hand_from_dict,
    hand_to_dict,
    is_away,
    presence_of,
    restored_end,
    restored_moment,
    restored_start,
    room_temperature,
    schedule_on,
    sensor_fresh,
    someone_home,
)

T0 = datetime(2026, 11, 16, 8, 0, tzinfo=UTC)
MIN = timedelta(minutes=1)
HOUR = timedelta(hours=1)
OVERRIDE_MAX = timedelta(hours=6)
COMFORT, ECO, AWAY, BOOST_T = 21.0, 17.5, 16.0, 25.0


def test_module_imports_nothing_from_home_assistant() -> None:
    """The decision logic is a pure module (the review checks this)."""
    for name in ("logic.py", "driver.py", "schema.py"):
        source = Path(logic.__file__).with_name(name).read_text()
        imported = [
            node.module or ""
            for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.ImportFrom)
        ] + [
            alias.name
            for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.Import)
            for alias in node.names
        ]
        assert not [module for module in imported if module.startswith("homeassistant")], name


def _room(hand: Boost | Override | None = None, mode: RoomMode = RoomMode.HEAT) -> RoomState:
    return RoomState(comfort=COMFORT, eco=ECO, mode=mode, hand=hand)


def _decide(
    *,
    home_mode: HomeMode = HomeMode.AUTO,
    room: RoomState | None = None,
    window: bool = False,
    away: bool = False,
    schedule: bool = True,
    preheat: bool = False,
    holiday: HolidayTarget | None = None,
    mould_floor: float | None = None,
) -> logic.Decision:
    return decide(
        home_mode=home_mode,
        room=room or _room(),
        window_paused=window,
        away=is_away(home_mode, not away),
        schedule_is_on=schedule,
        away_temperature=AWAY,
        preheat=preheat,
        holiday=holiday,
        mould_floor=mould_floor,
    )


# --- Section 5.3: the decision table, row by row ---------------------------------------------


def test_row_1_home_mode_off_is_summer() -> None:
    """Row 1 wins over everything below it, including a boost and an open window."""
    decision = _decide(
        home_mode=HomeMode.OFF,
        room=_room(Boost(BOOST_T, T0 + MIN), mode=RoomMode.OFF),
        window=True,
    )
    assert (decision.heating, decision.reason) == (False, Reason.SUMMER)


def test_row_2_room_off() -> None:
    """Row 2: the room switched off, over a window pause and a boost."""
    decision = _decide(room=_room(Boost(BOOST_T, T0 + MIN), mode=RoomMode.OFF), window=True)
    assert (decision.heating, decision.reason) == (False, Reason.ROOM_OFF)


def test_row_3_window_pause() -> None:
    """Row 3: radiators off with the reason window, also during a boost."""
    decision = _decide(room=_room(Boost(BOOST_T, T0 + MIN)), window=True)
    assert (decision.heating, decision.reason) == (False, Reason.WINDOW)


def test_row_4_boost_and_override() -> None:
    """Row 4: the boost temperature, or the chosen temperature."""
    boost = _decide(room=_room(Boost(BOOST_T, T0 + MIN)), away=True, schedule=False)
    assert (boost.heating, boost.target, boost.preset, boost.reason) == (
        True,
        BOOST_T,
        Preset.BOOST,
        Reason.BOOST,
    )
    override = _decide(room=_room(Override(T0 + MIN, target=23.0)), away=True)
    assert (override.target, override.preset, override.reason) == (
        23.0,
        Preset.NONE,
        Reason.OVERRIDE,
    )


def test_row_4_override_by_preset_follows_that_preset() -> None:
    """A preset chosen by hand is an override at that preset's temperature."""
    room = _room(Override(T0 + MIN, preset=Preset.ECO))
    decision = _decide(room=room)
    assert (decision.target, decision.preset, decision.reason) == (ECO, Preset.ECO, Reason.OVERRIDE)
    room.eco = 18.0
    assert _decide(room=room).target == 18.0
    away_override = _decide(room=_room(Override(T0 + MIN, preset=Preset.AWAY)))
    assert (away_override.target, away_override.reason) == (AWAY, Reason.OVERRIDE)


def test_row_4_later_hand_action_replaces_the_earlier_one() -> None:
    """If both a boost and an override were set, the later one wins."""
    room = _room()
    room.start_boost(T0, timedelta(minutes=30), BOOST_T)
    room.set_override(T0 + MIN, timedelta(hours=6), away=False, target=22.0)
    assert _decide(room=room).reason is Reason.OVERRIDE
    room.start_boost(T0 + 2 * MIN, timedelta(minutes=30), BOOST_T)
    assert _decide(room=room).reason is Reason.BOOST


@pytest.mark.parametrize("cause", ["home_mode", "presence"])
def test_row_5_away(cause: str) -> None:
    """Row 5: home mode away, or presence reporting nobody home: the away temperature."""
    decision = _decide(home_mode=HomeMode.AWAY) if cause == "home_mode" else _decide(away=True)
    assert (decision.heating, decision.target, decision.preset, decision.reason) == (
        True,
        AWAY,
        Preset.AWAY,
        Reason.AWAY,
    )


def test_row_6_schedule_on_or_no_schedule_is_comfort() -> None:
    """Row 6: a schedule that is on, or no schedule at all (schedule_is_on is True then)."""
    decision = _decide(schedule=True)
    assert (decision.target, decision.preset, decision.reason) == (
        COMFORT,
        Preset.COMFORT,
        Reason.COMFORT,
    )


def test_row_7_schedule_off_is_eco() -> None:
    """Row 7: the schedule is off."""
    decision = _decide(schedule=False)
    assert (decision.target, decision.preset, decision.reason) == (ECO, Preset.ECO, Reason.ECO)


HANDS = {
    "none": None,
    "boost": Boost(BOOST_T, T0 + MIN),
    "override": Override(T0 + MIN, target=23.0),
    "cool override": Override(T0 + MIN, target=17.0),
}


# Rows 4b and 4c: a holiday colder than away, and its warm-up.
HOLIDAYS: Final = (None, HolidayTarget(12.0), HolidayTarget(None))
# Row 4a: a temperature above eco and below comfort.
FLOOR: Final = 19.0


@pytest.mark.parametrize(
    ("preheat", "holiday", "mould"), [*itertools.product([False, True], HOLIDAYS, [False, True])]
)
@pytest.mark.parametrize(
    ("home_mode", "room_mode", "window", "hand", "away", "schedule"),
    list(
        itertools.product(
            list(HomeMode), list(RoomMode), [False, True], list(HANDS), [False, True], [False, True]
        )
    ),
)
def test_first_matching_row_wins_in_every_combination(
    home_mode: HomeMode,
    room_mode: RoomMode,
    window: bool,
    hand: str,
    away: bool,
    schedule: bool,
    preheat: bool,
    holiday: HolidayTarget | None,
    mould: bool,
) -> None:
    """Every combination of the table's conditions, against the table as the concept writes it.

    The target and preset always show the outcome of rows 4 to 8, also while the radiators are
    off, so the room returns to it when the pause ends.
    """
    decision = _decide(
        home_mode=home_mode,
        room=_room(HANDS[hand], mode=room_mode),
        window=window,
        away=away,
        schedule=schedule,
        preheat=preheat,
        holiday=holiday,
        mould_floor=FLOOR if mould else None,
    )
    if hand == "boost":
        expected_target, expected_reason, preset = BOOST_T, Reason.BOOST, Preset.BOOST
    elif hand == "override":
        expected_target, expected_reason, preset = 23.0, Reason.OVERRIDE, Preset.NONE
    elif hand == "cool override":
        expected_target, expected_reason, preset = 17.0, Reason.OVERRIDE, Preset.NONE
    elif holiday is HOLIDAYS[1]:
        expected_target, expected_reason, preset = 12.0, Reason.HOLIDAY, Preset.AWAY
    elif holiday is HOLIDAYS[2]:
        expected_target, expected_reason, preset = COMFORT, Reason.WARMUP, Preset.COMFORT
    elif home_mode is HomeMode.AWAY or away:
        expected_target, expected_reason, preset = AWAY, Reason.AWAY, Preset.AWAY
    elif preheat:
        expected_target, expected_reason, preset = COMFORT, Reason.PREHEAT, Preset.COMFORT
    elif schedule:
        expected_target, expected_reason, preset = COMFORT, Reason.COMFORT, Preset.COMFORT
    else:
        expected_target, expected_reason, preset = ECO, Reason.ECO, Preset.ECO
    if mould and hand == "none" and expected_target < FLOOR:
        expected_target, expected_reason = FLOOR, Reason.MOULD
    if home_mode is HomeMode.OFF:
        expected_reason, heating = Reason.SUMMER, False
    elif room_mode is RoomMode.OFF:
        expected_reason, heating = Reason.ROOM_OFF, False
    elif window:
        expected_reason, heating = Reason.WINDOW, False
    else:
        heating = True
    assert decision.target == expected_target
    assert decision.reason is expected_reason
    assert decision.preset is preset
    assert decision.heating is heating


# --- Section 5.3: boost and override lifecycles -----------------------------------------------


def test_boost_ends_after_its_duration_and_its_clock_keeps_running_during_a_window_pause() -> None:
    """The boost's end is fixed when it starts; a window pause does not extend it."""
    room = _room()
    room.start_boost(T0, timedelta(minutes=30), BOOST_T)
    assert _decide(room=room, window=True).reason is Reason.WINDOW
    assert not room.expire(T0 + timedelta(minutes=29))
    assert _decide(room=room).reason is Reason.BOOST
    assert room.expire(T0 + timedelta(minutes=30))
    assert _decide(room=room).reason is Reason.COMFORT


def test_override_ends_after_override_max() -> None:
    """``override_max`` after it was set."""
    room = _room()
    room.set_override(T0, timedelta(hours=6), away=False, target=23.0)
    assert not room.expire(T0 + timedelta(hours=5, minutes=59))
    assert room.expire(T0 + timedelta(hours=6))
    assert room.hand is None


def test_override_ends_at_the_next_schedule_change() -> None:
    """The next change of the room's schedule ends an override, but not a boost."""
    room = _room()
    room.set_override(T0, timedelta(hours=6), away=False, target=23.0)
    room.on_schedule_change()
    assert room.hand is None
    room.start_boost(T0, timedelta(minutes=30), BOOST_T)
    room.on_schedule_change()
    assert isinstance(room.hand, Boost)


def test_override_set_while_away_waits_for_someone_home_before_a_schedule_change_ends_it() -> None:
    """Pre-heating from the phone: the first schedule change after someone is home ends it."""
    room = _room()
    room.set_override(T0, timedelta(hours=6), away=True, target=22.0)
    room.on_schedule_change()
    assert isinstance(room.hand, Override), "a schedule change while away does not end it"
    room.on_presence(away=True)
    room.on_schedule_change()
    assert isinstance(room.hand, Override)
    room.on_presence(away=False)
    assert isinstance(room.hand, Override), "coming home alone does not end it"
    room.on_schedule_change()
    assert room.hand is None


@pytest.mark.parametrize("mode", [HomeMode.AWAY, HomeMode.OFF])
@pytest.mark.parametrize("hand", ["boost", "override"])
def test_home_mode_switched_to_away_or_off_by_hand_ends_boost_and_override(
    mode: HomeMode, hand: str
) -> None:
    """Home mode switched to away or off by hand ends both."""
    room = _room(HANDS[hand])
    room.on_home_mode_by_hand(mode)
    assert room.hand is None


@pytest.mark.parametrize("hand", ["boost", "override"])
def test_home_mode_switched_to_auto_keeps_boost_and_override(hand: str) -> None:
    """Only away and off end them."""
    room = _room(HANDS[hand])
    room.on_home_mode_by_hand(HomeMode.AUTO)
    assert room.hand is HANDS[hand]


@pytest.mark.parametrize("hand", ["boost", "override"])
def test_room_switched_off_ends_boost_and_override(hand: str) -> None:
    """The room being switched off ends both."""
    room = _room(HANDS[hand])
    room.set_mode(RoomMode.HEAT)
    assert room.hand is HANDS[hand]
    room.set_mode(RoomMode.OFF)
    assert room.hand is None


@pytest.mark.parametrize("hand", ["boost", "override"])
def test_resuming_the_schedule_ends_boost_and_override(hand: str) -> None:
    """The button, the service and the preset none all resume the schedule."""
    room = _room(HANDS[hand])
    room.resume()
    assert room.hand is None


@pytest.mark.parametrize("hand", ["boost", "override"])
def test_becoming_away_through_presence_does_not_cancel_boost_or_override(hand: str) -> None:
    """Phones drop off the Wi-Fi when they sleep; presence alone ends nothing."""
    room = _room(HANDS[hand])
    room.on_presence(away=True)
    decision = _decide(room=room, away=True)
    assert decision.reason in (Reason.BOOST, Reason.OVERRIDE)


def test_hand_actions_are_stored_and_restored() -> None:
    """Boost and override survive the state file; an ended one is dropped."""
    for hand in (
        Boost(BOOST_T, T0 + MIN),
        Boost(BOOST_T, T0 + MIN, since=T0 - MIN),
        Override(T0 + MIN, target=22.5),
        Override(T0 + MIN, preset=Preset.ECO, waiting_for_home=True),
    ):
        assert hand_from_dict(hand_to_dict(hand), T0, OVERRIDE_MAX) == hand
        assert hand_from_dict(hand_to_dict(hand), T0 + MIN, OVERRIDE_MAX) is None
    assert hand_to_dict(None) is None
    assert hand_from_dict({"kind": "boost"}, T0, OVERRIDE_MAX) is None
    assert hand_from_dict("nonsense", T0, OVERRIDE_MAX) is None
    assert (
        hand_from_dict({"kind": "other", "until": (T0 + MIN).isoformat()}, T0, OVERRIDE_MAX) is None
    )


def test_a_boost_keeps_when_it_began() -> None:
    """So that a restart knows its duration, which the service chooses freely (issue #169)."""
    room = _room()
    room.start_boost(T0, timedelta(hours=3), BOOST_T)
    stored = hand_to_dict(room.hand)
    assert stored is not None
    assert (stored["since"], stored["until"]) == (T0.isoformat(), (T0 + 3 * HOUR).isoformat())


def _ahead(hand: Boost | Override, now: datetime) -> Boost | Override | None:
    return hand_from_dict(hand_to_dict(hand), now, OVERRIDE_MAX, "room living_room")


@pytest.mark.parametrize(
    ("set_at", "kept"),
    [
        (T0, True),  # stored by a right clock
        (T0 + RESTORED_TOLERANCE, True),  # the boundary: a clock synchronised by a minute
        (T0 + RESTORED_TOLERANCE + timedelta(seconds=1), False),
        (T0 + timedelta(days=3), False),  # a clock three days ahead when it was stored
    ],
)
def test_a_restored_override_ending_further_ahead_than_override_max_is_cut(
    set_at: datetime, kept: bool, caplog: pytest.LogCaptureFixture
) -> None:
    """Issues #169 and #188: an override set by a clock ahead of the real one would last that
    much longer; one ending more than ``override_max`` and a minute after now is cut to end
    ``override_max`` after now, and keeps everything else."""
    room = _room()
    room.set_override(set_at, OVERRIDE_MAX, away=False, target=23.0, schedule=True)
    assert isinstance(room.hand, Override)
    restored = _ahead(room.hand, T0)
    expected = room.hand if kept else replace(room.hand, until=T0 + OVERRIDE_MAX)
    assert restored == expected
    warned = "room living_room: the end of the override" in caplog.text
    assert warned is not kept, "one warning names what was cut"
    assert ("is cut to" in caplog.text) is not kept


@pytest.mark.parametrize(
    ("set_at", "kept"),
    [
        (T0 - 2 * HOUR, True),  # a long boost set by the service before the restart
        (T0 + RESTORED_TOLERANCE, True),
        (T0 + RESTORED_TOLERANCE + timedelta(seconds=1), False),
        (T0 + timedelta(days=3), False),
    ],
)
def test_a_restored_boost_ending_further_ahead_than_its_duration_runs_its_duration_from_now(
    set_at: datetime, kept: bool, caplog: pytest.LogCaptureFixture
) -> None:
    """Issues #169 and #188: the bound of a boost is its own duration, from when it began to its
    end; a boost of four hours, as the service may set, is kept with three hours left. One that
    ends further ahead began ahead of now: its start counts as now, so it runs its four hours
    from now."""
    room = _room()
    room.start_boost(set_at, 4 * HOUR, BOOST_T)
    restored = _ahead(room.hand, T0)
    expected = room.hand if kept else Boost(BOOST_T, T0 + 4 * HOUR, since=T0)
    assert restored == expected
    warned = "room living_room: the end of the boost" in caplog.text
    assert warned is not kept


def test_a_restored_boost_that_ends_before_it_began_is_dropped() -> None:
    """A damaged boost whose end lies before its start has no duration to run: cut to its bound,
    it has ended."""
    stored = {
        "kind": "boost",
        "temperature": BOOST_T,
        "since": (T0 + 3 * HOUR).isoformat(),
        "until": (T0 + 2 * HOUR).isoformat(),
    }
    assert hand_from_dict(stored, T0, OVERRIDE_MAX) is None


@pytest.mark.parametrize(
    "stored",
    [
        {"since": "0001-01-01T00:00:00+00:00", "until": "9999-12-31T00:00:00+00:00"},
        {"since": None, "until": "9999-12-31T00:00:00+00:00", "temperature": 10**400},
    ],
    ids=["a duration beyond the calendar", "a temperature beyond a float"],
)
def test_a_boost_from_a_damaged_file_that_overflows_is_dropped_alone(
    stored: dict[str, Any],
) -> None:
    """Review of #190: arithmetic on absurd stored values raises ``OverflowError``, which is
    caught with the other errors of a damaged file: the boost is dropped, not the room."""
    data = {"kind": "boost", "temperature": BOOST_T} | stored
    assert hand_from_dict(data, T0, OVERRIDE_MAX) is None


def test_a_boost_stored_without_its_start_is_kept_as_before() -> None:
    """A state file of the release before keeps no start: nothing bounds its boost, and it is
    taken as it was (issue #169)."""
    stored = {"kind": "boost", "temperature": BOOST_T, "until": (T0 + 2 * HOUR).isoformat()}
    assert hand_from_dict(stored, T0, OVERRIDE_MAX) == Boost(BOOST_T, T0 + 2 * HOUR)


def test_a_restored_override_counts_override_max_of_the_room() -> None:
    """The bound is the room's own ``override_max``; an override set under a longer one that was
    lowered since keeps the person's choice within the new bound (the owner's decision on issue
    #188)."""
    room = _room()
    room.set_override(T0, 12 * HOUR, away=False, target=23.0)
    assert isinstance(room.hand, Override)
    assert hand_from_dict(hand_to_dict(room.hand), T0, 12 * HOUR) == room.hand
    assert hand_from_dict(hand_to_dict(room.hand), T0, OVERRIDE_MAX) == replace(
        room.hand, until=T0 + OVERRIDE_MAX
    )


@pytest.mark.parametrize(
    ("moment", "kept"),
    [
        (T0 - timedelta(days=30), True),
        (T0 + RESTORED_TOLERANCE, True),
        (T0 + RESTORED_TOLERANCE + timedelta(seconds=1), False),
    ],
)
def test_a_restored_mark_ahead_of_now_is_dropped(moment: datetime, kept: bool) -> None:
    """A mark of something done (the week last summarised) has no duration: one more than a
    minute ahead was stored by a clock ahead and is not used."""
    assert (restored_moment(moment, T0, timedelta(0), "a mark") == moment) is kept
    assert (restored_moment(moment, T0, timedelta(0), "a mark") is None) is not kept


@pytest.mark.parametrize(
    ("moment", "kept"),
    [
        (T0 - timedelta(days=30), True),
        (T0 + RESTORED_TOLERANCE, True),
        (T0 + RESTORED_TOLERANCE + timedelta(seconds=1), False),
        (T0 + timedelta(days=2), False),
    ],
)
def test_a_restored_start_ahead_of_now_counts_as_now(
    moment: datetime, kept: bool, caplog: pytest.LogCaptureFixture
) -> None:
    """Issue #188: a start more than a minute ahead has not happened; it counts from now."""
    assert restored_start(moment, T0, "a start") == (moment if kept else T0)
    assert ("a start" in caplog.text and "counts as now" in caplog.text) is not kept


@pytest.mark.parametrize(
    ("moment", "kept"),
    [
        (T0 + 2 * HOUR, True),
        (T0 + 2 * HOUR + RESTORED_TOLERANCE, True),
        (T0 + 2 * HOUR + RESTORED_TOLERANCE + timedelta(seconds=1), False),
        (T0 + timedelta(days=2), False),
    ],
)
def test_a_restored_end_further_ahead_than_its_bound_is_cut_to_it(
    moment: datetime, kept: bool, caplog: pytest.LogCaptureFixture
) -> None:
    """Issue #188: an end that lies further ahead than the longest time that could produce it is
    at that bound, ``longest`` after now, not later and not dropped."""
    assert restored_end(moment, T0, 2 * HOUR, "an end") == (moment if kept else T0 + 2 * HOUR)
    assert ("an end" in caplog.text) is not kept


# --- Section 5.3: the window pause --------------------------------------------------------------


def _pause(open_delay: timedelta = MIN, close_delay: timedelta = 2 * MIN) -> WindowPause:
    return WindowPause(open_delay, close_delay, timedelta(minutes=30))


def test_window_pause_starts_after_the_open_delay_and_ends_after_the_close_delay() -> None:
    """It starts when any contact has been open for the open delay; ends after the close delay."""
    pause = _pause()
    pause.update("binary_sensor.a", Contact.CLOSED, T0)
    pause.update("binary_sensor.a", Contact.OPEN, T0)
    assert not pause.evaluate(T0 + timedelta(seconds=59))
    assert pause.next_deadline(T0 + timedelta(seconds=59)) == T0 + MIN
    assert pause.evaluate(T0 + MIN)
    pause.update("binary_sensor.a", Contact.CLOSED, T0 + 5 * MIN)
    assert pause.evaluate(T0 + 6 * MIN)
    assert pause.next_deadline(T0 + 6 * MIN) == T0 + 7 * MIN
    assert not pause.evaluate(T0 + 7 * MIN)


def test_window_opened_briefly_causes_no_pause() -> None:
    """A window open for less than the open delay changes nothing."""
    pause = _pause()
    pause.update("binary_sensor.a", Contact.OPEN, T0)
    pause.update("binary_sensor.a", Contact.CLOSED, T0 + timedelta(seconds=30))
    assert not pause.evaluate(T0 + 5 * MIN)


def test_window_pause_ends_only_when_all_contacts_have_been_closed_for_the_close_delay() -> None:
    """With two contacts, one still open keeps the pause; reopening restarts the close delay."""
    pause = _pause()
    pause.update("binary_sensor.a", Contact.OPEN, T0)
    pause.update("binary_sensor.b", Contact.OPEN, T0)
    assert pause.evaluate(T0 + MIN)
    pause.update("binary_sensor.a", Contact.CLOSED, T0 + 2 * MIN)
    assert pause.evaluate(T0 + 10 * MIN), "b is still open"
    pause.update("binary_sensor.b", Contact.CLOSED, T0 + 10 * MIN)
    pause.update("binary_sensor.b", Contact.OPEN, T0 + 11 * MIN)
    pause.update("binary_sensor.b", Contact.CLOSED, T0 + 11 * MIN + timedelta(seconds=10))
    assert pause.evaluate(T0 + 12 * MIN + timedelta(seconds=30))
    assert not pause.evaluate(T0 + 13 * MIN + timedelta(seconds=10))


def test_window_pause_with_zero_delays() -> None:
    """Delays of zero pause and resume at once."""
    pause = _pause(timedelta(0), timedelta(0))
    pause.update("binary_sensor.a", Contact.OPEN, T0)
    assert pause.evaluate(T0)
    pause.update("binary_sensor.a", Contact.CLOSED, T0 + MIN)
    assert not pause.evaluate(T0 + MIN)


# --- Section 5.4: inputs that are missing, unknown or unavailable -----------------------------


@pytest.mark.parametrize(
    ("state", "contact"),
    [
        ("on", Contact.OPEN),
        ("off", Contact.CLOSED),
        ("unavailable", Contact.SILENT),
        ("unknown", Contact.SILENT),
        (None, Contact.MISSING),
    ],
)
def test_contact_states(state: str | None, contact: Contact) -> None:
    """How a window contact's state is read."""
    assert contact_of(state) is contact


@pytest.mark.parametrize("state", [Contact.SILENT, Contact.MISSING])
def test_window_contact_unavailable_or_missing_counts_as_closed(state: Contact) -> None:
    """Section 5.4, window contact: treated as closed."""
    pause = _pause()
    pause.update("binary_sensor.a", Contact.CLOSED, T0)
    pause.update("binary_sensor.a", state, T0 + MIN)
    assert not pause.evaluate(T0 + timedelta(hours=1))
    assert pause.silent_open(T0 + timedelta(hours=1)) == []


def test_window_contact_silent_while_open_keeps_the_pause_for_the_grace_then_ends_it() -> None:
    """Section 5.4: the pause continues for window_unavailable_grace, then ends; a problem."""
    pause = _pause()
    pause.update("binary_sensor.a", Contact.OPEN, T0)
    assert pause.evaluate(T0 + MIN)
    silent_at = T0 + 5 * MIN
    pause.update("binary_sensor.a", Contact.SILENT, silent_at)
    assert pause.evaluate(silent_at + timedelta(minutes=29))
    assert pause.silent_open(silent_at + timedelta(minutes=29)) == []
    assert pause.next_deadline(silent_at) == silent_at + timedelta(minutes=30)
    assert not pause.evaluate(silent_at + timedelta(minutes=30)), "ends at once, no close delay"
    assert pause.silent_open(silent_at + timedelta(minutes=30)) == ["binary_sensor.a"]
    pause.update("binary_sensor.a", Contact.CLOSED, silent_at + timedelta(hours=1))
    assert pause.silent_open(silent_at + timedelta(hours=1)) == []


def test_window_contact_silent_while_open_and_reporting_open_again_continues_the_opening() -> None:
    """A contact that comes back still open keeps its original opening time."""
    pause = _pause()
    pause.update("binary_sensor.a", Contact.OPEN, T0)
    pause.update("binary_sensor.a", Contact.SILENT, T0 + timedelta(seconds=30))
    pause.update("binary_sensor.a", Contact.OPEN, T0 + timedelta(seconds=40))
    assert pause.evaluate(T0 + MIN)


def test_window_contact_silent_while_closed_keeps_its_closing_time() -> None:
    """A closed contact that goes silent and comes back closed was closed all along."""
    pause = _pause()
    pause.update("binary_sensor.a", Contact.OPEN, T0)
    assert pause.evaluate(T0 + MIN)
    pause.update("binary_sensor.a", Contact.CLOSED, T0 + 2 * MIN)
    pause.update("binary_sensor.a", Contact.SILENT, T0 + 3 * MIN)
    assert not pause.evaluate(T0 + 4 * MIN)
    pause.update("binary_sensor.a", Contact.OPEN, T0 + 5 * MIN)
    assert pause.evaluate(T0 + 6 * MIN)
    pause.update("binary_sensor.a", Contact.CLOSED, T0 + 7 * MIN)
    pause.update("binary_sensor.a", Contact.SILENT, T0 + 8 * MIN)
    pause.update("binary_sensor.a", Contact.CLOSED, T0 + 8 * MIN + timedelta(seconds=30))
    assert not pause.evaluate(T0 + 9 * MIN)


@pytest.mark.parametrize(
    ("entity_id", "state", "presence"),
    [
        ("zone.home", "2", Presence.HOME),
        ("zone.home", "0", Presence.NOT_HOME),
        ("zone.home", "many", Presence.UNKNOWN),
        ("person.max", "home", Presence.HOME),
        ("person.max", "not_home", Presence.NOT_HOME),
        ("person.max", "work", Presence.NOT_HOME),
        ("device_tracker.phone", "home", Presence.HOME),
        ("device_tracker.phone", "not_home", Presence.NOT_HOME),
        ("input_boolean.guest", "on", Presence.HOME),
        ("input_boolean.guest", "off", Presence.NOT_HOME),
        ("binary_sensor.motion", "on", Presence.HOME),
        ("person.max", "unavailable", Presence.UNKNOWN),
        ("person.max", "unknown", Presence.UNKNOWN),
        ("person.max", None, Presence.UNKNOWN),
    ],
)
def test_presence_of_each_kind_of_entity(
    entity_id: str, state: str | None, presence: Presence
) -> None:
    """Section 5.1, presence: zones by count, persons and trackers by home, others by on."""
    assert presence_of(entity_id, state) is presence


def test_presence_missing_unknown_or_unavailable_counts_as_home() -> None:
    """Section 5.4, presence: treated as home; nobody configured is home too."""
    assert someone_home([])
    assert someone_home([Presence.NOT_HOME, Presence.UNKNOWN])
    assert someone_home([Presence.HOME, Presence.NOT_HOME])
    assert not someone_home([Presence.NOT_HOME, Presence.NOT_HOME])


def test_away_only_after_nobody_has_been_home_for_the_away_delay() -> None:
    """Row 5: presence reports nobody home for longer than the away delay."""
    tracker = AwayTracker(timedelta(minutes=30))
    tracker.update(False, T0)
    assert tracker.occupied(T0 + timedelta(minutes=29))
    assert tracker.next_deadline(T0) == T0 + timedelta(minutes=30)
    assert not tracker.occupied(T0 + timedelta(minutes=30))
    assert tracker.next_deadline(T0 + timedelta(minutes=30)) is None
    tracker.update(False, T0 + timedelta(hours=1))
    assert tracker.nobody_home_since == T0, "staying away does not restart the delay"
    tracker.update(True, T0 + timedelta(hours=2))
    assert tracker.occupied(T0 + timedelta(hours=2))
    assert tracker.next_deadline(T0 + timedelta(hours=2)) is None


def test_unavailable_presence_keeps_its_last_reading_for_the_grace_then_counts_as_home() -> None:
    """Section 5.4, presence (P7): presence_unavailable_grace, then home."""
    readings = PresenceReadings(timedelta(minutes=30))
    readings.update("device_tracker.a", Presence.NOT_HOME, T0)
    readings.update("device_tracker.a", Presence.UNKNOWN, T0 + MIN)
    assert readings.effective("device_tracker.a", T0 + 30 * MIN) is Presence.NOT_HOME
    assert readings.next_deadline(T0 + MIN) == T0 + 31 * MIN
    assert readings.effective("device_tracker.a", T0 + 31 * MIN) is Presence.UNKNOWN
    assert readings.next_deadline(T0 + 31 * MIN) is None
    readings.update("device_tracker.a", Presence.UNKNOWN, T0 + 40 * MIN)
    assert readings.effective("device_tracker.a", T0 + 40 * MIN) is Presence.UNKNOWN, (
        "the grace runs from when it went silent, not from the latest silent report"
    )
    readings.update("device_tracker.a", Presence.HOME, T0 + 50 * MIN)
    assert readings.effective("device_tracker.a", T0 + 50 * MIN) is Presence.HOME


def test_presence_without_a_last_reading_counts_as_home_at_once() -> None:
    """Nothing known: home."""
    readings = PresenceReadings(timedelta(minutes=30))
    readings.update("device_tracker.a", Presence.UNKNOWN, T0)
    assert readings.effective("device_tracker.a", T0) is Presence.UNKNOWN
    assert readings.effective("device_tracker.never_seen", T0) is Presence.UNKNOWN
    assert someone_home([readings.effective("device_tracker.a", T0)])


def test_presence_readings_survive_a_restart_for_the_grace() -> None:
    """The last readings are stored; after a restart they stand while the trackers load."""
    before = PresenceReadings(timedelta(minutes=30))
    before.update("device_tracker.a", Presence.NOT_HOME, T0)
    after = PresenceReadings(timedelta(minutes=30))
    after.restore(before.to_dict(), T0 + timedelta(hours=1))
    assert after.effective("device_tracker.a", T0 + timedelta(hours=1)) is Presence.NOT_HOME
    assert after.effective("device_tracker.a", T0 + timedelta(hours=2)) is Presence.UNKNOWN
    after.restore({"x.y": "nonsense", "z.w": "unknown"}, T0)
    after.restore("not a mapping", T0)
    assert set(after.last) == {"device_tracker.a"}


def test_restored_window_pause_waits_for_the_contacts_then_ends_by_the_normal_rule() -> None:
    """Section 5.5, start-up (P4): the pause is restored; contacts not heard from keep it."""
    pause = WindowPause(MIN, 2 * MIN, timedelta(minutes=30), ["binary_sensor.a"])
    pause.paused = True
    assert pause.evaluate(T0 + timedelta(hours=1)), "the contact has not reported yet"
    pause.update("binary_sensor.a", Contact.CLOSED, T0 + timedelta(hours=1))
    assert pause.evaluate(T0 + timedelta(hours=1) + MIN)
    assert not pause.evaluate(T0 + timedelta(hours=1) + 2 * MIN)


def test_restored_window_pause_with_a_contact_first_heard_from_as_unavailable() -> None:
    """Treated as silent while open: the pause lasts the grace, then ends."""
    pause = WindowPause(MIN, 2 * MIN, timedelta(minutes=30), ["binary_sensor.a"])
    pause.paused = True
    pause.update("binary_sensor.a", Contact.SILENT, T0)
    assert pause.evaluate(T0 + 29 * MIN)
    assert not pause.evaluate(T0 + 30 * MIN)


def test_window_pause_starts_when_one_of_two_contacts_opens() -> None:
    """Any contact, not all of them (S8)."""
    pause = WindowPause(MIN, 2 * MIN, timedelta(minutes=30), ["binary_sensor.a", "binary_sensor.b"])
    pause.update("binary_sensor.a", Contact.CLOSED, T0)
    pause.update("binary_sensor.b", Contact.CLOSED, T0)
    pause.update("binary_sensor.b", Contact.OPEN, T0)
    assert pause.evaluate(T0 + MIN)


def test_an_override_keeps_the_schedule_state_it_was_set_under() -> None:
    """Stored with the override, so a change during a restart still ends it (P4)."""
    room = _room()
    room.set_override(T0, timedelta(hours=6), away=False, target=22.0, schedule=True)
    stored = hand_from_dict(hand_to_dict(room.hand), T0, timedelta(hours=6))
    assert isinstance(stored, Override)
    assert stored.schedule is True
    tracker = ScheduleTracker()
    tracker.last = stored.schedule
    assert tracker.update("off"), "off after a restart under on is a change"


def test_a_waiting_override_takes_on_the_schedule_state_of_changes_that_did_not_end_it() -> None:
    """So only a change after someone is home ends it, also across a restart."""
    room = _room()
    room.set_override(T0, timedelta(hours=6), away=True, target=22.0, schedule=True)
    room.on_schedule_change(False)
    assert isinstance(room.hand, Override)
    assert room.hand.schedule is False
    room.on_presence(away=False)
    assert isinstance(room.hand, Override)
    assert room.hand.schedule is False
    assert not room.hand.waiting_for_home


@pytest.mark.parametrize(
    ("state", "on"),
    [("on", True), ("off", False), ("unavailable", True), ("unknown", True), (None, True)],
)
def test_schedule_missing_unknown_or_unavailable_counts_as_on(state: str | None, on: bool) -> None:
    """Section 5.4, schedule: on, so the room is at comfort."""
    assert schedule_on(state) is on


def test_schedule_changes_are_real_changes_only() -> None:
    """Going unavailable and back is not a schedule change; on to off is."""
    tracker = ScheduleTracker()
    assert not tracker.update("on"), "the first state seen is not a change"
    assert not tracker.update("unavailable")
    assert not tracker.update("on")
    assert tracker.update("off")
    assert not tracker.update("off")
    assert not tracker.update("unavailable"), "the off side as well (S8)"
    assert not tracker.update("unknown")
    assert not tracker.update("off")
    assert tracker.update("on")


def test_room_sensor_unavailable_or_stale_falls_back_to_the_thermostats_average() -> None:
    """Section 5.4, room temperature sensor: the average of the thermostats' own readings."""
    assert room_temperature(20.5, [22.0, 23.0]) == (20.5, True)
    assert room_temperature(None, [22.0, 23.0]) == (22.5, False)
    assert room_temperature(None, [21.04, 21.0, 21.0]) == (21.0, False)
    assert room_temperature(None, []) == (None, False)


def test_room_sensor_is_stale_once_its_last_report_is_sensor_stale_old() -> None:
    """Section 5.4: a report older than sensor_stale counts as no report."""
    stale = timedelta(hours=3)
    assert sensor_fresh(T0, T0 + timedelta(hours=2, minutes=59), stale)
    assert not sensor_fresh(T0, T0 + stale, stale)
