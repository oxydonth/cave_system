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
* The buttons of a reminder from contacts on the phone, and what a press of one does (W12):
  :func:`button_action` names them, :meth:`WindowReminder.press` carries a press out.

It sends no command and changes no room, mode or schedule (W11): all it returns is messages.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, tzinfo
from typing import Any, Final, Protocol

from .clock_step import ClockStep
from .language import ENGLISH, Joined, written
from .logic import Contact, restored_end, restored_start
from .texts import celsius, count, say

TITLE: Final = say("window_title")
# W8: one notification per room, ``cave_heating_window_<room id>``, and the leaving message's,
# which no room's id can make: ``window_`` + an id never reads ``windows_away``.
ROOM_KEY_PREFIX: Final = "window_"
AWAY_KEY: Final = "windows_away"
# W4a: a room that warms by this much since the detection began has its window closed.
RISE: Final = 0.5
# Below this the sensor's reading has not risen by RISE: readings are tenths, sums of floats not.
_EPSILON: Final = 1e-6

ASK: Final = say("window_ask")
CLOSE: Final = say("window_close")
LAST: Final = say("window_last")

# W12: the buttons of a reminder from contacts, and their action identifiers on the phone,
# ``<kind>:<room id>|<opening>``, the opening being its start in whole seconds since the epoch. The
# prefix keeps another app's actions apart; the opening keeps a press of an earlier opening's
# button from acting on a later one.
ACTION_PREFIX: Final = "CAVE_HEATING_WINDOW_"
SNOOZE_ACTION: Final = f"{ACTION_PREFIX}SNOOZE"
STOP_ACTION: Final = f"{ACTION_PREFIX}STOP"
SNOOZE_TITLE: Final = say("snooze")
STOP_TITLE: Final = say("stop_reminding")
SNOOZE: Final = timedelta(minutes=15)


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
    # W13 to W20: the guess from the room sensor (``window_guess.py``), off unless ``guess``.
    guess: bool = False
    guess_fall: float = 1.1
    guess_within: timedelta = timedelta(minutes=90)
    guess_recover: float = 0.3
    # W14b: told from a door that lets a shower's moisture out; see ``window_guess.py``.
    guess_baseline: timedelta = timedelta(hours=2)
    guess_below: float = 0.3
    guess_deep: float = 2.5
    # W16a: groups of rooms that share their air (ids), and how long after a notified opening
    # of one the others' new openings are held back; see ``window_guess.py``.
    guess_shared: tuple[tuple[str, ...], ...] = ()
    guess_shared_hold: timedelta = timedelta(minutes=20)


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
    @property
    def temperature_sensor(self) -> str | None: ...
    @property
    def humidity_sensor(self) -> str | None: ...


@dataclass(frozen=True, slots=True)
class Source:
    """One room's reminder: what it reads (W1), and whether it is a room of ``heating.yaml``."""

    id: str
    name: str
    contacts: tuple[str, ...] = ()
    detection: tuple[str, ...] = ()
    heating: bool = True


def guessable(config: WindowReminderConfig, room: RoomLike) -> bool:
    """W13: whether the room of ``heating.yaml`` is guessed for: ``guess: true``, the room not
    left out, no contact, and both a ``temperature_sensor`` and a ``humidity_sensor``."""
    return (
        config.guess
        and room.window_reminder
        and not room.windows
        and bool(room.temperature_sensor)
        and bool(room.humidity_sensor)
    )


def sources(config: WindowReminderConfig, rooms: Iterable[RoomLike]) -> tuple[Source, ...]:
    """W1 and W13: each room's sources. Its contacts when it has any; without contacts, with
    ``guess: true``, its room sensor's guess (``window_guess.py``, not a source of this module);
    else, only with ``detection: true``, its ``window_detection``; nothing with none of them, or
    with ``window_reminder: false``. Every entry of ``other_rooms`` reads its contacts."""
    result: list[Source] = []
    for room in rooms:
        if not room.window_reminder:
            continue
        if room.windows:
            result.append(Source(room.id, room.name, contacts=tuple(room.windows)))
        elif config.detection and room.window_detection and not guessable(config, room):
            result.append(Source(room.id, room.name, detection=tuple(room.window_detection)))
    result.extend(
        Source(other.id, other.name, contacts=other.windows, heating=False)
        for other in config.other_rooms
    )
    return tuple(result)


def room_key(room_id: str) -> str:
    """W8: the key of a room's notification, below ``cave_heating_``."""
    return f"{ROOM_KEY_PREFIX}{room_id}"


def opening_id(start: datetime) -> str:
    """W12: an opening as its buttons name it, its start in whole seconds since the epoch."""
    return str(int(start.timestamp()))


