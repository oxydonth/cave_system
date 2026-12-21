"""Rule W14b of concept section 5.10: the guess tells a door from a window.

Synthetic dew points, one state a minute at 20 °C, through the pure module: after a rise (a
shower, a hood's exhaust) an opened door lets the moisture out and the dew point falls back to
the room's level before the rise, which no window does. ``DOORLESS`` is the same configuration
with the rule's two thresholds at their lowest (``guess_deep`` 1.0 K is below ``guess_fall``), so
that every fall of 1.1 K counts: the guess as it was before W14b.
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
T = "sensor.room_temperature"
H = "sensor.room_humidity"
ROOM = GuessRoom("room", "Room", T, H)
GUESS = WindowReminderConfig(guess=True)
DOORLESS = replace(GUESS, guess_deep=1.0)
LEVEL = 8.0


def humidity(dew: float) -> float:
    """The relative humidity in % that gives the dew point ``dew`` at 20 °C (Magnus)."""
    return 100 * math.exp(MAGNUS_B * dew / (MAGNUS_C + dew) - MAGNUS_B * 20 / (MAGNUS_C + 20))


def ramp(start: float, end: float, minutes: int) -> list[float]:
    return [start + (end - start) * step / minutes for step in range(1, minutes + 1)]


def run(
    dews: Sequence[float],
    config: WindowReminderConfig = GUESS,
    *,
    restart_at: int | None = None,
) -> int | None:
    """The minute of the first notification for one dew point a minute, or None. With
    ``restart_at`` a new guess takes over at that minute, with no history."""
    guess = WindowGuess(config, (ROOM,), timedelta(hours=3))
    for minute, dew in enumerate(dews):
        now = START + minute * MIN
        if minute == restart_at:
            guess = WindowGuess(config, (ROOM,), timedelta(hours=3))
        guess.observe(T, "20", now)
        guess.observe(H, str(humidity(dew)), now)
        sent = guess.step(now, Conditions(outdoor=3.0), switch_on=True, heard={T: now, H: now})
        if any(message.message is not None for message in sent):
            return minute
    return None


def shower(peak: float, then: Sequence[float]) -> list[float]:
    """Two hours at the level, a rise to ``peak`` in 10 minutes, 20 minutes there, ``then``."""
    return [LEVEL] * 120 + ramp(LEVEL, peak, 10) + [peak] * 20 + list(then)


def test_a_door_after_a_shower_is_no_window() -> None:
    dews = shower(9.8, ramp(9.8, LEVEL + 0.1, 15) + [LEVEL + 0.1] * 30)
    assert run(dews, DOORLESS) is not None  # the guess as it was: a false report
    assert run(dews) is None


def test_a_window_after_a_shower_is_guessed_later_than_before() -> None:
    dews = shower(9.8, ramp(9.8, LEVEL - 0.6, 25) + [LEVEL - 0.6] * 30)
    before = run(dews, DOORLESS)
    after = run(dews)
    assert before is not None
    assert after is not None
    assert after > before
    assert dews[after] < LEVEL  # not before the dew point is below the level before the rise


def test_a_deep_fall_is_a_window_whatever_the_level_before() -> None:
    dews = shower(11.0, ramp(11.0, 8.4, 20) + [8.4] * 30)  # 2.6 K down, back above the level
    minute = run(dews)
    assert minute is not None
    assert run(dews, replace(GUESS, guess_deep=5.0)) is None  # only the deep rule let it through


def test_an_airing_without_a_rise_begins_at_the_same_moment_as_before() -> None:
    dews = [LEVEL + 2] * 120 + ramp(LEVEL + 2, LEVEL, 10) + [LEVEL] * 30
    minute = run(dews)
    assert minute is not None
    assert minute == run(dews, DOORLESS)


def test_a_restart_without_history_behaves_as_before() -> None:
    dews = shower(9.8, ramp(9.8, LEVEL + 0.1, 15) + [LEVEL + 0.1] * 30)
    peak_plateau = 135  # a start of Home Assistant while the shower's moisture is in the room
    assert run(dews, restart_at=peak_plateau) is not None
    assert run(dews, restart_at=peak_plateau) == run(dews, DOORLESS, restart_at=peak_plateau)


def test_the_history_is_bounded() -> None:
    guess = WindowGuess(GUESS, (ROOM,), timedelta(hours=3))
    for minute in range(1500):
        now = START + minute * MIN
        guess.observe(T, "20", now)
        guess.observe(H, str(humidity(LEVEL + (minute % 7) * 0.01)), now)
        guess.step(now, Conditions(outdoor=3.0), switch_on=True, heard={T: now, H: now})
    lows = guess.tracks["room"].lows
    assert len(lows) <= (GUESS.guess_within + GUESS.guess_baseline) / MIN + 1


def test_a_baseline_shorter_than_the_rise_sees_the_level_it_rose_to() -> None:
    # The rise came more than ``guess_baseline`` before the peak: its low is out of the baseline.
    slow = (
        [LEVEL] * 60 + ramp(LEVEL, 9.8, 100) + [9.8] * 10 + ramp(9.8, LEVEL + 0.1, 15) + [8.1] * 30
    )
    assert run(slow) is None
    short = replace(GUESS, guess_baseline=timedelta(minutes=30))
    assert run(slow, short) is not None
