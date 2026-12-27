"""Rules W1 to W11 of concept section 5.10, in the pure module with simulated time.

``Home`` plays the controller: it tells the reminder every state of a contact or a
``window_detection`` entity, evaluates after each and at every deadline the reminder names (the
controller's timer), and keeps what was sent. Times are local times in Europe/Berlin, so the clock
changes of 2027 (28 March) and 2026 (25 October) are real. In Home Assistant the same module runs in
``test_window_reminder_ha.py`` and on the FRITZ! home in ``tests/fritz_home``.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_heating import window_reminder
from custom_components.cave_heating.logic import RESTORED_TOLERANCE, contact_of
from custom_components.cave_heating.window_reminder import (
    AWAY_KEY,
    SNOOZE,
    TITLE,
    Button,
    Conditions,
    Message,
    OtherRoom,
    WindowReminder,
    WindowReminderConfig,
    room_key,
    sources,
)

ZONE = ZoneInfo("Europe/Berlin")
MIN = timedelta(minutes=1)
# A Monday in December, 07:12 local time.
START = datetime(2026, 12, 7, 7, 12, tzinfo=ZONE)
BAD = "binary_sensor.bad_fenster_window"
BAD_2 = "binary_sensor.bad_fenster_2_window"
MAIN = "binary_sensor.badezimmer_fenster_window"
DETECTED = "binary_sensor.bad_heizung_open_window_detected"
LIVING = "binary_sensor.wohnzimmer_fenster_window"
LIVING_DETECTED = "binary_sensor.wohnzimmer_heizung_open_window_detected"
MAIN_BATHROOM = OtherRoom("main_bathroom", "Badezimmer", (MAIN,))


@dataclass(frozen=True)
class Room:
    """A room of heating.yaml, as ``sources`` reads it."""

    id: str
    name: str
    windows: tuple[str, ...] = ()
    window_detection: tuple[str, ...] = ()
    window_reminder: bool = True


BATHROOM = Room("bathroom", "Bad", windows=(BAD,))


class Home:
    """The controller's part, on simulated time."""

    def __init__(
        self,
        *rooms: Room,
        config: WindowReminderConfig | None = None,
        start: datetime = START,
        outdoor: float | None = 3.0,
    ) -> None:
        self.config = config if config is not None else WindowReminderConfig()
        self.rooms = rooms if rooms else (BATHROOM,)
        self.now = start.astimezone(UTC)
        self.start = self.now
        self.reminder = WindowReminder(self.config, sources(self.config, self.rooms), ZONE)
        self.conditions = Conditions(outdoor=outdoor)
        self.messages: list[tuple[datetime, Message]] = []
        self.evaluate()

    # --- what the controller does -------------------------------------------------------------

    def evaluate(self) -> None:
        for message in self.reminder.step(self.now, self.conditions):
            self.messages.append((self.now, message))

    def set(self, entity_id: str, state: str | None, *, at_start: bool = False) -> None:
        """An entity's new state, then an evaluation, as a state event in the controller."""
        self.reminder.observe(entity_id, contact_of(state), self.now, at_start=at_start)
        self.evaluate()

    def change(self, **conditions: Any) -> None:
        """Something the reminder reads at an evaluation changed: an evaluation follows."""
        self.conditions = replace(self.conditions, **conditions)
        self.evaluate()

    def switch(self, on: bool) -> None:
        self.reminder.switch_on = on
        self.evaluate()

    def press(self, action: str) -> bool:
        """A button pressed on the phone (W12), then an evaluation, as the controller does."""
        changed = self.reminder.press(action, self.now)
        self.evaluate()
        return changed

    def advance(self, delta: timedelta) -> None:
        """Move on by ``delta``, evaluating at every deadline on the way (the timer)."""
        end = self.now + delta
        while (deadline := self.reminder.next_deadline(self.now)) is not None and deadline <= end:
            self.now = deadline
            self.evaluate()
        self.now = end
        self.evaluate()

    def to(self, minutes: float) -> None:
        """Move on to ``minutes`` after the start."""
        self.advance(self.start + timedelta(minutes=minutes) - self.now)

    def restart(
        self,
        stopped: timedelta,
        states: dict[str, str | None],
        kept: dict[str, Any] | None = None,
    ) -> None:
        """Stop, keep the state file (or start with ``kept`` as it), start again after
        ``stopped``, read every source."""
        kept = self.reminder.to_dict() if kept is None else kept
        self.now += stopped
        self.reminder = WindowReminder(self.config, sources(self.config, self.rooms), ZONE)
        self.reminder.restore(kept, self.now)
        for entity_id, state in states.items():
            self.reminder.observe(entity_id, contact_of(state), self.now, at_start=True)
        self.reminder.started(self.now)
        self.evaluate()

    # --- what was sent ------------------------------------------------------------------------

    def pushed(self, key: str = "window_bathroom") -> list[tuple[float, str]]:
        """The minutes after the start and the texts of what went to the phone under ``key``."""
        return [
            ((at - self.start).total_seconds() / 60, message.message)
            for at, message in self.messages
            if message.key == key and message.message is not None and message.copy
        ]

    def minutes(self, key: str = "window_bathroom") -> list[float]:
        return [minutes for minutes, _text in self.pushed(key)]

    def removed(self, key: str = "window_bathroom") -> list[float]:
        return [
            (at - self.start).total_seconds() / 60
            for at, message in self.messages
            if message.key == key and message.message is None
        ]

    def clear(self) -> None:
        self.messages.clear()


def opened(home: Home, entity_id: str = BAD) -> Home:
    """The contact closed, then opened at the start."""
    home.set(entity_id, "off")
    home.set(entity_id, "on")
    return home


# --- W1: the sources ----------------------------------------------------------------------------


def test_a_room_with_a_contact_and_a_detection_reminds_from_the_contact_only() -> None:
    room = Room("bathroom", "Bad", windows=(BAD,), window_detection=(DETECTED,))
    home = Home(room, config=WindowReminderConfig(detection=True))
    (source,) = sources(home.config, home.rooms)
    assert source.contacts == (BAD,)
    assert source.detection == ()
    home.set(BAD, "off")
    home.set(DETECTED, "off")
    home.set(DETECTED, "on")
    home.to(60)
    assert home.messages == [], "the thermostat's guess adds nothing next to a contact"
    home.set(BAD, "on")
    home.to(80)
    assert home.minutes() == [80]


