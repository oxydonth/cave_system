"""The Shelly BLU RC Button 4 ZB as BTHome v2 advertisements (concept sections 18.1 and 18.2).

The remote has four buttons and no receiver: a press is one advertisement, which it repeats for
1.5 seconds and is never told whether it arrived. This module builds those advertisements, byte
for byte, as the BTHome v2 format describes them (bthome.io, "Format" and "Encryption"), with
the objects Shelly's page for the model lists (shelly-api-docs.shelly.cloud, "BLU RC Button 4
ZB"), both read on 16 December 2026, and as ``bthome-ble`` 3.25.0, which Home Assistant's
BTHome integration uses, reads them (``bthome_ble/parser.py``). Nothing here talks to a radio:
the tests hand each advertisement to Home Assistant through its Bluetooth test helpers, and a
test of this module reads it with ``bthome-ble``'s own parser.

The service data of UUID ``0xFCD2``:

- **The first byte**, the device information: bit 0 encryption, bit 2 "trigger based" (the sleepy
  flag: the device sends only when something happens), bits 5 to 7 the BTHome version, 2. The MAC
  address is not in the payload (bit 1 clear): the receiver takes the advertising address.
- **The objects**, in rising order of their id, each advertisement beginning with the packet id
  (``0x00``, one byte, a new one for each new advertisement and the same for its repetitions;
  a receiver drops a packet id it has just seen). A press then has one button object
  (``0x3A``) per button, in the order of the buttons, ``0x00`` for a button not pressed: four
  button objects make ``bthome-ble`` name them ``button_1`` to ``button_4``. The beacon has the
  battery in percent (``0x01``), the device type (``0xF0``, two bytes) and the firmware twice, as
  ``0xF1`` (four bytes) and ``0xF2`` (three), least significant first, and no button.
- **Encrypted** (``key`` given): the objects are encrypted with AES-CCM, a 4-byte tag, the 16-byte
  key, and the nonce of the address (6 bytes), ``0xD2 0xFC``, the first byte and the counter; the
  service data is the first byte, the cipher text, the counter (4 bytes, little-endian) and the
  tag. The counter rises with every packet. ``plain=True`` sends from the same address without
  encryption, as a remote whose encryption was switched off in Shelly's app does.

What Shelly's page does not say and is assumed here: that each advertisement carries a packet id
(BTHome's own object), how the button objects are laid out (one byte each, in the order of the
buttons, as BTHome describes several objects of one kind), that the device type is the "Shelly
Bluetooth Device Id" the page gives, ``0x16``. The real remote advertises no local name that Home
Assistant takes (it is discovered as "BTHome sensor" and four characters of its address, seen on
the owner's device, 17 December 2026), so ``LOCAL_NAME`` is empty. The owner's
checklist reads the firmware and whether the sleepy flag is set (docs/hardware-acceptance.md).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Final

from cryptography.hazmat.primitives.ciphers.aead import AESCCM

SERVICE_UUID: Final = "0000fcd2-0000-1000-8000-00805f9b34fb"
"""BTHome v2's 16-bit UUID ``0xFCD2`` as Bluetooth's 128-bit form, as Home Assistant keys it."""
MODEL: Final = "SBBT-104CUS"
LOCAL_NAME: Final = ""
BUTTONS: Final = 4
KINDS: Final[Mapping[str, int]] = {
    "press": 0x01,
    "double_press": 0x02,
    "triple_press": 0x03,
    "long_press": 0x04,
    "long_double_press": 0x05,
    "long_triple_press": 0x06,
    "hold_press": 0x80,
}
"""The kinds of press the remote sends, by BTHome's event value. BTHome also lists
``hold_release`` (``0x81``), which this remote does not send (concept section 18.1)."""

ENCRYPTED: Final = 0x01
TRIGGER_BASED: Final = 0x04
VERSION_2: Final = 2 << 5
PACKET_ID: Final = 0x00
BATTERY: Final = 0x01
BUTTON: Final = 0x3A
DEVICE_TYPE_ID: Final = 0xF0
FIRMWARE_4: Final = 0xF1
FIRMWARE_3: Final = 0xF2
DEVICE_TYPE: Final = 0x16
"""The Shelly Bluetooth device id of the BLU RC Button 4 ZB on Shelly's page."""
REPEAT_SECONDS: Final = 1.5
"""How long the remote repeats one advertisement."""


