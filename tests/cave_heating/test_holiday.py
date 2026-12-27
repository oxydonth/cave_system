"""Unit tests of holiday.py and of rows 4b and 4c of the decision table: rules H1 to H10 of
concept section 5.11.

No Home Assistant here: every function takes the time as an argument, and the tests move it,
also backwards and in jumps. Every date is synthetic.
"""

from __future__ import annotations

import ast
import itertools
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_heating import holiday as holiday_module
from custom_components.cave_heating.holiday import (
    DEFAULT_TEMPERATURE,
    DEFAULT_WAIT,
    DEFAULT_WARMUP_LEAD,
    EARLIEST,
    FORGET_AFTER,
    Holiday,
    HolidayConfig,
    Phase,
    Refused,
    Source,
    Span,
    calendar_spans,
    moment,
)
from custom_components.cave_heating.language import written
from custom_components.cave_heating.logic import (
    Boost,
    HolidayTarget,
    HomeMode,
    Override,
    Preset,
    Reason,
    RoomMode,
    RoomState,
    decide,
)

ZONE = ZoneInfo("Europe/Berlin")
START = datetime(2030, 1, 10, 9, 0, tzinfo=ZONE)
END = datetime(2030, 1, 20, 15, 0, tzinfo=ZONE)
WARMUP_FROM = END - DEFAULT_WARMUP_LEAD  # 08:00 on 20 January
OVER = END + timedelta(hours=2)
MIN = timedelta(minutes=1)
COMFORT, ECO, AWAY, BOOST_T = 21.0, 17.5, 16.0, 25.0
HOLIDAY = HolidayTarget(DEFAULT_TEMPERATURE)
WARMUP = HolidayTarget(None)


def _armed(wait_after_end: timedelta = DEFAULT_WAIT) -> Holiday:
    """The dashboard's holiday from START to END, switched on well before it."""
    holiday = Holiday(HolidayConfig(wait_after_end=wait_after_end), ZONE)
    holiday.set_start(START)
    holiday.set_end(END)
    holiday.arm(True, START - timedelta(days=3))
    return holiday


def _calendar(*spans: Span) -> Holiday:
    holiday = Holiday(HolidayConfig(calendar="calendar.holidays"), ZONE)
    holiday.spans = spans
    return holiday