def test_a_room_with_only_a_detection_never_reminds_while_detection_is_off() -> None:
    room = Room("bathroom", "Bad", window_detection=(DETECTED,))
    home = Home(room)
    assert sources(home.config, home.rooms) == ()
    home.set(DETECTED, "off")
    home.set(DETECTED, "on")
    home.to(120)
    assert home.messages == []


@pytest.mark.parametrize(
    "room",
    [
        Room("bathroom", "Bad"),
        Room("bathroom", "Bad", windows=(BAD,), window_reminder=False),
        Room("bathroom", "Bad", window_detection=(DETECTED,), window_reminder=False),
    ],
    ids=["neither", "contact but window_reminder false", "detection but window_reminder false"],
)
def test_a_room_with_neither_source_or_left_out_never_reminds(room: Room) -> None:
    home = Home(room, config=WindowReminderConfig(detection=True))
    assert sources(home.config, home.rooms) == ()
    home.set(BAD, "off")
    home.set(BAD, "on")
    home.set(DETECTED, "off")
    home.set(DETECTED, "on")
    home.to(120)
    assert home.messages == []
    assert home.reminder.covered() == []


def test_an_entry_of_other_rooms_reminds_as_a_room_does_and_is_never_switched_off() -> None:
    config = WindowReminderConfig(other_rooms=(MAIN_BATHROOM,))
    home = opened(Home(Room("living_room", "Wohnzimmer"), config=config), MAIN)
    # Not a room of heating.yaml: a room switched off by that id holds nothing back.
    home.change(rooms_off=frozenset({"main_bathroom"}))
    home.to(100)
    assert home.minutes("window_main_bathroom") == [20, 50, 80]
    assert home.pushed("window_main_bathroom")[0][1] == (
        "Badezimmer: a window has been open for 20 minutes, since 07:12, and it is 3 °C outside. "
        "Close it once the room is aired."
    )
    assert home.reminder.covered() == [], "W10 names rooms of heating.yaml only"


def test_the_covered_rooms_are_those_of_heating_yaml_with_a_source() -> None:
    config = WindowReminderConfig(detection=True, other_rooms=(MAIN_BATHROOM,))
    rooms = (
        Room("living_room", "Wohnzimmer", window_detection=(LIVING_DETECTED,)),
        Room("bedroom", "Schlafzimmer"),
        BATHROOM,
        Room("kitchen", "Küche", windows=("binary_sensor.kitchen",), window_reminder=False),
    )
    home = Home(*rooms, config=config)
    assert home.reminder.covered() == ["living_room", "bathroom"]
    home.reminder.configure(
        replace(config, detection=False), sources(replace(config, detection=False), rooms)
    )
    assert home.reminder.covered() == ["bathroom"]


# --- W2 and W3: an opening from contacts ----------------------------------------------------------


def test_three_reminders_at_20_50_and_80_minutes_the_last_saying_so_and_none_after() -> None:
    home = opened(Home())
    home.to(19)
    assert home.messages == []
    home.to(240)
    assert home.minutes() == [20, 50, 80]
    texts = [text for _minutes, text in home.pushed()]
    assert texts[0] == (
        "Bad: a window has been open for 20 minutes, since 07:12, and it is 3 °C outside. "
        "Close it once the room is aired."
    )
    assert texts[1] == (
        "Bad: a window has been open for 50 minutes, since 07:12, and it is 3 °C outside. "
        "Close it once the room is aired."
    )
    assert texts[2] == (
        "Bad: a window has been open for 1 hour and 20 minutes, since 07:12, and it is 3 °C "
        "outside. Close it once the room is aired. This is the last reminder until it has been "
        "closed."
    )
    assert all(message.title == TITLE for _at, message in home.messages)


def test_a_new_opening_after_a_closing_starts_again_at_20_minutes() -> None:
    home = opened(Home())
    home.to(240)
    home.set(BAD, "off")
    home.to(245)
    home.set(BAD, "on")
    home.to(400)
    assert home.minutes() == [20, 50, 80, 265, 295, 325]


@pytest.mark.parametrize("repeats", [0, 1, 5])
def test_repeats_sets_how_many_more_reminders_follow_the_first(repeats: int) -> None:
    home = opened(Home(config=WindowReminderConfig(repeats=repeats)))
    home.to(600)
    assert home.minutes() == [20 + 30 * n for n in range(1 + repeats)]
    assert home.pushed()[-1][1].endswith("This is the last reminder until it has been closed.")
    assert not any(text.endswith("closed.") for _minutes, text in home.pushed()[:-1])


def test_delay_and_repeat_every_set_the_times() -> None:
    config = WindowReminderConfig(delay=timedelta(seconds=10), repeat_every=timedelta(seconds=20))
    home = opened(Home(config=config))
    home.advance(MIN)
    assert [round(minutes * 60) for minutes in home.minutes()] == [10, 30, 50]


def test_a_second_contact_opened_during_an_opening_changes_nothing() -> None:
    home = Home(Room("bathroom", "Bad", windows=(BAD, BAD_2)))
    home.set(BAD_2, "off")
    opened(home)
    home.to(30)
    home.set(BAD_2, "on")
    home.to(40)
    home.set(BAD, "off")
    home.to(45)
    assert home.removed() == [], "the opening goes on while one contact is on"
    home.to(100)
    assert home.minutes() == [20, 50, 80]
    home.set(BAD_2, "off")
    assert home.removed() == [100]
    assert home.reminder.openings == {}


def test_a_contact_unavailable_from_19_to_21_minutes_reminds_at_21_and_51() -> None:
    home = opened(Home())
    home.to(19)
    home.set(BAD, "unavailable")
    home.to(21)
    assert home.messages == [], "not known: the reminder waits"
    home.set(BAD, "on")
    home.to(100)
    assert home.minutes() == [21, 51, 81]
    assert home.pushed()[0][1].startswith("Bad: a window has been open for 21 minutes, since 07:12")


def test_an_opening_that_ends_while_its_contact_is_unavailable_gives_no_reminder() -> None:
    home = opened(Home())
    home.to(19)
    home.set(BAD, "unknown")
    home.to(25)
    home.set(BAD, "off")
    home.to(120)
    assert home.minutes() == []
    assert home.removed() == [25]


