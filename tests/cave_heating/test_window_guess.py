"""Rules W13 to W20 of concept section 5.10, in the pure module with simulated time.

``Home`` plays the controller: it tells the guess every state of a room's temperature and
humidity sensors with the time it was stamped, evaluates after each and once a minute (the
controller's timer, W14), and keeps what was sent. A room's dew point is set through its humidity
at 20 °C, so that a test speaks in dew points. Times are local times in Europe/Berlin. The home's
recorded airings run through the same module in ``test_window_guess_recordings.py``; in Home
Assistant it runs in ``test_window_guess_ha.py`` and on the FRITZ! home in ``tests/fritz_home``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_heating import window_guess
from custom_components.cave_heating.mould import MAGNUS_B, MAGNUS_C, assess, dew_point
from custom_components.cave_heating.window_guess import (
    ASK,
    TITLE,
    GuessRoom,
    WindowGuess,
    guessed,
    reading,
    weighted_median,
)
from custom_components.cave_heating.window_reminder import (
    Conditions,
    Message,
    OtherRoom,
    WindowReminderConfig,
    sources,
)

ZONE = ZoneInfo("Europe/Berlin")
MIN = timedelta(minutes=1)
SEC = timedelta(seconds=1)
# A Monday in December, 07:12 local time.
START = datetime(2026, 12, 7, 7, 12, tzinfo=ZONE)
T = "sensor.bad_temperature"
H = "sensor.bad_humidity"
T2 = "sensor.flur_temperature"
H2 = "sensor.flur_humidity"
BAD = GuessRoom("bathroom", "Bad", T, H)
HALLWAY = GuessRoom("hallway", "Flur", T2, H2, heating=False)
GUESS = WindowReminderConfig(guess=True)
KEY = "window_bathroom"
STALE = timedelta(hours=3)
AIR = 20.0  # °C: the room's temperature while a test moves its dew point


def humidity(dew: float, temperature: float = AIR) -> float:
    """The relative humidity in % that gives the dew point ``dew`` at ``temperature`` (Magnus)."""
    return 100 * math.exp(
        MAGNUS_B * dew / (MAGNUS_C + dew) - MAGNUS_B * temperature / (MAGNUS_C + temperature)
    )


class Home:
    """The controller's part, on simulated time."""

    def __init__(
        self,
        *rooms: GuessRoom,
        config: WindowReminderConfig = GUESS,
        start: datetime = START,
        outdoor: float | None = 3.0,
        dew: float | None = 10.0,
        reports: bool = True,
    ) -> None:
        self.rooms = rooms if rooms else (BAD,)
        self.config = config
        self.now = start.astimezone(UTC)
        self.start = self.now
        self.guess = WindowGuess(config, self.rooms, STALE)
        self.conditions = Conditions(outdoor=outdoor)
        self.switch_on = True
        # Whether the sensors' devices report while their readings stand still (section 5.4).
        self.reports = reports
        self.messages: list[tuple[datetime, Message]] = []
        if dew is not None:
            for room in self.rooms:
                self.set(room.temperature_sensor, AIR, evaluate=False)
                self.set(room.humidity_sensor, humidity(dew))
        else:
            self.evaluate()

    # --- what the controller does -------------------------------------------------------------

    def evaluate(self) -> None:
        heard = (
            {
                sensor: self.now
                for room in self.rooms
                for sensor in (room.temperature_sensor, room.humidity_sensor)
            }
            if self.reports
            else {}
        )
        for message in self.guess.step(
            self.now, self.conditions, switch_on=self.switch_on, heard=heard
        ):
            self.messages.append((self.now, message))

    def set(
        self,
        entity_id: str,
        value: float | str | None,
        *,
        stamp: datetime | None = None,
        evaluate: bool = True,
    ) -> None:
        """A sensor's new state, stamped now or at ``stamp``, then an evaluation."""
        state = None if value is None else str(value)
        self.guess.observe(entity_id, state, self.now if stamp is None else stamp)
        if evaluate:
            self.evaluate()

    def dew(self, value: float, room: GuessRoom = BAD) -> None:
        """The room's dew point becomes ``value`` at 20 °C: one new humidity state."""
        self.set(room.humidity_sensor, humidity(value))

    def change(self, **conditions: Any) -> None:
        self.conditions = replace(self.conditions, **conditions)
        self.evaluate()

    def advance(self, delta: timedelta) -> None:
        """Move on by ``delta``, evaluating at every deadline on the way (the timer)."""
        end = self.now + delta
        while (deadline := self.guess.next_deadline(self.now)) is not None and deadline <= end:
            self.now = deadline
            self.evaluate()
        self.now = end
        self.evaluate()

    def to(self, minutes: float) -> None:
        """Move on to ``minutes`` after the start."""
        self.advance(self.start + timedelta(minutes=minutes) - self.now)

    def fall(
        self, by: float, over: timedelta, *, every: timedelta = MIN, room: GuessRoom = BAD
    ) -> None:
        """The dew point falls evenly by ``by`` over ``over``, one state every ``every``."""
        track = self.guess.tracks[room.id]
        start = track.held[-1][1]
        steps = int(over / every)
        for step in range(1, steps + 1):
            self.advance(every)
            self.dew(start - by * step / steps, room)

    def reload(self, *rooms: GuessRoom, config: WindowReminderConfig | None = None) -> None:
        """A reload with these rooms guessed for; the controller then reads every sensor."""
        self.rooms = rooms
        self.config = config if config is not None else self.config
        self.guess.configure(self.config, rooms, STALE)
        self.messages.extend((self.now, message) for message in self.guess.drain())
        self.evaluate()

    # --- what was sent ------------------------------------------------------------------------

    def pushed(self, key: str = KEY) -> list[tuple[float, str]]:
        """The minutes after the start and the texts sent under ``key``."""
        return [
            ((at - self.start) / MIN, message.message)
            for at, message in self.messages
            if message.key == key and message.message is not None
        ]

    def minutes(self, key: str = KEY) -> list[float]:
        return [minutes for minutes, _text in self.pushed(key)]

    def removed(self, key: str = KEY) -> list[float]:
        return [
            (at - self.start) / MIN
            for at, message in self.messages
            if message.key == key and message.message is None
        ]

    def opening(self, room: GuessRoom = BAD) -> Any:
        return self.guess.tracks[room.id].opening


