"""A new device on the Wi-Fi asks whether a guest stays: rules G12 and G13 to G17 of work package
103, step 3 (concept section 5.19). It asks and decides nothing.

The devices are other people's, so what is kept is as little as can be: for each device asked
about, and for each still waiting to be asked about, a hash of its network address, keyed with a
random key made here, and a date. No name, no address and no time of its coming or going is kept,
and nothing says either in the log. The one moment in the state file is when the question it asked
is removed, rounded up to the next full hour. No tracker is enabled (G17).

:func:`new_client` reads Home Assistant's registries; :class:`NewDevices` is pure logic that takes
the time as an argument.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Any, Final

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .clock_step import ClockStep
from .guest_mode import TITLE, Outcome
from .leaving import BUTTON
from .texts import say
from .window_reminder import Message

# The notification's id below ``cave_heating_``, which is its tag too.
KEY: Final = "guest_question"
# G15: devices that join within this long are one question.
GATHER: Final = timedelta(minutes=10)
# G14: more than this many within ``GATHER`` are a new or reset router, and none counts.
MOST: Final = 5
# G14: how long after a router's integration was added its devices do not count.
ROUTER_SETTLES: Final = timedelta(hours=1)
# G15: the hours of the day in which it asks, and how long the question stands.
ASK_FROM: Final = 8
ASK_UNTIL: Final = 22
STANDS: Final = timedelta(hours=24)
# G16: how many devices are kept, and for how long.
KEPT_MOST: Final = 200
KEPT_FOR: Final = timedelta(days=365)
# The domains of a router's client, as "Device unavailable" reads them (section 6).
CLIENT_DOMAINS: Final = frozenset({"device_tracker", "switch", "button"})
_HEX: Final = re.compile(r"[0-9a-f]{64}")


def new_client(hass: HomeAssistant, entity_id: str, now: datetime) -> str | None:
    """G14: the network address of the client whose ``device_tracker`` ``entity_id`` was just
    created, or None when it does not count.

    A client is a device that no integration knows by an identifier of its own: a router's
    integration creates such a device for each client, while an app's tracker, a plug or a
    television that an integration drives has identifiers. A device with the same address that
    some other integration knows by identifiers does not count either.
    """
    entities = er.async_get(hass)
    entry = entities.async_get(entity_id)
    if entry is None or entry.domain != "device_tracker":
        return None
    if entry.device_id is None or entry.config_entry_id is None:
        return None
    router = hass.config_entries.async_get_entry(entry.config_entry_id)
    if router is None or now - router.created_at < ROUTER_SETTLES:
        return None
    devices = dr.async_get(hass)
    device = devices.async_get(entry.device_id)
    if not isinstance(device, dr.DeviceEntry):
        return None
    addresses = sorted(
        value for kind, value in device.connections if kind == dr.CONNECTION_NETWORK_MAC
    )
    if not addresses:
        return None
    # The device itself is among these, so one with identifiers of its own does not count.
    if any(
        other.identifiers
        for other in devices.async_get_devices(
            connections={(dr.CONNECTION_NETWORK_MAC, address) for address in addresses}
        )
    ):
        return None
    # Only enabled entities: ``fritz`` registers a client's link sensors, disabled, before its
    # tracker.
    if any(
        item.domain not in CLIENT_DOMAINS
        for item in er.async_entries_for_device(entities, entry.device_id)
    ):
        return None
    return addresses[0]


def _day(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _moment(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _next_hour(moment: datetime) -> datetime:
    whole = moment.replace(minute=0, second=0, microsecond=0)
    return whole if whole == moment else whole + timedelta(hours=1)


@dataclass
class NewDevices:
    """The devices asked about and those waiting, and the question; the state file keeps them."""

    zone: tzinfo
    recipients: tuple[str, ...] = ()
    #: The key of the hashes, made here.
    secret: str = field(default_factory=lambda: secrets.token_hex(32))
    #: G16: the devices asked about, hash to date.
    known: dict[str, date] = field(default_factory=dict)
    #: The devices not asked about yet, hash to when they came. Only the date is stored.
    waiting: dict[str, datetime] = field(default_factory=dict)
    #: G14: what came within ``GATHER``, in memory only.
    recent: dict[str, datetime] = field(default_factory=dict)
    asked_on: date | None = None
    #: Until when the question stands, and on whose phones.
    until: datetime | None = None
    sent_to: tuple[str, ...] = ()

    def _date(self, moment: datetime) -> date:
        return moment.astimezone(self.zone).date()

    def digest(self, address: str) -> str:
        """G16: the keyed hash of a network address."""
        return hmac.new(
            bytes.fromhex(self.secret), dr.format_mac(address).encode(), hashlib.sha256
        ).hexdigest()

    def seen(self, address: str, now: datetime) -> None:
        """G14: a new client. More than ``MOST`` within ``GATHER`` are a router's doing: none of
        them waits."""
        digest = self.digest(address)
        self.recent = {
            item: min(moment, now)
            for item, moment in self.recent.items()
            if now - min(moment, now) < GATHER
        }
        self.recent.setdefault(digest, now)
        if len(self.recent) > MOST:
            for item in self.recent:
                self.waiting.pop(item, None)
        elif (day := self.known.get(digest)) is None or self._date(now) - day >= KEPT_FOR:
            self.waiting.setdefault(digest, now)
            while len(self.waiting) > KEPT_MOST:
                del self.waiting[next(iter(self.waiting))]

    def _keep(self, digests: list[str], today: date) -> None:
        """G16: asked about, so never again."""
        for digest in digests:
            del self.waiting[digest]
            self.known[digest] = today
        while len(self.known) > KEPT_MOST:
            del self.known[min(self.known, key=self.known.__getitem__)]

    def withdraw(self) -> tuple[str, ...] | None:
        """The recipients of a question that stands, which is forgotten."""
        if self.until is None:
            return None
        sent_to, self.until, self.sent_to = self.sent_to, None, ()
        return sent_to

    def _expire(self, now: datetime) -> None:
        """What a clock set back left ahead counts as now; what is too old goes."""
        today = self._date(now)
        if self.asked_on is not None:
            self.asked_on = min(self.asked_on, today)
        if self.until is not None:
            self.until = min(self.until, _next_hour(now + STANDS))
        self.known = {
            digest: min(day, today) for digest, day in self.known.items() if today - day < KEPT_FOR
        }
        # A device that could not be asked about for as long as a question stands is let go.
        self.waiting = {
            digest: min(moment, now)
            for digest, moment in self.waiting.items()
            if now - moment < STANDS
        }

    def clock_stepped(self, step: ClockStep) -> None:
        """The clock was set back: no device waits and no question stands longer for it."""
        step.ends(self, "until")
        self.waiting = {digest: step.start(came) for digest, came in self.waiting.items()}
        self.recent = {digest: step.start(came) for digest, came in self.recent.items()}

    def step(self, now: datetime, guest_on: bool) -> Outcome:
        """One evaluation. ``guest_on``: guest mode is on, so nothing is asked."""
        self._expire(now)
        if guest_on:
            self.waiting.clear()
            return Outcome(self.withdraw())
        clear = self.withdraw() if self.until is not None and now >= self.until else None
        ready = [digest for digest, moment in self.waiting.items() if now - moment >= GATHER]
        if not ready:
            return Outcome(clear)
        today = self._date(now)
        if self.until is not None:  # G15: while a question is open, they are part of it
            self._keep(ready, today)
            return Outcome(clear)
        if self.asked_on == today or not ASK_FROM <= now.astimezone(self.zone).hour < ASK_UNTIL:
            return Outcome(clear)  # the next morning
        self._keep(ready, today)
        self.asked_on = today
        self.until, self.sent_to = _next_hour(now + STANDS), self.recipients
        message = Message(KEY, TITLE, say("guest_question"), buttons=(BUTTON,))
        return Outcome(None, message)  # the new one replaces the old by its tag

    def _may_ask(self, moment: datetime) -> datetime:
        """G15: ``moment``, or when it may be asked next."""
        local = moment.astimezone(self.zone)
        if self.asked_on != local.date() and ASK_FROM <= local.hour < ASK_UNTIL:
            return moment
        ahead = self.asked_on == local.date() or local.hour >= ASK_UNTIL
        day = local.date() + timedelta(days=1 if ahead else 0)
        return datetime.combine(day, time(ASK_FROM), self.zone)

    def next_deadline(self, now: datetime) -> datetime | None:
        """When something happens without new input."""
        moments = [] if self.until is None else [self.until]
        for came in self.waiting.values():
            at = came + GATHER
            moments.append(at if self.until is not None else self._may_ask(max(at, now)))
        return min((moment for moment in moments if moment > now), default=None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "secret": self.secret,
            "known": {digest: day.isoformat() for digest, day in self.known.items()},
            "waiting": {
                digest: self._date(moment).isoformat() for digest, moment in self.waiting.items()
            },
            "asked_on": None if self.asked_on is None else self.asked_on.isoformat(),
            "until": None if self.until is None else self.until.isoformat(),
            "sent_to": list(self.sent_to),
        }

    def restore(self, data: object, now: datetime) -> None:
        """What the state file kept; what cannot be read is left out. Without its key a hash says
        nothing, so no hash is taken over then. A device still waiting waits as if it came now,
        unless it is older than yesterday."""
        if not isinstance(data, Mapping):
            return
        secret = data.get("secret")
        if isinstance(secret, str) and _HEX.fullmatch(secret):
            self.secret = secret
            known, waiting = data.get("known"), data.get("waiting")
            if isinstance(known, Mapping):
                for digest, value in known.items():
                    if (day := _day(value)) is not None:
                        self.known[str(digest)] = day
            if isinstance(waiting, Mapping):
                yesterday = self._date(now) - timedelta(days=1)
                for digest, value in waiting.items():
                    if (day := _day(value)) is not None and day >= yesterday:
                        self.waiting[str(digest)] = now
        self.asked_on = _day(data.get("asked_on"))
        until, sent_to = _moment(data.get("until")), data.get("sent_to")
        if until is not None and isinstance(sent_to, list):
            self.until = until
            self.sent_to = tuple(item for item in sent_to if isinstance(item, str))
