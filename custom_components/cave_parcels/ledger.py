"""The list of parcels (concept section 19.3, P6 to P8).

Pure: no Home Assistant and no clock. A ``Record`` is what the messages said about one carrier's
number. ``apply`` adds a report, ``sweep`` lets parcels leave, and ``lines`` is what is shown:
the pairs of Amazon and a carrier are worked out anew each time from the separate records, so
that a later message can dissolve one.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Any, Final

from .parser import (
    AMAZON,
    ANNOUNCED,
    CARRIERS,
    DELIVERED,
    NOT_DELIVERED,
    OUT_FOR_DELIVERY,
    READY_FOR_PICKUP,
    STATUSES,
    Report,
)

# An undelivered parcel without a day, and one waiting in a shop, leaves this long after its last
# message (P8).
WITHOUT_DAY: Final = timedelta(days=10)
# A parcel that left is kept, not shown, this long (P8).
KEPT: Final = timedelta(days=30)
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

    @property
    def key(self) -> Key:
        return (self.carrier, self.number)

    @property
    def last_day(self) -> date | None:
        return self.day_latest or self.day

    def to_dict(self) -> dict[str, Any]:
        return {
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
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Record:
        """A stored record; raises on anything that cannot be one."""
        if data["carrier"] not in CARRIERS or data["status"] not in STATUSES:
            raise ValueError("an unknown carrier or status")

        def day(value: Any) -> date | None:
            return None if value is None else date.fromisoformat(value)

        def clock(value: Any) -> time | None:
            return None if value is None else time.fromisoformat(value)

        first = datetime.fromisoformat(data["first"])
        last = datetime.fromisoformat(data["last"])
        if first.tzinfo is None or last.tzinfo is None:
            raise ValueError("a moment without a zone")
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
        }


def _with_report(record: Record, report: Report) -> Record:
    """The record after a later message (P6)."""
    changed = replace(
        record,
        status=report.status,
        last=report.sent,
        amazon=record.amazon or report.amazon,
    )
    if report.day is not None:
        return replace(
            changed,
            day=report.day,
            day_latest=report.day_latest,
            start=report.start,
            until=report.until,
        )
    if report.moved or report.status == NOT_DELIVERED:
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
    if report.sent < record.last:
        return
    if record.left is None:
        records[key] = _with_report(record, report)
    elif record.status == DELIVERED:
        records[key] = replace(record, last=report.sent)
    elif report.status == DELIVERED:
        records[key] = replace(record, status=DELIVERED, last=report.sent)
    else:
        records[key] = replace(_with_report(record, report), left=None)


def sweep(records: dict[Key, Record], today: date, forget_after: int, zone: tzinfo) -> None:
    """Let parcels leave the list, and forget those that left long ago (P8)."""
    for key, record in list(records.items()):
        if record.left is not None:
            if today > record.left + KEPT:
                del records[key]
            continue
        reported = record.last.astimezone(zone).date()
        last_day = record.last_day
        if record.status == DELIVERED:
            gone = today > reported
        elif last_day is not None and record.status != READY_FOR_PICKUP:
            gone = today > last_day + timedelta(days=forget_after)
        else:
            gone = today > reported + WITHOUT_DAY
        if gone:
            records[key] = replace(record, left=today)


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
    """Amazon's records and the carriers' one each, the earliest with the earliest (P7)."""

    def age(record: Record) -> tuple[datetime, str, str]:
        return (record.first, record.carrier, record.number)

    free = sorted((r for r in records.values() if r.carrier != AMAZON and r.amazon), key=age)
    found: dict[Key, Key] = {}
    for amazon in sorted((r for r in records.values() if r.carrier == AMAZON), key=age):
        for carrier in free:
            if _may_pair(amazon, carrier):
                found[amazon.key] = carrier.key
                free.remove(carrier)
                break
    return found


def _line(record: Record, other: Record | None, today: date) -> Line:
    """One record, or a carrier's record with Amazon's half ``other``."""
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
    return Line(record.carrier, record.status, days.day, days.day_latest, start, until, overdue)


_LAST_DAY: Final = date.max
_LAST_TIME: Final = time.max


def _order(line: Line) -> tuple[int, date, time, str]:
    """The order of arrival: what waits in a shop first, then by day and time, unknown days
    after the known ones, and what is delivered at the end."""
    group = 0 if line.status == READY_FOR_PICKUP else 2 if line.status == DELIVERED else 1
    return (group, line.day or _LAST_DAY, line.start or line.until or _LAST_TIME, line.carrier)


def lines(records: Mapping[Key, Record], today: date) -> list[Line]:
    """What the list shows, in the order of arrival."""
    paired = pairs(records)
    halves = {carrier: amazon for amazon, carrier in paired.items()}
    shown: list[Line] = []
    for key, record in records.items():
        if key in paired:  # Amazon's half is shown with its carrier's record, or alone below
            carrier = records[paired[key]]
            if carrier.left is None or carrier.status == DELIVERED:
                continue
        if record.left is not None:
            continue
        half = halves.get(key)
        shown.append(_line(record, None if half is None else records[half], today))
    return sorted(shown, key=_order)


def waiting(shown: list[Line]) -> int:
    """The parcels not delivered yet."""
    return sum(line.status != DELIVERED for line in shown)