@dataclass(frozen=True)
class Advertisement:
    """One advertisement as a Bluetooth receiver hears it."""

    address: str
    name: str
    service_data: Mapping[str, bytes]

    @property
    def data(self) -> bytes:
        """The BTHome service data."""
        return self.service_data[SERVICE_UUID]


@dataclass
class Remote:
    """One Shelly BLU RC Button 4 ZB. ``key`` is the 16-byte encryption key set with Shelly's app,
    ``None`` for a remote without encryption; ``sleepy`` sets the "trigger based" flag."""

    address: str
    key: bytes | None = None
    sleepy: bool = False
    battery: int = 100
    firmware: tuple[int, int, int] = (1, 7, 4)
    packet_id: int = 0
    """The packet id of the last advertisement; the next one gets the following."""
    counter: int = 0
    """The encryption counter of the last encrypted advertisement; the next one gets the
    following."""
    name: str = LOCAL_NAME
    sent: list[Advertisement] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.key is not None and len(self.key) != 16:
            raise ValueError("a BTHome key has 16 bytes")
        if len(self._mac()) != 6:
            raise ValueError(f"not a Bluetooth address: {self.address}")

    def press(self, button: int, kind: str = "press", *, plain: bool = False) -> Advertisement:
        """A new press of ``button`` (1 to 4) of the ``kind`` (``KINDS``), with a new packet id."""
        if not 1 <= button <= BUTTONS:
            raise ValueError(f"the remote has buttons 1 to {BUTTONS}, not {button}")
        value = KINDS[kind]  # a KeyError for a kind the remote does not send
        buttons = bytearray(BUTTONS)
        buttons[button - 1] = value
        objects = self._head() + b"".join(bytes([BUTTON, each]) for each in buttons)
        return self._advertise(objects, plain=plain)

    def beacon(self, *, plain: bool = False) -> Advertisement:
        """The beacon: the battery, the device type and the firmware, with a new packet id."""
        major, minor, patch = self.firmware
        battery = (BATTERY, self.battery)
        device_type = (DEVICE_TYPE_ID, DEVICE_TYPE & 0xFF, DEVICE_TYPE >> 8)
        firmware = (FIRMWARE_4, 0, patch, minor, major, FIRMWARE_3, patch, minor, major)
        objects = self._head() + bytes((*battery, *device_type, *firmware))
        return self._advertise(objects, plain=plain)

    def _head(self) -> bytes:
        self.packet_id = (self.packet_id + 1) % 256
        return bytes([PACKET_ID, self.packet_id])

    def _mac(self) -> bytes:
        return bytes.fromhex(self.address.replace(":", ""))

    def _advertise(self, objects: bytes, *, plain: bool) -> Advertisement:
        info = VERSION_2 | (TRIGGER_BASED if self.sleepy else 0)
        if self.key is None or plain:
            data = bytes([info]) + objects
        else:
            info |= ENCRYPTED
            self.counter += 1
            counter = self.counter.to_bytes(4, "little")
            nonce = self._mac() + b"\xd2\xfc" + bytes([info]) + counter
            sealed = AESCCM(self.key, tag_length=4).encrypt(nonce, objects, None)
            data = bytes([info]) + sealed[:-4] + counter + sealed[-4:]
        advertisement = Advertisement(self.address, self.name, {SERVICE_UUID: data})
        self.sent.append(advertisement)
        return advertisement
