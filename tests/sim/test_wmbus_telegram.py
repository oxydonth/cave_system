"""The simulated allocators' telegrams (cave_sim.wmbus, work package 30): the layout of the version
0x3a test telegram of wmbusmeters' ``qcaloric`` driver at tag 3.1.1, field by field, with invented
serial numbers and values, plain and encrypted in OMS security mode 5; what the allocators count
and show over a season that crosses a reference date; and the stream of telegrams with the
neighbours' among them. That wmbusmeters decodes exactly these values is shown with the pinned
image in ``test_wmbus_decoding.py``."""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from cave_sim.clock import ManualClock
from cave_sim.home import HomeError, parse_home
from cave_sim.wmbus.allocator import AllocatorSpec, SimulatedAllocator, TelegramSource
from cave_sim.wmbus.telegram import (
    Content,
    bcd,
    date_g,
    datetime_f,
    frame,
    manufacturer_code,
    rtlwmbus_line,
)

BERLIN = ZoneInfo("Europe/Berlin")
KEY = bytes.fromhex("000102030405060708090A0B0C0D0E0F")  # invented, as every key in the tests
CONTENT = Content(
    current=1234,
    reference_date=date(2025, 12, 31),
    reference_value=987,
    month_date=date(2026, 1, 31),
    month_value=1300,
    clock=datetime(2026, 2, 14, 9, 30),
)
# The fields of the driver's test telegram HCA5_3a, worked out by hand for the values above.
HEADER = "38" + "44" + "9344" + "78563412" + "3a08" + "7a" + "05" + "00"
RECORDS = (
    "2f2f"
    + "0b6e341200"  # current value 1234, BCD, least significant first
    + "4b6e870900"  # reference-date value 987 (storage 1)
    + "426c3f3c"  # its date 2025-12-31, type G
    + "cb086e001300"  # last month's value 1300 (storage 17)
    + "c2086c5f31"  # its date 2026-01-31
    + "2f" * 5
)
TAIL = "326cffff" + "046d1e094e32"  # no error date; the device's clock 2026-02-14 09:30


def test_a_plain_telegram_has_the_drivers_layout():
    assert frame("12345678", 5, CONTENT).hex() == HEADER + "0020" + RECORDS + TAIL


def test_an_encrypted_telegram_is_mode_5_with_the_oms_initialisation_vector():
    encrypted = frame("12345678", 5, CONTENT, KEY).hex()

    assert encrypted[: len(HEADER)] == HEADER
    assert encrypted[len(HEADER) : len(HEADER) + 4] == "2025"  # 0x2520: mode 5, two blocks
    assert encrypted.endswith(TAIL)
    body = bytes.fromhex(encrypted[len(HEADER) + 4 : -len(TAIL)])
    assert body.hex() != RECORDS
    iv = bytes.fromhex("9344" + "78563412" + "3a08") + bytes([5]) * 8
    decryptor = Cipher(algorithms.AES(KEY), modes.CBC(iv)).decryptor()
    assert (decryptor.update(body) + decryptor.finalize()).hex() == RECORDS


def test_the_field_encodings():
    assert manufacturer_code("QDS") == 0x4493
    assert manufacturer_code("LSE") == 0x3265
    assert bcd(1234, 3) == bytes.fromhex("341200")
    assert date_g(None) == b"\xff\xff"
    assert date_g(date(2026, 9, 30)) == bytes.fromhex("5e39")  # as in the driver's test
    assert datetime_f(datetime(2026, 10, 19, 11, 22)) == bytes.fromhex("160b533a")
    with pytest.raises(ValueError, match="eight digits"):
        frame("1234567", 1, CONTENT)
    with pytest.raises(ValueError, match="not a value the display can show"):
        frame("12345678", 1, Content(1_000_000, None, 0, None, 0, CONTENT.clock))


def test_the_rtlwmbus_line():
    telegram = frame("12345678", 5, CONTENT)
    line = rtlwmbus_line("12345678", telegram, datetime(2026, 2, 14, 8, 30, 1, 250_000, UTC))

    assert line == f"C1;1;1;2026-02-14 08:30:01.250;97;102;12345678;0x{telegram.hex()}"


# --- what an allocator shows ------------------------------------------------------------------


def allocator(**overrides):
    spec = AllocatorSpec(
        **{"serial": "12345678", "installed": date(2025, 10, 1), "units_per_day": 10.0} | overrides
    )
    return SimulatedAllocator(spec, BERLIN)


def local(*args):
    return datetime(*args, tzinfo=BERLIN)


def test_before_the_first_reference_date_it_counts_from_its_installation():
    shown = allocator().content(local(2025, 12, 15, 12))

    # October 31 days at 0.4, November 30 at 0.7, 14.5 December days at 0.9, of 10 units.
    assert shown.current == 124 + 210 + 130
    assert (shown.reference_date, shown.reference_value) == (None, 0)
    assert (shown.month_date, shown.month_value) == (date(2025, 11, 30), 334)


