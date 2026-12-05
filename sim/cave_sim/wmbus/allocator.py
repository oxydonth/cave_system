"""Simulated QUNDIS Q caloric 5.5 allocators in C mode, and the telegrams they send.

An allocator counts units from the day it was installed: ``units_per_day`` on a day of January,
scaled by a month's share of the heating season (``SEASON``), plus whatever the control API adds.
Its display, and so its telegram, shows what the real device shows (concept section 15.2):

* the current value: the units since the end of the most recent reference date (or since it was
  installed, if that was later);
* the reference-date value, the current value at the end of that reference date, with the date;
* last month's value, the current value at the end of the previous month, with the last day of
  that month.

A value or a date the device has not reached yet is sent as zero and ``FFFF``, as the driver's own
test telegram of version 0x3a shows for a device that has not passed a reference date. Every
``interval`` seconds each allocator sends one telegram (450 s, as the owner's devices do), with
its access number one higher each time, encrypted when it has a key.

A neighbour is an allocator of another flat, or a device of another make that happens to have the
same number as one of ours: its telegrams are sent like the others and must leave no trace in
wmbusmeters' log, on the broker or in the costs (concept section 10).
"""

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Any, Final

from cave_sim.clock import Clock, PeriodicTask
from cave_sim.wmbus.telegram import (
    QDS,
    Content,
    check_serial,
    frame,
    manufacturer_code,
    rtlwmbus_line,
)

DEFAULT_INTERVAL: Final = 450.0
# The share of a January day's units on a day of each month: a heating season that starts in
# September and ends in May, nothing in summer.
SEASON: Final = (1.0, 0.9, 0.7, 0.4, 0.15, 0.0, 0.0, 0.0, 0.1, 0.4, 0.7, 0.9)


@dataclass(frozen=True)
class AllocatorSpec:
    """One simulated allocator, as ``home.yaml`` describes it under ``allocators``."""

    serial: str
    installed: date
    reference_date: tuple[int, int] = (12, 31)
    units_per_day: float = 10.0
    key: bytes | None = field(default=None, repr=False)
    manufacturer: str = QDS

    def __post_init__(self) -> None:
        check_serial(self.serial)
        manufacturer_code(self.manufacturer)
        if self.key is not None and len(self.key) != 16:
            raise ValueError("a key has 16 bytes (32 hexadecimal digits)")
        if self.units_per_day < 0:
            raise ValueError("units_per_day cannot be negative")
        month, day = self.reference_date
        date(2001, month, day)  # raises for a day that does not exist in every year


def _day_after(day: date, tz: tzinfo) -> datetime:
    """The end of ``day``: local midnight at the start of the next day."""
    return datetime.combine(day + timedelta(days=1), time(0), tzinfo=tz)


