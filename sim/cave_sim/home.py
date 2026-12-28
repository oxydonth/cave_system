"""The description of a simulated home, as read from a ``home.yaml``.

::

    outdoor_temperature: 5.0          # optional, °C
    heat_hours: "05:00-23:00"         # optional: when the building's boiler heats, local time;
                                      # outside them an open valve brings no heat (default: always)
    zigbee2mqtt:                      # optional
      passive_timeout_minutes: 1500   # until a silent battery device is unavailable
      device_options: {}              # Zigbee2MQTT's device_options; default: this project's
    fritzbox:                         # optional
      report_delay: 0                 # seconds before a new setpoint is reported; 0 = at once
      window_target: unchanged        # what tsoll shows during window detection: unchanged or off
      locked_command: refuse          # sethkrtsoll while locked: refuse (HTTP 400) or ignore
      power_refresh: 120              # seconds between two readings of a plug's power, 1 to 600
    fritz_plugs:                      # optional: FRITZ! smart plugs with a washing machine or a
                                      # dryer behind each (work package 55, cave_sim.fritz.cycles)
      - name: Waschmaschine           # the FRITZ! device name; the entity IDs follow it
        model: FRITZ!Smart Energy 200 # or FRITZ!Smart Energy 201 (no temperature)
        ain: "11657 0000001"          # optional; derived from the name otherwise
        standby: 0.5                  # optional: W the machine draws while no cycle runs
        "on": true                    # optional: the switch at the start
    rooms:
      - id: living_room               # used by the control API
        name: Wohnzimmer
        temperature: 19.0             # optional start values
        humidity: 50
        heating_per_hour: 2.0         # optional room model rates, see cave_sim.room
        loss_per_hour: 0.1
        window_loss_per_hour: 2.0
        radiator_bias: 2.0            # optional: K a thermostat's own sensor reads above this room
                                      # beside a fully open radiator, 0 to 15
        devices:
          - model: TRV-ZBT            # a Zigbee model, "FRITZ!Smart Thermo 302", "FRITZ!Smart
                                      # Control 440" (room sensor) or "FRITZ!Smart Control 350"
                                      # (window contact)
            name: Wohnzimmer Heizung Fenster   # Zigbee2MQTT friendly name or FRITZ! device name
            ieee: "0x..."             # optional, Zigbee only; derived from the name otherwise
            ain: "13979 0000001"      # optional, FRITZ! only; derived from the name otherwise
            external_sensor: Wohnzimmer  # optional, FRITZ!Smart Thermo 302 only: the name of a
                                      # FRITZ!Smart Control 440 in this room, for the box's
                                      # automatic offset (cave_sim.fritz.box)
            sensor_bias: 1.5          # optional, FRITZ!Smart Thermo 302 only: K its own sensor
                                      # reads above the room besides the radiator's warmth

    garage_door:                      # optional: a Shelly 1 Gen4 on a Hörmann SupraMatic E series 2
      name: Garage                    # the Shelly's device name; the entity IDs follow it
      mac: "A0B1C2D3E4F5"             # optional; derived from the name otherwise
      password: null                  # optional: the device password (authentication on)
      travel_time: 15                 # seconds from one end position to the other; at most 60
      open: false                     # where the door starts: closed (default) or open
      locked: false                   # the door's bolt: a locked door does not move
      contact: none                   # none, wire_broken, stuck_closed or magnet_shifted
      opens_after_power_cut: true     # the first impulse after a power cut opens
      shelly_powered_by_opener: true  # the opener's power cut is the Shelly's too
      shelly:                         # the Shelly's settings; one left out keeps the device's
        input_type: switch            # switch or button
        input_invert: false
        in_mode: detached             # follow, flip, detached, activate or momentary
        initial_state: "off"          # off, on, restore_last or match_input
        auto_off: true
        auto_off_delay: 1             # seconds

    plugs:                            # optional: Shelly Plug M Gen3 plugs with a lamp each
      - name: Wohnzimmer Lampe        # the plug's device name; the entity IDs follow it
        mac: "02CA0E0000A1"           # optional; derived from the name otherwise
        password: null                # optional: the device password (authentication on)
        power: 7.5                    # optional: the lamp's watts while on, 0 to 3000
        "on": false                   # optional: the relay at the start
        initial_state: "off"          # optional: off (default), on or restore_last

    outdoor_sensor:                   # optional: an outdoor temperature sensor (cave_sim.outdoor)
      name: Outdoor                   # its device's name; entity: sensor.<object ID>_temperature

    portasplit:                       # optional: a Midea PortaSplit (cave_sim.midea)
      room: bedroom                   # the room it stands in and cools
      device_id: 151732606125024      # optional; the appliance ID, derived from the room otherwise
      mac: "02CA0E000024"             # optional; derived from the appliance ID otherwise
      token: "<128 hex digits>"       # optional; derived from the appliance ID otherwise
      key: "<64 hex digits>"          # optional; derived from the appliance ID otherwise
      model: "00000Q16"               # optional; the model code its serial number carries
      subtype: 44204                  # optional
      power: false                    # how it starts: on or off, its mode and its target
      mode: cool
      target: 24
      settings:                       # its behaviour: cave_sim.midea.unit.UnitSettings
        variant: portasplit           # portasplit, or portasplit_cool (no heat)
    allocators:                       # optional: QUNDIS Q caloric 5.5 in C mode (cave_sim.wmbus)
      interval: 450                   # seconds between two telegrams of each device
      devices:                        # the home's own allocators
        - serial: "90000004"          # eight digits, invented
          installed: 2026-01-01       # it counts from this day on
          reference_date: "12-31"     # optional, "MM-DD"
          units_per_day: 10           # optional, on a January day (cave_sim.wmbus.allocator)
          key: "00112233445566778899AABBCCDDEEFF"   # optional: encrypted (OMS mode 5)
      neighbours:                     # devices of other flats in range, the same keys
        - serial: "91000001"
          manufacturer: QDS           # optional; another make's flag, with an own serial too

A device's ID in the control API is its name in lower case with runs of whitespace replaced by an
underscore, which for a Zigbee device is also the start of its entity IDs. The outdoor sensor's
object ID is its name in lower case, accents dropped, every other run of characters an underscore
(``object_id_from_name``); it publishes the home's ``outdoor_temperature``. A plug's ID in the
control API, its slug, is made from its name by the same rule, which is how Home Assistant makes
the start of its entity IDs (``Wohnzimmer Lampe``: ``switch.wohnzimmer_lampe``).
"""

