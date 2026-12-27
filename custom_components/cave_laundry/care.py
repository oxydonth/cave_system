"""Care by use (work package 93, concept sections 14.3, C13, and 17.3, L9 to L14).

Pure logic without Home Assistant: the entries of the key ``care`` in the file and their checks,
one entry's stored state, whether it is due, whether and when to tell (L11), and the phone's
action. The same file is in ``cave_laundry`` and ``cave_cooling``; a test holds the copies
identical.
"""

from __future__ import annotations

import copy
import math
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Final

# 1 to 5 entries of a machine or room.
MOST: Final = 5
_ID: Final = re.compile(r"[a-z](?:_?[a-z0-9])*")
ID_LENGTH: Final = 30
TASK_LENGTH: Final = 60
# Messages go out from 08:00 until before 21:00 local time (L11).
FIRST_HOUR: Final = 8
LAST_HOUR: Final = 21

type Add = Callable[[str, str], None]


@dataclass(frozen=True, slots=True)
class CareEntry:
    """One entry of ``care``: what to do, after how much use."""

    id: str
    task: str
    every: int


def _describe(value: object) -> str:
    return f'"{value}"' if isinstance(value, str) and value.isprintable() else repr(value)


def parse_care(
    raw: object, path: str, keys: tuple[str, str, str], least: int, most: int, add: Add
) -> tuple[CareEntry, ...]:
    """The entries of ``care``. ``keys`` are the fields of one, ``id``, ``task`` and then
    ``every_runs`` or ``every_hours``; ``add`` takes each problem with its field below ``path``.
    Returns what is valid."""
    key = keys[-1]
    if not isinstance(raw, list) or not 1 <= len(raw) <= MOST:
        add(path, f"must be a list of 1 to {MOST} entries, but is {_describe(raw)}")
        return ()
    found: list[CareEntry] = []
    seen: set[str] = set()
    for index, item in enumerate(raw):
        where = f"{path}[{index}]"
        if not isinstance(item, Mapping):
            add(where, f"must be a mapping of keys to values, but is {_describe(item)}")
            continue
        ok = True
        for name in item:
            if name not in keys:
                add(
                    f"{where}.{name}",
                    f"is not a known field; the known fields are: {', '.join(keys)}",
                )
                ok = False
        entry_id = item.get("id")
        if (
            not isinstance(entry_id, str)
            or len(entry_id) > ID_LENGTH
            or not _ID.fullmatch(entry_id)
        ):
            add(
                f"{where}.id",
                "is required: lower-case letters, digits and single underscores, starting with a "
                f"letter and not ending with an underscore, at most {ID_LENGTH} characters, but "
                f"is {_describe(entry_id)}",
            )
            ok = False
        elif entry_id in seen:
            add(f"{where}.id", f'"{entry_id}" is used twice')
            ok = False
        else:
            seen.add(entry_id)
        task = item.get("task")
        cleaned = ""
        if isinstance(task, str) and task.strip().isprintable():
            cleaned = task.strip().removesuffix(".").rstrip()
        if not cleaned or len(cleaned) > TASK_LENGTH:
            add(
                f"{where}.task",
                f"is required: what to do, in printable characters, at most {TASK_LENGTH}, but "
                f"is {_describe(task)}",
            )
            ok = False
        every = item.get(key)
        if isinstance(every, bool) or not isinstance(every, int) or not least <= every <= most:
            add(
                f"{where}.{key}",
                f"is required: a whole number from {least} to {most}, but is {_describe(every)}",
            )
            ok = False
        if ok:
            found.append(CareEntry(str(entry_id), cleaned, int(str(every))))
    return tuple(found)