def test_module_imports_nothing_from_home_assistant() -> None:
    """The holiday's rules are a pure module, as logic.py is."""
    tree = ast.parse(Path(holiday_module.__file__).read_text())
    imported = [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    imported += [
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    ]
    assert not [module for module in imported if module.startswith("homeassistant")]


# --- Rows 4b and 4c of the decision table (section 5.3) ---------------------------------------


def _room(hand: Boost | Override | None = None, mode: RoomMode = RoomMode.HEAT) -> RoomState:
    return RoomState(comfort=COMFORT, eco=ECO, mode=mode, hand=hand)


def _decide(
    holiday: HolidayTarget | None,
    *,
    home_mode: HomeMode = HomeMode.AUTO,
    room: RoomState | None = None,
    window: bool = False,
    away: bool = False,
    schedule: bool = True,
    preheat: bool = False,
) -> tuple[float, Preset, Reason, bool]:
    decision = decide(
        home_mode=home_mode,
        room=room or _room(),
        window_paused=window,
        away=away or home_mode is HomeMode.AWAY,
        schedule_is_on=schedule,
        away_temperature=AWAY,
        preheat=preheat,
        holiday=holiday,
    )
    return decision.target, decision.preset, decision.reason, decision.heating


@pytest.mark.parametrize(
    ("away", "schedule", "preheat"), list(itertools.product([False, True], repeat=3))
)
def test_row_4a_the_holiday_wins_over_presence_the_schedule_and_the_preheat(
    away: bool, schedule: bool, preheat: bool
) -> None:
    """H2: every room at the holiday temperature, shown as the preset away."""
    found = _decide(HOLIDAY, away=away, schedule=schedule, preheat=preheat)
    assert found == (8.0, Preset.AWAY, Reason.HOLIDAY, True)


@pytest.mark.parametrize(
    ("away", "schedule", "home_mode"),
    list(itertools.product([False, True], [False, True], [HomeMode.AUTO, HomeMode.AWAY])),
)
def test_row_4b_the_warmup_heats_also_while_nobody_is_home(
    away: bool, schedule: bool, home_mode: HomeMode
) -> None:
    """H3: the room's comfort temperature and the preset comfort, whatever presence and the
    schedule say, also with the home mode away set by hand."""
    found = _decide(WARMUP, away=away, schedule=schedule, home_mode=home_mode)
    assert found == (COMFORT, Preset.COMFORT, Reason.WARMUP, True)


def test_row_4c_is_each_rooms_own_comfort_temperature() -> None:
    """H3: no number of the holiday's: a room of 19 °C is taken to 19 °C."""
    cool = RoomState(comfort=19.0, eco=ECO)
    assert _decide(WARMUP, room=cool)[0] == 19.0
    assert _decide(WARMUP)[0] == COMFORT


@pytest.mark.parametrize("target", [HOLIDAY, WARMUP])
def test_rows_1_to_3_keep_their_meaning_during_a_holiday(target: HolidayTarget) -> None:
    """H2: the home mode off (by hand or by the summer mode), a room switched off and a window
    pause still turn the radiators off; the target is the holiday's, to return to."""
    summer = _decide(target, home_mode=HomeMode.OFF)
    room_off = _decide(target, room=_room(mode=RoomMode.OFF))
    window = _decide(target, window=True)
    returns_to = 8.0 if target == HOLIDAY else COMFORT
    assert summer == (returns_to, summer[1], Reason.SUMMER, False)
    assert room_off == (returns_to, room_off[1], Reason.ROOM_OFF, False)
    assert window == (returns_to, window[1], Reason.WINDOW, False)


@pytest.mark.parametrize("target", [HOLIDAY, WARMUP])
def test_a_boost_or_a_hand_change_wins_over_the_holiday_until_it_ends(
    target: HolidayTarget,
) -> None:
    """H2: row 4 stays above rows 4b and 4c: whoever is in the flat and turns a thermostat gets
    the warmth, for the boost's time or until the override ends."""
    t0 = datetime(2030, 1, 15, 12, 0, tzinfo=ZONE)
    boost = _decide(target, room=_room(Boost(BOOST_T, t0 + MIN)))
    override = _decide(target, room=_room(Override(t0 + MIN, target=23.0)))
    assert boost == (BOOST_T, Preset.BOOST, Reason.BOOST, True)
    assert override == (23.0, Preset.NONE, Reason.OVERRIDE, True)


HANDS = {"none": None, "boost": Boost(BOOST_T, START), "override": Override(START, target=23.0)}
TARGETS = {"none": None, "holiday": HOLIDAY, "warmup": WARMUP}


@pytest.mark.parametrize(
    ("home_mode", "room_mode", "window", "hand", "away", "schedule", "preheat", "holiday"),
    list(
        itertools.product(
            list(HomeMode),
            list(RoomMode),
            [False, True],
            list(HANDS),
            [False, True],
            [False, True],
            [False, True],
            list(TARGETS),
        )
    ),
)
def test_first_matching_row_wins_in_every_combination_with_a_holiday(
    home_mode: HomeMode,
    room_mode: RoomMode,
    window: bool,
    hand: str,
    away: bool,
    schedule: bool,
    preheat: bool,
    holiday: str,
) -> None:
    """Every combination of the table's conditions, against the table as section 5.3 writes it
    with rows 4b and 4c between rows 4 and 5."""
    target, _, reason, heating = _decide(
        TARGETS[holiday],
        home_mode=home_mode,
        room=_room(HANDS[hand], mode=room_mode),
        window=window,
        away=away,
        schedule=schedule,
        preheat=preheat,
    )
    if hand == "boost":
        expected = (BOOST_T, Reason.BOOST)
    elif hand == "override":
        expected = (23.0, Reason.OVERRIDE)
    elif holiday == "holiday":
        expected = (8.0, Reason.HOLIDAY)
    elif holiday == "warmup":
        expected = (COMFORT, Reason.WARMUP)
    elif home_mode is HomeMode.AWAY or away:
        expected = (AWAY, Reason.AWAY)
    elif preheat:
        expected = (COMFORT, Reason.PREHEAT)
    elif schedule:
        expected = (COMFORT, Reason.COMFORT)
    else:
        expected = (ECO, Reason.ECO)
    if home_mode is HomeMode.OFF:
        expected, on = (expected[0], Reason.SUMMER), False
    elif room_mode is RoomMode.OFF:
        expected, on = (expected[0], Reason.ROOM_OFF), False
    elif window:
        expected, on = (expected[0], Reason.WINDOW), False
    else:
        on = True
    assert (target, reason, heating) == (*expected, on)


# --- The phases (H2, H3) ----------------------------------------------------------------------


def test_the_phases_of_a_holiday_follow_from_the_time() -> None:
    """Planned before the start, the holiday from it, the warm-up from the end less the lead
    (7 h at first) to the end plus wait_after_end (2 h at first), then over."""
    holiday = _armed()
    moments = {
        START - MIN: Phase.PLANNED,
        START: Phase.HOLIDAY,
        WARMUP_FROM - MIN: Phase.HOLIDAY,
        WARMUP_FROM: Phase.WARMUP,
        END: Phase.WARMUP,
        OVER - MIN: Phase.WARMUP,
        OVER: Phase.OFF,
    }
    for now, phase in moments.items():
        assert holiday.phase_of(Span(START, END), now) is phase, now
    assert holiday.target(START - MIN) is None
    assert holiday.target(START) == HOLIDAY
    assert holiday.target(WARMUP_FROM) == WARMUP
    assert holiday.target(OVER) is None


def test_without_the_warmup_the_holiday_temperature_holds_until_the_end() -> None:
    holiday = _armed()
    holiday.warmup = False
    assert holiday.target(END - MIN) == HOLIDAY
    assert holiday.target(END) is None
    assert holiday.warmup_from(Span(START, END)) is None
    assert holiday.over_at(Span(START, END)) == END


def test_a_lead_longer_than_the_holiday_warms_up_from_its_start() -> None:
    holiday = _armed()
    holiday.warmup_lead = timedelta(hours=48)
    short = Span(START, START + timedelta(hours=5))
    assert holiday.warmup_from(short) == START
    assert holiday.phase_of(short, START) is Phase.WARMUP


def test_the_numbers_set_on_the_dashboard_are_used() -> None:
    holiday = _armed()
    holiday.temperature = 10.0
    holiday.warmup_lead = timedelta(hours=2)
    assert holiday.target(END - timedelta(hours=2) - MIN) == HolidayTarget(10.0)
    assert holiday.target(END - timedelta(hours=2)) == WARMUP


def test_wait_after_end_sets_when_the_warmup_gives_up() -> None:
    holiday = _armed(wait_after_end=timedelta(0))
    assert holiday.target(END - MIN) == WARMUP
    assert holiday.target(END) is None


def test_the_next_deadline_is_each_phase_change() -> None:
    holiday = _armed()
    assert holiday.next_deadline(START - timedelta(days=1)) == START
    assert holiday.next_deadline(START) == END - EARLIEST  # from then on the rooms are asked
    assert holiday.next_deadline(END - EARLIEST) == WARMUP_FROM
    assert holiday.next_deadline(WARMUP_FROM) == OVER
    assert holiday.next_deadline(OVER) is None


# --- What happens at an evaluation (H3, H5, H7) -----------------------------------------------


def test_the_warmup_is_told_once_and_holds_while_nobody_is_home() -> None:
    holiday = _armed()
    assert holiday.step(START, home=False) == []
    assert holiday.step(START + timedelta(days=2), home=True) == []
    assert holiday.target(START + timedelta(days=2)) == HOLIDAY  # someone home: still holiday
    notes = holiday.step(WARMUP_FROM, home=False)
    assert [(note.key, note.title) for note in notes] == [("holiday", "Heating")]
    assert [note.message for note in notes] == ["The warm-up has begun."]
    assert holiday.step(WARMUP_FROM + timedelta(hours=1), home=False) == []
    assert holiday.target(WARMUP_FROM + timedelta(hours=1)) == WARMUP


@pytest.mark.parametrize(
    ("home", "english", "german"),
    [
        (False, "The warm-up has begun.", "Das Aufheizen hat begonnen."),
        (None, "The warm-up has begun.", "Das Aufheizen hat begonnen."),
        (True, "The rooms follow their schedule again.", "Die Räume folgen wieder ihrem Zeitplan."),
    ],
)
def test_the_warmups_notification_says_nothing_of_a_holiday_or_a_time(
    home: bool | None, english: str, german: str
) -> None:
    """H7: a locked phone shows it to anybody, so it names no holiday, absence, return or time,
    in either language, however long the holiday is."""
    holiday = _armed()
    (note,) = holiday.step(WARMUP_FROM, home=home)
    assert [written(note.title, language) for language in ("en", "de")] == ["Heating", "Heizung"]
    assert [written(note.message, language) for language in ("en", "de")] == [english, german]


BEGUN = (
    "Somebody is home, but the rooms are being kept cooler. If you do not want that, "
    'end it on the heating dashboard under "More".'
)


def test_a_calendar_holiday_that_begins_with_someone_home_is_told_once() -> None:
    """H7: with where to end it; it holds all the same (H2)."""
    holiday = _calendar(Span(START, END))
    assert holiday.step(START - MIN, home=True) == [], "it has not begun"
    (note,) = holiday.step(START, home=True)
    assert (note.key, note.title, note.message) == ("holiday", "Heating", BEGUN)
    assert written(note.message, "de") == (
        "Es ist jemand zu Hause, aber die Räume werden kühler gehalten. Möchtest du das "
        "nicht, beende es im Heizungs-Dashboard unter „Mehr“."
    )
    assert holiday.target(START) == HOLIDAY
    assert holiday.step(START + MIN, home=True) == []
    again = Holiday(holiday.config, ZONE)
    again.restore(holiday.to_dict())
    assert again.step(START + timedelta(hours=1), home=True) == [], "also not after a restart"
    assert [note.message for note in again.step(WARMUP_FROM, home=False)] == [
        "The warm-up has begun."
    ], "the return is told as before"


@pytest.mark.parametrize("home", [False, None])
def test_one_that_begins_with_nobody_home_is_not_told_later_either(home: bool | None) -> None:
    """Somebody who comes during the holiday did not see it begin; it is not told days later."""
    holiday = _calendar(Span(START, END))
    assert holiday.step(START, home=home) == []
    assert holiday.step(START + timedelta(days=2), home=True) == []


NIGHT = datetime(2030, 1, 9, 0, 0, tzinfo=ZONE)  # where an all-day event begins
MORNING = NIGHT.replace(hour=8)


def test_one_that_begins_in_the_night_is_told_at_8() -> None:
    """H7: an all-day event begins at midnight. It acts then, and is told from 08:00 on, also
    after a restart in the night."""
    holiday = _calendar(Span(NIGHT, END))
    assert holiday.step(NIGHT, home=True) == []
    assert holiday.target(NIGHT) == HOLIDAY
    assert holiday.next_deadline(NIGHT) == MORNING
    again = Holiday(holiday.config, ZONE)
    again.restore(holiday.to_dict())
    assert again.step(NIGHT + timedelta(hours=3), home=True) == [], "nothing is known of it yet"
    again.read((Span(NIGHT, END),), NIGHT + timedelta(hours=3))
    assert again.step(MORNING - MIN, home=True) == []
    assert again.next_deadline(MORNING - MIN) == MORNING
    assert [note.message for note in again.step(MORNING, home=True)] == [BEGUN]
    assert again.step(MORNING + MIN, home=True) == []
    assert again.next_deadline(MORNING) == END - EARLIEST


@pytest.mark.parametrize("home", [False, None])
def test_one_that_began_in_the_night_is_not_told_with_nobody_home_at_8(home: bool | None) -> None:
    holiday = _calendar(Span(NIGHT, END))
    assert holiday.step(NIGHT, home=True) == []
    assert holiday.step(MORNING, home=home) == []
    assert holiday.step(MORNING + timedelta(hours=4), home=True) == [], "it is decided at 08:00"


def test_one_that_no_longer_acts_at_8_is_not_told() -> None:
    holiday = _calendar(Span(NIGHT, END))
    assert holiday.step(NIGHT, home=True) == []
    holiday.end_now(NIGHT + timedelta(hours=1))
    assert holiday.step(MORNING, home=True) == []


@pytest.mark.parametrize(
    ("clock", "told"), [((21, 59), 1), ((22, 0), 0), ((23, 30), 0), ((7, 59), 0), ((8, 0), 1)]
)
def test_the_night_is_from_22_to_8(clock: tuple[int, int], told: int) -> None:
    """Also for one that has run for days when a version that tells it is installed."""
    now = datetime(2030, 1, 9, *clock, tzinfo=ZONE)
    holiday = _calendar(Span(START - timedelta(days=3), END))
    assert len(holiday.step(now, home=True)) == told
    if not told:
        morning = datetime(2030, 1, 9 + (clock[0] >= 22), 8, 0, tzinfo=ZONE)
        assert holiday.next_deadline(now) == morning
        assert len(holiday.step(morning, home=True)) == 1


def test_the_dashboards_holiday_is_not_told_as_it_begins() -> None:
    """Whoever switched it on knows. One from the calendar under it is told when it takes over."""
    holiday = _armed()
    holiday.spans = (Span(START, END),)
    assert holiday.step(START, home=True) == []
    holiday.armed = False
    assert [note.message for note in holiday.step(START + MIN, home=True)] == [BEGUN]


def test_a_calendar_holiday_that_waited_is_told_when_it_begins_to_act() -> None:
    """G6 of section 5.19: guest mode holds it back, so nothing begins and nothing is told."""
    holiday = _calendar(Span(START, END))
    holiday.waiting = True
    assert holiday.step(START, home=True) == []
    holiday.waiting = False
    assert [note.message for note in holiday.step(START + MIN, home=True)] == [BEGUN]


def test_a_calendar_holiday_first_seen_in_its_warmup_only_tells_the_warmup() -> None:
    holiday = _calendar(Span(START, END))
    assert [note.message for note in holiday.step(WARMUP_FROM, home=True)] == [
        "The rooms follow their schedule again."
    ]


def test_a_calendar_holiday_is_told_again_only_when_its_end_moves() -> None:
    """It is known by its end (H5): an event merged into its start changes nothing."""
    holiday = _calendar(Span(START, END))
    assert len(holiday.step(START, home=True)) == 1
    holiday.read((Span(START - timedelta(days=1), END),), START + MIN)
    assert holiday.step(START + MIN, home=True) == []
    holiday.read((Span(START, END + timedelta(days=1)),), START + 2 * MIN)
    assert len(holiday.step(START + 2 * MIN, home=True)) == 1


def test_someone_home_during_the_warmup_ends_the_holiday_for_good() -> None:
    """H5: each room returns to its schedule; nobody home again later changes nothing."""
    holiday = _armed()
    holiday.step(WARMUP_FROM, home=False)
    assert holiday.step(END - timedelta(hours=1), home=True) == []
    assert not holiday.armed
    assert holiday.target(END - timedelta(hours=1)) is None
    holiday.step(END, home=False)
    assert holiday.target(END) is None


def test_someone_home_as_the_warmup_begins_ends_the_holiday_and_says_so() -> None:
    holiday = _armed()
    notes = holiday.step(WARMUP_FROM, home=True)
    assert [note.message for note in notes] == ["The rooms follow their schedule again."]
    assert holiday.target(WARMUP_FROM) is None


def test_without_presence_the_warmup_holds_until_the_end_plus_the_wait() -> None:
    """H5: in a home without presence nobody is ever known to come home."""
    holiday = _armed()
    notes = holiday.step(WARMUP_FROM, home=None)
    assert notes[0].message == "The warm-up has begun."
    assert holiday.target(OVER - MIN) == WARMUP
    holiday.step(OVER, home=None)
    assert holiday.target(OVER) is None
    assert not holiday.armed


def test_the_dashboards_holiday_switches_itself_off_when_over() -> None:
    holiday = _armed()
    holiday.step(OVER - MIN, home=False)
    assert holiday.armed
    holiday.step(OVER, home=False)
    assert not holiday.armed


@pytest.mark.parametrize(
    ("now", "target", "told"),
    [
        (START - MIN, None, 0),
        (START + timedelta(days=1), HOLIDAY, 0),
        (WARMUP_FROM + timedelta(hours=3), WARMUP, 1),
        (OVER + MIN, None, 0),
    ],
)
def test_a_clock_jump_lands_in_the_phase_of_the_new_time(
    now: datetime, target: HolidayTarget | None, told: int
) -> None:
    """H10: a jump forward is a new time, nothing else. A jump over the warm-up's start still
    tells it once, while the warm-up is in effect; a jump past the holiday tells nothing."""
    holiday = _armed()
    holiday.step(START - timedelta(days=2), home=False)
    assert len(holiday.step(now, home=False)) == told
    assert holiday.target(now) == target


def test_a_clock_jump_back_returns_to_the_phase_of_that_time() -> None:
    holiday = _armed()
    holiday.step(WARMUP_FROM + MIN, home=False)
    holiday.step(START + timedelta(days=1), home=False)
    assert holiday.target(START + timedelta(days=1)) == HOLIDAY
    holiday.step(START - timedelta(days=1), home=False)
    assert holiday.target(START - timedelta(days=1)) is None
    assert holiday.armed


def test_a_clock_jump_back_into_the_warmup_does_not_tell_it_again() -> None:
    holiday = _armed()
    assert len(holiday.step(WARMUP_FROM, home=False)) == 1
    holiday.step(START + timedelta(days=1), home=False)
    assert holiday.step(WARMUP_FROM + MIN, home=False) == []


def test_the_end_button_ends_every_holiday_in_effect_and_nothing_else() -> None:
    """H5: the dashboard's switches off; the calendar's is remembered as ended."""
    span = Span(START, END)
    holiday = _calendar(span)
    holiday.set_start(START)
    holiday.set_end(END + timedelta(days=1))
    holiday.arm(True, START - timedelta(days=1))
    assert not holiday.end_now(START - MIN)
    assert holiday.end_now(START + timedelta(days=1))
    assert not holiday.armed
    assert holiday.done == {span}
    assert holiday.target(START + timedelta(days=1)) is None
    assert not holiday.end_now(START + timedelta(days=1))


# --- Two sources (H1, H4) ---------------------------------------------------------------------


def test_the_dashboards_holiday_wins_over_the_calendars() -> None:
    """H4: the dashboard's numbers are the same for both; what differs is the span."""
    later_end = END + timedelta(days=2)
    holiday = _calendar(Span(START, later_end))
    holiday.set_start(START)
    holiday.set_end(END)
    holiday.arm(True, START - timedelta(days=1))
    now = END - timedelta(hours=1)
    current = holiday.current(now)
    assert current is not None
    assert (current.source, current.phase) == (Source.DASHBOARD, Phase.WARMUP)
    holiday.step(now, home=True)  # someone home ends every holiday in effect (H5)
    assert not holiday.armed
    assert holiday.done == {Span(START, later_end)}
    for later in (now + timedelta(hours=3), later_end - timedelta(hours=1), later_end):
        assert holiday.step(later, home=False) == []
        assert holiday.current(later) is None, "the calendar's holiday under it does not take over"


def test_a_calendar_holiday_ended_by_someone_home_does_not_come_back_at_the_next_read() -> None:
    span = Span(START, END)
    holiday = _calendar(span)
    holiday.step(WARMUP_FROM, home=True)
    assert holiday.done == {span}
    holiday.read((span,), WARMUP_FROM + timedelta(minutes=15))
    assert holiday.target(WARMUP_FROM + timedelta(minutes=15)) is None


def test_a_later_calendar_holiday_survives_someone_home_in_an_earlier_ones_warmup() -> None:
    """H5: someone home during the warm-up ends every holiday in effect, and only those: the next
    one in the calendar stays planned, comes back at the next read, and acts from its start."""
    first, later = Span(START, END), Span(END + timedelta(days=5), END + timedelta(days=12))
    holiday = _calendar(first, later)
    assert holiday.step(WARMUP_FROM, home=True) != []
    assert holiday.done == {first}
    assert holiday.target(WARMUP_FROM) is None
    holiday.read((first, later), WARMUP_FROM + timedelta(minutes=15))
    shown = holiday.shown(WARMUP_FROM + timedelta(minutes=15))
    assert shown is not None
    assert (shown.span, shown.phase) == (later, Phase.PLANNED)
    assert holiday.target(later.start) == HOLIDAY
    assert holiday.step(later.end - DEFAULT_WARMUP_LEAD, home=False) != []
    assert holiday.target(later.end - DEFAULT_WARMUP_LEAD) == WARMUP


def test_a_new_event_with_the_end_of_one_ended_early_counts_as_ended_until_its_end_moves() -> None:
    """H5, as the README and the concept describe it: a holiday is known by its end, so a new,
    separate event that ends at exactly the same moment as one ended early never acts and is not
    shown as planned; moved by a minute, it acts."""
    holiday = _calendar(Span(START, END))
    assert holiday.end_now(START + timedelta(hours=1))
    renewed = Span(START + timedelta(days=2), END)
    holiday.read((renewed,), START + timedelta(days=1))
    assert holiday.shown(START + timedelta(days=1)) is None
    assert holiday.target(renewed.start) is None
    moved = Span(renewed.start, END + MIN)
    holiday.read((moved,), START + timedelta(days=1))
    shown = holiday.shown(START + timedelta(days=1))
    assert shown is not None
    assert (shown.span, shown.phase) == (moved, Phase.PLANNED)
    assert holiday.target(moved.start) == HOLIDAY


def test_a_calendar_holiday_first_seen_after_its_end_does_nothing() -> None:
    """H9: a holiday in the past does nothing, also from the calendar."""
    holiday = _calendar()
    holiday.read((Span(START, END),), END + timedelta(minutes=30))
    assert holiday.target(END + timedelta(minutes=30)) is None
    assert holiday.step(END + timedelta(minutes=30), home=False) == []


def test_a_calendar_holiday_known_before_its_end_keeps_its_warmup_after_it() -> None:
    holiday = _calendar()
    holiday.read((Span(START, END),), START)
    holiday.read((Span(START, END),), END + timedelta(minutes=30))
    assert holiday.target(END + timedelta(minutes=30)) == WARMUP


def test_the_calendars_next_holiday_is_shown_as_planned() -> None:
    first, second = Span(START, END), Span(END + timedelta(days=30), END + timedelta(days=40))
    holiday = _calendar(first, second)
    shown = holiday.shown(OVER)
    assert shown is not None
    assert (shown.span, shown.phase, shown.source) == (second, Phase.PLANNED, Source.CALENDAR)
    assert holiday.shown(second.end + timedelta(days=1)) is None


def test_another_calendar_or_title_forgets_what_was_read() -> None:
    holiday = _calendar(Span(START, END))
    holiday.done = {Span(START, END)}
    holiday.configure(HolidayConfig(calendar="calendar.holidays", wait_after_end=timedelta(0)))
    assert holiday.spans == (Span(START, END),)
    holiday.configure(HolidayConfig(calendar="calendar.holidays", title="Urlaub"))
    assert not holiday.spans
    assert not holiday.done


# --- Changes of the clocks to and from summer time (H10) ---------------------------------------

UTC_ZONE = ZoneInfo("UTC")


def _over_the_change(source: str, end: str, config: HolidayConfig) -> Holiday:
    """A holiday from ten days before ``end`` to midnight before ``end``, from either source."""
    holiday = Holiday(config, ZONE)
    first = (date.fromisoformat(end) - timedelta(days=10)).isoformat()
    if source == "dashboard":
        holiday.set_start(datetime.fromisoformat(first).replace(tzinfo=ZONE))
        holiday.set_end(datetime.fromisoformat(end).replace(tzinfo=ZONE))
        holiday.arm(True, datetime.fromisoformat(first).replace(tzinfo=ZONE) - timedelta(days=1))
    else:
        events = [{"summary": "Holiday", "start": first, "end": end}]
        holiday.read(calendar_spans(events, "Holiday", ZONE), START)
    return holiday


@pytest.mark.parametrize("source", ["dashboard", "calendar"])
def test_the_lead_is_real_hours_across_the_change_to_summer_time(source: str) -> None:
    """The clocks go from 02:00 to 03:00 on 31 March 2030. A holiday that ends at midnight before
    1 April, with a lead of 24 hours, warms up from 23:00 on 30 March: 24 real hours, not 23."""
    holiday = _over_the_change(source, "2030-04-01", HolidayConfig(calendar="calendar.holidays"))
    holiday.warmup_lead = timedelta(hours=24)
    begins = datetime(2030, 3, 30, 22, 0, tzinfo=UTC_ZONE)  # 23:00 local, winter time
    assert holiday.target(begins - MIN) == HOLIDAY
    assert holiday.target(begins) == WARMUP
    end = datetime(2030, 4, 1, tzinfo=ZONE)
    assert end.timestamp() - begins.timestamp() == 24 * 3600


@pytest.mark.parametrize("source", ["dashboard", "calendar"])
def test_the_wait_is_real_hours_across_the_change_to_winter_time(source: str) -> None:
    """The clocks go from 03:00 back to 02:00 on 27 October 2030. A holiday that ends at midnight
    before 27 October, waiting 4 hours, is over at 03:00 winter time: 4 real hours, not 5."""
    config = HolidayConfig(calendar="calendar.holidays", wait_after_end=timedelta(hours=4))
    holiday = _over_the_change(source, "2030-10-27", config)
    over = datetime(2030, 10, 27, 2, 0, tzinfo=UTC_ZONE)  # 03:00 local, winter time
    assert holiday.target(over - MIN) == WARMUP
    assert holiday.target(over) is None
    assert holiday.step(over, home=False) == []
    end = datetime(2030, 10, 27, tzinfo=ZONE)
    assert over.timestamp() - end.timestamp() == 4 * 3600


# --- The calendar's events (H1) ---------------------------------------------------------------


def test_all_day_events_run_from_midnight_to_midnight_in_the_homes_zone() -> None:
    events = [{"summary": "Holiday", "start": "2030-01-10", "end": "2030-01-21"}]
    assert calendar_spans(events, None, ZONE) == (
        Span(datetime(2030, 1, 10, tzinfo=ZONE), datetime(2030, 1, 21, tzinfo=ZONE)),
    )


def test_timed_events_keep_their_offset_and_naive_ones_get_the_homes_zone() -> None:
    assert moment("2030-01-10T09:00:00+01:00", ZONE) == START
    assert moment("2030-01-10T08:00:00+00:00", ZONE) == START
    assert moment("2030-01-10T09:00:00", ZONE) == START
    assert moment("not a date", ZONE) is None
    assert moment(None, ZONE) is None


@pytest.mark.parametrize(
    "end",
    [
        "0001-01-01",  # local midnight before year 1 begins in UTC
        "0001-01-01T00:10:00",
        "9999-12-31T23:30:00-01:00",  # after the last moment a date can have in UTC
        "9999-12-31T23:00:00+00:00",  # the wait added to it would overflow
        "3000-01-01T00:00:00+00:00",  # later than a stored moment may be (H8)
        "1999-12-31T12:00:00+00:00",  # earlier than a stored moment may be
    ],
)
def test_an_event_dated_out_of_range_is_left_out_and_the_read_goes_on(end: str) -> None:
    """A date at the edge of what a date can have would overflow in the conversion to UTC, or when
    the wait is added to its end, and fail every read and evaluation; it is left out instead, and
    the other events still count."""
    assert moment(end, ZONE) is None
    events = [
        {"summary": "Holiday", "start": "0001-01-01", "end": end},
        {"summary": "Holiday", "start": "2030-01-01", "end": end},
        {"summary": "Holiday", "start": START.isoformat(), "end": END.isoformat()},
    ]
    holiday = Holiday(HolidayConfig(calendar="calendar.holidays", title="Holiday"), ZONE)
    holiday.read(calendar_spans(events, "Holiday", ZONE), START - timedelta(days=1))
    assert holiday.spans == (Span(START, END),)
    assert holiday.step(WARMUP_FROM, home=False) != []
    assert holiday.target(WARMUP_FROM) == WARMUP


def test_the_title_filters_case_ignored_and_overlapping_or_touching_events_merge() -> None:
    events = [
        {"summary": "Ski HOLIDAY", "start": "2030-01-10T09:00:00+01:00", "end": "2030-01-15"},
        {"summary": "holiday, part two", "start": "2030-01-15", "end": "2030-01-20T15:00:00+01:00"},
        {"summary": "Dentist", "start": "2030-01-12T10:00:00+01:00", "end": "2030-01-25"},
        {"summary": "Holiday", "start": "2030-02-01", "end": "2030-01-31"},  # ends before start
        {"start": "2030-03-01", "end": "2030-03-02"},  # no title
        "not an event",
    ]
    assert calendar_spans(events, "holiday", ZONE) == (Span(START, END),)
    every = calendar_spans(events, None, ZONE)
    assert every == (
        Span(START, datetime(2030, 1, 25, tzinfo=ZONE)),
        Span(datetime(2030, 3, 1, tzinfo=ZONE), datetime(2030, 3, 2, tzinfo=ZONE)),
    )
    assert calendar_spans("no list", None, ZONE) == ()


@pytest.mark.parametrize("home", [True, False])
def test_a_merged_holiday_keeps_its_end_and_what_was_told_when_its_first_event_drops_out(
    home: bool,
) -> None:
    """Two events that touch are one holiday (H1). A later read, from ``wait_after_end`` ago, no
    longer holds the first; the holiday is known by its end, so one ended by someone home stays
    ended, and a warm-up told is not told again."""
    first = {"summary": "Holiday", "start": START.isoformat(), "end": "2030-01-15T00:00:00+01:00"}
    second = {"summary": "Holiday", "start": "2030-01-15T00:00:00+01:00", "end": END.isoformat()}
    holiday = Holiday(HolidayConfig(calendar="calendar.holidays", title="Holiday"), ZONE)
    holiday.read(calendar_spans([first, second], "Holiday", ZONE), START - timedelta(days=1))
    assert holiday.spans == (Span(START, END),)
    assert len(holiday.step(WARMUP_FROM, home)) == 1
    later = WARMUP_FROM + timedelta(hours=1)
    holiday.read(calendar_spans([second], "Holiday", ZONE), later)
    assert holiday.spans == (Span(datetime(2030, 1, 15, tzinfo=ZONE), END),)
    assert holiday.step(later, home=False) == [], "told once"
    assert holiday.target(later) == (None if home else WARMUP)


# --- Changes on the dashboard (H9) ------------------------------------------------------------


def test_switching_on_needs_both_dates() -> None:
    holiday = Holiday(HolidayConfig(), ZONE)
    with pytest.raises(Refused) as refused:
        holiday.arm(True, START)
    assert refused.value.key == "holiday_dates_missing"
    holiday.set_start(START)
    with pytest.raises(Refused):
        holiday.arm(True, START)
    assert not holiday.armed


def test_an_end_before_the_start_is_refused() -> None:
    holiday = Holiday(HolidayConfig(), ZONE)
    holiday.set_start(END)
    holiday.set_end(START)  # while off, the dates may pass through any order
    with pytest.raises(Refused) as refused:
        holiday.arm(True, START - timedelta(days=1))
    assert refused.value.key == "holiday_end_before_start"
    assert refused.value.placeholders == {"start": "2030-01-20 15:00", "end": "2030-01-10 09:00"}
    assert not holiday.armed


def test_while_on_a_date_that_puts_the_end_before_the_start_is_refused() -> None:
    holiday = _armed()
    with pytest.raises(Refused) as refused:
        holiday.set_end(START)
    assert refused.value.key == "holiday_end_before_start"
    with pytest.raises(Refused):
        holiday.set_start(END + MIN)
    assert (holiday.start, holiday.end, holiday.armed) == (START, END, True)


def test_a_holiday_whose_end_is_past_cannot_be_switched_on() -> None:
    """H9: a holiday in the past does nothing."""
    holiday = Holiday(HolidayConfig(), ZONE)
    holiday.set_start(START)
    holiday.set_end(END)
    with pytest.raises(Refused) as refused:
        holiday.arm(True, END)
    assert refused.value.key == "holiday_over"
    assert refused.value.placeholders == {"end": "2030-01-20 15:00"}
    assert holiday.target(END) is None
    holiday.arm(True, END - MIN)
    assert holiday.target(END - MIN) == WARMUP


def test_switching_off_ends_the_dashboards_holiday_at_once() -> None:
    holiday = _armed()
    holiday.arm(False, START + timedelta(days=1))
    assert holiday.target(START + timedelta(days=1)) is None


# --- The state file (H8) ----------------------------------------------------------------------


def test_everything_set_survives_a_restart() -> None:
    holiday = _calendar(Span(START, END), Span(END + timedelta(days=30), END + timedelta(days=31)))
    holiday.set_start(START)
    holiday.set_end(END)
    holiday.arm(True, START - timedelta(days=1))
    holiday.temperature, holiday.warmup = 9.5, False
    holiday.warmup_lead = timedelta(hours=3, minutes=30)
    holiday.done = {Span(START, END)}
    holiday.told = {Span(START, END)}
    holiday.entered = {Span(START, END)}
    holiday.begun = {Span(WARMUP_FROM, END)}
    again = Holiday(holiday.config, ZONE)
    again.restore(holiday.to_dict())
    assert again.to_dict() == holiday.to_dict()
    assert (again.armed, again.start, again.end, again.spans) == (True, START, END, holiday.spans)


@pytest.mark.parametrize(
    "data",
    [
        None,
        "nonsense",
        {"temperature": "9", "warmup_lead": 10**9, "warmup": "yes", "begun": "yes"},
        {"temperature": float("nan"), "begun": [["yesterday", "2030-01-20T15:00:00+01:00"], 5]},
        {"armed": True, "start": "2030-01-10T09:00:00+01:00", "end": None},
        {"armed": True, "start": "2030-01-10T09:00:00", "end": "2030-01-20T15:00:00"},
        {"armed": True, "start": "1999-01-10T09:00:00+01:00", "end": "2030-01-20T15:00:00+01:00"},
        {"spans": [["2030-01-20T15:00:00+01:00", "2030-01-10T09:00:00+01:00"]], "calendar": None},
    ],
)
def test_a_state_file_that_cannot_be_real_leaves_the_defaults(data: object) -> None:
    holiday = Holiday(HolidayConfig(), ZONE)
    holiday.restore(data)
    assert holiday.temperature == 8.0
    assert holiday.begun == set()
    assert (holiday.warmup, holiday.warmup_lead) == (True, timedelta(hours=7))
    assert not holiday.armed
    assert holiday.spans == ()


def test_stored_temperatures_are_kept_as_they_were() -> None:
    """Work package 48: what the thermostats accept limits them once they have reported, not the
    restore; 4 and 32 °C are offered in a home of 4 to 35 °C thermostats."""
    holiday = Holiday(HolidayConfig(), ZONE)
    holiday.restore({"temperature": 4.0})
    assert holiday.temperature == 4.0
    holiday.restore({"temperature": 32})
    assert holiday.temperature == 32.0


def test_a_state_file_of_the_release_before_is_read() -> None:
    """It holds a warm-up temperature, which is no more, and not that a holiday or a warm-up has
    begun."""
    holiday = _armed()
    before = {**holiday.to_dict(), "warmup_temperature": 26.0, "temperature": 12.0}
    del before["begun"], before["entered"]
    again = Holiday(HolidayConfig(), ZONE)
    again.restore(before)
    assert again.to_dict() == {**holiday.to_dict(), "temperature": 12.0}
    assert again.target(WARMUP_FROM) == WARMUP


def test_what_was_read_of_another_calendar_is_not_restored() -> None:
    holiday = _calendar(Span(START, END))
    data = holiday.to_dict()
    other = Holiday(HolidayConfig(calendar="calendar.other"), ZONE)
    other.restore(data)
    assert other.spans == ()
    same = Holiday(HolidayConfig(calendar="calendar.holidays"), ZONE)
    same.restore(data)
    assert same.spans == (Span(START, END),)


def test_which_holidays_have_begun_is_forgotten_with_their_calendar_and_their_age() -> None:
    holiday = _calendar(Span(START, END))
    holiday.step(START, home=True)
    holiday.configure(HolidayConfig(calendar="calendar.holidays", wait_after_end=MIN))
    assert holiday.entered == {Span(START, END)}, "the same calendar"
    other = Holiday(HolidayConfig(calendar="calendar.other"), ZONE)
    other.restore(holiday.to_dict())
    assert other.entered == set()
    holiday.step(END + MIN + FORGET_AFTER, home=False)
    assert holiday.entered == set()
    holiday.entered = {Span(START, END)}
    holiday.configure(HolidayConfig(calendar="calendar.other"))
    assert holiday.entered == set()


def test_holidays_long_over_are_forgotten() -> None:
    holiday = _armed()
    holiday.step(WARMUP_FROM, home=True)
    assert holiday.told == {Span(START, END)}
    holiday.step(OVER + FORGET_AFTER - MIN, home=False)
    assert holiday.told == {Span(START, END)}
    holiday.step(OVER + FORGET_AFTER, home=False)
    assert holiday.told == set()
