"""Google's push service for Ring's messages, played at the library's connection (work package 115).

``ring-doorbell`` receives a movement through ``firebase-messaging``: it registers with Google over
HTTP, then holds a TLS connection to ``mtalk.google.com:5228``. Two methods of that client are
played: the registration (``checkin_or_register``) and the opening of the connection
(``_open_connection``), whose other end is ``Google`` here, in memory. Everything above them is the
installed code: the login, the frames and their protobuf, the heartbeats, the reconnection, the
decryption of a message and what ``ring-doorbell`` reads out of it.

Not played, so not tested: Google itself, its registration's requests, and whether Ring sends what
``movement`` makes up.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
from datetime import datetime
from typing import Any, Final

import http_ece
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from firebase_messaging import FcmPushClient, FcmRegisterConfig
from firebase_messaging.fcmpushclient import MCS_MESSAGE_TAG
from firebase_messaging.fcmregister import FcmRegister
from firebase_messaging.proto.mcs_pb2 import (
    DataMessageStanza,
    HeartbeatAck,
    HeartbeatPing,
    IqStanza,
    LoginRequest,
    LoginResponse,
    SelectiveAck,
)
from google.protobuf.message import Message
from ring_doorbell.listen.fcmclient import RingFcmPushClient

from tests.ring.cloud import CAMERA_ID
from tests.ring.names import CAMERA_NAME

APP_ID: Final = "wp:receiver.push.com#invented"
TOKEN: Final = "invented-push-token"
#: The categories of a push, as the library names them; the last is made up: one it does not know.
MOTION: Final = "com.ring.pn.live-event.motion"
DING: Final = "com.ring.pn.live-event.ding"
LIVE_VIEW: Final = "com.ring.pn.live-event.on-demand"


class _Line:
    """The client's end of the connection: what it writes goes to ``Google``."""

    def __init__(self, google: Google) -> None:
        self._google = google
        self.reader = asyncio.StreamReader()
        self._buffer = bytearray()
        self._versions = [True, True]  # the first frame of each side carries the version
        self.closed = False

    def write(self, data: bytes) -> None:
        self._buffer += data
        while (frame := self._frame()) is not None:
            self._google.got(self, frame)

    async def drain(self) -> None:
        """Nothing is held back."""

    def close(self) -> None:
        self.closed = True
        self.reader.feed_eof()

    async def wait_closed(self) -> None:
        """Closed at once."""

    def feed(self, message: Message) -> None:
        self.reader.feed_data(FcmPushClient._make_packet(message, self._versions[1]))
        self._versions[1] = False

    def _frame(self) -> Message | None:
        """The next whole frame the client wrote."""
        at = 1 if self._versions[0] else 0
        size = shift = 0
        end = at + 1
        while True:
            if end >= len(self._buffer):
                return None
            byte = self._buffer[end]
            size |= (byte & 0x7F) << shift
            shift += 7
            end += 1
            if not byte & 0x80:
                break
        if len(self._buffer) < end + size:
            return None
        tags: dict[int, Any] = {tag: kind for kind, tag in MCS_MESSAGE_TAG.items()}
        message: Message = tags[self._buffer[at]]()
        message.ParseFromString(bytes(self._buffer[end : end + size]))
        del self._buffer[: end + size]
        self._versions[0] = False
        return message


