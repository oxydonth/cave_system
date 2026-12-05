"""Midea's local protocol as a version 3 air conditioner speaks it, the unit's side.

Transcribed from the client that Home Assistant 2026.11.3's Midea integration uses, ``midea-local``
15.2.1 (``sim/README.md``, "The simulated PortaSplit", names each place). Nothing here imports it:
the simulator and the client agree because both follow the protocol, not by construction. Three
layers, from the wire inwards:

* **8370 frames** (``security.py``: ``LocalSecurity.encode_8370``, ``decode_8370``, ``tcp_key``):
  the version 3 envelope on the TCP connection. A 6-byte header ``83 70 <size> 20 <padding,type>``
  and a 2-byte counter; after the handshake the payload is AES-128-CBC with the session key and an
  all-zero IV, followed by the SHA-256 of header and plaintext. The handshake: the client sends the
  unit's 64-byte token; the unit answers 32 random bytes encrypted with its 32-byte key (CBC, zero
  IV) and their SHA-256; both take those bytes XOR the key as the session key.
* **V2 packets** (``packet_builder.py``, ``PacketBuilder``; ``device.py``, ``parse_message``): a
  40-byte header starting ``5A 5A`` with the length, a message ID, a timestamp and the device ID,
  then the appliance message encrypted with AES-128-ECB and a fixed key, then the MD5 of the
  packet and a fixed salt. Type ``0x1001`` is the heartbeat, whose payload is not encrypted.
* **Appliance messages** (``message.py``, ``MessageRequest``, ``MessageResponse``,
  ``MessageHeaderAA``): ``AA <length> AC 00 00 00 00 00 <protocol version> <message type>``, the
  body, and a checksum byte (the two's complement of the sum of everything after ``AA``). An air
  conditioner's request bodies end with a message ID and a CRC-8 of the body
  (``devices/ac/message.py``, ``MessageACBase.body``; ``crc8.py``).

The discovery reply (``discover.py``, ``_parse_discover_response``) is a V2 packet in an 8370
header, whose encrypted part says the unit's TCP port, serial number, model, Wi-Fi name, subtype
and MAC address.
"""

from __future__ import annotations

import hashlib
import os
import time
from dataclasses import dataclass
from typing import Final

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

# security.py, LocalSecurity: the fixed key of the V2 packets' payload and the salt of their MD5.
FIXED_KEY: Final = bytes.fromhex("6a92ef406bad2f0359baad994171ea6d")
SALT: Final = b"xhdiwjnchekd4d512chdjx5d8e4c394D2D7S"
ZERO_IV: Final = bytes(16)

# security.py: the 8370 message types.
HANDSHAKE_REQUEST: Final = 0x0
HANDSHAKE_RESPONSE: Final = 0x1
ENCRYPTED_RESPONSE: Final = 0x3
ENCRYPTED_REQUEST: Final = 0x6
TOKEN_LENGTH: Final = 64
KEY_LENGTH: Final = 32

# device.py, parse_message: V2 packets of these types carry no appliance message.
HEARTBEAT_TYPES: Final = (0x1001, 0x0001)
V2_HEADER_LENGTH: Final = 40
V2_SIGN_LENGTH: Final = 16

# message.py, MessageType.
MESSAGE_SET: Final = 0x02
MESSAGE_QUERY: Final = 0x03
MESSAGE_NOTIFY1: Final = 0x04
MESSAGE_NOTIFY2: Final = 0x05
MESSAGE_QUERY_APPLIANCE: Final = 0xA0
DEVICE_TYPE_AC: Final = 0xAC
AA_HEADER_LENGTH: Final = 10

# discover.py: the ports a client sends its discovery message to. 6445 is the one a version 2 or 3
# unit answers on; the client does not let either be changed.
DISCOVERY_PORT: Final = 6445


class ProtocolError(ValueError):
    """A message the unit cannot read."""


# --- primitives ----------------------------------------------------------------------------------


def _ecb(key: bytes) -> Cipher[modes.ECB]:
    # The fixed-key ECB layer is Midea's own; the simulator has to speak it.
    return Cipher(algorithms.AES(key), modes.ECB())  # noqa: S305


def _cbc(key: bytes) -> Cipher[modes.CBC]:
    return Cipher(algorithms.AES(key), modes.CBC(ZERO_IV))