import hashlib
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Final, Literal, cast

import yaml

from cave_sim.midea.unit import MODES, UnitSettings, settings_from_dict
from cave_sim.room import RADIATOR_BIAS, RoomParameters
from cave_sim.shelly.device import ShellySettings
from cave_sim.shelly.door import (
    CONTACT_FAULTS,
    DEFAULT_TRAVEL_TIME,
    ContactFault,
    check_travel_time,
)
from cave_sim.shelly.plug import (
    DEFAULT_LOAD,
    PLUG_INITIAL_STATES,
    PlugInitialState,
    PlugSettings,
    check_load,
)
from cave_sim.wmbus.allocator import DEFAULT_INTERVAL, AllocatorSpec
from cave_sim.zigbee.models import MODELS

FRITZ_THERMO_302: Final = "FRITZ!Smart Thermo 302"
FRITZ_CONTROL_440: Final = "FRITZ!Smart Control 440"
FRITZ_CONTROL_350: Final = "FRITZ!Smart Control 350"
FRITZ_MODELS: Final = (FRITZ_THERMO_302, FRITZ_CONTROL_440, FRITZ_CONTROL_350)
# The smart plugs with a power meter (work package 55): not in a room, in ``fritz_plugs``.
FRITZ_ENERGY_200: Final = "FRITZ!Smart Energy 200"
FRITZ_ENERGY_201: Final = "FRITZ!Smart Energy 201"
FRITZ_PLUG_MODELS: Final = (FRITZ_ENERGY_200, FRITZ_ENERGY_201)
# Invented firmware versions; which one a real plug reports is not known here.
FRITZ_PLUG_FIRMWARE: Final = {FRITZ_ENERGY_200: "04.27", FRITZ_ENERGY_201: "05.04"}

type Family = Literal["zigbee", "fritz"]
type WindowTarget = Literal["unchanged", "off"]
type LockedCommand = Literal["refuse", "ignore"]
WINDOW_TARGETS: Final = ("unchanged", "off")
LOCKED_COMMANDS: Final = ("refuse", "ignore")
RADIATOR_BIAS_MAX: Final = 15.0  # K


class HomeError(ValueError):
    """The home description is invalid."""


def device_id_from_name(name: str) -> str:
    """The control-API ID of a device: Zigbee2MQTT's object ID rule applied to its name."""
    return re.sub(r"\s+", "_", name).lower()


def object_id_from_name(name: str) -> str:
    """The outdoor sensor's object ID, the start of its entity ID: the name in lower case,
    accents dropped, every run of other characters an underscore (``Terrasse Süd`` becomes
    ``terrasse_sud``)."""
    text = unicodedata.normalize("NFKD", name.replace("ß", "ss")).encode("ascii", "ignore")
    return re.sub(r"[^a-z0-9]+", "_", text.decode().lower()).strip("_")


