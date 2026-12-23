"""When the city's form is asked, and what becomes of its calendar (concept section 21.2, T8,
T9 and T11).

Pure: no import of Home Assistant, no clock and no network of its own. :class:`State` is what a
home with ``form`` keeps in the integration's store beside what was sent. Nothing in it is taken
or derived from the address (T12).
"""

from __future__ import annotations

import hashlib
import secrets
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Any, Final

from .dates import Dates, dumps, merge
from .form import FORM_CHANGED, NOT_A_CALENDAR, REFUSED, STREET_UNKNOWN, UNREACHABLE
from .ics import Calendar
from .schema import BinsConfig

BIN_MISSING: Final = "bin_missing"
ENDS_EARLIER: Final = "ends_earlier"
PROBLEMS: Final = (
    UNREACHABLE,
    REFUSED,
    FORM_CHANGED,
    STREET_UNKNOWN,
    NOT_A_CALENDAR,
    BIN_MISSING,
    ENDS_EARLIER,
)

# The hours in which a try begins, as minutes of the day (09:00 to 17:00).
EARLIEST: Final = 9 * 60
LATEST: Final = 17 * 60
# With more days of dates than this a try a month is enough.
MANY_DAYS: Final = 14
MONTH: Final = (25, 35)
WEEK: Final = 7
FAILURES_UNTIL_WEEKLY: Final = 14
FORCED_A_DAY: Final = 3
EARLIER_BY: Final = timedelta(days=7)

REGULAR: Final = "regular"
FORCED: Final = "forced"


def minute_of_day() -> int:
    """A random minute between 09:00 and 17:00."""
    return EARLIEST + secrets.randbelow(LATEST - EARLIEST)


def month_wait() -> int:
    return MONTH[0] + secrets.randbelow(MONTH[1] - MONTH[0] + 1)


@dataclass(frozen=True, slots=True)
class State:
    """The form's dates and how asking went."""

    dates: Dates = field(default_factory=dict)
    fetched: date | None = None
    """The day of the last calendar taken from the form."""
    problem: str | None = None
    unknown: tuple[date, ...] = ()
    """The unknown entries of the last calendar taken from the form."""
    to_name: tuple[date, ...] = ()
    """Of those, the new ones no message has named yet."""
    hand: str | None = None
    """The fingerprint of the last judged content of ``bins-dates.json``."""
    mark: str | None = None
    compare: bool = True
    pending: bool = False
    """A new change mark waits for its try."""
    tried: tuple[date, ...] = ()
    forced: tuple[date, ...] = ()
    success: date | None = None
    failures: int = 0
    blocked: date | None = None
    """No try before this day (after a 403 or 429)."""
    wait: int = 30
    minute: int = field(default_factory=lambda: minute_of_day())

    def limits(self) -> State:
        """What stays when ``form`` is taken out: how often the city was asked, never its
        dates."""
        return State(
            tried=self.tried,
            forced=self.forced,
            success=self.success,
            failures=self.failures,
            blocked=self.blocked,
            wait=self.wait,
            minute=self.minute,
        )


def notice_mark(state: State, mark: str | None) -> State:
    """A new change mark: the form's next calendar is not compared, and it is asked for at
    once (T8, T9)."""
    if mark is None or mark == state.mark:
        return state
    return replace(state, mark=mark, compare=False, pending=True)


def ends_earlier(
    config: BinsConfig,
    stored: Mapping[str, Sequence[date]],
    new: Mapping[str, Sequence[date]],
    today: date,
) -> bool:
    """A bin that is collected all year ends more than 7 days before its stored date (T8)."""
    for item in config.bins:
        old = max(stored.get(item.id, ()), default=None)
        if item.seasonal or old is None or old < today:
            continue
        newest = max(new.get(item.id, ()), default=None)
        if newest is None or newest < old - EARLIER_BY:
            return True
    return False


def take_hand(
    state: State, config: BinsConfig, dates: Mapping[str, Sequence[date]], today: date
) -> State:
    """The content of ``bins-dates.json``, judged once: always compared (T8)."""
    if not any(dates.values()):
        return state
    fingerprint = hashlib.sha256(dumps(dates).encode("utf-8")).hexdigest()
    if fingerprint == state.hand:
        return state
    if ends_earlier(config, state.dates, dates, today):
        return replace(state, hand=fingerprint, problem=ENDS_EARLIER)
    first = min(day for days in dates.values() for day in days)
    return replace(
        state,
        hand=fingerprint,
        dates=merge(state.dates, dates, today, first),
        problem=None if state.problem == ENDS_EARLIER else state.problem,
    )


def _settled(state: State, today: date) -> State:
    """A block further ahead than a block lasts was set by a wrong clock: a week from now."""
    latest = today + timedelta(days=WEEK)
    if state.blocked is not None and state.blocked > latest:
        return replace(state, blocked=latest)
    return state


