"""The question about a new device without Home Assistant (work package 103, step 3, rules G13 to
G17): what is kept, for how long, and across which changes of the clock. Every date is synthetic.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_heating.guest_devices import KEPT_MOST, NewDevices
from custom_components.cave_heating.schema import ConfigError, parse
from tests.cave_heating.fakes import config, room

ZONE = ZoneInfo("Europe/Berlin")
T0 = datetime(2030, 1, 8, 12, 0, tzinfo=ZONE)
MIN = timedelta(minutes=1)
DAY = timedelta(days=1)


def address(number: int) -> str:
    return f"02:00:00:aa:{number // 256:02x}:{number % 256:02x}"


def one(devices: NewDevices, mac: str, now: datetime) -> bool:
    """A device joins and the ten minutes pass: whether it was asked about."""
    devices.seen(mac, now)
    return devices.step(now + 10 * MIN, False).message is not None


def test_the_hash_is_keyed_by_a_key_of_this_home() -> None:
    first, second = NewDevices(ZONE), NewDevices(ZONE)
    assert first.secret != second.secret
    assert first.digest(address(1)) != second.digest(address(1))
    assert first.digest(address(1).upper()) == first.digest(address(1))
    assert "02:00" not in first.digest(address(1))


def test_at_most_200_are_kept_the_oldest_go() -> None:
    devices = NewDevices(ZONE)
    for number in range(KEPT_MOST + 3):
        devices.seen(address(number), T0 + number * DAY)
        devices.step(T0 + number * DAY + 10 * MIN, False)
    assert len(devices.known) == KEPT_MOST
    assert devices.digest(address(0)) not in devices.known
    assert devices.digest(address(3)) in devices.known


def test_after_12_months_a_device_is_asked_about_again() -> None:
    devices = NewDevices(ZONE)
    assert one(devices, address(1), T0)
    assert not one(devices, address(1), T0 + 364 * DAY)
    assert one(devices, address(1), T0 + 366 * DAY)


def test_a_day_has_one_question_however_it_went() -> None:
    """G15: the next one waits for 08:00, whatever makes the system evaluate meanwhile."""
    devices = NewDevices(ZONE)
    assert one(devices, address(1), T0)
    devices.step(T0 + 11 * MIN, True)
    assert not one(devices, address(2), T0 + 20 * MIN)
    assert devices.step(T0 + 10 * 60 * MIN, False).message is None
    morning = T0.replace(day=9, hour=8, minute=0)
    assert devices.next_deadline(T0 + 30 * MIN) == morning
    assert devices.step(morning, False).message is not None


def test_two_trackers_of_one_device_count_once() -> None:
    devices = NewDevices(ZONE)
    for _ in range(9):
        devices.seen(address(1), T0)
    assert devices.step(T0 + 10 * MIN, False).message is not None


def test_one_that_could_not_be_asked_about_for_a_day_is_let_go() -> None:
    devices = NewDevices(ZONE)
    devices.seen(address(1), T0)
    assert devices.step(T0 + DAY, False).message is None
    assert devices.waiting == {}
    assert devices.known == {}


@pytest.mark.parametrize("day", [date(2030, 3, 31), date(2030, 10, 27)])
def test_the_morning_is_8_o_clock_also_on_a_day_the_clock_changes(day: date) -> None:
    devices = NewDevices(ZONE)
    evening = datetime.combine(day - DAY, datetime.min.time(), ZONE).replace(hour=23)
    devices.seen(address(1), evening)
    eight = datetime.combine(day, datetime.min.time(), ZONE).replace(hour=8)
    assert devices.next_deadline(evening) == eight
    assert devices.step(eight - MIN, False).message is None
    assert devices.step(eight, False).message is not None


def test_a_question_is_withdrawn_once_and_a_damaged_state_is_left_out() -> None:
    devices = NewDevices(ZONE, ("notify.a",))
    assert one(devices, address(1), T0)
    assert devices.withdraw() == ("notify.a",)
    assert devices.withdraw() is None
    fresh = NewDevices(ZONE)
    for data in (None, [], {}, {"secret": "xx", "known": {"a": "2030-01-01"}}):
        fresh.restore(data, T0)
    assert fresh.known == {}
    fresh.restore(
        {"secret": devices.secret, "known": {"a": 1, "b": "no"}, "waiting": [], "until": "x"}, T0
    )
    assert fresh.known == {}
    assert fresh.until is None
    assert fresh.secret == devices.secret


def test_what_a_clock_set_back_left_ahead_counts_as_now() -> None:
    devices = NewDevices(ZONE)
    assert one(devices, address(1), T0 + 40 * DAY)
    devices.step(T0, False)
    assert devices.asked_on == T0.date()
    assert set(devices.known.values()) == {T0.date()}
    assert devices.until is not None
    assert devices.until <= T0 + DAY + timedelta(hours=1)


@pytest.mark.parametrize("value", ["yes", 1, None])
def test_the_key_must_be_true_or_false(value: Any) -> None:
    text = config(
        room("living_room", "climate.a"),
        guest_mode={"entity": "input_boolean.guest_mode", "ask_new_devices": value},
    )
    with pytest.raises(ConfigError, match=r"guest_mode\.ask_new_devices"):
        parse(text)