def _digest(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()


@dataclass(frozen=True)
class DeviceSpec:
    """One device of the home."""

    model: str
    name: str
    ieee: str = ""
    ain: str = ""
    # FRITZ!Smart Thermo 302 only: the name of the FRITZ!Smart Control 440 in its room that the
    # box's automatic offset uses, and how much its own sensor reads above the room besides the
    # radiator's warmth (K).
    external_sensor: str = ""
    sensor_bias: float = 0.0

    @property
    def family(self) -> Family:
        """``zigbee`` for the Zigbee2MQTT stand-in, ``fritz`` for the fake FRITZ!Box."""
        return "fritz" if self.model in FRITZ_MODELS else "zigbee"

    @property
    def device_id(self) -> str:
        """The ID used by the control API."""
        return device_id_from_name(self.name)

    @property
    def ieee_address(self) -> str:
        """The IEEE address; derived from the name unless given."""
        return self.ieee or f"0x{_digest(self.name)[:16]}"

    @property
    def ain_or_default(self) -> str:
        """The FRITZ! actor identification number; derived from the name unless given."""
        if self.ain:
            return self.ain
        number = int(_digest(self.name)[:8], 16) % 10_000_000
        return f"13979 {number:07d}"


@dataclass(frozen=True)
class RoomSpec:
    """One room and its devices."""

    room_id: str
    name: str
    temperature: float = 19.0
    humidity: float = 50.0
    parameters: RoomParameters = field(default_factory=RoomParameters)
    devices: tuple[DeviceSpec, ...] = ()
    radiator_bias: float = RADIATOR_BIAS


@dataclass(frozen=True)
class FritzBoxSpec:
    """Behaviour of the fake FRITZ!Box."""

    report_delay: float = 0.0
    window_target: WindowTarget = "unchanged"
    locked_command: LockedCommand = "refuse"
    # Seconds between two refreshes of a plug's power and energy (concept section 17.2).
    power_refresh: float = 120.0


@dataclass(frozen=True)
class FritzPlugSpec:
    """A FRITZ!Smart Energy 200 or 201 with a washing machine or a dryer behind it."""

    name: str
    model: str = FRITZ_ENERGY_200
    ain: str = ""
    standby: float = 0.5  # W the machine draws while no cycle runs
    on: bool = True  # the switch at the start

    @property
    def device_id(self) -> str:
        """Its ID in the control API."""
        return device_id_from_name(self.name)

    @property
    def ain_or_default(self) -> str:
        """The FRITZ! actor identification number; derived from the name unless given."""
        if self.ain:
            return self.ain
        number = int(_digest(f"fritz-plug:{self.name}")[:8], 16) % 10_000_000
        return f"11657 {number:07d}"

    @property
    def firmware(self) -> str:
        """The firmware version it reports."""
        return FRITZ_PLUG_FIRMWARE[self.model]


@dataclass(frozen=True)
class Zigbee2MqttSpec:
    """Zigbee2MQTT settings of the stand-in."""

    passive_timeout_minutes: float = 1500.0
    # Zigbee2MQTT's ``device_options``; None means the ones this project sets in compose.yaml
    # (``cave_sim.zigbee.discovery.project_device_options``).
    device_options: Mapping[str, Any] | None = field(default=None, hash=False)


@dataclass(frozen=True)
class GarageDoorSpec:
    """The garage door: the opener and its door, and the Shelly 1 Gen4 wired to it."""

    name: str = "Garage"
    mac: str = ""
    password: str | None = None
    travel_time: float = DEFAULT_TRAVEL_TIME
    open: bool = False
    locked: bool = False
    contact: ContactFault = "none"
    opens_after_power_cut: bool = True
    shelly_powered_by_opener: bool = True
    shelly: ShellySettings = field(default_factory=ShellySettings)

    @property
    def mac_address(self) -> str:
        """The Shelly's MAC: 12 upper-case hex digits, derived from the name unless given."""
        return (self.mac or _digest(f"shelly:{self.name}")[:12]).upper()


@dataclass(frozen=True)
class PlugSpec:
    """A Shelly Plug M Gen3 with a lamp behind it (concept section 18)."""

    name: str
    mac: str = ""
    password: str | None = None
    power: float = DEFAULT_LOAD
    on: bool = False
    initial_state: PlugInitialState = "off"

    @property
    def slug(self) -> str:
        """Its ID in the control API, and the start of its entity IDs in Home Assistant."""
        return object_id_from_name(self.name)

    @property
    def mac_address(self) -> str:
        """12 upper-case hex digits; derived from the name unless given, locally administered."""
        return (self.mac or "02" + _digest(f"shelly-plug:{self.name}")[:10]).upper()

    @property
    def settings(self) -> PlugSettings:
        return PlugSettings(initial_state=self.initial_state)


@dataclass(frozen=True)
class OutdoorSensorSpec:
    """The simulated outdoor temperature sensor (concept section 5.7), and beside it the outdoor
    humidity sensor where ``humidity`` is given (section 5.14)."""

    name: str = "Outdoor"
    humidity: float | None = None

    @property
    def object_id(self) -> str:
        """The start of its entity ID, ``sensor.<object ID>_temperature``."""
        return object_id_from_name(self.name)


DEFAULT_PORTASPLIT_MODEL: Final = "00000Q16"
DEFAULT_PORTASPLIT_SUBTYPE: Final = 44204


@dataclass(frozen=True)
class PortaSplitSpec:
    """A Midea PortaSplit: who it is on the network, where it stands and how it behaves.

    The identity is invented. Without ``device_id``, ``mac``, ``token`` or ``key`` they are
    derived from the room, so that one home's unit keeps them.
    """

    room: str
    device_id: int = 0
    mac: str = ""
    token: str = ""
    key: str = ""
    model: str = DEFAULT_PORTASPLIT_MODEL
    subtype: int = DEFAULT_PORTASPLIT_SUBTYPE
    power: bool = False
    mode: str = "cool"
    target: float = 24.0
    settings: UnitSettings = field(default_factory=UnitSettings)

    @property
    def appliance_id(self) -> int:
        """The appliance ID: what discovery reports and the config flow asks for."""
        return self.device_id or 150_000_000_000_000 + int(_digest(f"midea:{self.room}")[:10], 16)

    @property
    def mac_address(self) -> str:
        """12 lower-case hex digits, as the client reports a MAC address."""
        return (self.mac or "02" + _digest(f"midea-mac:{self.appliance_id}")[:10]).lower()

    @property
    def token_hex(self) -> str:
        """The unit's 64-byte token, as the config flow takes it."""
        return self.token or hashlib.sha512(f"token:{self.appliance_id}".encode()).hexdigest()

    @property
    def key_hex(self) -> str:
        """The unit's 32-byte key, as the config flow takes it."""
        return self.key or hashlib.sha256(f"key:{self.appliance_id}".encode()).hexdigest()

    @property
    def serial_number(self) -> str:
        """32 characters: a manufacturer code, the model at positions 9 to 16, the MAC address."""
        return f"0000AC000{self.model}{self.mac_address.upper()}000"


@dataclass(frozen=True)
class AllocatorsSpec:
    """The simulated allocators and their neighbours (work package 30)."""

    devices: tuple[AllocatorSpec, ...]
    neighbours: tuple[AllocatorSpec, ...] = ()
    interval: float = DEFAULT_INTERVAL


@dataclass(frozen=True)
class HomeSpec:
    """A whole simulated home."""

    rooms: tuple[RoomSpec, ...]
    outdoor_temperature: float = 5.0
    fritzbox: FritzBoxSpec = field(default_factory=FritzBoxSpec)
    zigbee2mqtt: Zigbee2MqttSpec = field(default_factory=Zigbee2MqttSpec)
    garage_door: GarageDoorSpec | None = None
    plugs: tuple[PlugSpec, ...] = ()
    fritz_plugs: tuple[FritzPlugSpec, ...] = ()
    outdoor_sensor: OutdoorSensorSpec | None = None
    portasplit: PortaSplitSpec | None = None
    allocators: AllocatorsSpec | None = None
    heat_hours: tuple[int, int] | None = None
    """When the building's boiler gives heat, as minutes after local midnight, the start before
    the end (work package 38); outside them an open valve brings nothing. ``None``: always."""

    def heats(self, moment: datetime) -> bool:
        """Whether the boiler gives heat at ``moment`` (an aware time, read in its own zone)."""
        if self.heat_hours is None:
            return True
        minute = moment.hour * 60 + moment.minute
        return self.heat_hours[0] <= minute < self.heat_hours[1]

    def devices(self) -> list[tuple[RoomSpec, DeviceSpec]]:
        """Every device with its room."""
        return [(room, device) for room in self.rooms for device in room.devices]


def _number(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise HomeError(f"{where}: expected a number, got {value!r}")
    return float(value)


def _string(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise HomeError(f"{where}: expected a non-empty string, got {value!r}")
    return value


def _mapping(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise HomeError(f"{where}: expected a mapping")
    return value


def _parse_device(raw: Any, where: str) -> DeviceSpec:
    data = _mapping(raw, where)
    unknown = set(data) - {"model", "name", "ieee", "ain", "external_sensor", "sensor_bias"}
    if unknown:
        raise HomeError(f"{where}: unknown keys {sorted(unknown)}")
    model = _string(data.get("model"), f"{where}.model")
    if model not in FRITZ_MODELS and model not in MODELS:
        known = ", ".join([*MODELS, *FRITZ_MODELS])
        raise HomeError(f"{where}.model: {model!r} is not simulated; known models: {known}")
    for key in ("external_sensor", "sensor_bias"):
        if key in data and model != FRITZ_THERMO_302:
            raise HomeError(f"{where}.{key}: only for a {FRITZ_THERMO_302}")
    spec = DeviceSpec(
        model=model,
        name=_string(data.get("name"), f"{where}.name"),
        ieee=str(data.get("ieee", "")),
        ain=str(data.get("ain", "")),
        external_sensor=(
            _string(data["external_sensor"], f"{where}.external_sensor")
            if "external_sensor" in data
            else ""
        ),
        sensor_bias=_number(data.get("sensor_bias", 0.0), f"{where}.sensor_bias"),
    )
    if spec.ieee and not re.fullmatch(r"0x[0-9a-f]{16}", spec.ieee):
        raise HomeError(f"{where}.ieee: expected 0x and 16 lower-case hex digits")
    return spec


def _parse_room(raw: Any, where: str) -> RoomSpec:
    data = _mapping(raw, where)
    allowed = {
        "id",
        "name",
        "temperature",
        "humidity",
        "heating_per_hour",
        "loss_per_hour",
        "window_loss_per_hour",
        "radiator_bias",
        "devices",
    }
    unknown = set(data) - allowed
    if unknown:
        raise HomeError(f"{where}: unknown keys {sorted(unknown)}")
    room_id = _string(data.get("id"), f"{where}.id")
    if not re.fullmatch(r"[a-z0-9_]+", room_id):
        raise HomeError(f"{where}.id: use lower-case letters, digits and underscores")
    defaults = RoomParameters()
    parameters = RoomParameters(
        heating_per_hour=_number(
            data.get("heating_per_hour", defaults.heating_per_hour), f"{where}.heating_per_hour"
        ),
        loss_per_hour=_number(
            data.get("loss_per_hour", defaults.loss_per_hour), f"{where}.loss_per_hour"
        ),
        window_loss_per_hour=_number(
            data.get("window_loss_per_hour", defaults.window_loss_per_hour),
            f"{where}.window_loss_per_hour",
        ),
    )
    radiator_bias = _number(data.get("radiator_bias", RADIATOR_BIAS), f"{where}.radiator_bias")
    if not 0.0 <= radiator_bias <= RADIATOR_BIAS_MAX:
        raise HomeError(f"{where}.radiator_bias: from 0 to {RADIATOR_BIAS_MAX:g} K")
    devices_raw = data.get("devices", [])
    if not isinstance(devices_raw, list):
        raise HomeError(f"{where}.devices: expected a list")
    devices = tuple(
        _parse_device(device, f"{where}.devices[{index}]")
        for index, device in enumerate(devices_raw)
    )
    room_sensors = {device.name for device in devices if device.model == FRITZ_CONTROL_440}
    for index, device in enumerate(devices):
        if device.external_sensor and device.external_sensor not in room_sensors:
            raise HomeError(
                f"{where}.devices[{index}].external_sensor: {device.external_sensor!r} is not "
                f"the name of a {FRITZ_CONTROL_440} in this room"
            )
    return RoomSpec(
        room_id=room_id,
        name=_string(data.get("name", room_id), f"{where}.name"),
        temperature=_number(data.get("temperature", 19.0), f"{where}.temperature"),
        humidity=_number(data.get("humidity", 50.0), f"{where}.humidity"),
        parameters=parameters,
        devices=devices,
        radiator_bias=radiator_bias,
    )


def _flag(value: Any, where: str) -> bool:
    if not isinstance(value, bool):
        raise HomeError(f"{where}: expected true or false, got {value!r}")
    return value


def _choice(value: Any, choices: tuple[str, ...], where: str) -> str:
    if value not in choices:
        raise HomeError(f"{where}: one of {', '.join(choices)}, got {value!r}")
    return str(value)


def parse_shelly_settings(raw: Any, where: str) -> ShellySettings:
    """The ``shelly:`` block of a garage door (also what the control API takes)."""
    data = _mapping(raw, where)
    keys = {"input_type", "input_invert", "in_mode", "initial_state", "auto_off", "auto_off_delay"}
    unknown = set(data) - keys
    if unknown:
        raise HomeError(f"{where}: unknown keys {sorted(unknown)}")
    initial: Any = data.get("initial_state")
    if isinstance(initial, bool):
        # YAML 1.1 reads an unquoted off and on as booleans.
        initial = "on" if initial else "off"
    settings = ShellySettings(
        input_type=data.get("input_type"),
        input_invert=(
            None
            if data.get("input_invert") is None
            else _flag(data["input_invert"], f"{where}.input_invert")
        ),
        in_mode=data.get("in_mode"),
        initial_state=initial,
        auto_off=None
        if data.get("auto_off") is None
        else _flag(data["auto_off"], f"{where}.auto_off"),
        auto_off_delay=(
            None
            if data.get("auto_off_delay") is None
            else _number(data["auto_off_delay"], f"{where}.auto_off_delay")
        ),
    )
    try:
        settings.validate()
    except ValueError as error:
        raise HomeError(f"{where}: {error}") from None
    return settings


def _parse_garage_door(raw: Any) -> GarageDoorSpec:
    where = "garage_door"
    data = _mapping(raw, where)
    keys = {
        "name",
        "mac",
        "password",
        "travel_time",
        "open",
        "locked",
        "contact",
        "opens_after_power_cut",
        "shelly_powered_by_opener",
        "shelly",
    }
    unknown = set(data) - keys
    if unknown:
        raise HomeError(f"{where}: unknown keys {sorted(unknown)}")
    defaults = GarageDoorSpec()
    mac = str(data.get("mac", ""))
    if mac and not re.fullmatch(r"[0-9A-Fa-f]{12}", mac):
        raise HomeError(f"{where}.mac: expected 12 hex digits without separators")
    password = data.get("password")
    if password is not None and (not isinstance(password, str) or not password):
        raise HomeError(f"{where}.password: a non-empty string, or null for none")
    travel_time = _number(data.get("travel_time", defaults.travel_time), f"{where}.travel_time")
    try:
        check_travel_time(travel_time)
    except ValueError as error:
        raise HomeError(f"{where}.travel_time: {error}") from None
    contact = cast(
        ContactFault, _choice(data.get("contact", "none"), CONTACT_FAULTS, f"{where}.contact")
    )

    def flag(key: str, default: bool) -> bool:
        return _flag(data.get(key, default), f"{where}.{key}")

    return GarageDoorSpec(
        name=_string(data.get("name", defaults.name), f"{where}.name"),
        mac=mac.upper(),
        password=password,
        travel_time=travel_time,
        open=flag("open", False),
        locked=flag("locked", False),
        contact=contact,
        opens_after_power_cut=flag("opens_after_power_cut", True),
        shelly_powered_by_opener=flag("shelly_powered_by_opener", True),
        shelly=parse_shelly_settings(data.get("shelly", {}), f"{where}.shelly"),
    )


_PLUG_KEYS: Final = {"name", "mac", "password", "power", "on", "initial_state"}


def _parse_plug(raw: Any, where: str) -> PlugSpec:
    data: dict[Any, Any] = _mapping(raw, where)
    # YAML 1.1 reads an unquoted on as true, also as a key.
    if True in data:
        data = {("on" if key is True else key): value for key, value in data.items()}
    unknown = set(data) - _PLUG_KEYS
    if unknown:
        raise HomeError(f"{where}: unknown keys {sorted(unknown, key=str)}")
    name = _string(data.get("name"), f"{where}.name")
    if not object_id_from_name(name):
        raise HomeError(f"{where}.name: {name!r} has no letter or digit for an entity ID")
    mac = str(data.get("mac", ""))
    if mac and not re.fullmatch(r"[0-9A-Fa-f]{12}", mac):
        raise HomeError(f"{where}.mac: expected 12 hex digits without separators")
    password = data.get("password")
    if password is not None and (not isinstance(password, str) or not password):
        raise HomeError(f"{where}.password: a non-empty string, or null for none")
    power = _number(data.get("power", DEFAULT_LOAD), f"{where}.power")
    try:
        check_load(power)
    except ValueError as error:
        raise HomeError(f"{where}.power: {error}") from None
    initial: Any = data.get("initial_state", "off")
    if isinstance(initial, bool):
        # YAML 1.1 reads an unquoted off and on as booleans.
        initial = "on" if initial else "off"
    return PlugSpec(
        name=name,
        mac=mac.upper(),
        password=password,
        power=power,
        on=_flag(data.get("on", False), f"{where}.on"),
        initial_state=cast(
            PlugInitialState,
            _choice(initial, PLUG_INITIAL_STATES, f"{where}.initial_state"),
        ),
    )


def _parse_fritz_plug(raw: Any, where: str) -> FritzPlugSpec:
    data = _mapping(raw, where)
    unknown = set(data) - {"name", "model", "ain", "standby", "on"}
    if unknown:
        raise HomeError(f"{where}: unknown keys {sorted(unknown)}")
    model = data.get("model", FRITZ_ENERGY_200)
    if model not in FRITZ_PLUG_MODELS:
        raise HomeError(f"{where}.model: one of {FRITZ_PLUG_MODELS}")
    standby = _number(data.get("standby", 0.5), f"{where}.standby")
    if not 0 <= standby <= 50:
        raise HomeError(f"{where}.standby: 0 to 50 W")
    return FritzPlugSpec(
        name=_string(data.get("name"), f"{where}.name"),
        model=model,
        ain=str(data.get("ain", "")),
        standby=standby,
        on=_flag(data.get("on", True), f"{where}.on"),
    )


def _parse_fritz_plugs(raw: Any) -> tuple[FritzPlugSpec, ...]:
    if not isinstance(raw, list):
        raise HomeError("fritz_plugs: expected a list")
    return tuple(_parse_fritz_plug(plug, f"fritz_plugs[{index}]") for index, plug in enumerate(raw))


def _parse_plugs(raw: Any) -> tuple[PlugSpec, ...]:
    if not isinstance(raw, list):
        raise HomeError("plugs: expected a list")
    return tuple(_parse_plug(plug, f"plugs[{index}]") for index, plug in enumerate(raw))


def _parse_outdoor_sensor(raw: Any) -> OutdoorSensorSpec:
    where = "outdoor_sensor"
    data = _mapping(raw, where)
    unknown = set(data) - {"name", "humidity"}
    if unknown:
        raise HomeError(f"{where}: unknown keys {sorted(unknown)}")
    humidity = data.get("humidity")
    if humidity is not None:
        humidity = _number(humidity, f"{where}.humidity")
        if not 0 < humidity <= 100:
            raise HomeError(f"{where}.humidity: above 0 to 100 %")
    spec = OutdoorSensorSpec(
        name=_string(data.get("name", OutdoorSensorSpec.name), f"{where}.name"), humidity=humidity
    )
    if not spec.object_id:
        raise HomeError(f"{where}.name: {spec.name!r} has no letter or digit for an entity ID")
    return spec


def _hex(value: Any, length: int, where: str) -> str:
    text = "" if value is None else str(value)
    if text and not re.fullmatch(rf"[0-9A-Fa-f]{{{length}}}", text):
        raise HomeError(f"{where}: expected {length} hex digits")
    return text.lower()


def _whole(value: Any, low: int, high: int, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise HomeError(f"{where}: a whole number from {low} to {high}, got {value!r}")
    return value


def parse_portasplit(raw: Any) -> PortaSplitSpec:
    """The ``portasplit:`` block."""
    where = "portasplit"
    data = _mapping(raw, where)
    keys = {
        "room",
        "device_id",
        "mac",
        "token",
        "key",
        "model",
        "subtype",
        "power",
        "mode",
        "target",
        "settings",
    }
    unknown = set(data) - keys
    if unknown:
        raise HomeError(f"{where}: unknown keys {sorted(unknown)}")
    model = _string(data.get("model", DEFAULT_PORTASPLIT_MODEL), f"{where}.model")
    if len(model) != 8 or not model.isascii():
        raise HomeError(f"{where}.model: eight ASCII characters")
    try:
        settings = settings_from_dict(_mapping(data.get("settings", {}), f"{where}.settings"))
    except ValueError as error:
        raise HomeError(f"{where}.settings: {error}") from None
    mode = _choice(data.get("mode", "cool"), tuple(MODES), f"{where}.mode")
    if mode != "fan_only" and mode not in settings.modes:
        raise HomeError(f"{where}.mode: this unit has no mode {mode!r}")
    target = _number(data.get("target", 24.0), f"{where}.target")
    if not 16.0 <= target <= 31.5:
        raise HomeError(f"{where}.target: from 16 to 31.5")
    return PortaSplitSpec(
        room=_string(data.get("room"), f"{where}.room"),
        device_id=_whole(data.get("device_id", 0), 0, 2**48 - 1, f"{where}.device_id"),
        mac=_hex(data.get("mac"), 12, f"{where}.mac"),
        token=_hex(data.get("token"), 128, f"{where}.token"),
        key=_hex(data.get("key"), 64, f"{where}.key"),
        model=model,
        subtype=_whole(
            data.get("subtype", DEFAULT_PORTASPLIT_SUBTYPE), 0, 65535, f"{where}.subtype"
        ),
        power=_flag(data.get("power", False), f"{where}.power"),
        mode=mode,
        target=target,
        settings=settings,
    )


_ALLOCATOR_KEYS: Final = {
    "serial",
    "installed",
    "reference_date",
    "units_per_day",
    "key",
    "manufacturer",
}


def _parse_allocator(raw: Any, where: str) -> AllocatorSpec:
    data = _mapping(raw, where)
    unknown = set(data) - _ALLOCATOR_KEYS
    if unknown:
        raise HomeError(f"{where}: unknown keys {sorted(unknown)}")
    serial = data.get("serial")
    if not isinstance(serial, str):
        raise HomeError(f"{where}.serial: eight digits in quotes")
    installed = data.get("installed", date(2025, 1, 1))
    if not isinstance(installed, date):
        raise HomeError(f"{where}.installed: a date such as 2026-01-01")
    raw_reference = data.get("reference_date", "12-31")
    match = re.fullmatch(r"(\d{2})-(\d{2})", str(raw_reference))
    if match is None:
        raise HomeError(f'{where}.reference_date: "MM-DD" in quotes')
    raw_key = data.get("key")
    key: bytes | None = None
    if raw_key is not None:
        if not isinstance(raw_key, str) or not re.fullmatch(r"[0-9A-Fa-f]{32}", raw_key):
            raise HomeError(f"{where}.key: 32 hexadecimal digits in quotes")
        key = bytes.fromhex(raw_key)
    try:
        return AllocatorSpec(
            serial=serial,
            installed=installed,
            reference_date=(int(match.group(1)), int(match.group(2))),
            units_per_day=_number(data.get("units_per_day", 10), f"{where}.units_per_day"),
            key=key,
            manufacturer=_string(data.get("manufacturer", "QDS"), f"{where}.manufacturer"),
        )
    except ValueError as error:
        raise HomeError(f"{where}: {error}") from None


def _parse_allocators(raw: Any) -> AllocatorsSpec:
    where = "allocators"
    data = _mapping(raw, where)
    unknown = set(data) - {"interval", "devices", "neighbours"}
    if unknown:
        raise HomeError(f"{where}: unknown keys {sorted(unknown)}")
    lists: dict[str, tuple[AllocatorSpec, ...]] = {}
    for name in ("devices", "neighbours"):
        items = data.get(name, [])
        if not isinstance(items, list):
            raise HomeError(f"{where}.{name}: expected a list")
        lists[name] = tuple(
            _parse_allocator(item, f"{where}.{name}[{index}]") for index, item in enumerate(items)
        )
    if not lists["devices"]:
        raise HomeError(f"{where}.devices: at least one allocator")
    interval = _number(data.get("interval", DEFAULT_INTERVAL), f"{where}.interval")
    if interval <= 0:
        raise HomeError(f"{where}.interval: must be positive")
    ours = [spec.serial for spec in lists["devices"]]
    if len(set(ours)) != len(ours):
        raise HomeError(f"{where}.devices: serial numbers must be unique")
    for neighbour in lists["neighbours"]:
        if neighbour.serial in ours and neighbour.manufacturer == "QDS":
            raise HomeError(
                f"{where}.neighbours: {neighbour.serial} is one of the home's own allocators; a "
                "neighbour with the same number needs another manufacturer"
            )
    return AllocatorsSpec(lists["devices"], lists["neighbours"], interval)


def _parse_heat_hours(value: Any) -> tuple[int, int]:
    """``"HH:MM-HH:MM"`` in local time, the start before the end, as minutes after midnight."""
    error = HomeError(
        f'heat_hours: expected "HH:MM-HH:MM" with the start before the end, got {value!r}'
    )
    if not isinstance(value, str):
        raise error
    match = re.fullmatch(r"\s*(\d\d):(\d\d)\s*-\s*(\d\d):(\d\d)\s*", value)
    if match is None:
        raise error
    start_h, start_m, end_h, end_m = (int(part) for part in match.groups())
    if start_m > 59 or end_m > 59 or start_h > 23 or end_h > 24 or (end_h == 24 and end_m):
        raise error
    start, end = start_h * 60 + start_m, end_h * 60 + end_m
    if start >= end:
        raise error
    return start, end


def _refresh(value: Any) -> float:
    seconds = _number(value, "fritzbox.power_refresh")
    if not 1 <= seconds <= 600:
        raise HomeError("fritzbox.power_refresh: 1 to 600 seconds")
    return seconds


def parse_home(raw: Any) -> HomeSpec:
    """Validate and convert a parsed ``home.yaml``."""
    data = _mapping(raw, "home")
    known = {
        "outdoor_temperature",
        "outdoor_sensor",
        "fritzbox",
        "zigbee2mqtt",
        "rooms",
        "garage_door",
        "plugs",
        "fritz_plugs",
        "portasplit",
        "allocators",
        "heat_hours",
    }
    unknown = set(data) - known
    if unknown:
        raise HomeError(f"home: unknown keys {sorted(unknown)}")
    rooms_raw = data.get("rooms", [])
    if not isinstance(rooms_raw, list):
        raise HomeError("home.rooms: expected a list")
    rooms = tuple(_parse_room(room, f"rooms[{index}]") for index, room in enumerate(rooms_raw))
    fritz_raw = _mapping(data.get("fritzbox", {}), "fritzbox")
    unknown = set(fritz_raw) - {"report_delay", "window_target", "locked_command", "power_refresh"}
    if unknown:
        raise HomeError(f"fritzbox: unknown keys {sorted(unknown)}")
    window_target = fritz_raw.get("window_target", "unchanged")
    if window_target not in WINDOW_TARGETS:
        raise HomeError(f"fritzbox.window_target: one of {WINDOW_TARGETS}")
    locked_command = fritz_raw.get("locked_command", "refuse")
    if locked_command not in LOCKED_COMMANDS:
        raise HomeError(f"fritzbox.locked_command: one of {LOCKED_COMMANDS}")
    z2m_raw = _mapping(data.get("zigbee2mqtt", {}), "zigbee2mqtt")
    unknown = set(z2m_raw) - {"passive_timeout_minutes", "device_options"}
    if unknown:
        raise HomeError(f"zigbee2mqtt: unknown keys {sorted(unknown)}")
    passive_timeout = _number(
        z2m_raw.get("passive_timeout_minutes", 1500), "zigbee2mqtt.passive_timeout_minutes"
    )
    if passive_timeout <= 0:
        raise HomeError("zigbee2mqtt.passive_timeout_minutes: must be positive")
    home = HomeSpec(
        rooms=rooms,
        outdoor_temperature=_number(data.get("outdoor_temperature", 5.0), "outdoor_temperature"),
        fritzbox=FritzBoxSpec(
            report_delay=_number(fritz_raw.get("report_delay", 0.0), "fritzbox.report_delay"),
            window_target=window_target,
            locked_command=locked_command,
            power_refresh=_refresh(fritz_raw.get("power_refresh", 120.0)),
        ),
        zigbee2mqtt=Zigbee2MqttSpec(
            passive_timeout_minutes=passive_timeout,
            device_options=(
                _mapping(z2m_raw["device_options"], "zigbee2mqtt.device_options")
                if "device_options" in z2m_raw
                else None
            ),
        ),
        garage_door=(
            _parse_garage_door(data["garage_door"]) if data.get("garage_door") is not None else None
        ),
        plugs=_parse_plugs(data["plugs"]) if data.get("plugs") is not None else (),
        fritz_plugs=(
            _parse_fritz_plugs(data["fritz_plugs"]) if data.get("fritz_plugs") is not None else ()
        ),
        outdoor_sensor=(
            _parse_outdoor_sensor(data["outdoor_sensor"])
            if data.get("outdoor_sensor") is not None
            else None
        ),
        portasplit=(
            parse_portasplit(data["portasplit"]) if data.get("portasplit") is not None else None
        ),
        allocators=(
            _parse_allocators(data["allocators"]) if data.get("allocators") is not None else None
        ),
        heat_hours=(
            _parse_heat_hours(data["heat_hours"]) if data.get("heat_hours") is not None else None
        ),
    )
    _check_unique(home)
    return home


def _check_unique(home: HomeSpec) -> None:
    def duplicates(values: list[str]) -> list[str]:
        return sorted({value for value in values if values.count(value) > 1})

    devices = [device for _, device in home.devices()]
    checks = {
        "room IDs": [room.room_id for room in home.rooms],
        "device IDs (names)": [device.device_id for device in devices]
        + [plug.device_id for plug in home.fritz_plugs],
        "IEEE addresses": [d.ieee_address for d in devices if d.family == "zigbee"],
        "AINs": [d.ain_or_default for d in devices if d.family == "fritz"]
        + [plug.ain_or_default for plug in home.fritz_plugs],
        "plug IDs (names)": [plug.slug for plug in home.plugs],
        "Shelly MAC addresses": [plug.mac_address for plug in home.plugs]
        + ([home.garage_door.mac_address] if home.garage_door is not None else []),
    }
    for what, values in checks.items():
        if repeated := duplicates(values):
            raise HomeError(f"{what} must be unique: {', '.join(repeated)}")
    unit = home.portasplit
    if unit is not None and unit.room not in {room.room_id for room in home.rooms}:
        raise HomeError(f"portasplit.room: no room {unit.room!r}")
    sensor = home.outdoor_sensor
    if sensor is not None and sensor.object_id in {device.device_id for device in devices}:
        # A Zigbee sensor of that name would claim sensor.<object ID>_temperature as well.
        raise HomeError(
            f"outdoor_sensor.name: {sensor.name!r} gives the object ID {sensor.object_id!r}, "
            "which a device of the home has"
        )


def load_home(path: Path) -> HomeSpec:
    """Read and validate a ``home.yaml``."""
    return parse_home(yaml.safe_load(path.read_text(encoding="utf-8")))