class Google:
    """The other end of the connection."""

    def __init__(self) -> None:
        keys = FcmRegister(FcmRegisterConfig("p", "a", "k", "s")).generate_keys()
        self.credentials: dict[str, Any] = {
            "keys": keys,
            "gcm": {
                "token": "invented",
                "app_id": APP_ID,
                "android_id": "4611686018427387904",
                "security_token": "4611686018427387905",
            },
            "fcm": {"registration": {"token": TOKEN}},
        }
        self.reachable = True
        #: Whether Google lets the client register at all, and what the client raises if not:
        #: this when Google does not answer, or an error of the connection as it is.
        self.registers = True
        self.refusal: Exception = RuntimeError("Unable to register and check in to gcm")
        #: Connections being opened: ``rig.settle`` waits for them.
        self.connecting = 0
        self.logins = 0
        self.lines: list[_Line] = []
        self.acknowledged: list[str] = []
        self._sent = 0

    # ---- The two played methods -----------------------------------------------------------------

    def receiver(self) -> type[RingFcmPushClient]:
        """The library's client whose registration and connection end here."""
        google = self

        class Receiver(RingFcmPushClient):
            async def checkin_or_register(self) -> str:
                if not google.registers:
                    raise google.refusal
                self.credentials = google.credentials
                if self.credentials_updated_callback:
                    self.credentials_updated_callback(self.credentials)
                return TOKEN

            async def _connect(self) -> bool:
                google.connecting += 1
                try:
                    return await super()._connect()
                finally:
                    google.connecting -= 1

            @staticmethod
            async def _open_connection(
                host: str, port: int, ssl_context: Any
            ) -> tuple[asyncio.StreamReader, Any]:
                assert (host, port) == ("mtalk.google.com", 5228)
                if not google.reachable:
                    raise OSError("no internet")
                line = _Line(google)
                google.lines.append(line)
                return line.reader, line

        return Receiver

    def got(self, line: _Line, message: Message) -> None:
        if isinstance(message, LoginRequest):
            assert message.resource == self.credentials["gcm"]["android_id"]
            self.logins += 1
            line.feed(LoginResponse(id="invented"))
        elif isinstance(message, HeartbeatPing):
            line.feed(HeartbeatAck())
        elif isinstance(message, IqStanza):
            found = SelectiveAck()
            found.ParseFromString(message.extension.data)
            self.acknowledged.extend(found.id)

    # ---- What a test does -----------------------------------------------------------------------

    @property
    def line(self) -> _Line:
        return self.lines[-1]

    def push(self, data: dict[str, Any]) -> str:
        """Send ``data`` as Google does: encrypted for the client's key. The id it has to
        acknowledge."""
        self._sent += 1
        identity = f"invented-push-{self._sent}"
        sender = ec.generate_private_key(ec.SECP256R1())
        point = sender.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        keys = self.credentials["keys"]
        salt = os.urandom(16)
        stanza = DataMessageStanza(category="com.ring", persistent_id=identity)
        setattr(stanza, "from", "invented")
        stanza.raw_data = http_ece.encrypt(
            json.dumps({"data": data}).encode(),
            salt=salt,
            private_key=sender,
            dh=_unpadded(keys["public"]),
            auth_secret=_unpadded(keys["secret"]),
            version="aesgcm",
        )
        # Unpadded and with a second parameter, as a sender with VAPID writes it: firebase-messaging
        # alone cannot read that, ring-doorbell's client can.
        for key, value in (
            ("crypto-key", f"dh={_text(point)}; p256ecdsa={_text(point)}"),
            ("encryption", f"salt={_text(salt)}"),
            ("subtype", APP_ID),
        ):
            stanza.app_data.add(key=key, value=value)
        self.line.feed(stanza)
        return identity


def _text(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _unpadded(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def message(category: str, at: datetime, identity: int, body: str = "") -> dict[str, Any]:
    """A push about the camera, in the form the library reads."""
    made = at.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    return {
        "android_config": json.dumps({"category": category, "body": body}),
        "data": json.dumps(
            {
                "device": {"id": CAMERA_ID, "kind": "stickup_cam_mini_v2", "name": CAMERA_NAME},
                "event": {
                    "ding": {
                        "id": str(identity),
                        "created_at": made,
                        "subtype": "motion" if category == MOTION else category.rsplit(".")[-1],
                        "detection_type": "human" if category == MOTION else None,
                    },
                    "eventito": {"type": "invented", "timestamp": int(at.timestamp() * 1000)},
                },
            }
        ),
    }


def older_message(at: datetime, identity: int) -> dict[str, Any]:
    """A movement in the older form of a push, which the library still reads."""
    return {
        "gcmData": json.dumps(
            {
                "action": "com.ring.push.HANDLE_NEW_motion",
                "subtype": "human",
                "ding": {
                    "id": identity,
                    "doorbot_id": CAMERA_ID,
                    "device_name": CAMERA_NAME,
                    "device_kind": "stickup_cam_mini_v2",
                    "created_at": at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                },
            }
        )
    }
