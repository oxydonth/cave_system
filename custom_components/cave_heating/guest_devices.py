"""A new phone on the Wi-Fi asks whether a guest stays: rules G12 and G13 to G17 of work package
103, step 3 (concept section 5.19). It asks and decides nothing.

Whether a new client is a phone is read, when its tracker is created, from its names and its
network address (G14): :func:`says` and :func:`private`. A phone that shows up a second time, with
another address, is told by its name (:func:`_shows_again`).

The devices are other people's, so what is kept is as little as can be: for each phone asked
about, and for each still waiting to be asked about, a hash of its network address, keyed with a
random key made here, and a date. No name, no address and no time of its coming or going is kept,
and nothing says either in the log. The one moment in the state file is when the question it asked
is removed, rounded up to the next full hour. No tracker is enabled (G17).

The question names the phone. The name is looked up in the registry when the question is asked,
by the hash (:func:`names_by_hash`), and is whatever its owner chose: :func:`shown_name` makes it
plain text of one line.

:func:`new_client` reads Home Assistant's registries and states; :class:`NewDevices` is pure logic
that takes the time as an argument.
"""

from __future__ import annotations

import hashlib
import hmac
import itertools
import re
import secrets
import string
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Any, Final, NamedTuple

from homeassistant.const import STATE_HOME, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .clock_step import ClockStep
from .guest_mode import TITLE, Outcome
from .language import Said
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
# G13: how many names the question holds, and how long each may be.
NAMED_MOST: Final = 3
NAME_LENGTH: Final = 40

# G14: a word of a name that says "a phone".
PHONE_WORDS: Final = frozenset(
    {
        "android",
        "fairphone",
        "galaxy",
        "handy",
        "honor",
        "huawei",
        "iphone",
        "moto",
        "motorola",
        "nokia",
        "oneplus",
        "oppo",
        "phone",
        "pixel",
        "poco",
        "realme",
        "redmi",
        "smartphone",
        "xperia",
    }
)
# G14: makers whose name says "a phone" only with a model number after it.
NUMBERED: Final = frozenset({"mi", "xiaomi"})
# G14: a word that says "something else", which wins over a phone's: "Galaxy-Tab", "Android-TV".
OTHER_WORDS: Final = frozenset(
    {
        "alexa",
        "amazon",
        "babyphone",
        "book",
        "bridge",
        "brother",
        "buds",
        "cam",
        "camera",
        "canon",
        "chromebook",
        "chromecast",
        "console",
        "desktop",
        "doorbell",
        "drucker",
        "echo",
        "epson",
        "esp",
        "espressif",
        "fire",
        "fridge",
        "galaxybook",
        "hp",
        "hub",
        "imac",
        "ipad",
        "inverter",
        "ipcam",
        "kindle",
        "kyocera",
        "lexmark",
        "mac",
        "macmini",
        "matebook",
        "matepad",
        "mba",
        "mbp",
        "nas",
        "nintendo",
        "pad",
        "pc",
        "pixelbook",
        "playstation",
        "plug",
        "printer",
        "quest",
        "raspberrypi",
        "repeater",
        "ricoh",
        "ring",
        "router",
        "server",
        "sonos",
        "steckdose",
        "surface",
        "tab",
        "tablet",
        "tasmota",
        "thinkpad",
        "vacuum",
        "watch",
        "webcam",
        "xbox",
        "xerox",
    }
)
# The beginning of a word that says "something else", where names run on: "MacBookAir",
# "shellyplugsg3-...".
OTHER_STARTS: Final = ("macbook", "shelly")
# Its end: "Arbeitslaptop", "AppleTV". No phone's word ends so.
OTHER_ENDS: Final = ("fernseher", "kamera", "laptop", "notebook", "tv")
# Makers that, alone or beside a phone's word, leave a name as common as the word itself.
MAKERS: Final = frozenset({"apple", "google", "samsung", "xiaomi"})
_WORD: Final = re.compile(r"[^\W\d_]+|\d+")
# Samsung's model numbers, as in "SM-A546B": the letter after "SM-" says what it is.
# The mark between is needed: "SMA3012345678" is a solar inverter.
_SAMSUNG: Final = re.compile(r"(?<![^\W_])sm[-_ ]([a-z])\d{3}")
SAMSUNG_PHONES: Final = frozenset("afgmns")
# Tablets (P, T, X) and watches (L, R).
SAMSUNG_OTHERS: Final = frozenset("lprtx")
# A router's own name for a client that gave none: "PC-" and its address.
_PLACEHOLDER: Final = re.compile(r"pc-[0-9a-f.:-]{6,}")
# Names that tell a reader nothing: a UUID, or a hash, also behind "android-".
_CODE: Final = re.compile(r"[0-9a-f]{8}(-?[0-9a-f]{4}){3}-?[0-9a-f]{12}|(android-)?[0-9a-f]{16,}")
# A network or IP address anywhere in a name, which is never repeated.
_ADDRESS: Final = re.compile(
    # A network address: in pairs, or with dots in fours.
    r"(?<![0-9a-f])[0-9a-f]{2}([:_-]?[0-9a-f]{2}){5}(?![0-9a-f])"
    r"|(?<![0-9a-f])[0-9a-f]{4}(\.[0-9a-f]{4}){2}(?![0-9a-f])"
    # IPv4.
    r"|\d{1,3}([.-]\d{1,3}){3}"
    # IPv6: in full, or shortened with "::" beside at least one group.
    r"|(?<![a-z0-9])([0-9a-f]{1,4}:){7}[0-9a-f]{1,4}(?![a-z0-9])"
    r"|(?<![a-z0-9])([0-9a-f]{1,4}::([0-9a-f]{1,4})?|::[0-9a-f]{1,4})(?![a-z0-9])"
)
# What could begin an HTML entity, which the phone app of Android reads.
_ENTITY: Final = re.compile(r"(?<!&)&+(?=#|[^\W\d_])")


