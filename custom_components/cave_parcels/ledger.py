"""The list of parcels (concept section 19.3, P6 to P8).

Pure: no Home Assistant and no clock. A ``Record`` is what the messages said about one carrier's
number. ``apply`` adds a report, ``sweep`` lets parcels leave, and ``lines`` is what is shown:
the pairs of Amazon and a carrier are worked out anew each time from the separate records, so
that a later message can dissolve one.

With ``details_for`` a record also keeps the contents of its messages (P11). A ``Line`` never
holds them: ``detailed`` puts them beside the lines for the action alone, and ``text_keys`` says
which records' contents a line shows, so that every other one can be dropped.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Any, Final

from .contents import AMAZON_SENDER, Contents, from_stored
from .parser import (
    AMAZON,
    ANNOUNCED,
    CARRIERS,
    DELIVERED,
    NOT_DELIVERED,
    OUT_FOR_DELIVERY,
    READY_FOR_PICKUP,
    STATUSES,
    Mention,
    Report,
)

# An undelivered parcel without a day, and one waiting in a shop, leaves this long after its last
# message (P8).
WITHOUT_DAY: Final = timedelta(days=10)
# A parcel that left is kept, not shown, this long (P8).
KEPT: Final = timedelta(days=30)
# The most records in the list, and the most kept after they left it (P8). Over the first limit
# records give way in the order of ``_gives_way``.
MAX_LISTED: Final = 100
MAX_KEPT: Final = 200
# The characters of a line's id, a shortened HMAC-SHA256 in hexadecimal (P12).
ID_LENGTH: Final = 16
# An Amazon record and a carrier's one are a pair only when first reported this close (P7).
PAIR_WITHIN: Final = timedelta(days=3)

Key = tuple[str, str]


@dataclass(frozen=True, slots=True)
class Record:
    """One carrier's number."""

    carrier: str
    number: str
    status: str
    first: datetime
    last: datetime
    day: date | None = None
    day_latest: date | None = None
    start: time | None = None
    until: time | None = None
    amazon: bool = False
    left: date | None = None  # the day it left the list; it is kept, not shown
    dated: datetime | None = None  # the message that gave the days
    cleared: datetime | None = None  # the last message that made the days before it wrong
    ahead: bool = False  # the last message was dated ahead: any that arrives later counts
    listed: bool = False  # it was in the list at some time
    done: bool = False  # taken off the list by a person (P12): it pairs with nothing any more
    contents: Contents | None = field(default=None, repr=False)  # P11; never in a log
    unread: datetime | None = None  # a later message whose words fit no pattern (P13)

    @property
    def key(self) -> Key:
        return (self.carrier, self.number)

    @property
    def last_day(self) -> date | None:
        return self.day_latest or self.day

    def to_dict(self) -> dict[str, Any]:
        found: dict[str, Any] = {
            "carrier": self.carrier,
            "number": self.number,
            "status": self.status,
            "first": self.first.isoformat(),
            "last": self.last.isoformat(),
            "day": None if self.day is None else self.day.isoformat(),
            "day_latest": None if self.day_latest is None else self.day_latest.isoformat(),
            "from": None if self.start is None else self.start.isoformat(),
            "until": None if self.until is None else self.until.isoformat(),
            "amazon": self.amazon,
            "left": None if self.left is None else self.left.isoformat(),
            "dated": None if self.dated is None else self.dated.isoformat(),
            "cleared": None if self.cleared is None else self.cleared.isoformat(),
            "ahead": self.ahead,
            "listed": self.listed,
            "done": self.done,
            "unread": None if self.unread is None else self.unread.isoformat(),
        }
        if self.contents is not None:
            found["contents"] = self.contents.to_dict()
        return found

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Record:
        """A stored record; raises on anything that cannot be one."""
        if data["carrier"] not in CARRIERS or data["status"] not in STATUSES:
            raise ValueError("an unknown carrier or status")

        def day(value: Any) -> date | None:
            return None if value is None else date.fromisoformat(value)

        def clock(value: Any) -> time | None:
            return None if value is None else time.fromisoformat(value)

        def moment(value: Any) -> datetime:
            found = datetime.fromisoformat(value)
            if found.tzinfo is None:
                raise ValueError("a moment without a zone")
            return found

        first = moment(data["first"])
        last = moment(data["last"])
        return cls(
            carrier=data["carrier"],
            number=str(data["number"]),
            status=data["status"],
            first=first,
            last=last,
            day=day(data["day"]),
            day_latest=day(data["day_latest"]),
            start=clock(data["from"]),
            until=clock(data["until"]),
            amazon=bool(data["amazon"]),
            left=day(data["left"]),
            dated=None if data["dated"] is None else moment(data["dated"]),
            cleared=None if data["cleared"] is None else moment(data["cleared"]),
            ahead=bool(data["ahead"]),
            listed=bool(data["listed"]),
            done=bool(data.get("done", False)),  # a list stored before P12 has none
            contents=from_stored(data.get("contents")),
            unread=None if data.get("unread") is None else moment(data["unread"]),
        )


