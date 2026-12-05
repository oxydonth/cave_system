"""Wireless M-Bus telegrams of a QUNDIS Q caloric 5.5 in C mode, as wmbusmeters receives them.

The layout is that of the version 0x3a test telegram of wmbusmeters' own ``qcaloric`` driver at tag
3.1.1 (``drivers/src/qcaloric.xmq``, the test ``HCA5_3a``, added with the commit that taught the
driver version 0x3a; concept section 15.3), field by field, with invented serial numbers and
values:

* the link layer: length, C field ``0x44`` (SND-NR), the manufacturer ``QDS`` (``0x4493``), the
  serial number as four BCD bytes, least significant first, version ``0x3a``, device type
  ``0x08`` (heat cost allocator);
* the short transport header: CI ``0x7a``, the access number (one more with every telegram), the
  status (``0x00``: no error) and the configuration word: ``0x2520`` (OMS security mode 5, two
  encrypted blocks, synchronous) for an encrypted telegram, ``0x2000`` for a plain one;
* two blocks of 16 bytes, encrypted in mode 5 when the device has a key: ``2F2F``, the current
  value (``0B 6E``, six BCD digits of heat cost allocation units), the value at the most recent
  reference date (``4B 6E``, storage 1) and that date (``42 6C``, type G), last month's value
  (``CB 08 6E``, storage 17) and its date (``C2 08 6C``), filled up with ``2F``;
* in plain text after them: the error date (``32 6C``, ``FFFF`` while there is no error) and the
  device's clock (``04 6D``, type F, local time).

OMS security mode 5 is AES-128 in CBC mode, with the initialisation vector made of the
manufacturer and address fields (eight bytes) and the access number eight times, as wmbusmeters
builds it to decrypt (``decrypt_TPL_AES_CBC_IV`` in ``src/wmbus_utils.cc`` at tag 3.1.1).

wmbusmeters reads such telegrams as lines in the format of ``rtl_wmbus`` (its README:
``stdin:rtlwmbus`` and ``rtlwmbus:CMD(...)``; the format is read in ``src/wmbus_rtlwmbus.cc``):
``MODE;CRC_OK;3OUTOF6OK;TIMESTAMP;PACKET_RSSI;CURRENT_RSSI;LINK_LAYER_IDENT_NO;0x<telegram>``, the
telegram without the data link layer's CRC bytes.
"""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Final

from cave_sim.wmbus.aes import BLOCK, encrypt_cbc

QDS: Final = "QDS"
VERSION: Final = 0x3A
HEAT_COST_ALLOCATOR: Final = 0x08
CI_SHORT_HEADER: Final = 0x7A
C_FIELD_SND_NR: Final = 0x44
CONFIG_PLAIN: Final = 0x2000
CONFIG_MODE_5: Final = 0x2520  # mode 5, two encrypted blocks, synchronous
ENCRYPTED_BYTES: Final = 2 * BLOCK
FILL: Final = 0x2F
MAX_VALUE: Final = 999_999  # six BCD digits
# What rtl_wmbus reports as the packet's and the channel's signal strength; wmbusmeters copies the
# first into the field rssi_dbm. The values of wmbusmeters' own example line.
PACKET_RSSI: Final = 97
CURRENT_RSSI: Final = 102


def manufacturer_code(flag: str) -> int:
    """The M field of a three-letter manufacturer flag (EN 13757-3): five bits per letter."""
    if len(flag) != 3 or not flag.isascii() or not flag.isupper():
        raise ValueError(f"a manufacturer flag is three capital letters, not {flag!r}")
    first, second, third = (ord(letter) - 64 for letter in flag)
    return (first << 10) | (second << 5) | third


def check_serial(serial: str) -> str:
    """A wireless M-Bus identification number: exactly eight decimal digits."""
    if len(serial) != 8 or not serial.isdigit():
        raise ValueError(f"a serial number is eight digits, not {serial!r}")
    return serial


