"""The note of what is still open or on: rules J1 to J16 of work package 90 (concept section
5.18).

Pure logic without Home Assistant, as ``airing.py``: every function takes the time as an
argument, so the tests drive simulated time. :class:`Leaving` follows one departure after the
other. The feature in ``builtin_features.py`` tells it at each evaluation since when everybody is
away by the rules of section 5.4, whether somebody is reliably at home and the home mode, and
reads what is open or on only when it asks (:meth:`Leaving.step`).

It switches nothing and no rule of the heating reads it (J16). Nothing it says, and no title or
id, says that nobody is at home or since when (J12).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, tzinfo
from typing import Any, Final

from .clock_step import ClockStep
from .language import Joined
from .texts import say
from .window_reminder import Button, Message

TITLE: Final = say("leaving_note_title")
# J13: the notification's id and tag, below ``cave_heating_``.
KEY: Final = "leaving"
PAGE: Final = "/cave-heating/rooms"
BUTTON: Final = Button("URI", say("open_dashboard"), uri=PAGE)

DEFAULT_AFTER: Final = timedelta(minutes=10)
SHORTEST_AFTER: Final = timedelta(seconds=10)
MOST_ALSO: Final = 10
NAME_LENGTH: Final = 40
# J2: from 22:00 to 06:00 local time only the away delay counts.
NIGHT_FROM: Final = 22
NIGHT_UNTIL: Final = 6
REARM: Final = timedelta(minutes=10)  # J4: at home this long, and the next departure counts
SWITCHING_OFF: Final = timedelta(seconds=30)  # J8: the wait while something of ``also`` is on
RECENT: Final = timedelta(minutes=15)  # J9: a reminder this recent is not told again
KEPT: Final = timedelta(hours=12)  # J14
# J15: a departure judged late, after a stop or a jump of the clock, is judged only this long
# after it began; a few minutes late are not late.
STALE: Final = timedelta(hours=1)
SLACK: Final = timedelta(minutes=5)
MOST_NAMED: Final = 5  # J13

# What an item of the note is, in the order of the note's parts.
WINDOW: Final = "window"
MAYBE: Final = "maybe"
MACHINE: Final = "machine"
ALSO: Final = "also"
KINDS: Final = (WINDOW, MAYBE, MACHINE, ALSO)

# ``last`` of the switch.
SENT: Final = "sent"
NOTHING: Final = "nothing"
CAME_BACK: Final = "came_back"
SWITCHED_OFF: Final = "switched_off"
FAILED: Final = "failed"
RESULTS: Final = frozenset({SENT, NOTHING, CAME_BACK, SWITCHED_OFF, FAILED})

_AWAY: Final = "away"


@dataclass(frozen=True, slots=True)
class Also:
    """One entry of ``also``: something that counts as left on while it is ``on``."""

    entity: str
    name: str


@dataclass(frozen=True, slots=True)
class LeavingConfig:
    """The ``leaving_note:`` block of ``heating.yaml``, with its defaults."""

    after: timedelta = DEFAULT_AFTER
    only_when_cold: bool = False
    machines: bool = True
    also: tuple[Also, ...] = ()
    recipients: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Item:
    """One thing the note names: a room, a machine or an entry of ``also``."""

    kind: str
    key: str  # the room's id, or the entity
    name: str


@dataclass(frozen=True, slots=True)
class Note:
    """A note that stands on the phones."""

    sent_at: datetime
    items: tuple[Item, ...]
    sent_to: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Seen:
    """What the controller knows at an evaluation."""

    # Since when everybody is away by the rules of section 5.4, None while somebody counts as at
    # home (an unavailable tracker does after its grace time).
    gone_since: datetime | None
    # Whether a presence entity says so itself: what ends a departure. A tracker that only
    # counts as home because nothing is heard of it ends none, so that a note is never sent twice.
    home: bool
    mode: str  # the home mode


@dataclass(frozen=True, slots=True)
class Outcome:
    """What to do now: remove the note from these recipients, and send this message."""

    clear: tuple[str, ...] | None = None
    message: Message | None = None
    named: tuple[str, ...] = ()  # the ids of the rooms the message names


def text_of(items: Sequence[Item]) -> Any:
    """J13: one sentence per part that has an entry, at most ``MOST_NAMED`` names each."""
    parts = []
    for kind in KINDS:
        names = [item.name for item in items if item.kind == kind]
        if not names:
            continue
        listed: object = Joined(names[:MOST_NAMED])
        if len(names) > MOST_NAMED:
            listed = say("leaving_note_more", names=listed, n=len(names) - MOST_NAMED)
        parts.append(say(f"leaving_note_{kind}", names=listed))
    return say("leaving_note_parts", parts=Joined(parts, " "))


def night(moment: datetime, zone: tzinfo) -> bool:
    """J2."""
    hour = moment.astimezone(zone).hour
    return hour >= NIGHT_FROM or hour < NIGHT_UNTIL


def _moment(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


@dataclass
class Leaving:
    """One departure after the other; the state file keeps every field but the configuration."""

    config: LeavingConfig
    away_delay: timedelta
    zone: tzinfo
    switch_on: bool = True
    #: Whether somebody was ever seen at home: a home already empty at first is no departure.
    seen_home: bool = False
    #: The departure was judged: no other note until it is over (J4).
    judged: bool = False
    #: After the mode was taken back, only an absence that begins after this counts.
    armed_from: datetime | None = None
    home_since: datetime | None = None  # at home again after a judged departure, since
    gone: bool = False  # everybody was seen away since the departure was judged
    pending: datetime | None = None  # J8: when "Leaving now" is judged
    absent: bool = False  # an absence that was not judged yet is running
    mode: str | None = None  # the home mode as seen last
    note: Note | None = None
    last: str | None = None
    #: J9: when each room's window reminder or notice last reached the phone.
    reminded: dict[str, datetime] = field(default_factory=dict)

    def configure(self, config: LeavingConfig, away_delay: timedelta) -> None:
        self.config = config
        self.away_delay = away_delay

    def turn(self, on: bool) -> None:
        self.switch_on = on

    def reminder_sent(self, room_id: str, now: datetime) -> None:
        self.reminded[room_id] = now

    def recently_reminded(self, room_id: str, now: datetime) -> bool:
        sent = self.reminded.get(room_id)
        return sent is not None and timedelta(0) <= now - sent < RECENT

    def due(self, gone_since: datetime, now: datetime) -> datetime:
        """J1 and J2: when the absence that began at ``gone_since`` is judged."""
        moment = gone_since + self.config.after
        if night(moment, self.zone) or (now > moment and night(now, self.zone)):
            return gone_since + self.away_delay
        return moment

    def _counts(self, gone_since: datetime) -> bool:
        return self.armed_from is None or gone_since >= self.armed_from

    def _clamp(self, now: datetime) -> None:
        """A clock set back leaves moments ahead of ``now``: they count as ``now``."""
        if self.armed_from is not None:
            self.armed_from = min(self.armed_from, now)
        if self.home_since is not None:
            self.home_since = min(self.home_since, now)
        if self.pending is not None:
            self.pending = min(self.pending, now + SWITCHING_OFF)
        if self.note is not None and self.note.sent_at > now:
            self.note = Note(now, self.note.items, self.note.sent_to)

    def clock_stepped(self, step: ClockStep) -> None:
        """The clock was set back. All of it moves alike, and as the absence does, so that one
        judged is not judged again."""
        step.starts(self, "armed_from", "home_since")
        step.ends(self, "pending")
        self.reminded = {room_id: step.start(at) for room_id, at in self.reminded.items()}
        if self.note is not None:
            self.note = replace(self.note, sent_at=step.start(self.note.sent_at))

    def _remove(self) -> tuple[str, ...] | None:
        note, self.note = self.note, None
        return None if note is None else note.sent_to

    def step(
        self,
        now: datetime,
        seen: Seen,
        *,
        read: Callable[[], Sequence[Item]],
        holds: Callable[[Item], bool],
        also_on: Callable[[], bool],
    ) -> Outcome:
        """One evaluation. ``read`` says what is open or on, asked only when a departure is
        judged; ``holds`` whether an item of the standing note still does; ``also_on`` whether
        something of ``also`` is on."""
        self._clamp(now)
        before, self.mode = self.mode, seen.mode
        clear: tuple[str, ...] | None = None
        if seen.home:
            self.seen_home = True

        if before == _AWAY and seen.mode != _AWAY:  # J14: the mode was taken back
            clear = self._remove()
            if self.pending is not None:
                self.pending, self.last = None, CAME_BACK
            self.judged, self.gone, self.home_since = False, False, None
            self.armed_from = now

        if seen.gone_since is not None:
            self.home_since = None
            if self.judged:
                self.gone = True
        elif not seen.home:
            self.home_since = None
        else:
            if self.absent and not self.judged:
                self.last = CAME_BACK
            self.absent = False
            if self.gone:  # J14: from all away to at home
                if (sent_to := self._remove()) is not None:
                    clear = sent_to  # empty without recipients, and still to remove
                if self.pending is not None:
                    self.pending, self.last = None, CAME_BACK
                if self.judged:
                    if self.home_since is None:
                        self.home_since = now
                    if now - self.home_since >= REARM:  # J4
                        self.judged, self.gone, self.home_since = False, False, None

        judge = False
        if (
            seen.mode == _AWAY
            and before is not None
            and before != _AWAY
            and not self.judged
            and self.seen_home
            and (seen.gone_since is None or self._counts(seen.gone_since))
        ):  # J3: "Leaving now"
            self.judged, self.absent = True, False
            self.gone = seen.gone_since is not None
            self.home_since = None
            if not self.switch_on:
                self.last = SWITCHED_OFF
            elif also_on():
                self.pending = now + SWITCHING_OFF
            else:
                judge = True
        elif self.pending is not None:
            if now >= self.pending:
                pending, self.pending = self.pending, None
                if not self.switch_on:
                    self.last = SWITCHED_OFF
                else:
                    judge = now <= pending + STALE
        elif (
            not self.judged
            and seen.gone_since is not None
            and self.seen_home
            and self._counts(seen.gone_since)
        ):  # J1: everybody has been away
            self.absent = True
            due = self.due(seen.gone_since, now)
            if now >= due:
                self.judged, self.gone, self.absent = True, True, False
                if not self.switch_on:
                    self.last = SWITCHED_OFF
                else:
                    judge = now <= seen.gone_since + STALE or now <= due + SLACK

        message: Message | None = None
        named: tuple[str, ...] = ()
        if judge:
            try:
                items = tuple(read())
            except Exception:
                self.last = FAILED
                raise
            if items:
                clear = None  # the new note replaces the old one by its tag
                self.note = Note(now, items, self.config.recipients)
                self.last = SENT
                message = Message(KEY, TITLE, text_of(items), buttons=(BUTTON,))
                named = tuple(item.key for item in items if item.kind in (WINDOW, MAYBE))
            else:
                self.last = NOTHING
        note = self.note
        if (
            note is not None
            and message is None
            and (now >= note.sent_at + KEPT or not any(holds(item) for item in note.items))
        ):
            clear = self._remove()
        return Outcome(clear, message, named)

    def next_deadline(self, now: datetime, gone_since: datetime | None) -> datetime | None:
        """When something happens without new input."""
        moments: list[datetime] = []
        if (
            gone_since is not None
            and not self.judged
            and self.seen_home
            and self._counts(gone_since)
        ):
            moments.append(self.due(gone_since, now))
        if self.pending is not None:
            moments.append(self.pending)
        if self.home_since is not None:
            moments.append(self.home_since + REARM)
        if self.note is not None:
            moments.append(self.note.sent_at + KEPT)
        future = [moment for moment in moments if moment > now]
        return min(future) if future else None

    def withdraw(self) -> tuple[str, ...] | None:
        """The block is gone: the recipients of a note that stands, which is forgotten."""
        return self._remove()

    def to_dict(self) -> dict[str, Any]:
        note = self.note
        return {
            "switch": self.switch_on,
            "seen_home": self.seen_home,
            "judged": self.judged,
            "armed_from": _iso(self.armed_from),
            "home_since": _iso(self.home_since),
            "gone": self.gone,
            "pending": _iso(self.pending),
            "absent": self.absent,
            "mode": self.mode,
            "last": self.last,
            "note": None
            if note is None
            else {
                "sent_at": note.sent_at.isoformat(),
                "items": [[item.kind, item.key, item.name] for item in note.items],
                "sent_to": list(note.sent_to),
            },
            "reminded": {room: moment.isoformat() for room, moment in self.reminded.items()},
        }

    def restore(self, data: object) -> None:
        """What the state file kept; what cannot be read is left out."""
        if not isinstance(data, Mapping):
            return
        for name, attribute in (
            ("switch", "switch_on"),
            ("seen_home", "seen_home"),
            ("judged", "judged"),
            ("gone", "gone"),
            ("absent", "absent"),
        ):
            if isinstance(value := data.get(name), bool):
                setattr(self, attribute, value)
        self.armed_from = _moment(data.get("armed_from"))
        self.home_since = _moment(data.get("home_since"))
        self.pending = _moment(data.get("pending"))
        if isinstance(mode := data.get("mode"), str):
            self.mode = mode
        if (last := data.get("last")) in RESULTS:
            self.last = str(last)
        self.note = _note(data.get("note"))
        reminded = data.get("reminded")
        for room, raw in (reminded if isinstance(reminded, Mapping) else {}).items():
            if (moment := _moment(raw)) is not None:
                self.reminded[str(room)] = moment


def _note(data: object) -> Note | None:
    if not isinstance(data, Mapping):
        return None
    sent_at, items, sent_to = _moment(data.get("sent_at")), data.get("items"), data.get("sent_to")
    if sent_at is None or not isinstance(items, list) or not isinstance(sent_to, list):
        return None
    read = tuple(
        Item(*item)
        for item in items
        if isinstance(item, list) and len(item) == 3 and all(isinstance(part, str) for part in item)
    )
    return Note(sent_at, read, tuple(item for item in sent_to if isinstance(item, str)))
