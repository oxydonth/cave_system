"""The home's recorded airings through the guess with its defaults (work package 56, acceptance).

``fixtures/window_guess/events.json`` holds the 18 events of the owner's home that the review of
the recordings analysed (``docs/reviews/window-guess-recordings.md``), as the owner decided on 16
December 2026: of each, only the room sensor's temperature and humidity states, by seconds from
the event's start (``null``: not known), with its kind, its end, its marks and whether its room has
a thermostat; no date and no time of day, no outdoor or hallway readings. Each event runs through
the module as the controller drives it: every state with its time, an evaluation after each and
once a minute, the device heard from at each state of either sensor (section 5.4).

Fixed by the acceptance: which events begin a guess and notify, which do not, that every guess on
a window whose closing is recorded is seen closed within the reminder's ``delay`` of 20 minutes,
and the falls outside the events. The times may move by up to 60 seconds from the review's table,
which evaluated every 10 seconds.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from custom_components.cave_heating.window_guess import GuessRoom, WindowGuess
from custom_components.cave_heating.window_reminder import Conditions, WindowReminderConfig

EVENTS = Path(__file__).parent / "fixtures" / "window_guess" / "events.json"
# Any moment will do: the recordings have no date. The UTC epoch of 2000 is far from them.
ORIGIN = datetime(2000, 1, 1, tzinfo=UTC)
ROOM = GuessRoom("room", "Room", "sensor.room_temperature", "sensor.room_humidity", heating=False)
EVERY = 60  # seconds: the controller's evaluation once a minute (W14)
MOVE = 60  # seconds a time may move from the review's table (work package 56, acceptance)
DELAY = 20 * 60  # the reminder's delay: a closing is seen within it


@dataclass(frozen=True)
class Guessed:
    """One guessed opening, in seconds from the event's start."""

    begins: float
    level_at: float
    ends: float | None  # None: not within the recording
    fall: float
    notified: bool


@cache
def events() -> dict[str, dict[str, Any]]:
    loaded: list[dict[str, Any]] = json.loads(EVENTS.read_text(encoding="utf-8"))
    return {event["id"]: event for event in loaded}


@cache
def run(event_id: str) -> tuple[Guessed, ...]:
    """The event through the module with the defaults; every opening it guessed."""
    event = events()[event_id]
    guess = WindowGuess(WindowReminderConfig(guess=True), (ROOM,), timedelta(hours=3))
    states = sorted(
        [
            (second, ROOM.temperature_sensor, value)
            for second, value in event["series"]["temperature"]
        ]
        + [(second, ROOM.humidity_sensor, value) for second, value in event["series"]["humidity"]],
        key=lambda item: item[0],
    )
    found: list[Guessed] = []
    heard: datetime | None = None
    track = guess.tracks[ROOM.id]

    def evaluate(second: float) -> None:
        now = ORIGIN + timedelta(seconds=second)
        reported = {} if heard is None else dict.fromkeys(guess.entities(), heard)
        messages = guess.step(now, Conditions(), switch_on=True, heard=reported)
        opening = track.opening
        if opening is not None and (not found or found[-1].ends is not None):
            found.append(
                Guessed(
                    begins=(opening.start - ORIGIN).total_seconds(),
                    level_at=(opening.level_at - ORIGIN).total_seconds(),
                    ends=None,
                    fall=opening.level - opening.lowest,
                    notified=opening.notified,
                )
            )
            assert [message.message is not None for message in messages] == [opening.notified]
        elif opening is None and found and found[-1].ends is None:
            last = found[-1]
            found[-1] = Guessed(last.begins, last.level_at, second, last.fall, last.notified)
            assert [message.message for message in messages] == [None]
        else:
            assert messages == []

    due: float | None = None
    for second, entity_id, value in states:
        while due is not None and due < second:
            evaluate(due)
            due += EVERY
        stamp = ORIGIN + timedelta(seconds=second)
        guess.observe(entity_id, None if value is None else str(value), stamp)
        if value is not None:
            heard = stamp  # both sensors are one device
        evaluate(second)
        due = second + EVERY
    return tuple(found)


# The review's table (docs/reviews/window-guess-recordings.md), with the moves of W14b (work package
# 67: an opening after a rise waits for the median to pass the level before it, or to fall by
# ``guess_deep``): of each opening the module guesses in a recording, when it begins, the last
# moment its level was held (None: not in the table), and when it ends (None: not recorded). The
# falls outside the events are among them.
TABLE: dict[str, list[tuple[float, float | None, float | None]]] = {
    "e01": [],  # the unlabelled fall outside the event, a door's by W14b
    "e02": [(4988, 310, 5610), (9177, None, None)],  # the second outside: unlabelled
    "e03": [(1000, 220, 9990)],
    "e04": [(2030, 280, 2860)],
    "e05": [(310, -2650, 820)],  # the door to a cold room
    "e06": [],
    "e07": [(6198, 3050, 14610), (18989, None, None)],  # the second: e09's window
    "e08": [],
    "e09": [(4541, 900, 26940)],  # the second, outside the event and unlabelled, is a door's
    "e10": [(2900, 560, 5600)],
    "e11": [(5129, 1820, None)],
    "e12": [(3963, 710, 10070)],
    "e13": [],
    "e14": [(-2010, None, -1640), (230, -50, None)],  # the first: the winter garden's door
    "n01": [],
    "n02": [(-830, None, -360)],  # before the eco change: unlabelled
    "n03": [],
    "n04": [],
}