def test_the_reference_date_closes_the_period_and_the_current_value_starts_again():
    device = allocator()
    at_end = device.content(local(2025, 12, 31, 23, 59))
    after = device.content(local(2026, 1, 15, 12))

    assert at_end.current == 612
    assert (after.reference_date, after.reference_value) == (date(2025, 12, 31), 613)
    assert after.current == 145
    assert (after.month_date, after.month_value) == (date(2025, 12, 31), 613)
    february = device.content(local(2026, 2, 10))
    assert (february.month_date, february.month_value) == (date(2026, 1, 31), 310)
    assert february.reference_value == 613


def test_units_added_count_from_then_on():
    device = allocator()
    device.add_units(local(2026, 1, 15, 12), 40)

    assert device.content(local(2026, 1, 15, 11)).current == 144
    assert device.content(local(2026, 1, 15, 13)).current == 145 + 40
    with pytest.raises(ValueError, match="backwards"):
        device.add_units(local(2026, 1, 16), -1)


def test_a_device_installed_after_the_reference_date_counts_from_its_start():
    shown = allocator(installed=date(2026, 1, 10)).content(local(2026, 2, 10))

    assert (shown.reference_date, shown.reference_value) == (None, 0)
    assert shown.current == 22 * 10 + 9 * 9  # February at 0.9
    assert (shown.month_date, shown.month_value) == (date(2026, 1, 31), 220)


def test_each_telegram_has_the_next_access_number_and_the_key_of_the_moment():
    device = allocator()
    first = device.telegram(local(2026, 1, 15, 12))
    device.key = KEY
    second = device.telegram(local(2026, 1, 15, 12, 7, 30))

    assert first.split(";0x")[1][22:24] == "01"
    assert second.split(";0x")[1][22:24] == "02"
    assert first.split(";0x")[1][26:30] == "0020"
    assert second.split(";0x")[1][26:30] == "2025"


def test_the_source_sends_every_device_each_interval_to_every_listener():
    clock = ManualClock(datetime(2026, 1, 15, 11, tzinfo=UTC).timestamp())
    source = TelegramSource(
        clock,
        BERLIN,
        [AllocatorSpec("12345678", date(2025, 10, 1), key=KEY)],
        [
            AllocatorSpec("87654321", date(2025, 10, 1)),
            AllocatorSpec("12345678", date(2025, 10, 1), manufacturer="LSE"),
        ],
        interval=450,
    )
    heard: list[str] = []
    stop = source.listen(heard.append)
    source.start()

    clock.advance(449)
    assert heard == []
    clock.advance(1)
    assert [line.split(";")[6] for line in heard] == ["12345678", "87654321", "12345678"]
    assert ";0x38449344785634123a08" in heard[0]
    assert ";0x38446532785634123a08" in heard[2]  # the other make's flag
    stop()
    clock.advance(450)
    assert len(heard) == 3

    snapshot = source.snapshot()
    assert snapshot["allocators"][0]["telegrams_sent"] == 2
    assert snapshot["allocators"][0]["encrypted"] is True
    assert "key" not in snapshot["allocators"][0]
    assert [n["neighbour"] for n in snapshot["neighbours"]] == [True, True]


def test_home_yaml_describes_the_allocators():
    home = parse_home(
        {
            "rooms": [],
            "allocators": {
                "interval": 60,
                "devices": [
                    {
                        "serial": "12345678",
                        "installed": date(2026, 1, 1),
                        "key": KEY.hex(),
                        "units_per_day": 5,
                    }
                ],
                "neighbours": [{"serial": "12345678", "manufacturer": "LSE"}],
            },
        }
    )

    assert home.allocators is not None
    assert home.allocators.interval == 60
    assert home.allocators.devices[0].key == KEY
    assert home.allocators.devices[0].reference_date == (12, 31)
    assert home.allocators.neighbours[0].manufacturer == "LSE"


@pytest.mark.parametrize(
    ("allocators", "message"),
    [
        ({"devices": []}, "at least one allocator"),
        ({"devices": [{"serial": 12345678}]}, "eight digits in quotes"),
        ({"devices": [{"serial": "1234"}]}, "eight digits"),
        ({"devices": [{"serial": "12345678", "key": "00"}]}, "32 hexadecimal digits"),
        ({"devices": [{"serial": "12345678", "reference_date": "2-30"}]}, "MM-DD"),
        ({"devices": [{"serial": "12345678", "reference_date": "02-30"}]}, "must be in range"),
        (
            {"devices": [{"serial": "12345678"}], "neighbours": [{"serial": "12345678"}]},
            "needs another manufacturer",
        ),
        ({"devices": [{"serial": "12345678", "colour": "red"}]}, "unknown keys"),
    ],
)
def test_home_yaml_refuses_allocators_that_cannot_be_simulated(allocators, message):
    with pytest.raises(HomeError, match=message):
        parse_home({"rooms": [], "allocators": allocators})