def button_action(kind: str, room_id: str, start: datetime) -> str:
    """W12: the action identifier of a button of the room's opening that began at ``start``."""
    return f"{kind}:{room_id}|{opening_id(start)}"


@dataclass(frozen=True, slots=True)
class Button:
    """A button of a notification on the phone (W12): what a press sends back, and its label;
    with ``action`` ``URI`` the page it opens instead (section 5.12, M7)."""

    action: str
    title: str
    uri: str | None = None


@dataclass(frozen=True, slots=True)
class Message:
    """A notification to send, or with ``message`` ``None`` to remove from the UI."""

    key: str  # below ``cave_heating_``; a later one with the same key replaces it
    title: str
    message: str | None
    copy: bool = True  # False: in the UI only, nothing pushed (W7)
    buttons: tuple[Button, ...] = ()  # W12; only the phone app shows them
    tv: bool = False  # also shown on the TV while it is on (section 23.2, F14)
    # What the notification in the UI says where it differs, escaped for Markdown (G13).
    markdown: str | None = None


@dataclass(frozen=True, slots=True)
class Conditions:
    """What the controller knows at an evaluation, for W4a, W5 and W6."""

    outdoor: float | None = None  # sensor.cave_outdoor_temperature; None: no value, or none
    summer_off: bool = False  # the home mode is ``off``
    rooms_off: frozenset[str] = frozenset()  # rooms of heating.yaml switched ``off``
    away: bool = False  # row 5's condition: home mode ``away``, or nobody home past the delay
    note: bool = False  # ``leaving_note:`` is configured: its note takes W6's place
    readings: Mapping[str, float | None] = field(default_factory=dict)  # fresh room sensors


@dataclass(slots=True)
class Opening:
    """An opening from contacts (W2, W3)."""

    start: datetime
    due: datetime  # when the next reminder is due
    at_start: bool = False  # begun at a start, its real start not known (W9)
    sent: int = 0  # reminders sent; only these count
    text: str | None = None  # the last reminder's text, shown again after a start (W7)
    title: str | None = None  # its title, when it was not sent in English
    snoozed: bool = False  # W12: "Remind me in 15 min" was pressed; ``due`` is that time
    stopped: bool = False  # W12: "Stop reminding" was pressed; no more reminders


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


def held_back(
    config: WindowReminderConfig,
    conditions: Conditions,
    *,
    switch_on: bool,
    room_id: str,
    heating: bool,
) -> bool:
    """W5: whether a reminder of the room may not go out now: the switch off, the home mode
    ``off``, the room of ``heating.yaml`` switched ``off``, or the outdoor temperature at
    ``colder_than`` or above. The guess's notification is held back alike (W16)."""
    outdoor = conditions.outdoor
    return (
        not switch_on
        or conditions.summer_off
        or (heating and room_id in conditions.rooms_off)
        or (outdoor is not None and outdoor >= config.colder_than)
    )


def _minutes(minutes: int) -> Joined:
    """A duration in words: ``20 minutes``, ``1 hour``, ``2 hours and 5 minutes``."""
    hours, rest = divmod(minutes, 60)
    parts = []
    if hours:
        parts.append(count("hour", hours))
    if rest or not hours:
        parts.append(count("minute", rest))
    return Joined(parts, say("and"))


