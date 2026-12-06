"""The window-open reminder: rules W1 to W11 of concept section 5.10.

Pure logic without Home Assistant, as ``logic.py``, ``summer.py`` and ``insights.py``: every
function takes the time as an argument, so the tests drive simulated time, clock changes included.
The controller in ``runtime.py`` tells it every state of the rooms' window contacts and
``window_detection`` entities (:meth:`WindowReminder.observe`), and at every evaluation what holds
reminders back and the room sensors' readings (:meth:`WindowReminder.step`); it sends the messages
it gets back through ``script.cave_notify`` and removes the ones whose text is ``None``.

* :func:`sources` says which entities each room's reminder reads (W1).
* :class:`WindowReminder` follows the openings from contacts (W2, W3), the detected openings (W4,
  W4a), what holds a reminder back (W5), the leaving message (W6), the reminders shown again
  after a start (W7), and what a restart and a reload keep (W9); the texts and ids are W8's.

It sends no command and changes no room, mode or schedule (W11): all it returns is messages.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, tzinfo
from typing import Any, Final, Protocol

from .logic import Contact

TITLE: Final = "Window open"
# W8: one notification per room, ``cave_heating_window_<room id>``, and the leaving message's,
# which no room's id can make: ``window_`` + an id never reads ``windows_away``.
ROOM_KEY_PREFIX: Final = "window_"
AWAY_KEY: Final = "windows_away"
# W4a: a room that warms by this much since the detection began has its window closed.
RISE: Final = 0.5
# Below this the sensor's reading has not risen by RISE: readings are tenths, sums of floats not.
_EPSILON: Final = 1e-6

ASK: Final = (
    "It cannot tell whether the window has been closed since: if it is still open, close it."
)
CLOSE: Final = "Close it once the room is aired."
LAST: Final = "This is the last reminder until it has been closed."


@dataclass(frozen=True, slots=True)
class OtherRoom:
    """A room without a thermostat that gets reminders only (``other_rooms``)."""

    id: str
    name: str
    windows: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class WindowReminderConfig:
    """The ``window_reminder:`` block of ``heating.yaml``, with its defaults."""

    delay: timedelta = timedelta(minutes=20)
    repeat_every: timedelta = timedelta(minutes=30)
    repeats: int = 2
    colder_than: float = 15.0
    detection: bool = False
    on_leaving: bool = True
    other_rooms: tuple[OtherRoom, ...] = ()


class RoomLike(Protocol):
    """What :func:`sources` reads of a room of ``heating.yaml`` (``schema.RoomConfig``)."""

    @property
    def id(self) -> str: ...
    @property
    def name(self) -> str: ...
    @property
    def windows(self) -> tuple[str, ...]: ...
    @property
    def window_detection(self) -> tuple[str, ...]: ...
    @property
    def window_reminder(self) -> bool: ...


@dataclass(frozen=True, slots=True)
class Source:
    """One room's reminder: what it reads (W1), and whether it is a room of ``heating.yaml``."""

    id: str
    name: str
    contacts: tuple[str, ...] = ()
    detection: tuple[str, ...] = ()
    heating: bool = True


def sources(config: WindowReminderConfig, rooms: Iterable[RoomLike]) -> tuple[Source, ...]:
    """W1: each room's sources. Its contacts when it has any; only without contacts, and only
    with ``detection: true``, its ``window_detection``; nothing with neither, or with
    ``window_reminder: false``. Every entry of ``other_rooms`` reads its contacts."""
    result: list[Source] = []
    for room in rooms:
        if not room.window_reminder:
            continue
        if room.windows:
            result.append(Source(room.id, room.name, contacts=tuple(room.windows)))
        elif config.detection and room.window_detection:
            result.append(Source(room.id, room.name, detection=tuple(room.window_detection)))
    result.extend(
        Source(other.id, other.name, contacts=other.windows, heating=False)
        for other in config.other_rooms
    )
    return tuple(result)


def room_key(room_id: str) -> str:
    """W8: the key of a room's notification, below ``cave_heating_``."""
    return f"{ROOM_KEY_PREFIX}{room_id}"


@dataclass(frozen=True, slots=True)
class Message:
    """A notification to send, or with ``message`` ``None`` to remove from the UI."""

    key: str  # below ``cave_heating_``; a later one with the same key replaces it
    title: str
    message: str | None
    copy: bool = True  # False: in the UI only, nothing pushed (W7)


@dataclass(frozen=True, slots=True)
class Conditions:
    """What the controller knows at an evaluation, for W4a, W5 and W6."""

    outdoor: float | None = None  # sensor.cave_outdoor_temperature; None: no value, or none
    summer_off: bool = False  # the home mode is ``off``
    rooms_off: frozenset[str] = frozenset()  # rooms of heating.yaml switched ``off``
    away: bool = False  # row 5's condition: home mode ``away``, or nobody home past the delay
    readings: Mapping[str, float | None] = field(default_factory=dict)  # fresh room sensors