def _words(name: str) -> list[str]:
    """The runs of letters and of digits: "OnePlus12" is "oneplus" and "12"."""
    return _WORD.findall(name.casefold())


def says(name: str) -> bool | None:
    """G14: True when ``name`` says it is a phone, False when it says it is something else, None
    when it says neither. Whole words only: "Camilla" is no "cam"."""
    lower = name.casefold()
    if _PLACEHOLDER.fullmatch(lower):
        return None
    words = _words(lower)
    models = set(_SAMSUNG.findall(lower))
    if models & SAMSUNG_OTHERS or any(
        word in OTHER_WORDS or word.startswith(OTHER_STARTS) or word.endswith(OTHER_ENDS)
        for word in words
    ):
        return False
    numbered = any(
        word in NUMBERED and after.isdigit() for word, after in itertools.pairwise(words)
    )
    if numbered or models & SAMSUNG_PHONES or PHONE_WORDS.intersection(words):
        return True
    return None


def private(address: str) -> bool:
    """G14: whether the address is one the device chose itself (locally administered), as phones
    do by default."""
    return bool(int(dr.format_mac(address)[:2], 16) & 0x02)


def is_phone(names: Iterable[str], address: str) -> bool:
    """G14: what the names say, and where they say nothing the address."""
    said = {says(name) for name in names}
    if False in said:
        return False
    return True in said or private(address)


def shown_name(name: str) -> str | None:
    """G13: a name as the question repeats it, or None when it tells nothing. Its owner chose it:
    one line, no control, format or direction characters, no angle brackets and no "&" that could
    begin an entity (the phone app of Android reads HTML), at most ``NAME_LENGTH`` characters."""
    text = "".join(
        char
        for char in " ".join(name.split())
        if unicodedata.category(char)[0] != "C" and char not in "<>"
    )
    text = _ENTITY.sub("", " ".join(text.split()))
    lower = text.casefold()
    if not text or _PLACEHOLDER.fullmatch(lower) or _CODE.fullmatch(lower):
        return None
    if _ADDRESS.search(lower):
        return None
    if len(text) > NAME_LENGTH:
        text = text[: NAME_LENGTH - 1].rstrip() + "\u2026"
    return text


def markdown_name(name: str) -> str:
    """``name`` where Markdown is read: every punctuation mark escaped, so that no formatting,
    link or address works."""
    return "".join(f"\\{char}" if char in string.punctuation else char for char in name)


def _generic(name: str) -> bool:
    """A name that many phones share: nothing but a phone's word or a maker's."""
    words = _words(name)
    return bool(words) and all(word in PHONE_WORDS or word in MAKERS for word in words)


def _names(device: dr.DeviceEntry) -> dict[str, str]:
    """The registry's names of a device, the router's or the app's and the owner's, by what is
    compared: without case, spaces and marks. A router's placeholder tells no device from
    another."""
    return {
        "".join(_words(name)): name
        for name in (device.name, device.name_by_user)
        if name and _words(name) and not _PLACEHOLDER.fullmatch(name.casefold())
    }


def _addresses(device: dr.DeviceEntry) -> list[str]:
    return sorted(value for kind, value in device.connections if kind == dr.CONNECTION_NETWORK_MAC)


