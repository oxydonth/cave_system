#!/usr/bin/env python3
"""First-run setup of Home Assistant: what ``cave bootstrap`` runs (concept sections 4.5 and 8).

It runs inside the Home Assistant container, on its Python, against the Home Assistant that is
running, and talks to it only through the HTTP and WebSocket APIs its frontend uses. The settings,
including the passwords, arrive as one JSON object on standard input, so they never appear in a
process listing; ``ops/cave_ops/commands/bootstrap.py`` builds it from ``.env``.

Every step first looks at what exists and changes only what is missing, so a second run changes
nothing and a run that was interrupted is completed by the next one:

1. Wait until Home Assistant answers.
2. Get a session: the stored script token if it is still the valid ``cave-scripts`` token of an
   administrator and onboarding is complete; otherwise create the owner (onboarding's first step)
   or log in as the owner with the password from ``.env``. A login session is revoked at the end.
3. Set the time zone, metric units, country and currency, once: only while Home Assistant has no
   country yet, which is how it looks before anyone has set it up. Later changes in the UI stay.
4. Finish the onboarding steps that are still open, so that the web UI opens normally.
5. The script token: keep a valid one; otherwise delete any ``cave-scripts`` token left in Home
   Assistant (its file was lost) and create a new one. The file is ``/config/.cave/token``, mode
   0600, owned by the owner of its directory, which ``cave init`` created as the user who runs
   ``./cave``; so that user, and only that user, can read it on the host.
6. MQTT through its config flow, answering a menu where a flow opens with one. An MQTT entry whose
   broker login differs from ``.env`` is reconfigured.
7. A schedule helper with a default timetable for every room of the applied ``heating.yaml`` that
   names one, with exactly the entity ID the room names. Then what only the demo asks for: the
   ``input_boolean`` that stands in for presence, and the simulated Shellies (the garage door's
   and the lamps' plugs) through the Shelly integration's config flow, one entry each (setting
   ``shelly``; a real home's Shellies are added by their owner in the UI), and the simulated
   PortaSplit through the Midea integration's manual
   config flow (setting ``midea``; a real home's unit is added by its owner in the UI). Last, the
   demo's Local to-do list and calendar (settings ``local_todo``, ``local_calendar``) and its
   template helpers, which stand in for a camera and a TV (setting ``templates``), each through
   its integration's config flow.
8. Met.no from ``CAVE_WEATHER_LOCATION`` (setting ``weather``, rounded; concept section 5.7): its
   own entry, titled ``cave_system Met.no``, through the integration's config flow, and its entity
   named ``weather.cave_outdoor``. A new location replaces the entry; without the setting, its own
   entry is removed. Entries with another title were added by hand: reported, never touched.
   Nothing here stops the run except an error of Home Assistant's API: the heating does not need
   the weather.
9. With FRITZ!Box credentials: FRITZ!SmartHome, then FRITZ!Box Tools, through their config flows.
   They come last, so that a box that refuses costs none of the steps above, and a failure of one
   does not keep the other from being tried. An entry that exists is looked at on every run: one
   that is not loaded is waited for as a new one is. No entry is ever removed, because the owner
   may have made it.

Secrets are never printed: every line goes through ``Output``, which masks them, and errors from
requests that carried a secret never include the response body.

The exit status tells ``cave bootstrap`` (``ops/cave_ops/commands/bootstrap.py``, which sees only
the status, not these lines) how the run ended:

* 0: everything is set up.
* 1: a step failed; the steps after it were not done. The last line says which and why.
* 2: the settings on standard input could not be read.
* 3 to 7, and 9: everything is set up except presence from the FRITZ!Box: FRITZ!Box Tools is not,
  for the reason ``PRESENCE_MISSING`` gives for the status. Heating does not need it, so
  ``cave bootstrap`` says why in its own last line and exits 0.
* 8: everything is set up except FRITZ!SmartHome, which the FRITZ! thermostats need: an error.
  FRITZ!Box Tools may be missing too; the lines before say so.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import math
import os
import socket
import sys
import tempfile
import threading
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, TextIO
from urllib.parse import urlsplit

import aiohttp
import yaml

TOKEN_NAME = "cave-scripts"  # noqa: S105 - the token's name (concept section 4.5), not a secret
TOKEN_LIFESPAN_DAYS = 3650
LONG_LIVED = "long_lived_access_token"
ONBOARDING_STEPS = ("user", "core_config", "analytics", "integration")
# The language of the default areas that onboarding creates; Home Assistant's own default.
ONBOARDING_LANGUAGE = "en"
# What onboarding's core_config step sets up by itself, besides `met` (which declines without a
# home location): radio_browser and google_translate reach the internet when used.
ONBOARDING_INTEGRATIONS = ("radio_browser", "google_translate", "shopping_list")
# The example areas that onboarding's user step creates (components/onboarding/const.py,
# DEFAULT_AREAS): area ID, then the name in ONBOARDING_LANGUAGE (the onboarding component's
# strings.json) and the icon. The heating places each room in an area named like the room, so
# these would stand beside the rooms' areas.
ONBOARDING_AREAS = {
    "living_room": ("Living Room", "mdi:sofa"),
    "kitchen": ("Kitchen", "mdi:stove"),
    "bedroom": ("Bedroom", "mdi:bed"),
}
# Home Assistant's own settings that configuration.yaml leaves to the UI (concept section 4.2).
UNIT_SYSTEM = "metric"
COUNTRY = "DE"
CURRENCY = "EUR"

# The default timetable of a room's schedule helper: on means comfort, off means eco.
WORKDAY = [{"from": "06:00:00", "to": "08:00:00"}, {"from": "17:00:00", "to": "22:00:00"}]
WEEKEND = [{"from": "08:00:00", "to": "22:00:00"}]
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
DEFAULT_WEEK: dict[str, list[dict[str, str]]] = {
    day: WORKDAY if day not in ("saturday", "sunday") else WEEKEND for day in DAYS
}
SCHEDULE_ICON = "mdi:calendar-clock"
SWITCH_ICON = "mdi:home-account"

POLL_INTERVAL = 2.0  # seconds between two looks at a condition that is being waited for
REQUEST_TIMEOUT = 60.0  # seconds for one request; a config flow may contact a device
# Seconds for one step of a FRITZ! config flow, which contacts the box: FRITZ!Box Tools' flow
# waits up to 60 s for an address that drops packets (fritz/config_flow.py, fritz_tools_init,
# FritzConnection(timeout=60.0)), and its first call that needs the login comes after that.
FLOW_STEP_TIMEOUT = 150.0
# Seconds that all name resolution of one run may take together (the discoveries' addresses and
# CAVE_FRITZ_HOST). A name not resolved by then counts as one that does not resolve.
RESOLVE_BUDGET = 10.0
# The sources of a config flow that Home Assistant started by itself for a device it found.
DISCOVERY_SOURCES = ("ssdp", "zeroconf", "dhcp", "discovery")
ENTRY_TIMEOUT = 90.0  # seconds for a config entry to be loaded, a new one or one that exists

# The exit statuses (see the module's docstring). `cave bootstrap` has the same table of reasons
# (ops/cave_ops/commands/bootstrap.py); tests/bootstrap keeps the two equal.
EXIT_DONE = 0
EXIT_FAILED = 1
EXIT_SETTINGS = 2
PRESENCE_UNREACHABLE = 3
PRESENCE_REFUSED = 4
PRESENCE_UPNP = 5
PRESENCE_FLOW = 6
PRESENCE_NOT_LOADED = 7
EXIT_SMARTHOME = 8
PRESENCE_IGNORED = 9
PRESENCE_MISSING: dict[int, str] = {
    PRESENCE_UNREACHABLE: "Home Assistant cannot reach the FRITZ!Box's TR-064 interface "
    "(access for apps switched off in the box, or not the box's address)",
    PRESENCE_REFUSED: "the FRITZ!Box refused the user CAVE_FRITZ_USER for FRITZ!Box Tools "
    "(its password, or a missing permission FRITZ!Box Settings)",
    PRESENCE_UPNP: "the FRITZ!Box does not transmit status information over UPnP",
    PRESENCE_FLOW: "its setup in Home Assistant ended in a way the bootstrap does not know",
    PRESENCE_NOT_LOADED: "its entry exists, but Home Assistant does not load it",
    PRESENCE_IGNORED: "the FRITZ!Box that Home Assistant discovered is ignored there",
}
# What ensure_entry returns as the reason for an integration whose discovery was ignored.
IGNORED = "ignored"
IGNORED_PROBLEM = (
    "Home Assistant discovered the FRITZ!Box and someone chose to ignore it, which leaves an "
    "entry without an integration; the bootstrap does not override that. Under Settings, "
    "Devices & services, show the ignored integrations (the page's filter) and stop ignoring "
    "this one, then run ./cave bootstrap again"
)
# What FRITZ!SmartHome's config flow reports, in the owner's words.
SMARTHOME_CAUSES: dict[str, str] = {
    "invalid_auth": "the FRITZ!Box refused the user CAVE_FRITZ_USER or its password",
    "not_supported": "the FRITZ!Box let the user in, but not to its Smart Home devices",
    "no_devices_found": "Home Assistant cannot reach the FRITZ!Box at CAVE_FRITZ_HOST",
    "timeout": "the FRITZ!Box at CAVE_FRITZ_HOST did not answer Home Assistant in time",
}
# Where the guide says what to change in the box.
FRITZ_GUIDE = 'docs/install.md, "The FRITZ!Box user"'

# Met.no (concept section 5.7): the entry the bootstrap makes is the one with this title, and its
# weather entity gets this ID.
MET = "met"
MET_TITLE = "cave_system Met.no"
WEATHER_ENTITY = "weather.cave_outdoor"
WEATHER_GUIDE = 'docs/install.md, "The weather location"'
# The elevations the setting may have, in metres: from below the lowest land (the shore of the
# Dead Sea, about 430 m below sea level) to above the highest mountain (Mount Everest, 8849 m).
# `cave bootstrap` checks the same range (ops/cave_ops/commands/bootstrap.py; tests/bootstrap
# keeps the two equal).
ELEVATION_MIN = -500
ELEVATION_MAX = 9000


class BootstrapError(Exception):
    """A failure the owner can act on. The message never contains a secret."""


# ------------------------------------------------------------------------------------ settings
@dataclass(frozen=True)
class Login:
    username: str
    password: str


@dataclass(frozen=True)
class ShellyDevice:
    """A Shelly to set up with Home Assistant's Shelly integration: only the demo's simulated
    ones (the garage door's Shelly 1 Gen4 and the lamps' plugs).

    A real home's Shellies are added by their owner in Home Assistant's UI; ``.env`` has no
    setting for them, and ``cave bootstrap`` never passes one.
    """

    host: str
    port: int = 80
    password: str | None = None


@dataclass(frozen=True)
class TemplateHelper:
    """One helper of the Template integration: its kind (the flow's menu choice) and the answers
    to its form, among them ``name``, which is also its entry's title."""

    type: str
    options: Mapping[str, Any]

    @property
    def name(self) -> str:
        return str(self.options["name"])


def _template_setting(raw: Any) -> tuple[TemplateHelper, ...]:
    if not isinstance(raw, list) or not all(
        isinstance(item, dict)
        and isinstance(item.get("type"), str)
        and isinstance(item.get("options"), dict)
        and isinstance(item["options"].get("name"), str)
        and item["options"]["name"]
        for item in raw
    ):
        raise BootstrapError("setting 'templates' must list objects with 'type' and 'options.name'")
    return tuple(TemplateHelper(item["type"], dict(item["options"])) for item in raw)


@dataclass(frozen=True)
class MideaUnit:
    """A Midea air conditioner to set up with Home Assistant's Midea integration by hand: only the
    demo's simulated PortaSplit.

    The manual step of the integration's config flow takes exactly these: the appliance ID, the
    address and port, the protocol (3), the model and subtype, and the token and key, which are
    secrets. A real home's unit is added by its owner in Home Assistant's UI; ``.env`` has no
    setting for it, and ``cave bootstrap`` never passes one.
    """

    device_id: int
    host: str
    token: str
    key: str
    port: int = 6444
    model: str = "Unknown"
    subtype: int = 0


def _shelly_setting(raw: Any) -> tuple[ShellyDevice, ...]:
    """The setting ``shelly``: one object with ``host`` and optionally ``port`` and ``password``,
    or a list of such objects (the demo's garage door and its lamps)."""
    items = raw if isinstance(raw, list) else [raw]

    def valid(item: Any) -> bool:
        port = item.get("port", 80) if isinstance(item, dict) else None
        return (
            isinstance(item, dict)
            and isinstance(item.get("host"), str)
            and bool(item["host"])
            and isinstance(port, int)
            and not isinstance(port, bool)
            and 0 < port < 65536
            and (item.get("password") is None or isinstance(item["password"], str))
            and set(item) <= {"host", "port", "password"}
        )

    if not items or not all(valid(item) for item in items):
        raise BootstrapError(
            "setting 'shelly' must be an object with 'host', and optionally 'port' and "
            "'password', or a list of such objects"
        )
    devices = tuple(
        ShellyDevice(str(item["host"]), int(item.get("port", 80)), item.get("password") or None)
        for item in items
    )
    places = [(device.host, device.port) for device in devices]
    if len(set(places)) != len(places):
        raise BootstrapError("setting 'shelly' names the same address and port twice")
    return devices


def _midea_setting(raw: Any) -> MideaUnit:
    def whole(value: Any, low: int, high: int) -> bool:
        return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high

    def hex_digits(value: Any, length: int) -> bool:
        return (
            isinstance(value, str)
            and len(value) == length
            and all(c in "0123456789abcdefABCDEF" for c in value)
        )

    if not (
        isinstance(raw, dict)
        and set(raw) <= {"device_id", "host", "port", "token", "key", "model", "subtype"}
        and whole(raw.get("device_id"), 1, 2**48 - 1)
        and isinstance(raw.get("host"), str)
        and raw["host"]
        and whole(raw.get("port", 6444), 1, 65535)
        and hex_digits(raw.get("token"), 128)
        and hex_digits(raw.get("key"), 64)
        and isinstance(raw.get("model", "Unknown"), str)
        and whole(raw.get("subtype", 0), 0, 65535)
    ):
        raise BootstrapError(
            "setting 'midea' must be an object with 'device_id', 'host', 'token' (128 hex "
            "digits) and 'key' (64 hex digits), and optionally 'port', 'model' and 'subtype'"
        )
    return MideaUnit(
        device_id=int(raw["device_id"]),
        host=str(raw["host"]),
        token=str(raw["token"]),
        key=str(raw["key"]),
        port=int(raw.get("port", 6444)),
        model=str(raw.get("model", "Unknown")),
        subtype=int(raw.get("subtype", 0)),
    )


@dataclass(frozen=True)
class Weather:
    """A location for Met.no: latitude and longitude in degrees, the elevation in metres."""

    latitude: float
    longitude: float
    elevation: float

    @classmethod
    def rounded(cls, latitude: float, longitude: float, elevation: float) -> Weather:
        """Rounded as concept section 5.7 says: two decimals and 10 m, a half away from zero.

        ``cave bootstrap`` has rounded the setting already, from the text in ``.env``; rounding
        again changes nothing then, and keeps a caller that passes more from storing it.
        """
        return cls(
            _rounded(latitude, "0.01"), _rounded(longitude, "0.01"), _rounded(elevation, "10")
        )

    @property
    def is_rounded(self) -> bool:
        """Whether these are values the bootstrap stores (two decimals, a multiple of 10 m)."""
        return self == Weather.rounded(self.latitude, self.longitude, self.elevation)

    def form(self) -> dict[str, Any]:
        """The answer to the Met.no form (met/config_flow.py, STEP_USER_DATA_SCHEMA)."""
        return {
            "location": {"latitude": self.latitude, "longitude": self.longitude},
            "elevation": self.elevation,
        }

    @property
    def unique_id(self) -> str:
        """The unique ID Met.no gives its entity for this location (met/weather.py)."""
        return f"{float(self.latitude)}-{float(self.longitude)}"

    def __str__(self) -> str:
        return f"{self.latitude:.2f}, {self.longitude:.2f}, {self.elevation:.0f} m"


def _rounded(value: float, step: str) -> float:
    """``value`` to the nearest multiple of ``step``, a half away from zero, on its decimal text
    (``repr``, the shortest text that is this float), so that 52.525 gives 52.53."""
    unit = Decimal(step)
    multiple = (Decimal(repr(value)) / unit).quantize(Decimal(1), rounding=ROUND_HALF_UP) * unit
    return float(multiple) + 0.0  # + 0.0 turns -0.0 into 0.0


def _weather_setting(value: Any) -> Weather:
    """The setting ``weather``: three numbers in range, rounded. The error never shows them."""
    keys = ("latitude", "longitude", "elevation")
    if not (
        isinstance(value, dict)
        and set(value) == set(keys)
        and all(
            isinstance(value[key], int | float)
            and not isinstance(value[key], bool)
            and math.isfinite(value[key])
            for key in keys
        )
        and -90 <= value["latitude"] <= 90
        and -180 <= value["longitude"] <= 180
        and ELEVATION_MIN <= value["elevation"] <= ELEVATION_MAX
    ):
        raise BootstrapError(
            "setting 'weather' must be an object with the numbers 'latitude' (-90 to 90), "
            f"'longitude' (-180 to 180) and 'elevation' ({ELEVATION_MIN} to {ELEVATION_MAX} m)"
        )
    return Weather.rounded(
        float(value["latitude"]), float(value["longitude"]), float(value["elevation"])
    )


@dataclass(frozen=True)
class Settings:
    """What ``cave bootstrap`` passes on standard input."""

    owner_name: str
    owner: Login
    time_zone: str
    mqtt_host: str
    mqtt_port: int
    mqtt: Login
    fritz_host: str | None = None
    fritz: Login | None = None
    url: str = "http://127.0.0.1:8123"
    token_file: Path = Path("/config/.cave/token")
    heating_file: Path = Path("/config/cave/.applied/heating.yaml")
    config_entries_file: Path = Path("/config/.storage/core.config_entries")
    timeout: float = 300.0
    fritz_tools: bool = True
    """Set up FRITZ!Box Tools with a FRITZ!Box. The demo's simulated box has no TR-064."""
    switches: tuple[tuple[str, str], ...] = ()
    """``(entity ID, name)`` of ``input_boolean`` helpers to create, switched on once created;
    the demo's stand-in for presence."""
    switches_off: frozenset[str] = frozenset()
    """The entity IDs among ``switches`` that are left off (an item with ``"off": true``)."""
    local_todo: str | None = None
    """The name of a Local to-do list to set up; the demo's shopping list."""
    local_calendar: str | None = None
    """The name of a Local calendar to set up, empty; the demo's."""
    templates: tuple[TemplateHelper, ...] = ()
    """Template helpers to set up through the Template config flow; the demo's camera and TV."""
    shellies: tuple[ShellyDevice, ...] = ()
    """The Shellies to set up through the Shelly integration's config flow, one entry each, in
    this order; the demo's garage door and lamps (setting ``shelly``)."""
    midea: MideaUnit | None = None
    """A Midea air conditioner to set up through the Midea integration's manual config flow; the
    demo's PortaSplit."""
    weather: Weather | None = None
    """Where Met.no is asked, rounded (``CAVE_WEATHER_LOCATION``); ``None``: no Met.no entry of
    the bootstrap's own, and an earlier one is removed."""
    onboarding_wait: float = 60.0
    """How long to wait for the integrations onboarding sets up by itself to appear."""
    entry_timeout: float = ENTRY_TIMEOUT
    """How long to wait for a config entry of MQTT or a FRITZ! integration to be loaded."""
    flow_step_timeout: float = FLOW_STEP_TIMEOUT
    """How long one step of a config flow may take."""
    resolve_budget: float = RESOLVE_BUDGET
    """How long all name resolution of a run may take together."""

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> Settings:
        def text(key: str) -> str:
            value = data.get(key)
            if not isinstance(value, str) or not value:
                raise BootstrapError(f"setting {key!r} is missing or empty")
            return value

        fritz_host = data.get("fritz_host") or None
        fritz: Login | None = None
        if fritz_host is not None:
            fritz = Login(text("fritz_user"), text("fritz_password"))
        optional: dict[str, Any] = {}
        for key in ("token_file", "heating_file", "config_entries_file"):
            if data.get(key):
                optional[key] = Path(str(data[key]))
        if data.get("url"):
            optional["url"] = str(data["url"]).rstrip("/")
        if data.get("timeout") is not None:
            optional["timeout"] = float(data["timeout"])
        for key in ("onboarding_wait", "entry_timeout", "flow_step_timeout", "resolve_budget"):
            if data.get(key) is not None:
                optional[key] = float(data[key])
        if "fritz_tools" in data:
            optional["fritz_tools"] = bool(data["fritz_tools"])
        switches = data.get("switches") or []
        if not isinstance(switches, list) or not all(
            isinstance(item, dict)
            and str(item.get("entity_id", "")).startswith("input_boolean.")
            and _is_slug(str(item["entity_id"]).partition(".")[2])
            and item.get("name")
            for item in switches
        ):
            raise BootstrapError("setting 'switches' must list input_boolean entity IDs with names")
        optional["switches"] = tuple((str(s["entity_id"]), str(s["name"])) for s in switches)
        optional["switches_off"] = frozenset(str(s["entity_id"]) for s in switches if s.get("off"))
        for key in ("local_todo", "local_calendar"):
            if data.get(key) is not None:
                optional[key] = text(key)
        if data.get("templates") is not None:
            optional["templates"] = _template_setting(data["templates"])
        if data.get("shelly") is not None:
            optional["shellies"] = _shelly_setting(data["shelly"])
        if data.get("midea") is not None:
            optional["midea"] = _midea_setting(data["midea"])
        if data.get("weather") is not None:
            optional["weather"] = _weather_setting(data["weather"])
        return cls(
            owner_name=text("owner_name"),
            owner=Login(text("owner_user"), text("owner_password")),
            time_zone=text("time_zone"),
            mqtt_host=text("mqtt_host"),
            mqtt_port=int(data.get("mqtt_port", 1883)),
            mqtt=Login(text("mqtt_user"), text("mqtt_password")),
            fritz_host=str(fritz_host) if fritz_host else None,
            fritz=fritz,
            **optional,
        )

    @property
    def secrets(self) -> list[str]:
        logins = [self.owner, self.mqtt, *([self.fritz] if self.fritz else [])]
        shelly = [device.password for device in self.shellies if device.password]
        midea = [self.midea.token, self.midea.key] if self.midea else []
        return [login.password for login in logins] + shelly + midea

    @property
    def fritz_url(self) -> str:
        """FRITZ!SmartHome's address: ``CAVE_FRITZ_HOST``, with ``http://`` if it has none."""
        host = self.fritz_host or ""
        return host if "://" in host else f"http://{host}"

    @property
    def fritz_tools_host(self) -> str:
        """FRITZ!Box Tools wants the host name alone; it finds the TR-064 port itself."""
        return urlsplit(self.fritz_url).hostname or (self.fritz_host or "")


# -------------------------------------------------------------------------------------- output
class Output:
    """Prints progress, masking every secret, and records what was changed."""

    def __init__(self, secrets: Sequence[str], stream: TextIO | None = None) -> None:
        self._secrets = sorted((s for s in secrets if s), key=len, reverse=True)
        self._stream = stream if stream is not None else sys.stdout
        self.changes: list[str] = []
        self.presence_missing: int | None = None
        """The status of ``PRESENCE_MISSING`` when FRITZ!Box Tools is not set up."""
        self.smarthome_problem: str | None = None
        """Why FRITZ!SmartHome is not set up, when it is not."""

    def mask(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "********")
        return text

    def say(self, message: str) -> None:
        print(self.mask(message), file=self._stream, flush=True)

    def changed(self, message: str) -> None:
        self.changes.append(message)
        self.say(f"  changed: {message}")

    def unchanged(self, message: str) -> None:
        self.say(f"  ok:      {message}")

    def warn(self, message: str) -> None:
        self.say(f"  warning: {message}")

    def error(self, message: str) -> None:
        self.say(f"  error:   {message}")


# ------------------------------------------------------------------------ Home Assistant's APIs
@dataclass
class Reply:
    status: int
    body: Any

    def message(self) -> str:
        if isinstance(self.body, dict) and "message" in self.body:
            return str(self.body["message"])
        return str(self.body)[:200]


class Api:
    """Home Assistant's HTTP API. Returns status and decoded body; the caller judges them."""

    def __init__(self, session: aiohttp.ClientSession, url: str) -> None:
        self.session = session
        self.url = url

    async def request(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        payload: Any = None,
        form: Mapping[str, str] | None = None,
        limit: float = REQUEST_TIMEOUT,
    ) -> Reply:
        """``limit`` is the seconds the request may take."""
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            async with self.session.request(
                method,
                self.url + path,
                json=payload,
                data=form,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=limit),
            ) as response:
                raw = await response.text()
                status = response.status
        except (aiohttp.ClientError, TimeoutError) as error:
            raise BootstrapError(
                f"cannot reach Home Assistant at {self.url}: {type(error).__name__}"
            ) from error
        try:
            body: Any = json.loads(raw) if raw else None
        except ValueError:
            body = raw
        return Reply(status, body)

    async def expect(
        self,
        method: str,
        path: str,
        what: str,
        *,
        token: str | None = None,
        payload: Any = None,
        form: Mapping[str, str] | None = None,
        secret: bool = False,
    ) -> Any:
        """``request``, failing unless it is 200; ``secret`` keeps the body out of errors."""
        reply = await self.request(method, path, token=token, payload=payload, form=form)
        if reply.status != 200:
            detail = "" if secret else f": {reply.message()}"
            raise BootstrapError(f"{what}: Home Assistant answered {reply.status}{detail}")
        return reply.body


