"""The note of what is open or on: rules J1 to J16 of work package 90, on simulated time.

:class:`Away` plays the controller: it keeps since when everybody is away, as ``AwayTracker`` does,
and evaluates at every moment the note asks for.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_heating.language import written
from custom_components.cave_heating.leaving import (
    ALSO,
    KEY,
    MACHINE,
    MAYBE,
    WINDOW,
    Item,
    Leaving,
    LeavingConfig,
    Outcome,
    Seen,
    text_of,
)

MIN = timedelta(minutes=1)
SEC = timedelta(seconds=1)
HOUR = timedelta(hours=1)
ZONE = ZoneInfo("Europe/Berlin")
NOON = datetime(2030, 1, 7, 12, 0, tzinfo=ZONE)
DOOR = Item(WINDOW, "room_a", "Room A")
PHONES = ("notify.mobile_app_phone_a", "notify.mobile_app_phone_b")


@dataclass
class Away:
    """The controller around the note: presence, the home mode and what is open or on."""

    now: datetime = NOON
    config: LeavingConfig = field(default_factory=LeavingConfig)
    away_delay: timedelta = 30 * MIN
    open: list[Item] = field(default_factory=lambda: [DOOR])
    also: bool = False
    phones: str = "home"  # home, away, or unknown (counts as home but says nothing)
    mode: str = "auto"
    gone_since: datetime | None = None
    sent: list[tuple[datetime, str]] = field(default_factory=list)
    cleared: list[datetime] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.note = Leaving(self.config, self.away_delay, ZONE)
        self.step()

    def step(self) -> Outcome:
        outcome = self.note.step(
            self.now,
            Seen(self.gone_since, self.phones == "home", self.mode),
            read=lambda: tuple(self.open) + ((Item(ALSO, "switch.tv", "TV"),) if self.also else ()),
            holds=lambda item: item in self.open or (item.kind == ALSO and self.also),
            also_on=lambda: self.also,
        )
        if outcome.clear is not None:
            self.cleared.append(self.now)
        if outcome.message is not None:
            self.sent.append((self.now, str(outcome.message.message)))
        return outcome

    def presence(self, phones: str) -> None:
        self.phones = phones
        if phones == "away":
            self.gone_since = self.gone_since or self.now
        else:
            self.gone_since = None
        self.step()

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.step()

    def wait(self, duration: timedelta) -> None:
        end = self.now + duration
        while self.now < end:
            due = self.note.next_deadline(self.now, self.gone_since)
            self.now = end if due is None or due > end else due
            self.step()

    def restart(self, stopped: timedelta = timedelta(0)) -> None:
        stored = self.note.to_dict()
        self.now += stopped
        self.note = Leaving(self.config, self.away_delay, ZONE)
        self.note.restore(stored)
        self.step()

    def at(self) -> list[datetime]:
        return [moment for moment, _ in self.sent]


# --- J1: left ---------------------------------------------------------------------------------


def test_nothing_before_after_and_one_note_at_it() -> None:
    home = Away()
    home.presence("away")
    home.wait(10 * MIN - SEC)
    assert home.sent == []
    home.wait(SEC)
    assert home.at() == [NOON + 10 * MIN]
    assert home.note.last == "sent"
    home.wait(HOUR)
    assert home.at() == [NOON + 10 * MIN]


def test_a_phone_back_for_one_minute_begins_the_time_again() -> None:
    home = Away()
    home.presence("away")
    home.wait(9 * MIN)
    home.presence("home")
    assert home.note.last == "came_back"
    home.wait(MIN)
    home.presence("away")
    home.wait(10 * MIN - SEC)
    assert home.sent == []
    home.wait(SEC)
    assert home.at() == [NOON + 20 * MIN]


def test_while_somebody_counts_as_at_home_there_is_no_note() -> None:
    home = Away()
    home.wait(3 * HOUR)
    assert home.sent == []


def test_a_home_already_empty_at_first_is_no_departure_until_somebody_was_seen() -> None:
    home = Away(phones="away", gone_since=NOON)
    home.wait(2 * HOUR)
    home.set_mode("away")
    assert home.sent == []
    home.set_mode("auto")
    home.presence("home")
    home.presence("away")
    home.wait(10 * MIN)
    assert len(home.sent) == 1


# --- J2: at night -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("left", "noted"),
    [
        ((21, 49), (21, 59)),  # `after` ends by day
        ((21, 55), (22, 25)),  # `after` ends at 22:05: the away delay
        ((23, 0), (23, 30)),
        ((5, 40), (6, 10)),  # `after` ends at 05:50
        ((5, 55), (6, 5)),  # `after` ends by day
    ],
)
def test_at_night_only_the_away_delay_counts(left: tuple[int, int], noted: tuple[int, int]) -> None:
    begin = NOON.replace(hour=left[0], minute=left[1])
    home = Away(now=begin)
    home.presence("away")
    home.wait(2 * HOUR)
    assert home.at() == [begin.replace(hour=noted[0], minute=noted[1])]


def test_a_night_of_dropouts_gives_no_note_with_a_window_open() -> None:
    home = Away(now=NOON.replace(hour=23))
    for _ in range(3):
        home.presence("away")
        home.wait(25 * MIN)
        home.presence("home")
        home.wait(40 * MIN)
    assert home.sent == []


def test_by_day_a_phone_that_drops_out_again_and_again_gives_one_note() -> None:
    home = Away()
    home.presence("away")
    home.wait(12 * MIN)
    for _ in range(2):
        home.presence("home")
        home.wait(5 * MIN)
        home.presence("away")
        home.wait(12 * MIN)
    assert len(home.sent) == 1


@pytest.mark.parametrize(("at_home", "notes"), [(10 * MIN - SEC, 1), (10 * MIN, 2)])
def test_the_next_departure_counts_after_ten_minutes_at_home(
    at_home: timedelta, notes: int
) -> None:
    home = Away()
    home.presence("away")
    home.wait(12 * MIN)
    home.presence("home")
    home.wait(at_home)
    home.presence("away")
    home.wait(12 * MIN)
    assert len(home.sent) == notes


def test_a_tracker_that_says_nothing_neither_ends_a_departure_nor_removes_the_note() -> None:
    home = Away()
    home.presence("away")
    home.wait(12 * MIN)
    home.presence("unknown")  # past its grace it counts as home
    home.wait(HOUR)
    assert home.cleared == []
    home.presence("away")
    home.wait(HOUR)
    assert len(home.sent) == 1


def test_nothing_open_ends_the_departure_without_a_message() -> None:
    home = Away(open=[])
    home.presence("away")
    home.wait(10 * MIN)
    assert (home.sent, home.note.last) == ([], "nothing")
    home.open = [DOOR]
    home.wait(HOUR)
    assert home.sent == []


# --- J3, J8: "Leaving now" ----------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["auto", "off"])
def test_leaving_now_is_judged_at_once_and_once(mode: str) -> None:
    home = Away(mode=mode)
    home.set_mode("away")
    assert home.at() == [NOON]
    home.wait(HOUR)  # the phones are still here
    assert home.cleared == []
    home.presence("away")
    home.wait(15 * MIN)
    assert len(home.sent) == 1
    assert home.cleared == []
    home.presence("home")
    assert home.cleared == [home.now]


def test_ten_minutes_of_phones_that_have_not_left_do_not_rearm() -> None:
    home = Away()
    home.set_mode("away")
    home.wait(HOUR)
    home.presence("away")
    home.wait(HOUR)
    assert len(home.sent) == 1


def test_the_mode_from_off_to_auto_is_no_leaving() -> None:
    home = Away(mode="off")
    home.set_mode("auto")
    home.wait(HOUR)
    assert home.sent == []


@pytest.mark.parametrize("stays_on", [False, True])
def test_with_something_of_also_on_leaving_now_waits_thirty_seconds(stays_on: bool) -> None:
    home = Away(also=True)
    home.set_mode("away")
    assert home.sent == []
    home.wait(30 * SEC - SEC)
    assert home.sent == []
    home.also = stays_on
    home.wait(SEC)
    assert home.at() == [NOON + 30 * SEC]
    assert ("On: TV." in home.sent[0][1]) is stays_on
    assert "Window open: Room A." in home.sent[0][1]


def test_the_mode_taken_back_within_the_wait_gives_no_note() -> None:
    home = Away(also=True)
    home.set_mode("away")
    home.wait(10 * SEC)
    home.set_mode("auto")
    home.wait(HOUR)
    assert (home.sent, home.note.last) == ([], "came_back")


def test_the_mode_taken_back_removes_the_note_and_the_next_leaving_counts() -> None:
    home = Away()
    home.set_mode("away")
    home.set_mode("auto")
    assert home.cleared == [NOON]
    home.set_mode("away")
    assert len(home.sent) == 2


def test_the_mode_taken_back_and_set_again_from_afar_gives_no_second_note() -> None:
    home = Away()
    home.presence("away")
    home.wait(12 * MIN)
    home.set_mode("away")  # after the note of this departure
    home.set_mode("auto")
    home.wait(HOUR)
    home.set_mode("away")
    home.wait(HOUR)
    assert len(home.sent) == 1


# --- J14: removal -------------------------------------------------------------------------------


def test_the_note_is_removed_when_nothing_it_names_holds_and_never_sent_again() -> None:
    home = Away()
    home.presence("away")
    home.wait(12 * MIN)
    home.open = []
    home.step()
    assert home.cleared == [home.now]
    home.open = [DOOR]
    home.wait(HOUR)
    assert len(home.sent) == 1


def test_the_note_is_removed_after_twelve_hours() -> None:
    home = Away()
    home.presence("away")
    home.wait(10 * MIN + 12 * HOUR - SEC)
    assert home.cleared == []
    home.wait(SEC)
    assert home.cleared == [NOON + 10 * MIN + 12 * HOUR]


def test_the_note_stays_while_one_of_two_items_holds() -> None:
    home = Away(open=[DOOR, Item(MACHINE, "sensor.dryer", "Dryer")])
    home.presence("away")
    home.wait(12 * MIN)
    home.open = [DOOR]
    home.step()
    assert home.cleared == []


# --- J15: restarts and clocks -------------------------------------------------------------------


@pytest.mark.parametrize(
    "waited", [5 * MIN, 10 * MIN - SEC, 10 * MIN, 11 * MIN], ids=["before", "just", "at", "after"]
)
def test_a_restart_never_gives_a_second_note(waited: timedelta) -> None:
    home = Away()
    home.presence("away")
    home.wait(waited)
    home.restart(MIN)
    home.wait(HOUR)
    home.restart()
    home.wait(HOUR)
    assert len(home.sent) == 1


@pytest.mark.parametrize(("stopped", "notes"), [(50 * MIN, 1), (2 * HOUR, 0)])
def test_a_departure_due_while_stopped_is_judged_only_within_an_hour(
    stopped: timedelta, notes: int
) -> None:
    home = Away()
    home.presence("away")
    home.wait(5 * MIN)
    home.restart(stopped)
    home.wait(HOUR)
    assert len(home.sent) == notes


def test_a_restart_in_the_wait_keeps_the_leaving_now() -> None:
    home = Away(also=True)
    home.set_mode("away")
    home.restart(5 * SEC)
    home.wait(MIN)
    assert len(home.sent) == 1


def test_a_leaving_now_whose_wait_fell_into_a_long_stop_is_not_judged() -> None:
    home = Away(also=True)
    home.set_mode("away")
    home.restart(2 * HOUR)
    home.wait(HOUR)
    assert home.sent == []


def test_the_state_file_keeps_the_switch_the_note_and_the_reminders() -> None:
    home = Away()
    home.note.turn(False)
    home.note.reminder_sent("room_a", NOON)
    home.restart()
    assert home.note.switch_on is False
    assert home.note.recently_reminded("room_a", NOON + 14 * MIN)
    assert not home.note.recently_reminded("room_a", NOON + 15 * MIN)


@pytest.mark.parametrize("data", [None, 7, {"note": {"sent_at": "no"}, "since": "soon", "last": 1}])
def test_a_state_file_that_cannot_be_read_is_left_out(data: Any) -> None:
    note = Leaving(LeavingConfig(), 30 * MIN, ZONE)
    note.restore(data)
    assert (note.note, note.pending, note.last, note.switch_on) == (None, None, None, True)


def test_a_clock_set_back_gives_no_second_note() -> None:
    home = Away()
    home.presence("away")
    home.wait(12 * MIN)
    home.now -= 3 * HOUR
    home.step()
    home.wait(5 * HOUR)
    assert len(home.sent) == 1


@pytest.mark.parametrize(
    "begin",
    [
        datetime(2030, 3, 31, 1, 55, tzinfo=ZONE),  # the clocks go forward at 02:00
        datetime(2030, 10, 27, 1, 55, tzinfo=ZONE),  # and back at 03:00
    ],
)
def test_the_days_the_clocks_change_count_real_minutes(begin: datetime) -> None:
    home = Away(now=begin.astimezone(ZoneInfo("UTC")))
    start = home.now
    home.presence("away")
    home.wait(3 * HOUR)
    assert home.at() == [start + 30 * MIN]


# --- the switch, failures -----------------------------------------------------------------------


def test_the_switch_off_judges_the_departure_and_sends_nothing() -> None:
    home = Away()
    home.note.turn(False)
    home.presence("away")
    home.wait(12 * MIN)
    assert (home.sent, home.note.last) == ([], "switched_off")
    home.note.turn(True)
    home.wait(HOUR)
    assert home.sent == []


def test_a_reading_that_fails_is_noted_and_not_tried_again() -> None:
    home = Away()
    home.presence("away")

    def broken() -> list[Item]:
        raise ValueError("broken")

    with pytest.raises(ValueError, match="broken"):
        home.note.step(
            NOON + 10 * MIN,
            Seen(NOON, False, "auto"),
            read=broken,
            holds=lambda _item: True,
            also_on=lambda: False,
        )
    assert home.note.last == "failed"
    home.now = NOON + 11 * MIN
    home.wait(HOUR)
    assert home.sent == []


# --- J13: the message ---------------------------------------------------------------------------


def named(kind: str, *names: str) -> list[Item]:
    return [Item(kind, name, name) for name in names]


@pytest.mark.parametrize(
    ("items", "english", "german"),
    [
        (named(WINDOW, "Room A"), "Window open: Room A.", "Fenster offen: Room A."),
        (named(MAYBE, "Room B"), "Maybe open: Room B.", "Vielleicht offen: Room B."),
        (named(MACHINE, "Dryer"), "Still running: Dryer.", "Läuft noch: Dryer."),
        (named(ALSO, "TV"), "On: TV.", "An: TV."),
        (
            named(ALSO, "TV") + named(WINDOW, "Room A") + named(MACHINE, "Dryer"),
            "Window open: Room A. Still running: Dryer. On: TV.",
            "Fenster offen: Room A. Läuft noch: Dryer. An: TV.",
        ),
        (
            named(WINDOW, "A", "B", "C", "D", "E", "F"),
            "Window open: A, B, C, D, E and 1 more.",
            "Fenster offen: A, B, C, D, E und 1 weitere.",
        ),
        (
            named(MAYBE, "A", "B", "C", "D", "E", "F", "G"),
            "Maybe open: A, B, C, D, E and 2 more.",
            "Vielleicht offen: A, B, C, D, E und 2 weitere.",
        ),
    ],
)
def test_the_message_has_a_part_for_what_there_is(
    items: list[Item], english: str, german: str
) -> None:
    assert written(text_of(items), "en") == english
    assert written(text_of(items), "de") == german


def test_the_message_has_its_title_id_and_button_and_no_time() -> None:
    home = Away()
    home.presence("away")
    message = None
    home.now = NOON + 10 * MIN
    message = home.step().message
    assert message is not None
    assert (message.key, str(message.title), message.tv) == (KEY, "Open or on", False)
    (button,) = message.buttons
    assert (button.action, str(button.title), button.uri) == (
        "URI",
        "Open dashboard",
        "/cave-heating/rooms",
    )
    assert not any(part.isdigit() for part in str(message.message))