def test_a_missing_contact_is_not_known_and_holds_the_reminder_back() -> None:
    home = opened(Home())
    home.to(10)
    home.set(BAD, None)  # the entity was removed
    home.to(30)
    assert home.messages == []
    home.set(BAD, "on")
    assert home.minutes() == [30]


def test_a_contact_from_off_to_unavailable_to_on_begins_an_opening() -> None:
    home = Home()
    home.set(BAD, "off")
    home.set(BAD, "unavailable")
    home.to(5)
    home.set(BAD, "on")
    home.to(60)
    assert home.minutes() == [25, 55]


def test_a_contact_from_on_to_unavailable_to_on_does_not_begin_a_second_opening() -> None:
    home = opened(Home())
    home.to(5)
    home.set(BAD, "unavailable")
    home.to(6)
    home.set(BAD, "on")
    home.to(60)
    assert home.minutes() == [20, 50], "the first opening goes on, from minute 0"


def test_the_notification_is_removed_at_the_closing_and_nothing_is_pushed() -> None:
    home = opened(Home())
    home.to(30)
    home.clear()
    home.set(BAD, "off")
    assert [message for _at, message in home.messages] == [Message("window_bathroom", TITLE, None)]


def test_an_opening_at_01_50_on_the_day_the_clocks_go_forward_reminds_at_03_10() -> None:
    home = opened(Home(start=datetime(2027, 3, 28, 1, 50, tzinfo=ZONE)))
    home.to(20)
    ((minutes, text),) = home.pushed()
    assert minutes == 20
    assert home.now.astimezone(ZONE).strftime("%H:%M") == "03:10"
    assert text.startswith("Bad: a window has been open for 20 minutes, since 01:50,")


def test_an_opening_in_the_repeated_hour_in_autumn_reminds_20_real_minutes_later() -> None:
    # 02:50 summer time; 20 real minutes later it is 02:10 winter time.
    first = datetime(2026, 10, 25, 0, 50, tzinfo=UTC)
    home = opened(Home(start=first))
    home.to(20)
    ((minutes, text),) = home.pushed()
    assert minutes == 20
    assert home.now.astimezone(ZONE).strftime("%H:%M %Z") == "02:10 CET"
    assert text.startswith("Bad: a window has been open for 20 minutes, since 02:50,")


# --- W5: only when it matters ---------------------------------------------------------------------


@pytest.mark.parametrize(("outdoor", "reminded"), [(14.9, True), (15.0, False), (20.0, False)])
def test_a_reminder_only_below_colder_than(outdoor: float, reminded: bool) -> None:
    home = opened(Home(outdoor=outdoor))
    home.to(30)
    assert bool(home.pushed()) is reminded
    if reminded:
        assert ", and it is 14.9 °C outside." in home.pushed()[0][1]


def test_colder_than_is_the_limit() -> None:
    home = opened(Home(config=WindowReminderConfig(colder_than=5.0), outdoor=5.0))
    home.to(30)
    assert home.pushed() == []
    home.change(outdoor=4.9)
    assert home.minutes() == [30]


def test_without_an_outdoor_value_every_day_counts_as_cold_and_the_text_says_nothing_of_it() -> (
    None
):
    home = opened(Home(outdoor=None))
    home.to(20)
    assert home.pushed() == [
        (
            20,
            "Bad: a window has been open for 20 minutes, since 07:12. Close it once the room is "
            "aired.",
        )
    ]


@pytest.mark.parametrize(
    "condition",
    [
        {"summer_off": True},
        {"rooms_off": frozenset({"bathroom"})},
        "switch",
    ],
    ids=["home mode off", "room switched off", "switch off"],
)
def test_none_in_summer_in_a_room_switched_off_or_with_the_switch_off(condition: Any) -> None:
    home = opened(Home())
    if condition == "switch":
        home.switch(False)
    else:
        home.change(**condition)
    home.to(240)
    assert home.pushed() == []


def test_an_opening_begun_when_mild_reminds_at_once_when_it_turns_cold() -> None:
    home = opened(Home(outdoor=16.0))
    home.to(120)
    assert home.pushed() == []
    home.change(outdoor=10.0)
    home.to(300)
    assert home.minutes() == [120, 150, 180]
    assert home.pushed()[0][1].startswith("Bad: a window has been open for 2 hours, since 07:12,")


def test_the_outdoor_temperature_crossing_15_five_times_sends_at_most_three() -> None:
    home = opened(Home(outdoor=16.0))
    # Crossings below at 25, 40, 70, 110 and 150 minutes, each back above five minutes later.
    for below in (25, 40, 70, 110, 150):
        home.to(below)
        home.change(outdoor=14.0)
        home.to(below + 5)
        home.change(outdoor=16.0)
    home.to(300)
    home.change(outdoor=14.0)
    home.to(400)
    # 25: due since 20, sent at the crossing; 40: the next is due at 55, held; 70: due since 55,
    # sent; 110: due at 100, sent at the crossing, the last.
    assert home.minutes() == [25, 70, 110]
    assert home.reminder.openings["bathroom"].sent == 3


@pytest.mark.parametrize("hold", ["room", "switch"])
def test_a_hold_that_ends_sends_the_due_reminder_without_restarting_the_count(hold: str) -> None:
    home = opened(Home())
    home.to(40)
    assert home.minutes() == [20]

    def held(on: bool) -> None:
        if hold == "room":
            home.change(rooms_off=frozenset({"bathroom"}) if on else frozenset())
        else:
            home.switch(not on)

    held(True)
    home.to(70)
    assert home.minutes() == [20], "the second, due at 50, waits"
    held(False)
    home.to(200)
    assert home.minutes() == [20, 70, 100]
    assert home.pushed()[-1][1].endswith("This is the last reminder until it has been closed.")


# --- W4 and W4a: the thermostat's detection -------------------------------------------------------


def detection_home(**room_fields: Any) -> Home:
    room = Room("bathroom", "Bad", window_detection=(DETECTED,), **room_fields)
    home = Home(room, config=WindowReminderConfig(detection=True))
    home.set(DETECTED, "off", at_start=True)
    return home