class FlowError(BootstrapError):
    """A config flow that did not create an entry: what Home Assistant said, by kind."""

    def __init__(
        self,
        message: str,
        *,
        errors: Mapping[str, str] | None = None,
        abort: str | None = None,
        status: int | None = None,
        timed_out: bool = False,
    ) -> None:
        super().__init__(message)
        self.errors = dict(errors or {})
        self.abort = abort
        self.status = status
        self.timed_out = timed_out


class TokenRejected(BootstrapError):
    """The WebSocket API did not accept the token."""


class WebSocket:
    """Home Assistant's WebSocket API, authenticated with an access token."""

    def __init__(self, session: aiohttp.ClientSession, url: str, token: str) -> None:
        self._session = session
        self._url = url.replace("http", "ws", 1) + "/api/websocket"
        self._token = token
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._next_id = 0

    async def __aenter__(self) -> WebSocket:
        try:
            self._ws = await self._session.ws_connect(self._url)
            hello = await self._ws.receive_json(timeout=REQUEST_TIMEOUT)
            if hello.get("type") != "auth_required":
                raise BootstrapError(f"unexpected WebSocket greeting: {hello.get('type')}")
            await self._ws.send_json({"type": "auth", "access_token": self._token})
            answer = await self._ws.receive_json(timeout=REQUEST_TIMEOUT)
        except (aiohttp.ClientError, TimeoutError, TypeError, ValueError) as error:
            await self.close()
            raise BootstrapError(
                f"Home Assistant's WebSocket API failed: {type(error).__name__}"
            ) from error
        if answer.get("type") != "auth_ok":
            await self.close()
            raise TokenRejected("Home Assistant did not accept the access token")
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    async def close(self) -> None:
        if self._ws is not None:
            await self._ws.close()
            self._ws = None

    async def call(self, kind: str, **fields: Any) -> Any:
        """Send one command and return its result; a failure raises ``BootstrapError``."""
        if self._ws is None:
            raise BootstrapError(f"{kind}: the WebSocket is not open")
        self._next_id += 1
        message_id = self._next_id
        try:
            await self._ws.send_json({"id": message_id, "type": kind, **fields})
            while True:
                answer = await self._ws.receive_json(timeout=REQUEST_TIMEOUT)
                if answer.get("id") == message_id and answer.get("type") == "result":
                    break
        except (aiohttp.ClientError, TimeoutError, TypeError, ValueError) as error:
            raise BootstrapError(f"{kind}: no answer from Home Assistant") from error
        if not answer.get("success"):
            failure = answer.get("error") or {}
            raise BootstrapError(f"{kind} failed: {failure.get('code')}: {failure.get('message')}")
        return answer.get("result")


