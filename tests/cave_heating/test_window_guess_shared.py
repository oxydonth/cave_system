"""Rule W16a of concept section 5.10: rooms that share their air.

Synthetic dew points, one state a minute at 20 °C, through the pure module: the rooms of a group
(``guess_shared``) are joined by an open passage, so the dry air of a window opened in one reaches
the others minutes later. An opening that begins in a room while another room of its group holds
it (a notified opening, or one that ended less than ``guess_shared_hold`` ago) is tracked but not
notified; it is notified later if it is still open when nothing holds it any more. Each test says
in its name what it asserts; the rooms are ``kitchen``, ``dining_room`` and ``study``.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from custom_components.cave_heating.mould import MAGNUS_B, MAGNUS_C
from custom_components.cave_heating.window_guess import GuessRoom, WindowGuess
from custom_components.cave_heating.window_reminder import Conditions, WindowReminderConfig

MIN = timedelta(minutes=1)
START = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
LEVEL = 8.0
LOW = 6.5
NAMES = {"kitchen": "Kitchen", "dining_room": "Dining Room", "study": "Study"}
ROOMS = tuple(
    GuessRoom(room, name, f"sensor.{room}_t", f"sensor.{room}_h") for room, name in NAMES.items()
)
PAIR = (("kitchen", "dining_room"),)
CLOSE_BY = "close it once the room is aired."


def humidity(dew: float) -> float:
    """The relative humidity in % that gives the dew point ``dew`` at 20 °C (Magnus)."""
    return 100 * math.exp(MAGNUS_B * dew / (MAGNUS_C + dew) - MAGNUS_B * 20 / (MAGNUS_C + 20))


class Home:
    """The rooms' sensors, one state a minute, from a warm start (30 minutes at the level)."""

    def __init__(
        self,
        groups: Sequence[Sequence[str]] = PAIR,
        *,
        rooms: Sequence[GuessRoom] = ROOMS[:2],
        hold: timedelta = timedelta(minutes=20),
        outdoor: float | None = 3.0,
        stale: timedelta = timedelta(hours=3),
        **keys: float,
    ) -> None:
        self.config = WindowReminderConfig(
            guess=True,
            guess_shared=tuple(tuple(group) for group in groups),
            guess_shared_hold=hold,
            **keys,
        )
        self.rooms = tuple(rooms)
        self.stale = stale
        self.guess = WindowGuess(self.config, self.rooms, stale, NAMES)
        self.dew = {room.id: LEVEL for room in self.rooms}
        self.outdoor = outdoor
        self.switch_on = True
        self.minute = 0
        self.sent: list[tuple[int, str, str | None]] = []
        self.run(30)

    def run(self, minutes: int, *, silent: Sequence[str] = (), gone: Sequence[str] = ()) -> None:
        """``minutes`` more minutes; a room in ``silent`` reports nothing (a dead sensor), one in
        ``gone`` reports its sensors unavailable."""
        for _ in range(minutes):
            now = START + self.minute * MIN
            heard = {}
            for room in self.rooms:
                if room.id in silent:
                    continue
                if room.id in gone:
                    self.guess.observe(room.temperature_sensor, "unavailable", now)
                    self.guess.observe(room.humidity_sensor, "unavailable", now)
                    continue
                self.guess.observe(room.temperature_sensor, "20", now)
                self.guess.observe(room.humidity_sensor, str(humidity(self.dew[room.id])), now)
                heard |= {room.temperature_sensor: now, room.humidity_sensor: now}
            conditions = Conditions(outdoor=self.outdoor)
            for message in self.guess.step(now, conditions, switch_on=self.switch_on, heard=heard):
                self.sent.append(
                    (self.minute, message.key.removeprefix("window_"), message.message)
                )
            self.minute += 1

    def set(self, **dews: float) -> None:
        self.dew.update(dews)

    def notified(self, room: str) -> list[int]:
        """The minutes a notification of the room was sent."""
        return [m for m, r, text in self.sent if r == room and text is not None]

    def removed(self, room: str) -> list[int]:
        return [m for m, r, text in self.sent if r == room and text is None]

    def texts(self, room: str) -> list[str]:
        return [text for _, r, text in self.sent if r == room and text is not None]