def test_a_detection_gives_one_reminder_at_20_minutes_also_when_it_ended_after_10() -> None:
    home = detection_home()
    home.set(DETECTED, "on")
    home.to(10)
    home.set(DETECTED, "off")
    home.to(240)
    assert home.pushed() == [
        (
            20,
            "Bad: the thermostat noticed an open window at 07:12, 20 minutes ago, and it is 3 °C "
            "outside. It cannot tell whether the window has been closed since: if it is still "
            "open, close it.",
        )
    ]
    assert home.removed() == [], "it has no end: it stays until dismissed or replaced"


def test_a_second_detection_while_one_waits_gives_none_and_one_after_the_reminder_does() -> None:
    home = detection_home()
    home.set(DETECTED, "on")
    home.to(10)
    home.set(DETECTED, "off")
    home.to(15)
    home.set(DETECTED, "on")
    home.to(30)
    home.set(DETECTED, "off")
    home.to(40)
    home.set(DETECTED, "on")
    home.to(120)
    assert home.minutes() == [20, 60]
    assert "at 07:52, 20 minutes ago" in home.pushed()[1][1]


def test_a_detection_from_unavailable_after_off_begins_one() -> None:
    home = detection_home()
    home.set(DETECTED, "unavailable")
    home.to(5)
    home.set(DETECTED, "on")
    home.to(60)
    assert home.minutes() == [25]


def test_a_detection_from_unavailable_after_on_begins_none() -> None:
    home = detection_home()
    home.set(DETECTED, "on")
    home.to(30)
    home.set(DETECTED, "unavailable")
    home.set(DETECTED, "on")
    home.to(120)
    assert home.minutes() == [20]


def test_the_first_state_after_a_start_begins_none() -> None:
    room = Room("bathroom", "Bad", window_detection=(DETECTED,))
    home = Home(room, config=WindowReminderConfig(detection=True))
    home.set(DETECTED, "on", at_start=True)
    home.to(60)
    assert home.pushed() == []


@pytest.mark.parametrize(
    "condition",
    [{"outdoor": 15.0}, {"summer_off": True}, {"rooms_off": frozenset({"bathroom"})}],
    ids=["mild", "home mode off", "room off"],
)
def test_a_detected_reminder_that_falls_due_while_held_is_dropped(condition: Any) -> None:
    home = detection_home()
    home.set(DETECTED, "on")
    home.to(10)
    home.change(**condition)
    home.to(30)
    home.change(**{"outdoor": 3.0, "summer_off": False, "rooms_off": frozenset()})
    home.to(240)
    assert home.pushed() == []
    assert home.reminder.detected == {}


@pytest.mark.parametrize(
    ("readings", "reminded"),
    [
        ([20.0, 19.0, 19.5], False),  # 0.5 K above its lowest: the room warms again
        ([20.0, 19.0, 19.4], True),  # 0.4 K: not enough
        ([20.0, 19.0, None], True),  # stale at the reminder's time
        ([None, None, None], True),  # no room sensor
    ],
    ids=["0.5 above", "0.4 above", "stale", "none"],
)
def test_w4a_a_fresh_room_sensor_that_warms_vetoes_the_reminder(
    readings: list[float | None], reminded: bool
) -> None:
    home = detection_home()
    home.change(readings={"bathroom": readings[0]})
    home.set(DETECTED, "on")
    home.to(5)
    home.change(readings={"bathroom": readings[1]})
    home.to(19)
    home.change(readings={"bathroom": readings[2]})
    home.to(30)
    assert bool(home.pushed()) is reminded


# --- W6: leaving ----------------------------------------------------------------------------------


def leaving_home(**config: Any) -> Home:
    rooms = (
        BATHROOM,
        Room("living_room", "Wohnzimmer", windows=(LIVING,)),
        Room("kitchen", "Küche", window_detection=(LIVING_DETECTED,)),
    )
    home = Home(
        *rooms, config=WindowReminderConfig(detection=True, other_rooms=(MAIN_BATHROOM,), **config)
    )
    home.set(MAIN, "off")
    home.set(MAIN, "on")
    home.to(148)
    home.set(LIVING, "off")
    home.set(BAD, "off")
    home.set(BAD, "on")  # 09:40
    home.set(LIVING_DETECTED, "off", at_start=True)
    home.set(LIVING_DETECTED, "on")
    home.clear()
    return home


def test_the_leaving_message_names_the_rooms_with_a_contact_on_once_per_time_away() -> None:
    home = leaving_home()
    home.change(away=True)
    assert [message for _at, message in home.messages] == [
        Message(
            AWAY_KEY,
            TITLE,
            "A window is still open: Badezimmer since 07:12, Bad since 09:40.",
        )
    ]
    home.to(170)
    home.change(outdoor=2.0)
    assert len(home.pushed(AWAY_KEY)) == 1, "once"
    home.change(away=False)
    home.change(away=True)
    assert len(home.pushed(AWAY_KEY)) == 2, "again the next time the home becomes away"


def test_the_leaving_message_leaves_out_rooms_held_back_closed_or_not_known() -> None:
    home = leaving_home()
    home.set(MAIN, "unavailable")
    home.change(rooms_off=frozenset({"bathroom"}))
    home.change(away=True)
    assert home.pushed(AWAY_KEY) == []


@pytest.mark.parametrize(
    "change",
    [{"on_leaving": False}, "switch", "mild"],
    ids=["on_leaving false", "switch off", "mild"],
)
def test_no_leaving_message_with_on_leaving_false_the_switch_off_or_mild(change: Any) -> None:
    home = leaving_home(**(change if isinstance(change, dict) else {}))
    if change == "switch":
        home.switch(False)
    if change == "mild":
        home.change(outdoor=15.0)
    home.change(away=True)
    assert home.pushed(AWAY_KEY) == []


def test_a_home_away_at_the_first_evaluation_sends_no_leaving_message() -> None:
    home = Home()
    home.reminder = WindowReminder(home.config, sources(home.config, home.rooms), ZONE)
    home.reminder.observe(BAD, contact_of("on"), home.now, at_start=True)
    home.change(away=True)
    assert home.pushed(AWAY_KEY) == []


def test_the_leaving_message_says_since_at_least_for_an_opening_begun_at_a_start() -> None:
    home = Home()
    home.restart(timedelta(0), {BAD: "on"})
    home.change(away=False)
    home.change(away=True)
    ((_minutes, text),) = home.pushed(AWAY_KEY)
    assert text == "A window is still open: Bad since at least 07:12."


# --- W8: ids --------------------------------------------------------------------------------------