# --- W13: the sources ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Room:
    """A room of heating.yaml, as ``sources`` and ``guessed`` read it."""

    id: str
    name: str
    windows: tuple[str, ...] = ()
    window_detection: tuple[str, ...] = ()
    window_reminder: bool = True
    temperature_sensor: str | None = T
    humidity_sensor: str | None = H


@dataclass(frozen=True)
class Watched:
    """A room of ``watched_rooms``."""

    id: str
    name: str
    temperature_sensor: str = T2
    humidity_sensor: str | None = H2
    window_reminder: bool = True


DETECTED = "binary_sensor.bad_heizung_open_window_detected"


def test_a_room_with_both_sensors_and_no_contact_is_guessed_for_and_a_watched_room_too() -> None:
    rooms = [Room("bathroom", "Bad")]
    assert guessed(GUESS, rooms, [Watched("hallway", "Flur")]) == (BAD, HALLWAY)


def test_without_guess_true_no_room_is_guessed_for() -> None:
    assert guessed(WindowReminderConfig(), [Room("bathroom", "Bad")], [Watched("x", "X")]) == ()


@pytest.mark.parametrize(
    "room",
    [
        Room("bathroom", "Bad", windows=("binary_sensor.bad_fenster_window",)),
        Room("bathroom", "Bad", window_reminder=False),
        Room("bathroom", "Bad", humidity_sensor=None),
        Room("bathroom", "Bad", temperature_sensor=None),
    ],
    ids=["a contact", "window_reminder false", "no humidity sensor", "no room sensor"],
)
def test_a_room_with_a_contact_left_out_or_without_both_sensors_is_never_guessed_for(
    room: Room,
) -> None:
    assert guessed(GUESS, [room], []) == ()


@pytest.mark.parametrize(
    ("watched", "others"),
    [
        (Watched("hallway", "Flur", window_reminder=False), ()),
        (Watched("hallway", "Flur", humidity_sensor=None), ()),
        (Watched("hallway", "Flur"), (OtherRoom("hallway", "Flur", ("binary_sensor.x",)),)),
    ],
    ids=["window_reminder false", "no humidity sensor", "a contact in other_rooms"],
)
def test_a_watched_room_left_out_without_humidity_or_with_a_contact_is_never_guessed_for(
    watched: Watched, others: tuple[OtherRoom, ...]
) -> None:
    config = replace(GUESS, other_rooms=others)
    assert guessed(config, [], [watched]) == ()


def test_an_entry_of_other_rooms_alone_has_nothing_to_guess_from() -> None:
    config = replace(GUESS, other_rooms=(OtherRoom("main_bathroom", "Badezimmer", ("b.x",)),))
    assert guessed(config, [], []) == ()