def ecb_encrypt(data: bytes) -> bytes:
    """AES-128-ECB with the fixed key and PKCS#7 padding (``LocalSecurity.aes_encrypt``)."""
    padder = padding.PKCS7(128).padder()
    padded = padder.update(data) + padder.finalize()
    encryptor = _ecb(FIXED_KEY).encryptor()
    return encryptor.update(padded) + encryptor.finalize()


def ecb_decrypt(data: bytes) -> bytes:
    """The inverse of :func:`ecb_encrypt`; raises :class:`ProtocolError` on bad padding."""
    if not data or len(data) % 16:
        raise ProtocolError("ECB payload is not a whole number of blocks")
    decryptor = _ecb(FIXED_KEY).decryptor()
    padded = decryptor.update(data) + decryptor.finalize()
    unpadder = padding.PKCS7(128).unpadder()
    try:
        return unpadder.update(padded) + unpadder.finalize()
    except ValueError as error:
        raise ProtocolError("ECB payload has bad padding") from error


def cbc_encrypt(data: bytes, key: bytes) -> bytes:
    """AES-CBC, zero IV, no padding (``LocalSecurity.aes_cbc_encrypt``)."""
    encryptor = _cbc(key).encryptor()
    return encryptor.update(data) + encryptor.finalize()


def cbc_decrypt(data: bytes, key: bytes) -> bytes:
    """The inverse of :func:`cbc_encrypt`."""
    decryptor = _cbc(key).decryptor()
    return decryptor.update(data) + decryptor.finalize()


def sign_v2(packet: bytes) -> bytes:
    """The MD5 that ends a V2 packet (``LocalSecurity.encode32_data``)."""
    return hashlib.md5(packet + SALT, usedforsecurity=False).digest()


def crc8(data: bytes) -> int:
    """The CRC-8 that ends an air conditioner's message body (``crc8.py``: the Dallas/Maxim
    polynomial, reflected, initial value 0)."""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8C if crc & 1 else crc >> 1
    return crc


def checksum(data: bytes) -> int:
    """The last byte of an appliance message: the two's complement of the sum of ``data``."""
    return (~sum(data) + 1) & 0xFF


# --- appliance messages --------------------------------------------------------------------------


@dataclass(frozen=True)
class ApplianceMessage:
    """An ``AA`` message: who it is for, its type, its protocol version and its body."""

    message_type: int
    body: bytes
    protocol_version: int = 0
    device_type: int = DEVICE_TYPE_AC

    @property
    def body_type(self) -> int:
        """The first byte of the body."""
        return self.body[0] if self.body else 0

    def serialize(self) -> bytes:
        """``AA``, the header, the body and the checksum (``MessageRequest.serialize``)."""
        length = AA_HEADER_LENGTH + len(self.body)
        header = bytes(
            [
                0xAA,
                min(length, 0xFF),
                self.device_type,
                0x00,
                0x00,
                0x00,
                0x00,
                0x00,
                self.protocol_version,
                self.message_type,
            ]
        )
        stream = header + self.body
        return stream + bytes([checksum(stream[1:])])

    @classmethod
    def parse(cls, data: bytes) -> ApplianceMessage:
        """Read an ``AA`` message; the checksum is checked, as the unit would."""
        if len(data) < AA_HEADER_LENGTH + 2 or data[0] != 0xAA:
            raise ProtocolError("not an AA message")
        if checksum(data[1:-1]) != data[-1]:
            raise ProtocolError("AA message with a wrong checksum")
        return cls(
            message_type=data[9],
            body=bytes(data[AA_HEADER_LENGTH:-1]),
            protocol_version=data[8],
            device_type=data[2],
        )


def response_body(body_type: int, payload: bytes) -> bytes:
    """A response body: its type, the payload, and the CRC-8 of both, as the requests end."""
    body = bytes([body_type]) + payload
    return body + bytes([crc8(body)])


# --- V2 packets ----------------------------------------------------------------------------------


def _packet_time(now: float) -> bytes:
    """``PacketBuilder.packet_time``: the date and time as BCD-like pairs, least significant
    first."""
    digits = time.strftime("%Y%m%d%H%M%S", time.gmtime(now)) + f"{int(now % 1 * 100):02d}"
    return bytes(int(digits[i : i + 2]) for i in range(0, 16, 2))[::-1]


