"""Readings, kept as entered (rule K3), and the monthly information (rule K6).

Pure: no Home Assistant import. The ledger is what the integration stores (rule K10); everything
else is computed from it and the configuration. A reading is never changed or removed: a
correction is a new entry that supersedes the old one, and a reading held as implausible is
used only once the owner confirms it.

Times are aware datetimes. The day a reading belongs to, the reference dates and the exchanges
are local days, so every function that needs them takes the time zone.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, tzinfo
from decimal import Decimal
from fractions import Fraction
from itertools import pairwise
from typing import Any, Final, Literal

from .language import Date, Num, Stamp
from .schema import CostsConfig, Radiator
from .texts import say

SOURCE_SERVICE: Final = "service"
"""The source of a correction made through the ``correct_reading`` service (work package 63): a
script, an automation or ``cave``, not a person at the phone or the dashboard."""
SOURCES: Final = ("phone", "dashboard", "radio", SOURCE_SERVICE)
type Status = Literal["recorded", "held", "refused"]


def number_text(value: Fraction) -> str:
    """An exact number as text: a decimal where it is one, else ``numerator/denominator``."""
    denominator = value.denominator
    for prime in (2, 5):
        while denominator % prime == 0:
            denominator //= prime
    if denominator != 1:
        return str(value)
    decimal = Decimal(value.numerator) / Decimal(value.denominator)
    text = format(decimal.normalize(), "f")
    return text


def as_fraction(value: object) -> Fraction:
    """A number from a service call or the storage, exactly as it was written."""
    if isinstance(value, Fraction):
        return value
    if isinstance(value, bool):
        raise TypeError("a number is needed, not true or false")
    if isinstance(value, int):
        return Fraction(value)
    if isinstance(value, float):
        return Fraction(Decimal(repr(value)))
    if isinstance(value, str | Decimal):
        return Fraction(value)
    raise TypeError(f"{value!r} is not a number")


def _shown(value: Fraction) -> Num:
    """``show`` for a sentence of the table, which German writes with a decimal comma."""
    return Num(show(value))


def show(value: Fraction) -> str:
    """A number for a message: as few decimals as it has, at most three."""
    rounded = round(value, 3)
    return number_text(Fraction(rounded))


def boundary(reference: tuple[int, int], year: int, tz: tzinfo) -> datetime:
    """The end of the reference date in ``year``: local midnight at the start of the next day."""
    day = date(year, reference[0], reference[1]) + timedelta(days=1)
    return datetime.combine(day, time(0), tzinfo=tz)


def boundaries(
    reference: tuple[int, int], tz: tzinfo, after: datetime, until: datetime
) -> list[datetime]:
    """The ends of reference dates ``b`` with ``after < b <= until``, in order."""
    found: list[datetime] = []
    year = after.astimezone(tz).year - 1
    while True:
        instant = boundary(reference, year, tz)
        if instant > until:
            return found
        if instant > after:
            found.append(instant)
        year += 1


def day_start(day: date, tz: tzinfo) -> datetime:
    return datetime.combine(day, time(0), tzinfo=tz)


@dataclass(frozen=True, slots=True)
class Reading:
    """One reading of a radiator's allocator, as entered."""

    id: int
    radiator: str
    time: datetime
    value: Fraction
    source: str
    recorded_at: datetime
    check_value: str | None = None
    encrypted: bool | None = None
    """Whether its telegram was encrypted, for a reading by radio (work package 63): ``True`` or
    ``False`` for one this release recorded, ``None`` ("not known") for a reading stored before it
    and for one entered by hand, which has no telegram."""
    reference_value: Fraction | None = None
    """The reference-date value of the reference date just before this reading (rule K3)."""
    supersedes: int | None = None
    superseded_by: int | None = None
    held: bool = False
    """More units a day than the configured bound: kept, not used until confirmed."""
    confirmed_at: datetime | None = None
    asked_for: str | None = None
    """The month (``YYYY-MM``) a reminder asked for, when the reading answered one."""

    @property
    def active(self) -> bool:
        """Used in every figure: neither superseded nor held."""
        return self.superseded_by is None and not self.held

    def to_json(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "radiator": self.radiator,
            "time": self.time.isoformat(),
            "value": number_text(self.value),
            "source": self.source,
            "recorded_at": self.recorded_at.isoformat(),
        }
        optional = {
            "check_value": self.check_value,
            "encrypted": self.encrypted,
            "reference_value": (
                number_text(self.reference_value) if self.reference_value is not None else None
            ),
            "supersedes": self.supersedes,
            "superseded_by": self.superseded_by,
            "held": self.held or None,
            "confirmed_at": self.confirmed_at.isoformat() if self.confirmed_at else None,
            "asked_for": self.asked_for,
        }
        data.update({key: value for key, value in optional.items() if value is not None})
        return data

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> Reading:
        reference = data.get("reference_value")
        confirmed = data.get("confirmed_at")
        return cls(
            id=int(data["id"]),
            radiator=str(data["radiator"]),
            time=datetime.fromisoformat(data["time"]),
            value=Fraction(data["value"]),
            source=str(data["source"]),
            recorded_at=datetime.fromisoformat(data["recorded_at"]),
            check_value=data.get("check_value"),
            encrypted=data.get("encrypted"),
            reference_value=Fraction(reference) if reference is not None else None,
            supersedes=data.get("supersedes"),
            superseded_by=data.get("superseded_by"),
            held=bool(data.get("held", False)),
            confirmed_at=datetime.fromisoformat(confirmed) if confirmed else None,
            asked_for=data.get("asked_for"),
        )