def test_the_guess_comes_before_the_thermostats_detection_and_the_contact_before_both() -> None:
    """W13: contacts, else the guess, else (with ``detection: true``) the detection."""
    room = Room("bathroom", "Bad", window_detection=(DETECTED,))
    both = replace(GUESS, detection=True)
    assert sources(both, [room]) == ()
    assert guessed(both, [room], []) == (BAD,)
    # Without guess: true the detection is the room's source, as before W13.
    (source,) = sources(WindowReminderConfig(detection=True), [room])
    assert source.detection == (DETECTED,)
    # Without the humidity sensor there is nothing to guess from: the detection again.
    (source,) = sources(both, [replace(room, humidity_sensor=None)])
    assert source.detection == (DETECTED,)
    contact = replace(room, windows=("binary_sensor.bad_fenster_window",))
    (source,) = sources(both, [contact])
    assert source.contacts == ("binary_sensor.bad_fenster_window",)
    assert guessed(both, [contact], []) == ()


# --- W14: the readings, the dew point and the median --------------------------------------------


@pytest.mark.parametrize(
    ("kind", "state", "expected"),
    [
        ("temperature", "21.5", 21.5),
        ("temperature", "-45", -45.0),
        ("temperature", "60.1", None),
        ("temperature", "unavailable", None),
        ("temperature", "unknown", None),
        ("temperature", None, None),
        ("temperature", "nan", None),
        ("humidity", "100", 100.0),
        ("humidity", "0", None),
        ("humidity", "100.1", None),
        ("humidity", "inf", None),
    ],
)
def test_a_reading_is_known_by_the_mould_guards_rule(
    kind: str, state: str | None, expected: float | None
) -> None:
    assert reading(kind, state) == expected


def test_the_dew_point_is_the_mould_guards() -> None:
    home = Home(dew=None)
    home.set(T, 21.3, evaluate=False)
    home.set(H, 57.4)
    ((_, held),) = home.guess.tracks[BAD.id].held
    risk = assess(21.3, 57.4, 3.0, month=12, factor=0.7)
    assert risk is not None
    assert held == risk.dew_point == dew_point(21.3, 57.4)


def at(minutes: float) -> datetime:
    return START + timedelta(minutes=minutes)


def test_a_value_held_from_before_the_span_weighs_only_its_part_within_it() -> None:
    """12 held from 10 minutes before, 10 from 1 minute before: 4 minutes against 1."""
    held = ((at(-10), 12.0), (at(-1), 10.0))
    assert weighted_median(held, at(-5), at(0)) == 12.0
    # Held from 3 minutes before, 10 weighs 3 of the 5 minutes: it is the median.
    assert weighted_median(((at(-10), 12.0), (at(-3), 10.0)), at(-5), at(0)) == 10.0


def test_a_value_held_for_exactly_half_of_the_span_is_the_median_when_it_is_the_lower() -> None:
    assert weighted_median(((at(-5), 12.0), (at(-2.5), 10.0)), at(-5), at(0)) == 10.0
    assert weighted_median(((at(-5), 10.0), (at(-2.5), 12.0)), at(-5), at(0)) == 10.0


def test_a_moment_without_weight_takes_the_value_held_then() -> None:
    assert weighted_median(((at(-1), 12.0), (at(0), 10.0)), at(0), at(0)) == 10.0


def test_a_state_stamped_earlier_than_the_one_before_is_held_from_that_ones_time() -> None:
    """The clock stepped back by 2 minutes between two states: the second is held from the first
    one's time, and the first for no time at all; no time held is negative."""
    home = Home()  # 10.0 from 07:12
    home.to(10)
    home.set(H, humidity(11.0))
    home.set(H, humidity(9.0), stamp=home.now - 2 * MIN)
    track = home.guess.tracks[BAD.id]
    assert track.held[-1] == (home.now, pytest.approx(9.0))
    assert all(
        earlier[0] <= later[0]
        for earlier, later in zip(list(track.held), list(track.held)[1:], strict=False)
    )
    home.advance(3 * MIN)
    # 9.0 held 3 minutes of the 5; with 11.0 taken as held from 07:20, 9.0 would weigh 5.
    assert weighted_median(tuple(track.held), home.now - 5 * MIN, home.now) == pytest.approx(9.0)
    assert track.medians[-1][1] == pytest.approx(9.0)