def test_the_fixtures_hold_the_eighteen_events_and_nothing_else() -> None:
    """Only the room sensor's two series, by seconds; no outdoor or hallway readings."""
    assert sorted(events()) == sorted(TABLE)
    for event in events().values():
        assert set(event) == {
            "id",
            "room",
            "has_thermostat",
            "kind",
            "end_s",
            "marks",
            "note",
            "series",
        }
        assert set(event["series"]) == {"temperature", "humidity"}
        for series in event["series"].values():
            seconds = [second for second, _ in series]
            assert seconds == sorted(seconds)
            assert all(isinstance(second, int) for second in seconds)


@pytest.mark.parametrize("event_id", sorted(TABLE))
def test_each_event_gives_the_reviews_table(event_id: str) -> None:
    found = run(event_id)
    assert len(found) == len(TABLE[event_id]), found
    for guessed, (begins, level_at, ends) in zip(found, TABLE[event_id], strict=True):
        assert abs(guessed.begins - begins) <= MOVE, guessed
        assert level_at is None or abs(guessed.level_at - level_at) <= MOVE, guessed
        if ends is None:
            assert guessed.ends is None, guessed
        else:
            assert guessed.ends is not None, guessed
            assert abs(guessed.ends - ends) <= MOVE, guessed
        assert guessed.notified, "every recorded event was below 15 °C outside (W5 lets it through)"


def in_event(event_id: str) -> list[Guessed]:
    """The openings guessed between the event's start (e07: its tilting) and its end, with the
    review's grace before the start: 10 minutes for e11, whose start was estimated, 5 for e13 and
    e14, reported approximately, 2 for the others; none for the events without a window."""
    event = events()[event_id]
    start = event["marks"].get("tilted", 0)
    grace = {"e11": 600, "e13": 300, "e14": 300}.get(event_id, 120)
    if event_id.startswith("n"):
        grace = 0
    end = event["end_s"]
    return [
        guessed
        for guessed in run(event_id)
        if start - grace <= guessed.begins and (end is None or guessed.begins <= end)
    ]


LEFT_OPEN = ("e02", "e03", "e07", "e09", "e10", "e11", "e12")
GUESSED = (*LEFT_OPEN, "e04", "e14", "e05")
NOT_GUESSED = ("n01", "n02", "n03", "n04", "e01", "e06", "e08", "e13")


@pytest.mark.parametrize("event_id", GUESSED)
def test_every_window_left_open_the_tilt_e04_the_airing_e14_and_the_door_e05_are_guessed(
    event_id: str,
) -> None:
    (guessed,) = in_event(event_id)
    assert guessed.notified
    assert guessed.fall >= 1.1 - 1e-9


@pytest.mark.parametrize("event_id", NOT_GUESSED)
def test_the_events_without_a_window_and_the_accepted_misses_begin_nothing(event_id: str) -> None:
    assert in_event(event_id) == []


@pytest.mark.parametrize(
    "event_id", [event_id for event_id in GUESSED if event_id not in ("e05", "e11", "e14")]
)
def test_every_guess_on_a_window_whose_closing_is_recorded_is_seen_closed_within_the_delay(
    event_id: str,
) -> None:
    (guessed,) = in_event(event_id)
    closed = events()[event_id]["end_s"]
    assert guessed.ends is not None
    assert 0 <= guessed.ends - closed <= DELAY


def test_the_door_to_a_cold_room_is_seen_closed_while_it_is_still_open() -> None:
    """e05, accepted: the guess ends after its air has mixed, long before the door is shut."""
    (guessed,) = in_event("e05")
    assert guessed.ends is not None
    assert guessed.ends < events()["e05"]["end_s"] - 3600


@pytest.mark.parametrize(
    ("event_id", "begins"),
    [("e14", -2010), ("e07", 18989), ("n02", -830), ("e02", 9177)],
)
def test_the_four_falls_outside_the_events_that_remain_begin_a_guess(
    event_id: str, begins: float
) -> None:
    """The one before e14 (the winter garden's door to the garden, e13's other opening) and the
    one after e07 (e09's window) are labelled; the other two count as neither right nor wrong. Two
    more falls outside the events, e09's and e01's, were the door's kind and begin nothing."""
    outside = [guessed for guessed in run(event_id) if guessed not in in_event(event_id)]
    assert [round(guessed.begins) for guessed in outside] == [pytest.approx(begins, abs=MOVE)]


@pytest.mark.parametrize("event_id", ["e09", "e01"])
def test_the_two_falls_outside_the_events_that_were_a_doors_begin_nothing(event_id: str) -> None:
    assert [guessed for guessed in run(event_id) if guessed not in in_event(event_id)] == []