def test_a_room_with_the_id_away_does_not_replace_the_leaving_message() -> None:
    home = opened(Home(Room("away", "Abstellraum", windows=(BAD,))))
    home.change(away=True)
    home.to(20)
    assert home.minutes("window_away") == [20]
    assert room_key("away") == "window_away" != AWAY_KEY
    assert home.pushed(AWAY_KEY)[0][1] == "A window is still open: Abstellraum since 07:12."


@pytest.mark.parametrize("room_id", ["s_away", "away", "windows_away", "s"])
def test_no_room_id_makes_the_leaving_messages_key(room_id: str) -> None:
    assert room_key(room_id) != AWAY_KEY


def test_one_rooms_opening_says_nothing_of_anothers() -> None:
    config = WindowReminderConfig(other_rooms=(MAIN_BATHROOM,))
    home = opened(Home(BATHROOM, config=config))
    home.to(10)
    home.set(MAIN, "off")
    home.set(MAIN, "on")
    home.to(40)
    assert home.minutes() == [20]
    assert home.minutes("window_main_bathroom") == [30]
    assert home.pushed()[0][1].startswith("Bad: ")
    assert home.pushed("window_main_bathroom")[0][1].startswith("Badezimmer: ")


# --- W7 and W9: restarts and reloads --------------------------------------------------------------


def test_a_restart_sends_one_reminder_that_fell_due_while_stopped_then_counts_on() -> None:
    home = opened(Home())
    home.to(10)
    home.restart(timedelta(minutes=50), {BAD: "on"})  # at 60: the first and second fell due
    home.to(200)
    assert home.minutes() == [60, 90, 120]
    assert home.pushed()[0][1].startswith("Bad: a window has been open for 1 hour, since 07:12,")


def test_a_restart_shows_the_last_reminder_again_in_the_ui_only() -> None:
    home = opened(Home())
    home.to(25)
    (text,) = [text for _minutes, text in home.pushed()]
    home.clear()
    home.restart(timedelta(minutes=5), {BAD: "on"})
    assert [message for _at, message in home.messages] == [
        Message("window_bathroom", TITLE, text, copy=False)
    ]
    assert home.pushed() == [], "nothing pushed"
    home.to(50)
    assert home.minutes() == [50], "the next as before"


def test_a_restart_with_the_window_closed_meanwhile_ends_the_opening() -> None:
    home = opened(Home())
    home.to(25)
    home.clear()
    home.restart(timedelta(minutes=5), {BAD: "off"})
    assert [message.message for _at, message in home.messages] == [None]
    assert home.reminder.openings == {}


def test_a_restart_with_the_contact_not_yet_known_keeps_the_opening() -> None:
    home = opened(Home())
    home.to(10)
    home.restart(timedelta(minutes=50), {BAD: None})
    home.to(70)
    assert home.pushed() == []
    home.set(BAD, "on")
    assert home.minutes() == [70]


def test_an_opening_begun_at_a_start_says_since_at_least_the_start() -> None:
    home = Home()
    home.set(BAD, "off")
    home.restart(timedelta(minutes=0), {BAD: "on"})
    home.to(20)
    assert home.pushed() == [
        (
            20,
            "Bad: a window has been open since at least 07:12, when Home Assistant started, and "
            "it is 3 °C outside. Close it once the room is aired.",
        )
    ]


def test_a_contact_on_at_a_start_without_a_kept_opening_begins_one() -> None:
    home = Home()
    home.restart(timedelta(minutes=0), {BAD: "on"})
    assert "bathroom" in home.reminder.openings
    home.to(60)
    assert home.minutes() == [20, 50]


# Issue #188: moments stored by a clock that was ahead.
AHEAD = timedelta(days=3)
SECOND = timedelta(seconds=1)


def _kept_opening(start: datetime, due: datetime) -> dict[str, Any]:
    """A state file with the bathroom's opening, no reminder sent yet."""
    return {
        "openings": {
            "bathroom": {
                "start": start.isoformat(),
                "due": due.isoformat(),
                "at_start": False,
                "sent": 0,
                "text": None,
                "snoozed": False,
                "stopped": False,
            }
        }
    }


@pytest.mark.parametrize(
    ("ahead", "kept"),
    [
        (-10 * MIN, True),
        (RESTORED_TOLERANCE, True),  # the boundary: a clock synchronised by a minute
        (RESTORED_TOLERANCE + SECOND, False),
        (AHEAD, False),
    ],
)
def test_a_restored_start_ahead_of_now_counts_as_now(
    ahead: timedelta, kept: bool, caplog: pytest.LogCaptureFixture
) -> None:
    """W9: an opening's start and a detected opening's start are starts; one more than a minute
    ahead was stored by a clock that was ahead and counts as now."""
    home = Home(Room("bathroom", "Bad", windows=(BAD,), window_detection=(DETECTED,)))
    now = home.now
    home.reminder.restore(_kept_opening(now + ahead, now + 10 * MIN), now)
    opening = home.reminder.openings["bathroom"]
    assert opening.start == (now + ahead if kept else now)
    assert opening.at_start is not kept, "a start counted as now: its real start is not known"
    assert opening.due == now + 10 * MIN
    assert ("room bathroom: the start of the open window" in caplog.text) is not kept
    detection = detection_home()
    detection.reminder.restore(
        {"detected": {"bathroom": {"start": (now + ahead).isoformat()}}}, now
    )
    assert detection.reminder.detected["bathroom"].start == (now + ahead if kept else now)