def test_a_burst_of_a_minute_begins_nothing_and_held_for_ten_minutes_its_fall_is_a_door() -> None:
    """A person at the sensor: 2 K more for a minute does not reach the median, so its end is no
    fall; held for 10 minutes it does reach it, and the fall back from it is a fall of 2 K to the
    level before: a door's, which W14b does not take for a window's (``test_window_guess_door``)."""
    home = Home()
    home.to(30)
    home.dew(12.0)
    home.advance(MIN)
    home.dew(10.0)
    home.advance(30 * MIN)
    assert home.opening() is None
    assert max(median for _, median in home.guess.tracks[BAD.id].medians) == pytest.approx(10.0)
    home.dew(12.0)
    home.advance(10 * MIN)
    home.dew(10.0)
    home.advance(5 * MIN)
    assert max(median for _, median in home.guess.tracks[BAD.id].medians) == pytest.approx(12.0)
    assert home.opening() is None


# --- W14a: an opening begins ----------------------------------------------------------------------


def test_a_fall_by_guess_fall_within_guess_within_begins_an_opening_and_notifies() -> None:
    home = Home()
    home.to(30)
    home.fall(1.1, 20 * MIN)
    home.advance(5 * MIN)
    assert home.opening() is not None
    assert home.minutes() == [pytest.approx(30 + 20 + 3)]


def test_a_fall_short_of_guess_fall_by_a_tenth_begins_nothing() -> None:
    home = Home()
    home.to(30)
    home.fall(1.0, 20 * MIN)
    home.advance(60 * MIN)
    assert home.opening() is None
    assert home.messages == []


def test_the_same_fall_spread_over_longer_than_guess_within_begins_nothing() -> None:
    """1.1 K over 2 hours is 0.83 K within any 90 minutes."""
    home = Home()
    home.to(30)
    home.fall(1.1, 120 * MIN)
    home.advance(60 * MIN)
    assert home.opening() is None
    # The same over 80 minutes, within 90, does.
    home = Home()
    home.to(30)
    home.fall(1.1, 80 * MIN)
    home.advance(5 * MIN)
    assert home.opening() is not None


def test_the_keys_move_the_rule() -> None:
    """``guess_fall`` 0.8 begins on a fall of 0.9; ``guess_within`` 30 minutes misses a fall of
    1.1 K over 40 minutes, which 90 minutes catch."""
    home = Home(config=replace(GUESS, guess_fall=0.8))
    home.to(30)
    home.fall(0.9, 20 * MIN)
    home.advance(5 * MIN)
    assert home.opening() is not None
    home = Home(config=replace(GUESS, guess_within=timedelta(minutes=30)))
    home.to(30)
    home.fall(1.1, 40 * MIN)
    home.advance(10 * MIN)
    assert home.opening() is None


def test_a_fall_after_a_steady_spell_of_hours_without_a_state_begins_one() -> None:
    """Nothing written for four hours (the devices report, the readings stand still): the median
    evaluated once a minute holds the level, and a fall from it begins an opening."""
    home = Home()
    home.to(4 * 60)
    assert len(home.guess.tracks[BAD.id].held) == 1
    home.dew(8.5)
    home.advance(5 * MIN)
    assert home.opening() is not None
    assert home.opening().level == pytest.approx(10.0)


def test_the_minutes_count_from_the_last_moment_the_level_was_held() -> None:
    """12 °C held until 07:42 (its median until 07:44), then 11.5 (a fall of 0.5), then from 08:33
    10.8: the median falls to it at 08:36, 52 minutes after the level's last moment."""
    home = Home(dew=12.0)
    home.to(30)
    home.dew(11.5)
    home.to(81)
    home.dew(10.8)
    home.to(90)
    assert home.opening().level_at == START.astimezone(UTC) + 32 * MIN
    ((minutes, text),) = home.pushed()
    assert minutes == 84
    assert text == (
        "Bad: the air in the room has become drier, its dew point 1.2 K lower than 52 minutes "
        "ago, as when a window is open, and it is 3 °C outside. This is a guess from the room "
        "sensor: if a window is open, close it once the room is aired."
    )
    assert home.messages[0][1].title == TITLE == "Window may be open"
    assert home.messages[0][1].buttons == ()


def test_the_text_leaves_out_the_outdoor_clause_without_an_outdoor_temperature() -> None:
    home = Home(outdoor=None)
    home.to(30)
    home.dew(8.5)
    home.to(40)
    ((_, text),) = home.pushed()
    assert text == (
        "Bad: the air in the room has become drier, its dew point 1.5 K lower than 1 minute ago, "
        f"as when a window is open. {ASK}"
    )