@dataclass(frozen=True, slots=True)
class MonthlyInformation:
    """The provider's monthly figure for the flat (concept section 15.1), typed in."""

    id: int
    month: str
    units: Fraction | None
    kwh: Fraction | None
    recorded_at: datetime
    superseded_by: int | None = None

    def to_json(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "month": self.month,
            "recorded_at": self.recorded_at.isoformat(),
        }
        if self.units is not None:
            data["units"] = number_text(self.units)
        if self.kwh is not None:
            data["kwh"] = number_text(self.kwh)
        if self.superseded_by is not None:
            data["superseded_by"] = self.superseded_by
        return data

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> MonthlyInformation:
        return cls(
            id=int(data["id"]),
            month=str(data["month"]),
            units=Fraction(data["units"]) if data.get("units") is not None else None,
            kwh=Fraction(data["kwh"]) if data.get("kwh") is not None else None,
            recorded_at=datetime.fromisoformat(data["recorded_at"]),
            superseded_by=data.get("superseded_by"),
        )


@dataclass(frozen=True, slots=True)
class Outcome:
    """What became of a value: recorded, held until confirmed, or refused with the reason."""

    status: Status
    reason: str = ""
    reading: Reading | None = None
    needs_reference: bool = False
    """A reference date lies between this reading and the one before, and its value is missing."""


