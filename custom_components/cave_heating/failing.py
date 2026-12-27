"""What of the heating keeps failing, and what the owner is told of it (work package 113).

The controller calls every feature through a guard (``runtime.py``, ``_guarded``): one that raises
stops nothing else. What fails so is logged once and named here until it works again. After
``FAILING_TOLD`` one repair notice names it, so that a feature does not stay away unnoticed.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Final

from .clock_step import ClockStep
from .texts import text

# How long something has to fail before it is told: long enough for one bad reading that is gone
# at the next one, and for a start.
FAILING_TOLD: Final = timedelta(minutes=10)

# A feature by its name in the code (``Feature.name``), and the words the owner knows it by.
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
    "the question about a new device": "failing_new_device",
    "the summer hints": "failing_summer_hints",
    "the airing reminder": "failing_airing",
    "the dry-air hint": "failing_dry_air",
    "the book of days": "failing_book",
    "the sensor correction": "failing_correction",
}


class Failing:
    """What failed at its last try, by the name the guard calls it by."""

    def __init__(self) -> None:
        """Nothing fails."""
        self.kinds: dict[str, str] = {}  # with the kind of error, for the diagnostics
        self._since: dict[str, datetime] = {}

    def failed(self, name: str, err: Exception, now: datetime) -> bool:
        """It failed; whether that is new."""
        new = name not in self.kinds
        self.kinds[name] = type(err).__name__
        self._since.setdefault(name, now)
        return new

    def works(self, name: str) -> None:
        """It works, or nothing asks for it any more."""
        if self.kinds:
            self.kinds.pop(name, None)
            self._since.pop(name, None)

    def forget(self, gone: Callable[[str], bool]) -> None:
        """Nothing asks any more for the names that ``gone`` says."""
        for name in [name for name in self.kinds if gone(name)]:
            self.works(name)

    def clock_stepped(self, step: ClockStep) -> None:
        """The clock was set back: it is told no later for it."""
        self._since = {name: step.start(since) for name, since in self._since.items()}

    def lasting(self, now: datetime) -> list[str]:
        """What has failed for ``FAILING_TOLD``."""
        return [name for name, since in self._since.items() if now >= since + FAILING_TOLD]

    def next_told(self) -> list[datetime]:
        """When each will have failed for that long."""
        return [since + FAILING_TOLD for since in self._since.values()]


def words(name: str, language: str, room_name: Callable[[str], str]) -> str:
    """What the owner is told of ``name``: a feature by its own words, without the hook."""
    if key := WORDS.get(name.partition(": ")[0]):
        return text(key, language)
    if name.startswith("what ") and name.endswith(" shows"):
        return text("failing_display", language, entity=name[len("what ") : -len(" shows")])
    if name.startswith("room "):
        room = name[len("room ") :].partition(": ")[0]
        return text("failing_room", language, room=room_name(room))
    return text("failing_other", language, name=name)


def told(names: list[str], language: str, room_name: Callable[[str], str]) -> str:
    """The notice's list, one line for each part."""
    return "\n".join(
        f"- {line}" for line in sorted({words(name, language, room_name) for name in names})
    )