def first_opening(home: Home) -> int:
    """The kitchen's window opens at minute 30; returns the minute it is notified."""
    home.set(kitchen=LOW)
    home.run(5)
    (minute,) = home.notified("kitchen")
    return minute


# --- Without a group, as before ----------------------------------------------------------------


def test_without_a_group_each_room_is_notified_for_the_same_air() -> None:
    home = Home(groups=())
    first_opening(home)
    home.set(dining_room=LOW)
    home.run(10)
    assert len(home.notified("dining_room")) == 1  # the false guess the group is for


# --- A follow-up while the first opening is on ------------------------------------------------


def test_the_follow_up_during_the_first_opening_is_not_notified() -> None:
    home = Home()
    first_opening(home)
    home.run(5)
    home.set(dining_room=LOW)
    home.run(60)
    assert len(home.notified("kitchen")) == 1
    assert home.notified("dining_room") == []


def test_the_follow_up_is_notified_when_it_is_still_open_after_the_first_hold() -> None:
    home = Home()
    first_opening(home)
    home.run(5)
    home.set(dining_room=LOW)
    home.run(10)
    home.set(kitchen=LEVEL)  # the kitchen's window is closed
    home.run(5)
    (closed,) = [m for m, r, text in home.sent if r == "kitchen" and text is None]
    home.run(40)
    (minute,) = home.notified("dining_room")
    assert closed + 20 <= minute <= closed + 21  # at the end of the hold, not before
    assert home.removed("dining_room") == []


# --- A follow-up after the end of the first opening ---------------------------------------------


def test_a_follow_up_after_the_end_that_closes_within_the_hold_sends_nothing_ever() -> None:
    home = Home()
    first_opening(home)
    home.run(5)
    home.set(kitchen=LEVEL)
    home.run(5)  # the first opening ends
    home.set(dining_room=LOW)
    home.run(6)  # the follow-up begins, within the hold
    home.set(dining_room=LEVEL)
    home.run(60)
    assert len(home.notified("kitchen")) == 1
    assert home.notified("dining_room") == []
    assert home.removed("dining_room") == []  # nothing was sent, so nothing is removed


def test_a_follow_up_after_the_end_still_open_after_the_hold_is_notified_then() -> None:
    home = Home()
    first_opening(home)
    home.run(5)
    home.set(kitchen=LEVEL)
    home.run(5)
    (closed,) = home.removed("kitchen")
    home.set(dining_room=LOW)
    home.run(60)
    (minute,) = home.notified("dining_room")
    assert minute == closed + 20
    assert len(home.notified("kitchen")) == 1


def test_a_follow_up_begun_after_the_hold_is_notified_at_once() -> None:
    home = Home()
    first_opening(home)
    home.run(5)
    home.set(kitchen=LEVEL)
    home.run(5 + 21)
    home.set(dining_room=LOW)
    home.run(5)
    assert len(home.notified("dining_room")) == 1


def test_the_hold_is_the_keys_and_a_reload_changes_it_at_once() -> None:
    home = Home(hold=timedelta(minutes=1))
    first_opening(home)
    home.run(5)
    home.set(kitchen=LEVEL)
    home.run(5)
    (closed,) = home.removed("kitchen")
    home.set(dining_room=LOW)
    home.run(10)
    (minute,) = home.notified("dining_room")
    assert minute < closed + 8  # at its beginning: a hold of 20 minutes would have kept it back


# --- The other direction, the same step, who holds ----------------------------------------------


def test_the_dining_room_first_holds_the_kitchen() -> None:
    home = Home()
    home.set(dining_room=LOW)
    home.run(5)
    home.set(kitchen=LOW)
    home.run(30)
    assert len(home.notified("dining_room")) == 1
    assert home.notified("kitchen") == []


def test_two_openings_in_the_same_step_notify_the_first_in_the_file_only() -> None:
    home = Home()
    home.set(kitchen=LOW, dining_room=LOW)
    home.run(10)
    assert len(home.notified("kitchen")) == 1
    assert home.notified("dining_room") == []
    reverse = Home(rooms=(ROOMS[1], ROOMS[0]))
    reverse.set(kitchen=LOW, dining_room=LOW)
    reverse.run(10)
    assert len(reverse.notified("dining_room")) == 1
    assert reverse.notified("kitchen") == []