def try_due(state: State, now: datetime, days_left: int) -> tuple[State, str | None]:
    """Whether the city is asked at ``now`` (local time), and why (T9). The state returned is
    to be kept."""
    today = now.date()
    state = _settled(state, today)
    if state.blocked is not None and today < state.blocked:
        return state, None
    if state.pending and state.forced.count(today) < FORCED_A_DAY:
        return state, FORCED
    if today in state.tried or not EARLIEST <= now.hour * 60 + now.minute < LATEST:
        return state, None
    if now.hour * 60 + now.minute < state.minute:
        return state, None
    last = state.tried[-1] if state.tried else None
    # A last try that lies ahead was made by a wrong clock.
    if last is None or last > today:
        return state, REGULAR
    if days_left > MANY_DAYS:
        if state.failures:
            due = last + timedelta(days=WEEK)
        else:
            due = (state.success or last) + timedelta(days=state.wait)
    else:
        weekly = state.failures >= FAILURES_UNTIL_WEEKLY
        due = last + timedelta(days=WEEK if weekly else 1)
    return state, REGULAR if today >= due else None


def started(state: State, today: date, why: str) -> State:
    """Counted before the try starts, as a failed one until it says otherwise, so that a stop
    in the middle of it asks no second time (T9)."""
    return replace(
        state,
        tried=(*state.tried, today)[-60:],
        forced=(*state.forced, today)[-10:] if why == FORCED else state.forced,
        pending=False,
        failures=state.failures + 1,
        minute=minute_of_day(),
    )


def failed(state: State, today: date, word: str) -> State:
    blocked = today + timedelta(days=WEEK) if word == REFUSED else state.blocked
    return replace(state, problem=word, blocked=blocked)


def readable(state: State, today: date) -> State:
    """The city gave out a calendar: no failure, whether it is taken or not."""
    return replace(state, failures=0, success=today, wait=month_wait())


def incomplete(state: State, today: date) -> State:
    return replace(readable(state, today), problem=BIN_MISSING)


def take_form(state: State, config: BinsConfig, found: Calendar, today: date) -> State:
    """A sound calendar of the form: compared with the stored dates, unless the change mark is
    new (T8); its new unknown entries are to be named (T11)."""
    state = readable(state, today)
    if state.compare and ends_earlier(config, state.dates, found.dates, today):
        return replace(state, problem=ENDS_EARLIER)
    unknown = tuple(day for day in found.unknown if day >= today)
    new = Counter(unknown) - Counter(state.unknown)
    to_name = {day for day in (*state.to_name, *new) if day in unknown}
    return replace(
        state,
        dates=merge(state.dates, found.dates, today, found.first),
        fetched=today,
        compare=True,
        problem=None,
        unknown=unknown,
        to_name=tuple(sorted(to_name)),
    )


# --- stored ---------------------------------------------------------------------------------------


def _iso(day: date | None) -> str | None:
    return None if day is None else day.isoformat()


def to_data(state: State) -> dict[str, Any]:
    return {
        "dates": {bin_id: [_iso(day) for day in days] for bin_id, days in state.dates.items()},
        "fetched": _iso(state.fetched),
        "problem": state.problem,
        "unknown": [_iso(day) for day in state.unknown],
        "to_name": [_iso(day) for day in state.to_name],
        "hand": state.hand,
        "mark": state.mark,
        "compare": state.compare,
        "pending": state.pending,
        "tried": [_iso(day) for day in state.tried],
        "forced": [_iso(day) for day in state.forced],
        "success": _iso(state.success),
        "failures": state.failures,
        "blocked": _iso(state.blocked),
        "wait": state.wait,
        "minute": state.minute,
    }


def from_data(data: object) -> State:
    """What ``to_data`` wrote; raises for anything else (``stored.read_part`` reports it)."""
    if data is None:
        return State()
    if not isinstance(data, dict):
        raise TypeError("not a mapping")

    def day(value: object) -> date | None:
        return None if value is None else date.fromisoformat(value)  # type: ignore[arg-type]

    def days(value: object) -> tuple[date, ...]:
        if not isinstance(value, list):
            raise TypeError("not a list")
        return tuple(date.fromisoformat(item) for item in value)

    def text(value: object) -> str | None:
        if value is not None and not isinstance(value, str):
            raise TypeError("not a text")
        return value

    def number(value: object) -> int:
        if not isinstance(value, int):
            raise TypeError("not a number")
        return value

    problem = text(data["problem"])
    return State(
        dates={str(bin_id): days(listed) for bin_id, listed in data["dates"].items()},
        fetched=day(data["fetched"]),
        problem=problem if problem in PROBLEMS else None,
        unknown=days(data["unknown"]),
        to_name=days(data["to_name"]),
        hand=text(data["hand"]),
        mark=text(data["mark"]),
        compare=bool(data["compare"]),
        pending=bool(data["pending"]),
        tried=days(data["tried"]),
        forced=days(data["forced"]),
        success=day(data["success"]),
        failures=number(data["failures"]),
        blocked=day(data["blocked"]),
        wait=number(data["wait"]),
        minute=number(data["minute"]),
    )
