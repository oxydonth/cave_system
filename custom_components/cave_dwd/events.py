"""From warnings to messages (concept section 22.3, rules U3 to U6).

Pure: no Home Assistant. ``step`` takes the known warnings and the stored events and says what to
send and what to take away. All moments are in UTC; the night is judged in the home's zone.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, time, timedelta, tzinfo
from typing import Any, Final

from .reader import FROST, HEAT, ICE, KINDS, RAIN, SNOW, STORM, THAW, THUNDERSTORM, Warn

# U1: the level from which a kind takes part in a message.
MESSAGE_LEVEL: Final = {
    STORM: 2,
    THUNDERSTORM: 2,
    RAIN: 2,
    ICE: 2,
    FROST: 2,
    HEAT: 1,
    SNOW: 3,
    THAW: 3,
    "other": 3,
}
# U3: how far apart two warnings of one kind still make one event.
GAP: Final = timedelta(hours=6)
LONG_GAP: Final = timedelta(hours=24)
# U4: how long before its start a firm warning is sent.
AHEAD: Final = timedelta(hours=6)

NIGHT_FROM: Final = 22
EVENING_FROM: Final = 21
MORNING: Final = 7
NIGHT_LEVEL: Final = 3

# What was sent for an event, in order: nothing, advance information, level 1 to 4.
NOTHING: Final = 0
ADVANCE: Final = 1
# The most events kept, far more than a service's warnings can make.
MAX_EVENTS: Final = 100


def rank(level: int) -> int:
    """The rank of a firm level among what can be sent."""
    return level + 1


def gap(kind: str) -> timedelta:
    """How far apart two warnings of ``kind`` are one event."""
    return LONG_GAP if kind in (HEAT, FROST) else GAP


@dataclass(frozen=True, slots=True)
class Event:
    """One event a message was sent for. ``shown``: that message is still there. ``missing``:
    good reads in a row without a warning of the event."""

    kind: str
    sent: int
    start: datetime
    end: datetime
    shown: bool = True
    missing: int = 0

    def to_data(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "sent": self.sent,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "shown": self.shown,
            "missing": self.missing,
        }

    @staticmethod
    def from_data(data: Mapping[str, Any]) -> Event:
        """Read back ``to_data``; raises for anything else."""
        kind, sent, shown, missing = (data[key] for key in ("kind", "sent", "shown", "missing"))
        start = datetime.fromisoformat(data["start"])
        end = datetime.fromisoformat(data["end"])
        if (
            kind not in KINDS
            or sent not in range(ADVANCE, rank(4) + 1)
            or not isinstance(shown, bool)
            or not isinstance(missing, int)
            or start.tzinfo is None
            or end.tzinfo is None
        ):
            raise ValueError("not a stored event")
        return Event(kind, sent, start.astimezone(UTC), end.astimezone(UTC), shown, missing)


@dataclass(frozen=True, slots=True)
class Message:
    """A message to send: ``level`` is ``None`` for advance information. ``from_level``: since
    when the highest level holds, if it begins later than the rest."""

    kind: str
    level: int | None
    start: datetime
    end: datetime
    from_level: datetime | None = None

    @property
    def tv(self) -> bool:
        """U8: a firm warning of level 3 or 4 also shows on the TV."""
        return self.level is not None and self.level >= NIGHT_LEVEL


@dataclass(frozen=True, slots=True)
class Step:
    """What became of the events: those to keep, the messages to send and the kinds whose
    message is to be taken away."""

    events: tuple[Event, ...]
    send: tuple[Message, ...] = ()
    clear: tuple[str, ...] = ()


def is_night(local: datetime) -> bool:
    return local.hour >= NIGHT_FROM or local.hour < MORNING


def next_morning(local: datetime) -> datetime:
    """07:00 of the next morning after ``local``, in UTC."""
    day = local.date() + timedelta(days=1 if local.hour >= MORNING else 0)
    return datetime.combine(day, time(MORNING), tzinfo=local.tzinfo).astimezone(UTC)


def due(warnings: Sequence[Warn], sent: int, now: datetime, zone: tzinfo) -> Message | None:
    """U4 and U5: the message that the warnings of one event call for at ``now``, if any."""
    local = now.astimezone(zone)
    night = is_night(local)
    firm = [w for w in warnings if not w.advance and rank(w.level) > sent]
    if night:
        firm = [w for w in firm if w.level >= NIGHT_LEVEL]
    if firm:
        start = min(w.start for w in firm)
        at = start - AHEAD
        early = local.hour == EVENING_FROM and at < next_morning(local)
        if now >= at or early:
            level = max(w.level for w in firm)
            since = min(w.start for w in firm if w.level == level)
            return Message(
                firm[0].kind,
                level,
                start,
                max(w.end for w in firm),
                since if since > start else None,
            )
    advance = [w for w in warnings if w.advance]
    if advance and sent == NOTHING and not night:
        return Message(
            advance[0].kind,
            None,
            min(w.start for w in advance),
            max(w.end for w in advance),
        )
    return None


@dataclass(slots=True)
class _Cluster:
    warnings: list[Warn]
    events: list[Event]


def _clusters(
    warnings: Sequence[Warn], events: Sequence[Event], apart: timedelta
) -> list[_Cluster]:
    """U3: what overlaps or lies at most ``apart`` from each other, stored events included."""
    items: list[tuple[datetime, datetime, Warn | Event]] = [
        *((w.start, w.end, w) for w in warnings),
        *((e.start, e.end, e) for e in events),
    ]
    items.sort(key=lambda entry: entry[0])
    found: list[_Cluster] = []
    reaches: datetime | None = None
    for start, end, item in items:
        if reaches is None or start - reaches > apart:
            found.append(_Cluster([], []))
            reaches = end
        reaches = max(reaches, end)
        if isinstance(item, Warn):
            found[-1].warnings.append(item)
        else:
            found[-1].events.append(item)
    return found


def _merged(events: Sequence[Event]) -> Event | None:
    if not events:
        return None
    return Event(
        events[0].kind,
        max(e.sent for e in events),
        min(e.start for e in events),
        max(e.end for e in events),
        any(e.shown for e in events),
        min(e.missing for e in events),
    )


def step(
    warnings: Sequence[Warn] | None,
    events: Sequence[Event],
    now: datetime,
    zone: tzinfo,
    *,
    good_read: bool,
) -> Step:
    """What to do at ``now``. ``warnings``: those of the last good read, or ``None`` while
    nothing is judged (U7), when only the ends of sent messages are acted on. ``good_read``:
    this is the first step with these warnings."""
    kept: list[Event] = []
    send: list[Message] = []
    clear: list[str] = []
    for kind in KINDS:
        stored = [e for e in events if e.kind == kind]
        mine = [
            w
            for w in warnings or ()
            if w.kind == kind and w.level >= MESSAGE_LEVEL[kind] and w.end > now
        ]
        found: list[Event] = []
        messages: list[tuple[Message, int]] = []
        clusters = (
            [_Cluster([], [e]) for e in stored]
            if warnings is None
            else _clusters(mine, stored, gap(kind))
        )
        for cluster in clusters:
            event = _merged(cluster.events)
            if event is not None:
                if cluster.warnings:
                    event = replace(
                        event,
                        start=min(event.start, *(w.start for w in cluster.warnings)),
                        end=max(w.end for w in cluster.warnings),
                        missing=0,
                    )
                elif good_read and warnings is not None:
                    event = replace(event, missing=event.missing + 1)
                # U6: ended, or gone from two good reads in a row.
                if event.shown and (event.end <= now or event.missing >= 2):
                    clear.append(kind)
                    event = replace(event, shown=False)
            sent = NOTHING if event is None else event.sent
            message = due(cluster.warnings, sent, now, zone) if cluster.warnings else None
            if message is not None:
                event = Event(
                    kind,
                    ADVANCE if message.level is None else rank(message.level),
                    min(w.start for w in cluster.warnings) if event is None else event.start,
                    max(w.end for w in cluster.warnings),
                )
                messages.append((message, len(found)))
            if event is not None and now <= event.end + gap(kind):
                found.append(event)
        if messages:
            # A kind has one id and tag: the newest message is the one shown.
            newest = messages[-1][1]
            found = [replace(e, shown=index == newest) for index, e in enumerate(found)]
            send.extend(message for message, _ in messages)
        kept.extend(found)
    # A message just sent replaces the one of its kind: it is not taken away after it.
    sent_kinds = {message.kind for message in send}
    return Step(
        tuple(kept[-MAX_EVENTS:]),
        tuple(send),
        tuple(kind for kind in dict.fromkeys(clear) if kind not in sent_kinds),
    )