def test_a_notified_opening_in_a_third_room_holds_the_second_it_released() -> None:
    home = Home(groups=(("kitchen", "dining_room", "study"),), rooms=ROOMS)
    first_opening(home)
    home.set(dining_room=LOW, study=LOW)
    home.run(5)
    home.set(kitchen=LEVEL)
    home.run(5)
    (closed,) = home.removed("kitchen")
    home.run(40)
    assert home.notified("dining_room") == [closed + 20]
    assert home.notified("study") == []  # held by the dining room, now notified


# --- A held opening holds nobody ------------------------------------------------------------------


def test_an_opening_held_back_by_the_switch_holds_nobody() -> None:
    home = Home()
    home.switch_on = False
    first_opening_minutes = 5
    home.set(kitchen=LOW)
    home.run(first_opening_minutes)
    home.switch_on = True
    home.set(dining_room=LOW)
    home.run(10)
    assert home.notified("kitchen") == []
    assert len(home.notified("dining_room")) == 1


def test_an_opening_held_back_by_the_outdoor_temperature_holds_nobody() -> None:
    home = Home(outdoor=16.0)
    home.set(kitchen=LOW)
    home.run(5)
    home.outdoor = 3.0
    home.set(dining_room=LOW)
    home.run(10)
    assert home.notified("kitchen") == []
    assert len(home.notified("dining_room")) == 1


def test_an_opening_that_waits_holds_nobody_while_its_holder_is_gone() -> None:
    home = Home(groups=(("kitchen", "dining_room", "study"),), rooms=ROOMS)
    first_opening(home)
    home.set(dining_room=LOW)
    home.run(5)
    assert home.notified("dining_room") == []  # waiting
    # The kitchen leaves the guess at a reload: its opening ends, with no hold.
    rooms = ROOMS[1:]
    home.rooms = rooms
    home.guess.configure(home.config, rooms, home.stale, NAMES)
    home.dew["study"] = LOW
    home.run(1)
    # Both are open and nothing holds them: the first in the file is notified, the other waits.
    assert len(home.notified("dining_room")) == 1
    home.run(10)
    assert home.notified("study") == []


# --- Ungrouped rooms and the text --------------------------------------------------------------


def test_a_room_in_no_group_is_unaffected_and_its_text_is_as_before() -> None:
    home = Home(groups=PAIR, rooms=ROOMS)
    first_opening(home)
    home.set(study=LOW)
    home.run(5)
    (text,) = home.texts("study")
    assert text.startswith("Study: the air in the room has become drier, its dew point 1.5 K lower")
    assert text.endswith(
        "as when a window is open, and it is 3 °C outside. This is a guess from the room sensor: "
        "if a window is open, close it once the room is aired."
    )
    assert "here or in" not in text
    assert text == WindowGuess.text(
        ROOMS[2],
        1.5,
        timedelta(minutes=int(text.split("than ")[1].split(" minute")[0])),
        Conditions(outdoor=3.0),
    )


def test_a_grouped_room_names_the_others_in_its_last_sentence() -> None:
    home = Home()
    first_opening(home)
    (text,) = home.texts("kitchen")
    assert text.endswith(
        "This is a guess from the room sensor: if a window is open here or in Dining Room, "
        f"{CLOSE_BY}"
    )
    three = Home(groups=(("study", "kitchen", "dining_room"),), rooms=ROOMS)
    three.set(kitchen=LOW)
    three.run(5)
    (text,) = three.texts("kitchen")
    assert text.endswith(f"if a window is open here or in Study, Dining Room, {CLOSE_BY}")


def test_a_group_names_a_room_that_is_not_guessed_for() -> None:
    home = Home(groups=(("kitchen", "study"),), rooms=ROOMS[:1])
    home.set(kitchen=LOW)
    home.run(5)
    (text,) = home.texts("kitchen")
    assert "here or in Study," in text