def test_after_a_closing_only_the_reference_begins_anew() -> None:
    """The median keeps its readings: a new fall needs no fresh 5 minutes. The level before the
    closing no longer counts: from 12 to 10, up to 10.3 (closed), back to 10 is no new opening."""
    home = Home(dew=12.0)
    home.to(30)
    home.dew(10.0)
    home.to(40)
    assert home.opening() is not None
    home.dew(10.3)
    home.to(45)
    assert home.opening() is None
    home.dew(10.0)
    home.to(60)
    assert home.opening() is None, "the level of before the closing does not count"
    # A fall of 1.1 K from the new level, begun at once without 5 minutes of readings.
    home.dew(10.4)
    home.to(70)
    home.dew(9.2)
    home.advance(3 * MIN)
    assert home.opening() is not None
    assert home.opening().level == pytest.approx(10.4)


def test_a_start_keeps_nothing_and_begins_nothing_in_its_first_five_minutes() -> None:
    """W20: a new guess has no readings; the medians of the first 5 minutes count toward the
    level, but no opening begins before the median holds 5 minutes of readings."""
    home = Home(dew=12.0)
    home.dew(10.0)  # the same moment: the start's reading is 10
    home.to(4)
    assert home.opening() is None
    home = Home(dew=12.0)
    home.advance(MIN)
    home.dew(10.0)
    home.to(4.9)
    assert home.opening() is None
    assert home.guess.tracks[BAD.id].medians[0][1] == pytest.approx(12.0)
    home.to(5)
    assert home.opening() is not None
    assert home.opening().level == pytest.approx(12.0)


def test_a_reload_that_gives_the_guess_begins_anew_and_one_that_keeps_it_begins_nothing() -> None:
    home = Home(dew=12.0)
    home.to(30)
    home.dew(10.0)
    # A reload that keeps the room (another name only) in the middle of the fall.
    home.reload(replace(BAD, name="Bad oben"))
    home.to(35)
    assert home.opening() is not None, "the median and the level go on"
    # A room guessed for anew: nothing of before, nothing for 5 minutes.
    home = Home(HALLWAY, dew=12.0)
    home.to(30)
    home.reload(HALLWAY, BAD)
    home.set(T, AIR, evaluate=False)
    home.dew(12.0)
    home.advance(MIN)
    home.dew(10.0)
    home.advance(3 * MIN)
    assert home.opening() is None
    home.advance(MIN)
    assert home.opening() is not None
    # Other sensors: anew as well.
    moved = replace(BAD, humidity_sensor="sensor.bad_feuchte")
    home.reload(HALLWAY, moved)
    assert home.guess.tracks[BAD.id].begun is None
    assert home.removed() == home.minutes() == [35], "its notification goes"


# --- W15: closed ---------------------------------------------------------------------------------


def test_a_rise_of_guess_recover_above_the_lowest_ends_it_and_a_tenth_less_does_not() -> None:
    home = Home(dew=12.0)
    home.to(30)
    home.dew(10.0)
    home.to(35)
    home.dew(9.5)  # the lowest
    home.to(45)
    home.dew(9.7)  # 0.2 above it
    home.to(60)
    assert home.opening() is not None
    assert home.removed() == []
    home.dew(9.8)  # 0.3 above it, the median's from 62:30
    home.to(65)
    assert home.opening() is None
    assert home.removed() == [63]
    assert len(home.pushed()) == 1, "the closing is not pushed"


# --- W16: the notification ----------------------------------------------------------------------


def test_one_notification_per_opening() -> None:
    home = Home(dew=12.0)
    home.to(30)
    home.dew(10.0)
    home.to(60)
    home.dew(9.0)
    home.to(120)
    assert home.minutes() == [33]


@pytest.mark.parametrize(
    "holds",
    [
        {"outdoor": 15.0},
        {"summer_off": True},
        {"rooms_off": frozenset({"bathroom"})},
        "switch",
    ],
    ids=["outdoor at colder_than", "home mode off", "room switched off", "switch off"],
)
def test_an_opening_that_begins_while_w5_holds_it_back_sends_none_then_or_later(
    holds: dict[str, Any] | str,
) -> None:
    home = Home(dew=12.0)
    if holds == "switch":
        home.switch_on = False
    else:
        assert isinstance(holds, dict)
        home.change(**holds)
    home.to(30)
    home.dew(10.0)
    home.to(40)
    assert home.opening() is not None, "the opening goes on"
    home.switch_on = True
    home.change(outdoor=3.0, summer_off=False, rooms_off=frozenset())
    home.to(60)
    assert home.messages == []
    home.dew(10.5)
    home.to(70)
    assert home.opening() is None
    assert home.messages == [], "nothing to remove"


