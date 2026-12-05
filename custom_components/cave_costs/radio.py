"""Readings by radio: wmbusmeters' decoded telegrams, as the costs use them (work package 30).

This module imports nothing from Home Assistant. The runtime subscribes to the MQTT topics of
concept section 15.9 and hands every message to ``RadioReceiver``, which decides:

* which radiator a telegram belongs to: the one whose allocator in service on the day has the
  serial number in the topic. A number that is no allocator of the configuration is dropped
  without a trace; wmbusmeters publishes only the meters in its files anyway (``./cave apply``);
* whether the telegram becomes a reading of the source ``radio`` (rule K3): the first decoded
  telegram of a local day per radiator, so that the integration's storage keeps one radio reading
  per allocator and day. It carries the reference-date value when the allocator's reference
  date is the configured one and its end lies between the reading before and this one;
* the finer value for the long-term statistics: every telegram's current value;
* the problems for the problem sensor (rule K11): a telegram wmbusmeters could not decrypt (no
  key, a wrong key, a key for a device that does not encrypt), one it could not decode (no
  current value: an unknown version), an allocator whose reference date is not the configured
  one, a radio reading the ledger refused, and a reading that last month's value contradicts.

The payload of ``cave/radio/telegram/<serial>`` is wmbusmeters' JSON of the ``qcaloric`` driver
(fields ``current_consumption_hca``, ``set_date``, ``consumption_at_set_date_hca``,
``set_date_17``, ``consumption_at_set_date_17_hca``); that of the retained
``cave/radio/problem/<serial>`` is ``{"reason": ..., "time": ...}``, written by the service's
entry point (``wmbusmeters/entrypoint.sh``).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, tzinfo
from fractions import Fraction
from typing import Final

from .ledger import Ledger, Reading, boundary, number_text
from .schema import CostsConfig, Radiator

TOPIC_PREFIX: Final = "cave/radio"
TELEGRAM_TOPIC: Final = f"{TOPIC_PREFIX}/telegram/+"
PROBLEM_TOPIC: Final = f"{TOPIC_PREFIX}/problem/+"
SOURCE: Final = "radio"

KEY_MISSING: Final = "key_missing"
KEY_WRONG: Final = "key_wrong"
NOT_ENCRYPTED: Final = "not_encrypted"
NOT_DECODED: Final = "not_decoded"
REASONS: Final = {
    KEY_MISSING: (
        "they are encrypted and costs.yaml has no key for it; only the metering company has the "
        "key (ask it, or keep entering the readings on the phone or the dashboard)"
    ),
    KEY_WRONG: "the key in costs.yaml does not decrypt them; check it with the metering company",
    NOT_ENCRYPTED: "costs.yaml has a key for it, but they are not encrypted; remove the key",
    NOT_DECODED: (
        "wmbusmeters received them but could not read the values (a version of the device that "
        "its driver does not know?)"
    ),
}


@dataclass(frozen=True, slots=True)
class Telegram:
    """The values of one decoded telegram, as the allocator's display shows them."""

    serial: str
    current: Fraction
    reference_date: date | None = None
    reference_value: Fraction | None = None
    month_date: date | None = None
    month_value: Fraction | None = None


def serial_of(topic: str) -> str | None:
    """The serial number at the end of a topic, if it is eight digits."""
    serial = topic.rsplit("/", 1)[-1]
    return serial if len(serial) == 8 and serial.isdigit() and serial.isascii() else None


def _value(data: dict[str, object], key: str) -> Fraction | None:
    raw = data.get(key)
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        return None
    value = Fraction(str(raw))
    return value if value >= 0 else None


def _day(data: dict[str, object], key: str) -> date | None:
    raw = data.get(key)
    if not isinstance(raw, str) or not raw:
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def parse_telegram(serial: str, payload: str | bytes) -> Telegram | None:
    """The values of wmbusmeters' JSON, or ``None`` when it has no current value (wmbusmeters
    found no driver for the telegram, or it is not JSON at all)."""
    try:
        data = json.loads(payload)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    current = _value(data, "current_consumption_hca")
    if current is None:
        return None
    reference_date = _day(data, "set_date")
    month_date = _day(data, "set_date_17")
    return Telegram(
        serial=serial,
        current=current,
        reference_date=reference_date,
        reference_value=(
            _value(data, "consumption_at_set_date_hca") if reference_date is not None else None
        ),
        month_date=month_date,
        month_value=(
            _value(data, "consumption_at_set_date_17_hca") if month_date is not None else None
        ),
    )