def test_a_held_notification_tells_the_fall_and_the_time_as_they_are_when_it_goes_out() -> None:
    home = Home()
    first_opening(home)
    home.run(5)
    home.set(dining_room=LOW)
    home.run(5)
    home.set(kitchen=LEVEL)
    home.run(60)
    (minute,) = home.notified("dining_room")
    (text,) = home.texts("dining_room")
    ago = int(text.split("than ")[1].split(" minute")[0].replace(" hour", "").split(" and")[0])
    assert text.startswith("Dining Room: the air in the room has become drier, its dew point 1.")
    # Told as it is when it goes out: from the level held before the fall, not from the beginning
    # of the opening, which was 20 minutes before.
    assert abs(ago - (minute - 41)) <= 2
    assert text.endswith(f"if a window is open here or in Kitchen, {CLOSE_BY}")


# --- W5, the switch, the spacing and what is dropped ----------------------------------------------


def test_a_short_time_without_w5_while_an_opening_waits_loses_nothing() -> None:
    home = Home()
    first_opening(home)
    home.set(dining_room=LOW)
    home.run(5)
    home.switch_on = False
    home.run(1)
    home.switch_on = True
    home.outdoor = 16.0
    home.run(1)
    home.outdoor = 3.0
    home.set(kitchen=LEVEL)
    home.run(60)
    assert len(home.notified("dining_room")) == 1


def test_the_switch_off_when_the_waiting_opening_would_be_released_sends_nothing_ever() -> None:
    home = Home()
    first_opening(home)
    home.set(dining_room=LOW)
    home.run(5)
    home.set(kitchen=LEVEL)
    home.run(10)
    home.switch_on = False
    home.run(30)  # the hold ends in here
    home.switch_on = True
    home.run(30)
    assert home.notified("dining_room") == []


def test_warm_weather_when_the_waiting_opening_would_be_released_sends_nothing_ever() -> None:
    home = Home()
    first_opening(home)
    home.set(dining_room=LOW)
    home.run(5)
    home.set(kitchen=LEVEL)
    home.run(10)
    home.outdoor = 16.0
    home.run(30)
    home.outdoor = 3.0
    home.run(30)
    assert home.notified("dining_room") == []


def test_the_notification_of_the_room_still_open_is_kept_while_the_switch_is_off() -> None:
    home = Home()
    first_opening(home)
    home.switch_on = False
    home.set(dining_room=LOW)
    home.run(30)
    assert home.notified("dining_room") == []  # held by W5 whatever the group
    assert home.removed("kitchen") == []  # as before: the switch removes nothing


def test_an_opening_within_30_minutes_of_the_rooms_last_notification_is_never_notified() -> None:
    home = Home(hold=timedelta(minutes=1))
    home.set(dining_room=LOW)
    home.run(5)
    (first,) = home.notified("dining_room")
    home.set(dining_room=LEVEL)
    home.run(5)
    home.set(kitchen=LOW)
    home.run(4)  # the kitchen is notified, holding the dining room
    home.set(dining_room=LOW)
    home.run(5)
    assert home.notified("dining_room") == [first]  # W16: none within 30 minutes, and not later
    home.set(kitchen=LEVEL)
    home.run(10)  # the hold ends less than 30 minutes after the dining room's last notice
    assert home.notified("dining_room") == [first]


def test_a_dropped_notified_opening_holds_for_the_hold_from_the_drop() -> None:
    home = Home(stale=timedelta(minutes=45))
    first_opening(home)
    home.run(10)
    home.set(dining_room=LOW)
    home.run(5)
    # The kitchen's sensors fall silent: stale 45 minutes after their last report.
    home.run(60, silent=("kitchen",))
    (dropped,) = home.removed("kitchen")
    assert home.notified("dining_room") == []  # held until the drop
    home.run(30, silent=("kitchen",))
    assert home.notified("dining_room") == [dropped + 20]


def test_a_dropped_waiting_opening_sends_nothing() -> None:
    home = Home(stale=timedelta(minutes=45))
    first_opening(home)
    home.set(dining_room=LOW)
    home.run(5)
    home.run(60, silent=("dining_room",))
    assert home.notified("dining_room") == []
    assert home.removed("dining_room") == []