def test_a_watched_room_is_never_switched_off() -> None:
    home = Home(HALLWAY, dew=12.0)
    home.change(rooms_off=frozenset({"hallway"}))
    home.to(30)
    home.dew(10.0, HALLWAY)
    home.to(40)
    assert home.minutes("window_hallway") == [33]


def test_outdoor_just_below_colder_than_lets_it_through() -> None:
    home = Home(dew=12.0, outdoor=14.9)
    home.to(30)
    home.dew(10.0)
    home.to(40)
    assert home.minutes() == [33]
    assert "and it is 14.9 °C outside" in home.pushed()[0][1]


def test_a_shower_with_the_window_shut_whose_decay_stays_above_its_level_is_not_guessed() -> None:
    """Decision 6 of 16 December 2026, narrowed by W14b: the dew point rises by 6 K within 10
    minutes and decays with the window shut; a decay of 2 K, 1.1 K or more below the peak, ends
    above the level before the rise and is no window's. One of 3 K is: it is below the peak by
    ``guess_deep``."""
    for decay, guessed_as_window in ((2.0, False), (3.0, True)):
        home = Home(dew=8.0)
        home.to(30)
        for step in range(1, 11):
            home.advance(MIN)
            home.dew(8.0 + 0.6 * step)
        home.advance(10 * MIN)  # the peak, 14 °C, held
        home.fall(decay, 20 * MIN)
        home.advance(5 * MIN)
        assert (home.opening() is not None) is guessed_as_window
        assert len(home.pushed()) == int(guessed_as_window)
        if guessed_as_window:
            assert home.opening().level == pytest.approx(14.0)


def test_a_person_ends_a_guessed_opening_and_a_second_guess_notifies_only_after_30_minutes() -> (
    None
):
    """A person's 0.5 K during a guessed opening ends it and removes its notification; the room
    dries again and a second guess within 30 minutes of the first notification sends none, one
    after 30 minutes does."""
    home = Home(dew=12.0)
    home.to(30)
    home.dew(10.0)
    home.to(35)
    assert home.minutes() == [33]
    home.dew(10.5)  # someone comes in, the window still open
    home.to(40)
    assert home.opening() is None
    assert home.removed() == [38]
    home.dew(9.2)  # dried again: 1.3 K below 10.5
    home.to(45)
    assert home.opening() is not None
    assert home.minutes() == [33], "within 30 minutes of the first: none"
    home.dew(9.6)
    home.to(50)
    assert home.opening() is None
    assert home.removed() == [38], "nothing was shown, nothing is removed"
    # After 30 minutes the next one is notified.
    home.dew(10.8)
    home.to(70)
    home.dew(9.0)  # 1.8 K down, and 0.6 K below the 9.6 it rose from (W14b)
    home.to(75)
    assert home.minutes() == [33, 73]


# --- W17: not known ----------------------------------------------------------------------------


def falling_with_a_gap(gap: timedelta) -> Home:
    """12 °C for 30 minutes, the humidity unavailable for ``gap``, then the dew point at 10."""
    home = Home(dew=12.0)
    home.to(30)
    home.dew(11.6)
    home.advance(MIN)
    home.set(H, "unavailable")
    home.advance(gap)
    home.dew(10.0)
    return home


def test_a_gap_of_nine_minutes_keeps_the_history_and_the_guess_begins_as_without_it() -> None:
    home = falling_with_a_gap(9 * MIN)
    track = home.guess.tracks[BAD.id]
    assert track.begun == START.astimezone(UTC), "the history goes on"
    home.advance(3 * MIN)
    assert home.opening() is not None
    assert home.opening().level == pytest.approx(12.0)
    assert home.minutes() == [43]


def test_a_gap_of_ten_minutes_is_a_break_and_history_and_reference_begin_anew() -> None:
    home = falling_with_a_gap(10 * MIN)
    track = home.guess.tracks[BAD.id]
    assert track.begun == home.now
    home.advance(10 * MIN)
    assert home.opening() is None, "the level from before the break does not count"
    assert home.messages == []