def parse_problem(payload: str | bytes) -> tuple[str, datetime] | None:
    """The reason and time of a retained problem message, or ``None`` for an empty or unknown
    one (an empty retained message clears it)."""
    try:
        data = json.loads(payload)
        reason = data["reason"]
        when = datetime.fromisoformat(str(data["time"]).replace("Z", "+00:00"))
    except ValueError, KeyError, TypeError:
        return None
    if reason not in REASONS or when.tzinfo is None:
        return None
    return reason, when


def radiator_for(config: CostsConfig, serial: str, day: date) -> Radiator | None:
    """The radiator whose allocator in service on ``day`` has this serial number."""
    for radiator in config.radiators:
        device = radiator.device_on(day)
        if device is not None and device.serial == serial:
            return radiator
    return None


def _local_day(instant: datetime, tz: tzinfo) -> date:
    return instant.astimezone(tz).date()


def reference_value_for(
    config: CostsConfig,
    ledger: Ledger,
    radiator: Radiator,
    telegram: Telegram,
    at: datetime,
    tz: tzinfo,
) -> Fraction | None:
    """The telegram's reference-date value, when the end of its reference date lies between the
    radiator's reading before ``at`` and ``at``: the value the ledger asks for (rule K3)."""
    if telegram.reference_date is None or telegram.reference_value is None:
        return None
    if not config.is_reference_date(telegram.reference_date):
        return None
    end = boundary(config.reference_date, telegram.reference_date.year, tz)
    before = [reading for reading in ledger.active(radiator.id) if reading.time <= at]
    since = before[-1].time if before else None
    if end > at or (since is not None and end <= since):
        return None
    device = radiator.device_on(_local_day(at, tz))
    if device is None or end <= datetime.combine(device.start, datetime.min.time(), tz):
        return None
    return telegram.reference_value


def month_problem(
    config: CostsConfig,
    ledger: Ledger,
    radiator: Radiator,
    telegram: Telegram,
    tz: tzinfo,
) -> str | None:
    """Last month's value as a check of the readings before it: a reading taken in the same
    billing period before that month ended cannot be higher than what the allocator counted by
    its end."""
    if telegram.month_date is None or telegram.month_value is None:
        return None
    month_end = datetime.combine(telegram.month_date + timedelta(days=1), datetime.min.time(), tz)
    year = telegram.month_date.year
    period_start = boundary(config.reference_date, year, tz)
    if period_start >= month_end:
        period_start = boundary(config.reference_date, year - 1, tz)
    device = radiator.device_on(telegram.month_date)
    if device is None or device.serial != telegram.serial:
        return None
    for reading in reversed(ledger.active(radiator.id)):
        if reading.time >= month_end:
            continue
        if reading.time < period_start or reading.time.astimezone(tz).date() < device.start:
            return None
        if reading.value > telegram.month_value:
            return (
                f"{radiator.name}: the reading {number_text(reading.value)} of "
                f"{_local_day(reading.time, tz)} ({reading.source}) is higher than "
                f"{number_text(telegram.month_value)}, the value the allocator sends for the end "
                f"of {telegram.month_date}; check the reading and correct it"
            )
        return None
    return None


@dataclass
class _Allocator:
    """What the receiver knows of one allocator since Home Assistant started."""

    last_good: datetime | None = None
    problem: tuple[str, datetime] | None = None
    """wmbusmeters' reason and when it was published."""
    undecoded: datetime | None = None
    refused: str | None = None
    month: str | None = None
    reference: str | None = None


@dataclass
class Decision:
    """What to do with one telegram."""

    radiator: Radiator
    telegram: Telegram
    record: bool
    """Whether it becomes the day's reading."""
    reference_value: Fraction | None = None
    """The reference-date value to record it with."""
    complete: Reading | None = None
    """A reading that still lacks the reference-date value this telegram carries: it is
    corrected with it (the first telegram after a reference date may still show the old one)."""