@pytest.mark.parametrize(
    ("config", "longest"),
    [
        (WindowReminderConfig(), 30 * MIN),  # repeat_every
        (WindowReminderConfig(delay=timedelta(hours=1), repeat_every=10 * MIN), timedelta(hours=1)),
        (WindowReminderConfig(delay=5 * MIN, repeat_every=10 * MIN), SNOOZE),
    ],
    ids=["repeat_every", "delay", "snooze"],
)
@pytest.mark.parametrize(
    ("beyond", "kept"),
    [
        (-5 * MIN, True),
        (RESTORED_TOLERANCE, True),
        (RESTORED_TOLERANCE + SECOND, False),
        (AHEAD, False),
    ],
)
def test_a_restored_reminder_due_beyond_the_longest_wait_is_due_at_it(
    config: WindowReminderConfig,
    longest: timedelta,
    beyond: timedelta,
    kept: bool,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """W9: a reminder is due at most the longest of ``delay``, ``repeat_every`` and the snooze
    after now; one due later than that is due at that bound, not dropped."""
    home = Home(config=config)
    now = home.now
    due = now + longest + beyond
    home.reminder.restore(_kept_opening(now - 5 * MIN, due), now)
    assert home.reminder.openings["bathroom"].due == (due if kept else now + longest)
    assert ("room bathroom: the next window-open reminder" in caplog.text) is not kept


def test_an_opening_stored_days_ahead_reminds_at_the_delay_from_the_start() -> None:
    """Without the bound, the reminders of a window open now were held back by three days. Its
    start counts as the start of Home Assistant, which its real start lies before: the first
    reminder comes ``delay`` after it (W2) and says "since at least" (W9)."""
    home = Home()
    ahead = home.now + AHEAD
    home.restart(timedelta(0), {BAD: "on"}, kept=_kept_opening(ahead, ahead + 20 * MIN))
    assert home.reminder.openings["bathroom"].at_start
    home.to(200)
    assert home.minutes() == [20, 50, 80]
    assert home.pushed()[0][1] == (
        "Bad: a window has been open since at least 07:12, when Home Assistant started, and it "
        "is 3 °C outside. Close it once the room is aired."
    )


@pytest.mark.parametrize("sent", [1, 2])
def test_an_opening_stored_days_ahead_after_a_reminder_keeps_its_count(sent: int) -> None:
    """Once a reminder was sent, the next is due ``repeat_every`` after one, so it is due at the
    longest wait from the start (30 minutes), and the count goes on."""
    home = Home()
    ahead = home.now + AHEAD
    kept = _kept_opening(ahead, ahead + 30 * MIN)
    kept["openings"]["bathroom"]["sent"] = sent
    home.restart(timedelta(0), {BAD: "on"}, kept=kept)
    home.to(200)
    assert home.minutes() == [30, 60][: 3 - sent]


def test_a_detected_opening_stored_days_ahead_reminds_at_the_delay_from_the_start() -> None:
    home = detection_home()
    kept = {"detected": {"bathroom": {"start": (home.now + AHEAD).isoformat(), "lowest": None}}}
    home.restart(timedelta(0), {DETECTED: "on"}, kept=kept)
    home.to(120)
    assert home.minutes() == [20]


def test_a_detected_opening_due_while_stopped_is_dropped() -> None:
    home = detection_home()
    home.set(DETECTED, "on")
    home.to(10)
    home.restart(timedelta(minutes=15), {DETECTED: "off"})
    home.to(120)
    assert home.pushed() == []


def test_a_detected_opening_not_yet_due_keeps_its_lowest_across_a_restart() -> None:
    home = detection_home()
    home.change(readings={"bathroom": 19.0})
    home.set(DETECTED, "on")
    home.to(5)
    home.restart(timedelta(minutes=5), {DETECTED: "on"})
    home.change(readings={"bathroom": 19.5})
    home.to(30)
    assert home.pushed() == [], "warmer by 0.5 K than the lowest kept from before the restart"


def test_a_detected_opening_not_yet_due_is_kept_across_a_restart_and_reminds_at_its_time() -> None:
    home = detection_home()
    home.set(DETECTED, "on")
    home.to(5)
    home.restart(timedelta(minutes=5), {DETECTED: "off"})
    home.to(60)
    assert home.minutes() == [20]


def test_the_last_available_state_is_kept_across_a_restart() -> None:
    home = detection_home()
    home.restart(timedelta(minutes=1), {DETECTED: "unavailable"})
    home.set(DETECTED, "on")
    home.to(40)
    assert home.minutes() == [21], "from unavailable, its last available state off before"


def test_the_switch_and_the_leaving_message_are_kept_across_a_restart() -> None:
    home = opened(Home())
    home.switch(False)
    home.change(away=True)
    home.restart(timedelta(minutes=1), {BAD: "on"})
    assert home.reminder.switch_on is False
    home.switch(True)
    assert home.pushed(AWAY_KEY) == [], "it was away before the restart"


def test_a_home_that_became_away_while_stopped_gets_the_leaving_message_at_the_start() -> None:
    """Not away when Home Assistant stopped, away when it started: the home became away once,
    and the leaving message, kept as not yet sent, goes out."""
    home = opened(Home())
    home.to(25)
    home.conditions = replace(home.conditions, away=True)
    home.restart(timedelta(minutes=5), {BAD: "on"})
    assert home.pushed(AWAY_KEY) == [(30, "A window is still open: Bad since 07:12.")]


def test_a_reload_keeps_a_staying_rooms_opening_and_removes_the_others() -> None:
    config = WindowReminderConfig(other_rooms=(MAIN_BATHROOM,))
    living = Room("living_room", "Wohnzimmer", windows=(LIVING,))
    home = Home(BATHROOM, living, config=config)
    for entity_id in (BAD, MAIN, LIVING):
        opened(home, entity_id)
    home.to(25)
    home.clear()
    kept = replace(BATHROOM, windows=(BAD, BAD_2))  # the source stays
    lost = replace(living, windows=())
    home.rooms = (kept, lost)
    home.config = replace(config, other_rooms=())
    home.reminder.configure(home.config, sources(home.config, home.rooms))
    home.evaluate()
    assert sorted(message.key for _at, message in home.messages if message.message is None) == [
        "window_living_room",
        "window_main_bathroom",
    ]
    assert set(home.reminder.openings) == {"bathroom"}
    home.to(60)
    assert home.minutes() == [50], "the second as before the reload"


def test_a_reload_that_leaves_a_room_only_its_detection_ends_its_opening() -> None:
    """The room still has a source, but no contact: its opening and its notification go (W9)."""
    both = Room("bathroom", "Bad", windows=(BAD,), window_detection=(DETECTED,))
    home = opened(Home(both, config=WindowReminderConfig(detection=True)))
    home.to(25)
    home.clear()
    home.rooms = (replace(both, windows=()),)
    home.reminder.configure(home.config, sources(home.config, home.rooms))
    home.evaluate()
    assert home.removed() == [25]
    assert home.reminder.openings == {}
    home.to(120)
    assert home.pushed() == []


def test_a_reload_that_drops_a_room_removes_its_detected_reminder_from_the_ui() -> None:
    home = detection_home()
    home.set(DETECTED, "on")
    home.to(25)
    assert home.minutes() == [20]
    home.clear()
    home.rooms = ()
    home.reminder.configure(home.config, sources(home.config, home.rooms))
    home.evaluate()
    assert home.removed() == [25]


def test_window_reminder_false_by_a_reload_removes_the_opening_and_its_notification() -> None:
    home = opened(Home())
    home.to(25)
    home.clear()
    home.rooms = (replace(BATHROOM, window_reminder=False),)
    home.reminder.configure(home.config, sources(home.config, home.rooms))
    home.evaluate()
    assert [message for _at, message in home.messages] == [Message("window_bathroom", TITLE, None)]
    assert home.reminder.openings == {}


def test_a_file_without_the_block_removes_every_notification() -> None:
    config = WindowReminderConfig(other_rooms=(MAIN_BATHROOM,))
    home = opened(opened(Home(BATHROOM, config=config)), MAIN)
    home.to(25)
    removed = home.reminder.close()
    assert sorted(message.key for message in removed if message.message is None) == [
        "window_bathroom",
        "window_main_bathroom",
    ]
    assert home.reminder.openings == {}


def test_a_damaged_state_file_loses_what_cannot_be_read_and_nothing_else() -> None:
    home = Home()
    home.reminder.restore(
        {
            "switch": "off",
            "away_noted": 1,
            "contacts": {BAD: "on", "binary_sensor.elsewhere": True},
            "openings": {
                "bathroom": {"start": "07:12", "due": None, "sent": 1},
                "gone": {"start": START.isoformat(), "due": START.isoformat(), "sent": 0},
            },
            "detected": [],
        },
        home.now,
    )
    assert home.reminder.to_dict() == {
        "switch": True,
        "away_noted": False,
        "contacts": {},
        "openings": {},
        "detected": {},
    }


# --- W12: the buttons on the phone ----------------------------------------------------------------

OPENING = str(int(START.timestamp()))
SNOOZE = f"CAVE_HEATING_WINDOW_SNOOZE:bathroom|{OPENING}"
STOP = f"CAVE_HEATING_WINDOW_STOP:bathroom|{OPENING}"
SNOOZE_BUTTON = Button(SNOOZE, "Remind me in 15 min")
STOP_BUTTON = Button(STOP, "Stop reminding")


def buttons(home: Home, key: str = "window_bathroom") -> list[tuple[Button, ...]]:
    """The buttons of each reminder pushed under ``key``."""
    return [
        message.buttons
        for _at, message in home.messages
        if message.key == key and message.message is not None and message.copy
    ]


def test_a_reminder_offers_both_buttons_and_the_last_only_remind_me_in_15_min() -> None:
    home = opened(Home())
    home.to(240)
    assert home.minutes() == [20, 50, 80]
    assert buttons(home) == [(SNOOZE_BUTTON, STOP_BUTTON)] * 2 + [(SNOOZE_BUTTON,)]


def test_the_buttons_name_the_room_and_the_opening() -> None:
    config = WindowReminderConfig(other_rooms=(MAIN_BATHROOM,))
    home = opened(Home(BATHROOM, config=config), MAIN)
    home.to(10)
    opened(home)
    home.to(40)
    (main,) = buttons(home, "window_main_bathroom")
    (bathroom,) = buttons(home, "window_bathroom")
    later = str(int((START + timedelta(minutes=10)).timestamp()))
    assert [button.action for button in main] == [
        f"CAVE_HEATING_WINDOW_SNOOZE:main_bathroom|{OPENING}",
        f"CAVE_HEATING_WINDOW_STOP:main_bathroom|{OPENING}",
    ]
    assert [button.action for button in bathroom] == [
        f"CAVE_HEATING_WINDOW_SNOOZE:bathroom|{later}",
        f"CAVE_HEATING_WINDOW_STOP:bathroom|{later}",
    ]


def test_no_buttons_on_a_detection_the_leaving_message_or_a_reminder_shown_again() -> None:
    home = detection_home()
    home.set(DETECTED, "on")
    home.to(25)
    assert len(home.pushed()) == 1
    assert buttons(home) == [()]

    home = opened(Home())
    home.to(25)
    home.change(away=True)
    assert buttons(home, AWAY_KEY) == [()]
    home.clear()
    home.restart(timedelta(minutes=1), {BAD: "on"})
    assert [message.buttons for _at, message in home.messages] == [()]


def test_remind_me_in_15_min_brings_the_next_reminder_15_minutes_after_the_press() -> None:
    home = opened(Home())
    home.to(22)
    assert home.press(SNOOZE)
    home.to(36)
    assert home.minutes() == [20]
    home.to(240)
    assert home.minutes() == [20, 37, 67], "15 after the press, then every 30, three in all"


def test_remind_me_in_15_min_after_the_last_reminder_gives_one_more() -> None:
    home = opened(Home())
    home.to(100)
    assert home.minutes() == [20, 50, 80]
    assert home.press(SNOOZE)
    home.to(240)
    assert home.minutes() == [20, 50, 80, 115], "one more, and none after it"
    assert home.pushed()[-1][1].endswith("This is the last reminder until it has been closed.")
    assert buttons(home)[-1] == (SNOOZE_BUTTON,), "and it can be asked for again"


def test_a_reminder_asked_for_waits_for_what_holds_it_back() -> None:
    home = opened(Home())
    home.to(22)
    home.press(SNOOZE)
    home.change(outdoor=16.0)
    home.to(60)
    assert home.minutes() == [20]
    home.change(outdoor=10.0)
    assert home.minutes() == [20, 60]


def test_stop_reminding_sends_none_more_for_this_opening_and_the_next_opening_reminds() -> None:
    home = opened(Home())
    home.to(22)
    assert home.press(STOP)
    home.to(240)
    assert home.minutes() == [20]
    assert home.reminder.next_deadline(home.now) is None
    home.set(BAD, "off")
    assert home.removed() == [240], "closing removes its notification as before"
    home.set(BAD, "on")
    home.to(261)
    assert home.minutes() == [20, 260]


def test_the_later_press_wins() -> None:
    home = opened(Home())
    home.to(22)
    home.press(STOP)
    home.to(30)
    home.press(SNOOZE)
    home.to(46)
    assert home.minutes() == [20, 45]
    home.press(STOP)
    home.to(240)
    assert home.minutes() == [20, 45]


def test_a_stopped_opening_is_still_named_when_leaving() -> None:
    """The leaving message is not a reminder of the room (W6): nobody is left to close it."""
    home = opened(Home())
    home.to(22)
    home.press(STOP)
    home.change(away=True)
    assert [text for _minutes, text in home.pushed(AWAY_KEY)] == [
        "A window is still open: Bad since 07:12."
    ]


@pytest.mark.parametrize("button", [SNOOZE, STOP])
def test_a_button_nobody_was_offered_yet_changes_nothing(button: str) -> None:
    """The first reminder comes at its time, also when its button's action came before it."""
    home = opened(Home())
    home.to(10)
    assert not home.press(button)
    home.to(22)
    assert home.minutes() == [20]
    assert home.press(button)


@pytest.mark.parametrize(
    "action",
    [
        "CAVE_COSTS_LATER:bathroom|2026-12",  # another integration's
        "OPEN_GARAGE",  # another app's
        "URI",
        f"CAVE_HEATING_WINDOW_SNOOZE:living_room|{OPENING}",  # a room the reminder does not cover
        f"CAVE_HEATING_WINDOW_SNOOZE:bathroom|{int(START.timestamp()) - 3600}",  # an older opening
        f"CAVE_HEATING_WINDOW_OPEN:bathroom|{OPENING}",
        f"CAVE_HEATING_WINDOW_SNOOZE:bathroom{OPENING}",
        "CAVE_HEATING_WINDOW_SNOOZE:bathroom",
        "",
    ],
)
def test_another_action_or_an_ended_openings_changes_nothing(action: str) -> None:
    home = opened(Home())
    home.to(22)
    assert not home.press(action)
    home.to(240)
    assert home.minutes() == [20, 50, 80]


def test_a_press_after_the_closing_changes_nothing_and_not_the_next_opening() -> None:
    home = opened(Home())
    home.to(22)
    home.set(BAD, "off")
    assert not home.press(STOP)
    assert not home.press(SNOOZE)
    assert home.reminder.openings == {}
    home.set(BAD, "on")
    assert not home.press(STOP), "the next opening has a button of its own"
    home.to(300)
    assert home.minutes() == [20, 42, 72, 102]


def test_remind_me_in_15_min_and_stop_reminding_are_kept_across_a_restart() -> None:
    home = opened(Home())
    home.to(22)
    home.press(SNOOZE)
    home.restart(timedelta(minutes=5), {BAD: "on"})
    home.to(36)
    assert home.minutes() == [20]
    home.to(38)
    assert home.minutes() == [20, 37]

    home = opened(Home())
    home.to(22)
    home.press(STOP)
    home.restart(timedelta(minutes=5), {BAD: "on"})
    home.to(240)
    assert home.minutes() == [20]
    assert home.press(SNOOZE), "the opening, and so its buttons, outlive the restart"
    home.to(256)
    assert home.minutes() == [20, 255]

    home = opened(Home())
    home.to(100)
    home.press(SNOOZE)  # after the last reminder: one more, at 115
    home.restart(timedelta(minutes=5), {BAD: "on"})
    home.to(240)
    assert home.minutes() == [20, 50, 80, 115]


def test_a_damaged_snooze_or_stop_in_the_state_file_counts_as_not_pressed() -> None:
    home = Home()
    due = (START + timedelta(minutes=20)).isoformat()
    home.reminder.restore(
        {
            "openings": {
                "bathroom": {
                    "start": START.isoformat(),
                    "due": due,
                    "sent": 3,
                    "snoozed": "yes",
                    "stopped": 1,
                }
            }
        },
        home.now,
    )
    opening = home.reminder.to_dict()["openings"]["bathroom"]
    assert (opening["snoozed"], opening["stopped"]) == (False, False)


# --- W11: it changes nothing ----------------------------------------------------------------------


def test_the_module_imports_nothing_of_home_assistant_and_only_returns_messages() -> None:
    tree = ast.parse(Path(window_reminder.__file__).read_text(encoding="utf-8"))
    imported = {
        node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
    } | {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    assert not any(name.startswith("homeassistant") for name in imported)
    home = opened(Home())
    home.to(100)
    assert all(isinstance(message, Message) for _at, message in home.messages)


# --- A note at leaving that did not go after all (J9 of work package 90) --------------------------

SEEN = Room("living", "Wohnzimmer", window_detection=(LIVING_DETECTED,))
DETECTING = WindowReminderConfig(detection=True)


def test_a_note_that_did_not_go_gives_a_waiting_detection_its_notice_back() -> None:
    home = opened(Home(SEEN, config=DETECTING), LIVING_DETECTED)
    home.to(5)
    take_back = home.reminder.told(["living"], home.now)
    home.to(10)
    take_back()
    home.to(60)
    assert home.minutes("window_living") == [20]


@pytest.mark.parametrize(
    "rooms",
    [(BATHROOM,), (BATHROOM, replace(SEEN, window_detection=(), windows=(LIVING,)))],
    ids=["room gone", "detection gone"],
)
def test_a_reload_before_a_note_is_taken_back_leaves_the_reminders_working(
    rooms: tuple[Room, ...],
) -> None:
    """The room lost its detection meanwhile: nothing is put back, and the others are reminded."""
    home = opened(Home(BATHROOM, SEEN, config=DETECTING), LIVING_DETECTED)
    take_back = home.reminder.told(["living"], home.now)
    home.reminder.configure(DETECTING, sources(DETECTING, rooms))
    take_back()
    opened(home)
    home.to(60)
    assert home.minutes() == [20, 50]
    assert home.minutes("window_living") == []


def test_taking_a_note_back_leaves_a_later_choice_on_the_phone_alone() -> None:
    """ "Remind me in 15 min" pressed between the note and its end counts, not the old time."""
    home = opened(Home())
    home.to(20)
    snooze = home.messages[-1][1].buttons[0].action
    home.to(45)
    take_back = home.reminder.told(["bathroom"], home.now)
    assert home.press(snooze)
    take_back()
    home.to(65)
    assert home.minutes() == [20, 60], "15 minutes after the press, not at the old 50"


def test_a_note_that_did_not_go_gives_the_reminder_its_old_time_back() -> None:
    home = opened(Home())
    home.to(15)
    home.reminder.told(["bathroom"], home.now)()
    home.to(25)
    assert home.minutes() == [20]