def test_a_break_is_a_break_also_when_nothing_was_evaluated_during_it() -> None:
    """A reading back after 12 minutes with no evaluation between (the controller's timer held
    up): the history begins at its return, and the level from before does not count."""
    home = Home(dew=12.0)
    home.to(30)
    home.guess.observe(H, "unavailable", home.now)
    home.now += 12 * MIN
    home.dew(10.0)
    assert home.guess.tracks[BAD.id].begun == home.now
    home.advance(10 * MIN)
    assert home.opening() is None


def test_during_a_break_no_opening_begins_and_one_goes_on_through_it() -> None:
    home = Home(dew=12.0)
    home.to(30)
    home.dew(10.0)
    home.to(35)
    assert home.opening() is not None
    home.set(T, "unknown")
    home.to(80)
    assert home.opening() is not None, "it goes on through the break"
    assert home.removed() == []
    # The readings return with the window closed: judged once the median holds 5 minutes.
    home.set(T, AIR, evaluate=False)
    home.dew(10.5)
    home.to(84.9)
    assert home.opening() is not None
    home.to(85)
    assert home.opening() is None
    assert home.removed() == [85]


def test_a_stale_sensor_drops_the_opening_and_its_notification_without_a_message() -> None:
    home = Home(dew=12.0)
    home.to(30)
    home.dew(10.0)
    home.to(35)
    assert home.minutes() == [33]
    home.reports = False  # the device falls silent; its last reading stands
    home.to(35 + 179)
    assert home.opening() is not None
    home.to(35 + 181)
    assert home.opening() is None
    assert home.removed() == [35 + 180]
    assert home.minutes() == [33], "no message"
    # Heard from again, the readings begin anew: nothing for 5 minutes.
    home.reports = True
    home.dew(8.0)
    home.advance(4 * MIN)
    assert home.opening() is None


# --- W20: reloads --------------------------------------------------------------------------------


def test_a_room_that_loses_the_guess_ends_its_opening_and_its_notification_is_removed() -> None:
    home = Home(BAD, HALLWAY, dew=12.0)
    home.to(30)
    home.dew(10.0)
    home.dew(10.0, HALLWAY)
    home.to(35)
    assert home.minutes() == [33]
    home.reload(HALLWAY)
    assert home.removed() == [35]
    assert set(home.guess.tracks) == {HALLWAY.id}
    assert home.opening(HALLWAY) is not None, "the room that stays keeps its opening"
    messages = home.guess.close()
    assert messages == [Message("window_hallway", TITLE, None)]


def test_the_guess_evaluates_once_a_minute_and_not_without_a_room() -> None:
    home = Home()
    assert home.guess.next_deadline(home.now) == home.now + MIN
    assert WindowGuess(GUESS, (), STALE).next_deadline(home.now) is None


# --- the exact boundaries -------------------------------------------------------------------------
#
# The dew point is a float of the Magnus formula, so a fall is never exactly a key. Here it is the
# humidity's value itself, and the values are chosen so that the differences are exact in binary
# (12.0 - 10.75 is 1.25 exactly), so that each comparison is met with equality.

EXACT = replace(GUESS, guess_fall=1.25, guess_recover=0.25)


@pytest.fixture
def plain(monkeypatch: pytest.MonkeyPatch) -> None:
    """The room's dew point is its humidity reading."""
    monkeypatch.setattr(window_guess, "dew_point", lambda _temperature, value: value)


def exact_home(config: WindowReminderConfig = EXACT, *, outdoor: float | None = 3.0) -> Home:
    home = Home(config=config, dew=None, outdoor=outdoor)
    home.set(T, AIR, evaluate=False)
    home.set(H, 12.0)
    return home


def at_minute(home: Home, minutes: float) -> None:
    """Move to ``minutes`` after the start without evaluating on the way, then evaluate."""
    home.now = home.start + timedelta(minutes=minutes)
    home.evaluate()


def test_a_fall_of_exactly_guess_fall_begins_an_opening(plain: None) -> None:
    home = exact_home()
    at_minute(home, 10)
    home.set(H, 10.75)  # 1.25 below 12, from 10:00; the median is 10.75 from 12:30
    at_minute(home, 12.4)
    assert home.opening() is None
    at_minute(home, 12.5)
    assert home.opening() is not None


def test_a_fall_of_the_default_guess_fall_written_in_decimals_begins_an_opening(
    plain: None,
) -> None:
    """12.0 - 10.9 is 1.0999999999999996 in binary: still the 1.1 K of the default."""
    home = exact_home(GUESS)
    at_minute(home, 10)
    home.set(H, 10.9)
    at_minute(home, 12.5)
    assert home.opening() is not None