@dataclass(frozen=True, slots=True)
class Line:
    """One parcel as the list shows it: a fixed vocabulary only (P4)."""

    carrier: str
    status: str
    day: date | None
    day_latest: date | None
    start: time | None
    until: time | None
    overdue: bool
    unread: str | None = None  # the carrier whose newest message was not understood (P13)

    def to_dict(self) -> dict[str, Any]:
        def clock(value: time | None) -> str | None:
            return None if value is None else value.strftime("%H:%M")

        return {
            "carrier": self.carrier,
            "status": self.status,
            "day": None if self.day is None else self.day.isoformat(),
            "day_latest": None if self.day_latest is None else self.day_latest.isoformat(),
            "from": clock(self.start),
            "until": clock(self.until),
            "overdue": self.overdue,
            "unread": self.unread,
        }


def _with_report(record: Record, report: Report) -> Record:
    """The record after a later message (P6)."""
    changed = replace(
        record,
        status=report.status,
        last=report.sent,
        amazon=record.amazon or report.amazon,
        ahead=report.ahead,
        # One without a text keeps the one before.
        contents=report.contents or record.contents,
        unread=record.unread if record.unread and report.sent < record.unread else None,
    )
    wrong = report.moved or report.status == NOT_DELIVERED
    if wrong:
        changed = replace(changed, cleared=report.sent)
    if report.day is not None:
        return replace(
            changed,
            day=report.day,
            day_latest=report.day_latest,
            start=report.start,
            until=report.until,
            dated=report.sent,
        )
    if wrong:
        return replace(changed, day=None, day_latest=None, start=None, until=None)
    return changed


def apply(records: dict[Key, Record], report: Report) -> None:
    """Add what one message says. An older message than the record's last changes nothing."""
    key = (report.carrier, report.number)
    record = records.get(key)
    if record is None:
        first = Record(report.carrier, report.number, report.status, report.sent, report.sent)
        records[key] = _with_report(first, report)
        return
    if report.sent < record.last and not record.ahead:
        return
    if record.left is None:
        records[key] = _with_report(record, report)
    elif record.status == DELIVERED and not record.ahead:
        records[key] = replace(
            record, last=report.sent, contents=report.contents or record.contents
        )
    elif report.status == DELIVERED:
        records[key] = replace(
            record,
            status=DELIVERED,
            last=report.sent,
            contents=report.contents or record.contents,
        )
    else:
        records[key] = replace(_with_report(record, report), left=None)


def note(records: dict[Key, Record], found: Mention) -> None:
    """A message about a parcel of the list that was not understood (P13): the list says so until
    a later one is. It changes nothing else, and a parcel that is not in the list not at all."""
    key = (found.carrier, found.number)
    record = records.get(key)
    if record is None or record.left is not None or record.status == DELIVERED:
        return
    if found.sent < record.last and not record.ahead:
        return
    # After one dated ahead every message that arrives later counts (P3).
    at = record.last if found.ahead else found.sent
    records[key] = replace(record, unread=max(at, record.unread or at))


def _leaves(record: Record, today: date, forget_after: int, zone: tzinfo) -> bool:
    """Whether a listed record leaves the list today (P8)."""
    reported = record.last.astimezone(zone).date()
    last_day = record.last_day
    if record.status == DELIVERED:
        return today > reported
    if last_day is not None and record.status != READY_FOR_PICKUP:
        return today > last_day + timedelta(days=forget_after)
    return today > reported + WITHOUT_DAY


def _gives_way(record: Record, today: date) -> tuple[int, int, float]:
    """How soon a record leaves a list that is too long: the greatest goes first. Delivered
    ones, then overdue ones, then those expected after tomorrow (the farthest first), then those
    without a day ahead or waiting in a shop, whatever day they still carry, and last those
    expected by tomorrow; among equals the oldest last message."""
    age = -record.last.timestamp()
    last_day = record.last_day
    if record.status == DELIVERED:
        return (4, 0, age)
    if record.status in (ANNOUNCED, OUT_FOR_DELIVERY) and last_day and last_day < today:
        return (3, -last_day.toordinal(), age)
    if last_day is None or last_day < today or record.status == READY_FOR_PICKUP:
        return (1, 0, age)
    far = last_day > today + timedelta(days=1)
    return (2 if far else 0, last_day.toordinal(), age)