class WindowReminder:
    """The reminders of every room (W2 to W9); one per controller while the block is configured."""

    def __init__(self, config: WindowReminderConfig, rooms: Sequence[Source], zone: tzinfo) -> None:
        """Nothing open, nothing known of any contact; the switch on (its first state)."""
        self.config = config
        self.zone = zone
        # The language a reminder is written in: the kept text is shown again as it was sent.
        self.language: Callable[[], str] = lambda: ENGLISH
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
                    **({} if opening.title is None else {"title": opening.title}),
                    "snoozed": opening.snoozed,
                    "stopped": opening.stopped,
                }
                for room_id, opening in self.openings.items()
            },
            "detected": {
                room_id: {"start": detected.start.isoformat(), "lowest": detected.lowest}
                for room_id, detected in self.detected.items()
            },
        }

    def restore(self, data: object, now: datetime) -> None:
        """Take what the state file kept, for the rooms that still read the same kind of source.

        Anything that cannot be read is left out, so a damaged file loses an opening rather than
        stopping the heating. A moment stored by a clock that was ahead does not hold a reminder
        back (issue #188): an opening's or a detected opening's start ahead of ``now`` counts as
        now (``restored_start``), and the next reminder's time, further ahead than the longest
        wait that can set it (``longest_wait``), is due at that bound (``restored_end``). An
        opening whose start counts as now is one begun at a start (``at_start``), and without a
        reminder sent yet it has its first ``delay`` after now.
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
            name = f"room {room_id}"
            begun = restored_start(start, now, f"{name}: the start of the open window")
            # A start counted as now: the real start is not known and lies before the start of
            # Home Assistant (W9's "since at least"), and an opening without a reminder yet has
            # its first one ``delay`` after it (W2, issue #188).
            counted = begun != start
            if counted and sent == 0:
                due = min(due, now + self.config.delay)
            self.openings[room_id] = Opening(
                start=begun,
                due=restored_end(
                    due, now, self.longest_wait(), f"{name}: the next window-open reminder"
                ),
                at_start=counted or raw.get("at_start") is True,
                sent=sent,
                text=text if isinstance(text, str) else None,
                title=title if isinstance(title := raw.get("title"), str) else None,
                snoozed=raw.get("snoozed") is True,
                stopped=raw.get("stopped") is True,
            )
        detected = data.get("detected")
        for room_id, raw in (detected if isinstance(detected, Mapping) else {}).items():
            room = self.rooms.get(room_id)
            if room is None or not room.detection or not isinstance(raw, Mapping):
                continue
            start = _datetime(raw.get("start"))
            if start is not None:
                self.detected[room_id] = Detected(
                    restored_start(start, now, f"room {room_id}: the detected open window"),
                    _number(raw.get("lowest")),
                )

    def longest_wait(self) -> timedelta:
        """The longest time ahead of now that a reminder from contacts can be due (issue #188):
        ``delay`` after the opening's start, ``repeat_every`` after a reminder, ``SNOOZE`` after
        "Remind me in 15 min"."""
        return max(self.config.delay, self.config.repeat_every, SNOOZE)

    def started(self, now: datetime) -> None:
        """Home Assistant has finished starting, and every source has been read (W7, W9).

        Each opening kept that has had a reminder shows its last one again, in the UI only. A
        detected opening whose reminder fell due while Home Assistant was stopped is dropped: it
        would say less than it did.
        """
        for room_id, opening in self.openings.items():
            if opening.sent and opening.text is not None:
                title = opening.title if opening.title is not None else str(TITLE)
                self._outbox.append(Message(room_key(room_id), title, opening.text, copy=False))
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
        if state is not Contact.OPEN or room.id in self.detected:
            return
        if previous is Contact.CLOSED or (
            previous in (Contact.SILENT, Contact.MISSING) and was_off
        ):
            self.detected[room.id] = Detected(changed)

    # --- The reminders (W3 to W6) --------------------------------------------------------------

    def held(self, room: Source, conditions: Conditions) -> bool:
        """W5: whether a reminder of the room may not go out now."""
        return held_back(
            self.config, conditions, switch_on=self.switch_on, room_id=room.id, heating=room.heating
        )

    def _open(self, room: Source) -> bool:
        """W2: a contact of the room is ``on``; otherwise the window is closed or not known."""
        return any(self._states.get(entity) is Contact.OPEN for entity in room.contacts)

    def clock_stepped(self, step: ClockStep) -> None:
        """The clock was set back: no reminder comes later for it. An opening's start moves too,
        or its reminder would tell a wrong duration; the buttons of the one already on the phone
        then belong to no opening, until the next reminder replaces it."""
        for opening in self.openings.values():
            step.starts(opening, "start")
            step.dues(opening, "due")  # it may be held back for days
        for detected in self.detected.values():
            step.starts(detected, "start")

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
            asked = self._asked(room, detected, now, conditions)
            self._outbox.append(Message(room_key(room_id), TITLE, asked, tv=True))
        most = 1 + self.config.repeats
        for room_id, opening in self.openings.items():
            room = self.rooms[room_id]
            if (
                not self._pending(opening)
                or now < opening.due
                or not self._open(room)
                or self.held(room, conditions)
            ):
                continue
            opening.sent += 1
            opening.snoozed = False
            opening.due = now + self.config.repeat_every
            last = opening.sent >= most
            language = self.language()
            opening.text = written(self._told(room, opening, now, conditions, last=last), language)
            title = written(TITLE, language)
            opening.title = None if title == TITLE else title
            self._outbox.append(
                Message(
                    room_key(room_id),
                    title,
                    opening.text,
                    buttons=self._buttons(room_id, opening, last=last),
                    tv=True,
                )
            )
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
        if not self.config.on_leaving or conditions.note:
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
        named = Joined(
            [
                say(
                    "leaving_room_at_least" if opening.at_start else "leaving_room",
                    name=room.name,
                    time=self._clock(start),
                )
                for start, room, opening in rooms
            ]
        )
        self._outbox.append(Message(AWAY_KEY, TITLE, say("leaving", rooms=named)))

    def told(self, room_ids: Iterable[str], now: datetime) -> Callable[[], None]:
        """J9 of work package 90: the note named these rooms. Each one's next reminder is due at
        the earliest ``repeat_every`` from now, and a detected opening waiting for its one notice
        (W4) sends none. The reminders still count as before.

        Returns what takes this back, for a note that did not go after all."""
        waiting: dict[str, Detected] = {}
        moved: list[tuple[Opening, datetime, datetime]] = []
        for room_id in room_ids:
            if (detected := self.detected.pop(room_id, None)) is not None:
                waiting[room_id] = detected
            if (opening := self.openings.get(room_id)) is not None:
                due = max(opening.due, now + self.config.repeat_every)
                moved.append((opening, opening.due, due))
                opening.due = due

        def undo() -> None:
            for room_id, detected in waiting.items():
                # A reload since then may have taken the room or its detection away (configure).
                room = self.rooms.get(room_id)
                if room is not None and room.detection:
                    self.detected.setdefault(room_id, detected)
            for opening, before, after in moved:
                if opening.due == after:
                    opening.due = before

        return undo

    def next_deadline(self, now: datetime) -> datetime | None:
        """When a reminder falls due next without new input."""
        moments = [opening.due for opening in self.openings.values() if self._pending(opening)] + [
            detected.start + self.config.delay for detected in self.detected.values()
        ]
        future = [moment for moment in moments if moment > now]
        return min(future) if future else None

    def _pending(self, opening: Opening) -> bool:
        """Whether the opening has a reminder to come: W3's count not reached, or one asked for
        with "Remind me in 15 min", and not stopped with "Stop reminding" (W12)."""
        return not opening.stopped and (opening.sent < 1 + self.config.repeats or opening.snoozed)

    # --- The buttons on the phone (W12) --------------------------------------------------------

    @staticmethod
    def _buttons(room_id: str, opening: Opening, *, last: bool) -> tuple[Button, ...]:
        """A reminder from contacts offers "Remind me in 15 min" and, unless it is the last,
        "Stop reminding"; after the last there is nothing left to stop."""
        snooze = Button(button_action(SNOOZE_ACTION, room_id, opening.start), SNOOZE_TITLE)
        if last:
            return (snooze,)
        return (snooze, Button(button_action(STOP_ACTION, room_id, opening.start), STOP_TITLE))

    def press(self, action: str, now: datetime) -> bool:
        """A button pressed on the phone (W12); whether it changed anything.

        "Remind me in 15 min" makes the opening's next reminder due ``SNOOZE`` after the press,
        also after its last one, which it then follows with one more; "Stop reminding" sends
        none more for this opening. The later press wins. An action of another app, of a room
        the reminder does not cover, of an opening that has ended (closed, or closed and opened
        again since), or of one that nothing was sent for yet does nothing.
        """
        kind, separator, rest = action.partition(":")
        room_id, bar, opened = rest.partition("|")
        if not separator or not bar or kind not in (SNOOZE_ACTION, STOP_ACTION):
            return False
        opening = self.openings.get(room_id)
        if opening is None or opening_id(opening.start) != opened or not opening.sent:
            return False
        if kind == SNOOZE_ACTION:
            opening.due = now + SNOOZE
            opening.snoozed = True
            opening.stopped = False
        else:
            opening.stopped = True
            opening.snoozed = False
        return True

    # --- The texts (W8) ------------------------------------------------------------------------

    def _clock(self, moment: datetime) -> str:
        return moment.astimezone(self.zone).strftime("%H:%M")

    def _outside(self, conditions: Conditions) -> str:
        if conditions.outdoor is None:
            return ""
        return say("outside", temperature=celsius(conditions.outdoor))

    def _told(
        self, room: Source, opening: Opening, now: datetime, conditions: Conditions, *, last: bool
    ) -> str:
        if opening.at_start:
            since = say("since_start", time=self._clock(opening.start))
        else:
            minutes = int((now - opening.start).total_seconds() // 60)
            since = say("since", duration=_minutes(minutes), time=self._clock(opening.start))
        text = say(
            "window_open",
            name=room.name,
            since=since,
            outside=self._outside(conditions),
            close=CLOSE,
        )
        return say("window_open_last", text=text, last=LAST) if last else text

    def _asked(
        self, room: Source, detected: Detected, now: datetime, conditions: Conditions
    ) -> str:
        minutes = int((now - detected.start).total_seconds() // 60)
        return say(
            "window_asked",
            name=room.name,
            time=self._clock(detected.start),
            ago=_minutes(minutes),
            outside=self._outside(conditions),
            ask=ASK,
        )

    # --- Messages ------------------------------------------------------------------------------

    def _remove(self, room_id: str) -> None:
        self._outbox.append(Message(room_key(room_id), TITLE, None))

    def _drain(self) -> list[Message]:
        messages, self._outbox = self._outbox, []
        return messages