def build_v2(device_id: int, message: bytes, now: float, message_id: int = 0) -> bytes:
    """A V2 packet carrying ``message`` (``PacketBuilder.finalize`` with ``msg_type=1``)."""
    packet = bytearray(V2_HEADER_LENGTH)
    packet[0:2] = b"\x5a\x5a"
    packet[2:4] = b"\x01\x11"
    packet[6:8] = b"\x20\x00"
    packet[8:12] = message_id.to_bytes(4, "little")
    packet[12:20] = _packet_time(now)
    packet[20:28] = device_id.to_bytes(8, "little")
    packet.extend(ecb_encrypt(message))
    packet[4:6] = (len(packet) + V2_SIGN_LENGTH).to_bytes(2, "little")
    packet.extend(sign_v2(bytes(packet)))
    return bytes(packet)


def build_heartbeat_reply(device_id: int, now: float) -> bytes:
    """The answer to a heartbeat: a V2 packet of type ``0x1001`` with no message
    (``PacketBuilder.finalize`` with another ``msg_type``, which the client ignores)."""
    packet = bytearray(V2_HEADER_LENGTH)
    packet[0:2] = b"\x5a\x5a"
    packet[2:4] = b"\x01\x10"
    packet[6:8] = b"\x7b\x00"
    packet[12:20] = _packet_time(now)
    packet[20:28] = device_id.to_bytes(8, "little")
    packet.append(0x00)
    packet[4:6] = (len(packet) + V2_SIGN_LENGTH).to_bytes(2, "little")
    packet.extend(sign_v2(bytes(packet)))
    return bytes(packet)


@dataclass(frozen=True)
class V2Packet:
    """A V2 packet as the unit receives it."""

    packet_type: int
    device_id: int
    message: bytes | None
    """The decrypted appliance message; ``None`` for a heartbeat."""


def parse_v2(data: bytes) -> V2Packet:
    """Read a V2 packet the client sent."""
    if len(data) < V2_HEADER_LENGTH + V2_SIGN_LENGTH or data[0:2] != b"\x5a\x5a":
        raise ProtocolError("not a V2 packet")
    length = int.from_bytes(data[4:6], "little")
    if length != len(data):
        raise ProtocolError("V2 packet length does not match")
    packet_type = data[2] | data[3] << 8
    device_id = int.from_bytes(data[20:28], "little")
    if sign_v2(data[:-V2_SIGN_LENGTH]) != data[-V2_SIGN_LENGTH:]:
        raise ProtocolError("V2 packet with a wrong signature")
    if packet_type in HEARTBEAT_TYPES:
        return V2Packet(packet_type, device_id, None)
    return V2Packet(packet_type, device_id, ecb_decrypt(data[V2_HEADER_LENGTH:-V2_SIGN_LENGTH]))


# --- 8370 frames ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Frame8370:
    """One 8370 frame as received, with its payload decrypted."""

    message_type: int
    payload: bytes