class Ledger:
    """Every reading and monthly figure ever entered, in the order they were entered."""

    def __init__(
        self,
        readings: Iterable[Reading] = (),
        monthly: Iterable[MonthlyInformation] = (),
    ) -> None:
        self.readings: list[Reading] = list(readings)
        self.monthly: list[MonthlyInformation] = list(monthly)

    # --- storage ------------------------------------------------------------------------------

    def to_json(self) -> dict[str, Any]:
        return {
            "readings": [reading.to_json() for reading in self.readings],
            "monthly_information": [entry.to_json() for entry in self.monthly],
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any] | None) -> Ledger:
        data = data or {}
        return cls(
            (Reading.from_json(item) for item in data.get("readings", [])),
            (MonthlyInformation.from_json(item) for item in data.get("monthly_information", [])),
        )

    def _next_id(self) -> int:
        ids = [reading.id for reading in self.readings] + [entry.id for entry in self.monthly]
        return max(ids, default=0) + 1

    # --- queries ------------------------------------------------------------------------------

    def active(self, radiator: str) -> list[Reading]:
        """The radiator's readings that count, in time order."""
        return sorted(
            (r for r in self.readings if r.radiator == radiator and r.active),
            key=lambda r: (r.time, r.id),
        )

    def held(self, radiator: str) -> Reading | None:
        """The newest reading of the radiator that waits for the owner's confirmation."""
        waiting = [
            r
            for r in self.readings
            if r.radiator == radiator and r.held and r.superseded_by is None
        ]
        return max(waiting, key=lambda r: r.id, default=None)

    def latest(self, radiator: str) -> Reading | None:
        """The radiator's newest reading that counts."""
        active = self.active(radiator)
        return active[-1] if active else None

    def get(self, reading_id: int) -> Reading | None:
        for reading in self.readings:
            if reading.id == reading_id:
                return reading
        return None

    def reference_value(
        self, radiator: str, instant: datetime, reference: tuple[int, int], tz: tzinfo
    ) -> Fraction | None:
        """The reference-date value entered for the reference date that ends at ``instant``:
        carried by a reading of the period that follows it, the newest entry winning."""
        later = boundary(reference, instant.astimezone(tz).year, tz)
        if later <= instant:
            later = boundary(reference, instant.astimezone(tz).year + 1, tz)
        carrying = [
            r
            for r in self.active(radiator)
            if r.reference_value is not None and instant <= r.time < later
        ]
        return max(carrying, key=lambda r: r.id).reference_value if carrying else None

    def missing_reference_values(
        self, config: CostsConfig, radiator: Radiator, tz: tzinfo
    ) -> list[tuple[datetime, Reading]]:
        """The reference dates between two readings whose value has not been entered, with the
        first reading after each: the one to enter it with (rule K3)."""
        missing: list[tuple[datetime, Reading]] = []
        active = self.active(radiator.id)
        for before, after in pairwise(active):
            for instant in boundaries(config.reference_date, tz, before.time, after.time):
                if self.reference_value(radiator.id, instant, config.reference_date, tz) is None:
                    missing.append((instant, after))
        return missing

    def monthly_figures(self) -> dict[str, MonthlyInformation]:
        """The monthly information that counts, by month."""
        return {entry.month: entry for entry in self.monthly if entry.superseded_by is None}

    # --- entering -----------------------------------------------------------------------------

    def record(
        self,
        config: CostsConfig,
        radiator_id: str,
        at: datetime,
        value: Fraction,
        source: str,
        *,
        now: datetime,
        tz: tzinfo,
        reference_value: Fraction | None = None,
        check_value: str | None = None,
        asked_for: str | None = None,
        encrypted: bool | None = None,
    ) -> Outcome:
        """Enter a reading. Refused ones are not kept; held ones are, waiting for confirmation."""
        radiator = config.radiator(radiator_id)
        if radiator is None:
            return Outcome("refused", say("no_radiator", radiator=radiator_id))
        status, reason, needs = _check(
            config, radiator, self.active(radiator.id), at, value, reference_value, now=now, tz=tz
        )
        if status == "refused":
            return Outcome(status, reason)
        reading = Reading(
            id=self._next_id(),
            radiator=radiator.id,
            time=at,
            value=value,
            source=source,
            recorded_at=now,
            check_value=check_value,
            encrypted=encrypted,
            reference_value=reference_value,
            held=status == "held",
            asked_for=asked_for,
        )
        self.readings.append(reading)
        return Outcome(status, reason, reading, needs)

    def correct(
        self,
        config: CostsConfig,
        radiator_id: str,
        *,
        now: datetime,
        tz: tzinfo,
        reading_id: int | None = None,
        value: Fraction | None = None,
        reference_value: Fraction | None = None,
        source: str | None = None,
    ) -> Outcome:
        """Supersede a reading (the radiator's newest, held or not, unless ``reading_id`` names
        one) by a new entry at the same time, checked against the readings around it.

        The correction records the source it was made by (``source``); without one it keeps the
        superseded reading's, which is how a later radio telegram that completes a reading keeps
        the source ``radio`` (work package 63, finding F1.5). The field of whether the telegram
        was encrypted goes with the source: the radio completion keeps the superseded reading's,
        a correction made by hand becomes a reading without a telegram, so its encryption is not
        known (``encrypted`` is set only for a reading whose source stays ``radio``)."""
        radiator = config.radiator(radiator_id)
        if radiator is None:
            return Outcome("refused", say("no_radiator", radiator=radiator_id))
        candidates = [
            r for r in self.readings if r.radiator == radiator.id and r.superseded_by is None
        ]
        if reading_id is not None:
            target = next((r for r in candidates if r.id == reading_id), None)
            if target is None:
                return Outcome(
                    "refused", say("no_reading_id", reading=reading_id, name=radiator.name)
                )
        else:
            target = max(candidates, key=lambda r: (r.time, r.id), default=None)
            if target is None:
                return Outcome("refused", say("nothing_to_correct", name=radiator.name))
        new_value = target.value if value is None else value
        new_reference = target.reference_value if reference_value is None else reference_value
        others = [r for r in self.active(radiator.id) if r.id != target.id]
        status, reason, needs = _check(
            config, radiator, others, target.time, new_value, new_reference, now=now, tz=tz
        )
        if status == "refused":
            return Outcome(status, reason)
        corrected = Reading(
            id=self._next_id(),
            radiator=radiator.id,
            time=target.time,
            value=new_value,
            source=target.source if source is None else source,
            recorded_at=now,
            check_value=target.check_value,
            encrypted=target.encrypted if source is None else None,
            reference_value=new_reference,
            supersedes=target.id,
            held=status == "held",
            asked_for=target.asked_for,
        )
        self.readings = [
            replace(r, superseded_by=corrected.id) if r.id == target.id else r
            for r in self.readings
        ]
        self.readings.append(corrected)
        return Outcome(status, reason, corrected, needs)

    def confirm(self, radiator_id: str, *, now: datetime) -> Outcome:
        """The owner confirms the radiator's held reading: from now on it counts."""
        held = self.held(radiator_id)
        if held is None:
            return Outcome("refused", "there is no held reading to confirm")
        confirmed = replace(held, held=False, confirmed_at=now)
        self.readings = [confirmed if r.id == held.id else r for r in self.readings]
        return Outcome("recorded", "", confirmed)

    def record_monthly(
        self, month: str, units: Fraction | None, kwh: Fraction | None, *, now: datetime
    ) -> MonthlyInformation:
        """Enter the monthly information of ``month``; a second one for the month supersedes."""
        entry = MonthlyInformation(self._next_id(), month, units, kwh, now)
        self.monthly = [
            replace(old, superseded_by=entry.id)
            if old.month == month and old.superseded_by is None
            else old
            for old in self.monthly
        ]
        self.monthly.append(entry)
        return entry