async def wait_for(
    condition: Callable[[], Awaitable[Any]],
    what: str,
    limit: float,
    interval: float = POLL_INTERVAL,
) -> Any:
    """Await ``condition()`` until it returns something truthy; fail after ``limit`` seconds.

    ``condition`` may raise ``BootstrapError`` while the thing is not there yet; the last such
    error is part of the timeout's message, which says what was being waited for.
    """
    deadline = time.monotonic() + limit
    last = ""
    while True:
        try:
            result = await condition()
            if result:
                return result
        except BootstrapError as error:
            last = f" (last: {error})"
        if time.monotonic() >= deadline:
            raise BootstrapError(f"gave up after {limit:.0f} s waiting for {what}{last}")
        await asyncio.sleep(interval)


# ----------------------------------------------------------------------------------- the steps
@dataclass
class Session:
    """An access token, and the refresh token to revoke afterwards if this run logged in."""

    access_token: str
    refresh_token: str | None = None


@dataclass
class StoredToken:
    """What the token file holds and what Home Assistant says about it."""

    value: str | None
    valid: bool = False
    usable: bool = False
    """A valid ``cave-scripts`` long-lived token of an administrator: kept as it is."""
    notes: list[str] = field(default_factory=list)


class Bootstrap:
    def __init__(self, settings: Settings, session: aiohttp.ClientSession, out: Output) -> None:
        self.settings = settings
        self.api = Api(session, settings.url)
        self.session = session
        self.out = out
        self.resolve_deadline: float | None = None
        self.client_id = f"{settings.url}/"
        self.redirect_uri = f"{settings.url}/?auth_callback=1"

    # --- 1. Home Assistant answers
    async def onboarding_status(self) -> dict[str, bool]:
        """Which onboarding steps are done, once Home Assistant answers.

        A Home Assistant that starts with onboarding complete does not register the onboarding
        views at all (``components/onboarding/__init__.py``), so 404 means every step is done.
        The HTTP server starts listening once the frontend is set up (``components/http``), and
        the frontend depends on onboarding, so the 404 never comes from an earlier moment.
        """

        async def answered() -> dict[str, bool] | None:
            reply = await self.api.request("GET", "/api/onboarding")
            if reply.status == 404:
                return dict.fromkeys(ONBOARDING_STEPS, True)
            if reply.status != 200 or not isinstance(reply.body, list):
                raise BootstrapError(f"/api/onboarding answered {reply.status}")
            return {item["step"]: bool(item["done"]) for item in reply.body}

        done: dict[str, bool] = await wait_for(
            answered,
            f"Home Assistant to answer at {self.settings.url}/api/onboarding",
            self.settings.timeout,
        )
        return done

    async def wait_running(self, token: str) -> None:
        """Wait until Home Assistant has finished starting.

        Its HTTP server answers once the frontend is set up, which can be before the schedule
        helper or MQTT are; ``/api/config`` reports ``RUNNING`` once start-up is over.
        """
        waited = False

        async def running() -> bool:
            nonlocal waited
            config = await self.api.expect(
                "GET", "/api/config", "reading the configuration", token=token
            )
            if config.get("state") == "RUNNING":
                return True
            waited = True
            raise BootstrapError(f"Home Assistant is {config.get('state')}")

        await wait_for(running, "Home Assistant to finish starting", self.settings.timeout)
        if waited:
            self.out.say("  note:    waited until Home Assistant had finished starting")

    # --- 2. a session
    def read_token_file(self) -> str | None:
        try:
            value = self.settings.token_file.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return None
        except OSError, UnicodeDecodeError:
            return None
        return value or None

    async def inspect_token(self, value: str | None) -> StoredToken:
        stored = StoredToken(value)
        if value is None:
            stored.notes.append("there is no script token yet")
            return stored
        if not (value.isascii() and value.isprintable()) or " " in value:
            stored.notes.append("the script token file does not hold a token")
            return stored
        username: str | None = None
        try:
            async with WebSocket(self.session, self.settings.url, value) as ws:
                stored.valid = True
                user = await ws.call("auth/current_user")
                tokens = await ws.call("auth/refresh_tokens")
                if user.get("is_admin"):  # only an administrator may list the users
                    accounts = await ws.call("config/auth/list")
                    username = next(
                        (a.get("username") for a in accounts if a.get("id") == user.get("id")),
                        None,
                    )
        except TokenRejected:
            stored.notes.append("Home Assistant no longer accepts the stored script token")
            return stored
        current = next((t for t in tokens if t.get("is_current")), None)
        owner = self.settings.owner.username
        if current is None or current.get("client_name") != TOKEN_NAME:
            stored.notes.append(f"the stored token is not the {TOKEN_NAME} token")
        elif current.get("type") != LONG_LIVED:
            stored.notes.append("the stored token is not a long-lived token")
        elif not user.get("is_admin"):
            stored.notes.append("the stored token belongs to a user who is not an administrator")
        elif _user_name(username) != _user_name(owner):
            stored.notes.append(
                f"the stored token belongs to {username!r}, not to the owner {owner!r} "
                "(CAVE_HA_OWNER_USER); it is replaced by one of the owner"
            )
        else:
            stored.usable = True
        return stored

    async def create_owner(self) -> str | None:
        """Onboarding's first step: the owner account. Returns an authorisation code."""
        owner = self.settings.owner
        reply = await self.api.request(
            "POST",
            "/api/onboarding/users",
            payload={
                "client_id": self.client_id,
                "name": self.settings.owner_name,
                "username": owner.username,
                "password": owner.password,
                "language": ONBOARDING_LANGUAGE,
            },
        )
        if reply.status == 200:
            self.out.changed(f"created the owner account {owner.username!r}")
            return str(reply.body["auth_code"])
        if reply.status == 403:  # someone completed this step in the meantime
            return None
        raise BootstrapError(
            f"Home Assistant refused to create the owner {owner.username!r} ({reply.status}): "
            f"{reply.message()}"
        )

    async def log_in(self) -> str:
        """Log in as the owner with the password from ``.env``; return an authorisation code."""
        owner = self.settings.owner
        flow = await self.api.expect(
            "POST",
            "/auth/login_flow",
            "starting a login",
            payload={
                "client_id": self.client_id,
                "handler": ["homeassistant", None],
                "redirect_uri": self.redirect_uri,
            },
        )
        result = await self.api.expect(
            "POST",
            f"/auth/login_flow/{flow['flow_id']}",
            "logging in",
            payload={
                "client_id": self.client_id,
                "username": owner.username,
                "password": owner.password,
            },
            secret=True,
        )
        if result.get("type") == "create_entry":
            return str(result["result"])
        errors = result.get("errors") or {}
        if errors.get("base") == "invalid_auth":
            raise BootstrapError(
                f"Home Assistant refused the login {owner.username!r} with the password from "
                ".env (CAVE_HA_OWNER_USER, CAVE_HA_OWNER_PASSWORD). The owner exists already, so "
                "the bootstrap needs that login to create the script token. If the owner account "
                "was created in the browser, or its user name or password changed in Home "
                "Assistant, put the same user name and password into .env; the bootstrap never "
                "changes the owner's account."
            )
        raise BootstrapError(
            f"the login as {owner.username!r} stopped at step {result.get('step_id')!r} "
            f"({result.get('type')}, errors {errors}); the bootstrap supports a plain password "
            "login only"
        )

    async def open_session(self, user_step_done: bool) -> Session:
        code = None if user_step_done else await self.create_owner()
        if code is None:
            code = await self.log_in()
        tokens = await self.api.expect(
            "POST",
            "/auth/token",
            "exchanging the authorisation code for a token",
            form={"grant_type": "authorization_code", "code": code, "client_id": self.client_id},
            secret=True,
        )
        return Session(str(tokens["access_token"]), str(tokens["refresh_token"]))

    async def close_session(self, session: Session) -> None:
        """Revoke this run's login, so that it leaves no session behind in Home Assistant."""
        if session.refresh_token is None:
            return
        try:
            await self.api.request("POST", "/auth/revoke", form={"token": session.refresh_token})
        except BootstrapError as error:
            self.out.say(f"warning: could not end the login session: {error}")

    # --- 3. Home Assistant's own settings
    async def core_settings(self, ws: WebSocket, token: str) -> None:
        config = await self.api.expect(
            "GET", "/api/config", "reading the configuration", token=token
        )
        wanted = {
            "time_zone": self.settings.time_zone,
            "unit_system": UNIT_SYSTEM,
            "country": COUNTRY,
            "currency": CURRENCY,
        }
        if config.get("country") is None:
            await ws.call("config/core/update", **wanted)
            self.out.changed(
                f"set the time zone {self.settings.time_zone}, {UNIT_SYSTEM} units, "
                f"country {COUNTRY} and currency {CURRENCY}"
            )
            return
        self.out.unchanged(
            f"time zone {config.get('time_zone')}, country {config.get('country')}, "
            f"currency {config.get('currency')} (set before; changes in the UI are kept)"
        )
        if config.get("time_zone") != self.settings.time_zone:
            self.out.say(
                f"  note:    Home Assistant's time zone {config.get('time_zone')} differs from "
                f"TZ={self.settings.time_zone} in .env; change one of them so that they agree"
            )

    # --- 4. onboarding
    async def finish_onboarding(self, done: Mapping[str, bool], token: str) -> bool:
        """Complete the open steps; return whether this run completed ``core_config``."""
        open_steps = [step for step in ONBOARDING_STEPS[1:] if not done.get(step)]
        if not open_steps and done.get("user"):
            self.out.unchanged("onboarding is complete")
            return False
        completed_core_config = False
        for step in open_steps:
            payload: dict[str, str] = {}
            if step == "integration":
                payload = {"client_id": self.client_id, "redirect_uri": self.redirect_uri}
            reply = await self.api.request(
                "POST", f"/api/onboarding/{step}", token=token, payload=payload
            )
            if reply.status == 403 and "already done" in reply.message():
                continue
            if reply.status != 200:
                raise BootstrapError(
                    f"onboarding step {step}: Home Assistant answered {reply.status}: "
                    f"{reply.message()}"
                )
            self.out.changed(f"completed the onboarding step {step}")
            completed_core_config = completed_core_config or step == "core_config"
        return completed_core_config

    # --- integrations that onboarding adds by itself
    async def remove_onboarding_integrations(self, token: str, wait: bool) -> None:
        """Remove what onboarding's ``core_config`` step sets up without being asked.

        Home Assistant starts their flows in the background when that step completes
        (``components/onboarding/views.py``). A local-only system does not carry integrations
        that reach the internet when used. Only entries onboarding created (source
        ``onboarding``) are removed, so the same integration added later by hand stays. In the
        run that completed the step, the entries are awaited first, so that a later run finds
        nothing left to remove.
        """

        async def onboarding_entries() -> list[dict[str, Any]]:
            found = []
            for domain in ONBOARDING_INTEGRATIONS:
                found += [
                    entry
                    for entry in await self.entries(token, domain)
                    if entry.get("source") == "onboarding"
                ]
            return found

        if wait:
            deadline = time.monotonic() + self.settings.onboarding_wait
            while True:
                domains = {entry["domain"] for entry in await onboarding_entries()}
                if domains >= set(ONBOARDING_INTEGRATIONS):
                    break
                if time.monotonic() >= deadline:
                    missing = sorted(set(ONBOARDING_INTEGRATIONS) - domains)
                    self.out.say(
                        f"  note:    onboarding did not set up {', '.join(missing)} within "
                        f"{self.settings.onboarding_wait:.0f} s; nothing to remove there"
                    )
                    break
                await asyncio.sleep(POLL_INTERVAL)
        entries = await onboarding_entries()
        if not entries:
            self.out.unchanged(
                f"none of {', '.join(ONBOARDING_INTEGRATIONS)} (set up by onboarding) is left"
            )
            return
        for entry in entries:
            await self.api.expect(
                "DELETE",
                f"/api/config/config_entries/entry/{entry['entry_id']}",
                f"removing {entry['domain']}",
                token=token,
            )
            self.out.changed(
                f"removed {entry['domain']} ({entry.get('title')}), which onboarding set up by "
                "itself; this system keeps only what it uses"
            )

    async def remove_onboarding_areas(self, ws: WebSocket) -> None:
        """Remove the example areas that onboarding's user step creates, while they are unused.

        An area is removed only while it is exactly as onboarding made it: its area ID, its name
        in ``ONBOARDING_LANGUAGE`` and its icon, and none of the settings the owner can give an
        area (floor, alias, picture, label, temperature or humidity sensor). And only while
        Home Assistant's search (``search/related``, which the frontend loads) finds nothing
        related to it: no device, no entity, no automation and no script. So a room named like
        it (``suggested_area``) or anything the owner placed there or aimed at it keeps it.
        Dashboards are not searched. If the search cannot be asked, every area stays.
        """
        areas = await ws.call("config/area_registry/list")
        untouched = [
            area
            for area in areas
            if (area.get("name"), area.get("icon")) == ONBOARDING_AREAS.get(area.get("area_id"))
            # The search below reports an area's floor and labels as related as well; they are
            # checked here too, so that "as onboarding made it" does not depend on the search.
            and area.get("floor_id") is None
            and not area.get("aliases")
            and area.get("picture") is None
            and not area.get("labels")
            and area.get("temperature_entity_id") is None
            and area.get("humidity_entity_id") is None
        ]
        unused = []
        for area in untouched:
            try:
                related = await ws.call("search/related", item_type="area", item_id=area["area_id"])
            except BootstrapError as error:
                self.out.say(
                    f"  note:    kept onboarding's example areas: could not ask Home Assistant "
                    f"what uses them ({error})"
                )
                return
            if not any(related.values()):
                unused.append(area)
        if not unused:
            names = ", ".join(name for name, _ in ONBOARDING_AREAS.values())
            self.out.unchanged(f"none of onboarding's example areas ({names}) is left unused")
            return
        for area in unused:
            await ws.call("config/area_registry/delete", area_id=area["area_id"])
            self.out.changed(
                f"removed the area {area['name']}, an example that onboarding created by itself "
                "and nothing is in; each room has an area of its own"
            )

    # --- 5. the script token
    async def ensure_token(self, ws: WebSocket, stored: StoredToken) -> None:
        path = self.settings.token_file
        if stored.usable:
            self.out.unchanged(f"script token {TOKEN_NAME} in {path}")
            self.fix_token_file(path)
            return
        for note in stored.notes:
            self.out.say(f"  note:    {note}")
        tokens = await ws.call("auth/refresh_tokens")
        for old in tokens:
            if old.get("client_name") == TOKEN_NAME and old.get("type") == LONG_LIVED:
                await ws.call("auth/delete_refresh_token", refresh_token_id=old["id"])
                self.out.changed(f"deleted the old {TOKEN_NAME} token, whose file was lost")
        value = await ws.call(
            "auth/long_lived_access_token", client_name=TOKEN_NAME, lifespan=TOKEN_LIFESPAN_DAYS
        )
        write_token_file(path, str(value))
        self.out.changed(f"created the script token {TOKEN_NAME} in {path}")

    def fix_token_file(self, path: Path) -> None:
        """Mode 0600 and the owner of the directory; changed only where it differs."""
        info, directory = path.stat(), path.parent.stat()
        if info.st_mode & 0o777 != 0o600:
            path.chmod(0o600)
            self.out.changed(f"set the mode of {path} to 0600")
        if (info.st_uid, info.st_gid) != (directory.st_uid, directory.st_gid):
            os.chown(path, directory.st_uid, directory.st_gid)
            self.out.changed(f"gave {path} to the owner of its directory")

    # --- 6. integrations
    async def entries(self, token: str, domain: str) -> list[dict[str, Any]]:
        body = await self.api.expect(
            "GET",
            f"/api/config/config_entries/entry?domain={domain}",
            f"listing the {domain} entries",
            token=token,
        )
        return list(body)

    async def run_flow(
        self,
        token: str,
        handler: str,
        forms: Mapping[str, Mapping[str, Any]],
        menus: Mapping[str, str] | None = None,
        *,
        entry_id: str | None = None,
        success: Sequence[str] = (),
    ) -> dict[str, Any]:
        """Drive a config flow: answer each form by its step, choose in each menu.

        A form that comes back with errors, an abort not listed in ``success``, an answer other
        than 200 and any other result stop the flow (it is removed again, so none is left open)
        and raise ``FlowError`` naming the step and the error keys, never the values, because
        Home Assistant may echo a password there.
        """
        start: dict[str, Any] = {"handler": handler, "show_advanced_options": False}
        if entry_id is not None:
            start["entry_id"] = entry_id
        result = await self.api.expect(
            "POST",
            "/api/config/config_entries/flow",
            f"starting {handler}",
            token=token,
            payload=start,
        )
        flow_id = result.get("flow_id")
        try:
            for _ in range(10):
                kind, step = result.get("type"), result.get("step_id")
                if kind == "create_entry":
                    return dict(result)
                if kind == "abort":
                    if result.get("reason") in success:
                        return dict(result)
                    flow_id = None  # an aborted flow is gone already
                    raise FlowError(
                        f"{handler}: Home Assistant aborted: {result.get('reason')}",
                        abort=str(result.get("reason")),
                    )
                if kind == "menu":
                    choice = (menus or {}).get(str(step))
                    if choice is None or choice not in result.get("menu_options", []):
                        raise FlowError(
                            f"{handler}: unexpected menu {step!r} with the options "
                            f"{list(result.get('menu_options', []))}"
                        )
                    answer: Mapping[str, Any] = {"next_step_id": choice}
                elif kind == "form":
                    if result.get("errors"):
                        raise FlowError(
                            f"{handler}: step {step!r} failed: {result['errors']}",
                            errors=dict(result["errors"]),
                        )
                    if step not in forms:
                        raise FlowError(f"{handler}: unexpected step {step!r}")
                    answer = forms[str(step)]
                else:
                    raise FlowError(f"{handler}: unexpected {kind!r} at step {step!r}")
                try:
                    reply = await self.api.request(
                        "POST",
                        f"/api/config/config_entries/flow/{flow_id}",
                        token=token,
                        payload=dict(answer),
                        limit=self.settings.flow_step_timeout,
                    )
                except BootstrapError as error:
                    # Home Assistant did not answer the step in time: its flow is still waiting
                    # for the device. It is removed below like any other flow that failed.
                    raise FlowError(
                        f"{handler} at step {step!r}: Home Assistant did not answer within "
                        f"{self.settings.flow_step_timeout:g} s",
                        timed_out=True,
                    ) from error
                if reply.status != 200:  # the body is left out: it may echo the answer
                    raise FlowError(
                        f"{handler} at step {step!r}: Home Assistant answered {reply.status}",
                        status=reply.status,
                    )
                result = reply.body
            raise FlowError(f"{handler}: the flow did not finish")
        except BootstrapError:
            if flow_id is not None:
                await self.api.request(
                    "DELETE", f"/api/config/config_entries/flow/{flow_id}", token=token
                )
            raise

    async def why_not_loaded(self, token: str, domain: str) -> str | None:
        """Wait for the entries of ``domain`` to be loaded; ``None`` once they are, else why not.

        A new entry and one that exists are waited for alike, up to ``entry_timeout``. Entries
        disabled in Home Assistant are not waited for: someone switched them off on purpose. Once
        the enabled entries are loaded, a disabled one beside them does not count.
        """
        deadline = time.monotonic() + self.settings.entry_timeout
        while True:
            entries = await self.entries(token, domain)
            entries = [entry for entry in entries if entry.get("source") != "ignore"]
            enabled = [entry for entry in entries if not entry.get("disabled_by")]
            if enabled and all(entry.get("state") == "loaded" for entry in enabled):
                return None
            if entries and not enabled:
                return "it is disabled in Home Assistant (Settings, Devices & services)"
            if time.monotonic() >= deadline:
                if not entries:
                    return "it is missing"
                states = [
                    str(entry.get("state"))
                    + (f" ({entry['reason']})" if entry.get("reason") else "")
                    for entry in enabled
                ]
                return (
                    f"it is {', '.join(states)} after {self.settings.entry_timeout:.0f} s, "
                    "not loaded"
                )
            await asyncio.sleep(POLL_INTERVAL)

    async def wait_loaded(self, token: str, domain: str) -> None:
        why = await self.why_not_loaded(token, domain)
        if why is not None:
            raise BootstrapError(f"Home Assistant did not set up {domain}: {why}")

    def stored_entry_data(self, entry_id: str) -> dict[str, Any] | None:
        """An entry's data from Home Assistant's storage (no API has it); ``None`` if unknown."""
        try:
            stored = json.loads(self.settings.config_entries_file.read_text(encoding="utf-8"))
            entries = stored["data"]["entries"]
        except OSError, ValueError, KeyError, TypeError:
            return None
        for entry in entries:
            if isinstance(entry, dict) and entry.get("entry_id") == entry_id:
                data = entry.get("data")
                return dict(data) if isinstance(data, dict) else None
        return None

    async def ensure_mqtt(self, token: str) -> None:
        settings = self.settings
        broker = {
            "broker": settings.mqtt_host,
            "port": settings.mqtt_port,
            "username": settings.mqtt.username,
            "password": settings.mqtt.password,
            "other_settings": {"set_client_cert": False, "set_ca_cert": "off", "transport": "tcp"},
        }
        target = f"{settings.mqtt_host}:{settings.mqtt_port} as {settings.mqtt.username!r}"
        existing = await self.entries(token, "mqtt")
        if not existing:
            await self.run_flow(token, "mqtt", {"broker": broker}, {"user": "broker"})
            self.out.changed(f"set up MQTT with the broker {target}")
            await self.wait_loaded(token, "mqtt")
            return
        entry = existing[0]
        data = self.stored_entry_data(str(entry["entry_id"]))
        wanted = {key: broker[key] for key in ("broker", "port", "username", "password")}
        if data is not None and any(data.get(key) != value for key, value in wanted.items()):
            await self.run_flow(
                token,
                "mqtt",
                {"broker": broker},
                entry_id=str(entry["entry_id"]),
                success=("reconfigure_successful",),
            )
            self.out.changed(f"changed the MQTT broker login to the one in .env ({target})")
            await self.wait_loaded(token, "mqtt")
            return
        self.out.unchanged(f"MQTT is set up ({entry.get('state')})")

    async def ensure_fritz(self, ws: WebSocket, token: str) -> None:
        """FRITZ!SmartHome, then FRITZ!Box Tools; neither failure stops the bootstrap.

        What failed is recorded in ``self.out`` and decides the exit status (``finish``).
        """
        settings = self.settings
        if settings.fritz is None:
            self.out.unchanged(
                "no FRITZ!Box in .env (CAVE_FRITZ_HOST): FRITZ!SmartHome and FRITZ!Box Tools "
                "are not set up"
            )
            return
        smarthome = await self.ensure_smarthome(token, settings.fritz)
        tools = False
        if not settings.fritz_tools:
            self.out.unchanged("FRITZ!Box Tools is left out by request (it needs TR-064)")
        else:
            tools = await self.ensure_fritz_tools(token, settings.fritz)
        # Only once everything asked for is set up: a FRITZ!SmartHome discovery is told apart
        # by a FRITZ!Box Tools discovery of the same box, which must still be there for it.
        if smarthome and (tools or not settings.fritz_tools):
            await self.dismiss_discovered(ws, token, set_up={"fritzbox": smarthome, "fritz": tools})

    async def dismiss_discovered(
        self, ws: WebSocket, token: str, *, set_up: Mapping[str, bool]
    ) -> None:
        """Remove Home Assistant's own discovery of the box in .env, and only of that box.

        homeassistant/configuration.yaml leaves SSDP out, but some integrations an owner may add
        bring it with them (those of several televisions and loudspeakers). Home Assistant then
        finds a FRITZ!Box by itself and shows it under Settings, Devices & services as
        "Discovered". The flow the bootstrap starts sets no unique ID (fritzbox/config_flow.py
        and fritz/config_flow.py, async_step_user), so Home Assistant does not end that discovery
        when the entry is made, and setting it up as well would make a second entry for the same
        box. It is removed, not ignored: after its next start Home Assistant matches the box
        against the entry by its address and does not offer it again.

        Which discovery is this box: both integrations listen for every FRITZ! device that
        answers the same SSDP search, so another FRITZ!Box or a repeater can be discovered too.
        A FRITZ!Box Tools discovery carries the device's address (``configuration_url``,
        fritz/config_flow.py, async_step_ssdp); it is this box when that address and
        ``CAVE_FRITZ_HOST`` resolve to the same address, as that flow itself decides
        (async_check_configured_entry, gethostbyname on both). A FRITZ!SmartHome discovery
        carries no address, only the device's UPnP UDN as its unique ID, which both flows set;
        it is this box when a FRITZ!Box Tools discovery of this box has the same one. Anything
        else is left alone, with a note that is not a change.
        """
        flows = [
            flow
            for flow in await ws.call("config_entries/flow/progress")
            if flow.get("handler") in set_up
            and (flow.get("context") or {}).get("source") in DISCOVERY_SOURCES
        ]
        if not flows:
            return
        configured = await self.resolve(self.settings.fritz_tools_host)
        box_ids: set[str] = set()
        for flow in flows:
            context = flow.get("context") or {}
            if flow.get("handler") != "fritz" or configured is None:
                continue
            try:
                host = urlsplit(str(context.get("configuration_url") or "")).hostname
            except ValueError:  # not a URL (an unclosed IPv6 bracket, say): cannot be told
                continue
            if host and await self.resolve(host) == configured and context.get("unique_id"):
                box_ids.add(str(context["unique_id"]))
        titles = {"fritz": "FRITZ!Box Tools", "fritzbox": "FRITZ!SmartHome"}
        for flow in flows:
            context = flow.get("context") or {}
            domain = str(flow["handler"])
            title = titles[domain]
            name = (context.get("title_placeholders") or {}).get("name") or domain
            if not set_up[domain]:
                continue  # without a working entry the card may be the way to set it up
            if context.get("unique_id") not in box_ids:
                why = (
                    f"CAVE_FRITZ_HOST={self.settings.fritz_host} could not be resolved"
                    if configured is None
                    else "it is not the box in .env, or the bootstrap cannot tell"
                )
                self.out.say(
                    f"  note:    Home Assistant also offers a discovered FRITZ! device for {title} "
                    f"({name}); {why}, so it is left alone. If it is this box, dismiss it under "
                    "Settings, Devices & services; if it is another device, set it up or ignore "
                    "it there"
                )
                continue
            reply = await self.api.request(
                "DELETE", f"/api/config/config_entries/flow/{flow['flow_id']}", token=token
            )
            if reply.status != 200:
                self.out.say(
                    f"  note:    could not remove Home Assistant's discovery of {title} "
                    f"({reply.status}); dismiss it under Settings, Devices & services"
                )
                continue
            self.out.changed(
                f"removed Home Assistant's own discovery of {title} ({name}), the box in .env: "
                f"{title} is set up from .env, and setting the discovery up too would add the box "
                "twice"
            )

    async def resolve(self, host: str) -> str | None:
        """``host``'s address, or None when it cannot be resolved within the run's budget.

        The lookup runs in a daemon thread rather than the event loop's executor: a resolver that
        hangs must neither hold the run nor, at its end, the executor's shutdown.
        """
        if self.resolve_deadline is None:
            self.resolve_deadline = time.monotonic() + self.settings.resolve_budget
        remaining = self.resolve_deadline - time.monotonic()
        if remaining <= 0:
            return None
        loop = asyncio.get_running_loop()
        answer: asyncio.Future[str | None] = loop.create_future()

        def deliver(value: str | None) -> None:
            if not answer.done():
                answer.set_result(value)

        def look_up() -> None:
            try:
                value: str | None = resolve_address(host)
            except OSError:
                value = None
            # RuntimeError: the run is over and its loop closed.
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(deliver, value)

        threading.Thread(target=look_up, name=f"resolve {host}", daemon=True).start()
        try:
            return await asyncio.wait_for(answer, remaining)
        except TimeoutError:
            return None

    async def ensure_entry(
        self, token: str, domain: str, title: str, form: Mapping[str, Any]
    ) -> tuple[FlowError | None, str | None]:
        """Set up ``domain`` unless an entry exists; then wait until it is loaded.

        Returns the flow's failure, or why the entry is not loaded; both ``None`` when it is.
        """
        listed = await self.entries(token, domain)
        existing = [entry for entry in listed if entry.get("source") != "ignore"]
        if not existing and len(listed) > len(existing):
            # Someone clicked "Ignore" on the box that Home Assistant discovered: that is an
            # entry without an integration, which the integrations page shows only among the
            # ignored ones. It was a decision, so it is not overridden here.
            return None, IGNORED
        if not existing:
            try:
                await self.run_flow(token, domain, {"user": form}, success=("already_configured",))
            except FlowError as error:
                return error, None
            self.out.changed(f"set up {title} for {self.settings.fritz_url}")
        why = await self.why_not_loaded(token, domain)
        if why is None and existing:
            self.out.unchanged(f"{title} is set up (loaded)")
        return None, why

    async def ensure_smarthome(self, token: str, login: Login) -> bool:
        """FRITZ!SmartHome; True when it is set up and loaded."""
        form = {
            "url": self.settings.fritz_url,
            "username": login.username,
            "password": login.password,
        }
        failed, why = await self.ensure_entry(token, "fritzbox", "FRITZ!SmartHome", form)
        if failed is None and why is None:
            return True
        if failed is not None:
            # fritzbox/config_flow.py, async_step_user and _try_connect: LoginError is the form
            # error invalid_auth, an HTTPError of the box the abort not_supported, an OSError
            # (no connection) the abort no_devices_found.
            key = "timeout" if failed.timed_out else str(failed.errors.get("base") or failed.abort)
            cause = SMARTHOME_CAUSES.get(key, "its setup in Home Assistant failed")
            problem = f"{cause} (Home Assistant: {failed})"
        elif why == IGNORED:
            problem = IGNORED_PROBLEM
        else:
            problem = f"its entry exists, but {why}"
        self.out.smarthome_problem = problem
        self.out.error(
            f"FRITZ!SmartHome is not set up: {problem}. The FRITZ! thermostats need it. Check in "
            f"the FRITZ!Box: its address (CAVE_FRITZ_HOST={self.settings.fritz_host}), the user "
            "CAVE_FRITZ_USER and its password, and that the user has the permission Smart Home; "
            f"see {FRITZ_GUIDE}. The next run tries again."
        )
        return False

    async def ensure_fritz_tools(self, token: str, login: Login) -> bool:
        """FRITZ!Box Tools; True when it is set up and loaded."""
        form = {
            "host": self.settings.fritz_tools_host,
            "username": login.username,
            "password": login.password,
        }
        failed, why = await self.ensure_entry(token, "fritz", "FRITZ!Box Tools", form)
        if failed is None and why is None:
            return True
        if failed is not None:
            base = failed.errors.get("base")
            if base == "cannot_connect" or failed.timed_out:
                # A step that does not end in time is FritzConnection waiting for an address
                # that does not answer (fritz/config_flow.py, timeout=60.0).
                status = PRESENCE_UNREACHABLE
            elif base == "invalid_auth" or failed.status == 500:
                # fritz/config_flow.py, fritz_tools_init: the first call that needs the login
                # (DeviceInfo:1 GetInfo) is outside its try, so a refused login reaches the API as
                # an error of Home Assistant itself (500), not as invalid_auth.
                status = PRESENCE_REFUSED
            elif base == "upnp_not_configured":
                status = PRESENCE_UPNP
            else:
                status = PRESENCE_FLOW
            detail = f"Home Assistant: {failed}"
        elif why == IGNORED:
            status, detail = PRESENCE_IGNORED, IGNORED_PROBLEM
        else:
            status, detail = PRESENCE_NOT_LOADED, str(why)
        self.out.presence_missing = status
        self.out.warn(
            "FRITZ!Box Tools is not set up, so there is no presence from the FRITZ!Box: "
            f"{PRESENCE_MISSING[status]} ({detail}). Heating works without it."
        )
        return False

    # --- 7. schedule helpers
    def rooms_with_schedules(self) -> list[tuple[str, str, str]]:
        """``(room name, object ID, entity ID)`` of each applied room that names a schedule."""
        path = self.settings.heating_file
        try:
            loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.out.say(f"  note:    {path} does not exist, so there are no rooms yet")
            return []
        except (OSError, yaml.YAMLError) as error:
            raise BootstrapError(f"cannot read {path}: {error}") from error
        rooms = (loaded or {}).get("rooms") or [] if isinstance(loaded, dict) else []
        found = []
        for room in rooms:
            if not isinstance(room, dict) or not room.get("schedule"):
                continue
            entity_id = str(room["schedule"])
            domain, _, object_id = entity_id.partition(".")
            if domain != "schedule" or not object_id or not _is_slug(object_id):
                raise BootstrapError(
                    f"room {room.get('id')!r}: schedule {entity_id!r} is not a schedule entity ID"
                )
            found.append((str(room.get("name") or room.get("id")), object_id, entity_id))
        return found

    async def ensure_schedules(self, ws: WebSocket, token: str) -> None:
        wanted = self.rooms_with_schedules()
        if not wanted:
            self.out.unchanged("no room in the applied heating.yaml names a schedule")
            return
        items = {item["id"]: item for item in await ws.call("schedule/list")}
        registry = await ws.call("config/entity_registry/list")
        by_entity = {entry["entity_id"]: entry for entry in registry}
        for room_name, object_id, entity_id in wanted:
            title = f"{room_name} heating schedule"
            entry = by_entity.get(entity_id)
            if entry is None:
                state = await self.api.request("GET", f"/api/states/{entity_id}", token=token)
                if state.status == 200:  # an entity without a registry entry, e.g. from YAML
                    self.out.unchanged(f"schedule {entity_id} exists (defined outside the UI)")
                    continue
            else:
                item = (
                    items.get(entry.get("unique_id"))
                    if entry.get("platform") == "schedule"
                    else None
                )
                if item is not None and item.get("name") == object_id:
                    # An earlier run stopped between creating the helper and naming it.
                    await self.rename_schedule(ws, item, title)
                    self.out.changed(f"named the schedule {entity_id} {title!r}")
                else:
                    self.out.unchanged(f"schedule {entity_id} exists (its timetable is left alone)")
                continue
            # Created under its object ID as name, so that Home Assistant derives exactly the
            # entity ID the room names, and a run that stops before the readable name is set is
            # recognised by the next one. If Home Assistant still chose another ID, the registry
            # entry is renamed to the one the room names.
            item = await ws.call(
                "schedule/create", name=object_id, icon=SCHEDULE_ICON, **DEFAULT_WEEK
            )
            created = await self.registry_entry_for(ws, str(item["id"]))
            if created["entity_id"] != entity_id:
                await ws.call(
                    "config/entity_registry/update",
                    entity_id=created["entity_id"],
                    new_entity_id=entity_id,
                )
            await self.rename_schedule(ws, item, title)
            self.out.changed(
                f"created the schedule {entity_id} ({title}) with the default timetable"
            )

    async def registry_entry_for(
        self, ws: WebSocket, unique_id: str, platform: str = "schedule"
    ) -> dict[str, Any]:
        async def registered() -> dict[str, Any] | None:
            for entry in await ws.call("config/entity_registry/list"):
                if entry.get("platform") == platform and entry.get("unique_id") == unique_id:
                    return dict(entry)
            return None

        found: dict[str, Any] = await wait_for(
            registered, f"the entity of the new {platform} {unique_id}", 30.0, interval=0.5
        )
        return found

    async def ensure_switches(self, ws: WebSocket, token: str) -> None:
        """The ``input_boolean`` helpers of the settings (the demo's presence), switched on unless
        ``switches_off`` names them.

        Made like the schedules: created under the object ID as name so the entity ID comes out
        as asked, switched on, then named; an existing entity is left alone.
        """
        if not self.settings.switches:
            return
        items = {item["id"]: item for item in await ws.call("input_boolean/list")}
        by_entity = {e["entity_id"]: e for e in await ws.call("config/entity_registry/list")}
        for entity_id, name in self.settings.switches:
            object_id = entity_id.partition(".")[2]
            entry = by_entity.get(entity_id)
            if entry is None:
                state = await self.api.request("GET", f"/api/states/{entity_id}", token=token)
                if state.status == 200:
                    self.out.unchanged(f"{entity_id} exists (defined outside the UI)")
                    continue
            else:
                item = (
                    items.get(entry.get("unique_id"))
                    if entry["platform"] == "input_boolean"
                    else None
                )
                if item is not None and item.get("name") == object_id:
                    done = await self.finish_switch(ws, token, entity_id, item, name)
                    self.out.changed(f"{done} and named {entity_id} {name!r}")
                else:
                    self.out.unchanged(f"{entity_id} exists (its state is left alone)")
                continue
            item = await ws.call("input_boolean/create", name=object_id, icon=SWITCH_ICON)
            created = await self.registry_entry_for(ws, str(item["id"]), "input_boolean")
            if created["entity_id"] != entity_id:
                await ws.call(
                    "config/entity_registry/update",
                    entity_id=created["entity_id"],
                    new_entity_id=entity_id,
                )
            done = await self.finish_switch(ws, token, entity_id, item, name)
            self.out.changed(f"created {entity_id} ({name}), {done}")

    async def ensure_shelly(self, token: str) -> None:
        """The Shellies of the settings (the demo's garage door and lamps), through the Shelly
        config flow, one after the other, each as :meth:`ensure_one_shelly`."""
        for device in self.settings.shellies:
            await self.ensure_one_shelly(token, device)

    async def ensure_one_shelly(self, token: str, device: ShellyDevice) -> None:
        """One Shelly through the Shelly config flow.

        The flow is the one a person goes through in the UI (shelly/config_flow.py): it opens with
        a choice among the devices Home Assistant discovered, if there are any, where "manual" is
        chosen; then the address and port; then the device password, if the device has one. An
        entry for the same address and port is taken for set up and waited for until it is loaded.
        A Shelly that is already set up under another address is recognised by the flow itself
        (its MAC address is the entry's unique ID): it aborts with "already_configured" and moves
        the entry to the new address.
        """
        where = f"{device.host}:{device.port}"
        for entry in await self.entries(token, "shelly"):
            if entry.get("source") == "ignore":
                continue
            data = self.stored_entry_data(str(entry["entry_id"]))
            if data is not None and (data.get("host"), data.get("port", 80)) == (
                device.host,
                device.port,
            ):
                await self.wait_loaded(token, "shelly")
                self.out.unchanged(f"the Shelly at {where} is set up ({entry.get('title')})")
                return
        forms: dict[str, Mapping[str, Any]] = {
            "user": {"device": "manual"},
            "user_manual": {"host": device.host, "port": device.port, "verify_ssl": False},
        }
        if device.password is not None:
            forms["credentials"] = {"password": device.password}
        try:
            result = await self.run_flow(token, "shelly", forms, success=("already_configured",))
        except FlowError as error:
            raise BootstrapError(f"the Shelly at {where} could not be set up: {error}") from error
        if result.get("type") == "abort":
            self.out.changed(f"moved the Shelly that was set up already to {where}")
        else:
            self.out.changed(f"set up the Shelly at {where} ({result.get('title')})")
        await self.wait_loaded(token, "shelly")

    async def ensure_midea(self, token: str) -> None:
        """The Midea unit of the settings (the demo's PortaSplit), through the Midea config flow.

        The flow is the one a person goes through in the UI (midea/config_flow.py): its menu's
        "manually", then the unit's appliance ID, address, port, protocol, model, subtype, token
        and key. The flow discovers the unit at the address (UDP port 6445) and connects to it
        before it creates the entry. An entry for the same appliance ID is taken for set up and
        waited for until it is loaded; the flow itself aborts with "already_configured" for one
        it finds that way (its unique ID is the appliance ID).
        """
        unit = self.settings.midea
        if unit is None:
            return
        where = f"{unit.host}:{unit.port}"
        for entry in await self.entries(token, "midea"):
            if entry.get("source") == "ignore":
                continue
            data = self.stored_entry_data(str(entry["entry_id"]))
            if data is not None and data.get("device_id") == unit.device_id:
                await self.wait_loaded(token, "midea")
                self.out.unchanged(f"the Midea unit at {where} is set up ({entry.get('title')})")
                return
        manually = {
            "device_id": unit.device_id,
            "type": 0xAC,
            "ip_address": unit.host,
            "port": unit.port,
            "protocol": 3,
            "model": unit.model,
            "subtype": unit.subtype,
            "token": unit.token,
            "key": unit.key,
        }
        try:
            result = await self.run_flow(
                token,
                "midea",
                {"manually": manually},
                {"user": "manually"},
                success=("already_configured",),
            )
        except FlowError as error:
            raise BootstrapError(
                f"the Midea unit at {where} could not be set up: {error}"
            ) from error
        if result.get("type") == "abort":
            self.out.unchanged(f"the Midea unit at {where} is set up")
        else:
            self.out.changed(f"set up the Midea unit at {where} ({result.get('title')})")
        await self.wait_loaded(token, "midea")

    async def finish_switch(
        self, ws: WebSocket, token: str, entity_id: str, item: Mapping[str, Any], name: str
    ) -> str:
        """Switch the new helper on, unless it is to be left off, and name it; what was done."""
        off = entity_id in self.settings.switches_off
        if not off:
            await self.api.expect(
                "POST",
                "/api/services/input_boolean/turn_on",
                f"switching on {entity_id}",
                token=token,
                payload={"entity_id": entity_id},
            )
        await ws.call(
            "input_boolean/update",
            input_boolean_id=item["id"],
            name=name,
            icon=item.get("icon") or SWITCH_ICON,
        )
        return "switched off" if off else "switched on"

    async def ensure_helpers(self, token: str) -> None:
        """The demo's list, calendar and template helpers, each through its config flow, once: an
        entry with its title is left as it is. A new template switch is switched off, so that it
        starts as off rather than unknown."""
        settings = self.settings
        wanted: list[tuple[str, str, dict[str, dict[str, Any]], dict[str, str]]] = []
        if settings.local_todo is not None:
            forms = {"user": {"todo_list_name": settings.local_todo}}
            wanted.append(("local_todo", settings.local_todo, forms, {}))
        if settings.local_calendar is not None:
            forms = {"user": {"calendar_name": settings.local_calendar, "import": "create_empty"}}
            wanted.append(("local_calendar", settings.local_calendar, forms, {}))
        for helper in settings.templates:
            forms = {helper.type: dict(helper.options)}
            wanted.append(("template", helper.name, forms, {"user": helper.type}))
        for domain, title, forms, menus in wanted:
            entries = await self.entries(token, domain)
            if any(entry.get("title") == title for entry in entries):
                self.out.unchanged(f"{domain} has {title!r}")
                continue
            await self.run_flow(token, domain, forms, menus)
            self.out.changed(f"set up {domain} {title!r}")
            await self.wait_loaded(token, domain)
            if menus.get("user") == "switch":
                await self.switch_off(token, f"switch.{title.lower().replace(' ', '_')}")

    async def switch_off(self, token: str, entity_id: str) -> None:
        """A switch without a state template is unknown until it is first switched."""

        async def there() -> bool:
            state = await self.api.request("GET", f"/api/states/{entity_id}", token=token)
            return state.status == 200

        await wait_for(there, f"the new {entity_id}", 30.0, interval=0.5)
        await self.api.expect(
            "POST",
            "/api/services/switch/turn_off",
            f"switching off {entity_id}",
            token=token,
            payload={"entity_id": entity_id},
        )

    async def rename_schedule(self, ws: WebSocket, item: Mapping[str, Any], name: str) -> None:
        days = {day: item.get(day, []) for day in DAYS}
        await ws.call(
            "schedule/update",
            schedule_id=item["id"],
            name=name,
            icon=item.get("icon") or SCHEDULE_ICON,
            **days,
        )

    # --- 8. Met.no
    async def ensure_weather(self, ws: WebSocket, token: str) -> None:
        """Met.no for the rounded ``weather`` setting, as concept section 5.7 says.

        The bootstrap's own entry is the one titled ``MET_TITLE``. It is made through the
        integration's config flow and then given that title; the integration keeps a title it
        did not generate when its options change, so the entry stays recognisable. Its location
        is never moved: the entity's unique ID comes from the location (met/weather.py), so a
        move would register a second entity and leave ``weather.cave_outdoor`` behind. A new
        location therefore means removing the entry, which removes its entity, and making it
        again. Its values tell whether the bootstrap stored them (two decimals, a multiple of
        10 m) or someone moved the entry on the map, which is left and reported. Entries with
        another title were added by hand and are only reported. Nothing printed is more precise
        than the rounded values.
        """
        wanted = self.settings.weather
        entries = [e for e in await self.entries(token, MET) if e.get("source") != "ignore"]
        own = [entry for entry in entries if entry.get("title") == MET_TITLE]
        if wanted is None:
            if not own:
                self.out.unchanged(
                    "no weather location in .env (CAVE_WEATHER_LOCATION): the bootstrap has no "
                    "Met.no entry, and sends nothing to Met.no"
                )
            for entry in own:
                await self.remove_met(token, entry)
                self.out.changed(
                    f"removed the Met.no entry {MET_TITLE!r}: CAVE_WEATHER_LOCATION is empty, so "
                    "it no longer asks Met.no"
                )
        elif len(own) > 1:
            self.out.warn(
                f"{len(own)} Met.no entries are titled {MET_TITLE!r}, the title by which the "
                "bootstrap knows its own, so it cannot tell which is its own and leaves them all. "
                "Remove all but one under Settings, Devices & services, Met.no (or all, and the "
                "next ./cave bootstrap makes its own again)"
            )
        elif own:
            await self.check_met(ws, token, own[0], wanted)
        else:
            await self.create_met(ws, token, wanted)
        by_hand = len(entries) - len(own)
        if by_hand:
            one = by_hand == 1
            self.out.warn(
                f"{by_hand} Met.no {'entry' if one else 'entries'} in Home Assistant "
                f"{'was' if one else 'were'} not made by ./cave bootstrap (another title than "
                f"{MET_TITLE!r}) and {'is' if one else 'are'} left alone: each sends the "
                "location it was given, or Home Assistant's home location, to Met.no, not rounded "
                "by the bootstrap. If that should not happen, remove it under Settings, Devices & "
                f"services, Met.no ({WEATHER_GUIDE})"
            )

    async def create_met(self, ws: WebSocket, token: str, wanted: Weather) -> None:
        """Make the bootstrap's own entry for ``wanted``, title it, and name its entity."""
        try:
            result = await self.run_flow(token, MET, {"user": wanted.form()})
        except FlowError as error:
            if error.errors.get("base") == "already_configured":
                self.out.warn(
                    f"Met.no is not set up for CAVE_WEATHER_LOCATION ({wanted}): Home Assistant "
                    "refused it as already_configured, because a Met.no entry that ./cave "
                    "bootstrap did not make sits at that rounded location. That entry is left "
                    "alone and gives the weather instead, under its own entity ID. To have the "
                    "bootstrap's own, remove it under Settings, Devices & services, Met.no, and "
                    "run ./cave bootstrap again"
                )
                return
            self.out.warn(
                f"Met.no could not be set up for CAVE_WEATHER_LOCATION ({wanted}): {error}. The "
                "heating does not need it; the next ./cave bootstrap tries again"
            )
            return
        entry_id = str(result["result"]["entry_id"])
        await ws.call("config_entries/update", entry_id=entry_id, title=MET_TITLE)
        self.out.changed(f"set up Met.no as {MET_TITLE!r} for the rounded location {wanted}")
        await self.name_weather_entity(ws, token, entry_id, wanted)

    async def check_met(
        self, ws: WebSocket, token: str, entry: Mapping[str, Any], wanted: Weather
    ) -> None:
        """The bootstrap's own entry exists: keep it, make it again for a new location, or
        leave it when it was moved by hand."""
        entry_id = str(entry["entry_id"])
        stored = await self.met_location(token, entry_id)
        if stored is None:
            self.out.warn(
                f"could not read the location of the Met.no entry {MET_TITLE!r} from Home "
                "Assistant, so it is left as it is; the next ./cave bootstrap looks again"
            )
        elif stored == wanted:
            self.out.unchanged(f"Met.no is set up as {MET_TITLE!r} for {wanted}")
            await self.name_weather_entity(ws, token, entry_id, wanted)
        elif stored.is_rounded:
            await self.remove_met(token, entry)
            self.out.changed(
                f"removed the Met.no entry {MET_TITLE!r} for {stored}, because "
                "CAVE_WEATHER_LOCATION changed; it is made again for the new location"
            )
            await self.create_met(ws, token, wanted)
        else:
            self.out.warn(
                f"the Met.no entry {MET_TITLE!r} was moved by hand on Home Assistant's map (its "
                "location has more than two decimals, or its elevation is not a multiple of "
                "10 m), so it sends that location to Met.no, not rounded. The move also left "
                f"{WEATHER_ENTITY} without its entity, so the outdoor temperature is unavailable "
                "and the summer mode switches nothing. The bootstrap leaves it. To put it right, "
                "remove the entry under Settings, Devices & services, Met.no, and run "
                f"./cave bootstrap again: it makes the entry for CAVE_WEATHER_LOCATION, rounded "
                f"({WEATHER_GUIDE})"
            )

    async def remove_met(self, token: str, entry: Mapping[str, Any]) -> None:
        """Remove a Met.no entry; Home Assistant removes its entity and device with it."""
        await self.api.expect(
            "DELETE",
            f"/api/config/config_entries/entry/{entry['entry_id']}",
            f"removing the Met.no entry {MET_TITLE!r}",
            token=token,
        )

    async def met_location(self, token: str, entry_id: str) -> Weather | None:
        """The location and elevation a Met.no entry sends; ``None`` when they cannot be read.

        No API returns an entry's data, and Met.no's diagnostics leave out the location. The
        integration's options form shows the entry's own data as its suggested values
        (met/config_flow.py, MetOptionsFlowHandler), so the form is opened and closed again
        without an answer, which changes nothing: only an answered form moves an entry. (Home
        Assistant's storage file has the data too, but writes a change only after a delay.)
        """
        reply = await self.api.request(
            "POST",
            "/api/config/config_entries/options/flow",
            token=token,
            payload={"handler": entry_id, "show_advanced_options": False},
        )
        if reply.status != 200 or not isinstance(reply.body, dict):
            return None
        if reply.body.get("flow_id"):
            await self.api.request(
                "DELETE",
                f"/api/config/config_entries/options/flow/{reply.body['flow_id']}",
                token=token,
            )
        fields = {
            item.get("name"): (item.get("description") or {}).get("suggested_value")
            for item in reply.body.get("data_schema") or []
            if isinstance(item, dict)
        }
        location = fields.get("location")
        if not isinstance(location, dict):
            return None
        values = [location.get("latitude"), location.get("longitude"), fields.get("elevation")]
        numbers = [v for v in values if isinstance(v, int | float) and not isinstance(v, bool)]
        if len(numbers) != len(values):
            return None
        return Weather(*(float(number) for number in numbers))

    async def met_state(self, token: str, entry_id: str) -> str | None:
        """Wait up to ``entry_timeout`` for this one Met.no entry to be loaded.

        Returns ``None`` once it is, else its state then. Only this entry counts: an entry added
        by hand that does not load is not the bootstrap's business.
        """
        deadline = time.monotonic() + self.settings.entry_timeout
        while True:
            entry = next(
                (e for e in await self.entries(token, MET) if e.get("entry_id") == entry_id),
                None,
            )
            if entry is None:
                return "missing"
            if entry.get("state") == "loaded":
                return None
            if entry.get("disabled_by"):
                return "disabled"
            if time.monotonic() >= deadline:
                return str(entry.get("state"))
            await asyncio.sleep(POLL_INTERVAL)

    async def name_weather_entity(
        self, ws: WebSocket, token: str, entry_id: str, wanted: Weather
    ) -> None:
        """Wait for the entry to load, then make sure its entity is ``WEATHER_ENTITY``.

        Met.no names the entity after the entry's title when the entry is set up
        (met/weather.py, the device's name): ``weather.met_no_…`` when it loads at once, before
        the bootstrap sets the title; ``weather.cave_system_met_no`` when it loads later. Either
        is renamed. While Met.no cannot be reached the entry is not loaded and has no entity yet;
        that is said, and the next run names it.
        """
        state = await self.met_state(token, entry_id)
        if state is not None:
            self.out.warn(
                f"the Met.no entry {MET_TITLE!r} is {state}, not loaded, after "
                f"{self.settings.entry_timeout:.0f} s: Met.no cannot be reached, or does not "
                "answer. Home Assistant keeps trying by itself; meanwhile the outdoor temperature "
                "is unavailable. The heating does not need it"
            )
        registry = await ws.call("config/entity_registry/list")
        mine = next(
            (
                e
                for e in registry
                if e.get("config_entry_id") == entry_id
                and e.get("platform") == MET
                and e.get("unique_id") == wanted.unique_id
            ),
            None,
        )
        if mine is None:
            self.out.warn(
                f"Met.no's entity does not exist yet, so it is not named {WEATHER_ENTITY}; it "
                "appears once Met.no answers, and the next ./cave bootstrap names it"
            )
            return
        current = str(mine["entity_id"])
        if current == WEATHER_ENTITY:
            self.out.unchanged(f"Met.no's entity is {WEATHER_ENTITY}")
            return
        state_reply = await self.api.request("GET", f"/api/states/{WEATHER_ENTITY}", token=token)
        if state_reply.status == 200 or any(e.get("entity_id") == WEATHER_ENTITY for e in registry):
            self.out.warn(
                f"{WEATHER_ENTITY} belongs to another entity, so Met.no's entity keeps the ID "
                f"{current}. Rename or remove the other one under Settings, Devices & services, "
                "Entities, then run ./cave bootstrap again"
            )
            return
        await ws.call(
            "config/entity_registry/update", entity_id=current, new_entity_id=WEATHER_ENTITY
        )
        self.out.changed(f"named Met.no's entity {WEATHER_ENTITY} (it was {current})")

    # --- everything
    async def run(self) -> None:
        out = self.out
        out.say(f"Home Assistant at {self.settings.url}")
        done = await self.onboarding_status()
        stored = await self.inspect_token(self.read_token_file())
        complete = all(done.get(step) for step in ONBOARDING_STEPS)
        session = (
            Session(str(stored.value))
            if complete and stored.usable
            else await self.open_session(user_step_done=bool(done.get("user")))
        )
        try:
            if done.get("user"):
                out.unchanged(f"the owner account exists (login {self.settings.owner.username!r})")
            await self.wait_running(session.access_token)
            async with WebSocket(self.session, self.settings.url, session.access_token) as ws:
                await self.core_settings(ws, session.access_token)
                onboarded_now = await self.finish_onboarding(done, session.access_token)
                await self.ensure_token(ws, stored)
                await self.ensure_mqtt(session.access_token)
                await self.ensure_schedules(ws, session.access_token)
                await self.ensure_switches(ws, session.access_token)
                await self.ensure_shelly(session.access_token)
                await self.ensure_midea(session.access_token)
                await self.ensure_helpers(session.access_token)
                await self.remove_onboarding_integrations(session.access_token, onboarded_now)
                await self.remove_onboarding_areas(ws)
                await self.ensure_weather(ws, session.access_token)
                await self.ensure_fritz(ws, session.access_token)
        finally:
            await self.close_session(session)