def make_room(records: dict[Key, Record], today: date, forget_after: int, zone: tzinfo) -> bool:
    """Keep the list within ``MAX_LISTED``, after each message. What leaves today anyway takes
    no room. A record that gives way is dropped, so that its next message brings it back.
    ``False`` when one had to."""
    live = [
        record
        for record in records.values()
        if record.left is None and not _leaves(record, today, forget_after, zone)
    ]
    for record in live:
        records[record.key] = replace(record, listed=True)
    live.sort(key=lambda record: _gives_way(record, today), reverse=True)
    over = live[: max(0, len(live) - MAX_LISTED)]
    for record in over:
        del records[record.key]
    return not over


def sweep(records: dict[Key, Record], today: date, forget_after: int, zone: tzinfo) -> None:
    """Let parcels leave the list, and forget those that left long ago (P8)."""
    for key, record in list(records.items()):
        if record.left is not None:
            if today > record.left + KEPT:
                del records[key]
            continue
        if _leaves(record, today, forget_after, zone):
            records[key] = replace(record, left=today)
    kept = sorted(
        (record for record in records.values() if record.left is not None),
        key=lambda record: (record.left or today, record.first),
    )
    for record in kept[MAX_KEPT:]:  # the youngest go first: a flood is younger than what was known
        del records[record.key]


def _contradict(one: Record, other: Record) -> bool:
    if one.day is None or other.day is None:
        return False
    return (one.last_day or one.day) < other.day or (other.last_day or other.day) < one.day


def _may_pair(amazon: Record, carrier: Record) -> bool:
    if abs(amazon.first - carrier.first) > PAIR_WITHIN or _contradict(amazon, carrier):
        return False
    for done, open_ in ((amazon, carrier), (carrier, amazon)):
        if done.status == DELIVERED and open_.status != DELIVERED and open_.last > done.last:
            return False
    return True


def pairs(records: Mapping[Key, Record]) -> dict[Key, Key]:
    """Amazon's records and the carriers' one each, the earliest with the earliest (P7). What a
    person took off the list is no half of any: it would hide a parcel still on its way."""

    def age(record: Record) -> tuple[datetime, str, str]:
        return (record.first, record.carrier, record.number)

    open_ = [record for record in records.values() if not record.done]
    free = sorted((r for r in open_ if r.carrier != AMAZON and r.amazon), key=age)
    found: dict[Key, Key] = {}
    for amazon in sorted((r for r in open_ if r.carrier == AMAZON), key=age):
        for carrier in free:
            if _may_pair(amazon, carrier):
                found[amazon.key] = carrier.key
                free.remove(carrier)
                break
    return found


def _unread(record: Record, half: Record | None) -> str | None:
    """Whose newest message about a line was not understood (P13)."""
    if record.status == DELIVERED:
        return None
    if record.unread is not None:
        return record.carrier
    if half is not None and half.unread is not None and half.unread > record.last:
        return half.carrier
    return None


def _line(record: Record, other: Record | None, today: date) -> Line:
    """One record, or a carrier's record with Amazon's half ``other``."""
    unread = _unread(record, other)
    # Amazon's day and window say nothing once a later message of the carrier made them wrong.
    if (
        other is not None
        and record.cleared is not None
        and (other.dated is None or other.dated <= record.cleared)
    ):
        other = None
    days = record if record.day is not None or other is None else other
    start, until = record.start, record.until
    if start is None and until is None and other is not None and other.day == days.day:
        start, until = other.start, other.until
    elif record.day != days.day:
        start, until = None, None
    last_day = days.last_day
    overdue = (
        record.status in (ANNOUNCED, OUT_FOR_DELIVERY) and last_day is not None and last_day < today
    )
    if overdue or record.status == DELIVERED:
        start, until = None, None
    return Line(
        record.carrier, record.status, days.day, days.day_latest, start, until, overdue, unread
    )


_LAST_DAY: Final = date.max
_LAST_TIME: Final = time.max


