"""The simulated Shelly BLU RC Button 4 ZB (``cave_sim.bthome.remote``): its advertisements byte by
byte, as the BTHome v2 format describes them, and read back with ``bthome-ble`` 3.25.0, the parser
Home Assistant's BTHome integration uses. No Home Assistant: what Home Assistant makes of them is
``tests/devices/test_bthome_remote.py``. Keys are made for each test; the address is in the range
kept for documentation (RFC 7042); times are invented.
"""

from __future__ import annotations

import secrets

import pytest
from bleak.backends.device import BLEDevice
from bthome_ble import BTHomeBluetoothDeviceData
from bthome_ble.parser import EncryptionScheme
from cryptography.hazmat.primitives.ciphers.aead import AESCCM
from habluetooth import BluetoothServiceInfoBleak

from cave_sim.bthome.remote import (
    BUTTONS,
    DEVICE_TYPE,
    KINDS,
    SERVICE_UUID,
    Advertisement,
    Remote,
)

ADDRESS = "00:00:5E:00:53:B4"
EVENT_VALUES = {
    "press": 0x01,
    "double_press": 0x02,
    "triple_press": 0x03,
    "long_press": 0x04,
    "long_double_press": 0x05,
    "long_triple_press": 0x06,
    "hold_press": 0x80,
}  # bthome.io, "Format", the button event; written out here apart from the module's own table


def heard(advertisement: Advertisement, time: float) -> BluetoothServiceInfoBleak:
    return BluetoothServiceInfoBleak(
        name=advertisement.name,
        address=advertisement.address,
        rssi=-60,
        manufacturer_data={},
        service_data=dict(advertisement.service_data),
        service_uuids=[],
        source="00:00:5E:00:53:01",
        device=BLEDevice(advertisement.address, advertisement.name, {}),
        advertisement=None,
        connectable=False,
        time=time,
        tx_power=None,
    )


def key() -> bytes:
    return secrets.token_bytes(16)


# ------------------------------------------------------------------------------ the bytes
def test_a_plain_press_is_the_device_byte_the_packet_id_and_four_buttons() -> None:
    remote = Remote(ADDRESS)

    advertisement = remote.press(3, "long_press")

    assert list(advertisement.service_data) == [SERVICE_UUID]
    assert advertisement.name == ""  # the real remote advertises no name Home Assistant takes
    # Version 2, not encrypted, not trigger based; packet id 1; buttons 1 to 4, button 3 held long.
    assert advertisement.data == bytes.fromhex("40 0001 3a00 3a00 3a04 3a00")


def test_the_kinds_are_bthomes_button_events() -> None:
    assert dict(KINDS) == EVENT_VALUES
    assert "hold_release" not in KINDS


def test_each_new_advertisement_has_the_next_packet_id_and_wraps_at_256() -> None:
    remote = Remote(ADDRESS, packet_id=254)

    ids = [remote.press(1).data[2], remote.beacon().data[2], remote.press(2).data[2]]

    assert ids == [255, 0, 1]


def test_the_beacon_carries_battery_device_type_and_firmware_and_no_button() -> None:
    remote = Remote(ADDRESS, battery=87, firmware=(1, 7, 4))

    data = remote.beacon().data

    assert data == bytes(
        [0x40, 0x00, 1, 0x01, 87, 0xF0, DEVICE_TYPE, 0x00, 0xF1, 0, 4, 7, 1, 0xF2, 4, 7, 1]
    )


def test_the_sleepy_flag_is_bit_2_of_the_device_byte() -> None:
    assert Remote(ADDRESS, sleepy=True).press(1).data[0] == 0x44
    assert Remote(ADDRESS, key=key(), sleepy=True).press(1).data[0] == 0x45


def test_an_encrypted_press_is_aes_ccm_with_bthomes_nonce() -> None:
    secret = key()
    remote = Remote(ADDRESS, key=secret, counter=0x11223344 - 1)

    data = remote.press(2).data

    assert data[0] == 0x41
    counter, tag = data[-8:-4], data[-4:]
    assert counter == bytes.fromhex("44332211")  # little-endian
    nonce = bytes.fromhex("00005E0053B4") + bytes.fromhex("d2fc41") + counter
    plain = AESCCM(secret, tag_length=4).decrypt(nonce, data[1:-8] + tag, None)
    assert plain == bytes.fromhex("0001 3a00 3a01 3a00 3a00")


def test_the_counter_rises_with_every_encrypted_advertisement_only() -> None:
    remote = Remote(ADDRESS, key=key())

    remote.press(1)
    remote.beacon()
    remote.press(1, plain=True)
    remote.press(1)

    assert remote.counter == 3
    assert [ad.data[0] & 1 for ad in remote.sent] == [1, 1, 0, 1]


def test_it_refuses_what_the_remote_cannot_send() -> None:
    remote = Remote(ADDRESS)

    with pytest.raises(ValueError, match="buttons 1 to 4"):
        remote.press(5)
    with pytest.raises(KeyError):
        remote.press(1, "hold_release")
    with pytest.raises(ValueError, match="16 bytes"):
        Remote(ADDRESS, key=b"short")


# ------------------------------------------------------------------- read back by bthome-ble
@pytest.mark.parametrize("encrypted", [True, False])
@pytest.mark.parametrize("number", range(1, BUTTONS + 1))
def test_bthome_ble_reads_each_button_and_kind(number: int, encrypted: bool) -> None:
    secret = key() if encrypted else None
    remote = Remote(ADDRESS, key=secret)
    parser = BTHomeBluetoothDeviceData(bindkey=secret)

    for step, kind in enumerate(KINDS):
        update = parser.update(heard(remote.press(number, kind), 100.0 + 10 * step))

        [(device_key, event)] = update.events.items()
        assert (device_key.key, event.event_type) == (f"button_{number}", kind)
    assert parser.encryption_scheme == (
        EncryptionScheme.BTHOME_BINDKEY if encrypted else EncryptionScheme.NONE
    )
    assert parser.bindkey_verified is encrypted


def test_bthome_ble_reads_the_beacon() -> None:
    secret = key()
    remote = Remote(ADDRESS, key=secret, battery=42, firmware=(1, 7, 4))
    parser = BTHomeBluetoothDeviceData(bindkey=secret)

    update = parser.update(heard(remote.beacon(), 100.0))

    values = {key.key: value.native_value for key, value in update.entity_values.items()}
    assert values["battery"] == 42
    assert update.events == {}
    assert update.devices[None].sw_version == "1.7.4"
    assert parser.device_type_id == DEVICE_TYPE


@pytest.mark.parametrize("sleepy", [True, False])
def test_bthome_ble_reads_the_sleepy_flag(sleepy: bool) -> None:
    parser = BTHomeBluetoothDeviceData()

    parser.update(heard(Remote(ADDRESS, sleepy=sleepy).press(1), 100.0))

    assert parser.sleepy_device is sleepy


def test_bthome_ble_refuses_a_plain_advertisement_once_it_has_a_key() -> None:
    remote = Remote(ADDRESS, key=key())
    parser = BTHomeBluetoothDeviceData(bindkey=remote.key)
    parser.update(heard(remote.press(1), 100.0))

    update = parser.update(heard(remote.press(1, plain=True), 105.0))

    assert update.events == {}
    assert parser.downgrade_detected


def test_another_key_is_not_decoded() -> None:
    parser = BTHomeBluetoothDeviceData(bindkey=key())

    update = parser.update(heard(Remote(ADDRESS, key=key()).press(1), 100.0))

    assert update.events == {}
    assert not parser.bindkey_verified