class Session8370:
    """The unit's side of one TCP connection's 8370 layer: the counters and the session key."""

    def __init__(self) -> None:
        self.tcp_key: bytes | None = None
        self._count = 0
        self._buffer = b""

    def handshake_reply(self, key: bytes) -> bytes:
        """The answer to a valid token: 32 random bytes encrypted with ``key``, and their hash.

        The session key is those bytes XOR ``key`` (``LocalSecurity.tcp_key``).
        """
        plain = os.urandom(32)
        self.tcp_key = bytes(a ^ b for a, b in zip(plain, key, strict=True))
        self._count = 0
        return self.encode(
            cbc_encrypt(plain, key) + hashlib.sha256(plain).digest(), HANDSHAKE_RESPONSE
        )

    def handshake_error(self) -> bytes:
        """The answer to a token the unit does not know: ``ERROR`` (``LocalSecurity.tcp_key``)."""
        return self.encode(b"ERROR", HANDSHAKE_RESPONSE)

    def encode(self, data: bytes, message_type: int) -> bytes:
        """``LocalSecurity.encode_8370``, from the unit's side."""
        size, pad = len(data), 0
        encrypted = message_type in (ENCRYPTED_RESPONSE, ENCRYPTED_REQUEST)
        if encrypted and (size + 2) % 16:
            pad = 16 - ((size + 2) & 0xF)
            size += pad + 32
            data += os.urandom(pad)
        elif encrypted:
            size += 32
        header = b"\x83\x70" + size.to_bytes(2, "big") + bytes([0x20, pad << 4 | message_type])
        data = self._count.to_bytes(2, "big") + data
        self._count = (self._count + 1) % 0xFFFF
        if encrypted:
            if self.tcp_key is None:
                raise ProtocolError("no session key before the handshake")
            sign = hashlib.sha256(header + data).digest()
            data = cbc_encrypt(data, self.tcp_key) + sign
        return header + data

    def feed(self, data: bytes) -> list[Frame8370]:
        """Every complete frame in what has arrived so far, decrypted and checked."""
        self._buffer += data
        frames: list[Frame8370] = []
        while len(self._buffer) >= 6:
            header = self._buffer[:6]
            if header[0:2] != b"\x83\x70" or header[4] != 0x20:
                raise ProtocolError("not an 8370 frame")
            size = int.from_bytes(header[2:4], "big") + 8
            if len(self._buffer) < size:
                break
            body, self._buffer = self._buffer[6:size], self._buffer[size:]
            pad = header[5] >> 4
            message_type = header[5] & 0xF
            if message_type in (ENCRYPTED_RESPONSE, ENCRYPTED_REQUEST):
                if self.tcp_key is None:
                    raise ProtocolError("an encrypted frame before the handshake")
                sign, body = body[-32:], body[:-32]
                body = cbc_decrypt(body, self.tcp_key)
                if hashlib.sha256(header + body).digest() != sign:
                    raise ProtocolError("8370 frame with a wrong signature")
                if pad:
                    body = body[:-pad]
            frames.append(Frame8370(message_type, body[2:]))
        return frames


# --- discovery -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class DiscoveryInfo:
    """What a unit says about itself in its discovery reply."""

    device_id: int
    port: int
    serial_number: str
    """32 characters: manufacturer code, then ``model`` at positions 9 to 16."""
    ssid: str
    subtype: int
    mac: bytes
    address: bytes = bytes(4)

    @property
    def model(self) -> str:
        """The model code the client reads from the serial number (``reply[17:25]``)."""
        return self.serial_number[9:17]


def is_discovery_request(data: bytes) -> bool:
    """Whether ``data`` is the client's discovery message (``discover.py``, ``BROADCAST_MSG``):
    a 72-byte V2 packet of type ``0x1101``."""
    return len(data) == 72 and data[0:4] == b"\x5a\x5a\x01\x11"


def discovery_reply(info: DiscoveryInfo, now: float) -> bytes:
    """The unit's answer to a discovery message, as a version 3 unit sends it.

    The encrypted part, by its offsets in ``_parse_discover_response``: the IP address (0 to 3,
    not read), the TCP port (4 to 7, little-endian), the serial number (8 to 39), the length of
    the Wi-Fi name (40) and the name (from 41), then at 57 plus that length the subtype
    (two bytes, little-endian) and at 63 plus that length the MAC address.
    """
    if len(info.serial_number) != 32:
        raise ValueError("the serial number has 32 characters")
    ssid = info.ssid.encode("ascii")
    reply = bytearray(63 + len(ssid) + 6)
    reply[0:4] = info.address
    reply[4:8] = info.port.to_bytes(4, "little")
    reply[8:40] = info.serial_number.encode("ascii")
    reply[40] = len(ssid)
    reply[41 : 41 + len(ssid)] = ssid
    reply[57 + len(ssid) : 59 + len(ssid)] = info.subtype.to_bytes(2, "little")
    reply[63 + len(ssid) : 69 + len(ssid)] = info.mac
    packet = bytearray(V2_HEADER_LENGTH)
    packet[0:2] = b"\x5a\x5a"
    packet[2:4] = b"\x01\x11"
    packet[6:8] = b"\x20\x00"
    packet[12:20] = _packet_time(now)
    packet[20:28] = info.device_id.to_bytes(8, "little")
    packet.extend(ecb_encrypt(bytes(reply)))
    packet[4:6] = (len(packet) + V2_SIGN_LENGTH).to_bytes(2, "little")
    packet.extend(sign_v2(bytes(packet)))
    header = b"\x83\x70" + len(packet).to_bytes(2, "big") + b"\x20\x00\x00\x00"
    return header + bytes(packet) + bytes(16)