def bcd(value: int, length: int) -> bytes:
    """``value`` as ``length`` BCD bytes, least significant first."""
    if value < 0 or value >= 10 ** (2 * length):
        raise ValueError(f"{value} does not fit into {2 * length} BCD digits")
    digits = f"{value:0{2 * length}d}"
    return bytes(int(digits[i : i + 2], 16) for i in range(0, 2 * length, 2))[::-1]


def date_g(day: date | None) -> bytes:
    """A date of type G (EN 13757-3 annex A), or ``FFFF`` for none."""
    if day is None:
        return b"\xff\xff"
    year = day.year - 2000
    if not 0 <= year <= 99:
        raise ValueError(f"{day} cannot be written as a date of type G")
    return bytes(
        [(day.day & 0x1F) | ((year & 0x07) << 5), (day.month & 0x0F) | ((year & 0x78) << 1)]
    )


def datetime_f(moment: datetime) -> bytes:
    """A date and time of type F, to the minute."""
    year = moment.year - 2000
    return bytes(
        [
            moment.minute & 0x3F,
            moment.hour & 0x1F,
            (moment.day & 0x1F) | ((year & 0x07) << 5),
            (moment.month & 0x0F) | ((year & 0x78) << 1),
        ]
    )


@dataclass(frozen=True)
class Content:
    """What one telegram says, as the allocator's display would show it."""

    current: int
    """The current value: the units of the running period."""
    reference_date: date | None
    """The most recent reference date, ``None`` before the device has passed one."""
    reference_value: int
    month_date: date | None
    """The last day of the previous month, ``None`` before the device has seen one end."""
    month_value: int
    clock: datetime
    """The device's own clock, local time."""


def frame(
    serial: str,
    access_number: int,
    content: Content,
    key: bytes | None = None,
    *,
    manufacturer: str = QDS,
    version: int = VERSION,
    device_type: int = HEAT_COST_ALLOCATOR,
) -> bytes:
    """One telegram without the data link layer's CRC bytes, encrypted when ``key`` is given."""
    for value in (content.current, content.reference_value, content.month_value):
        if not 0 <= value <= MAX_VALUE:
            raise ValueError(f"{value} is not a value the display can show")
    mfct = manufacturer_code(manufacturer).to_bytes(2, "little")
    address = bcd(int(check_serial(serial)), 4) + bytes([version, device_type])
    access = access_number & 0xFF
    records = (
        b"\x2f\x2f"
        + b"\x0b\x6e"
        + bcd(content.current, 3)
        + b"\x4b\x6e"
        + bcd(content.reference_value, 3)
        + b"\x42\x6c"
        + date_g(content.reference_date)
        + b"\xcb\x08\x6e"
        + bcd(content.month_value, 3)
        + b"\xc2\x08\x6c"
        + date_g(content.month_date)
    )
    records += bytes([FILL]) * (ENCRYPTED_BYTES - len(records))
    if key is not None:
        iv = mfct + address + bytes([access]) * 8
        records = encrypt_cbc(key, iv, records)
        config = CONFIG_MODE_5
    else:
        config = CONFIG_PLAIN
    tail = b"\x32\x6c" + date_g(None) + b"\x04\x6d" + datetime_f(content.clock)
    body = (
        bytes([C_FIELD_SND_NR])
        + mfct
        + address
        + bytes([CI_SHORT_HEADER, access, 0x00])
        + config.to_bytes(2, "little")
        + records
        + tail
    )
    return bytes([len(body)]) + body


def rtlwmbus_line(serial: str, telegram: bytes, received: datetime) -> str:
    """The telegram as ``rtl_wmbus`` prints it for a C1 frame whose checks passed."""
    stamp = received.strftime("%Y-%m-%d %H:%M:%S.") + f"{received.microsecond // 1000:03d}"
    return f"C1;1;1;{stamp};{PACKET_RSSI};{CURRENT_RSSI};{serial};0x{telegram.hex()}"