def _when(instant: datetime, tz: tzinfo) -> Stamp:
    return Stamp(instant.astimezone(tz))


def _check(
    config: CostsConfig,
    radiator: Radiator,
    active: list[Reading],
    at: datetime,
    value: Fraction,
    reference_value: Fraction | None,
    *,
    now: datetime,
    tz: tzinfo,
) -> tuple[Status, str, bool]:
    """Rule K3 for a value at ``at`` among the radiator's other readings that count."""
    name = radiator.name
    if at > now + timedelta(minutes=1):
        return "refused", say("future", when=_when(at, tz)), False
    if value < 0:
        return "refused", say("below_zero"), False
    if reference_value is not None and reference_value < 0:
        return "refused", say("reference_below_zero"), False
    device = radiator.device_on(at.astimezone(tz).date())
    if device is None:
        return (
            "refused",
            say("before_first", when=_when(at, tz), name=name, start=Date(radiator.start)),
            False,
        )
    before = [r for r in active if r.time <= at]
    after = [r for r in active if r.time > at]
    previous = before[-1] if before else None
    following = after[0] if after else None
    device_start = day_start(device.start, tz)

    since = previous.time if previous is not None else device_start
    crossed = boundaries(config.reference_date, tz, since, at)
    status: Status = "recorded"
    reason = ""
    needs_reference = False

    if reference_value is not None and not crossed:
        return (
            "refused",
            say("no_boundary"),
            False,
        )

    if previous is not None:
        previous_device = radiator.device_on(previous.time.astimezone(tz).date())
        exchanged = previous_device is not None and previous_device.index != device.index
        if crossed:
            needs_reference = reference_value is None
            last_boundary = crossed[-1]
            boundary_device = radiator.device_on(
                (last_boundary - timedelta(seconds=1)).astimezone(tz).date()
            )
            if (
                reference_value is not None
                and len(crossed) == 1
                and boundary_device is not None
                and boundary_device.index == previous_device.index  # type: ignore[union-attr]
                and reference_value < previous.value
            ):
                return (
                    "refused",
                    say(
                        "reference_lower",
                        value=_shown(reference_value),
                        previous=_shown(previous.value),
                        when=_when(previous.time, tz),
                    ),
                    False,
                )
            if (
                exchanged
                and boundaries(config.reference_date, tz, device_start, at) == []
                and value < device.start_value
            ):
                return (
                    "refused",
                    say(
                        "below_start",
                        value=_shown(value),
                        start=_shown(device.start_value),
                        serial=device.serial,
                    ),
                    False,
                )
        elif exchanged:
            if value < device.start_value:
                return (
                    "refused",
                    say(
                        "below_start_replaced",
                        value=_shown(value),
                        start=_shown(device.start_value),
                        serial=device.serial,
                    ),
                    False,
                )
        else:
            if value < previous.value:
                return (
                    "refused",
                    say(
                        "below_previous",
                        value=_shown(value),
                        previous=_shown(previous.value),
                        when=_when(previous.time, tz),
                    ),
                    False,
                )
            days = Fraction(max(int((at - previous.time).total_seconds()), 86400), 86400)
            per_day = (value - previous.value) / days
            if per_day > config.max_units_per_day:
                status = "held"
                reason = say(
                    "too_fast",
                    value=_shown(value),
                    per_day=_shown(per_day),
                    when=_when(previous.time, tz),
                    limit=_shown(config.max_units_per_day),
                )
    elif not crossed and value < device.start_value:
        return (
            "refused",
            say(
                "below_start",
                value=_shown(value),
                start=_shown(device.start_value),
                serial=device.serial,
            ),
            False,
        )

    if following is not None:
        following_device = radiator.device_on(following.time.astimezone(tz).date())
        same_period = not boundaries(config.reference_date, tz, at, following.time)
        if (
            same_period
            and following_device is not None
            and following_device.index == device.index
            and value > following.value
        ):
            return (
                "refused",
                say(
                    "higher_later",
                    value=_shown(value),
                    following=_shown(following.value),
                    when=_when(following.time, tz),
                ),
                False,
            )
    return status, reason, needs_reference