def test_a_rise_of_exactly_guess_recover_closes_it(plain: None) -> None:
    home = exact_home()
    at_minute(home, 10)
    home.set(H, 10.75)
    at_minute(home, 12.5)
    assert home.opening() is not None
    home.set(H, 11.0)  # 0.25 above the lowest, from 12:30; the median after 15:00
    at_minute(home, 15)
    assert home.opening() is not None, "at 15:00 each holds half, the lower counts"
    at_minute(home, 15.5)
    assert home.opening() is None


def test_the_level_held_exactly_guess_within_ago_still_counts(plain: None) -> None:
    """W14a's span is closed: [t - guess_within, t]. The level 12 was last held at 10:00; at 20:00,
    10 minutes later, the median is 10.75 for the first time."""
    home = exact_home(replace(EXACT, guess_within=timedelta(minutes=10)))
    at_minute(home, 10)
    home.set(H, 11.5)  # from 10:00: the median is 12 at 10:00 and 11.5 at 17:30
    at_minute(home, 17.5)
    assert home.opening() is None, "0.5 K below 12"
    home.set(H, 10.75)  # from 17:30: 11.5 and 10.75 each 2.5 minutes at 20:00, the lower counts
    at_minute(home, 20)
    assert home.opening() is not None
    assert home.opening().level == 12.0


def notified_twice(spacing_minutes: float) -> Home:
    """A guess notified at 12:30, closed at 16:00, and a second one ``spacing_minutes`` after
    the first notification."""
    home = exact_home()
    at_minute(home, 10)
    home.set(H, 10.75)
    at_minute(home, 12.5)
    home.set(H, 11.0)
    at_minute(home, 16)
    assert home.opening() is None
    second = 12.5 + spacing_minutes
    home.now = home.start + timedelta(minutes=second - 2.5)
    home.set(H, 9.75)  # 1.25 below 11.0; the median from 2.5 minutes later
    at_minute(home, second)
    assert home.opening() is not None
    return home


def test_a_second_notification_exactly_30_minutes_after_the_first_is_sent(plain: None) -> None:
    assert notified_twice(30).minutes() == [12.5, 42.5]
    assert notified_twice(29.5).minutes() == [12.5]


def test_the_30_minutes_count_from_the_last_notification_sent(plain: None) -> None:
    """An opening held back at 16 °C outside sends nothing and does not start the 30 minutes: a
    second opening 20 minutes later, at 14 °C, is notified."""
    home = exact_home(outdoor=16.0)
    at_minute(home, 10)
    home.set(H, 10.75)
    at_minute(home, 12.5)
    assert home.opening() is not None
    assert home.messages == []
    home.set(H, 11.0)
    at_minute(home, 16)
    assert home.opening() is None
    home.change(outdoor=14.0)
    home.now = home.start + timedelta(minutes=30)
    home.set(H, 9.75)
    at_minute(home, 32.5)
    assert home.minutes() == [32.5]


def test_a_reading_back_after_exactly_10_minutes_ends_a_break(plain: None) -> None:
    """Not known from 30:00 to 40:00, nothing evaluated between: a break, so the history begins at
    40:00."""
    home = exact_home()
    at_minute(home, 30)
    home.guess.observe(H, "unavailable", home.now)
    home.now = home.start + timedelta(minutes=40)
    home.set(H, 12.0)
    assert home.guess.tracks[BAD.id].begun == home.now


def test_from_the_tenth_minute_of_a_gap_no_new_median_is_held(plain: None) -> None:
    home = exact_home()
    at_minute(home, 30)
    home.set(T, "unknown")
    at_minute(home, 39)
    medians = home.guess.tracks[BAD.id].medians
    assert medians[-1][0] == home.now, "a short gap: the dew point held before goes on"
    at_minute(home, 40)
    assert medians[-1][0] == home.now - MIN, "a break from its tenth minute"


def test_the_minutes_ago_are_rounded_down(plain: None) -> None:
    """The level last held at 10:00, the opening beginning at 62:40: 52 minutes and 40 seconds,
    "52 minutes"."""
    home = exact_home()
    at_minute(home, 10)
    home.set(H, 11.5)
    at_minute(home, 20)
    home.now = home.start + timedelta(minutes=60, seconds=10)
    home.set(H, 10.75)
    at_minute(home, 62 + 40 / 60)
    ((_, text),) = home.pushed()
    assert "lower than 52 minutes ago" in text