def _order(line: Line) -> tuple[int, date, time, str]:
    """The order of arrival: what waits in a shop first, then by day and time, unknown days
    after the known ones, and what is delivered at the end."""
    group = 0 if line.status == READY_FOR_PICKUP else 2 if line.status == DELIVERED else 1
    return (group, line.day or _LAST_DAY, line.start or line.until or _LAST_TIME, line.carrier)


def _entries(
    records: Mapping[Key, Record], today: date
) -> list[tuple[Line, Record, Record | None]]:
    """What the list shows, in the order of arrival: each line with its record and, for a
    carrier's one of a pair, Amazon's half."""
    paired = pairs(records)
    halves = {carrier: amazon for amazon, carrier in paired.items()}
    shown: list[tuple[Line, Record, Record | None]] = []
    for key, record in records.items():
        if record.left is not None:
            continue
        if key in paired:  # Amazon's half, shown with its carrier's record
            carrier = records[paired[key]]
            # Also once that one left, unless it was never shown, or Amazon says something
            # newer about a parcel that was not delivered.
            if carrier.left is None or (
                carrier.listed and (carrier.status == DELIVERED or record.last <= carrier.last)
            ):
                continue
        half = records[halves[key]] if key in halves else None
        shown.append((_line(record, half, today), record, half))
    return sorted(shown, key=lambda entry: _order(entry[0]))


def lines(records: Mapping[Key, Record], today: date) -> list[Line]:
    """What the list shows, in the order of arrival."""
    return [line for line, _, _ in _entries(records, today)]


def _sources(record: Record, half: Record | None) -> tuple[Record | None, Record | None]:
    """The records whose contents a line shows: Amazon's item, and a carrier's sender. A
    carrier's parcel of Amazon says "Amazon", so it shows no sender of its own."""
    if record.carrier == AMAZON:
        return record, None
    return half, None if record.amazon else record


def text_keys(records: Mapping[Key, Record], today: date) -> set[Key]:
    """The records whose contents a line of the list shows; no other one's are kept."""
    return {
        source.key
        for _, record, half in _entries(records, today)
        for source in _sources(record, half)
        if source is not None
    }


def _doubtful(records: Mapping[Key, Record], amazon: Record, carrier: Record) -> bool:
    """Whether either half of a pair could go with another record too: which of Amazon's items
    is in this parcel is then not known (P7)."""
    return any(
        (
            other.carrier != AMAZON
            and other.amazon
            and other.key != carrier.key
            and _may_pair(amazon, other)
        )
        or (other.carrier == AMAZON and other.key != amazon.key and _may_pair(other, carrier))
        for other in records.values()
    )


def line_id(secret: bytes, record: Record) -> str:
    """What names a line to the card: only who holds ``secret`` can tie it to a number (P12)."""
    named = "\0".join(record.key).encode()
    return hmac.new(secret, named, hashlib.sha256).hexdigest()[:ID_LENGTH]


def finish(records: dict[Key, Record], today: date, secret: bytes, named: str) -> bool:
    """Take the line ``named`` off the list: its record, and the other half of its pair, count
    as delivered and have left (P12, P8). ``False``, and nothing changed, without such a line."""
    for _, record, _ in _entries(records, today):
        if not hmac.compare_digest(line_id(secret, record), named):
            continue
        keys = {record.key}
        for pair in pairs(records).items():
            if record.key in pair:
                keys.update(pair)
        for key in keys:
            # Not ``ahead``: a later message of a record that is would bring it back.
            records[key] = replace(
                records[key],
                status=DELIVERED,
                left=today,
                ahead=False,
                listed=True,
                done=True,
            )
        return True
    return False


def detailed(records: Mapping[Key, Record], today: date, secret: bytes) -> list[dict[str, Any]]:
    """The list with the contents of each parcel and its id (P11, P12), for the action's
    answer alone."""
    found: list[dict[str, Any]] = []
    for line, record, half in _entries(records, today):
        item_of, sender_of = _sources(record, half)
        item = None if item_of is None else item_of.contents
        if record.carrier != AMAZON and record.amazon:
            sender: str | None = AMAZON_SENDER
        else:
            sender = (
                None
                if sender_of is None or sender_of.contents is None
                else sender_of.contents.sender
            )
        found.append(
            line.to_dict()
            | {
                "id": line_id(secret, record),
                "item": None if item is None else item.item,
                "pieces": None if item is None else item.pieces,
                "more": None if item is None else item.more,
                "sender": sender,
                "maybe": half is not None and _doubtful(records, half, record),
            }
        )
    return found


def waiting(shown: list[Line]) -> int:
    """The parcels not delivered yet."""
    return sum(line.status != DELIVERED for line in shown)
