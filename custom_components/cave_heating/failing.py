"""What of the heating keeps failing, and what the owner is told of it (work package 113).

The controller calls every feature through a guard (``runtime.py``, ``_guarded``): one that raises
stops nothing else. What fails so is logged once and named here until it works again. After
``FAILING_TOLD`` one repair notice names it, so that a feature does not stay away unnoticed.

Most hooks are asked at every evaluation, some only when something happens (a turn at a
thermostat, the changed clock, a start). Such a one that failed once does not fail for as long as
nobody asks again: what counts is how long its tries have failed, from the first to the last.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import Final

from .clock_step import ClockStep
from .texts import text

# How long something has to fail before it is told: long enough for one bad reading that is gone
# at the next one, and for a start.
FAILING_TOLD: Final = timedelta(minutes=10)

# Hooks whose failure lasts until they are asked again: what is not set up stays away, a feature
# that could not say which sensors it reads and whose states it is told hears of none of them, and
# of an entity's state that could not be taken (its name follows) nothing newer is known. Whether
# the file asks for an entity (its platform and key follow) or for the feature ("it") is asked on a
# reload, and an entity that could not be added (named the same way) is tried again on one.
SET_UP: Final = "its configuration"
SENSORS: Final = "its sensors"
LISTENS: Final = "what it listens to"
HEARS: Final = "what it hears of "
WANTED: Final = "whether the file asks for "
ADDS: Final = "adding "
LASTS: Final = tuple(f": {hook}" for hook in (SET_UP, SENSORS, LISTENS, HEARS, WANTED, ADDS))
RANGES: Final = "what the thermostats accept"
# What a feature does when a hook of its evaluation has failed (``Feature.step_failed``).
AFTER_FAILURE: Final = "what follows its failure"
# And once its evaluation has worked (``Feature.step_ok``).
AFTER_SUCCESS: Final = "what follows its evaluation"

# A feature by its name in the code (``Feature.name``), and the words the owner knows it by, for
# those that do not say them in their class yet (``Feature.words``, work package 118).
WORDS: Final[dict[str, str]] = {
    "the outdoor temperature": "failing_outdoor",
    "the summer mode": "failing_summer",
    "guest mode": "failing_guests",
    "the presence": "failing_presence",
    "the warm-up on request": "failing_on_our_way",
    "the days off": "failing_days_off",
    "the radiator check": "failing_radiator_check",
    "the pre-heat": "failing_preheat",
    "the insights": "failing_insights",
    # Not which one: the note goes out when everybody leaves (concept section 5.18, J12).
    "an optional message": "failing_optional",
    "the window-open reminder": "failing_window_reminder",
    "the window guess": "failing_window_guess",
    "the holiday mode": "failing_holiday",
    "the mould guard": "failing_mould",
    "the question about a new phone": "failing_new_phone",
    "the summer hints": "failing_summer_hints",
    "the book of days": "failing_book",
    "the sensor correction": "failing_correction",
    RANGES: "failing_ranges",
}


class Failing:
    """What failed at its last try, by the name the guard calls it by."""

    def __init__(self) -> None:
        """Nothing fails."""
        self.kinds: dict[str, str] = {}  # with the kind of error, for the diagnostics
        self._tries: dict[str, tuple[datetime, datetime]] = {}  # the first and the last

    def failed(self, name: str, err: Exception, now: datetime) -> bool:
        """It failed; whether that is new."""
        new = name not in self.kinds
        self.kinds[name] = type(err).__name__
        self._tries[name] = self._tries.get(name, (now, now))[0], now
        return new

    def works(self, name: str) -> None:
        """It works, or nothing asks for it any more."""
        if self.kinds:
            self.kinds.pop(name, None)
            self._tries.pop(name, None)

    def forget(self, gone: Callable[[str], bool]) -> None:
        """Nothing asks any more for the names that ``gone`` says."""
        for name in [name for name in self.kinds if gone(name)]:
            self.works(name)

    def clock_stepped(self, step: ClockStep) -> None:
        """The clock was set back: it is told no later for it."""
        self._tries = {
            name: (step.start(first), step.start(last))
            for name, (first, last) in self._tries.items()
        }

    def lasting(self, now: datetime) -> list[str]:
        """What has failed for ``FAILING_TOLD``."""
        found = []
        for name, (first, last) in self._tries.items():
            until = now if any(hook in name for hook in LASTS) else last
            if until >= first + FAILING_TOLD:
                found.append(name)
        return found

    def next_told(self) -> list[datetime]:
        """When each will have failed for that long, if it still does."""
        return [first + FAILING_TOLD for first, _last in self._tries.values()]


def words(name: str, language: str, room_name: Callable[[str], str], own: Mapping[str, str]) -> str:
    """What the owner is told of ``name``: a feature by its own words, without the hook. ``own``:
    the features' ``words`` by their names."""
    part = name.partition(": ")[0]
    if key := own.get(part) or WORDS.get(part):
        return text(key, language)
    if name.startswith("what ") and name.endswith(" shows"):
        return text("failing_display", language, entity=name[len("what ") : -len(" shows")])
    if name.startswith("room "):
        room = name[len("room ") :].partition(": ")[0]
        return text("failing_room", language, room=room_name(room))
    return text("failing_other", language, name=name)


def told(
    names: list[str], language: str, room_name: Callable[[str], str], own: Mapping[str, str]
) -> str:
    """The notice's list, one line for each part."""
    return "\n".join(
        f"- {line}" for line in sorted({words(name, language, room_name, own) for name in names})
    )
