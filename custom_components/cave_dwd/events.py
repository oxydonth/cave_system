"""From warnings to messages (concept section 22.3, rules U3 to U6), and the lines the
dashboard and the wall card show (22.6).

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
# The messages of one kind that stand side by side. A level 3 or 4 may take the id of a lesser one,
# and, when all of them are severe, one of the further ids.
SLOTS: Final = 5
SEVERE_SLOTS: Final = 10
# The most messages below level 3 in one step, and of one kind the advance information for one.
MAX_LESSER: Final = 5
# How long a further severe time waits after the kind's last severe message, and how long one that
# comes back after its message was taken away; never longer than until it begins (U4).
RETELL_APART: Final = timedelta(hours=6)
BACK_APART: Final = timedelta(hours=1)
# How long before it begins a severe time that the message does not name is told at the latest.
LEAD: Final = timedelta(hours=1)
# Level 1 of these kinds has a line too (22.6).
LINE_AT_LEVEL_1: Final = (ICE, HEAT)
WINDOW_KINDS: Final = (STORM, THUNDERSTORM, RAIN)


def tag_of(kind: str, slot: int) -> str:
    """The id and tag of a message: what a newer one replaces and a clear takes away."""
    return f"cave_dwd_{kind}" if slot == 1 else f"cave_dwd_{kind}_{slot}"


def rank(level: int) -> int:
    """The rank of a firm level among what can be sent."""
    return level + 1


def gap(kind: str) -> timedelta:
    """How far apart two warnings of ``kind`` are one event."""
    return LONG_GAP if kind in (HEAT, FROST) else GAP


@dataclass(frozen=True, slots=True)
class Event:
    """One event a message was sent for. What the last message said: ``told_start``, from when
    it is severe, ``told_peak``, from when its highest level holds, and ``told_end``.
    ``severe_at``: when the last message of level 3 or 4 was sent. ``slot``: the message's id
    (``tag_of``). ``gone``: when that message was taken away. ``missing``: good reads in a row
    without a warning of the event. ``unsure``: the severe message may not be on the phone, so it
    is sent again."""

    kind: str
    sent: int
    start: datetime
    end: datetime
    told_start: datetime
    told_peak: datetime
    told_end: datetime
    severe_at: datetime | None = None
    slot: int = 1
    gone: datetime | None = None
    missing: int = 0
    unsure: bool = False

    @property
    def shown(self) -> bool:
        """The message is still there."""
        return self.gone is None

    @property
    def severe(self) -> bool:
        """A message of level 3 or 4 was sent for it."""
        return self.sent >= rank(NIGHT_LEVEL)

    def to_data(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "sent": self.sent,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "told_start": self.told_start.isoformat(),
            "told_peak": self.told_peak.isoformat(),
            "told_end": self.told_end.isoformat(),
            "severe_at": None if self.severe_at is None else self.severe_at.isoformat(),
            "slot": self.slot,
            "gone": None if self.gone is None else self.gone.isoformat(),
            "missing": self.missing,
            "unsure": self.unsure,
        }

    @staticmethod
    def from_data(data: Mapping[str, Any]) -> Event:
        """Read back ``to_data``; raises for anything else."""
        kind, sent, slot, missing, unsure = (
            data[key] for key in ("kind", "sent", "slot", "missing", "unsure")
        )
        start, end, told_start, told_peak, told_end = (
            _moment(data[key]) for key in ("start", "end", "told_start", "told_peak", "told_end")
        )
        severe_at, gone = (
            None if data[key] is None else _moment(data[key]) for key in ("severe_at", "gone")
        )
        if (
            kind not in KINDS
            or sent not in range(ADVANCE, rank(4) + 1)
            or slot not in range(1, SEVERE_SLOTS + 1)
            or not isinstance(missing, int)
            or not isinstance(unsure, bool)
        ):
            raise ValueError("not a stored event")
        return Event(
            kind,
            sent,
            start,
            end,
            told_start,
            told_peak,
            told_end,
            severe_at,
            slot,
            gone,
            missing,
            unsure,
        )


def _moment(value: object) -> datetime:
    moment = datetime.fromisoformat(str(value))
    if moment.tzinfo is None:
        raise ValueError("not a stored event")
    return moment.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class Message:
    """A message to send: ``level`` is ``None`` for advance information. ``from_level``: since
    when the highest level holds, if it begins later than the rest."""

    kind: str
    level: int | None
    start: datetime
    end: datetime
    from_level: datetime | None = None
    slot: int = 1
    # From when it is of level 3 or 4.
    severe_from: datetime | None = None

    @property
    def severe(self) -> bool:
        """A firm warning of level 3 or 4."""
        return self.level is not None and self.level >= NIGHT_LEVEL

    @property
    def tv(self) -> bool:
        """U8: a severe warning also shows on the TV."""
        return self.severe

    @property
    def tag(self) -> str:
        return tag_of(self.kind, self.slot)


@dataclass(frozen=True, slots=True)
class Step:
    """What became of the events: those to keep, the messages to send and the ids of those to
    take away."""

    events: tuple[Event, ...]
    send: tuple[Message, ...] = ()
    clear: tuple[str, ...] = ()


def is_night(local: datetime) -> bool:
    return local.hour >= NIGHT_FROM or local.hour < MORNING


def next_morning(local: datetime) -> datetime:
    """07:00 of the next morning after ``local``, in UTC."""
    day = local.date() + timedelta(days=1 if local.hour >= MORNING else 0)
    return datetime.combine(day, time(MORNING), tzinfo=local.tzinfo).astimezone(UTC)


def _is_time(start: datetime, now: datetime, zone: tzinfo) -> bool:
    """U4 and U5: whether a warning that begins at ``start`` falls due at ``now``."""
    local = now.astimezone(zone)
    at = start - AHEAD
    return now >= at or (local.hour == EVENING_FROM and at < next_morning(local))


def _message(warnings: Sequence[Warn]) -> Message:
    """The one message about these firm warnings."""
    start = min(w.start for w in warnings)
    level = max(w.level for w in warnings)
    since = min(w.start for w in warnings if w.level == level)
    end = max(w.end for w in warnings)
    return Message(
        warnings[0].kind,
        level,
        start,
        end,
        since if since > start else None,
        severe_from=min((w.start for w in warnings if w.level >= NIGHT_LEVEL), default=None),
    )


def due(warnings: Sequence[Warn], sent: int, now: datetime, zone: tzinfo) -> Message | None:
    """U4 and U5: the message that the warnings of one event call for at ``now``, if any."""
    night = is_night(now.astimezone(zone))
    firm = [w for w in warnings if not w.advance and rank(w.level) > sent]
    if night:
        firm = [w for w in firm if w.level >= NIGHT_LEVEL]
    if firm and _is_time(min(w.start for w in firm), now, zone):
        return _message(firm)
    advance = [w for w in warnings if w.advance]
    if advance and sent == NOTHING and not night:
        return Message(
            advance[0].kind,
            None,
            min(w.start for w in advance),
            max(w.end for w in advance),
        )
    return None


def again(
    severe: Sequence[Warn],
    event: Event,
    now: datetime,
    zone: tzinfo,
    last_told: datetime | None,
) -> Message | None:
    """U4: a severe event is told again for a severe time that its message does not name: a
    beginning (new, or earlier than told) ``LEAD`` before it at the latest, a longer end at the
    told end at the latest, and else ``RETELL_APART`` after the kind's last severe message. Once
    the message was taken away every severe time counts, ``BACK_APART`` after that. At night only
    what begins within ``AHEAD``."""
    if not event.severe or not severe:
        return None
    if event.gone is None:
        begins = [
            w.start
            for w in severe
            if w.start < event.told_start
            or (rank(w.level) >= event.sent and w.start < event.told_peak)
            or w.start >= event.told_end
        ]
        longer = [event.told_end for w in severe if w.start < event.told_end < w.end]
        since, apart = last_told, RETELL_APART
    else:
        begins, longer = [w.start for w in severe], []
        since, apart = event.gone, BACK_APART
    times = [*begins, *longer]
    if not times or (is_night(now.astimezone(zone)) and min(times) - now > AHEAD):
        return None
    # A moment that lies ahead (the clock was put back) holds back nothing.
    waits = now if since is None or since > now else since + apart
    due_at = min(waits, *(begin - LEAD for begin in begins), *longer)
    return _message(severe) if now >= due_at else None


def pending(events: Sequence[Event], send: Sequence[Message]) -> tuple[Event, ...]:
    """What is stored before the messages of a step go out: the events of the severe ones are
    ``unsure``, so that a stop in between tells them again and keeps their ids."""
    tags = {message.tag for message in send if message.severe}
    return tuple(
        replace(e, unsure=True) if e.shown and tag_of(e.kind, e.slot) in tags else e for e in events
    )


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


def _merged(events: Sequence[Event], now: datetime) -> tuple[Event | None, list[str], bool]:
    """The stored events that are one now, the ids of the messages that are too many, and whether
    a severe message that had not ended is among those."""
    if not events:
        return None, [], False
    # The level and the times are what one message said, that of the event that stays: a level
    # from another one would count the times of this one as told with it.
    lead = max(events, key=lambda e: (e.shown, e.sent))
    spare = [e for e in events if e.shown and e.slot != lead.slot]
    rejoined = any(e.severe and e.end > now for e in spare)
    found = replace(
        lead,
        start=min(e.start for e in events),
        end=max(e.end for e in events),
        severe_at=max((e.severe_at for e in events if e.severe_at), default=None),
        missing=min(e.missing for e in events),
        # A severe message that is taken away is told again, under the id that stays.
        unsure=any(e.unsure for e in events) or rejoined,
    )
    return found, [tag_of(e.kind, e.slot) for e in spare], rejoined


@dataclass(slots=True)
class _Due:
    """A message that is called for, and the event it is about: an index into the events, or
    ``None`` for one that has none yet."""

    message: Message
    index: int | None
    start: datetime
    end: datetime


def _slot(events: list[Event], kind: str, severe: bool, now: datetime) -> int | None:
    """An id for a new message of ``kind``, or ``None`` when it has to wait. A severe one takes
    the id of the least of the lesser ones rather than wait; that event stays on the dashboard."""
    used = {e.slot: i for i, e in enumerate(events) if e.kind == kind and e.shown}
    for slot in range(1, SLOTS + 1):
        if slot not in used:
            return slot
    if not severe:
        return None
    lesser = [i for i in used.values() if events[i].sent < rank(NIGHT_LEVEL)]
    if lesser:
        gone = min(lesser, key=lambda i: (events[i].sent, -events[i].start.timestamp()))
        events[gone] = replace(events[gone], gone=now)
        return events[gone].slot
    return next((slot for slot in range(SLOTS + 1, SEVERE_SLOTS + 1) if slot not in used), None)


def _tell(events: list[Event], found: Sequence[_Due], now: datetime) -> list[Message]:
    """The messages that go out now, severe ones first and then the soonest; what a bound holds
    back is not marked as sent and comes in a later step."""
    send: list[Message] = []
    early: set[str] = set()
    lesser = 0
    for item in sorted(found, key=lambda d: (not d.message.severe, d.message.start)):
        message = item.message
        kind = message.kind
        if not message.severe and (
            lesser >= MAX_LESSER or (message.level is None and kind in early)
        ):
            continue
        event = None if item.index is None else events[item.index]
        slot = (
            event.slot
            if event is not None and event.shown
            else _slot(events, kind, message.severe, now)
        )
        if slot is None:
            continue
        sent = ADVANCE if message.level is None else rank(message.level)
        highest = sent if event is None else max(sent, event.sent)
        told = Event(
            kind,
            highest,
            item.start if event is None else event.start,
            item.end,
            message.severe_from or message.start,
            # A message below the level sent before names no beginning of that level.
            (message.from_level or message.start) if sent >= highest else message.end,
            message.end,
            now if message.severe else None if event is None else event.severe_at,
            slot,
            missing=0 if event is None else event.missing,
        )
        if item.index is None:
            events.append(told)
        else:
            events[item.index] = told
        send.append(replace(message, slot=slot))
        if not message.severe:
            lesser += 1
            if message.level is None:
                early.add(kind)
    return send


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
    wanted: list[_Due] = []
    clear: list[str] = []
    for kind in KINDS:
        stored = [e for e in events if e.kind == kind]
        mine = [
            w
            for w in warnings or ()
            if w.kind == kind and w.level >= MESSAGE_LEVEL[kind] and w.end > now
        ]
        last_told = max((e.severe_at for e in stored if e.severe_at), default=None)
        clusters = (
            [_Cluster([], [e]) for e in stored]
            if warnings is None
            else _clusters(mine, stored, gap(kind))
        )
        for cluster in clusters:
            event, spare, rejoined = _merged(cluster.events, now)
            clear.extend(spare)
            joined = event
            if event is not None:
                if cluster.warnings:
                    event = replace(
                        event,
                        start=min(event.start, *(w.start for w in cluster.warnings)),
                        # Only a good read brings an end nearer (U6, U7).
                        end=max(
                            [w.end for w in cluster.warnings] + ([] if good_read else [event.end])
                        ),
                        missing=0,
                    )
                elif good_read and warnings is not None:
                    event = replace(event, missing=event.missing + 1)
                # U6: gone from two good reads in a row, the event ends now.
                if event.missing >= 2 and event.end > now:
                    event = replace(event, start=min(event.start, now), end=now)
                if event.shown and event.end <= now:
                    clear.append(tag_of(kind, event.slot))
                    event = replace(event, gone=now)
                if now > event.end + gap(kind):
                    event = None
            index = None
            if event is not None:
                index = len(kept)
                kept.append(event)
            if warnings is None:
                continue
            severe = [w for w in cluster.warnings if not w.advance and w.level >= NIGHT_LEVEL]
            message = None
            if event is not None and event.unsure and event.shown:
                if severe:
                    message = _message(severe)
                elif rejoined and joined is not None:
                    peak = joined.told_peak
                    message = Message(
                        kind,
                        joined.sent - 1,
                        joined.start,
                        joined.end,
                        peak if joined.start < peak < joined.end else None,
                        severe_from=joined.told_start,
                    )
                else:
                    kept[-1] = replace(event, unsure=False)
            if message is None and cluster.warnings:
                sent = NOTHING if event is None else event.sent
                message = due(cluster.warnings, sent, now, zone)
                if message is None and event is not None:
                    message = again(severe, event, now, zone, last_told)
                # A severe message names every severe time too: it replaces the one before.
                if message is not None and message.severe:
                    night = is_night(now.astimezone(zone))
                    message = _message(
                        [
                            w
                            for w in cluster.warnings
                            if not w.advance
                            and (w.level >= NIGHT_LEVEL or (rank(w.level) > sent and not night))
                        ]
                    )
            if message is not None:
                start = min((w.start for w in cluster.warnings), default=message.start)
                end = max((w.end for w in cluster.warnings), default=message.end)
                wanted.append(_Due(replace(message, slot=1), index, start, end))
    send = _tell(kept, wanted, now)
    if len(kept) > MAX_EVENTS:
        kept.sort(key=lambda e: (e.shown, e.sent, e.end), reverse=True)
        del kept[MAX_EVENTS:]
    # A message just sent replaces the one with its id: it is not taken away after it.
    sent_tags = {message.tag for message in send}
    return Step(
        tuple(kept),
        tuple(send),
        tuple(tag for tag in dict.fromkeys(clear) if tag not in sent_tags),
    )


@dataclass(frozen=True, slots=True)
class Line:
    """What the dashboard and the wall card show of one event (22.6). ``windows``: a kind under
    which the open windows are named."""

    kind: str
    level: int
    advance: bool
    start: datetime
    end: datetime
    windows: bool


def lines(warnings: Sequence[Warn], now: datetime) -> list[Line]:
    """One line per event of each kind that has not ended: the firm warnings of level 2 and above
    (ice and heat from level 1), and the advance information that no such line covers."""
    found: list[Line] = []
    for kind in KINDS:
        least = 1 if kind in LINE_AT_LEVEL_1 else 2
        mine = [w for w in warnings if w.kind == kind and w.end > now]
        for advance in (False, True):
            chosen = [w for w in mine if w.advance is advance and (advance or w.level >= least)]
            for cluster in _clusters(chosen, (), gap(kind)):
                start = min(w.start for w in cluster.warnings)
                end = max(w.end for w in cluster.warnings)
                level = max(w.level for w in cluster.warnings)
                covered = advance and any(
                    line.kind == kind
                    and line.start <= start
                    and end <= line.end
                    and level <= line.level
                    for line in found
                )
                if not covered:
                    found.append(Line(kind, level, advance, start, end, kind in WINDOW_KINDS))
    return sorted(found, key=lambda line: (line.start, -line.level))