def resolve_address(host: str) -> str:
    """An IPv4 address for ``host``, as fritz/config_flow.py compares hosts (gethostbyname)."""
    return socket.gethostbyname(host)


def _user_name(value: str | None) -> str | None:
    """A user name as Home Assistant stores and compares it: stripped and case-folded
    (``auth/providers/homeassistant.py``, ``Data.normalize_username``)."""
    return value.strip().casefold() if value is not None else None


def _is_slug(value: str) -> bool:
    return all(c.isascii() and (c.islower() or c.isdigit() or c == "_") for c in value)


def write_token_file(path: Path, token: str) -> None:
    """Replace the token file atomically: mode 0600, owned by the owner of its directory.

    ``cave init`` creates the directory as the user who runs ``./cave``. Inside the container this
    runs as root, which may give the file away; the directory's owner is the right one with
    rootful and rootless Docker alike, because both see the directory through the same mapping.
    """
    directory = path.parent
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    owner = directory.stat()
    fd, temporary = tempfile.mkstemp(dir=directory, prefix=".token-")
    try:
        os.fchmod(fd, 0o600)
        if (os.fstat(fd).st_uid, os.fstat(fd).st_gid) != (owner.st_uid, owner.st_gid):
            os.fchown(fd, owner.st_uid, owner.st_gid)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(token + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


async def bootstrap(settings: Settings, out: Output) -> None:
    async with aiohttp.ClientSession() as session:
        await Bootstrap(settings, session, out).run()


def finish(out: Output, failure: BootstrapError | None = None) -> int:
    """Print the closing line of a run and return its exit status (see the module docstring).

    A run that left something out never ends with "nothing to change": its last line says what
    is missing, why, where the guide says what to change, and that the next run looks again.
    """
    if failure is not None:
        out.say(f"bootstrap failed: {failure}")
        return EXIT_FAILED
    changes = f"{len(out.changes)} change(s)" if out.changes else "no change"
    presence = ""
    if out.presence_missing is not None:
        presence = (
            "; presence from the FRITZ!Box is not set up either: "
            f"{PRESENCE_MISSING[out.presence_missing]}"
        )
    if out.smarthome_problem is not None:
        out.say(
            f"bootstrap failed: everything else is done ({changes}), but FRITZ!SmartHome is not "
            f"set up: {out.smarthome_problem}{presence}. What to check in the FRITZ!Box: "
            f"{FRITZ_GUIDE}. The next `./cave bootstrap` tries again."
        )
        return EXIT_SMARTHOME
    if out.presence_missing is not None:
        out.say(
            f"bootstrap: done, {changes}, but presence from the FRITZ!Box is not set up: "
            f"{PRESENCE_MISSING[out.presence_missing]}. What to change in the FRITZ!Box: "
            f"{FRITZ_GUIDE}. The next `./cave bootstrap` looks again."
        )
        return out.presence_missing
    if out.changes:
        out.say(f"bootstrap: done, {changes}")
    else:
        out.say("bootstrap: done, nothing to change")
    return EXIT_DONE


async def run_bootstrap(settings: Settings, out: Output) -> int:
    """One run with its closing line; returns the exit status."""
    try:
        await bootstrap(settings, out)
    except BootstrapError as error:
        return finish(out, error)
    return finish(out)


def main(stdin: TextIO | None = None, stdout: TextIO | None = None) -> int:
    stdin = stdin if stdin is not None else sys.stdin
    try:
        raw = json.loads(stdin.read())
        if not isinstance(raw, dict):
            raise BootstrapError("the settings on standard input are not a JSON object")
        settings = Settings.from_json(raw)
    except (ValueError, BootstrapError) as error:
        print(f"bootstrap: cannot read the settings: {error}", file=stdout or sys.stdout)
        return EXIT_SETTINGS
    return asyncio.run(run_bootstrap(settings, Output(settings.secrets, stdout)))


if __name__ == "__main__":
    sys.exit(main())