def test_a_restart_keeps_no_hold() -> None:
    home = Home()
    first_opening(home)
    home.run(5)
    home.set(kitchen=LEVEL)
    home.run(5)
    fresh = Home()  # a new guess: no history, no hold
    fresh.set(dining_room=LOW)
    fresh.run(5)
    assert len(fresh.notified("dining_room")) == 1


# --- A reload ------------------------------------------------------------------------------------


def test_a_reload_that_adds_the_group_holds_the_others_and_keeps_the_readings() -> None:
    home = Home(groups=())
    first_opening(home)
    held = replace(home.config, guess_shared=PAIR)
    home.config = held
    home.guess.configure(held, home.rooms, home.stale, NAMES)
    home.set(dining_room=LOW)
    home.run(30)
    assert home.notified("dining_room") == []  # begun at once: the readings were kept


def test_a_reload_that_dissolves_the_group_notifies_the_waiting_opening() -> None:
    home = Home()
    first_opening(home)
    home.set(dining_room=LOW)
    home.run(5)
    assert home.notified("dining_room") == []
    alone = replace(home.config, guess_shared=())
    home.guess.configure(alone, home.rooms, home.stale, NAMES)
    home.run(1)
    assert len(home.notified("dining_room")) == 1
    assert home.texts("dining_room")[0].endswith(
        "This is a guess from the room sensor: if a window is open, " + CLOSE_BY
    )


def test_a_reload_keeps_the_end_of_a_notified_opening_for_the_hold() -> None:
    home = Home()
    first_opening(home)
    home.run(5)
    home.set(kitchen=LEVEL)
    home.run(5)
    home.guess.configure(home.config, home.rooms, home.stale, NAMES)
    home.set(dining_room=LOW)
    home.run(8)
    assert home.notified("dining_room") == []


# --- The hold goes on whatever the holder does next ---------------------------------------------


def test_the_hold_goes_on_when_the_holder_dips_again_without_a_notification() -> None:
    home = Home(hold=timedelta(minutes=40))
    first_opening(home)
    home.run(2)
    home.set(kitchen=LEVEL)
    home.run(10)
    assert len(home.removed("kitchen")) == 1
    home.set(kitchen=LOW)  # within the 30 minutes of W16: begins, is not notified
    home.run(8)
    assert len(home.notified("kitchen")) == 1
    home.set(dining_room=LOW)  # begins within the hold, which an opening of the kitchen ends not
    home.run(5)
    home.set(dining_room=LEVEL)
    home.run(5)
    assert home.notified("dining_room") == []


# --- A break of a room that waits (W17) ---------------------------------------------------------


def _waiting_through_a_break(*, dining_after: float) -> tuple[Home, int]:
    """The dining room waits; its sensors are unavailable for 30 minutes, in which the kitchen
    closes and the hold ends; the dining room's air is ``dining_after`` when they return."""
    home = Home()
    first_opening(home)
    home.set(dining_room=LOW)
    home.run(5)
    assert home.notified("dining_room") == []
    home.set(kitchen=LEVEL)
    home.run(30, gone=("dining_room",))
    assert home.notified("dining_room") == []  # a break: nothing is judged in it
    home.set(dining_room=dining_after)
    ended = home.minute
    home.run(30)
    return home, ended


def test_a_window_closed_during_a_break_of_a_waiting_opening_sends_nothing() -> None:
    home, _ = _waiting_through_a_break(dining_after=LEVEL)
    assert home.notified("dining_room") == []
    assert home.removed("dining_room") == []


def test_a_window_still_open_after_the_break_is_notified_once_the_median_holds_5_minutes() -> None:
    home, ended = _waiting_through_a_break(dining_after=LOW)
    (minute,) = home.notified("dining_room")
    assert minute == ended + 5


# --- A late text never tells a fall that is gone ------------------------------------------------


def test_a_late_text_never_tells_a_fall_the_median_has_since_made_up() -> None:
    home = Home(guess_recover=3.0)  # the opening stays open when the air rises back by 1.5 K
    home.set(kitchen=4.0)
    home.run(5)
    home.set(dining_room=LOW)
    home.run(5)
    home.set(dining_room=LEVEL)  # back at the level, the opening not closed
    home.set(kitchen=LEVEL)
    home.run(60)
    (text,) = home.texts("dining_room")
    assert "its dew point 1.5 K lower than" in text
