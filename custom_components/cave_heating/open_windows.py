"""The open windows as known now, for ``sensor.cave_open_windows`` (concept section 5.2, rule B14).

Pure logic without Home Assistant, as ``window_reminder.py``. It reads what each room can tell of
its windows and follows the opening, not the message: neither W5 nor the reminder's switch changes
it, and a guess that W16a holds back is shown at once, because "maybe open" is true of every room
that shares the air.

* :func:`sources` says what each room of ``rooms``, ``other_rooms`` and ``watched_rooms`` can
  tell: its contacts (wherever they are configured, also with ``window_reminder: false``), the
  guess (only with ``guess: true``, W13) and its ``window_detection`` (only with
  ``detection: true``, not for a room with ``window_reminder: false``).
* :func:`report` reads them now: the rooms with an open window, each with its source, named in
  the order of W13 (contact, guess, detection), and the rooms whose sources have a value.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Final

from .logic import Contact
from .window_guess import guessed

if TYPE_CHECKING:
    from .schema import HeatingConfig
    from .window_guess import WindowGuess

CONTACT: Final = "contact"
GUESS: Final = "guess"
DETECTION: Final = "detection"


@dataclass(frozen=True, slots=True)
class WindowSource:
    """What one room can tell of its windows."""

    id: str
    name: str
    contacts: tuple[str, ...] = ()
    detection: tuple[str, ...] = ()
    guess: bool = False


def sources(config: HeatingConfig) -> tuple[WindowSource, ...]:
    """The rooms with at least one source: those of ``rooms`` first, then ``other_rooms``, then
    ``watched_rooms``, in the order of the file. A room that is in both of the last two (one id)
    is listed once, under its first name."""
    reminder = config.window_reminder
    guesses = (
        {room.id for room in guessed(reminder, config.rooms, config.watched_rooms)}
        if reminder is not None
        else set()
    )
    found: dict[str, WindowSource] = {}
    for room in config.rooms:
        detects = reminder is not None and reminder.detection and room.window_reminder
        found[room.id] = WindowSource(
            room.id,
            room.name,
            contacts=room.windows,
            detection=room.window_detection if detects else (),
            guess=room.id in guesses,
        )
    for other in reminder.other_rooms if reminder is not None else ():
        found[other.id] = WindowSource(other.id, other.name, contacts=other.windows)
    for watched in config.watched_rooms:
        known = found.get(watched.id)
        if known is None:
            found[watched.id] = WindowSource(watched.id, watched.name, guess=watched.id in guesses)
        else:
            found[watched.id] = replace(known, guess=watched.id in guesses)
    return tuple(room for room in found.values() if room.contacts or room.detection or room.guess)


def report(
    rooms: tuple[WindowSource, ...],
    state: Callable[[str], Contact],
    guess: WindowGuess | None,
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """The rooms with an open window (``id``, ``name``, ``source``) and the watched ones (``id``,
    ``name``): those with a source that has a value now, an open one among them."""
    opened: list[dict[str, str]] = []
    watched: list[dict[str, str]] = []
    for room in rooms:
        contacts = [state(entity) for entity in room.contacts]
        detected = [state(entity) for entity in room.detection]
        guessing = guess if room.guess else None
        source = None
        if Contact.OPEN in contacts:
            source = CONTACT
        elif guessing is not None and guessing.opened(room.id):
            source = GUESS
        elif Contact.OPEN in detected:
            source = DETECTION
        if source is not None:
            opened.append({"id": room.id, "name": room.name, "source": source})
        known = {Contact.OPEN, Contact.CLOSED}
        if (
            source is not None
            or known.intersection(contacts + detected)
            or (guessing is not None and guessing.judges(room.id))
        ):
            watched.append({"id": room.id, "name": room.name})
    return opened, watched
