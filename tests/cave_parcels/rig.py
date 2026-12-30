"""A home with the parcels and Home Assistant's own IMAP actions, the server alone made up.

``imap.fetch`` and ``imap.fetch_part`` are the pinned integration's, its parser of messages
included; only the connection is a stand-in that answers ``FETCH`` with the bytes of a folder of
invented messages. The entry's sensor is a state the test writes, as the search ``ALL`` gives it.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from aioimaplib import Response
from homeassistant.components.imap.services import async_setup_services
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry

from . import messages as m

SENSOR = "sensor.parcel_mailbox"
PARCELS = "sensor.cave_parcels"


def raw(mail: m.Mail, *, html: str | None = None, sent: datetime | None = None) -> bytes:
    """A message as the server holds it; with ``html`` a second part of that."""
    message = EmailMessage()
    message["From"] = f"Carrier <{mail.sender}>"
    message["Subject"] = mail.subject
    message["Date"] = format_datetime(sent or mail.sent)
    message.set_content(mail.text)
    if html is not None:
        message.add_alternative(html, subtype="html")
    return bytes(message)


class Server:
    """The mailbox's folder, and what goes wrong with it."""

    def __init__(self) -> None:
        self.folder: list[bytes] = []
        self.down = False
        self.refused: set[int] = set()  # the server's NO
        self.silent: set[int] = set()  # no answer at all
        self.gate: asyncio.Event | None = None  # fetches wait here
        self.at_once = 0
        self.most_at_once = 0
        self.fetching = asyncio.Event()
        self.commands: list[tuple[str, str]] = []

    async def fetch(self, uid: str, parts: str) -> Response:
        self.commands.append((uid, parts))
        self.at_once += 1
        self.fetching.set()
        self.most_at_once = max(self.most_at_once, self.at_once)
        try:
            if int(uid) in self.silent:
                await asyncio.Event().wait()
            if self.gate is not None:
                await self.gate.wait()
            await asyncio.sleep(0)
        finally:
            self.at_once -= 1
        if int(uid) in self.refused:
            return Response("NO", [b"refused"])
        line = self.folder[int(uid) - 1]
        return Response("OK", [f"{uid} FETCH".encode(), bytearray(line), b")"])

    async def close(self) -> None:
        pass

    @property
    def protocol(self) -> Any:
        class Transport:
            def close(self) -> None:
                pass

        class Protocol:
            transport = Transport()

        return Protocol()


@contextmanager
def server() -> Iterator[Server]:
    mailbox = Server()

    async def connect(data: Any) -> Server:
        if mailbox.down:
            raise OSError("no route")
        return mailbox

    with patch("homeassistant.components.imap.services.connect_to_server", connect):
        yield mailbox


def write_applied(hass: HomeAssistant, text: str | None) -> None:
    path = Path(hass.config.path("cave", ".applied", "parcels.yaml"))
    path.parent.mkdir(parents=True, exist_ok=True)
    if text is None:
        path.unlink(missing_ok=True)
    else:
        path.write_text(text, encoding="utf-8")


CONFIG = f"version: 1\nmailbox: {SENSOR}\n"


class Home:
    """Home Assistant with an IMAP entry and the parcels."""

    def __init__(self, hass: HomeAssistant, mailbox: Server) -> None:
        self.hass = hass
        self.server = mailbox
        self.entry = MockConfigEntry(
            domain="imap",
            data={"search": "ALL", "enable_push": False},
            state=ConfigEntryState.LOADED,
        )
        self.calls: list[tuple[str, str]] = []

    async def start(self, *, config: str | None = CONFIG, count: bool = True) -> None:
        await self.hass.config.async_set_time_zone("Europe/Berlin")
        self.entry.add_to_hass(self.hass)
        # The coordinator the integration keeps at a loaded entry: its actions refuse once it has
        # counted three refused logins.
        self.entry.runtime_data = SimpleNamespace(auth_errors=0)
        er.async_get(self.hass).async_get_or_create(
            "sensor",
            "imap",
            self.entry.entry_id,
            config_entry=self.entry,
            suggested_object_id="parcel_mailbox",
        )
        async_setup_services(self.hass)
        if count:
            self.set_count()
        write_applied(self.hass, config)
        assert await async_setup_component(self.hass, "cave_parcels", {"cave_parcels": {}})
        await self.settle()

    def set_count(self, state: str | None = None) -> None:
        self.hass.states.async_set(SENSOR, state or str(len(self.server.folder)))

    async def settle(self) -> None:
        await self.hass.async_block_till_done(wait_background_tasks=True)

    async def arrive(self, *messages: bytes) -> None:
        """Messages reach the folder, and the integration announces the newest one only."""
        self.server.folder += messages
        self.set_count()
        self.hass.bus.async_fire(
            "imap_content", {"entry_id": self.entry.entry_id, "uid": str(len(self.server.folder))}
        )
        await self.settle()

    @property
    def state(self) -> str:
        state = self.hass.states.get(PARCELS)
        assert state is not None
        return state.state

    @property
    def attributes(self) -> dict[str, Any]:
        state = self.hass.states.get(PARCELS)
        assert state is not None
        return dict(state.attributes)

    def listed(self) -> list[tuple[str, str]]:
        return [(line["carrier"], line["status"]) for line in self.attributes["parcels"]]

    async def reload(self) -> None:
        await self.hass.services.async_call("cave_parcels", "reload", blocking=True)
        await self.settle()

    def noon(self) -> datetime:
        return dt_util.as_utc(m.SENT)