def _others(hass: HomeAssistant) -> Iterable[tuple[dr.DeviceEntry, er.RegistryEntry]]:
    """Every tracker of a router's client, enabled or not, and of a phone with the app."""
    devices = dr.async_get(hass)
    for entry in er.async_get(hass).entities.values():
        if entry.domain != "device_tracker" or entry.device_id is None:
            continue
        device = devices.async_get(entry.device_id)
        if not isinstance(device, dr.DeviceEntry):
            continue
        app = any(domain == "mobile_app" for domain, _ in device.identifiers)
        if app or (not device.identifiers and _addresses(device)):
            yield device, entry


def _shows_again(hass: HomeAssistant, device: dr.DeviceEntry) -> bool:
    """G14: whether ``device`` is a phone that is known already, as when it took another address.
    A name of its own says so; one that many phones share only when the other of that name is
    away now. A tracker that is disabled or unavailable says nothing. So does the address itself,
    listed before by another router's integration: that integration's device has its tracker. Of
    two that list a new phone at the same moment the first finds no tracker yet, so it asks."""
    names = _names(device)
    own = set(_addresses(device))
    for other, entry in _others(hass):
        if other.id == device.id:
            continue
        if own.intersection(_addresses(other)):
            return True
        for key in names.keys() & _names(other).keys():
            if not _generic(names[key]):
                return True
            state = None if entry.disabled_by else hass.states.get(entry.entity_id)
            if state is not None and state.state not in (
                STATE_HOME,
                STATE_UNAVAILABLE,
                STATE_UNKNOWN,
            ):
                return True
    return False


def names_by_hash(hass: HomeAssistant, digest: Callable[[str], str]) -> dict[str, str]:
    """G13: the name to show of every router's client that has a telling one, the owner's before
    the router's, by the hash of its address."""
    found: dict[str, str] = {}
    for device in dr.async_get(hass).devices:
        if not isinstance(device, dr.DeviceEntry) or device.identifiers:
            continue
        if not (addresses := _addresses(device)):
            continue
        for name in (device.name_by_user, device.name):
            if name and (shown := shown_name(name)) is not None:
                found.setdefault(digest(addresses[0]), shown)
                break
    return found


def question(names: list[str], count: int) -> tuple[Said, Said | None]:
    """G13: the question about ``count`` phones, of which ``names`` have a telling name: as a
    phone shows it, and where Markdown is read if that differs."""
    if not names:
        return say("guest_question"), None

    def told(shown: list[str]) -> Said:
        if count == 1:
            return say("guest_question_one", name=shown[0])
        row: object = ", ".join(shown[:NAMED_MOST])
        if (more := count - len(shown[:NAMED_MOST])) > 0:
            row = say("guest_question_more", names=row, n=more)
        return say("guest_question_many", names=row)

    return told(names), told([markdown_name(name) for name in names])


class Client(NamedTuple):
    address: str
    #: G14: a phone, and not one that is known already.
    phone: bool


def new_client(hass: HomeAssistant, entity_id: str, now: datetime) -> Client | None:
    """G14: the client whose ``device_tracker`` ``entity_id`` was just created, or None when it
    is no router's client. Every client counts towards a router's reset; only a phone is asked
    about.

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
    addresses = _addresses(device)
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
    named = [name for name in (device.name, device.name_by_user) if name]
    phone = is_phone(named, addresses[0]) and not _shows_again(hass, device)
    return Client(addresses[0], phone)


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

    def seen(self, address: str, now: datetime, *, phone: bool = True) -> None:
        """G14: a new client. More than ``MOST`` within ``GATHER``, phones or not, are a router's
        doing: none of them waits. Of the others only a phone does."""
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
        elif phone and (
            (day := self.known.get(digest)) is None or self._date(now) - day >= KEPT_FOR
        ):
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

    def step(
        self,
        now: datetime,
        guest_on: bool,
        names: Callable[[], Mapping[str, str]] = dict,
    ) -> Outcome:
        """One evaluation. ``guest_on``: guest mode is on, so nothing is asked. ``names``: the
        phones' names by their hashes, read only when the question is asked."""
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
        asked = list(self.waiting)  # G15: those that came just now are part of it
        found = names()
        text, markdown = question([found[item] for item in asked if item in found], len(asked))
        self._keep(asked, today)
        self.asked_on = today
        self.until, self.sent_to = _next_hour(now + STANDS), self.recipients
        message = Message(KEY, TITLE, text, buttons=(BUTTON,), markdown=markdown)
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