class SimulatedAllocator:
    """One allocator: what it has counted, and its telegrams."""

    def __init__(self, spec: AllocatorSpec, tz: tzinfo, *, neighbour: bool = False) -> None:
        self.spec = spec
        self.tz = tz
        self.neighbour = neighbour
        self.key = spec.key
        self.access_number = 0
        self.sent = 0
        self._added: list[tuple[datetime, int]] = []

    @property
    def serial(self) -> str:
        return self.spec.serial

    @property
    def start(self) -> datetime:
        return datetime.combine(self.spec.installed, time(0), tzinfo=self.tz)

    # --- counting ---------------------------------------------------------------------------

    def total(self, at: datetime) -> int:
        """Every unit counted from the installation until ``at``."""
        if at <= self.start:
            return 0
        local = at.astimezone(self.tz)
        counted = 0.0
        day = self.spec.installed
        while day < local.date():
            counted += self.spec.units_per_day * SEASON[day.month - 1]
            day += timedelta(days=1)
        midnight = datetime.combine(local.date(), time(0), tzinfo=self.tz)
        part = (local - midnight) / timedelta(days=1)
        counted += self.spec.units_per_day * SEASON[local.month - 1] * part
        added = sum(units for moment, units in self._added if moment <= at)
        return math.floor(counted) + added

    def add_units(self, at: datetime, units: int) -> None:
        """Count ``units`` more from ``at`` on (the control API's way to heat a radiator)."""
        if units < 0:
            raise ValueError("an allocator never counts backwards")
        self._added.append((at, units))

    def reference_end(self, at: datetime) -> datetime | None:
        """The end of the most recent reference date before ``at``, if the device was installed
        by then."""
        local = at.astimezone(self.tz)
        month, day = self.spec.reference_date
        for year in (local.year, local.year - 1):
            end = _day_after(date(year, month, day), self.tz)
            if end <= at:
                return end if end > self.start else None
        return None

    def _period_start(self, at: datetime) -> datetime:
        found = self.reference_end(at)
        return found if found is not None else self.start

    def current(self, at: datetime) -> int:
        """The current value at ``at``: the units of the running period."""
        return self.total(at) - self.total(self._period_start(at))

    def _value_at_end(self, end: datetime) -> int:
        """The current value at the very end of a day that ends at ``end``: what it counted in
        the period that day belongs to (``end`` itself already belongs to the next day)."""
        return self.total(end) - self.total(self._period_start(end - timedelta(microseconds=1)))

    def content(self, at: datetime) -> Content:
        """What the device shows, and sends, at ``at``."""
        local = at.astimezone(self.tz)
        reference_end = self.reference_end(at)
        reference_date: date | None = None
        reference_value = 0
        if reference_end is not None:
            reference_date = reference_end.date() - timedelta(days=1)
            reference_value = self._value_at_end(reference_end)
        month_end = datetime.combine(local.date().replace(day=1), time(0), tzinfo=self.tz)
        month_date: date | None = None
        month_value = 0
        if month_end > self.start:
            month_date = month_end.date() - timedelta(days=1)
            month_value = self._value_at_end(month_end)
        return Content(
            current=self.current(at),
            reference_date=reference_date,
            reference_value=reference_value,
            month_date=month_date,
            month_value=month_value,
            clock=local.replace(tzinfo=None),
        )

    # --- telegrams --------------------------------------------------------------------------

    def telegram(self, at: datetime) -> str:
        """The next telegram, sent at ``at``, as an ``rtl_wmbus`` line."""
        self.access_number = (self.access_number + 1) & 0xFF
        self.sent += 1
        encoded = frame(
            self.serial,
            self.access_number,
            self.content(at),
            self.key,
            manufacturer=self.spec.manufacturer,
        )
        return rtlwmbus_line(self.serial, encoded, at.astimezone(UTC))

    def snapshot(self, at: datetime) -> dict[str, Any]:
        shown = self.content(at)
        return {
            "serial": self.serial,
            "manufacturer": self.spec.manufacturer,
            "neighbour": self.neighbour,
            "encrypted": self.key is not None,
            "current": shown.current,
            "reference_date": shown.reference_date.isoformat() if shown.reference_date else None,
            "reference_value": shown.reference_value,
            "month_date": shown.month_date.isoformat() if shown.month_date else None,
            "month_value": shown.month_value,
            "telegrams_sent": self.sent,
        }


class TelegramSource:
    """The allocators in range of the receiver, and the stream of their telegrams.

    Every ``interval`` seconds it sends one telegram of each allocator and neighbour, in order, to
    every listener (the control API's stream that wmbusmeters reads, or a test).
    """

    def __init__(
        self,
        clock: Clock,
        tz: tzinfo,
        allocators: list[AllocatorSpec],
        neighbours: list[AllocatorSpec] = [],  # noqa: B006  (never changed)
        *,
        interval: float = DEFAULT_INTERVAL,
    ) -> None:
        self.clock = clock
        self.tz = tz
        self.interval = interval
        self.allocators = {spec.serial: SimulatedAllocator(spec, tz) for spec in allocators}
        self.neighbours = [SimulatedAllocator(spec, tz, neighbour=True) for spec in neighbours]
        self._listeners: list[Callable[[str], None]] = []
        self._task = PeriodicTask(clock, interval, self.send_all)

    def now(self) -> datetime:
        return datetime.fromtimestamp(self.clock.now(), tz=UTC)

    def start(self) -> None:
        self._task.start()

    def stop(self) -> None:
        self._task.stop()

    def listen(self, listener: Callable[[str], None]) -> Callable[[], None]:
        """Call ``listener`` with every line from now on; returns how to stop."""
        self._listeners.append(listener)

        def remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return remove

    def allocator(self, serial: str) -> SimulatedAllocator:
        try:
            return self.allocators[serial]
        except KeyError:
            raise KeyError(f"no simulated allocator {serial!r}") from None

    def lines(self) -> list[str]:
        """One telegram of every allocator and neighbour, now."""
        at = self.now()
        return [device.telegram(at) for device in (*self.allocators.values(), *self.neighbours)]

    def send_all(self) -> None:
        for line in self.lines():
            self._emit(line)

    def send(self, serial: str) -> None:
        """One telegram of this allocator, now."""
        self._emit(self.allocator(serial).telegram(self.now()))

    def _emit(self, line: str) -> None:
        for listener in list(self._listeners):
            listener(line)

    def add_units(self, serial: str, units: int) -> None:
        self.allocator(serial).add_units(self.now(), units)

    def set_key(self, serial: str, key: bytes | None) -> None:
        """Encrypt from now on with ``key``, or not at all."""
        if key is not None and len(key) != 16:
            raise ValueError("a key has 16 bytes (32 hexadecimal digits)")
        self.allocator(serial).key = key

    def snapshot(self) -> dict[str, Any]:
        at = self.now()
        return {
            "interval": self.interval,
            "allocators": [device.snapshot(at) for device in self.allocators.values()],
            "neighbours": [device.snapshot(at) for device in self.neighbours],
        }