@dataclass
class RadioReceiver:
    """The radio side of the costs: decisions and problems, kept in memory."""

    config: CostsConfig
    allocators: dict[str, _Allocator] = field(default_factory=dict)

    def _allocator(self, serial: str) -> _Allocator:
        return self.allocators.setdefault(serial, _Allocator())

    def on_problem(self, serial: str, payload: str | bytes, now: datetime | None = None) -> bool:
        """A message on the problem topic, received at ``now``. Returns whether the problems
        changed. The problem counts from when it was received: the time in the message has
        whole seconds only, and a telegram decoded earlier in the same second must not hide it."""
        if not any(radiator.device_by_serial(serial) for radiator in self.config.radiators):
            return False
        allocator = self._allocator(serial)
        before = allocator.problem
        problem = parse_problem(payload)
        if problem is not None and now is not None:
            problem = (problem[0], max(problem[1], now))
        allocator.problem = problem
        return before != allocator.problem

    def on_telegram(
        self, serial: str, payload: str | bytes, ledger: Ledger, now: datetime, tz: tzinfo
    ) -> Decision | None:
        """A message on the telegram topic: ``None`` for a telegram of no radiator of the
        configuration, or one that could not be decoded (a problem then)."""
        radiator = radiator_for(self.config, serial, _local_day(now, tz))
        if radiator is None:
            return None
        allocator = self._allocator(serial)
        telegram = parse_telegram(serial, payload)
        if telegram is None:
            allocator.undecoded = now
            return None
        allocator.last_good = now
        allocator.undecoded = None
        if telegram.reference_date is not None and not self.config.is_reference_date(
            telegram.reference_date
        ):
            month, day = self.config.reference_date
            allocator.reference = (
                f"{radiator.name}: the allocator {serial} sends {telegram.reference_date} as its "
                f"reference date, but costs.yaml says {month:02d}-{day:02d}; its reference-date "
                "values are not used until they agree"
            )
        else:
            allocator.reference = None
        allocator.month = month_problem(self.config, ledger, radiator, telegram, tz)
        today = _local_day(now, tz)
        recorded_today = any(
            reading.source == SOURCE and _local_day(reading.time, tz) == today
            for reading in _radio_entries(ledger, radiator.id)
        )
        decision = Decision(
            radiator,
            telegram,
            record=not recorded_today,
            reference_value=(
                None
                if recorded_today
                else reference_value_for(self.config, ledger, radiator, telegram, now, tz)
            ),
        )
        if telegram.reference_value is not None and telegram.reference_date is not None:
            end = boundary(self.config.reference_date, telegram.reference_date.year, tz)
            for instant, reading in ledger.missing_reference_values(self.config, radiator, tz):
                if instant == end and allocator.reference is None:
                    decision.complete = reading
        return decision

    def refused(self, serial: str, reason: str | None) -> None:
        """The ledger's answer to a radio reading: a reason when it was refused."""
        self._allocator(serial).refused = reason

    def problems(self) -> list[str]:
        """The radio's problems, one sentence each, for the problem sensor."""
        found: list[str] = []
        for radiator in self.config.radiators:
            for device in radiator.devices:
                allocator = self.allocators.get(device.serial)
                if allocator is not None:
                    found.extend(_problems_of(radiator, device.serial, allocator))
        return found


def _radio_entries(ledger: Ledger, radiator: str) -> list[Reading]:
    """The radiator's radio readings that were kept: counting, held or later corrected."""
    return [r for r in ledger.readings if r.radiator == radiator and r.source == SOURCE]


def _problems_of(radiator: Radiator, serial: str, allocator: _Allocator) -> list[str]:
    found: list[str] = []
    if allocator.problem is not None:
        reason, when = allocator.problem
        if allocator.last_good is None or allocator.last_good < when:
            found.append(
                f"{radiator.name}: the radio telegrams of the allocator {serial} cannot be "
                f"decrypted: {REASONS[reason]}"
            )
    if allocator.undecoded is not None:
        found.append(
            f"{radiator.name}: the radio telegrams of the allocator {serial} cannot be decoded: "
            f"{REASONS[NOT_DECODED]}"
        )
    if allocator.refused:
        found.append(
            f"{radiator.name}: a value received by radio could not be recorded: {allocator.refused}"
        )
    if allocator.reference:
        found.append(allocator.reference)
    if allocator.month:
        found.append(allocator.month)
    return found
