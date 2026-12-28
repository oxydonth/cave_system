"""The question about a new device without Home Assistant (work package 103, step 3, rules G13 to
G17): what is kept, for how long, and across which changes of the clock. Every date is synthetic.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_heating.guest_devices import (
    KEPT_MOST,
    NewDevices,
    is_phone,
    shown_name,
)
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


# --- G14: what a name and an address say --------------------------------------------------------

OWN, MAKERS = "02:00:00:aa:00:01", "00:00:5e:00:53:01"


@pytest.mark.parametrize(
    ("name", "mac", "phone"),
    [
        # Names that say "a phone", whatever the address.
        ("Quirins-iPhone", MAKERS, True),
        ("iPhone14", MAKERS, True),
        ("android-3f2b8c1e9d4a4c6b", MAKERS, True),
        ("Galaxy-S21", MAKERS, True),
        ("Pixel-9a", MAKERS, True),
        ("OnePlus12", MAKERS, True),
        ("Redmi-Note-13", MAKERS, True),
        ("Xiaomi-13T", MAKERS, True),
        ("Mi11", MAKERS, True),
        ("POCO-F5", MAKERS, True),
        ("HUAWEI_P30", MAKERS, True),
        ("Honor-90", MAKERS, True),
        ("OPPO-Reno", MAKERS, True),
        ("realme-GT", MAKERS, True),
        ("moto-g-power", MAKERS, True),
        ("Motorola-Edge", MAKERS, True),
        ("Fairphone-5", MAKERS, True),
        ("Xperia-10", MAKERS, True),
        ("Nokia-G42", MAKERS, True),
        ("Nothing-Phone", MAKERS, True),
        ("SM-A546B", MAKERS, True),
        ("SM-G991B", MAKERS, True),
        ("Ottilies-Handy", MAKERS, True),
        # Names that say something else, whatever the address.
        ("Quirins-MacBook-Pro", OWN, False),
        ("MacBookAir", OWN, False),
        ("Quirins-MBP", OWN, False),
        ("Chromebook", OWN, False),
        ("Surface-Pro-9", OWN, False),
        ("iMac", OWN, False),
        ("iPad", OWN, False),
        ("LAPTOP-7QK2", OWN, False),
        ("DESKTOP-4HJ9", OWN, False),
        ("Notebook", OWN, False),
        ("ThinkPad-T14", OWN, False),
        ("Galaxy-Tab-S9", OWN, False),
        ("Galaxy-Watch6", OWN, False),
        ("Galaxy-Book3", OWN, False),
        ("Galaxy-Buds2", OWN, False),
        ("Pixel-Watch", OWN, False),
        ("Pixel-Tablet", OWN, False),
        ("Pixelbook", OWN, False),
        ("OnePlus-Pad", OWN, False),
        ("Android-TV", OWN, False),
        ("Ring-1a2b3c", OWN, False),
        ("IPCam-2", OWN, False),
        ("shellyplus1pm-00005e005301", OWN, False),
        ("Echo-Dot", OWN, False),
        ("EPSON1A2B3C", OWN, False),
        ("HP-LaserJet", OWN, False),
        ("Xbox", OWN, False),
        ("ESP_1A2B3C", OWN, False),
        ("Washer-Plug", OWN, False),
        # Names that say nothing: the address decides.
        ("PC-192-168-178-23", OWN, True),
        ("PC-192-168-178-23", MAKERS, False),
        ("PC-02-00-00-AA-00-01", OWN, True),
        ("3f2b8c1e-9d4a-4c6b-8e21-7a5f0c9d1b34", OWN, True),
        ("3f2b8c1e-9d4a-4c6b-8e21-7a5f0c9d1b34", MAKERS, False),
        ("9c1185a5c5e9fc54612808977ee8f548", OWN, True),
        ("", OWN, True),
        ("", MAKERS, False),
        ("Ottilie", OWN, True),
        ("Ottilie", MAKERS, False),
        ("Xiaomi", MAKERS, False),
        ("Xiaomi-Vacuum-S10", MAKERS, False),
        ("mi-airpurifier", MAKERS, False),
        # Samsung's model numbers: the letter says what it is.
        ("SM-F731B", MAKERS, True),
        ("SM-S918B", MAKERS, True),
        ("SM-M546B", MAKERS, True),
        ("SM-N986B", MAKERS, True),
        ("SM-T870", OWN, False),
        ("SM-X710", OWN, False),
        ("SM-P610", OWN, False),
        ("SM-R900", OWN, False),
        ("SM-L300", OWN, False),
        ("SMA3012345678", MAKERS, False),
        ("Galaxy-SM-T500", OWN, False),
        ("Prism-A1234", MAKERS, False),
        ("amazon-1a2b3c", OWN, False),
        ("Fire", OWN, False),
        ("Quirins-MBA", OWN, False),
        ("Quest-3", OWN, False),
        ("Babyphone", OWN, False),
        ("Motorola-Vacuum", OWN, False),
        ("Android-Router", OWN, False),
        ("Android-Fridge", OWN, False),
        ("Huawei-Inverter", OWN, False),
        # Words that end in another thing's.
        ("Arbeitslaptop", OWN, False),
        ("Firmennotebook", OWN, False),
        ("Flurkamera", OWN, False),
        ("Kellerfernseher", OWN, False),
        ("AppleTV", OWN, False),
        # A maker's own address: a phone's word wins there too.
        ("HUAWEI-SUN2000", MAKERS, True),
        # Words inside words are not words.
        ("Camilla", OWN, True),
        ("Tabea", OWN, True),
        ("Ringo", OWN, True),
        ("Handyman", MAKERS, False),
        ("Phoenix-Pixels", MAKERS, False),
    ],
)
def test_who_is_a_phone(name: str, mac: str, phone: bool) -> None:
    assert is_phone([name], mac) is phone


def test_something_else_in_either_name_wins() -> None:
    assert not is_phone(["Android", "Kitchen tablet"], OWN)
    assert is_phone(["PC-02-00-00-AA-00-01", "Ottilies Handy"], MAKERS)


@pytest.mark.parametrize(
    "name",
    [
        "",
        "PC-192-0-2-7",
        "3f2b8c1e-9d4a-4c6b-8e21-7a5f0c9d1b34",
        "9c1185a5c5e9fc54612808977ee8f548",
        "android-3f2b8c1e9d4a4c6b",
        "02-00-00-AA-00-01",
        "ESP-02000000aa01",
        "host 192.0.2.7",
        "host 0200.0000.aa01",
        "fe80::1ff:fe23:4567:890a",
        "Pixel 2001:db8::1",
        "2001:0db8:0:0:0:0:0:1",
        "Pixel ::1",
        "Pixel fe80::",
        "Pixel www.x.invalid",
        "Pixel HTTPS://x.invalid",
        # In full-width characters, which read as the same.
        "host 192\N{FULLWIDTH FULL STOP}0\N{FULLWIDTH FULL STOP}2\N{FULLWIDTH FULL STOP}7",
        "Pixel \N{FULLWIDTH LATIN SMALL LETTER W}ww\N{FULLWIDTH FULL STOP}x.invalid",
        "Pixel ftp\N{FULLWIDTH COLON}\N{FULLWIDTH SOLIDUS}/x.invalid",
        "\u202e\x00",
    ],
)
def test_a_name_that_tells_nothing_or_holds_an_address_is_not_shown(name: str) -> None:
    assert shown_name(name) is None


@pytest.mark.parametrize(
    "name",
    [
        "Pixel-9a",
        "SM-A546B",
        "Galaxy S21: 5G",
        "Std::Phone",
        "Pixel Head::",
        "Phone 12:30",
        "Model 1234.5678",
        "Quirin's Phone v1.2.3",
        "Tom & Pixel",
        "Zoë's Händy (2)",
        "WWW Pixel",
        "Pixel: 9a/b",
        "Pixel \N{FULLWIDTH DIGIT NINE}a",
    ],
)
def test_an_ordinary_name_is_shown_as_it_is(name: str) -> None:
    assert shown_name(name) == name


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        ("Phone &lt;b&gt;", "Phone lt;bgt;"),
        ("Phone &#60;x", "Phone #60;x"),
        ("Phone &&amp;", "Phone amp;"),
        ("Phone &<amp;", "Phone amp;"),
    ],
)
def test_no_html_entity_is_left_in_a_name(name: str, shown: str) -> None:
    assert shown_name(name) == shown


@pytest.mark.parametrize(
    "name",
    [
        "Phone e\u0301\u0301\u0301\u0301",
        # Marks held apart only by what is taken out.
        "Phone e\u0301\u0301<\u0301\u0301",
        "Phone e\u0301\u0301\N{ZERO WIDTH SPACE}\u0301",
    ],
)
def test_a_name_has_at_most_two_marks_in_a_row(name: str) -> None:
    assert shown_name(name) == "Phone e\u0301\u0301"


def test_a_name_is_cleaned_before_it_is_made_fit_for_a_phone_and_cut_last() -> None:
    # Cleaned last, the two parts would join to an entity.
    assert shown_name("Phone &\N{ZERO WIDTH SPACE}amp;") == "Phone amp;"
    # Cut before the question whether it holds an address, a part of one would be shown.
    assert shown_name("Phone " + "x" * 30 + " 192.0.2.77") is None