@dataclass(slots=True)
class State:
    """What is kept of one entry (L14). ``since`` is when the count began, ``told`` the count it
    was last told at, ``seconds`` the time counted (the cooling's, L10)."""

    since: float
    told: int | None = None
    seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        """As stored."""
        return {"since": self.since, "told": self.told, "seconds": self.seconds}

    @classmethod
    def read(cls, data: object) -> State:
        """A stored state. Raises ``ValueError`` for what cannot be read."""
        if not isinstance(data, Mapping):
            raise ValueError("an entry is not a mapping")
        since, told, seconds = data.get("since"), data.get("told"), data.get("seconds", 0.0)
        for number in (since, seconds):
            if isinstance(number, bool) or not isinstance(number, int | float):
                raise ValueError("a moment or a time is not a number")
            if not math.isfinite(number) or number < 0:
                raise ValueError("a moment or a time is not a number")
        if told is not None and (isinstance(told, bool) or not isinstance(told, int) or told < 0):
            raise ValueError("told is not a count")
        return cls(float(str(since)), told, float(str(seconds)))


# The reader of a stored part (``stored.read_part``): the part's name, how it is read, and its
# first-start value when that fails.
type Reader = Callable[[str, Callable[[], Any], Callable[[], Any]], Any]


class Book:
    """The states of the configured entries, and what the store holds of others, which is
    written back unchanged (L14)."""

    def __init__(
        self,
        stored: object,
        entries: Iterable[tuple[str, str]],
        now: float,
        read: Reader,
    ) -> None:
        """``entries`` are the configured (machine or room, entry) ids."""
        # Whether there is something to store that the file does not hold.
        self.changed = False

        def whole() -> dict[str, Any]:
            found = stored["care"] if isinstance(stored, Mapping) else None
            if not isinstance(found, Mapping):
                raise ValueError("the counts are not a mapping")
            return dict(found)

        self._kept: dict[str, Any] = {} if stored is None else read("the counts", whole, dict)
        self.states: dict[tuple[str, str], State] = {}
        for owner, entry_id in entries:
            self.states[owner, entry_id] = self._state(owner, entry_id, now, read)

    def _state(self, owner: str, entry_id: str, now: float, read: Reader) -> State:
        part = self._kept.get(owner)
        raw = part.get(entry_id) if isinstance(part, Mapping) else part
        if raw is None:
            self.changed = True
            return State(now)

        def fresh() -> State:
            self.changed = True
            return State(now)

        state: State = read(f"care {owner}.{entry_id}", lambda: State.read(raw), fresh)
        if state.since > now:
            state.since = now
            self.changed = True
        return state

    def to_dict(self) -> dict[str, Any]:
        """As stored: what was kept of others, and the configured entries over it."""
        found = copy.deepcopy(self._kept)
        for (owner, entry_id), state in self.states.items():
            part = found.get(owner)
            if not isinstance(part, dict):
                part = found[owner] = {}
            part[entry_id] = state.to_dict()
        return {"care": found}


def due(count: int, every: int) -> bool:
    """Whether the care is due (L11)."""
    return count >= every


def check(state: State, count: int, every: int, local: datetime) -> tuple[bool, datetime | None]:
    """Whether to tell now (L11), and if it has to wait for the day, when to look again. Sets
    ``told`` to the count when it says to tell, so that a second call does not; forgets a ``told``
    above the count (L14). ``local`` is the local time."""
    if state.told is not None and state.told > count:
        state.told = None
    told = state.told
    if not due(count, every) or not (told is None or told < every or count >= told + every):
        return False, None
    if FIRST_HOUR <= local.hour < LAST_HOUR:
        state.told = count
        return True, None
    morning = local.replace(hour=FIRST_HOUR, minute=0, second=0, microsecond=0)
    if local.hour >= LAST_HOUR:
        morning += timedelta(days=1)
    return False, morning


def phone_action(prefix: str, owner: str, entry_id: str, since: float) -> str:
    """The action of the phone's button "Done", which acts only on the count it was sent for
    (L13)."""
    return f"{prefix}:{owner}|{entry_id}|{int(since)}"


def pressed(action: object, prefix: str, owner: str, entry_id: str, state: State) -> bool:
    """Whether ``action`` is the button "Done" of a message that was sent for the entry's present
    count (L13)."""
    return state.told is not None and action == phone_action(prefix, owner, entry_id, state.since)