@dataclass(slots=True)
class Opening:
    """An opening from contacts (W2, W3)."""

    start: datetime
    due: datetime  # when the next reminder is due
    at_start: bool = False  # begun at a start, its real start not known (W9)
    sent: int = 0  # reminders sent; only these count
    text: str | None = None  # the last reminder's text, shown again after a start (W7)


@dataclass(slots=True)
class Detected:
    """A detected opening waiting for its one reminder (W4), with W4a's lowest reading."""

    start: datetime
    lowest: float | None = None


def _datetime(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _celsius(value: float) -> str:
    """An outdoor temperature as the texts show it: to a tenth, without a trailing zero."""
    return f"{round(value, 1) + 0.0:g} °C"


def _minutes(minutes: int) -> str:
    """A duration in words: ``20 minutes``, ``1 hour``, ``2 hours and 5 minutes``."""
    hours, rest = divmod(minutes, 60)
    parts = []
    if hours:
        parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
    if rest or not hours:
        parts.append(f"{rest} minute{'s' if rest != 1 else ''}")
    return " and ".join(parts)


class WindowReminder:
    """The reminders of every room (W2 to W9); one per controller while the block is configured."""

    def __init__(self, config: WindowReminderConfig, rooms: Sequence[Source], zone: tzinfo) -> None:
        """Nothing open, nothing known of any contact; the switch on (its first state)."""
        self.config = config
        self.zone = zone
        self.rooms: dict[str, Source] = {}
        self.switch_on = True
        self.openings: dict[str, Opening] = {}
        self.detected: dict[str, Detected] = {}
        # Each entity's state as last told, and its last available state (True: on). Only the
        # latter is kept across a restart (W9): the states are read again at the start.
        self._states: dict[str, Contact] = {}
        self._last: dict[str, bool] = {}
        # Whether the leaving message was dealt with for the present time away (W6); None until
        # the first evaluation, which sends none for a home that was away already.
        self.away_noted: bool | None = None
        self._outbox: list[Message] = []
        self.configure(config, rooms)

    # --- Configuration, restart and reload (W9) --------------------------------------------------

    def configure(self, config: WindowReminderConfig, rooms: Sequence[Source]) -> None:
        """Take the configuration in effect: at a start and on a reload.

        A room that keeps a contact keeps its opening, and one that keeps a ``window_detection``
        source its detected opening; a room that loses them loses them, and its notification is
        removed from the UI. What is known of an entity no room reads any more is forgotten.
        """
        self.config = config
        before = self.rooms
        self.rooms = {room.id: room for room in rooms}
        removed: dict[str, None] = {}
        for room_id in list(self.openings):
            room = self.rooms.get(room_id)
            if room is None or not room.contacts:
                del self.openings[room_id]
                removed[room_id] = None
        for room_id in list(self.detected):
            room = self.rooms.get(room_id)
            if room is None or not room.detection:
                del self.detected[room_id]
        # A room the reminder no longer covers loses its notification, a detected opening's too.
        removed.update(dict.fromkeys(room_id for room_id in before if room_id not in self.rooms))
        for room_id in removed:
            self._remove(room_id)
        entities = {entity for room in rooms for entity in (*room.contacts, *room.detection)}
        self._states = {key: value for key, value in self._states.items() if key in entities}
        self._last = {key: value for key, value in self._last.items() if key in entities}

    def close(self) -> list[Message]:
        """The block is gone from the file: every room's notification is removed (W9)."""
        for room_id in self.rooms:
            self._remove(room_id)
        self.openings.clear()
        self.detected.clear()
        return self._drain()

    def covered(self) -> list[str]:
        """W10: the ids of the rooms of ``heating.yaml`` the reminder covers, in file order."""
        return [room.id for room in self.rooms.values() if room.heating]

    def to_dict(self) -> dict[str, Any]:
        """What the state file keeps (W9)."""
        return {
            "switch": self.switch_on,
            "away_noted": self.away_noted,
            "contacts": dict(self._last),
            "openings": {
                room_id: {
                    "start": opening.start.isoformat(),
                    "due": opening.due.isoformat(),
                    "at_start": opening.at_start,
                    "sent": opening.sent,
                    "text": opening.text,
                }
                for room_id, opening in self.openings.items()
            },
            "detected": {
                room_id: {"start": detected.start.isoformat(), "lowest": detected.lowest}
                for room_id, detected in self.detected.items()
            },
        }

    def restore(self, data: object) -> None:
        """Take what the state file kept, for the rooms that still read the same kind of source.

        Anything that cannot be read is left out, so a damaged file loses an opening rather than
        stopping the heating.
        """
        if not isinstance(data, Mapping):
            return
        if isinstance(data.get("switch"), bool):
            self.switch_on = data["switch"]
        if isinstance(data.get("away_noted"), bool):
            self.away_noted = data["away_noted"]
        contacts = data.get("contacts")
        entities = {e for room in self.rooms.values() for e in (*room.contacts, *room.detection)}
        if isinstance(contacts, Mapping):
            self._last = {
                str(key): value
                for key, value in contacts.items()
                if isinstance(value, bool) and key in entities
            }
        openings = data.get("openings")
        for room_id, raw in (openings if isinstance(openings, Mapping) else {}).items():
            room = self.rooms.get(room_id)
            if room is None or not room.contacts or not isinstance(raw, Mapping):
                continue
            start, due, sent = (
                _datetime(raw.get("start")),
                _datetime(raw.get("due")),
                raw.get("sent"),
            )
            if start is None or due is None or isinstance(sent, bool) or not isinstance(sent, int):
                continue
            text = raw.get("text")
            self.openings[room_id] = Opening(
                start=start,
                due=due,
                at_start=raw.get("at_start") is True,
                sent=sent,
                text=text if isinstance(text, str) else None,
            )
        detected = data.get("detected")
        for room_id, raw in (detected if isinstance(detected, Mapping) else {}).items():
            room = self.rooms.get(room_id)
            if room is None or not room.detection or not isinstance(raw, Mapping):
                continue
            start = _datetime(raw.get("start"))
            if start is not None:
                self.detected[room_id] = Detected(start, _number(raw.get("lowest")))

    def started(self, now: datetime) -> None:
        """Home Assistant has finished starting, and every source has been read (W7, W9).

        Each opening kept that has had a reminder shows its last one again, in the UI only. A
        detected opening whose reminder fell due while Home Assistant was stopped is dropped: it
        would say less than it did.
        """
        for room_id, opening in self.openings.items():
            if opening.sent and opening.text is not None:
                self._outbox.append(Message(room_key(room_id), TITLE, opening.text, copy=False))
        for room_id, detected in list(self.detected.items()):
            if detected.start + self.config.delay <= now:
                del self.detected[room_id]

    # --- What the sources say (W2, W4) ---------------------------------------------------------

    def observe(
        self, entity_id: str, state: Contact, changed: datetime, *, at_start: bool = False
    ) -> None:
        """An entity's state, and since when it holds.

        ``at_start`` is the first reading at a start: a contact found ``on`` then begins an
        opening whose real start is not known (W9), and a ``window_detection`` entity's first
        state begins nothing (W4).
        """
        previous = self._states.get(entity_id)
        was_off = self._last.get(entity_id) is False
        self._states[entity_id] = state
        if state is Contact.OPEN:
            self._last[entity_id] = True
        elif state is Contact.CLOSED:
            self._last[entity_id] = False
        for room in self.rooms.values():
            if entity_id in room.contacts:
                self._contacts_changed(room, changed, at_start=at_start)
            if entity_id in room.detection:
                self._detection(room, previous, state, changed, was_off=was_off)

    def _contacts_changed(self, room: Source, changed: datetime, *, at_start: bool) -> None:
        """W2: an opening begins when a contact is ``on`` and none was, and ends when all are
        ``off``; while none is ``on`` and one is not known, it goes on."""
        states = [self._states.get(entity) for entity in room.contacts]
        opening = self.openings.get(room.id)
        if opening is None and Contact.OPEN in states:
            self.openings[room.id] = Opening(
                start=changed, due=changed + self.config.delay, at_start=at_start
            )
        elif opening is not None and all(state is Contact.CLOSED for state in states):
            del self.openings[room.id]
            self._remove(room.id)

    def _detection(
        self,
        room: Source,
        previous: Contact | None,
        state: Contact,
        changed: datetime,
        *,
        was_off: bool,
    ) -> None:
        """W4: ``on`` from ``off``, or from not known when the last available state was ``off``,
        begins a detected opening, unless one of the room's is waiting for its reminder. The
        first state after a start (``previous`` ``None``) begins nothing."""
        if state is not Contact.OPEN or previous is None or room.id in self.detected:
            return
        if previous is Contact.CLOSED or (
            previous in (Contact.SILENT, Contact.MISSING) and was_off
        ):
            self.detected[room.id] = Detected(changed)

    # --- The reminders (W3 to W6) --------------------------------------------------------------

    def held(self, room: Source, conditions: Conditions) -> bool:
        """W5: whether a reminder of the room may not go out now."""
        outdoor = conditions.outdoor
        return (
            not self.switch_on
            or conditions.summer_off
            or (room.heating and room.id in conditions.rooms_off)
            or (outdoor is not None and outdoor >= self.config.colder_than)
        )

    def _open(self, room: Source) -> bool:
        """W2: a contact of the room is ``on``; otherwise the window is closed or not known."""
        return any(self._states.get(entity) is Contact.OPEN for entity in room.contacts)

    def step(self, now: datetime, conditions: Conditions) -> list[Message]:
        """Send what is due and nothing holds back; return the messages, removals first."""
        for room_id, detected in list(self.detected.items()):
            room = self.rooms[room_id]
            reading = conditions.readings.get(room_id)
            if reading is not None and (detected.lowest is None or reading < detected.lowest):
                detected.lowest = reading
            if now < detected.start + self.config.delay:
                continue
            del self.detected[room_id]
            if self.held(room, conditions) or self._warmed(detected, reading):
                continue
            self._outbox.append(
                Message(room_key(room_id), TITLE, self._asked(room, detected, now, conditions))
            )
        most = 1 + self.config.repeats
        for room_id, opening in self.openings.items():
            room = self.rooms[room_id]
            if (
                opening.sent >= most
                or now < opening.due
                or not self._open(room)
                or self.held(room, conditions)
            ):
                continue
            opening.sent += 1
            opening.due = now + self.config.repeat_every
            opening.text = self._told(room, opening, now, conditions, last=opening.sent == most)
            self._outbox.append(Message(room_key(room_id), TITLE, opening.text))
        self._leaving(conditions)
        return self._drain()

    @staticmethod
    def _warmed(detected: Detected, reading: float | None) -> bool:
        """W4a: a fresh room sensor at least ``RISE`` above its lowest since the detection."""
        return (
            reading is not None
            and detected.lowest is not None
            and reading - detected.lowest >= RISE - _EPSILON
        )

    def _leaving(self, conditions: Conditions) -> None:
        """W6: once per time the home becomes away, the rooms with a contact ``on`` now."""
        if not conditions.away:
            self.away_noted = False
            return
        if self.away_noted is not False:
            self.away_noted = True
            return
        self.away_noted = True
        if not self.config.on_leaving:
            return
        rooms = sorted(
            (
                (opening.start, self.rooms[room_id], opening)
                for room_id, opening in self.openings.items()
                if self._open(self.rooms[room_id])
                and not self.held(self.rooms[room_id], conditions)
            ),
            key=lambda item: item[0],
        )
        if not rooms:
            return
        named = ", ".join(
            f"{room.name} since {'at least ' if opening.at_start else ''}{self._clock(start)}"
            for start, room, opening in rooms
        )
        self._outbox.append(
            Message(AWAY_KEY, TITLE, f"Nobody is home, and a window is open: {named}.")
        )

    def next_deadline(self, now: datetime) -> datetime | None:
        """When a reminder falls due next without new input."""
        most = 1 + self.config.repeats
        moments = [opening.due for opening in self.openings.values() if opening.sent < most] + [
            detected.start + self.config.delay for detected in self.detected.values()
        ]
        future = [moment for moment in moments if moment > now]
        return min(future) if future else None

    # --- The texts (W8) ------------------------------------------------------------------------

    def _clock(self, moment: datetime) -> str:
        return moment.astimezone(self.zone).strftime("%H:%M")

    def _outside(self, conditions: Conditions) -> str:
        if conditions.outdoor is None:
            return ""
        return f", and it is {_celsius(conditions.outdoor)} outside"

    def _told(
        self, room: Source, opening: Opening, now: datetime, conditions: Conditions, *, last: bool
    ) -> str:
        if opening.at_start:
            since = f"since at least {self._clock(opening.start)}, when Home Assistant started"
        else:
            minutes = int((now - opening.start).total_seconds() // 60)
            since = f"for {_minutes(minutes)}, since {self._clock(opening.start)}"
        text = f"{room.name}: a window has been open {since}{self._outside(conditions)}. {CLOSE}"
        return f"{text} {LAST}" if last else text

    def _asked(
        self, room: Source, detected: Detected, now: datetime, conditions: Conditions
    ) -> str:
        minutes = int((now - detected.start).total_seconds() // 60)
        return (
            f"{room.name}: the thermostat noticed an open window at "
            f"{self._clock(detected.start)}, {_minutes(minutes)} ago"
            f"{self._outside(conditions)}. {ASK}"
        )

    # --- Messages ------------------------------------------------------------------------------

    def _remove(self, room_id: str) -> None:
        self._outbox.append(Message(room_key(room_id), TITLE, None))

    def _drain(self) -> list[Message]:
        messages, self._outbox = self._outbox, []
        return messages
